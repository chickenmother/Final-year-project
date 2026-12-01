| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all_edge | WS5 matched - All Edge, same medium/720p60 as client_render (pixels vs state) | 2 | 19.55 ms | 19.00–20.10 | 5.6 % | — | — | 23.30 ms | — | ok | 20261201-142221, 20261201-142329 |
| client_render | WS5 client_render - A/B/C on edge, D/E on End Z (no encoder) | 2 | 11.05 ms | 10.80–11.30 | 4.5 % | — | 7.53 ms | 12.73 ms | 60.0 | ok | 20261201-141915, 20261201-142024 |
