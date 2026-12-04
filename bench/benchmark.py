"""Latency and throughput benchmark. Writes results/benchmark.json and prints a table."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

from bondengine.batch import batch_risk, batch_yields, prepare_batch  # noqa: E402
from bondengine.marketdata import load_market_data  # noqa: E402
from bondengine.pricing import dirty_price, yield_from_price  # noqa: E402
from generate_data import AS_OF, SETTLEMENT  # noqa: E402

SIZES = (1_000, 10_000, 100_000)
SAMPLES = 5_000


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


def _latency(calls) -> dict[str, float]:
    elapsed = []
    for function, args in calls:
        start = time.perf_counter_ns()
        function(*args)
        elapsed.append((time.perf_counter_ns() - start) / 1000.0)
    p50, p95, p99 = np.percentile(elapsed, (50, 95, 99))
    return {"p50_us": round(float(p50), 1), "p95_us": round(float(p95), 1), "p99_us": round(float(p99), 1)}


def _throughput(bonds, prices, size: int) -> dict[str, float]:
    repeats = -(-size // len(bonds))
    universe, quotes = (bonds * repeats)[:size], (prices * repeats)[:size]
    t0 = time.perf_counter()
    batch = prepare_batch(universe, SETTLEMENT)  # no caching: every schedule is rebuilt
    t1 = time.perf_counter()
    batch_risk(batch, batch_yields(batch, quotes))
    t2 = time.perf_counter()
    return {
        "bonds": size,
        "prepare_s": round(t1 - t0, 3),
        "solve_and_risk_s": round(t2 - t1, 3),
        "bonds_per_sec": round(size / (t2 - t0)),
        "bonds_per_sec_prepared": round(size / (t2 - t1)),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    args = parser.parse_args()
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
            "price_from_yield": _latency(
                (dirty_price, (bonds[i % n], SETTLEMENT, solved[i % n])) for i in range(SAMPLES)
            ),
            "yield_from_price": _latency(
                (yield_from_price, (bonds[i % n], SETTLEMENT, prices[i % n])) for i in range(SAMPLES)
            ),
        },
        "batch": [_throughput(bonds, prices, size) for size in SIZES],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "benchmark.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    env = report["environment"]
    print(f"CPU: {env['cpu']} ({env['logical_cpus']} logical) | Python {env['python']} | NumPy {env['numpy']}")
    print(f"\n{'single bond':<20}{'p50 us':>10}{'p95 us':>10}{'p99 us':>10}")
    for name, v in report["latency"].items():
        print(f"{name:<20}{v['p50_us']:>10}{v['p95_us']:>10}{v['p99_us']:>10}")
    print(
        f"\n{'batch size':<12}{'prepare s':>11}{'solve+risk s':>14}"
        f"{'bonds/s total':>15}{'bonds/s prepared':>18}"
    )
    for r in report["batch"]:
        print(
            f"{r['bonds']:<12}{r['prepare_s']:>11}{r['solve_and_risk_s']:>14}"
            f"{r['bonds_per_sec']:>15,}{r['bonds_per_sec_prepared']:>18,}"
        )


if __name__ == "__main__":
    main()
