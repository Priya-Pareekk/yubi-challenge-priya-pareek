"""Cash flows, accrued interest and discounting times.

Accrual runs on unadjusted schedule dates; only payment dates move for
holidays. A coupon is ``face * coupon_rate * year_fraction(period)`` under the
bond's day count, so ACT/360 and ACT/365F coupons vary with period length.
A coupon falling on the settlement date belongs to the seller.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from itertools import accumulate

from bondengine.daycount import period_year_fractions, year_fraction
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
        roll_day=period.roll_day,
    )


def _check_settlement(bond: FixedRateBond, settlement: date) -> None:
    if not isinstance(settlement, date) or isinstance(settlement, datetime):
        raise SettlementError(f"settlement must be a datetime.date, got {settlement!r}")
    if settlement < bond.issue:
        raise SettlementError(f"settlement {settlement} is before issue {bond.issue}")
    if settlement >= bond.maturity:
        raise SettlementError(f"settlement {settlement} is not before maturity {bond.maturity}")


def _flow_table(bond: FixedRateBond) -> tuple[tuple[date, ...], tuple[float, ...], tuple[float, ...]]:
    """(accrual end dates, period year fractions, amounts in percent of par), built once per bond."""
    table = bond.flow_cache
    if table is None:
        schedule = bond.schedule()
        ends = tuple(p.accrual_end for p in schedule.periods)
        periods = schedule.periods
        fractions = tuple(
            period_year_fractions(
                [p.accrual_start for p in periods],
                ends,
                bond.day_count,
                ref_starts=[p.ref_start for p in periods],
                ref_ends=[p.ref_end for p in periods],
                regular=[p.is_regular for p in periods],
                frequency=bond.frequency,
                eom=schedule.eom,
                roll_days=[p.roll_day for p in periods],
            )
        )
        amounts = tuple(
            100.0 * bond.coupon_rate * full + (100.0 if end == bond.maturity else 0.0)
            for end, full in zip(ends, fractions)
        )
        table = (ends, fractions, amounts)
        object.__setattr__(bond, "flow_cache", table)
    return table


def cash_flows(bond: FixedRateBond) -> tuple[CashFlow, ...]:
    """All coupon and redemption flows from issue, in currency units, in date order.

    A zero-coupon bond has only the redemption flow.
    """
    periods = bond.schedule().periods
    flows: list[CashFlow] = []
    if bond.coupon_rate > 0:
        for p, full in zip(periods, _flow_table(bond)[1]):
            amount = bond.face * bond.coupon_rate * full
            flows.append(CashFlow(p.accrual_end, p.payment_date, amount, FlowType.COUPON))
    last = periods[-1]
    flows.append(CashFlow(last.accrual_end, last.payment_date, bond.face, FlowType.REDEMPTION))
    return tuple(flows)


def _current_period(bond: FixedRateBond, settlement: date) -> tuple[int, float]:
    """(index of the period containing ``settlement``, year fraction accrued in it)."""
    index = bisect_right(_flow_table(bond)[0], settlement)
    schedule = bond.schedule()
    period = schedule.periods[index]
    if settlement == period.accrual_start:
        return index, 0.0
    return index, _period_fraction(bond, schedule, period, settlement)


def _remaining(bond: FixedRateBond, index: int, accrued: float) -> tuple[list[float], list[float]]:
    _, fractions, amounts = _flow_table(bond)
    first = fractions[index] - accrued
    return list(accumulate(fractions[index + 1 :], initial=first)), list(amounts[index:])


def accrued_interest(bond: FixedRateBond, settlement: date) -> float:
    """Accrued interest at ``settlement`` as percent of par, under the bond's day count.

    Zero on a coupon date. Raises ``SettlementError`` outside [issue, maturity).
    """
    _check_settlement(bond, settlement)
    return 100.0 * bond.coupon_rate * _current_period(bond, settlement)[1]


def timed_flows(bond: FixedRateBond, settlement: date) -> tuple[TimedFlow, ...]:
    """Remaining flows (percent of par) with discounting times (years) from ``settlement``.

    The time to the end of the current period is its full year fraction less
    the accrued year fraction; each later period adds its own year fraction.
    Times use unadjusted dates (street convention). Raises ``SettlementError``
    outside [issue, maturity).
    """
    _check_settlement(bond, settlement)
    return tuple(map(TimedFlow, *_remaining(bond, *_current_period(bond, settlement))))


def flow_arrays(bond: FixedRateBond, settlement: date) -> tuple[list[float], list[float], float]:
    """(times in years, amounts in percent of par, accrued in percent of par)."""
    _check_settlement(bond, settlement)
    index, accrued = _current_period(bond, settlement)
    times, amounts = _remaining(bond, index, accrued)
    return times, amounts, 100.0 * bond.coupon_rate * accrued
