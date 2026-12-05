| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_edge | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 2 | 72.22 ms | 70.20–74.25 | 5.6 % | — | — | 85.22 ms | — | 0 / 144 / 54 | ✗ z_fps 52 < 57; z_fps 53 < 57 | 20261205-150039, 20261205-150136 |
| client_render | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 2 | 13.75 ms | 13.10–14.40 | 9.5 % | — | 9.70 ms | 16.56 ms | 60.0 | 0 / 8 / 62 | ok | 20261205-150010, 20261205-150108 |
