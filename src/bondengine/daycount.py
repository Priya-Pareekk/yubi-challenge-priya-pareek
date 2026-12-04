"""Day-count conventions.

Supported conventions (``DayCount``):

==================  ===========================================================
``THIRTY_360_US``   30/360 US (SIA / "30U/360"): includes the end-of-February
                    rules. Matches QuantLib ``Thirty360(USA)``.
``THIRTY_360_ISDA`` 30/360 ISDA 2006 s4.16(f), a.k.a. "Bond Basis". No February
                    rules. Matches QuantLib ``Thirty360(BondBasis)``.
``THIRTY_E_360``    30E/360 ISDA 2006 s4.16(g), "Eurobond Basis".
``ACT_360``         Actual/360.
``ACT_365F``        Actual/365 Fixed.
``ACT_ACT_ISDA``    Actual/Actual ISDA: days in leap years / 366 + days in common
                    years / 365.
``ACT_ACT_ICMA``    Actual/Actual ICMA (ISMA Rule 251): needs the coupon
                    frequency and a reference (regular or notional) coupon period.
==================  ===========================================================

All functions are pure. Year fractions are in years (float). ``start > end``
gives the negative of the reversed year fraction for the ACT conventions; the
30/360 family applies its formula directly (as QuantLib does).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from enum import Enum

import numpy as np

from bondengine.dates import add_months, days_in_year, is_end_of_month
from bondengine.errors import ConventionError

_VALID_FREQUENCIES = (1, 2, 4, 12)


class DayCount(str, Enum):
    """Day-count convention identifiers. The value is the canonical display name."""

    THIRTY_360_US = "30/360 US"
    THIRTY_360_ISDA = "30/360 ISDA"
    THIRTY_E_360 = "30E/360"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"

    @classmethod
    def parse(cls, text: str) -> DayCount:
        """Parse a term-sheet day-count string (case/space-insensitive).

        Bare "30/360" and bare "ACT/ACT" are rejected as ambiguous: they mean
        different things in different markets, and a silent guess would
        misprice. Raises ``ConventionError`` on unknown or ambiguous input.
        """
        key = " ".join(str(text).upper().replace("ACTUAL", "ACT").replace("_", " ").split())
        if key in _AMBIGUOUS:
            raise ConventionError(
                f"Ambiguous day count {text!r}: use one of "
                + ", ".join(repr(m.value) for m in cls)
            )
        try:
            return _ALIASES[key]
        except KeyError:
            raise ConventionError(f"Unknown day count {text!r}") from None


_ALIASES: dict[str, DayCount] = {
    "30/360 US": DayCount.THIRTY_360_US,
    "30U/360": DayCount.THIRTY_360_US,
    "30/360 SIA": DayCount.THIRTY_360_US,
    "30/360 ISDA": DayCount.THIRTY_360_ISDA,
    "30/360 BOND BASIS": DayCount.THIRTY_360_ISDA,
    "BOND BASIS": DayCount.THIRTY_360_ISDA,
    "30E/360": DayCount.THIRTY_E_360,
    "30/360 EUROPEAN": DayCount.THIRTY_E_360,
    "EUROBOND BASIS": DayCount.THIRTY_E_360,
    "ACT/360": DayCount.ACT_360,
    "ACT/365F": DayCount.ACT_365F,
    "ACT/365 FIXED": DayCount.ACT_365F,
    "ACT/365": DayCount.ACT_365F,
    "ACT/ACT ISDA": DayCount.ACT_ACT_ISDA,
    "ACT/ACT ICMA": DayCount.ACT_ACT_ICMA,
    "ACT/ACT ISMA": DayCount.ACT_ACT_ICMA,
}
_AMBIGUOUS = frozenset({"30/360", "ACT/ACT"})


# --------------------------------------------------------------------------- #
# 30/360 family: day counts                                                    #
# --------------------------------------------------------------------------- #
def _thirty_360(y1: int, m1: int, d1: int, y2: int, m2: int, d2: int) -> int:
    return 360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1)


def _is_last_of_february(d: date) -> bool:
    return d.month == 2 and is_end_of_month(d)


def _days_30_360_us(start: date, end: date) -> int:
    # SIA rules, applied in order, each using the already-adjusted values.
    d1, d2 = start.day, end.day
    if _is_last_of_february(start) and _is_last_of_february(end):
        d2 = 30
    if _is_last_of_february(start):
        d1 = 30
    if d2 == 31 and d1 >= 30:
        d2 = 30
    if d1 == 31:
        d1 = 30
    return _thirty_360(start.year, start.month, d1, end.year, end.month, d2)


def _days_30_360_isda(start: date, end: date) -> int:
    d1, d2 = start.day, end.day
    if d1 == 31:
        d1 = 30
    if d2 == 31 and d1 == 30:
        d2 = 30
    return _thirty_360(start.year, start.month, d1, end.year, end.month, d2)


def _days_30e_360(start: date, end: date) -> int:
    return _thirty_360(
        start.year, start.month, min(start.day, 30), end.year, end.month, min(end.day, 30)
    )


def day_count(start: date, end: date, convention: DayCount) -> int:
    """Day-count numerator between ``start`` and ``end`` (integer days).

    30/360 conventions return the adjusted 30/360 day count; every ACT
    convention returns the actual number of calendar days ``(end - start).days``.
    """
    if convention is DayCount.THIRTY_360_US:
        return _days_30_360_us(start, end)
    if convention is DayCount.THIRTY_360_ISDA:
        return _days_30_360_isda(start, end)
    if convention is DayCount.THIRTY_E_360:
        return _days_30e_360(start, end)
    if isinstance(convention, DayCount):
        return (end - start).days
    raise ConventionError(f"Not a DayCount: {convention!r}")


# --------------------------------------------------------------------------- #
# ACT/ACT                                                                      #
# --------------------------------------------------------------------------- #
def _act_act_isda(start: date, end: date) -> float:
    if start == end:
        return 0.0
    if start > end:
        return -_act_act_isda(end, start)
    y1, y2 = start.year, end.year
    if y1 == y2:
        return (end - start).days / days_in_year(y1)
    head = (date(y1 + 1, 1, 1) - start).days / days_in_year(y1)
    tail = (end - date(y2, 1, 1)).days / days_in_year(y2)
    return head + (y2 - y1 - 1) + tail


def _is_coupon_step(a: date, b: date, months: int) -> bool:
    """True if [a, b] is exactly one coupon step, with or without the EOM rule."""
    return (
        b == add_months(a, months)
        or b == add_months(a, months, eom=True)
        or a == add_months(b, -months)
        or a == add_months(b, -months, eom=True)
    )


def _act_act_icma(
    start: date,
    end: date,
    ref_start: date | None,
    ref_end: date | None,
    frequency: int | None,
    eom: bool,
    roll_day: int | None,
) -> float:
    if type(frequency) is not int or frequency not in _VALID_FREQUENCIES:
        raise ConventionError(
            f"ACT/ACT ICMA needs frequency in {_VALID_FREQUENCIES}, got {frequency!r}"
        )
    if ref_start is None or ref_end is None:
        raise ConventionError("ACT/ACT ICMA needs the reference coupon period (ref_start, ref_end)")
    months = 12 // frequency
    if not ref_start < ref_end or not _is_coupon_step(ref_start, ref_end, months):
        raise ConventionError(
            f"Reference period {ref_start}..{ref_end} is not one {months}-month coupon period"
        )
    if start == end:
        return 0.0
    if start > end:
        return -_act_act_icma(end, start, ref_start, ref_end, frequency, eom, roll_day)

    # Quasi-coupon boundaries covering [start, end]. Dates before the reference
    # period are stepped back from ref_end (anchor of a front stub); dates after
    # it are stepped forward from ref_start (anchor of a back stub). Each is
    # computed from its anchor, never iteratively, so month-end clamping
    # cannot drift.
    bounds = [ref_start, ref_end]
    k = 2
    while bounds[0] > start:
        bounds.insert(0, add_months(ref_end, -k * months, eom, roll_day))
        k += 1
    k = 2
    while bounds[-1] < end:
        bounds.append(add_months(ref_start, k * months, eom, roll_day))
        k += 1

    # ICMA Rule 251: each quasi-period contributes overlap_days / period_days
    # coupon periods; divide by frequency to get years.
    whole = 0
    partial = 0.0
    for a, b in zip(bounds, bounds[1:]):
        lo = max(start, a)
        hi = min(end, b)
        if hi <= lo:
            continue
        if lo == a and hi == b:
            whole += 1
        else:
            partial += (hi - lo).days / (b - a).days
    return (whole + partial) / frequency


# --------------------------------------------------------------------------- #
# Public entry point                                                           #
# --------------------------------------------------------------------------- #
def year_fraction(
    start: date,
    end: date,
    convention: DayCount,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: int | None = None,
    eom: bool = False,
    roll_day: int | None = None,
) -> float:
    """Year fraction between ``start`` and ``end`` under ``convention``, in years.

    ``ref_start``, ``ref_end``, ``frequency`` and ``eom`` are used only by
    ACT/ACT ICMA, where they are required: ``(ref_start, ref_end)`` is the
    regular coupon period the accrual belongs to -- for a stub, the notional
    regular period anchored on the stub's coupon date (``Schedule.periods``
    provides it). ``frequency`` is coupons per year (1, 2, 4 or 12). ``eom``
    selects the end-of-month roll when the quasi-coupon dates outside the
    reference period are generated (long stubs); ``roll_day`` is the nominal day
    of month of those dates when the reference dates are clamped by a short
    month (``Period.roll_day``). For a regular period the ICMA
    result is exactly ``1 / frequency``.

    Raises ``ConventionError`` for unknown conventions or missing/inconsistent
    ICMA inputs.
    """
    if convention is DayCount.ACT_ACT_ICMA:
        return _act_act_icma(start, end, ref_start, ref_end, frequency, eom, roll_day)
    if convention is DayCount.ACT_ACT_ISDA:
        return _act_act_isda(start, end)
    if convention is DayCount.ACT_360:
        return (end - start).days / 360.0
    if convention is DayCount.ACT_365F:
        return (end - start).days / 365.0
    if convention in (DayCount.THIRTY_360_US, DayCount.THIRTY_360_ISDA, DayCount.THIRTY_E_360):
        return day_count(start, end, convention) / 360.0
    raise ConventionError(f"Not a DayCount: {convention!r}")


def period_year_fractions(
    starts: Sequence[date],
    ends: Sequence[date],
    convention: DayCount,
    *,
    ref_starts: Sequence[date],
    ref_ends: Sequence[date],
    regular: Sequence[bool],
    frequency: int,
    eom: bool = False,
    roll_days: Sequence[int | None],
) -> list[float]:
    """Year fractions (years) of whole coupon periods, bit-identical to ``year_fraction``.

    The inputs are parallel sequences describing the periods of a generated
    schedule. ACT/360 and ACT/365F are computed in one NumPy operation; a
    regular ACT/ACT ICMA period is ``1 / frequency`` by definition; every other
    case goes through ``year_fraction``.
    """
    if convention is DayCount.ACT_360 or convention is DayCount.ACT_365F:
        basis = 360.0 if convention is DayCount.ACT_360 else 365.0
        first = np.fromiter(map(date.toordinal, starts), np.int64, len(starts))
        last = np.fromiter(map(date.toordinal, ends), np.int64, len(ends))
        return ((last - first) / basis).tolist()
    icma = convention is DayCount.ACT_ACT_ICMA
    return [
        1 / frequency
        if icma and is_regular
        else year_fraction(
            s, e, convention, ref_start=rs, ref_end=re, frequency=frequency, eom=eom, roll_day=day
        )
        for s, e, rs, re, is_regular, day in zip(starts, ends, ref_starts, ref_ends, regular, roll_days)
    ]
