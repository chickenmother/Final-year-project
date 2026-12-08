| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 2 | 162.05 ms | 160.20–163.90 | 2.3 % | +0.00 ms (+0.0%) | 16.00 ms | 182.83 ms | — | 139 / 6 / 72 | ok | 20261206-192422, 20261206-193005 |
| offload_ab | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | 2 | 166.10 ms | 166.00–166.20 | 0.1 % | +4.05 ms (+2.5%) | 15.55 ms | 227.15 ms | — | 138 / 8 / 70 | ok | 20261206-192531, 20261206-193113 |
| all_edge | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 2 | 62.95 ms | 62.60–63.30 | 1.1 % | -99.10 ms (-61.2%) | — | 69.65 ms | — | 1 / 156 / 68 | ok | 20261206-192748, 20261206-193330 |
| client_render | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 2 | 15.65 ms | 15.60–15.70 | 0.6 % | -146.40 ms (-90.3%) | 10.75 ms | 17.70 ms | 60.0 | 1 / 7 / 77 | ok | 20261206-192856, 20261206-193439 |
| custom | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 2 | 67.40 ms | 67.20–67.60 | 0.6 % | -94.65 ms (-58.4%) | 15.20 ms | 77.47 ms | 18.6 | 2 / 53 / 36 | ok | 20261206-192639, 20261206-193222 |
