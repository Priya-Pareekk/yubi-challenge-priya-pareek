"""Property-based invariants over random valid fixed-rate bonds."""

from __future__ import annotations

import math
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bondengine.cashflows import accrued_interest, timed_flows
from bondengine.daycount import DayCount
from bondengine.pricing import clean_price, dirty_price, yield_from_price
from bondengine.risk import risk_measures
from strategies import DAY_COUNTS, bonds_and_settlements, yields

cases = bonds_and_settlements()


def _current_period(bond, settlement):
    return next(p for p in bond.schedule().periods if settlement < p.accrual_end)


@given(cases, yields)
def test_clean_plus_accrued_equals_dirty(case, y):
    bond, settle = case
    total = clean_price(bond, settle, y) + accrued_interest(bond, settle)
    assert total == pytest.approx(dirty_price(bond, settle, y), abs=1e-10)


@given(cases, yields)
def test_dirty_equals_sum_of_discounted_flows(case, y):
    bond, settle = case
    f = bond.frequency
    total = sum(c.amount / (1.0 + y / f) ** (f * c.time) for c in timed_flows(bond, settle))
    assert dirty_price(bond, settle, y) == pytest.approx(total, rel=1e-12, abs=1e-10)


@given(cases, yields)
def test_price_yield_price_round_trip(case, y):
    bond, settle = case
    price = clean_price(bond, settle, y)
    solved = yield_from_price(bond, settle, price)
    assert clean_price(bond, settle, solved) == pytest.approx(price, abs=1e-9)


@given(cases, yields, st.floats(min_value=1e-6, max_value=0.05))
def test_price_strictly_decreasing_in_yield(case, y, bump):
    bond, settle = case
    assert dirty_price(bond, settle, y + bump) < dirty_price(bond, settle, y)


@given(cases, yields)
def test_convexity_and_duration_positive(case, y):
    bond, settle = case
    risk = risk_measures(bond, settle, y)
    assert risk.convexity > 0
    assert risk.modified_duration > 0
    assert risk.dv01 > 0


@given(cases)
def test_accrued_within_one_coupon(case):
    bond, settle = case
    period = _current_period(bond, settle)
    # Coupon of the current period, percent of par, from the first remaining flow.
    first = timed_flows(bond, settle)[0]
    coupon = first.amount - (100.0 if period.accrual_end == bond.maturity else 0.0)
    accrued = accrued_interest(bond, settle)
    assert accrued >= 0
    if bond.coupon_rate == 0:
        assert accrued == 0
    elif bond.day_count is DayCount.THIRTY_360_US:
        # 30/360 can count the 30th -> 31st as zero days, so the day before a
        # coupon date may already have accrued the whole coupon.
        assert accrued <= coupon + 1e-12
    else:
        assert accrued < coupon


@given(cases)
def test_accrued_is_zero_on_coupon_dates(case):
    bond, settle = case
    assert accrued_interest(bond, _current_period(bond, settle).accrual_start) == 0.0


@given(cases, yields)
def test_analytic_risk_matches_finite_differences(case, y):
    bond, settle = case
    risk = risk_measures(bond, settle, y)
    p0 = risk.dirty_price
    h = 1e-6
    slope = (dirty_price(bond, settle, y + h) - dirty_price(bond, settle, y - h)) / (2 * h)
    assert risk.modified_duration == pytest.approx(-slope / p0, rel=1e-6, abs=1e-6)
    h = 1e-4
    second = (dirty_price(bond, settle, y + h) - 2 * p0 + dirty_price(bond, settle, y - h)) / h**2
    assert risk.convexity == pytest.approx(second / p0, rel=1e-5, abs=1e-5)
    assert risk.dv01 == pytest.approx(risk.modified_duration * p0 * 1e-4, rel=1e-12)
    assert risk.yield_elasticity == pytest.approx(-risk.modified_duration * y, rel=1e-12)


# Roll days <= 27: under 30/360 US a 28 Feb roll date counts as the 30th, so the
# following period is not exactly 1/frequency and the bond is not exactly par.
@given(
    day_count=st.sampled_from([DayCount.THIRTY_360_US, DayCount.ACT_ACT_ICMA]),
    frequency=st.sampled_from([1, 2, 4, 12]),
    rate=st.floats(min_value=0.0, max_value=0.25),
    start=st.dates(min_value=date(2000, 1, 1), max_value=date(2040, 12, 28)).filter(lambda d: d.day <= 27),
    periods=st.integers(1, 60),
)
def test_par_when_coupon_equals_yield_on_coupon_date(day_count, frequency, rate, start, periods):
    from bondengine.dates import add_months
    from helpers import make_bond

    bond = make_bond(
        day_count=day_count, frequency=frequency, coupon_rate=rate,
        issue=start, maturity=add_months(start, periods * 12 // frequency),
    )
    assert clean_price(bond, start, rate) == pytest.approx(100.0, abs=1e-9)


@given(cases, yields)
def test_zero_coupon_closed_form(case, y):
    from dataclasses import replace

    bond, settle = case
    zero = replace(bond, coupon_rate=0.0)
    f = zero.frequency
    time = timed_flows(zero, settle)[-1].time
    expected = 100.0 * math.exp(-f * time * math.log1p(y / f))
    assert dirty_price(zero, settle, y) == pytest.approx(expected, rel=1e-13)


def test_all_four_day_counts_are_generated():
    assert set(DAY_COUNTS) == {
        DayCount.THIRTY_360_US, DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ICMA,
    }


def test_thirty_360_accrues_full_coupon_the_day_before_a_31st():
    from helpers import make_bond

    bond = make_bond(issue=date(2025, 1, 31), maturity=date(2027, 7, 31))
    assert accrued_interest(bond, date(2025, 7, 30)) == pytest.approx(3.0, abs=1e-12)
    assert accrued_interest(bond, date(2025, 7, 31)) == 0.0
