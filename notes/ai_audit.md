# AI audit log

Every bug Claude introduced, how it was caught, and the fix. Feeds SUBMISSION.md section 8.

| # | Module | What Claude wrote | How it was caught | Fix |
|---|--------|-------------------|-------------------|-----|
| 1 | tests/test_invariants.py (Phase 3) | Par test assumed coupon == yield gives 100 under 30/360 US for any roll day <= 28. | Hypothesis: quarterly, 25%, issue 2000-05-28 priced at 100.00327. The 28 Feb 2001 roll date is end of February, so the next period counts 88 days, not 90. Engine was right, test was wrong. | Restricted the property to roll days <= 27. |
| 2 | tests/strategies.py (Phase 3) | Bond generator treated every drawn term sheet as constructible. | Hypothesis: `ScheduleError`, a weekend-dated short stub whose two ends adjust to 2000-02-21. This rejection is documented Phase 1 behaviour. Engine unchanged. | Generator discards draws rejected with "collapse". |
| 3 | src/bondengine/schedule.py, daycount.py (Phase 1) | Built the notional stub period as `add_months(e, -months, eom)` from the stub's own coupon date, and ICMA quasi-dates from that reference date. With `eom=False` and a 29th-31st roll, a coupon date clamped to Feb 28 gave Aug 28 instead of Aug 31 (and Aug 30 instead of Aug 31 on quarterly long stubs). The parity test had excluded roll days > 28. | Phase 5b audit: `tests/test_roll_grid.py` (short, long, back and Feb-29 stubs). Accrued and stub coupons were wrong. | Root cause: day of month taken from a clamped date, not the anchor. `add_months` takes a nominal `day`; `Period.roll_day` carries it into ACT/ACT ICMA. |
| 4 | src/bondengine/schedule.py `_is_regular` (Phase 1) | Called a period regular if any one of four month-step relations held. A long EOM stub 28 Aug 2025 -> 28 Feb 2026 (roll date 31 Aug) passed, so it paid exactly one coupon instead of 1 + 3/184 of one. | Phase 5b audit: `test_eom_february_maturity_long_stub_from_28_august_is_not_regular`. | Root cause: regularity tested without the roll grid. A period is regular only if its far end equals one step from the anchored end on that grid. |
| 5 | src/bondengine/pricing.py `yield_from_price` (Phase 2) | The Brent bracket search halved toward -frequency 60 times; in floating point the bound became exactly -frequency and a `PricingError` ("invalid yield") escaped for an unreachable price. | Phase 5b audit: `test_unreachable_price_near_minus_frequency_raises_convergence_error`. | Root cause: halving assumed the gap never rounds away. Stop before the bound reaches -frequency; `brent` then raises `ConvergenceError`. |

## Phase 4.5: incompatible web dependency pins
- **What Claude wrote:** pinned the newest `fastapi==0.165.1` with `opentelemetry-api==1.46.0` because pip resolved them without conflict (`pip check` clean).
- **How it was caught:** the first run of `tests/test_api.py` failed on every request path: `TypeError: get_logger() takes 1 positional argument but 3 positional arguments ... were given` from `fastapi/telemetry/_asgi.py`.
- **Fix:** pinned `fastapi==0.128.0` and `starlette==0.50.0`, dropped `opentelemetry-api`.
