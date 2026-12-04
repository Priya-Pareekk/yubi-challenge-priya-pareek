import dataclasses
from datetime import date, datetime

import pytest

from bondengine.daycount import DayCount
from bondengine.errors import InstrumentError
from bondengine.instrument import FixedRateBond

GOOD = dict(
    face=1000.0,
    coupon_rate=0.05,
    frequency=2,
    issue=date(2024, 1, 15),
    maturity=date(2029, 1, 15),
    day_count=DayCount.THIRTY_360_US,
)


def test_valid_and_frozen():
    bond = FixedRateBond(**GOOD)
    assert len(bond.schedule().periods) == 10
    with pytest.raises(dataclasses.FrozenInstanceError):
        bond.face = 1.0


@pytest.mark.parametrize(
    "field,value",
    [
        ("face", -100.0),
        ("face", 0),
        ("face", float("nan")),
        ("face", "100"),
        ("coupon_rate", -0.01),
        ("coupon_rate", float("inf")),
        ("frequency", 3),
        ("frequency", 2.0),
        ("issue", datetime(2024, 1, 15)),
        ("maturity", date(2024, 1, 15)),
        ("day_count", "30/360 US"),
        ("calendar", None),
        ("eom", 1),
    ],
)
def test_invalid_input_raises_typed_error(field, value):
    with pytest.raises(InstrumentError):
        FixedRateBond(**{**GOOD, field: value})
