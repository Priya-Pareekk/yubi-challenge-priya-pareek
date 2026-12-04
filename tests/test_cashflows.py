from datetime import date

import pytest

from bondengine.cashflows import FlowType, accrued_interest, cash_flows, timed_flows
from bondengine.daycount import DayCount
from bondengine.errors import SettlementError
from bondengine.pricing import dirty_price
from helpers import make_bond


def test_coupons_and_redemption():
    flows = cash_flows(make_bond(face=1000.0))
    assert len(flows) == 21
    assert all(f.amount == pytest.approx(30.0) for f in flows[:-1])
    assert flows[-1].kind is FlowType.REDEMPTION and flows[-1].amount == 1000.0


def test_payment_date_adjusted_accrual_date_not():
    first = cash_flows(make_bond(issue=date(2024, 6, 15), maturity=date(2025, 6, 15)))[0]
    assert first.accrual_end == date(2024, 12, 15)  # Sunday
    assert first.payment_date == date(2024, 12, 16)


@pytest.mark.parametrize("convention", list(DayCount))
def test_accrued_zero_on_coupon_date(convention):
    bond = make_bond(day_count=convention)
    for period in bond.schedule().periods:
        assert accrued_interest(bond, period.accrual_start) == 0.0


@pytest.mark.parametrize(
    "convention,expected",
    [
        (DayCount.THIRTY_360_US, 6.0 * 90 / 360),
        (DayCount.ACT_360, 6.0 * 91 / 360),
        (DayCount.ACT_365F, 6.0 * 91 / 365),
        (DayCount.ACT_ACT_ICMA, 3.0 * 91 / 182),
    ],
)
def test_accrued_uses_bond_day_count(convention, expected):
    bond = make_bond(day_count=convention)
    assert accrued_interest(bond, date(2024, 4, 15)) == pytest.approx(expected, abs=1e-12)


def test_zero_coupon_has_only_redemption():
    assert [f.kind for f in cash_flows(make_bond(coupon_rate=0.0))] == [FlowType.REDEMPTION]


def test_coupon_on_settlement_date_excluded():
    flows = timed_flows(make_bond(), date(2024, 7, 15))
    assert len(flows) == 19 and flows[0].time == pytest.approx(0.5)


@pytest.mark.parametrize("settlement", [date(2024, 1, 14), date(2034, 1, 15), date(2040, 1, 1)])
def test_settlement_outside_life_rejected(settlement):
    with pytest.raises(SettlementError):
        accrued_interest(make_bond(), settlement)
    with pytest.raises(SettlementError):
        timed_flows(make_bond(), settlement)


def test_schedule_is_built_once_per_instance(monkeypatch):
    import dataclasses

    import bondengine.instrument as instrument

    bond = make_bond()
    clone = dataclasses.replace(bond)
    assert clone == bond and clone.schedule() is not bond.schedule()

    def rebuilt(*args, **kwargs):
        raise AssertionError("schedule rebuilt")

    monkeypatch.setattr(instrument, "generate_schedule", rebuilt)
    settlement = date(2026, 3, 4)
    first = dirty_price(bond, settlement, 0.05)
    assert bond.flow_cache is not None and clone.flow_cache is None
    assert dirty_price(bond, settlement, 0.05) == first == dirty_price(clone, settlement, 0.05)
