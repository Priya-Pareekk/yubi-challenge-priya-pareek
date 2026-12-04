"""Cash flows, accrued interest and discounting times.

Accrual runs on unadjusted schedule dates; only payment dates move for
holidays. A coupon is ``face * coupon_rate * year_fraction(period)`` under the
bond's day count, so ACT/360 and ACT/365F coupons vary with period length.
A coupon falling on the settlement date belongs to the seller.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

from bondengine.daycount import year_fraction
from bondengine.errors import SettlementError
from bondengine.instrument import FixedRateBond
from bondengine.schedule import Period, Schedule


class FlowType(str, Enum):
    """Kind of cash flow."""

    COUPON = "Coupon"
    REDEMPTION = "Redemption"


@dataclass(frozen=True, slots=True)
class CashFlow:
    """One payment. ``amount`` is in currency units of the bond's face."""

    accrual_end: date
    payment_date: date
    amount: float
    kind: FlowType


@dataclass(frozen=True, slots=True)
class TimedFlow:
    """A remaining payment for discounting.

    ``time`` is in years from settlement; ``amount`` is percent of par.
    """

    time: float
    amount: float


def _period_fraction(bond: FixedRateBond, schedule: Schedule, period: Period, end: date) -> float:
    """Year fraction (years) from the period's accrual start to ``end``."""
    return year_fraction(
        period.accrual_start,
        end,
        bond.day_count,
        ref_start=period.ref_start,
        ref_end=period.ref_end,
        frequency=bond.frequency,
        eom=schedule.eom,
    )


def _check_settlement(bond: FixedRateBond, settlement: date) -> None:
    if not isinstance(settlement, date) or isinstance(settlement, datetime):
        raise SettlementError(f"settlement must be a datetime.date, got {settlement!r}")
    if settlement < bond.issue:
        raise SettlementError(f"settlement {settlement} is before issue {bond.issue}")
    if settlement >= bond.maturity:
        raise SettlementError(f"settlement {settlement} is not before maturity {bond.maturity}")


def cash_flows(bond: FixedRateBond) -> tuple[CashFlow, ...]:
    """All coupon and redemption flows from issue, in currency units, in date order.

    A zero-coupon bond has only the redemption flow.
    """
    schedule = bond.schedule()
    flows: list[CashFlow] = []
    for p in schedule.periods:
        if bond.coupon_rate > 0:
            amount = bond.face * bond.coupon_rate * _period_fraction(bond, schedule, p, p.accrual_end)
            flows.append(CashFlow(p.accrual_end, p.payment_date, amount, FlowType.COUPON))
    last = schedule.periods[-1]
    flows.append(CashFlow(last.accrual_end, last.payment_date, bond.face, FlowType.REDEMPTION))
    return tuple(flows)


def _accrued(bond: FixedRateBond, schedule: Schedule, settlement: date) -> float:
    period = next(p for p in schedule.periods if settlement < p.accrual_end)
    if settlement == period.accrual_start:
        return 0.0
    return 100.0 * bond.coupon_rate * _period_fraction(bond, schedule, period, settlement)


def _remaining(bond: FixedRateBond, schedule: Schedule, settlement: date) -> tuple[list[float], list[float]]:
    times: list[float] = []
    amounts: list[float] = []
    time = 0.0
    for p in schedule.periods:
        if p.accrual_end <= settlement:
            continue
        full = _period_fraction(bond, schedule, p, p.accrual_end)
        coupon = 100.0 * bond.coupon_rate * full
        if p.accrual_start < settlement:
            time += full - _period_fraction(bond, schedule, p, settlement)
        else:
            time += full
        redemption = 100.0 if p.accrual_end == bond.maturity else 0.0
        times.append(time)
        amounts.append(coupon + redemption)
    return times, amounts


def accrued_interest(bond: FixedRateBond, settlement: date) -> float:
    """Accrued interest at ``settlement`` as percent of par, under the bond's day count.

    Zero on a coupon date. Raises ``SettlementError`` outside [issue, maturity).
    """
    _check_settlement(bond, settlement)
    return _accrued(bond, bond.schedule(), settlement)


def timed_flows(bond: FixedRateBond, settlement: date) -> tuple[TimedFlow, ...]:
    """Remaining flows (percent of par) with discounting times (years) from ``settlement``.

    The time to the end of the current period is its full year fraction less
    the accrued year fraction; each later period adds its own year fraction.
    Times use unadjusted dates (street convention). Raises ``SettlementError``
    outside [issue, maturity).
    """
    _check_settlement(bond, settlement)
    return tuple(map(TimedFlow, *_remaining(bond, bond.schedule(), settlement)))


def flow_arrays(bond: FixedRateBond, settlement: date) -> tuple[list[float], list[float], float]:
    """(times in years, amounts in percent of par, accrued in percent of par) from one schedule."""
    _check_settlement(bond, settlement)
    schedule = bond.schedule()
    times, amounts = _remaining(bond, schedule, settlement)
    return times, amounts, _accrued(bond, schedule, settlement)
