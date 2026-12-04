# AI audit log

Every bug Claude introduced, how it was caught, and the fix. Feeds SUBMISSION.md section 8.

| # | Module | What Claude wrote | How it was caught | Fix |
|---|--------|-------------------|-------------------|-----|
| 1 | tests/test_invariants.py (Phase 3) | Par test assumed coupon == yield gives 100 under 30/360 US for any roll day <= 28. | Hypothesis: quarterly, 25%, issue 2000-05-28 priced at 100.00327. The 28 Feb 2001 roll date is end of February, so the next period counts 88 days, not 90. Engine was right, test was wrong. | Restricted the property to roll days <= 27. |
| 2 | tests/strategies.py (Phase 3) | Bond generator treated every drawn term sheet as constructible. | Hypothesis: `ScheduleError`, a weekend-dated short stub whose two ends adjust to 2000-02-21. This rejection is documented Phase 1 behaviour. Engine unchanged. | Generator discards draws rejected with "collapse". |
