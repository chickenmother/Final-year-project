| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 2 | 180.25 ms | 179.70–180.80 | 0.6 % | +0.00 ms (+0.0%) | 17.75 ms | 212.02 ms | — | 85 / 7 / 73 | ok | 20261205-141950, 20261205-142144 |
| all_cloud | WS5 super stress - All Cloud, overdraw x64 (medium, 720p60) | 2 | 182.80 ms | 182.20–183.40 | 0.7 % | +2.55 ms (+1.4%) | 16.95 ms | 265.92 ms | — | 81 / 8 / 66 | ok | 20261205-142047, 20261205-142241 |
| custom | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 2 | 73.62 ms | 73.20–74.05 | 1.2 % | -106.63 ms (-59.2%) | 0.97 ms | 133.00 ms | 15.8 | 1 / 43 / 33 | ok | 20261205-142018, 20261205-142212 |
| custom | WS5 super stress - Offload C, overdraw x64 (medium, 720p60) | 2 | 102.20 ms | 93.80–110.60 | 16.4 % | -78.05 ms (-43.3%) | 23.75 ms | 137.34 ms | 20.8 | 1 / 72 / 33 | ✗ z_fps 15.1 < 16.9 (chain 18.7 tick/s) | 20261205-142115, 20261205-142310 |
