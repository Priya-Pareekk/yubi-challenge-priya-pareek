# Benchmark history

Machine: Intel Core i5-11320H @ 3.20GHz (8 logical CPUs), Windows 11, Python 3.11.9, NumPy 2.4.6. Local run, not Docker.

## Phase 4b optimisation: cache each bond's schedule, vectorise the hotspot

| Metric | Before | After | Speed-up |
|---|---|---|---|
| Price one bond (p50) | 339.8 us | 29.1 us warm / 65.8 us cold | 11.7x / 5.2x |
| Solve yield (p50) | 627.5 us | 118.8 us warm | 5.3x |
| Prepare 10k bonds | 5.35 s | 0.65 s | 8.2x |
| Throughput, 10k | 1,673 bonds/s | 7,651 cold / 12,903 warm | 4.6x / 7.7x |

Root cause: every price call rebuilt the coupon schedule. Fix: compute it once per frozen bond instance.
Benchmark uses distinct bond objects per batch so caching cannot inflate results.

## Next bottleneck (for the 10x scale section)
Bond object construction: 2.75 s per 10k bonds. Fix: parallel or bulk construction from CSV.
