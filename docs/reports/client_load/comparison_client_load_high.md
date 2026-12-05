| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| client_render | WS5 super stress - client renderer x32 (medium, 720p60, Y at x1) | 2 | 16.65 ms | 16.50–16.80 | 1.8 % | — | 12.80 ms | 24.09 ms | 60.0 | 0 / 7 / 65 | ok | 20261205-140803, 20261205-140928 |
| client_render | WS5 super stress - client renderer x48 (medium, 720p60, Y at x1) | 2 | 32.30 ms | 32.10–32.50 | 1.2 % | — | 16.00 ms | 39.75 ms | 60.0 | 0 / 6 / 91 | ok | 20261205-140831, 20261205-140957 |
| client_render | WS5 super stress - client renderer x64 (medium, 720p60, Y at x1) | 2 | 1952.25 ms | 1948.10–1956.40 | 0.4 % | — | 909.03 ms | 2963.50 ms | 60.0 | 0 / 4 / 100 | ✗ z_fps 52.2 < 54.0 (chain 60.0 tick/s); z_fps 52.5 < 54.0 (chain 60.0 tick/s); z_fps 52.7 < 54.0 (chain 60.0 tick/s) | 20261205-140900, 20261205-141026 |
