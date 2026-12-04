"""Yield <-> price.

Yields are annual decimals compounded ``bond.frequency`` times a year:
``dirty = sum(cf * (1 + y/f) ** (-f * t))``. Prices are percent of par.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date

import numpy as np

from bondengine.cashflows import TimedFlow, accrued_interest, timed_flows
from bondengine.errors import ConvergenceError, PricingError
from bondengine.instrument import FixedRateBond

MAX_NEWTON_ITERATIONS = 50
MAX_BRENT_ITERATIONS = 200
PRICE_TOL = 1e-12  # relative to max(1, price)
_ACCEPT_TOL = 1e-10  # largest relative residual accepted from either solver
_EPS = 2.220446049250313e-16


def check_yield(y: float, frequency: int) -> None:
    """Raise ``PricingError`` unless decimal yield ``y`` is finite and ``1 + y/frequency > 0``."""
    if not math.isfinite(y) or y <= -frequency:
        raise PricingError(f"yield must be finite and greater than {-frequency}, got {y!r}")


def discount(times: np.ndarray, amounts: np.ndarray, y, frequency) -> np.ndarray:
    """Discounting kernel shared by the single-bond and batch paths.

    ``times`` in years, ``amounts`` in percent of par, ``y`` annual decimal
    yield; ``y`` and ``frequency`` are scalars or arrays aligned with ``times``.
    Overflow gives non-finite entries; callers must check.
    """
    with np.errstate(over="ignore", invalid="ignore"):
        return amounts * np.exp(-frequency * times * np.log1p(y / frequency))


def present_values(flows: Sequence[TimedFlow], y: float, frequency: int) -> list[float]:
    """Present value (percent of par) of each flow at decimal yield ``y``."""
    check_yield(y, frequency)
    times = np.array([f.time for f in flows], dtype=np.float64)
    amounts = np.array([f.amount for f in flows], dtype=np.float64)
    pvs = discount(times, amounts, float(y), float(frequency))
    if not np.isfinite(pvs).all():
        raise PricingError(f"price overflows at yield {y!r}")
    return pvs.tolist()


def _price_and_slope(flows: Sequence[TimedFlow], y: float, frequency: int) -> tuple[float, float]:
    """Dirty price and its analytic derivative with respect to the decimal yield."""
    pvs = present_values(flows, y, frequency)
    slope = -math.fsum(f.time * pv for f, pv in zip(flows, pvs)) / (1.0 + y / frequency)
    return math.fsum(pvs), slope


def dirty_price(bond: FixedRateBond, settlement: date, y: float) -> float:
    """Dirty (invoice) price, percent of par, at annual decimal yield ``y``."""
    return math.fsum(present_values(timed_flows(bond, settlement), y, bond.frequency))


def clean_price(bond: FixedRateBond, settlement: date, y: float) -> float:
    """Clean (quoted) price, percent of par: dirty price less accrued interest."""
    return dirty_price(bond, settlement, y) - accrued_interest(bond, settlement)


def _newton(
    func: Callable[[float], tuple[float, float]],
    guess: float,
    lower: float,
    tol: float,
    max_iterations: int,
) -> float | None:
    """Newton-Raphson on ``func`` -> (residual, derivative). None if it fails."""
    y = guess
    for _ in range(max_iterations):
        try:
            residual, slope = func(y)
        except PricingError:
            return None
        if abs(residual) <= tol:
            return y
        if slope == 0.0 or not math.isfinite(slope):
            return None
        y -= residual / slope
        if not math.isfinite(y) or y <= lower:
            return None
    return None


def brent(
    func: Callable[[float], float],
    a: float,
    b: float,
    tol: float,
    max_iterations: int = MAX_BRENT_ITERATIONS,
) -> float:
    """Brent-Dekker root of ``func`` on the bracket [a, b].

    Stops when ``|func(x)| <= tol`` or the bracket reaches float resolution.
    Raises ``ConvergenceError`` if the root is not bracketed or the iteration
    bound is hit.
    """
    fa, fb = func(a), func(b)
    if fa * fb > 0:
        raise ConvergenceError(f"root not bracketed on [{a}, {b}]")
    c, fc = a, fa
    d = e = b - a
    for _ in range(max_iterations):
        if fb * fc > 0:
            c, fc = a, fa
            d = e = b - a
        if abs(fc) < abs(fb):
            a, b, c = b, c, b
            fa, fb, fc = fb, fc, fb
        x_tol = 2.0 * _EPS * abs(b) + 1e-16
        mid = 0.5 * (c - b)
        if abs(fb) <= tol or abs(mid) <= x_tol:
            return b
        if abs(e) >= x_tol and abs(fa) > abs(fb):
            s = fb / fa
            if a == c:
                p = 2.0 * mid * s
                q = 1.0 - s
            else:
                q, r = fa / fc, fb / fc
                p = s * (2.0 * mid * q * (q - r) - (b - a) * (r - 1.0))
                q = (q - 1.0) * (r - 1.0) * (s - 1.0)
            if p > 0:
                q = -q
            p = abs(p)
            if 2.0 * p < min(3.0 * mid * q - abs(x_tol * q), abs(e * q)):
                e, d = d, p / q
            else:
                d = e = mid
        else:
            d = e = mid
        a, fa = b, fb
        b += d if abs(d) > x_tol else math.copysign(x_tol, mid)
        fb = func(b)
    raise ConvergenceError(f"Brent did not converge in {max_iterations} iterations")


def yield_from_price(
    bond: FixedRateBond,
    settlement: date,
    price: float,
    *,
    is_clean: bool = True,
    max_newton_iterations: int = MAX_NEWTON_ITERATIONS,
    max_brent_iterations: int = MAX_BRENT_ITERATIONS,
) -> float:
    """Annual decimal yield implied by ``price`` (percent of par; clean unless ``is_clean=False``).

    Newton-Raphson with the analytic derivative, then Brent on a bracket if
    Newton fails. Raises ``PricingError`` for a non-positive or non-finite
    price and ``ConvergenceError`` if no yield is found.
    """
    if not math.isfinite(price) or price <= 0:
        raise PricingError(f"price must be positive and finite, got {price!r}")
    flows = timed_flows(bond, settlement)
    target = price + accrued_interest(bond, settlement) if is_clean else price
    if flows[-1].time <= 0:
        raise ConvergenceError("price does not depend on yield: no discounting time remains")
    f = bond.frequency
    scale = max(1.0, target)
    tol = PRICE_TOL * scale

    def value_and_slope(y: float) -> tuple[float, float]:
        value, slope = _price_and_slope(flows, y, f)
        return value - target, slope

    def residual(y: float) -> float:
        try:
            return value_and_slope(y)[0]
        except PricingError:
            if y > -f:
                return math.inf  # overflow: price is above any finite target
            raise

    root = _newton(value_and_slope, bond.coupon_rate, -f, tol, max_newton_iterations)
    if root is None:
        # Price falls with yield: walk each end outward until it brackets.
        low, high = -0.5 * f, 1.0
        for _ in range(60):
            closer = -f + (low + f) / 2.0
            if residual(low) >= 0 or closer <= -f:  # never reach -f itself
                break
            low = closer
        for _ in range(60):
            if residual(high) <= 0:
                break
            high *= 2.0
        root = brent(residual, low, high, tol, max_brent_iterations)
    if not abs(residual(root)) <= _ACCEPT_TOL * scale:
        raise ConvergenceError(f"no yield reproduces price {price!r} to tolerance")
    return root
