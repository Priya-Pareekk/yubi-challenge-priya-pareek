"""Identical inputs give byte-identical output, within and across processes."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Runs the load -> price -> yield -> risk pipeline and prints the canonical output.
PIPELINE = """
import sys
from datetime import date
from bondengine import accrued_interest, load_market_data, risk_measures, yield_from_price

settle = date(2026, 3, 4)
lines = []
for bond_id, bond, quote in load_market_data(sys.argv[1], sys.argv[2], date(2026, 3, 3)):
    y = yield_from_price(bond, settle, quote.clean_price)
    r = risk_measures(bond, settle, y)
    values = (y, accrued_interest(bond, settle), r.dirty_price, r.macaulay_duration,
              r.modified_duration, r.convexity, r.dv01, r.yield_elasticity)
    lines.append(",".join([bond_id, *map(repr, values)]))
sys.stdout.write("\\n".join(lines))
"""


def _inputs(tmp_path):
    bonds = ["bond_id,face,coupon_rate,frequency,issue_date,maturity_date,day_count"]
    quotes = ["bond_id,quote_date,clean_price"]
    conventions = ["30/360 US", "ACT/360", "ACT/365F", "ACT/ACT ICMA"]
    for i in range(48):
        f = (1, 2, 4, 12)[i % 4]
        bonds.append(f"B{i:03d},100,{0.01 + i / 1000},{f},2024-01-15,{2028 + i % 20}-07-15,{conventions[i // 4 % 4]}")
        quotes.append(f"B{i:03d},2026-03-02,{90 + i / 3}")
    paths = tmp_path / "bonds.csv", tmp_path / "quotes.csv"
    for path, lines in zip(paths, (bonds, quotes)):
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [str(p) for p in paths]


def _digest(args, hash_seed):
    env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONPATH": str(ROOT / "src")}
    done = subprocess.run(
        [sys.executable, "-c", PIPELINE, *args], env=env, capture_output=True, check=True
    )
    assert done.stdout.count(b"B0") == 48
    return hashlib.sha256(done.stdout).hexdigest()


def test_same_inputs_same_sha256(tmp_path):
    args = _inputs(tmp_path)
    assert len({_digest(args, seed) for seed in ("0", "1", "12345")}) == 1
