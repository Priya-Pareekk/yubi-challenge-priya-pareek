"""Latency and throughput benchmark. Writes results/benchmark.json and prints a table."""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import sys
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from bondengine.batch import batch_risk, batch_yields, prepare_batch  # noqa: E402
from bondengine.marketdata import load_market_data  # noqa: E402
from bondengine.pricing import dirty_price, yield_from_price  # noqa: E402
from generate_data import AS_OF, SETTLEMENT  # noqa: E402

SIZES = (1_000, 10_000)
SAMPLES = 5_000
QUICK_SIZES = (1_000,)
QUICK_SAMPLES = 500


def _cpu() -> str:
    try:
        if sys.platform == "win32":
            import winreg

            key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def _fresh(bonds, size: int) -> list:
    """``size`` distinct instances (cycling the sample terms), none with a filled cash-flow cache."""
    return [replace(bonds[i % len(bonds)]) for i in range(size)]


def _percentiles(function, calls) -> dict[str, float]:
    elapsed = []
    gc.collect()
    gc.disable()
    try:
        for args in calls:
            start = time.perf_counter_ns()
            function(*args)
            elapsed.append((time.perf_counter_ns() - start) / 1000.0)
    finally:
        gc.enable()
    p50, p95, p99 = np.percentile(elapsed, (50, 95, 99))
    return {"p50_us": round(float(p50), 1), "p95_us": round(float(p95), 1), "p99_us": round(float(p99), 1)}


def _latency(function, bonds, values, samples: int) -> dict[str, dict[str, float]]:
    """Cold: first call on a new instance. Warm: repeat calls after a warm-up pass."""
    n = len(bonds)
    cold = [(b, SETTLEMENT, values[i % n]) for i, b in enumerate(_fresh(bonds, samples))]
    warm = [(bonds[i % n], SETTLEMENT, values[i % n]) for i in range(samples)]
    result = {"cold": _percentiles(function, cold)}
    for args in warm[:n]:
        function(*args)
    result["warm"] = _percentiles(function, warm)
    return result


def _throughput(bonds, prices, size: int) -> dict[str, float]:
    quotes = [prices[i % len(prices)] for i in range(size)]
    t0 = time.perf_counter()
    universe = _fresh(bonds, size)  # validation and schedule generation happen here
    construct = time.perf_counter() - t0
    row = {"bonds": size, "construct_s": round(construct, 3)}
    for phase in ("cold", "warm"):
        t0 = time.perf_counter()
        batch = prepare_batch(universe, SETTLEMENT)
        t1 = time.perf_counter()
        batch_risk(batch, batch_yields(batch, quotes))
        t2 = time.perf_counter()
        row[f"{phase}_prepare_s"] = round(t1 - t0, 3)
        row[f"{phase}_solve_risk_s"] = round(t2 - t1, 3)
        row[f"{phase}_bonds_per_sec"] = round(size / (t2 - t0))
        if phase == "cold":
            row["end_to_end_bonds_per_sec"] = round(size / (construct + t2 - t0))
    return row


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    parser.add_argument("--sizes", type=int, nargs="+", default=list(SIZES))
    parser.add_argument("--quick", action="store_true", help="1k bonds and fewer latency samples")
    args = parser.parse_args()
    sizes = list(QUICK_SIZES) if args.quick else args.sizes
    samples = QUICK_SAMPLES if args.quick else SAMPLES
    rows = load_market_data(ROOT / "data/sample_bonds.csv", ROOT / "data/sample_quotes.csv", AS_OF)
    bonds = [b for _, b, _ in rows]
    prices = [q.clean_price for *_, q in rows]
    solved = [yield_from_price(b, SETTLEMENT, p) for b, p in zip(bonds, prices)]
    n = len(bonds)
    report = {
        "environment": {
            "cpu": _cpu(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "platform": platform.platform(),
        },
        "latency": {
            "price_from_yield": _latency(dirty_price, bonds, solved, samples),
            "yield_from_price": _latency(yield_from_price, bonds, prices, samples),
        },
        "batch": [_throughput(bonds, prices, size) for size in sizes],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "benchmark.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    env = report["environment"]
    print(f"CPU: {env['cpu']} ({env['logical_cpus']} logical) | Python {env['python']} | NumPy {env['numpy']}")
    print(f"\n{'single bond (us)':<20}{'state':<7}{'p50':>9}{'p95':>9}{'p99':>9}")
    for name, states in report["latency"].items():
        for state, v in states.items():
            print(f"{name:<20}{state:<7}{v['p50_us']:>9}{v['p95_us']:>9}{v['p99_us']:>9}")
    print(
        f"\n{'batch':<8}{'state':<7}{'construct s':>12}{'prepare s':>11}{'solve+risk s':>14}"
        f"{'bonds/s':>10}{'bonds/s incl. construct':>25}"
    )
    for r in report["batch"]:
        for state in ("cold", "warm"):
            cold = state == "cold"
            print(
                f"{r['bonds']:<8}{state:<7}{r['construct_s'] if cold else '-':>12}"
                f"{r[f'{state}_prepare_s']:>11}{r[f'{state}_solve_risk_s']:>14}"
                f"{r[f'{state}_bonds_per_sec']:>10,}"
                f"{format(r['end_to_end_bonds_per_sec'], ',') if cold else '-':>25}"
            )


if __name__ == "__main__":
    main()
