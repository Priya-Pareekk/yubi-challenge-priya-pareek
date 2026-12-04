**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** Priya Pareek
**Institution & Roll Identifier:** VIT-AP University | 23BCE9243
**GitHub Repository Link:** https://github.com/Priya-Pareekk/yubi-challenge-priya-pareek
**Target Commit Hash:** 197f0472893d0806d1b368d007dc7a304707c0b2

## 1. Problem Definition
Build a deterministic engine that turns fixed-rate bond term sheets and market quotes into prices, yields and risk. It must follow market conventions exactly, reject bad input loudly and stay fast across thousands of bonds.

## 2. Solution Approach with Use Case
- Users supply bond and quote CSVs.
- The engine validates, schedules and solves yields.
- Output: accrued, dirty price, yield, Macaulay/modified duration, convexity, DV01, yield elasticity.
- **Trade-off:** a malformed input file aborts the run (exit 2), while well-formed bonds that cannot be priced are listed as rejects. A pricing pipeline must never silently skip or repair data, but one matured bond shouldn't block a book.

Elasticity: (dP/P)/(dy/y) = −ModifiedDuration × y: unit-free, complementing DV01.

## 3. User Interface Design
CLI: `python -m bondengine price --bonds ... --quotes ... --out results/` writes `prices.csv` and `summary.json`. `make ui` serves a web page at localhost:8000.
UI screens: term sheet with valuation card, cash-flow timeline, price-yield curve with duration tangent, batch pricing with one-click sample, live invariants panel.

Sample output: see `results/prices.csv`.

## 4. System Architecture & Technical Approach
CSV → marketdata → instrument → schedule/daycount → cashflows → pricing/risk → batch → CLI/API/UI

- Price: P = Σ CFᵢ (1 + y/f)^(−f·tᵢ); clean = dirty − accrued.
- Yield: Newton–Raphson with analytic derivative, Brent fallback, bounded iterations.
- Newton converges in a few iterations from a coupon-based start; Brent guarantees a bounded fallback. Coupon counts differ per bond, so the batch flattens flows into one array with per-bond segment sums.
- Frozen validated dataclasses; each bond caches its schedule.
- Batch path discounts flat NumPy arrays with the single-bond kernel and sums with `math.fsum`, giving bit-identical results.

## 5. Invariants, Concurrency & Edge Conditions
- Hypothesis-checked: price identities, round trip, monotonicity, convexity, accrued bounds, finite-difference risk, par and zero-coupon closed forms (full list: tests/test_invariants.py).
- Determinism: SHA-256 of repeated outputs matches.
- Concurrency: the pipeline is single-process; instruments are immutable and the math core has no global state.
- Edge cases: Feb-29, 29th–31st rolls, stubs, holidays, unreachable prices, and missing, stale, negative or duplicate input.

## 6. Empirical Benchmarks & Performance Metrics
Local run, not Docker: Intel Core i5-11320H @ 3.20 GHz (8 logical CPUs), 15.8 GB RAM, Windows 11, Python 3.11.9, NumPy 2.4.6.

| Metric | Before | After | Speed-up |
|---|---|---|---|
| Price one bond (p50) | 339.8 µs | 29.1 µs warm / 65.8 µs cold | 11.7x / 5.2x |
| Solve yield (p50) | 627.5 µs | 118.8 µs warm | 5.3x |
| Prepare 10k bonds | 5.35 s | 0.65 s | 8.2x |
| Throughput, 10k (bonds/s) | 1,673 | 7,651 cold / 12,903 warm | 4.6x / 7.7x |

The fix: stop rebuilding the coupon schedule on every price call. Throughput excludes object construction.

Warm tail latency (Docker on WSL2, `results/benchmark.json`): price p95 229.7 µs, p99 466.5 µs; yield p95 682.4 µs, p99 917.4 µs.
Data: 1,000 synthetic bonds, seed 20261204, settlement 2026-12-07, yields 1-14%, all 4 day counts, frequencies 1/2/4/12, stubs and EOM bonds.

- Docker cold `make run`: 71.7 s (58.8 s build + 12.9 s run), against a 3-minute limit.
- QuantLib parity: 7/7 tests pass at 1e-8 tolerance.
- 411 tests: 349 in the core Docker image (incl. 7 QuantLib parity) and 62 API tests in the UI image. On Windows the parity module may skip if Application Control blocks the QuantLib DLL.

## 7. Trade-Off Analysis & Scalability Limits
- **float64 over Decimal:** fast, vectorisable; correctness rests on tolerances, invariants, parity.
- **Python 3.11.9 pinned by image digest:** reproducible; security patches need deliberate bumps.
- **Deterministic CI Hypothesis profile (50 examples):** repeatable, quick `make run`; new counterexamples need dev (300) or randomized explore (5000).
- **At 10×:** bond construction (validation, schedules; 2.75 s/10k bonds) is the next bottleneck. Fix: bulk columnar CSV construction across processes.

## 8. AI Assistance Audit Log
Tool: Claude Code (Opus/Sonnet). Log: `notes/ai_audit.md`.

**Main case: roll day lost through February.**
- Flawed output: Claude derived notional stub periods and ACT/ACT ICMA quasi-dates from a coupon date already clamped to 28 February. With `eom=False`, 29th–31st rolls gave 28 August, not 31 August (30, not 31, on quarterly long stubs): wrong stub coupons and accrued.
- Why hidden: QuantLib parity excluded roll days above 28.
- Caught: targeted audit tests (`tests/test_roll_grid.py`).
- Fix: take anchor day-of-month, never a clamped date; `add_months` accepts a nominal day, `Period.roll_day` carries it into ICMA.

**Second:** Brent bracketing could round its bound to exactly −frequency, raising the wrong error for unreachable prices; caught by a regression test.

---
Word count: 797
