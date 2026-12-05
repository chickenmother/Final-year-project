| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_edge | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | 2 | 28.80 ms | 25.00–32.60 | 26.4 % | — | — | 53.99 ms | — | 0 / 136 / 66 | ok | 20261205-174942, 20261205-175529 |
| all_edge | WS5 render load - All Edge, overdraw x2 (medium, 720p60) | 2 | 23.10 ms | 19.70–26.50 | 29.4 % | — | — | 43.76 ms | — | 0 / 93 / 64 | ok | 20261205-174650, 20261205-175237 |
| all_edge | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 2 | 82.88 ms | 80.35–85.40 | 6.1 % | — | — | 98.12 ms | — | 0 / 134 / 55 | ✗ z_fps 42 < 57; z_fps 43 < 57; z_fps 44 < 57 | 20261205-175039, 20261205-175626 |
| all_edge | WS5 render load - All Edge, overdraw x4 (medium, 720p60) | 2 | 22.70 ms | 21.20–24.20 | 13.2 % | — | — | 27.96 ms | — | 0 / 116 / 67 | ok | 20261205-174747, 20261205-175335 |
| all_edge | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | 2 | 116.90 ms | 108.25–125.55 | 14.8 % | — | — | 128.76 ms | — | 0 / 102 / 43 | ✗ z_fps 27 < 57; z_fps 30 < 57; z_fps 32 < 57 | 20261205-175137, 20261205-175724 |
| all_edge | WS5 render load - All Edge, overdraw x8 (medium, 720p60) | 2 | 25.20 ms | 23.85–26.55 | 10.7 % | — | — | 28.97 ms | — | 0 / 115 / 69 | ok | 20261205-174845, 20261205-175432 |
| client_render | WS5 render load - client_render, overdraw x16 (medium, 720p60) | 2 | 13.05 ms | 10.60–15.50 | 37.5 % | — | 7.40 ms | 15.88 ms | 60.0 | 0 / 7 / 42 | ok | 20261205-174913, 20261205-175500 |
| client_render | WS5 render load - client_render, overdraw x2 (medium, 720p60) | 2 | 7.40 ms | 6.20–8.60 | 32.4 % | — | 4.90 ms | 9.00 ms | 60.0 | 0 / 8 / 22 | ok | 20261205-174621, 20261205-175208 |
| client_render | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 2 | 16.02 ms | 16.00–16.05 | 0.3 % | — | 11.64 ms | 23.16 ms | 60.0 | 1 / 7 / 75 | ok | 20261205-175010, 20261205-175558 |
| client_render | WS5 render load - client_render, overdraw x4 (medium, 720p60) | 2 | 9.77 ms | 7.10–12.45 | 54.8 % | — | 7.17 ms | 11.36 ms | 60.0 | 0 / 7 / 25 | ok | 20261205-174719, 20261205-175306 |
| client_render | WS5 render load - client_render, overdraw x64 (medium, 720p60) | 2 | 3242.60 ms | 3228.45–3256.75 | 0.9 % | — | 1703.35 ms | 4904.34 ms | 60.0 | 0 / 6 / 99 | ✗ z_fps 47.1 < 54.0 (chain 60.0 tick/s); z_fps 47.2 < 54.0 (chain 60.0 tick/s); z_fps 47.4 < 54.0 (chain 60.0 tick/s) | 20261205-175108, 20261205-175655 |
| client_render | WS5 render load - client_render, overdraw x8 (medium, 720p60) | 2 | 12.30 ms | 11.30–13.30 | 16.3 % | — | 7.15 ms | 13.42 ms | 60.0 | 0 / 7 / 33 | ok | 20261205-174816, 20261205-175403 |
