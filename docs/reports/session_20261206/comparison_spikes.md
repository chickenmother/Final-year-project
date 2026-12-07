| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| legacy | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=25 | 3 | 23.80 ms | 16.90–55.00 | 160.1 % | -33.30 ms (-58.3%) | -23.90 ms | 62.94 ms | — | 45 / 50 / 71 | ok | 20261206-182031, 20261206-182505, 20261206-182939 |
| all_cloud | WS5 tails - All Cloud (medium, 720p60) + 300 ms spike for 5 s at t=25 | 3 | 57.10 ms | 53.40–58.50 | 8.9 % | +0.00 ms (+0.0%) | 1.20 ms | 349.40 ms | — | 88 / 7 / 73 | ok | 20261206-181705, 20261206-182140, 20261206-182614 |
| all_edge | WS5 tails - All Edge (medium, 720p60) + 300 ms spike for 5 s at t=25 | 3 | 17.00 ms | 16.80–19.30 | 14.7 % | -40.10 ms (-70.2%) | — | 24.36 ms | — | 1 / 92 / 68 | ok | 20261206-181814, 20261206-182248, 20261206-182722 |
| client_render | WS5 tails - client_render (medium, 720p60) + 300 ms spike for 5 s at t=25 | 3 | 9.10 ms | 7.50–10.40 | 31.9 % | -48.00 ms (-84.1%) | 6.40 ms | 13.00 ms | 60.0 | 1 / 6 / 22 | ok | 20261206-181923, 20261206-182357, 20261206-182831 |
