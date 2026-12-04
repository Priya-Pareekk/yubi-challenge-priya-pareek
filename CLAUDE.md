# CLAUDE.md — Yubi Challenge, Problem 1: High-Precision Bond Pricing Engine

Claude Code reads this file at the start of every session. Keep it in the repo root.

## Hard deadline
- My target: **Sunday 12:00 PM IST** (coordinator's deadline). The PDF's hard cutoff is Sunday 5:00 PM IST.
- No commits to the submitted branch after the frozen SHA.

## What we are building
A deterministic, high-throughput fixed-rate bond pricing engine in Python 3.11:
market data in → term-sheet conventions → cash-flow schedule → price/yield → risk/sensitivity → results out.

## Non-negotiables from the assignment (check every one before submitting)
1. `make run` builds the Docker image and runs the whole pipeline on sample data in < 3 minutes.
2. All dependencies pinned (requirements.lock with exact versions; base image pinned by tag + digest).
3. Tests in `tests/` cover unit, edge-case and **invariant** conditions (property-based with Hypothesis).
4. No hardcoded answers or lookup tables of expected prices inside `src/`. Golden values live only in `tests/`.
5. Repo layout exactly: `README.md`, `SUBMISSION.md`, `Dockerfile`, `src/`, `tests/` (plus Makefile, data/, bench/).
6. SUBMISSION.md ≤ 800 words, using the required 8-section template.

## Repo layout
```
yubi-challenge-<name>/
├── README.md          # architecture, execution flow, run commands
├── SUBMISSION.md      # 8-section write-up, ≤800 words
├── Dockerfile
├── Makefile           # make run | make test | make bench
├── pyproject.toml
├── requirements.lock  # pinned
├── data/              # sample_bonds.csv, sample_quotes.csv (generated, synthetic)
├── src/bondengine/
│   ├── daycount.py    # 30/360 US, 30E/360, ACT/360, ACT/365F, ACT/ACT ISDA, ACT/ACT ICMA
│   ├── calendar.py    # weekends + holiday list input, Following / Modified Following / Preceding
│   ├── schedule.py    # backward generation from maturity, short/long stubs, end-of-month rule
│   ├── instrument.py  # frozen dataclasses: FixedRateBond, TermSheet, validated on construction
│   ├── cashflows.py   # coupon + redemption flows, accrued interest, ex-dividend/record date
│   ├── pricing.py     # yield -> dirty/clean price; price -> yield (Newton + Brent fallback)
│   ├── risk.py        # Macaulay/modified duration, convexity, DV01, yield elasticity
│   ├── curve.py       # optional: zero curve, Z-spread
│   ├── batch.py       # vectorised NumPy engine for thousands of bonds
│   ├── marketdata.py  # load/validate quotes; reject stale, negative, missing
│   └── cli.py         # python -m bondengine price --bonds ... --quotes ... --out ...
├── tests/
│   ├── test_daycount.py      # golden examples from ISDA / textbook
│   ├── test_schedule.py      # stubs, EOM, Feb-29, holidays
│   ├── test_invariants.py    # Hypothesis property tests (list below)
│   ├── test_parity.py        # parity vs QuantLib (dev dependency only) to 1e-8
│   ├── test_marketdata.py    # bad input rejected loudly
│   └── test_determinism.py   # same input twice -> byte-identical output hash
└── bench/benchmark.py        # p50/p95/p99 latency, bonds/sec at 1k, 10k, 100k
```

## Invariants the tests must prove
- Clean price + accrued interest == dirty price (to 1e-10).
- Dirty price == sum of discounted cash flows.
- Price → yield → price round trip within 1e-9.
- Price strictly decreases as yield increases; convexity > 0 for option-free bonds.
- Coupon == yield, settlement on a coupon date → clean price == 100 (par).
- Accrued == 0 on a coupon date; accrued is non-negative and below one full coupon.
- Analytic duration/convexity match finite-difference bumps within tolerance.
- Zero-coupon bond matches the closed form.
- Determinism: identical inputs → identical output hash, across runs and batch vs single-bond paths.
- Invalid term sheets (maturity ≤ settlement, frequency not in {1,2,4,12}, negative face) raise typed errors and never return a number.

## "Price elasticity" definition (defend this in the write-up)
Yield elasticity of price = (dP/P)/(dy/y) = −ModifiedDuration × y. Report it per bond alongside DV01.
Optional extension: a simple demand-side elasticity on quoted volume vs price, clearly labelled as a model.

## Coding rules
- Type hints everywhere; frozen dataclasses for instruments; no global state.
- Pure functions in the math core; I/O only in cli.py and marketdata.py.
- Dates with `datetime.date`; never floats for dates.
- Every public function has a docstring that states its convention and units (percent of par vs decimal).
- Run `make test` after each module. Do not mark work done if tests fail.

## AI audit log
Whenever Claude produces a bug (wrong day count, off-by-one in a schedule, bad stub, etc.), append it to
`notes/ai_audit.md`: what it wrote, how I caught it, the fix. SUBMISSION.md section 8 needs at least one real case.

## Working style (save tokens)
- No explanations or summaries unless asked. Just write code.
- Don't re-read files you just wrote. Don't print whole files.
- Run tests with `python -m pytest -x -q` (stop at first failure, quiet output).
- Fix the failing test, rerun, move on. Max 3 attempts, then stop and tell me.

## Scope cut (deadline)
- Day counts: 30/360 US, ACT/360, ACT/365F, ACT/ACT ICMA only.
- Calendar: weekends + optional holiday list, Following / Modified Following only.
- Skip curve.py.
