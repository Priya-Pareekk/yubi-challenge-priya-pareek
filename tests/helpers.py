from datetime import date

from bondengine.daycount import DayCount
from bondengine.instrument import FixedRateBond


def make_bond(**overrides) -> FixedRateBond:
    fields = dict(
        face=100.0,
        coupon_rate=0.06,
        frequency=2,
        issue=date(2024, 1, 15),
        maturity=date(2034, 1, 15),
        day_count=DayCount.THIRTY_360_US,
    )
    return FixedRateBond(**{**fields, **overrides})
