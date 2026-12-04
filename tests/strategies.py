"""Hypothesis strategies shared by the invariant and parity tests."""

from datetime import date, timedelta

from hypothesis import assume, reject
from hypothesis import strategies as st

from bondengine.cashflows import timed_flows
from bondengine.daycount import DayCount
from bondengine.errors import ScheduleError
from bondengine.instrument import FixedRateBond
from bondengine.schedule import StubType

DAY_COUNTS = (DayCount.THIRTY_360_US, DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ICMA)

yields = st.floats(min_value=-0.01, max_value=0.25)


@st.composite
def bonds_and_settlements(draw, max_roll_day: int = 31, min_coupon: float = 0.0):
    """A random valid bond and a settlement date in [issue, maturity - 7 days]."""
    issue = draw(st.dates(min_value=date(2000, 1, 1), max_value=date(2045, 12, 31)))
    maturity = issue + timedelta(days=draw(st.integers(30, 365 * 30)))
    assume(issue.day <= max_roll_day and maturity.day <= max_roll_day)
    try:
        bond = FixedRateBond(
            face=draw(st.sampled_from([100.0, 1000.0, 1_000_000.0])),
            coupon_rate=draw(st.one_of(st.just(min_coupon), st.floats(min_value=max(min_coupon, 1e-4), max_value=0.20))),
            frequency=draw(st.sampled_from([1, 2, 4, 12])),
            issue=issue,
            maturity=maturity,
            day_count=draw(st.sampled_from(DAY_COUNTS)),
            eom=draw(st.booleans()),
            stub=draw(st.sampled_from(list(StubType))),
        )
    except ScheduleError as exc:
        # Documented rejection: a tiny stub whose ends adjust onto one business day.
        assert "collapse" in str(exc)
        reject()
    life = (maturity - issue).days
    settlement = issue + timedelta(days=draw(st.integers(0, life - 7)))
    # 30/360 can measure the last few days as zero time; price is then flat in yield.
    assume(timed_flows(bond, settlement)[-1].time > 0)
    return bond, settlement
