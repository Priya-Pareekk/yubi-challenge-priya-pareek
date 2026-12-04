"""Generate synthetic bonds and quotes with a fixed seed.

Usage: python scripts/generate_data.py [--count 1000] [--out data]
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bondengine.dates import add_months, end_of_month  # noqa: E402
from bondengine.daycount import DayCount  # noqa: E402
from bondengine.errors import ScheduleError  # noqa: E402
from bondengine.instrument import FixedRateBond  # noqa: E402
from bondengine.pricing import clean_price  # noqa: E402
from bondengine.schedule import StubType  # noqa: E402

SEED = 20261204
AS_OF = date(2026, 12, 4)
SETTLEMENT = date(2026, 12, 7)
DAY_COUNTS = (DayCount.THIRTY_360_US, DayCount.ACT_360, DayCount.ACT_365F, DayCount.ACT_ACT_ICMA)
FREQUENCIES = (1, 2, 4, 12)


def _bond(rng: random.Random, i: int) -> FixedRateBond:
    frequency = FREQUENCIES[i % 4]
    eom = i % 5 == 0
    has_stub = i % 3 == 0
    while True:
        maturity = date(2027, 6, 1) + timedelta(days=rng.randrange(365 * 29))
        maturity = end_of_month(maturity) if eom else maturity.replace(day=min(maturity.day, 28))
        periods = (maturity.year - 2026) * frequency + rng.randrange(2, 12)
        issue = add_months(maturity, -periods * (12 // frequency), eom)
        if has_stub:
            issue += timedelta(days=rng.randrange(3, 25))
        if issue >= SETTLEMENT:
            continue
        try:
            return FixedRateBond(
                face=rng.choice((100.0, 1000.0, 100000.0)),
                coupon_rate=0.0 if i % 97 == 0 else rng.randrange(50, 1200) / 10000,
                frequency=frequency,
                issue=issue,
                maturity=maturity,
                day_count=DAY_COUNTS[(i // 4) % 4],
                eom=eom,
                stub=StubType.LONG if i % 6 == 0 else StubType.SHORT,
            )
        except ScheduleError:
            continue


def generate(count: int = 1000, seed: int = SEED) -> tuple[str, str]:
    """(bonds CSV, quotes CSV) text. Quote prices are clean, percent of par."""
    rng = random.Random(seed)
    bonds = ["bond_id,face,coupon_rate,frequency,issue_date,maturity_date,day_count,eom,stub"]
    quotes = ["bond_id,quote_date,clean_price"]
    for i in range(count):
        b = _bond(rng, i)
        bond_id = f"SYN{i:06d}"
        bonds.append(
            f"{bond_id},{b.face:g},{b.coupon_rate!r},{b.frequency},{b.issue},{b.maturity},"
            f"{b.day_count.value},{str(b.eom).lower()},{b.stub.value}"
        )
        price = clean_price(b, SETTLEMENT, rng.uniform(0.01, 0.14))
        quoted = AS_OF - timedelta(days=0 if i % 10 else 1)
        quotes.append(f"{bond_id},{quoted},{price:.6f}")
    return "\n".join(bonds) + "\n", "\n".join(quotes) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--out", type=Path, default=Path("data"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in zip(("sample_bonds.csv", "sample_quotes.csv"), generate(args.count)):
        (args.out / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.count} bonds to {args.out}")


if __name__ == "__main__":
    main()
