"""Coupon schedule generation.

Dates are generated on the unadjusted roll (``add_months(anchor, k * step)``)
and adjusted to business days afterwards, so the roll day never drifts.

- ``BACKWARD`` (market default for bonds): roll back from maturity (or from
  ``next_to_last_date``); any irregular period ends up at the front.
- ``FORWARD``: roll forward from the effective date (or ``first_date``); any
  irregular period ends up at the back.
- ``StubType.SHORT`` keeps the irregular period shorter than one coupon period;
  ``StubType.LONG`` merges it into the adjacent regular period (between one and
  two periods long). Explicit ``first_date`` / ``next_to_last_date`` override
  this and fix the stub boundaries directly.
- End-of-month rule: if ``eom`` is True and the roll anchor is the last day of
  its month, every generated date is the last day of its month.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from bondengine.calendar import WEEKENDS_ONLY, BusinessDayConvention, HolidayCalendar
from bondengine.dates import add_months, days_in_month, is_end_of_month
from bondengine.errors import ScheduleError

VALID_FREQUENCIES: frozenset[int] = frozenset({1, 2, 4, 12})
"""Coupons per year: annual, semi-annual, quarterly, monthly."""


class DateGenerationRule(str, Enum):
    """Direction in which coupon dates are rolled."""

    BACKWARD = "Backward"
    FORWARD = "Forward"


class StubType(str, Enum):
    """Whether an irregular period is kept short or merged into a long period."""

    SHORT = "Short"
    LONG = "Long"


@dataclass(frozen=True, slots=True)
class Period:
    """One coupon period.

    ``accrual_start``/``accrual_end`` are unadjusted roll dates (bond market
    convention: accrual is not shifted by holidays). ``payment_date`` is the
    business-day adjusted ``accrual_end``. ``ref_start``/``ref_end`` is the
    regular coupon period used by ACT/ACT ICMA: the period itself when regular,
    otherwise the notional regular period anchored on the stub's roll date.
    ``roll_day`` is the nominal day of month of the roll, which exceeds
    ``ref_end.day`` where a short month clamps it.
    """

    accrual_start: date
    accrual_end: date
    payment_date: date
    ref_start: date
    ref_end: date
    is_regular: bool
    roll_day: int | None = None


@dataclass(frozen=True, slots=True)
class Schedule:
    """Generated coupon schedule.

    ``unadjusted[0]`` is the effective (dated) date and ``unadjusted[-1]`` the
    maturity; ``adjusted`` is the same list moved onto business days.
    ``eom`` records whether the end-of-month rule was actually applied.
    """

    unadjusted: tuple[date, ...]
    adjusted: tuple[date, ...]
    periods: tuple[Period, ...]
    frequency: int
    eom: bool
    rule: DateGenerationRule

    @property
    def months_per_period(self) -> int:
        """Length of a regular coupon period in months."""
        return 12 // self.frequency

    @property
    def coupon_dates(self) -> tuple[date, ...]:
        """Unadjusted coupon (period end) dates, excluding the effective date."""
        return self.unadjusted[1:]

    @property
    def payment_dates(self) -> tuple[date, ...]:
        """Business-day adjusted payment dates, one per period."""
        return self.adjusted[1:]


def _validate(
    effective: date,
    maturity: date,
    frequency: int,
    first_date: date | None,
    next_to_last_date: date | None,
) -> None:
    # type() check: 2.0 == 2 and True == 1, so a plain membership test would let
    # floats/bools through and fail later with an untyped error.
    if type(frequency) is not int or frequency not in VALID_FREQUENCIES:
        raise ScheduleError(f"frequency must be one of {sorted(VALID_FREQUENCIES)}, got {frequency!r}")
    for name, value in (("effective", effective), ("maturity", maturity)):
        if not isinstance(value, date):
            raise ScheduleError(f"{name} must be a datetime.date, got {type(value).__name__}")
    if maturity <= effective:
        raise ScheduleError(f"maturity {maturity} must be after effective date {effective}")
    lower = effective
    if first_date is not None:
        if not effective < first_date < maturity:
            raise ScheduleError(f"first_date {first_date} must lie strictly inside ({effective}, {maturity})")
        lower = first_date
    if next_to_last_date is not None and not lower < next_to_last_date < maturity:
        raise ScheduleError(
            f"next_to_last_date {next_to_last_date} must lie strictly inside ({lower}, {maturity})"
        )


def _roll_backward(
    effective: date,
    maturity: date,
    months: int,
    stub: StubType,
    eom: bool,
    first_date: date | None,
    next_to_last_date: date | None,
) -> tuple[list[date], bool]:
    descending = [maturity]
    anchor = maturity
    if next_to_last_date is not None:
        descending.append(next_to_last_date)
        anchor = next_to_last_date
    use_eom = eom and is_end_of_month(anchor)
    stop = first_date if first_date is not None else effective
    generated = 0
    k = 1
    while True:
        d = add_months(anchor, -k * months, use_eom)
        if d <= stop:
            break
        descending.append(d)
        generated += 1
        k += 1
    has_stub = d != stop
    if has_stub and first_date is None and stub is StubType.LONG and generated > 0:
        descending.pop()  # merge the short front stub into the next period
    if first_date is not None:
        descending.append(first_date)
    descending.append(effective)
    return descending[::-1], use_eom


def _roll_forward(
    effective: date,
    maturity: date,
    months: int,
    stub: StubType,
    eom: bool,
    first_date: date | None,
    next_to_last_date: date | None,
) -> tuple[list[date], bool]:
    ascending = [effective]
    anchor = effective
    if first_date is not None:
        ascending.append(first_date)
        anchor = first_date
    use_eom = eom and is_end_of_month(anchor)
    stop = next_to_last_date if next_to_last_date is not None else maturity
    generated = 0
    k = 1
    while True:
        d = add_months(anchor, k * months, use_eom)
        if d >= stop:
            break
        ascending.append(d)
        generated += 1
        k += 1
    has_stub = d != stop
    if has_stub and next_to_last_date is None and stub is StubType.LONG and generated > 0:
        ascending.pop()  # merge the short back stub into the previous period
    if next_to_last_date is not None:
        ascending.append(next_to_last_date)
    ascending.append(maturity)
    return ascending, use_eom


def _roll_day(d: date, anchor: date) -> int:
    """Nominal roll day at coupon date ``d``: the anchor's, unless ``d`` is off its grid."""
    on_grid = d.day == min(anchor.day, days_in_month(d.year, d.month))
    return anchor.day if on_grid else d.day


def generate_schedule(
    effective: date,
    maturity: date,
    frequency: int,
    *,
    calendar: HolidayCalendar = WEEKENDS_ONLY,
    convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING,
    termination_convention: BusinessDayConvention | None = None,
    rule: DateGenerationRule = DateGenerationRule.BACKWARD,
    stub: StubType = StubType.SHORT,
    eom: bool = False,
    first_date: date | None = None,
    next_to_last_date: date | None = None,
) -> Schedule:
    """Generate the coupon schedule of a fixed-rate bond.

    Args:
        effective: issue / dated date (accrual start of the first period).
        maturity: final redemption date (unadjusted).
        frequency: coupons per year, one of 1, 2, 4, 12.
        calendar: business-day calendar used for payment-date adjustment.
        convention: adjustment applied to the effective date and coupon dates.
        termination_convention: adjustment for the maturity date (defaults to
            ``convention``).
        rule: ``BACKWARD`` (from maturity, front stub) or ``FORWARD``.
        stub: ``SHORT`` or ``LONG`` irregular period, when one is needed.
        eom: apply the end-of-month rule when the roll anchor is a month end.
        first_date: explicit first coupon date (front stub boundary).
        next_to_last_date: explicit penultimate coupon date (back stub boundary).

    Raises:
        ScheduleError: invalid frequency, maturity not after effective, stub
            dates out of order, or two coupon dates collapsing onto the same
            business day after adjustment.
    """
    _validate(effective, maturity, frequency, first_date, next_to_last_date)
    months = 12 // frequency
    if rule is DateGenerationRule.BACKWARD:
        dates, used_eom = _roll_backward(
            effective, maturity, months, stub, eom, first_date, next_to_last_date
        )
    elif rule is DateGenerationRule.FORWARD:
        dates, used_eom = _roll_forward(
            effective, maturity, months, stub, eom, first_date, next_to_last_date
        )
    else:
        raise ScheduleError(f"Unknown date generation rule {rule!r}")

    term_conv = convention if termination_convention is None else termination_convention
    adjusted = [calendar.adjust(d, convention) for d in dates[:-1]]
    adjusted.append(calendar.adjust(dates[-1], term_conv))
    for a, b in zip(adjusted, adjusted[1:]):
        if not a < b:
            raise ScheduleError(f"coupon dates collapse after business-day adjustment: {a} >= {b}")

    last = len(dates) - 2
    if rule is DateGenerationRule.BACKWARD:
        anchor = maturity if next_to_last_date is None else next_to_last_date
    else:
        anchor = effective if first_date is None else first_date
    periods: list[Period] = []
    for i, (s, e) in enumerate(zip(dates, dates[1:])):
        # A back stub (last period when rolling forward, or after an explicit
        # next_to_last_date) is anchored on its start date; any other period
        # is anchored on its end date. It is regular only if the other end is
        # exactly one step away on the roll grid.
        back = i == last and (rule is DateGenerationRule.FORWARD or next_to_last_date is not None)
        roll_day = _roll_day(s if back else e, anchor)
        if back:
            ref_start, ref_end = s, add_months(s, months, used_eom, roll_day)
            regular = e == ref_end
        else:
            ref_start, ref_end = add_months(e, -months, used_eom, roll_day), e
            regular = s == ref_start
        if regular:
            ref_start, ref_end = s, e
        periods.append(
            Period(
                accrual_start=s,
                accrual_end=e,
                payment_date=adjusted[i + 1],
                ref_start=ref_start,
                ref_end=ref_end,
                is_regular=regular,
                roll_day=roll_day,
            )
        )

    return Schedule(
        unadjusted=tuple(dates),
        adjusted=tuple(adjusted),
        periods=tuple(periods),
        frequency=frequency,
        eom=used_eom,
        rule=rule,
    )
