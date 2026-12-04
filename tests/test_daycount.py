"""Day-count conventions: published golden values, edge cases, and properties.

Golden sources
- 30/360 ISDA (Bond Basis) and 30E/360: the ISDA worked examples for the 2006
  Definitions s4.16(f)/(g) ("30-360-2006ISDADefs.xls"), Examples 1-3.
- ACT/ACT ISDA and ACT/ACT ICMA: ISDA, "EMU and Market Conventions: Recent
  Developments" (1998), s4 worked examples (regular, short-first, long-first,
  short-final periods).
- 30/360 US: SIA Standard Securities Calculation Methods end-of-February rules
  (hand-derived; cross-checked against QuantLib in test_parity.py).
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from bondengine.dates import add_months, is_end_of_month
from bondengine.daycount import DayCount, day_count, period_year_fractions, year_fraction
from bondengine.errors import ConventionError
from strategies import bonds_and_settlements

D = date

# --------------------------------------------------------------------------- #
# ISDA 2006 30/360 worked examples: (start, end, bond_basis_days, 30E_days)    #
# --------------------------------------------------------------------------- #
ISDA_30_360_EXAMPLES = [
    # Example 1: no end-of-month dates
    (D(2006, 8, 20), D(2007, 2, 20), 180, 180),
    (D(2007, 2, 20), D(2007, 8, 20), 180, 180),
    (D(2007, 8, 20), D(2008, 2, 20), 180, 180),
    (D(2008, 2, 20), D(2008, 8, 20), 180, 180),
    (D(2008, 8, 20), D(2009, 2, 20), 180, 180),
    (D(2009, 2, 20), D(2009, 8, 20), 180, 180),
    # Example 2: end-of-February / 31st dates
    (D(2006, 8, 31), D(2007, 2, 28), 178, 178),
    (D(2007, 2, 28), D(2007, 8, 31), 183, 182),
    (D(2007, 8, 31), D(2008, 2, 29), 179, 179),
    (D(2008, 2, 29), D(2008, 8, 31), 182, 181),
    (D(2008, 8, 31), D(2009, 2, 28), 178, 178),
    (D(2009, 2, 28), D(2009, 8, 31), 183, 182),
    # Example 3: miscellaneous
    (D(2006, 1, 31), D(2006, 2, 28), 28, 28),
    (D(2006, 1, 30), D(2006, 2, 28), 28, 28),
    (D(2006, 2, 28), D(2006, 3, 3), 5, 5),
    (D(2006, 2, 14), D(2006, 2, 28), 14, 14),
    (D(2006, 9, 30), D(2006, 10, 31), 30, 30),
    (D(2006, 10, 31), D(2006, 11, 28), 28, 28),
    (D(2007, 8, 31), D(2008, 2, 28), 178, 178),
    (D(2008, 2, 28), D(2008, 8, 28), 180, 180),
    (D(2008, 2, 28), D(2008, 8, 30), 182, 182),
    (D(2008, 2, 28), D(2008, 8, 31), 183, 182),
    (D(2007, 2, 26), D(2008, 2, 28), 362, 362),
    (D(2007, 2, 26), D(2008, 2, 29), 363, 363),
    (D(2008, 2, 29), D(2009, 2, 28), 359, 359),
    (D(2008, 2, 28), D(2008, 3, 30), 32, 32),
    (D(2008, 2, 28), D(2008, 3, 31), 33, 32),
]


@pytest.mark.parametrize(("start", "end", "bond_basis", "_e"), ISDA_30_360_EXAMPLES)
def test_30_360_isda_bond_basis_golden(start: date, end: date, bond_basis: int, _e: int) -> None:
    assert day_count(start, end, DayCount.THIRTY_360_ISDA) == bond_basis
    assert year_fraction(start, end, DayCount.THIRTY_360_ISDA) == bond_basis / 360


@pytest.mark.parametrize(("start", "end", "_bb", "thirty_e"), ISDA_30_360_EXAMPLES)
def test_30e_360_golden(start: date, end: date, _bb: int, thirty_e: int) -> None:
    assert day_count(start, end, DayCount.THIRTY_E_360) == thirty_e
    assert year_fraction(start, end, DayCount.THIRTY_E_360) == thirty_e / 360


# --------------------------------------------------------------------------- #
# 30/360 US (SIA) -- end-of-February rules                                     #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("start", "end", "days"),
    [
        # Rule 1+2: both last-of-Feb -> both become 30.
        (D(2007, 2, 28), D(2008, 2, 29), 360),
        (D(2008, 2, 29), D(2009, 2, 28), 360),
        # Rule 2 then rule 3: D1 last-of-Feb -> 30, so D2=31 -> 30.
        (D(2007, 2, 28), D(2007, 8, 31), 180),
        (D(2008, 2, 29), D(2008, 8, 31), 180),
        # Feb 28 in a LEAP year is not end of month: no February rule.
        (D(2008, 2, 28), D(2008, 8, 31), 183),
        # D2 last-of-Feb but D1 not: D2 unchanged.
        (D(2006, 8, 31), D(2007, 2, 28), 178),
        (D(2007, 8, 31), D(2008, 2, 29), 179),
        # Plain 31st rules.
        (D(2006, 1, 31), D(2006, 3, 31), 60),
        (D(2006, 1, 15), D(2006, 3, 31), 76),
        (D(2006, 1, 30), D(2006, 3, 31), 60),
        # Ordinary dates behave like every 30/360 variant.
        (D(2006, 8, 20), D(2007, 2, 20), 180),
    ],
)
def test_30_360_us_sia_rules(start: date, end: date, days: int) -> None:
    assert day_count(start, end, DayCount.THIRTY_360_US) == days
    assert year_fraction(start, end, DayCount.THIRTY_360_US) == days / 360


# --------------------------------------------------------------------------- #
# ACT/360, ACT/365F                                                            #
# --------------------------------------------------------------------------- #
def test_act_360_and_act_365f() -> None:
    s, e = D(2024, 1, 15), D(2024, 7, 15)  # 182 days, leap year
    assert day_count(s, e, DayCount.ACT_360) == 182
    assert year_fraction(s, e, DayCount.ACT_360) == 182 / 360
    assert year_fraction(s, e, DayCount.ACT_365F) == 182 / 365
    # Whole leap year under ACT/365F is > 1: ACT/365F ignores leap days.
    assert year_fraction(D(2024, 1, 1), D(2025, 1, 1), DayCount.ACT_365F) == 366 / 365


# --------------------------------------------------------------------------- #
# ACT/ACT: ISDA "EMU and Market Conventions" (1998) worked examples            #
# --------------------------------------------------------------------------- #
# (start, end, ref_start, ref_end, frequency, isda, icma)
ACT_ACT_EXAMPLES = [
    # Regular semi-annual period spanning a year end.
    (D(2003, 11, 1), D(2004, 5, 1), D(2003, 11, 1), D(2004, 5, 1), 2,
     0.497724380567, 0.500000000000),
    # Short first calculation period, annual (first and second period).
    (D(1999, 2, 1), D(1999, 7, 1), D(1998, 7, 1), D(1999, 7, 1), 1,
     0.410958904110, 0.410958904110),
    (D(1999, 7, 1), D(2000, 7, 1), D(1999, 7, 1), D(2000, 7, 1), 1,
     1.001377348600, 1.000000000000),
    # Long first calculation period, semi-annual (first and second period).
    (D(2002, 8, 15), D(2003, 7, 15), D(2003, 1, 15), D(2003, 7, 15), 2,
     0.915068493151, 0.915760869565),
    (D(2003, 7, 15), D(2004, 1, 15), D(2003, 7, 15), D(2004, 1, 15), 2,
     0.504004790778, 0.500000000000),
    # Short final calculation period, semi-annual (penultimate and final).
    (D(1999, 7, 30), D(2000, 1, 30), D(1999, 7, 30), D(2000, 1, 30), 2,
     0.503892506924, 0.500000000000),
    (D(2000, 1, 30), D(2000, 6, 30), D(2000, 1, 30), D(2000, 7, 30), 2,
     0.415300546448, 0.417582417582),
]


# The 1998 paper publishes these to ~10 decimal places (e.g. 184/365 + 182/366
# = 1.00137734860394 is printed as 1.001377348600), so compare at 1e-10.
PUBLISHED_TOL = 1e-10


@pytest.mark.parametrize(("s", "e", "rs", "re", "f", "isda", "_icma"), ACT_ACT_EXAMPLES)
def test_act_act_isda_golden(s, e, rs, re, f, isda, _icma) -> None:
    assert year_fraction(s, e, DayCount.ACT_ACT_ISDA) == pytest.approx(isda, abs=PUBLISHED_TOL)


@pytest.mark.parametrize(("s", "e", "rs", "re", "f", "_isda", "icma"), ACT_ACT_EXAMPLES)
def test_act_act_icma_golden(s, e, rs, re, f, _isda, icma) -> None:
    got = year_fraction(s, e, DayCount.ACT_ACT_ICMA, ref_start=rs, ref_end=re, frequency=f)
    assert got == pytest.approx(icma, abs=PUBLISHED_TOL)


def test_act_act_isda_leap_day_and_year_boundaries() -> None:
    # Only Feb 29 itself: one day in a leap year.
    assert year_fraction(D(2024, 2, 28), D(2024, 3, 1), DayCount.ACT_ACT_ISDA) == 2 / 366
    # Crossing exactly at Jan 1 splits cleanly.
    assert year_fraction(D(2023, 12, 31), D(2024, 1, 2), DayCount.ACT_ACT_ISDA) == pytest.approx(
        1 / 365 + 1 / 366, abs=1e-15
    )
    # Whole calendar years are exactly 1 regardless of leap status.
    for y in (2023, 2024, 2100, 2000):
        assert year_fraction(D(y, 1, 1), D(y + 1, 1, 1), DayCount.ACT_ACT_ISDA) == 1.0
    # Multi-year span: full middle years counted as integers.
    assert year_fraction(D(2023, 7, 1), D(2026, 7, 1), DayCount.ACT_ACT_ISDA) == pytest.approx(
        184 / 365 + 1 + 1 + 181 / 365, abs=1e-14
    )


def test_act_act_icma_regular_period_is_exactly_one_over_frequency() -> None:
    for f, (s, e) in {
        1: (D(2023, 3, 1), D(2024, 3, 1)),
        2: (D(2024, 2, 29), D(2024, 8, 29)),
        4: (D(2024, 11, 30), D(2025, 2, 28)),
        12: (D(2024, 1, 31), D(2024, 2, 29)),
    }.items():
        assert year_fraction(s, e, DayCount.ACT_ACT_ICMA, ref_start=s, ref_end=e, frequency=f) == 1 / f


def test_act_act_icma_long_last_period() -> None:
    # Long back stub 2024-01-15 -> 2024-09-30, notional periods anchored on the
    # stub start: [Jan15, Jul15] full + Jul15..Sep30 of [Jul15, Jan15'25].
    got = year_fraction(
        D(2024, 1, 15), D(2024, 9, 30), DayCount.ACT_ACT_ICMA,
        ref_start=D(2024, 1, 15), ref_end=D(2024, 7, 15), frequency=2,
    )
    expected = (1 + 77 / 184) / 2
    assert got == pytest.approx(expected, abs=1e-15)


def test_act_act_icma_multi_period_front_stub_month_end_anchor_does_not_drift() -> None:
    # Front stub ending on Aug 31; second quasi-coupon date back from the
    # anchor must be Aug 31 again (not Aug 28 from stepping via Feb 28).
    s, e = D(2024, 7, 1), D(2025, 8, 31)
    rs = add_months(e, -6)  # 2025-02-28
    assert rs == D(2025, 2, 28)
    got = year_fraction(s, e, DayCount.ACT_ACT_ICMA, ref_start=rs, ref_end=e, frequency=2)
    # Quasi-coupon dates, all stepped from the Aug 31 anchor: 2024-02-29,
    # 2024-08-31, 2025-02-28, 2025-08-31. Two full periods plus the partial
    # 2024-07-01..2024-08-31 inside [2024-02-29, 2024-08-31].
    q0 = add_months(e, -18)
    assert q0 == D(2024, 2, 29)
    expected = (2 + (D(2024, 8, 31) - s).days / (D(2024, 8, 31) - q0).days) / 2
    assert got == pytest.approx(expected, abs=1e-15)


def test_icma_requires_reference_period_and_frequency() -> None:
    s, e = D(2024, 1, 15), D(2024, 7, 15)
    with pytest.raises(ConventionError):
        year_fraction(s, e, DayCount.ACT_ACT_ICMA, frequency=2)
    with pytest.raises(ConventionError):
        year_fraction(s, e, DayCount.ACT_ACT_ICMA, ref_start=s, ref_end=e)
    with pytest.raises(ConventionError):
        year_fraction(s, e, DayCount.ACT_ACT_ICMA, ref_start=s, ref_end=e, frequency=3)
    with pytest.raises(ConventionError):  # ref period is 6M but frequency says quarterly
        year_fraction(s, e, DayCount.ACT_ACT_ICMA, ref_start=s, ref_end=e, frequency=4)


# --------------------------------------------------------------------------- #
# Parsing                                                                      #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("30/360 US", DayCount.THIRTY_360_US),
        ("30u/360", DayCount.THIRTY_360_US),
        ("Bond Basis", DayCount.THIRTY_360_ISDA),
        ("30E/360", DayCount.THIRTY_E_360),
        ("Actual/360", DayCount.ACT_360),
        ("act/365 fixed", DayCount.ACT_365F),
        ("Actual/Actual ISDA", DayCount.ACT_ACT_ISDA),
        ("ACT/ACT ISMA", DayCount.ACT_ACT_ICMA),
        ("  act/act   icma ", DayCount.ACT_ACT_ICMA),
    ],
)
def test_parse(text: str, expected: DayCount) -> None:
    assert DayCount.parse(text) is expected


@pytest.mark.parametrize("text", ["30/360", "ACT/ACT", "Actual/Actual", "ACT/366", ""])
def test_parse_rejects_ambiguous_or_unknown(text: str) -> None:
    with pytest.raises(ConventionError):
        DayCount.parse(text)


def test_non_daycount_rejected() -> None:
    with pytest.raises(ConventionError):
        year_fraction(D(2024, 1, 1), D(2024, 2, 1), "ACT/360")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Properties                                                                   #
# --------------------------------------------------------------------------- #
dates = st.dates(min_value=D(1990, 1, 1), max_value=D(2080, 12, 31))
ACT_CONVENTIONS = [DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ISDA]
ALL_SIMPLE = ACT_CONVENTIONS + [DayCount.THIRTY_360_US, DayCount.THIRTY_360_ISDA, DayCount.THIRTY_E_360]


@given(dates, dates, dates, st.sampled_from(ACT_CONVENTIONS))
def test_act_conventions_are_additive_and_antisymmetric(a: date, b: date, c: date, dc: DayCount) -> None:
    ab = year_fraction(a, b, dc)
    assert year_fraction(b, a, dc) == -ab
    assert ab + year_fraction(b, c, dc) == pytest.approx(year_fraction(a, c, dc), abs=1e-12)


@given(dates, st.sampled_from(ALL_SIMPLE))
def test_same_date_is_zero(d: date, dc: DayCount) -> None:
    assert year_fraction(d, d, dc) == 0.0


@given(dates, dates, st.sampled_from(ALL_SIMPLE))
def test_monotone_non_negative_forward(a: date, b: date, dc: DayCount) -> None:
    assume(a <= b)
    assert year_fraction(a, b, dc) >= 0.0


@given(dates, st.integers(1, 30), st.sampled_from(ALL_SIMPLE[3:]))
def test_30_360_whole_years_on_safe_days(d: date, years: int, dc: DayCount) -> None:
    # Day <= 27 avoids month ends, where the SIA February rule legitimately
    # changes the count (Feb 28 2007 -> Feb 28 2008 is 358 days under 30/360 US).
    assume(d.day <= 27)
    e = add_months(d, 12 * years)
    assert year_fraction(d, e, dc) == years


@given(
    st.dates(min_value=D(1990, 1, 1), max_value=D(2080, 1, 1)),
    st.sampled_from([1, 2, 4, 12]),
    st.booleans(),
    st.integers(0, 10_000),
)
def test_icma_splits_a_regular_period_additively(s: date, f: int, eom: bool, cut: int) -> None:
    e = add_months(s, 12 // f, eom)
    x = s + timedelta(days=cut % ((e - s).days + 1))
    kw = dict(ref_start=s, ref_end=e, frequency=f, eom=eom)
    left = year_fraction(s, x, DayCount.ACT_ACT_ICMA, **kw)
    right = year_fraction(x, e, DayCount.ACT_ACT_ICMA, **kw)
    assert 0.0 <= left <= 1 / f and 0.0 <= right <= 1 / f
    assert left + right == pytest.approx(1 / f, abs=1e-15)


month_ends = st.builds(
    lambda y, m: add_months(D(y, m, 1), 1) - timedelta(days=1),
    st.integers(1990, 2080),
    st.integers(1, 12),
)


@given(month_ends)
def test_add_months_eom_keeps_month_end(d: date) -> None:
    assert is_end_of_month(d)
    for n in (1, 3, 6, 12, -6, -12):
        assert is_end_of_month(add_months(d, n, eom=True))


@settings(max_examples=200)
@given(bonds_and_settlements())
def test_period_fractions_match_scalar_exactly(case):
    bond, _ = case
    schedule = bond.schedule()
    periods = schedule.periods
    fast = period_year_fractions(
        [p.accrual_start for p in periods],
        [p.accrual_end for p in periods],
        bond.day_count,
        ref_starts=[p.ref_start for p in periods],
        ref_ends=[p.ref_end for p in periods],
        regular=[p.is_regular for p in periods],
        frequency=bond.frequency,
        eom=schedule.eom,
        roll_days=[p.roll_day for p in periods],
    )
    assert fast == [
        year_fraction(p.accrual_start, p.accrual_end, bond.day_count, ref_start=p.ref_start,
                      ref_end=p.ref_end, frequency=bond.frequency, eom=schedule.eom, roll_day=p.roll_day)
        for p in periods
    ]
