| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 2 | 234.60 ms | 184.60–284.60 | 42.6 % | +0.00 ms (+0.0%) | 40.92 ms | 612.09 ms | — | 143 / 6 / 66 | ok | 20261205-181208, 20261205-181431 |
| offload_ab | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | 2 | 166.05 ms | 165.80–166.30 | 0.3 % | -68.55 ms (-29.2%) | 15.40 ms | 186.75 ms | — | 135 / 8 / 68 | ok | 20261205-181236, 20261205-181459 |
| all_edge | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 2 | 65.50 ms | 65.40–65.60 | 0.3 % | -169.10 ms (-72.1%) | — | 72.55 ms | — | 0 / 143 / 67 | ok | 20261205-181333, 20261205-181556 |
| client_render | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 2 | 15.78 ms | 15.50–16.05 | 3.5 % | -218.82 ms (-93.3%) | 7.53 ms | 18.12 ms | 60.0 | 0 / 5 / 72 | ok | 20261205-181402, 20261205-181625 |
| custom | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 2 | 71.07 ms | 69.55–72.60 | 4.3 % | -163.53 ms (-69.7%) | -4.43 ms | 131.75 ms | 15.1 | 1 / 45 / 28 | ok | 20261205-181305, 20261205-181528 |
