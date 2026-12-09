| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | WS4.2 WAN emulated 100 ms - All Cloud (medium, 720p60) | 3 | 154.30 ms | 154.15–157.75 | 2.3 % | +0.00 ms (+0.0%) | 4.85 ms | 219.01 ms | — | 86 / 9 / 64 | ok | 20261209-170728, 20261209-170244, 20261209-165802 |
| offload_ab | WS4.2 WAN emulated 100 ms - Offload A/B (medium, 720p60) | 3 | 158.10 ms | 153.60–158.40 | 3.0 % | +3.80 ms (+2.5%) | 6.90 ms | 234.00 ms | — | 86 / 10 / 62 | ok | 20261209-170838, 20261209-170356, 20261209-165913 |
| all_edge | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 3 | 19.70 ms | 15.90–20.40 | 22.8 % | -134.60 ms (-87.2%) | — | 23.60 ms | — | 1 / 90 / 62 | ok | 20261209-170951, 20261209-170506, 20261209-170023 |
| client_render | WS4.2 WAN emulated 100 ms - Client render (medium, 720p60, D+E on Z) | 3 | 6.00 ms | 5.60–10.50 | 81.7 % | -148.30 ms (-96.1%) | 2.70 ms | 12.50 ms | 60.0 | 1 / 8 / 19 | ok | 20261209-171101, 20261209-170617, 20261209-170134 |
