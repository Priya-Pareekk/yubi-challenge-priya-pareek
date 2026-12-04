"""Pure calendar-date arithmetic helpers (no business-day logic; see calendar.py)."""

from __future__ import annotations

import calendar as _stdcal
from datetime import date

_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def is_leap_year(year: int) -> bool:
    """True if ``year`` is a Gregorian leap year."""
    return _stdcal.isleap(year)


def days_in_year(year: int) -> int:
    """Number of calendar days in ``year`` (365 or 366)."""
    return 366 if _stdcal.isleap(year) else 365


def days_in_month(year: int, month: int) -> int:
    """Number of calendar days in the given month (28..31)."""
    if month == 2:
        return 29 if _stdcal.isleap(year) else 28
    if not 1 <= month <= 12:
        raise ValueError(f"month must be in 1..12, got {month}")
    return _MONTH_DAYS[month - 1]


def end_of_month(d: date) -> date:
    """Last calendar day of ``d``'s month."""
    return date(d.year, d.month, days_in_month(d.year, d.month))


def is_end_of_month(d: date) -> bool:
    """True if ``d`` is the last calendar day of its month (Feb 28 in common years, Feb 29 in leap years)."""
    return d.day == days_in_month(d.year, d.month)


def add_months(d: date, months: int, eom: bool = False, day: int | None = None) -> date:
    """Shift ``d`` by a whole number of calendar months (may be negative).

    The day of month is kept and clamped to the target month's length
    (Aug 31 + 6M -> Feb 28/29). If ``eom`` is True and ``d`` is the last day of
    its month, the result is the last day of the target month
    (Feb 28 + 6M -> Aug 31 instead of Aug 28).

    ``day`` overrides the day of month kept (before clamping); use it when ``d``
    is itself a clamped roll date (Feb 28 on a 31st roll, ``day=31`` -> Aug 31).

    Always compute schedule dates as ``add_months(anchor, k * step)`` rather than
    by repeated stepping, otherwise clamping drifts (Aug 31 -> Feb 28 -> Aug 28).
    """
    total = d.year * 12 + (d.month - 1) + months
    year, month0 = divmod(total, 12)
    month = month0 + 1
    if not 1 <= year <= 9999:
        raise OverflowError(f"add_months({d}, {months}) leaves the supported date range")
    last = days_in_month(year, month)
    if eom and is_end_of_month(d):
        return date(year, month, last)
    return date(year, month, min(d.day if day is None else day, last))
