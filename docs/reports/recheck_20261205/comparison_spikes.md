| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| legacy | WS5 tails - legacy whole-pipeline (medium, 720p60) + 300 ms spike for 5 s at t=2 | 3 | 20.50 ms | 20.30–27.60 | 35.6 % | -60.55 ms (-74.7%) | — | 81.26 ms | — | 56 / 43 / 67 | ok | 20261205-173010, 20261205-173444, 20261205-173919 |
| all_cloud | WS5 tails - All Cloud (medium, 720p60) + 300 ms spike for 5 s at t=25 | 3 | 81.05 ms | 78.15–82.30 | 5.1 % | +0.00 ms (+0.0%) | 17.20 ms | 194.25 ms | — | 89 / 8 / 70 | ok | 20261205-172644, 20261205-173118, 20261205-173553 |
| all_edge | WS5 tails - All Edge (medium, 720p60) + 300 ms spike for 5 s at t=25 | 3 | 22.60 ms | 21.50–23.20 | 7.5 % | -58.45 ms (-72.1%) | — | 25.88 ms | — | 0 / 102 / 68 | ok | 20261205-172752, 20261205-173227, 20261205-173702 |
| client_render | WS5 tails - client_render (medium, 720p60) + 300 ms spike for 5 s at t=25 | 3 | 9.00 ms | 6.80–9.60 | 31.1 % | -72.05 ms (-88.9%) | 6.10 ms | 10.44 ms | 60.0 | 0 / 8 / 18 | ok | 20261205-172901, 20261205-173336, 20261205-173811 |
