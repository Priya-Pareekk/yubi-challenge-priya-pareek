# bondengine: High-Precision Fixed-Rate Bond Pricing Engine

A deterministic Python 3.11 engine for Yubi Challenge Problem 1. It reads term sheets and clean-price quotes from CSV, validates them, applies each bond's market conventions (day count, business-day adjustment, stubs, end-of-month rule), builds cash flows, solves yields, and reports clean and dirty price, accrued interest, Macaulay and modified duration, convexity, DV01 and yield elasticity. It is available as a CLI, a vectorised batch engine and a small web UI, and is checked by example, property-based and QuantLib parity tests.

Yields and coupon rates are annual decimals (0.05 = 5%); prices, accrued interest and DV01 are percent of par. Yield elasticity is `(dP/P)/(dy/y) = -ModifiedDuration x y`.

## Quick start

Requires Docker and GNU make for `make run` and `make ui`.

| Command | What it does |
|---|---|
| `make run` | Builds the core image and runs the whole pipeline; outputs land in `results/` |
| `make ui` | Builds the UI image, runs the API tests, serves the web UI at http://localhost:8000 |
| `make venv` | Creates `.venv` with the pinned dev dependencies (needed once for local targets) |
| `make local` | Runs tests, data generation, pricing and benchmark on the local interpreter |
| `make bench-full` | Local benchmark at 1k, 10k and 100k bonds |

### Without make (Docker only)

- Pipeline (same as `make run`): `docker build -t bondengine .` then `docker run --rm bondengine` (results stay inside the container; add `-v "$(pwd)/results:/app/results"` on Linux/macOS or `-v "${PWD}/results:/app/results"` in PowerShell to keep them).
- Web UI (same as `make ui`): `docker build --target ui -t bondengine-ui .` then `docker run --rm -p 8000:8000 bondengine-ui`, open http://localhost:8000.

Pricing your own files:

```bash
PYTHONPATH=src python -m bondengine price --bonds bonds.csv --quotes quotes.csv --out results/
```

Optional flags: `--as-of`, `--settlement` (default: next weekday after as-of) and `--max-age-days`. The command writes `prices.csv` and `summary.json`. Malformed input aborts the run (exit 2); well-formed bonds that cannot be priced are listed under `rejects`. CSV columns are documented in `src/bondengine/marketdata.py`.

Sample output (rounded):

| bond_id | clean | accrued | yield | mod. dur. | DV01 |
|---|---|---|---|---|---|
| SYN000001 | 158.576 | 3.458 | 3.648% | 5.822 | 0.0943 |

## Architecture

```mermaid
flowchart LR
    CSV[(CSV: bonds, quotes)] --> MD[marketdata]
    MD --> IN[instrument]
    IN --> SD[schedule / daycount / calendar]
    SD --> CF[cashflows]
    CF --> PR[pricing / risk]
    PR --> BA[batch]
    BA --> CLI[CLI]
    BA --> API[API]
    API --> UI[Web UI]
```

The math core is pure functions over frozen dataclasses. File I/O sits in `marketdata.py` and `cli.py`; HTTP handling sits in `api.py`.

## Modules (`src/bondengine`)

| File | Responsibility |
|---|---|
| `__init__.py` | Public package exports and unit conventions |
| `__main__.py` | `python -m bondengine` entry point |
| `api.py` | FastAPI service behind the web UI, including live invariant checks |
| `batch.py` | NumPy engine for many bonds at one settlement date |
| `calendar.py` | Weekends plus supplied holidays; business-day adjustment |
| `cashflows.py` | Coupon and redemption flows, accrued interest, discounting times |
| `cli.py` | `price` command: reads inputs, writes results |
| `dates.py` | Pure calendar-date arithmetic (month steps, end of month, leap years) |
| `daycount.py` | Day counts: 30/360 (US, ISDA, E), ACT/360, ACT/365F, ACT/ACT (ISDA, ICMA) |
| `errors.py` | Typed exceptions for every rejected input |
| `instrument.py` | Frozen, validated bond and term-sheet dataclasses |
| `marketdata.py` | CSV loading and validation of term sheets and quotes |
| `pricing.py` | Yield to price; price to yield (Newton with Brent fallback) |
| `risk.py` | Duration, convexity, DV01, yield elasticity |
| `schedule.py` | Backward or forward coupon schedules, short and long stubs, roll grid |

`web/` holds the static UI (HTML, CSS, JavaScript and bundled fonts).

## Execution flow of `make run`

1. Build the `core` Docker target: pinned base image, then dependencies from `requirements-core.lock`, then source.
2. Create `results/` and bind-mount it into the container.
3. Inside the container, stopping at the first failure:
   1. run pytest with the `ci` Hypothesis profile, QuantLib parity included;
   2. regenerate the synthetic sample data with a fixed seed;
   3. price the sample bonds into `results/`;
   4. run the quick benchmark (`results/benchmark.json`).

A measured cold run took 71.7 s (58.8 s build, 12.9 s run), within the 3-minute limit.

## Test suite

411 tests: 349 in the core Docker image (incl. 7 QuantLib parity) and 62 API tests in the UI image. On Windows the parity module may skip if Application Control blocks the QuantLib DLL. `make test` runs the suite locally.

- **Invariants** (`test_invariants.py`): clean + accrued = dirty; dirty = sum of discounted flows; price-yield-price round trip; price falls as yield rises; positive duration and convexity; accrued bounds and zero on coupon dates; analytic risk against finite differences; par when coupon = yield; zero-coupon closed form.
- **Examples and edge cases:** day counts, schedules, roll-day grid, cash flows, instruments, pricing, risk, bad market data.
- **Consistency:** batch against single-bond results; SHA-256 determinism of repeated runs.
- **Hypothesis profiles** (`tests/conftest.py`): `dev` (default, 300 examples) and `ci` (50 examples, used by `make run`) are both derandomized. `HYPOTHESIS_PROFILE=explore` runs a randomized search with 5000 examples.
- **QuantLib parity** (`test_parity.py`, 7 tests, tolerance 1e-8 on price, yield, accrued and duration): QuantLib is a test-only reference. In Docker `REQUIRE_QUANTLIB=1` makes a missing import fail; locally the module is skipped if QuantLib cannot be imported.
- **API** (`test_api.py`): run by `make test` locally and by `make ui` in Docker.

## Reproducibility

- Base image `python:3.11.9-slim` is pinned by tag and multi-arch index digest.
- Exact versions are locked in `requirements-core.lock` (pipeline), `requirements.lock` (adds the web service) and `requirements-dev.lock` (adds test tools).
- `.gitattributes` forces LF line endings, so files are byte-identical across Windows and Linux checkouts.
- Sample data is synthetic and generated from a fixed seed (`scripts/generate_data.py`).
- Benchmark history is in `notes/benchmarks.md`; the AI audit log is in `notes/ai_audit.md`.

## Known limitations

- Ex-dividend and record dates are not modelled; a coupon falling on the settlement date belongs to the seller.
- Holiday calendars are user-supplied; none are bundled, and the CLI uses weekends only.
- Fixed-rate, option-free bonds only: no floaters, amortisers, callables or puttables.
- No curve bootstrapping or Z-spread library module.
