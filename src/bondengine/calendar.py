"""Business-day calendars and business-day adjustment conventions.

A calendar is weekends plus an explicit holiday list supplied by the caller
(loading the list from a file belongs in the I/O layer, not here).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum

from bondengine.errors import CalendarError, ConventionError

_ONE_DAY = timedelta(days=1)


class BusinessDayConvention(str, Enum):
    """How a date falling on a non-business day is moved.

    - ``UNADJUSTED``: leave it.
    - ``FOLLOWING``: next business day.
    - ``MODIFIED_FOLLOWING``: next business day, unless that is in the next
      month, in which case the previous business day.
    - ``PRECEDING``: previous business day.
    - ``MODIFIED_PRECEDING``: previous business day, unless that is in the
      previous month, in which case the next business day.
    """

    UNADJUSTED = "Unadjusted"
    FOLLOWING = "Following"
    MODIFIED_FOLLOWING = "Modified Following"
    PRECEDING = "Preceding"
    MODIFIED_PRECEDING = "Modified Preceding"

    @classmethod
    def parse(cls, text: str) -> BusinessDayConvention:
        """Parse a convention name such as "Modified Following", "MF", "F" (case-insensitive)."""
        key = " ".join(str(text).upper().replace("_", " ").replace("-", " ").split())
        try:
            return _BDC_ALIASES[key]
        except KeyError:
            raise ConventionError(f"Unknown business-day convention {text!r}") from None


_BDC_ALIASES: dict[str, BusinessDayConvention] = {
    "UNADJUSTED": BusinessDayConvention.UNADJUSTED,
    "NONE": BusinessDayConvention.UNADJUSTED,
    "FOLLOWING": BusinessDayConvention.FOLLOWING,
    "F": BusinessDayConvention.FOLLOWING,
    "MODIFIED FOLLOWING": BusinessDayConvention.MODIFIED_FOLLOWING,
    "MF": BusinessDayConvention.MODIFIED_FOLLOWING,
    "MODFOLLOWING": BusinessDayConvention.MODIFIED_FOLLOWING,
    "PRECEDING": BusinessDayConvention.PRECEDING,
    "P": BusinessDayConvention.PRECEDING,
    "MODIFIED PRECEDING": BusinessDayConvention.MODIFIED_PRECEDING,
    "MP": BusinessDayConvention.MODIFIED_PRECEDING,
}


@dataclass(frozen=True, slots=True)
class HolidayCalendar:
    """Immutable business-day calendar.

    ``weekend`` holds ``date.weekday()`` numbers (Mon=0 .. Sun=6); default
    Saturday+Sunday. ``holidays`` are additional non-business dates.
    """

    name: str = "WeekendsOnly"
    holidays: frozenset[date] = field(default_factory=frozenset)
    weekend: frozenset[int] = frozenset({5, 6})

    def __post_init__(self) -> None:
        if not isinstance(self.holidays, frozenset):
            object.__setattr__(self, "holidays", frozenset(self.holidays))
        if not isinstance(self.weekend, frozenset):
            object.__setattr__(self, "weekend", frozenset(self.weekend))
        if any(not isinstance(h, date) for h in self.holidays):
            raise CalendarError("holidays must all be datetime.date values")
        if not self.weekend <= set(range(7)):
            raise CalendarError(f"weekend days must be in 0..6, got {sorted(self.weekend)}")
        if len(self.weekend) == 7:
            raise CalendarError("a calendar needs at least one business weekday")

    @classmethod
    def from_dates(
        cls, name: str, holidays: Iterable[date], weekend: Iterable[int] = (5, 6)
    ) -> HolidayCalendar:
        """Build a calendar from any iterable of holiday dates."""
        return cls(name=name, holidays=frozenset(holidays), weekend=frozenset(weekend))

    def is_business_day(self, d: date) -> bool:
        """True if ``d`` is neither a weekend day nor a listed holiday."""
        return d.weekday() not in self.weekend and d not in self.holidays

    def following(self, d: date) -> date:
        """First business day on or after ``d``."""
        while not self.is_business_day(d):
            d += _ONE_DAY
        return d

    def preceding(self, d: date) -> date:
        """Last business day on or before ``d``."""
        while not self.is_business_day(d):
            d -= _ONE_DAY
        return d

    def adjust(self, d: date, convention: BusinessDayConvention) -> date:
        """Move ``d`` onto a business day according to ``convention``."""
        if convention is BusinessDayConvention.UNADJUSTED:
            return d
        if convention is BusinessDayConvention.FOLLOWING:
            return self.following(d)
        if convention is BusinessDayConvention.PRECEDING:
            return self.preceding(d)
        if convention is BusinessDayConvention.MODIFIED_FOLLOWING:
            f = self.following(d)
            return f if f.month == d.month else self.preceding(d)
        if convention is BusinessDayConvention.MODIFIED_PRECEDING:
            p = self.preceding(d)
            return p if p.month == d.month else self.following(d)
        raise ConventionError(f"Not a BusinessDayConvention: {convention!r}")

    def advance_business_days(self, d: date, n: int) -> date:
        """Move ``n`` business days from ``d`` (negative moves back). ``n == 0`` returns ``following(d)``."""
        if n == 0:
            return self.following(d)
        step = _ONE_DAY if n > 0 else -_ONE_DAY
        remaining = abs(n)
        while remaining:
            d += step
            if self.is_business_day(d):
                remaining -= 1
        return d

    def business_days_between(self, start: date, end: date) -> int:
        """Business days in the half-open interval ``[start, end)``; negative if ``end < start``."""
        if end < start:
            return -self.business_days_between(end, start)
        count = 0
        d = start
        while d < end:
            if self.is_business_day(d):
                count += 1
            d += _ONE_DAY
        return count


WEEKENDS_ONLY = HolidayCalendar()
"""Saturday/Sunday weekends, no holidays."""
