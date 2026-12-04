"""Command line: ``python -m bondengine price --bonds ... --quotes ... --out ...``.

Malformed input files abort the run (exit 2). Well-formed bonds that cannot be
priced (e.g. matured at settlement) are listed under ``rejects``.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

from bondengine.batch import analyse_quotes
from bondengine.calendar import WEEKENDS_ONLY, BusinessDayConvention
from bondengine.errors import BondEngineError, InvalidValueError, MissingDataError
from bondengine.marketdata import DEFAULT_MAX_AGE_DAYS, load_market_data
from bondengine.pricing import yield_from_price
from bondengine.risk import risk_measures

PRICE_COLUMNS = (
    "bond_id", "settlement", "clean_price", "accrued", "dirty_price", "yield",
    "macaulay_duration", "modified_duration", "convexity", "dv01", "yield_elasticity",
)


def _latest_quote_date(path: Path) -> date:
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            return max(date.fromisoformat(row["quote_date"].strip()) for row in csv.DictReader(handle))
    except FileNotFoundError:
        raise MissingDataError(f"file not found: {path}") from None
    except (KeyError, ValueError, AttributeError, csv.Error) as exc:
        raise InvalidValueError(f"{path}: cannot determine as-of date: {exc}") from exc


def run_price(args: argparse.Namespace) -> int:
    """Price every quoted bond (percent of par) and write ``prices.csv`` and ``summary.json``."""
    started = time.perf_counter()
    as_of = args.as_of or _latest_quote_date(args.quotes)
    settlement = args.settlement or WEEKENDS_ONLY.adjust(
        as_of + timedelta(days=1), BusinessDayConvention.FOLLOWING
    )
    rows = load_market_data(args.bonds, args.quotes, as_of, args.max_age_days)
    loaded = len(rows)
    rejects: list[dict[str, str]] = []
    try:
        result = analyse_quotes([b for _, b, _ in rows], settlement, [q.clean_price for *_, q in rows])
    except BondEngineError:
        accepted = []
        for bond_id, bond, quote in rows:
            try:
                risk_measures(bond, settlement, yield_from_price(bond, settlement, quote.clean_price))
            except BondEngineError as exc:
                rejects.append({"bond_id": bond_id, "error": type(exc).__name__, "reason": str(exc)})
            else:
                accepted.append((bond_id, bond, quote))
        rows = accepted
        result = analyse_quotes([b for _, b, _ in rows], settlement, [q.clean_price for *_, q in rows])

    args.out.mkdir(parents=True, exist_ok=True)
    columns = [
        a.tolist()
        for a in (
            result.accrued, result.dirty_price, result.yields, result.macaulay_duration,
            result.modified_duration, result.convexity, result.dv01, result.yield_elasticity,
        )
    ]
    with open(args.out / "prices.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(PRICE_COLUMNS)
        for (bond_id, _, quote), *values in zip(rows, *columns):
            writer.writerow([bond_id, settlement.isoformat(), repr(quote.clean_price), *map(repr, values)])
    summary = {
        "as_of": as_of.isoformat(),
        "settlement": settlement.isoformat(),
        "counts": {"loaded": loaded, "priced": len(rows), "rejected": len(rejects)},
        "rejects": rejects,
        "run_time_seconds": round(time.perf_counter() - started, 4),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"priced {len(rows)}/{loaded} bonds, {len(rejects)} rejected -> {args.out}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    parser = argparse.ArgumentParser(prog="bondengine")
    commands = parser.add_subparsers(dest="command", required=True)
    price = commands.add_parser("price", help="yields and risk from clean-price quotes")
    price.add_argument("--bonds", type=Path, required=True)
    price.add_argument("--quotes", type=Path, required=True)
    price.add_argument("--out", type=Path, required=True)
    price.add_argument("--as-of", type=date.fromisoformat, help="default: latest quote date")
    price.add_argument("--settlement", type=date.fromisoformat, help="default: next weekday after as-of")
    price.add_argument("--max-age-days", type=int, default=DEFAULT_MAX_AGE_DAYS)
    price.set_defaults(handler=run_price)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except BondEngineError as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
