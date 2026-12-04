from datetime import date

import pytest

from bondengine.daycount import DayCount
from bondengine.pricing import dirty_price
from bondengine.risk import risk_measures
from helpers import make_bond

MID = date(2026, 3, 3)


@pytest.mark.parametrize("convention", list(DayCount))
@pytest.mark.parametrize("coupon", [0.0, 0.06])
def test_analytic_matches_finite_difference(convention, coupon):
    bond = make_bond(day_count=convention, coupon_rate=coupon)
    y, h = 0.052, 1e-5
    down, mid, up = (dirty_price(bond, MID, y + k * h) for k in (-1, 0, 1))
    r = risk_measures(bond, MID, y)
    assert r.modified_duration == pytest.approx((down - up) / (2 * h * mid), rel=1e-7)
    assert r.convexity == pytest.approx((down - 2 * mid + up) / (h * h * mid), rel=1e-4)
    assert r.dv01 == pytest.approx((dirty_price(bond, MID, y - 1e-4) - dirty_price(bond, MID, y + 1e-4)) / 2, rel=1e-5)


def test_relationships_and_elasticity():
    r = risk_measures(make_bond(), MID, 0.052)
    assert r.modified_duration == pytest.approx(r.macaulay_duration / 1.026)
    assert r.yield_elasticity == -r.modified_duration * 0.052
    assert r.convexity > 0


def test_zero_coupon_macaulay_is_maturity():
    r = risk_measures(make_bond(coupon_rate=0.0), date(2026, 1, 15), 0.05)
    assert r.macaulay_duration == pytest.approx(8.0, abs=1e-12)
