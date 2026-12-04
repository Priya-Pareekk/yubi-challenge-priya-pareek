**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** [Full Name]
**Institution & Roll Identifier:** [VIT | Roll Number]
**GitHub Repository Link:** [URL]
**Target Commit Hash:** [SHA]

<!-- Hard limit: 800 words total. Aim for about 90 words per section. -->

## 1. Problem Definition
[Two or three sentences: a deterministic engine that turns term sheets + market quotes into prices, yields and risk, matching market conventions exactly, at high throughput.]

## 2. Solution Approach with Use Case
- Step 1: A desk user drops a CSV of bonds and quotes in.
- Step 2: The engine validates, builds schedules, prices, and solves yields.
- Step 3: The user gets clean/dirty price, accrued, YTM, duration, convexity, DV01, elasticity.
- **Trade-off:** float64 + tolerance-based invariants vs Decimal everywhere (why you chose it).

## 3. User Interface Design
[CLI command + sample output table. Optional: a tiny Streamlit/HTML view.]

## 4. System Architecture & Technical Approach
- Formulation: P = Σ CF_i / (1 + y/f)^(f·t_i); accrued = coupon × day-count fraction.
- Yield solver: Newton–Raphson with analytic derivative, Brent fallback, bounded iterations.
- Data structures: frozen dataclasses; NumPy arrays for the batch path.
- [Small architecture diagram]

## 5. Invariants, Concurrency & Edge Conditions
- Invariants: [list from tests/test_invariants.py]
- Edge cases: Feb-29, end-of-month, short/long stubs, settlement on/near coupon date, holidays, near-zero and negative yields, bad input.

## 6. Empirical Benchmarks & Performance Metrics
| Workload | p50 | p99 | Bonds/sec |
|---|---|---|---|
| Single bond | | | |
| Batch 10k | | | |
| Batch 100k | | | |
Environment: [CPU, RAM, Python version, Docker or not]. Parity vs QuantLib: max abs error [x].

## 7. Trade-Off Analysis & Scalability Limits
- [Trade-offs made]
- At 10×: [bottleneck, e.g. per-bond schedule generation in Python] → [fix, e.g. schedule cache by term-sheet key, multiprocessing, or Rust/Numba core].

## 8. AI Assistance Audit Log
- Tools used: Claude Code (Claude Opus/Sonnet), [others].
- Flawed output: [what the AI produced] → [how you caught it, which test] → [fix].
