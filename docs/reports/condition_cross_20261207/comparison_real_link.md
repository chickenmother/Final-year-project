| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | WS4.2 real link (no injection) - All Cloud (medium, 720p60) | 4 | 48.00 ms | 45.70–49.50 | 7.9 % | +0.00 ms (+0.0%) | 0.40 ms | 60.05 ms | — | 92 / 10 / 64 | ok | 20261207-173916, 20261207-174351, 20261207-174825, 20261207-175300 |
| offload_ab | WS4.2 real link (no injection) - Offload A/B (medium, 720p60) | 3 | 47.00 ms | 45.20–51.70 | 13.8 % | -1.00 ms (-2.1%) | 0.10 ms | 67.18 ms | — | 90 / 12 / 66 | ok | 20261207-174025, 20261207-174459, 20261207-174934 |
| all_edge | WS4.2 real link (no injection) - All Edge (medium, 720p60) | 3 | 19.55 ms | 16.40–21.55 | 26.3 % | -28.45 ms (-59.3%) | — | 24.87 ms | — | 1 / 100 / 65 | ok | 20261207-174134, 20261207-174608, 20261207-175042 |
| client_render | WS4.2 real link (no injection) - Client render (medium, 720p60) | 3 | 9.20 ms | 4.90–11.70 | 73.9 % | -38.80 ms (-80.8%) | 5.60 ms | 12.90 ms | 60.0 | 1 / 9 / 19 | ok | 20261207-174242, 20261207-174716, 20261207-175151 |
