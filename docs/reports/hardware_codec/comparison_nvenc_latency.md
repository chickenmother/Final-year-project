| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_edge | WS5 render load - All Edge, overdraw x16 (medium, 720p60) | 2 | 26.85 ms | 26.25–27.45 | 4.5 % | — | — | 64.29 ms | — | 0 / 109 / 60 | ok | 20261205-130229, 20261205-130522 |
| all_edge | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 2 | 80.85 ms | 72.10–89.60 | 21.6 % | — | — | 104.57 ms | — | 0 / 125 / 55 | ✗ z_fps 41 < 57; z_fps 47 < 57; z_fps 53 < 57 | 20261205-130326, 20261205-130619 |
| all_edge | WS5 render load - All Edge, overdraw x64 (medium, 720p60) | 2 | 112.90 ms | 109.95–115.85 | 5.2 % | — | — | 181.90 ms | — | 0 / 104 / 36 | ✗ z_fps 28 < 57; z_fps 30 < 57; z_fps 33 < 57 | 20261205-130424, 20261205-130717 |
| client_render | WS5 render load - client_render, overdraw x16 (medium, 720p60) | 2 | 14.20 ms | 13.40–15.00 | 11.3 % | — | 9.20 ms | 15.61 ms | 60.0 | 0 / 8 / 37 | ok | 20261205-130200, 20261205-130453 |
| client_render | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 2 | 15.40 ms | 15.20–15.60 | 2.6 % | — | 12.75 ms | 18.31 ms | 60.0 | 0 / 8 / 62 | ok | 20261205-130258, 20261205-130551 |
| client_render | WS5 render load - client_render, overdraw x64 (medium, 720p60) | 2 | 2205.35 ms | 1288.30–3122.40 | 83.2 % | — | 1430.45 ms | 3242.56 ms | 60.0 | 0 / 5 / 100 | ✗ z_fps 48.9 < 54.0 (chain 60.0 tick/s); z_fps 52.2 < 54.0 (chain 60.0 tick/s) | 20261205-130355, 20261205-130648 |
