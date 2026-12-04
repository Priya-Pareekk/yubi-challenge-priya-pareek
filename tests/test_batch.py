"""Batch results are bit-identical to the single-bond path."""

import csv
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bondengine.batch import analyse_quotes, batch_prices, batch_yields, prepare_batch
from bondengine.cashflows import accrued_interest
from bondengine.cli import main
from bondengine.errors import ConvergenceError, PricingError, SettlementError
from bondengine.marketdata import load_market_data
from bondengine.pricing import clean_price, dirty_price, yield_from_price
from bondengine.risk import risk_measures
from helpers import make_bond
from strategies import bonds_and_settlements, yields

ROOT = Path(__file__).resolve().parents[1]
AS_OF, SETTLE = date(2026, 12, 4), date(2026, 12, 7)
RISK = ("dirty_price", "macaulay_duration", "modified_duration", "convexity", "dv01", "yield_elasticity")


def _assert_matches(bonds, settlement, prices):
    result = analyse_quotes(bonds, settlement, prices)
    for i, (bond, price) in enumerate(zip(bonds, prices)):
        y = yield_from_price(bond, settlement, price)
        single = risk_measures(bond, settlement, y)
        assert result.yields[i] == y
        assert result.accrued[i] == accrued_interest(bond, settlement)
        assert result.clean_price[i] == clean_price(bond, settlement, y)
        for name in RISK:
            assert getattr(result, name)[i] == getattr(single, name), name


def test_sample_data_matches_single_path_exactly():
    rows = load_market_data(ROOT / "data/sample_bonds.csv", ROOT / "data/sample_quotes.csv", AS_OF)
    assert len(rows) == 1000
    bonds = [b for _, b, _ in rows]
    assert {b.frequency for b in bonds} == {1, 2, 4, 12}
    assert len({b.day_count for b in bonds}) == 4
    assert any(b.eom for b in bonds)
    assert any(not b.schedule().periods[0].is_regular for b in bonds)
    _assert_matches(bonds, SETTLE, [q.clean_price for *_, q in rows])


@settings(max_examples=100)
@given(bonds_and_settlements(), st.lists(yields, min_size=1, max_size=5))
def test_batch_matches_single_property(case, ys):
    bond, settlement = case
    batch = prepare_batch([bond] * len(ys), settlement)
    clean, dirty = batch_prices(batch, ys)
    assert clean.tolist() == [clean_price(bond, settlement, y) for y in ys]
    assert dirty.tolist() == [dirty_price(bond, settlement, y) for y in ys]
    prices = clean.tolist()
    if min(prices) > 0:
        try:
            expected = [yield_from_price(bond, settlement, p) for p in prices]
        except ConvergenceError:
            with pytest.raises(ConvergenceError):
                batch_yields(batch, prices)
        else:
            assert batch_yields(batch, prices).tolist() == expected


def test_brent_fallback_bonds_match():
    bonds = [make_bond(), make_bond(maturity=date(2056, 1, 15)), make_bond(coupon_rate=0.0)]
    _assert_matches(bonds, SETTLE, [1.0, 900.0, 0.5])


def test_batch_order_does_not_change_results():
    bonds = [make_bond(), make_bond(frequency=4), make_bond(coupon_rate=0.01)]
    prices = [101.0, 95.0, 80.0]
    forward = analyse_quotes(bonds, SETTLE, prices)
    backward = analyse_quotes(bonds[::-1], SETTLE, prices[::-1])
    assert np.array_equal(forward.yields, backward.yields[::-1])
    assert np.array_equal(forward.convexity, backward.convexity[::-1])


def test_batch_rejects_bad_input():
    with pytest.raises(PricingError):
        analyse_quotes([make_bond()], SETTLE, [-1.0])
    with pytest.raises(PricingError):
        analyse_quotes([make_bond()], SETTLE, [100.0, 100.0])
    with pytest.raises(SettlementError):
        analyse_quotes([make_bond()], date(2040, 1, 1), [100.0])


def test_generator_reproduces_committed_bonds():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from generate_data import generate
    finally:
        sys.path.pop(0)
    bonds, quotes = generate()
    assert bonds == (ROOT / "data/sample_bonds.csv").read_text(encoding="utf-8")
    assert quotes.count("\n") == 1001


def test_cli_writes_outputs_and_records_rejects(tmp_path):
    (tmp_path / "b.csv").write_text(
        "bond_id,face,coupon_rate,frequency,issue_date,maturity_date,day_count\n"
        "LIVE,100,0.05,2,2024-01-15,2034-01-15,ACT/360\n"
        "DEAD,100,0.05,2,2020-01-15,2025-01-15,ACT/360\n",
        encoding="utf-8",
    )
    (tmp_path / "q.csv").write_text(
        "bond_id,quote_date,clean_price\nLIVE,2026-12-04,99\nDEAD,2026-12-04,99\n", encoding="utf-8"
    )
    out = tmp_path / "out"
    args = ["price", "--bonds", str(tmp_path / "b.csv"), "--quotes", str(tmp_path / "q.csv"), "--out", str(out)]
    assert main(args) == 0
    with open(out / "prices.csv", newline="", encoding="utf-8") as handle:
        assert [r["bond_id"] for r in csv.DictReader(handle)] == ["LIVE"]
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["counts"] == {"loaded": 2, "priced": 1, "rejected": 1}
    assert summary["rejects"][0]["error"] == "SettlementError"


def test_cli_missing_file_exits_nonzero(tmp_path):
    missing = str(tmp_path / "no.csv")
    assert main(["price", "--bonds", missing, "--quotes", missing, "--out", str(tmp_path)]) == 2
