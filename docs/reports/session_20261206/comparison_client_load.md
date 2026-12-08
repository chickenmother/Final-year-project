| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_edge | WS4.2 WAN emulated 100 ms - All Edge (medium, 720p60) | 2 | 20.12 ms | 19.90–20.35 | 2.2 % | — | — | 24.50 ms | — | 1 / 66 / 75 | ok | 20261206-191335, 20261206-192258 |
| client_render | WS5 super stress - client renderer x12 (medium, 720p60, Y at x1) | 2 | 12.35 ms | 10.30–14.40 | 33.2 % | — | 7.35 ms | 13.90 ms | 60.0 | 1 / 7 / 39 | ok | 20261206-190753, 20261206-191716 |
| client_render | WS5 super stress - client renderer x16 (medium, 720p60, Y at x1) | 2 | 14.95 ms | 14.80–15.10 | 2.0 % | — | 10.60 ms | 16.60 ms | 60.0 | 1 / 6 / 47 | ok | 20261206-190901, 20261206-191824 |
| client_render | WS5 super stress - client renderer x32 (medium, 720p60, Y at x1) | 2 | 15.60 ms | 15.20–16.00 | 5.1 % | — | 7.95 ms | 22.80 ms | 60.0 | 1 / 7 / 72 | ok | 20261206-191010, 20261206-191933 |
| client_render | WS5 super stress - client renderer x4 (medium, 720p60, Y at x1) | 2 | 8.95 ms | 6.10–11.80 | 63.7 % | — | 4.85 ms | 13.30 ms | 60.0 | 1 / 6 / 26 | ok | 20261206-190536, 20261206-191459 |
| client_render | WS5 super stress - client renderer x48 (medium, 720p60, Y at x1) | 2 | 302.65 ms | 286.50–318.80 | 10.7 % | — | 16.80 ms | 349.30 ms | 60.0 | 1 / 6 / 99 | ok | 20261206-191118, 20261206-192041 |
| client_render | WS5 super stress - client renderer x64 (medium, 720p60, Y at x1) | 2 | 7664.50 ms | 7594.30–7734.70 | 1.8 % | — | 4207.95 ms | 12932.65 ms | 60.0 | 1 / 5 / 100 | ✗ z_fps 46.9 < 54.0 (chain 60.0 tick/s); z_fps 47.0 < 54.0 (chain 60.0 tick/s) | 20261206-191227, 20261206-192150 |
| client_render | WS5 super stress - client renderer x8 (medium, 720p60, Y at x1) | 2 | 12.60 ms | 11.60–13.60 | 15.9 % | — | 9.55 ms | 14.60 ms | 60.0 | 1 / 7 / 33 | ok | 20261206-190644, 20261206-191607 |
