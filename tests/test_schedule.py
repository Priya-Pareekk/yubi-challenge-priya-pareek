"""Calendars, business-day adjustment and coupon schedule generation.

Covers stubs (short/long, front/back, explicit), end-of-month rule, Feb 29,
holidays, invalid input, and Hypothesis invariants. Weekday facts used below:
2025-05-31 Sat, 2025-11-01 Sat, 2025-12-25 Thu, 2022-01-15 Sat.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bondengine.calendar import WEEKENDS_ONLY, BusinessDayConvention as BDC, HolidayCalendar
from bondengine.dates import add_months
from bondengine.daycount import DayCount, year_fraction
from bondengine.errors import CalendarError, ConventionError, ScheduleError
from bondengine.schedule import DateGenerationRule as Rule
from bondengine.schedule import Schedule, StubType, generate_schedule

D = date
U = BDC.UNADJUSTED


def icma(period, sched: Schedule) -> float:
    return year_fraction(
        period.accrual_start, period.accrual_end, DayCount.ACT_ACT_ICMA,
        ref_start=period.ref_start, ref_end=period.ref_end,
        frequency=sched.frequency, eom=sched.eom,
    )


# --------------------------------------------------------------------------- #
# Calendar                                                                     #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("d", "conv", "expected"),
    [
        (D(2025, 5, 31), BDC.FOLLOWING, D(2025, 6, 2)),
        (D(2025, 5, 31), BDC.MODIFIED_FOLLOWING, D(2025, 5, 30)),  # would leave May
        (D(2025, 5, 31), BDC.PRECEDING, D(2025, 5, 30)),
        (D(2025, 11, 1), BDC.PRECEDING, D(2025, 10, 31)),
        (D(2025, 11, 1), BDC.MODIFIED_PRECEDING, D(2025, 11, 3)),  # would leave Nov
        (D(2025, 11, 1), BDC.UNADJUSTED, D(2025, 11, 1)),
        (D(2025, 6, 2), BDC.FOLLOWING, D(2025, 6, 2)),  # business day unchanged
    ],
)
def test_business_day_conventions(d: date, conv: BDC, expected: date) -> None:
    assert WEEKENDS_ONLY.adjust(d, conv) == expected


def test_holidays_and_custom_weekend() -> None:
    cal = HolidayCalendar.from_dates("XMAS", [D(2025, 12, 25), D(2025, 12, 26)])
    assert not cal.is_business_day(D(2025, 12, 25))
    assert cal.adjust(D(2025, 12, 25), BDC.FOLLOWING) == D(2025, 12, 29)  # skips Fri hol + weekend
    assert cal.adjust(D(2025, 12, 26), BDC.PRECEDING) == D(2025, 12, 24)
    assert cal.advance_business_days(D(2025, 12, 24), 1) == D(2025, 12, 29)
    assert cal.advance_business_days(D(2025, 12, 29), -1) == D(2025, 12, 24)
    assert cal.business_days_between(D(2025, 12, 22), D(2025, 12, 29)) == 3  # Mon-Wed
    gulf = HolidayCalendar.from_dates("FriSat", [], weekend=(4, 5))
    assert gulf.is_business_day(D(2025, 5, 31 - 6))  # Sunday 2025-05-25 is a business day
    assert gulf.adjust(D(2025, 5, 30), BDC.FOLLOWING) == D(2025, 6, 1)  # Fri -> Sun


def test_invalid_calendars_and_conventions() -> None:
    with pytest.raises(CalendarError):
        HolidayCalendar(weekend=frozenset(range(7)))
    with pytest.raises(CalendarError):
        HolidayCalendar(weekend=frozenset({7}))
    with pytest.raises(CalendarError):
        HolidayCalendar(holidays=frozenset({"2025-12-25"}))  # type: ignore[arg-type]
    with pytest.raises(ConventionError):
        BDC.parse("Nearest")
    assert BDC.parse("modified-following") is BDC.MODIFIED_FOLLOWING
    assert BDC.parse("MF") is BDC.MODIFIED_FOLLOWING


# --------------------------------------------------------------------------- #
# Regular schedules                                                            #
# --------------------------------------------------------------------------- #
def test_regular_semiannual_no_stub() -> None:
    s = generate_schedule(D(2020, 1, 15), D(2025, 1, 15), 2)
    assert len(s.unadjusted) == 11
    assert all(p.is_regular for p in s.periods)
    assert s.unadjusted[0] == D(2020, 1, 15) and s.unadjusted[-1] == D(2025, 1, 15)
    assert all(d.day == 15 and d.month in (1, 7) for d in s.unadjusted)
    # Accrual stays on the roll date; payment moves to the business day.
    p = next(p for p in s.periods if p.accrual_end == D(2022, 1, 15))
    assert p.payment_date == D(2022, 1, 17)
    assert sum(icma(p, s) for p in s.periods) == pytest.approx(5.0, abs=1e-14)


@pytest.mark.parametrize("rule", [Rule.BACKWARD, Rule.FORWARD])
@pytest.mark.parametrize(("f", "n"), [(1, 3), (2, 6), (4, 12), (12, 36)])
def test_frequencies_produce_expected_period_count(rule: Rule, f: int, n: int) -> None:
    s = generate_schedule(D(2024, 3, 10), D(2027, 3, 10), f, rule=rule, convention=U)
    assert len(s.periods) == n
    assert all(p.is_regular for p in s.periods)


# --------------------------------------------------------------------------- #
# Stubs                                                                        #
# --------------------------------------------------------------------------- #
def test_backward_short_front_stub() -> None:
    s = generate_schedule(D(2024, 3, 15), D(2027, 1, 15), 2, convention=U)
    assert s.unadjusted == (
        D(2024, 3, 15), D(2024, 7, 15), D(2025, 1, 15), D(2025, 7, 15),
        D(2026, 1, 15), D(2026, 7, 15), D(2027, 1, 15),
    )
    first = s.periods[0]
    assert not first.is_regular and all(p.is_regular for p in s.periods[1:])
    assert (first.ref_start, first.ref_end) == (D(2024, 1, 15), D(2024, 7, 15))
    assert icma(first, s) == pytest.approx(122 / 182 / 2, abs=1e-15)


def test_backward_long_front_stub() -> None:
    s = generate_schedule(D(2024, 3, 15), D(2027, 1, 15), 2, stub=StubType.LONG, convention=U)
    assert s.unadjusted[:3] == (D(2024, 3, 15), D(2025, 1, 15), D(2025, 7, 15))
    first = s.periods[0]
    assert not first.is_regular
    assert (first.ref_start, first.ref_end) == (D(2024, 7, 15), D(2025, 1, 15))
    # One full notional period + 122/182 of the one before it.
    assert icma(first, s) == pytest.approx((1 + 122 / 182) / 2, abs=1e-15)


def test_forward_short_and_long_back_stub() -> None:
    short = generate_schedule(D(2024, 1, 15), D(2026, 3, 15), 2, rule=Rule.FORWARD, convention=U)
    assert short.unadjusted == (
        D(2024, 1, 15), D(2024, 7, 15), D(2025, 1, 15), D(2025, 7, 15),
        D(2026, 1, 15), D(2026, 3, 15),
    )
    last = short.periods[-1]
    assert not last.is_regular
    assert (last.ref_start, last.ref_end) == (D(2026, 1, 15), D(2026, 7, 15))
    assert icma(last, short) == pytest.approx(59 / 181 / 2, abs=1e-15)

    long_ = generate_schedule(
        D(2024, 1, 15), D(2026, 3, 15), 2, rule=Rule.FORWARD, stub=StubType.LONG, convention=U
    )
    assert long_.unadjusted[-2:] == (D(2025, 7, 15), D(2026, 3, 15))
    last = long_.periods[-1]
    assert (last.ref_start, last.ref_end) == (D(2025, 7, 15), D(2026, 1, 15))
    assert icma(last, long_) == pytest.approx((1 + 59 / 181) / 2, abs=1e-15)


@pytest.mark.parametrize("stub", [StubType.SHORT, StubType.LONG])
def test_life_shorter_than_one_period_is_a_single_short_stub(stub: StubType) -> None:
    back = generate_schedule(D(2024, 3, 15), D(2024, 7, 15), 2, stub=stub, convention=U)
    assert back.unadjusted == (D(2024, 3, 15), D(2024, 7, 15))
    assert (back.periods[0].ref_start, back.periods[0].ref_end) == (D(2024, 1, 15), D(2024, 7, 15))
    fwd = generate_schedule(D(2024, 3, 15), D(2024, 7, 15), 2, stub=stub, rule=Rule.FORWARD, convention=U)
    assert (fwd.periods[0].ref_start, fwd.periods[0].ref_end) == (D(2024, 3, 15), D(2024, 9, 15))


def test_explicit_first_coupon_date() -> None:
    s = generate_schedule(D(2024, 3, 1), D(2026, 3, 15), 2, first_date=D(2024, 9, 15), convention=U)
    assert s.unadjusted == (
        D(2024, 3, 1), D(2024, 9, 15), D(2025, 3, 15), D(2025, 9, 15), D(2026, 3, 15),
    )
    p0 = s.periods[0]
    assert not p0.is_regular and (p0.ref_start, p0.ref_end) == (D(2024, 3, 15), D(2024, 9, 15))
    # Mar 1 -> Mar 15 lies in the quasi-period [2023-09-15, 2024-03-15] (182 days).
    assert icma(p0, s) == pytest.approx((1 + 14 / 182) / 2, abs=1e-15)


def test_explicit_next_to_last_date() -> None:
    s = generate_schedule(
        D(2024, 1, 15), D(2025, 10, 1), 2, rule=Rule.FORWARD,
        next_to_last_date=D(2025, 7, 15), convention=U,
    )
    assert s.unadjusted == (D(2024, 1, 15), D(2024, 7, 15), D(2025, 1, 15), D(2025, 7, 15), D(2025, 10, 1))
    last = s.periods[-1]
    assert (last.ref_start, last.ref_end) == (D(2025, 7, 15), D(2026, 1, 15))


# --------------------------------------------------------------------------- #
# End-of-month and Feb 29                                                      #
# --------------------------------------------------------------------------- #
def test_eom_rule_on_month_end_maturity() -> None:
    eom = generate_schedule(D(2028, 6, 30), D(2030, 6, 30), 2, eom=True, convention=U)
    assert eom.eom
    assert eom.unadjusted == (D(2028, 6, 30), D(2028, 12, 31), D(2029, 6, 30), D(2029, 12, 31), D(2030, 6, 30))
    plain = generate_schedule(D(2028, 6, 30), D(2030, 6, 30), 2, eom=False, convention=U)
    assert plain.unadjusted[1] == D(2028, 12, 30)
    assert all(p.is_regular for p in eom.periods + plain.periods)


def test_eom_flag_ignored_when_anchor_not_month_end() -> None:
    s = generate_schedule(D(2028, 6, 29), D(2030, 6, 29), 2, eom=True, convention=U)
    assert not s.eom
    assert s.unadjusted[1] == D(2028, 12, 29)


def test_feb29_maturity_semiannual_with_and_without_eom() -> None:
    eom = generate_schedule(D(2026, 2, 28), D(2028, 2, 29), 2, eom=True, convention=U)
    assert eom.unadjusted == (D(2026, 2, 28), D(2026, 8, 31), D(2027, 2, 28), D(2027, 8, 31), D(2028, 2, 29))
    plain = generate_schedule(D(2026, 2, 28), D(2028, 2, 29), 2, eom=False, convention=U)
    # Each date computed from the anchor, so Aug 29 never drifts to Aug 28.
    assert plain.unadjusted == (D(2026, 2, 28), D(2026, 8, 29), D(2027, 2, 28), D(2027, 8, 29), D(2028, 2, 29))
    assert all(p.is_regular for p in eom.periods + plain.periods)


def test_feb29_maturity_quarterly_eom() -> None:
    s = generate_schedule(D(2027, 2, 28), D(2028, 2, 29), 4, eom=True, convention=U)
    assert s.unadjusted == (D(2027, 2, 28), D(2027, 5, 31), D(2027, 8, 31), D(2027, 11, 30), D(2028, 2, 29))


def test_feb29_issue_forward_annual() -> None:
    s = generate_schedule(D(2024, 2, 29), D(2028, 2, 29), 1, rule=Rule.FORWARD, convention=U)
    assert s.unadjusted == (D(2024, 2, 29), D(2025, 2, 28), D(2026, 2, 28), D(2027, 2, 28), D(2028, 2, 29))
    assert all(p.is_regular for p in s.periods)


def test_monthly_forward_from_jan31_does_not_drift() -> None:
    s = generate_schedule(D(2024, 1, 31), D(2024, 6, 30), 12, rule=Rule.FORWARD, convention=U)
    # Without EOM: day 31 clamped per month, but never drifts down to 29.
    assert s.unadjusted == (
        D(2024, 1, 31), D(2024, 2, 29), D(2024, 3, 31), D(2024, 4, 30), D(2024, 5, 31), D(2024, 6, 30),
    )
    assert all(p.is_regular for p in s.periods)


# --------------------------------------------------------------------------- #
# Business-day adjustment within schedules                                     #
# --------------------------------------------------------------------------- #
def test_payment_adjustment_and_termination_convention() -> None:
    s = generate_schedule(D(2024, 5, 31), D(2025, 5, 31), 2, convention=BDC.MODIFIED_FOLLOWING, eom=True)
    assert s.unadjusted[-1] == D(2025, 5, 31)
    assert s.adjusted[-1] == D(2025, 5, 30)  # MF: Saturday, Following would leave May
    assert s.periods[-1].accrual_end == D(2025, 5, 31)  # accrual stays unadjusted
    t = generate_schedule(
        D(2024, 5, 31), D(2025, 5, 31), 2, convention=BDC.MODIFIED_FOLLOWING,
        termination_convention=BDC.UNADJUSTED, eom=True,
    )
    assert t.adjusted[-1] == D(2025, 5, 31)


def test_holiday_calendar_moves_payment() -> None:
    cal = HolidayCalendar.from_dates("XMAS", [D(2025, 12, 25), D(2025, 12, 26)])
    s = generate_schedule(D(2024, 12, 25), D(2026, 12, 25), 2, calendar=cal, convention=BDC.FOLLOWING)
    p = next(p for p in s.periods if p.accrual_end == D(2025, 12, 25))
    assert p.payment_date == D(2025, 12, 29)


def test_dates_collapsing_after_adjustment_rejected() -> None:
    cal = HolidayCalendar.from_dates("X", [D(2025, 1, 14), D(2025, 1, 15)])
    with pytest.raises(ScheduleError, match="collapse"):
        generate_schedule(D(2025, 1, 14), D(2025, 7, 15), 2, calendar=cal, convention=BDC.FOLLOWING)


# --------------------------------------------------------------------------- #
# Invalid input -> typed errors                                                #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("f", [0, 3, 6, 24, -2, True, 2.0])
def test_invalid_frequency(f) -> None:
    with pytest.raises(ScheduleError, match="frequency"):
        generate_schedule(D(2024, 1, 15), D(2026, 1, 15), f)


@pytest.mark.parametrize(
    ("eff", "mat", "kw"),
    [
        (D(2026, 1, 15), D(2026, 1, 15), {}),
        (D(2026, 1, 15), D(2024, 1, 15), {}),
        (D(2024, 1, 15), D(2026, 1, 15), {"first_date": D(2024, 1, 15)}),
        (D(2024, 1, 15), D(2026, 1, 15), {"first_date": D(2026, 2, 1)}),
        (D(2024, 1, 15), D(2026, 1, 15), {"next_to_last_date": D(2026, 1, 15)}),
        (D(2024, 1, 15), D(2026, 1, 15), {"first_date": D(2025, 1, 15), "next_to_last_date": D(2024, 7, 15)}),
    ],
)
def test_invalid_dates(eff: date, mat: date, kw: dict) -> None:
    with pytest.raises(ScheduleError):
        generate_schedule(eff, mat, 2, **kw)


def test_non_date_rejected() -> None:
    with pytest.raises(ScheduleError):
        generate_schedule("2024-01-15", D(2026, 1, 15), 2)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Invariants                                                                   #
# --------------------------------------------------------------------------- #
@given(
    effective=st.dates(min_value=D(1995, 1, 1), max_value=D(2060, 12, 31)),
    tenor_days=st.integers(min_value=1, max_value=365 * 30),
    f=st.sampled_from([1, 2, 4, 12]),
    rule=st.sampled_from(list(Rule)),
    stub=st.sampled_from(list(StubType)),
    eom=st.booleans(),
    conv=st.sampled_from(list(BDC)),
)
def test_schedule_invariants(effective, tenor_days, f, rule, stub, eom, conv) -> None:
    maturity = effective + timedelta(days=tenor_days)
    try:
        s = generate_schedule(effective, maturity, f, rule=rule, stub=stub, eom=eom, convention=conv)
    except ScheduleError as exc:
        # Only legitimate rejection: tiny stub whose ends adjust onto one day.
        assert "collapse" in str(exc) and conv is not BDC.UNADJUSTED
        return
    m = 12 // f

    # Endpoints and strict ordering, unadjusted and adjusted.
    assert s.unadjusted[0] == effective and s.unadjusted[-1] == maturity
    assert all(a < b for a, b in zip(s.unadjusted, s.unadjusted[1:]))
    assert all(a < b for a, b in zip(s.adjusted, s.adjusted[1:]))
    assert len(s.periods) == len(s.unadjusted) - 1

    # Adjustment lands on business days and respects the "modified" month rule.
    for raw, adj in zip(s.unadjusted, s.adjusted):
        if conv is BDC.UNADJUSTED:
            assert adj == raw
        else:
            assert WEEKENDS_ONLY.is_business_day(adj)
            assert abs((adj - raw).days) <= 3
            if conv in (BDC.MODIFIED_FOLLOWING, BDC.MODIFIED_PRECEDING):
                assert adj.month == raw.month

    # At most one irregular period, at the end dictated by the rule.
    irregular = [i for i, p in enumerate(s.periods) if not p.is_regular]
    assert len(irregular) <= 1
    if irregular:
        expected_pos = 0 if rule is Rule.BACKWARD else len(s.periods) - 1
        assert irregular == [expected_pos]

    # Roll dates sit exactly on the anchor's cycle (no clamping drift).
    anchor = maturity if rule is Rule.BACKWARD else effective
    sign = -1 if rule is Rule.BACKWARD else 1
    interior = list(s.unadjusted[1:-1])
    if rule is Rule.BACKWARD:
        interior.reverse()  # nearest to the anchor first
    for k, d in enumerate(interior, start=1):
        assert d == add_months(anchor, sign * k * m, s.eom)

    # ICMA lengths: regular = 1/f; short stub in (0, 1/f); long stub in
    # (1/f, 2/f). A long stub may be the only period (life of 1-2 periods);
    # a life shorter than one period can only be a short stub.
    for p in s.periods:
        yf = icma(p, s)
        if p.is_regular:
            assert yf == pytest.approx(1 / f, abs=1e-15)
        elif stub is StubType.LONG:
            assert 0 < yf < 2 / f
            if len(s.periods) > 1:
                assert yf > 1 / f
        else:
            assert 0 < yf < 1 / f


@given(
    effective=st.dates(min_value=D(1995, 1, 1), max_value=D(2060, 12, 31)),
    tenor_days=st.integers(min_value=1, max_value=365 * 30),
    f=st.sampled_from([1, 2, 4, 12]),
)
def test_schedule_is_deterministic(effective, tenor_days, f) -> None:
    maturity = effective + timedelta(days=tenor_days)
    first = generate_schedule(effective, maturity, f, convention=U)
    assert first == generate_schedule(effective, maturity, f, convention=U)
    assert hash(first) == hash(generate_schedule(effective, maturity, f, convention=U))
