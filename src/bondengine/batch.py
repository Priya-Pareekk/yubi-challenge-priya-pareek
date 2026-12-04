"""Vectorised NumPy engine for many bonds at one settlement date.

Cash flows of all bonds are held in flat arrays and discounted in one pass with
the same kernel as the single-bond path (``pricing.discount``); each bond is
then summed with ``math.fsum``. Results are therefore bit-identical to
``pricing`` / ``risk``. Schedule generation is per bond (``prepare_batch``).

Prices and DV01 are percent of par, yields annual decimals, durations years.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from bondengine.cashflows import flow_arrays
from bondengine.errors import PricingError
from bondengine.instrument import FixedRateBond
from bondengine.pricing import MAX_NEWTON_ITERATIONS, PRICE_TOL, discount, yield_from_price


@dataclass(frozen=True)
class BondBatch:
    """Prepared cash flows. ``offsets[i]:offsets[i+1]`` slices bond ``i``'s flows."""

    bonds: tuple[FixedRateBond, ...]
    settlement: date
    times: np.ndarray
    amounts: np.ndarray
    offsets: np.ndarray
    frequency: np.ndarray
    coupon_rate: np.ndarray
    accrued: np.ndarray

    def __len__(self) -> int:
        return len(self.bonds)


@dataclass(frozen=True)
class BatchResult:
    """Per-bond arrays in input order; units as in ``risk.RiskMeasures``."""

    yields: np.ndarray
    clean_price: np.ndarray
    dirty_price: np.ndarray
    accrued: np.ndarray
    macaulay_duration: np.ndarray
    modified_duration: np.ndarray
    convexity: np.ndarray
    dv01: np.ndarray
    yield_elasticity: np.ndarray


def prepare_batch(bonds: Sequence[FixedRateBond], settlement: date) -> BondBatch:
    """Build flat cash-flow arrays (times in years, amounts percent of par).

    Raises ``SettlementError`` for any bond not alive at ``settlement``.
    """
    bonds = tuple(bonds)
    times: list[float] = []
    amounts: list[float] = []
    offsets = [0]
    accrued = []
    for bond in bonds:
        t, a, ai = flow_arrays(bond, settlement)
        times += t
        amounts += a
        offsets.append(len(times))
        accrued.append(ai)
    return BondBatch(
        bonds=bonds,
        settlement=settlement,
        times=np.array(times, dtype=np.float64),
        amounts=np.array(amounts, dtype=np.float64),
        offsets=np.array(offsets, dtype=np.int64),
        frequency=np.array([b.frequency for b in bonds], dtype=np.float64),
        coupon_rate=np.array([b.coupon_rate for b in bonds], dtype=np.float64),
        accrued=np.array(accrued, dtype=np.float64),
    )


def _vector(batch: BondBatch, name: str, values) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64)
    if array.shape != (len(batch),):
        raise PricingError(f"{name} must have one value per bond ({len(batch)}), got shape {array.shape}")
    return array


def _sums(values: np.ndarray, bounds: list[int]) -> np.ndarray:
    items = values.tolist()
    return np.array([math.fsum(items[a:b]) for a, b in zip(bounds, bounds[1:])], dtype=np.float64)


def _present_values(batch: BondBatch, yields: np.ndarray) -> np.ndarray:
    bad = ~(np.isfinite(yields) & (yields > -batch.frequency))
    if bad.any():
        i = int(np.argmax(bad))
        raise PricingError(f"bond {i}: invalid yield {float(yields[i])!r}")
    counts = np.diff(batch.offsets)
    pvs = discount(batch.times, batch.amounts, np.repeat(yields, counts), np.repeat(batch.frequency, counts))
    if not np.isfinite(pvs).all():
        raise PricingError("price overflows for at least one bond")
    return pvs


def batch_prices(batch: BondBatch, yields) -> tuple[np.ndarray, np.ndarray]:
    """(clean, dirty) prices, percent of par, at annual decimal ``yields``."""
    pvs = _present_values(batch, _vector(batch, "yields", yields))
    dirty = _sums(pvs, batch.offsets.tolist())
    return dirty - batch.accrued, dirty


def batch_yields(batch: BondBatch, clean_prices) -> np.ndarray:
    """Annual decimal yields implied by clean prices (percent of par).

    Vectorised Newton with the same iteration as ``yield_from_price``; any bond
    Newton cannot solve is handed to ``yield_from_price`` (Brent fallback),
    which raises typed errors.
    """
    prices = _vector(batch, "clean_prices", clean_prices)
    bad = ~(np.isfinite(prices) & (prices > 0))
    if bad.any():
        i = int(np.argmax(bad))
        raise PricingError(f"bond {i}: price must be positive and finite, got {float(prices[i])!r}")
    target = prices + batch.accrued
    tol = PRICE_TOL * np.maximum(1.0, target)
    counts = np.diff(batch.offsets)
    result = batch.coupon_rate.copy()
    solved = np.zeros(len(batch), dtype=bool)
    active = np.flatnonzero(batch.times[batch.offsets[1:] - 1] > 0)
    for _ in range(MAX_NEWTON_ITERATIONS):
        if not active.size:
            break
        n = counts[active]
        bounds = np.concatenate(([0], np.cumsum(n)))
        index = np.repeat(batch.offsets[active] - bounds[:-1], n) + np.arange(bounds[-1])
        y, f = result[active], batch.frequency[active]
        times = batch.times[index]
        pvs = discount(times, batch.amounts[index], np.repeat(y, n), np.repeat(f, n))
        finite = np.logical_and.reduceat(np.isfinite(pvs), bounds[:-1])
        pvs = np.where(np.isfinite(pvs), pvs, 0.0)
        bounds_list = bounds.tolist()
        residual = _sums(pvs, bounds_list) - target[active]
        done = finite & (np.abs(residual) <= tol[active])
        solved[active[done]] = True
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            slope = -_sums(times * pvs, bounds_list) / (1.0 + y / f)
            step = y - residual / slope
        go = finite & ~done & (slope != 0) & np.isfinite(slope) & np.isfinite(step) & (step > -f)
        result[active[go]] = step[go]
        active = active[go]
    for i in np.flatnonzero(~solved).tolist():
        result[i] = yield_from_price(batch.bonds[i], batch.settlement, float(prices[i]))
    return result


def batch_risk(batch: BondBatch, yields) -> BatchResult:
    """Prices (percent of par) and risk measures at annual decimal ``yields``."""
    y = _vector(batch, "yields", yields)
    pvs = _present_values(batch, y)
    bounds = batch.offsets.tolist()
    dirty = _sums(pvs, bounds)
    if not (dirty > 0).all():
        raise PricingError("price underflows to zero for at least one bond")
    f = batch.frequency
    per_flow_f = np.repeat(f, np.diff(batch.offsets))
    base = 1.0 + y / f
    macaulay = _sums(batch.times * pvs, bounds) / dirty
    modified = macaulay / base
    convexity = _sums(batch.times * (batch.times + 1.0 / per_flow_f) * pvs, bounds) / (dirty * base * base)
    return BatchResult(
        yields=y,
        clean_price=dirty - batch.accrued,
        dirty_price=dirty,
        accrued=batch.accrued,
        macaulay_duration=macaulay,
        modified_duration=modified,
        convexity=convexity,
        dv01=modified * dirty * 1e-4,
        yield_elasticity=-modified * y,
    )


def analyse_quotes(bonds: Sequence[FixedRateBond], settlement: date, clean_prices) -> BatchResult:
    """From clean quotes (percent of par): yields, then prices and risk at those yields."""
    batch = prepare_batch(bonds, settlement)
    return batch_risk(batch, batch_yields(batch, clean_prices))
