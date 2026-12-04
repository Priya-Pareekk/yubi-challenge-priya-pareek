"""Parity against QuantLib, used only as an independent reference implementation.

QuantLib is a test-only dependency. If it cannot be imported (e.g. a Windows
Application Control policy blocks its DLL), this module is skipped; the Docker
image runs it. Price, yield, accrued and duration must agree to 1e-8.
"""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import date, timedelta

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

if os.environ.get("REQUIRE_QUANTLIB"):  # set in Docker: a missing QuantLib must fail, not skip
    import QuantLib as ql
else:
    ql = pytest.importorskip("QuantLib", exc_type=ImportError)

from bondengine.cashflows import accrued_interest, timed_flows  # noqa: E402
from bondengine.daycount import DayCount, day_count, year_fraction  # noqa: E402
from bondengine.pricing import clean_price, yield_from_price  # noqa: E402
from bondengine.risk import risk_measures  # noqa: E402
from bondengine.schedule import StubType  # noqa: E402
from strategies import DAY_COUNTS, bonds_and_settlements, yields  # noqa: E402
from bondengine.schedule import DateGenerationRule as Rule  # noqa: E402
from bondengine.schedule import generate_schedule  # noqa: E402
from bondengine.calendar import BusinessDayConvention as BDC  # noqa: E402


def qd(d: date):
    return ql.Date(d.day, d.month, d.year)


def pyd(d) -> date:
    return date(d.year(), d.month(), d.dayOfMonth())


QL_DC = {
    DayCount.THIRTY_360_US: lambda: ql.Thirty360(ql.Thirty360.USA),
    DayCount.THIRTY_360_ISDA: lambda: ql.Thirty360(ql.Thirty360.BondBasis),
    DayCount.THIRTY_E_360: lambda: ql.Thirty360(ql.Thirty360.European),
    DayCount.ACT_360: lambda: ql.Actual360(),
    DayCount.ACT_365F: lambda: ql.Actual365Fixed(),
    DayCount.ACT_ACT_ISDA: lambda: ql.ActualActual(ql.ActualActual.ISDA),
}

dates = st.dates(min_value=date(1990, 1, 1), max_value=date(2080, 12, 31))
# Dense coverage of month ends / Feb, where the 30/360 variants differ.
month_endish = st.builds(
    lambda y, m, back: date(y, m, 1) + timedelta(days=31) - timedelta(days=(date(y, m, 1) + timedelta(days=31)).day + back),
    st.integers(1995, 2035), st.integers(1, 12), st.integers(0, 3),
)
any_date = st.one_of(dates, month_endish)


@given(any_date, any_date, st.sampled_from(sorted(QL_DC, key=lambda c: c.value)))
def test_daycount_parity(d1: date, d2: date, conv: DayCount) -> None:
    assume(d1 <= d2)
    ref = QL_DC[conv]()
    assert day_count(d1, d2, conv) == ref.dayCount(qd(d1), qd(d2))
    assert year_fraction(d1, d2, conv) == pytest.approx(ref.yearFraction(qd(d1), qd(d2)), abs=1e-14)


@given(
    effective=st.dates(min_value=date(1995, 1, 1), max_value=date(2060, 12, 31)),
    tenor_days=st.integers(min_value=20, max_value=365 * 30),
    f=st.sampled_from([1, 2, 4, 12]),
    rule=st.sampled_from(list(Rule)),
    eom=st.booleans(),
)
def test_schedule_parity_unadjusted(effective, tenor_days, f, rule, eom) -> None:
    maturity = effective + timedelta(days=tenor_days)
    ours = generate_schedule(effective, maturity, f, rule=rule, eom=eom, convention=BDC.UNADJUSTED)
    theirs = ql.Schedule(
        qd(effective), qd(maturity), ql.Period(f), ql.NullCalendar(),
        ql.Unadjusted, ql.Unadjusted,
        ql.DateGeneration.Backward if rule is Rule.BACKWARD else ql.DateGeneration.Forward,
        eom,
    )
    assert list(ours.unadjusted) == [pyd(d) for d in theirs]


@given(
    effective=st.dates(min_value=date(1995, 1, 1), max_value=date(2060, 12, 31)),
    tenor_days=st.integers(min_value=20, max_value=365 * 30),
    f=st.sampled_from([1, 2, 4, 12]),
    rule=st.sampled_from(list(Rule)),
    long_stub=st.booleans(),
    cut=st.integers(0, 10_000),
)
def test_icma_parity_on_schedule_periods(effective, tenor_days, f, rule, long_stub, cut) -> None:
    maturity = effective + timedelta(days=tenor_days)
    # Roll days <= 28: QuantLib steps quasi-coupon dates iteratively from the
    # reference start (Aug 31 -> Feb 28 -> Aug 28) whereas we step from the
    # anchor (-> Aug 31); the two legitimately differ only for 29th-31st rolls.
    assume(maturity.day <= 28 and effective.day <= 28)
    s = generate_schedule(
        effective, maturity, f, rule=rule, convention=BDC.UNADJUSTED,
        stub=StubType.LONG if long_stub else StubType.SHORT,
    )
    ref = ql.ActualActual(ql.ActualActual.ISMA)
    for p in s.periods:
        x = p.accrual_start + timedelta(days=cut % ((p.accrual_end - p.accrual_start).days + 1))
        for a, b in ((p.accrual_start, p.accrual_end), (p.accrual_start, x)):
            ours = year_fraction(
                a, b, DayCount.ACT_ACT_ICMA, ref_start=p.ref_start, ref_end=p.ref_end, frequency=f
            )
            theirs = ref.yearFraction(qd(a), qd(b), qd(p.ref_start), qd(p.ref_end))
            assert ours == pytest.approx(theirs, abs=1e-14)


QL_BOND_DC = {
    DayCount.THIRTY_360_US: lambda: ql.Thirty360(ql.Thirty360.USA),
    DayCount.ACT_360: lambda: ql.Actual360(),
    DayCount.ACT_365F: lambda: ql.Actual365Fixed(),
    DayCount.ACT_ACT_ICMA: lambda: ql.ActualActual(ql.ActualActual.ISMA),
}


def _ql_bond(bond):
    schedule = ql.Schedule(
        qd(bond.issue), qd(bond.maturity), ql.Period(bond.frequency), ql.NullCalendar(),
        ql.Unadjusted, ql.Unadjusted, ql.DateGeneration.Backward, bond.eom,
    )
    dc = QL_BOND_DC[bond.day_count]()
    return ql.FixedRateBond(0, 100.0, schedule, [bond.coupon_rate], dc, ql.Unadjusted, 100.0, qd(bond.issue)), dc


# Roll days <= 28 and short stubs: see test_icma_parity_on_schedule_periods.
@pytest.mark.parametrize("convention", DAY_COUNTS, ids=lambda c: c.value)
@given(case=bonds_and_settlements(max_roll_day=28, min_coupon=0.001), y=yields)
def test_pricing_parity(convention, case, y) -> None:
    drawn, settle = case
    bond = replace(drawn, day_count=convention, stub=StubType.SHORT, eom=False,
                   business_day_convention=BDC.UNADJUSTED)
    assume(timed_flows(bond, settle)[-1].time > 0)
    other, dc = _ql_bond(bond)
    when = qd(settle)
    ql.Settings.instance().evaluationDate = when
    rate = ql.InterestRate(y, dc, ql.Compounded, bond.frequency)

    price = clean_price(bond, settle, y)
    assert accrued_interest(bond, settle) == pytest.approx(other.accruedAmount(when), abs=1e-8)
    assert price == pytest.approx(ql.BondFunctions.cleanPrice(other, rate, when), abs=1e-8)

    solved = ql.BondFunctions.bondYield(
        other, ql.BondPrice(price, ql.BondPrice.Clean), dc, ql.Compounded, bond.frequency,
        when, 1e-14, 1000, 0.05,
    )
    assert yield_from_price(bond, settle, price) == pytest.approx(solved, abs=1e-8)

    risk = risk_measures(bond, settle, y)
    for kind, ours in ((ql.Duration.Modified, risk.modified_duration),
                       (ql.Duration.Macaulay, risk.macaulay_duration)):
        assert ours == pytest.approx(ql.BondFunctions.duration(other, rate, kind, when), abs=1e-8)
