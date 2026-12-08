| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_edge | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | 2 | 26.85 ms | 25.60–28.10 | 9.3 % | — | — | 34.75 ms | — | 1 / 131 / 69 | ok | 20261206-184540, 20261206-185937 |
| all_edge | WS5 render load - All Edge, overdraw x2 (medium, 720p60) | 2 | 19.23 ms | 17.30–21.15 | 20.0 % | — | — | 26.03 ms | — | 1 / 93 / 66 | ok | 20261206-183849, 20261206-185246 |
| all_edge | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 2 | 62.70 ms | 62.30–63.10 | 1.3 % | — | — | 71.44 ms | — | 1 / 153 / 69 | ok | 20261206-184757, 20261206-190155 |
| all_edge | WS5 render load - All Edge, overdraw x4 (medium, 720p60) | 2 | 20.50 ms | 17.80–23.20 | 26.3 % | — | — | 26.33 ms | — | 1 / 98 / 67 | ok | 20261206-184106, 20261206-185503 |
| all_edge | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | 2 | 95.50 ms | 95.40–95.60 | 0.2 % | — | — | 104.55 ms | — | 1 / 94 / 52 | ✗ z_fps 36 < 57; z_fps 37 < 57 | 20261206-185014, 20261206-190412 |
| all_edge | WS5 render load - All Edge, overdraw x8 (medium, 720p60) | 2 | 21.45 ms | 21.00–21.90 | 4.2 % | — | — | 28.25 ms | — | 1 / 104 / 71 | ok | 20261206-184323, 20261206-185720 |
| client_render | WS5 render load - client_render, overdraw x16 (medium, 720p60) | 2 | 15.75 ms | 15.70–15.80 | 0.6 % | — | 12.55 ms | 19.40 ms | 60.0 | 1 / 7 / 46 | ok | 20261206-184432, 20261206-185829 |
| client_render | WS5 render load - client_render, overdraw x2 (medium, 720p60) | 2 | 9.95 ms | 7.70–12.20 | 45.2 % | — | 6.05 ms | 11.70 ms | 60.0 | 1 / 6 / 23 | ok | 20261206-183740, 20261206-185138 |
| client_render | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 2 | 15.20 ms | 15.00–15.40 | 2.6 % | — | 7.90 ms | 24.60 ms | 60.0 | 1 / 6 / 72 | ok | 20261206-184649, 20261206-190046 |
| client_render | WS5 render load - client_render, overdraw x4 (medium, 720p60) | 2 | 11.90 ms | 11.20–12.60 | 11.8 % | — | 7.25 ms | 13.65 ms | 60.0 | 1 / 7 / 28 | ok | 20261206-183958, 20261206-185355 |
| client_render | WS5 render load - client_render, overdraw x64 (medium, 720p60) | 2 | 7777.65 ms | 7742.10–7813.20 | 0.9 % | — | 4436.60 ms | 12996.20 ms | 60.0 | 1 / 5 / 100 | ✗ z_fps 46.9 < 54.0 (chain 60.0 tick/s); z_fps 47.0 < 54.0 (chain 60.0 tick/s) | 20261206-184906, 20261206-190303 |
| client_render | WS5 render load - client_render, overdraw x8 (medium, 720p60) | 2 | 9.95 ms | 8.10–11.80 | 37.2 % | — | 7.05 ms | 12.60 ms | 60.0 | 1 / 7 / 32 | ok | 20261206-184215, 20261206-185612 |
