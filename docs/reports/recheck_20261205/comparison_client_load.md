| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_edge | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 2 | 18.55 ms | 18.20–18.90 | 3.8 % | — | — | 24.12 ms | — | 0 / 81 / 70 | ok | 20261205-180623, 20261205-181056 |
| client_render | WS5 super stress - client renderer x12 (medium, 720p60, Y at x1) | 2 | 12.85 ms | 11.40–14.30 | 22.6 % | — | 5.50 ms | 24.19 ms | 60.0 | 0 / 7 / 39 | ok | 20261205-180400, 20261205-180832 |
| client_render | WS5 super stress - client renderer x16 (medium, 720p60, Y at x1) | 2 | 13.95 ms | 12.00–15.90 | 28.0 % | — | 3.55 ms | 27.61 ms | 60.0 | 0 / 7 / 44 | ok | 20261205-180428, 20261205-180901 |
| client_render | WS5 super stress - client renderer x32 (medium, 720p60, Y at x1) | 2 | 15.10 ms | 14.70–15.50 | 5.3 % | — | 8.60 ms | 24.44 ms | 60.0 | 0 / 6 / 74 | ok | 20261205-180457, 20261205-180930 |
| client_render | WS5 super stress - client renderer x4 (medium, 720p60, Y at x1) | 2 | 10.03 ms | 6.95–13.10 | 61.3 % | — | 5.53 ms | 15.38 ms | 60.0 | 0 / 7 / 24 | ok | 20261205-180303, 20261205-180735 |
| client_render | WS5 super stress - client renderer x48 (medium, 720p60, Y at x1) | 2 | 114.30 ms | 98.50–130.10 | 27.6 % | — | -45.35 ms | 239.75 ms | 60.0 | 0 / 4 / 98 | ok | 20261205-180526, 20261205-180958 |
| client_render | WS5 super stress - client renderer x64 (medium, 720p60, Y at x1) | 2 | 3216.07 ms | 3194.50–3237.65 | 1.3 % | — | 1667.97 ms | 4966.30 ms | 60.0 | 0 / 4 / 100 | ✗ z_fps 47.0 < 54.0 (chain 60.0 tick/s); z_fps 47.1 < 54.0 (chain 60.0 tick/s); z_fps 47.3 < 54.0 (chain 60.0 tick/s) | 20261205-180554, 20261205-181027 |
| client_render | WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) | 2 | 10.68 ms | 7.25–14.10 | 64.1 % | — | 2.98 ms | 17.77 ms | 60.0 | 0 / 7 / 29 | ok | 20261205-180331, 20261205-180804 |
