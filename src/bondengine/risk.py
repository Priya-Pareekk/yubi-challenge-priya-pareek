"""Analytic yield-based risk measures for option-free fixed-rate bonds."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from bondengine.cashflows import timed_flows
from bondengine.errors import PricingError
from bondengine.instrument import FixedRateBond
from bondengine.pricing import present_values


@dataclass(frozen=True, slots=True)
class RiskMeasures:
    """Risk at one yield.

    - ``dirty_price``: percent of par.
    - ``macaulay_duration``: years.
    - ``modified_duration``: -(1/P) dP/dy, years (y decimal).
    - ``convexity``: (1/P) d2P/dy2, years squared.
    - ``dv01``: price fall in percent-of-par points for a +1bp yield move (positive).
    - ``yield_elasticity``: (dP/P)/(dy/y) = -modified_duration * y, dimensionless.
    """

    dirty_price: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float
    yield_elasticity: float


def risk_measures(bond: FixedRateBond, settlement: date, y: float) -> RiskMeasures:
    """Duration, convexity, DV01 and yield elasticity at annual decimal yield ``y``."""
    flows = timed_flows(bond, settlement)
    f = bond.frequency
    pvs = present_values(flows, y, f)
    price = math.fsum(pvs)
    if not price > 0:
        raise PricingError(f"price underflows to zero at yield {y!r}")
    base = 1.0 + y / f
    macaulay = math.fsum(c.time * pv for c, pv in zip(flows, pvs)) / price
    modified = macaulay / base
    convexity = math.fsum(c.time * (c.time + 1.0 / f) * pv for c, pv in zip(flows, pvs)) / (
        price * base * base
    )
    return RiskMeasures(
        dirty_price=price,
        macaulay_duration=macaulay,
        modified_duration=modified,
        convexity=convexity,
        dv01=modified * price * 1e-4,
        yield_elasticity=-modified * y,
    )
