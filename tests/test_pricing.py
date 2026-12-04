from datetime import date

import pytest

from bondengine.cashflows import accrued_interest
from bondengine.daycount import DayCount
from bondengine.errors import ConvergenceError, PricingError
from bondengine.pricing import brent, clean_price, dirty_price, yield_from_price
from helpers import make_bond

MID = date(2026, 3, 3)


@pytest.mark.parametrize("convention", [DayCount.THIRTY_360_US, DayCount.ACT_ACT_ICMA])
@pytest.mark.parametrize("frequency", [1, 2, 4, 12])
def test_par_bond_on_coupon_date(convention, frequency):
    bond = make_bond(day_count=convention, frequency=frequency)
    assert clean_price(bond, date(2026, 1, 15), 0.06) == pytest.approx(100.0, abs=1e-10)


@pytest.mark.parametrize("y", [-0.01, 0.0, 0.045, 0.25])
def test_zero_coupon_closed_form(y):
    bond = make_bond(coupon_rate=0.0)
    expected = 100.0 / (1 + y / 2) ** 16
    assert dirty_price(bond, date(2026, 1, 15), y) == pytest.approx(expected, rel=1e-13)
    assert clean_price(bond, date(2026, 1, 15), y) == pytest.approx(expected, rel=1e-13)


def test_clean_plus_accrued_is_dirty():
    bond = make_bond()
    assert clean_price(bond, MID, 0.05) + accrued_interest(bond, MID) == pytest.approx(
        dirty_price(bond, MID, 0.05), abs=1e-10
    )


@pytest.mark.parametrize("y", [-0.02, 0.0, 0.03, 0.06, 0.4, 2.0])
@pytest.mark.parametrize("convention", list(DayCount))
def test_round_trip(y, convention):
    bond = make_bond(day_count=convention)
    price = clean_price(bond, MID, y)
    solved = yield_from_price(bond, MID, price)
    assert clean_price(bond, MID, solved) == pytest.approx(price, abs=1e-9)
    assert solved == pytest.approx(y, abs=1e-9)


def test_brent_fallback_matches_newton():
    bond = make_bond()
    newton = yield_from_price(bond, MID, 93.25)
    fallback = yield_from_price(bond, MID, 93.25, max_newton_iterations=0)
    assert fallback == pytest.approx(newton, abs=1e-11)


@pytest.mark.parametrize("price", [0.5, 5.0, 400.0])
def test_extreme_prices_solve(price):
    bond = make_bond()
    y = yield_from_price(bond, MID, price)
    assert clean_price(bond, MID, y) == pytest.approx(price, abs=1e-7)


def test_non_convergence_is_typed():
    with pytest.raises(ConvergenceError):
        yield_from_price(make_bond(), MID, 93.25, max_newton_iterations=0, max_brent_iterations=1)
    with pytest.raises(ConvergenceError):
        brent(lambda x: x * x + 1, -1.0, 1.0, 1e-12)


@pytest.mark.parametrize("price", [0.0, -1.0, float("nan"), float("inf")])
def test_bad_price_rejected(price):
    with pytest.raises(PricingError):
        yield_from_price(make_bond(), MID, price)


@pytest.mark.parametrize("y", [-2.0, float("nan")])
def test_bad_yield_rejected(y):
    with pytest.raises(PricingError):
        dirty_price(make_bond(), MID, y)
