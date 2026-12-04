"""Stub reference periods must sit on the anchor's roll grid, including clamped month ends."""

from datetime import date

import pytest

from bondengine.cashflows import accrued_interest, cash_flows
from bondengine.daycount import DayCount
from bondengine.errors import ConvergenceError
from bondengine.pricing import yield_from_price
from bondengine.schedule import DateGenerationRule, StubType, generate_schedule
from helpers import make_bond

ICMA = DayCount.ACT_ACT_ICMA


def _bond(issue, maturity, **kw):
    return make_bond(issue=issue, maturity=maturity, day_count=ICMA, **kw)


def test_short_front_stub_ending_in_february_uses_31st_roll():
    bond = _bond(date(2024, 11, 15), date(2027, 8, 31))
    first = bond.schedule().periods[0]
    assert (first.ref_start, first.ref_end) == (date(2024, 8, 31), date(2025, 2, 28))
    assert accrued_interest(bond, date(2024, 12, 15)) == pytest.approx(3.0 * 30 / 181, abs=1e-12)


def test_long_front_stub_ending_in_february_uses_31st_roll():
    bond = _bond(date(2024, 7, 15), date(2027, 8, 31), stub=StubType.LONG)
    # quasi periods: 2024-02-29..2024-08-31 (184 days), then one whole period
    assert cash_flows(bond)[0].amount == pytest.approx(3.0 * (47 / 184 + 1), abs=1e-12)


def test_long_stub_earlier_quasi_dates_do_not_drift():
    bond = _bond(date(2024, 10, 15), date(2027, 5, 31), frequency=4, stub=StubType.LONG)
    # quasi periods: 2024-08-31..2024-11-30 (91 days), then one whole period
    assert cash_flows(bond)[0].amount == pytest.approx(1.5 * (46 / 91 + 1), abs=1e-12)


def test_leap_day_maturity_without_eom_keeps_roll_day_29():
    first = _bond(date(2026, 9, 15), date(2028, 2, 29)).schedule().periods[0]
    assert (first.ref_start, first.ref_end) == (date(2026, 8, 29), date(2027, 2, 28))


def test_eom_february_maturity_long_stub_from_28_august_is_not_regular():
    bond = _bond(date(2025, 8, 28), date(2027, 2, 28), eom=True, stub=StubType.LONG)
    assert not bond.schedule().periods[0].is_regular
    assert cash_flows(bond)[0].amount == pytest.approx(3.0 * (3 / 184 + 1), abs=1e-12)


def test_back_stub_starting_in_february_uses_31st_roll():
    last = generate_schedule(
        date(2024, 8, 31), date(2025, 4, 15), 2, rule=DateGenerationRule.FORWARD
    ).periods[-1]
    assert (last.ref_start, last.ref_end) == (date(2025, 2, 28), date(2025, 8, 31))


@pytest.mark.parametrize("frequency", [1, 2, 4, 12])
def test_unreachable_price_near_minus_frequency_raises_convergence_error(frequency):
    bond = make_bond(frequency=frequency)
    with pytest.raises(ConvergenceError):
        yield_from_price(bond, date(2034, 1, 13), 20_000.0)
