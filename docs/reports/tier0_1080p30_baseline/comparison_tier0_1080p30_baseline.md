| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | Grid - All Cloud - 1080p30, medium, 100 ms injected | 3 | 197.35 ms | 197.10–199.80 | 1.4 % | +0.00 ms (+0.0%) | 24.55 ms | 244.36 ms | — | 114 / 8 / 75 | ok | 20261208-121304, 20261208-121739, 20261208-122214 |
| offload_ab | Grid - Offload A/B - 1080p30, medium, 100 ms injected | 3 | 177.30 ms | 176.50–177.70 | 0.7 % | -20.05 ms (-10.2%) | 23.90 ms | 196.86 ms | — | 116 / 10 / 71 | ok | 20261208-121413, 20261208-121848, 20261208-122322 |
| all_edge | Grid - All Edge - 1080p30, medium, 100 ms injected | 3 | 36.20 ms | 35.20–36.25 | 2.9 % | -161.15 ms (-81.7%) | — | 43.84 ms | — | 1 / 108 / 70 | ok | 20261208-121630, 20261208-122105, 20261208-122540 |
| custom | Grid - Offload D/E (A,B,C on X, D,E on Y) - 1080p30, medium, 100 ms injected | 3 | 178.00 ms | 176.70–179.75 | 1.7 % | -19.35 ms (-9.8%) | 25.65 ms | 202.00 ms | 6.3 | 1 / 18 / 21 | ✗ z_fps 3.2 < 5.7 (chain 6.3 tick/s); z_fps 3.2 < 5.7 (chain 6.4 tick/s) | 20261208-121522, 20261208-121957, 20261208-122431 |
