| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline | e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | WS5 super stress - All Cloud, overdraw x32 (medium, 720p60) | 2 | 186.75 ms | 181.40–192.10 | 5.7 % | +0.00 ms (+0.0%) | 15.85 ms | 323.24 ms | — | 86 / 7 / 63 | ok | 20261205-145416, 20261205-145640 |
| offload_ab | WS5 super stress - Offload A/B, overdraw x32 (medium, 720p60) | 2 | 153.95 ms | 152.90–155.00 | 1.4 % | -32.80 ms (-17.6%) | 11.10 ms | 160.19 ms | — | 91 / 10 / 56 | ok | 20261205-145445, 20261205-145708 |
| all_edge | WS5 render load - All Edge, overdraw x32 (medium, 720p60) | 2 | 73.92 ms | 73.10–74.75 | 2.2 % | -112.83 ms (-60.4%) | — | 92.14 ms | — | 0 / 142 / 53 | ✗ z_fps 50 < 57; z_fps 51 < 57 | 20261205-145542, 20261205-145806 |
| client_render | WS5 render load - client_render, overdraw x32 (medium, 720p60) | 2 | 11.00 ms | 10.80–11.20 | 3.6 % | -175.75 ms (-94.1%) | 7.20 ms | 12.17 ms | 60.0 | 0 / 7 / 18 | ok | 20261205-145611, 20261205-145834 |
| custom | WS5 super stress - Offload C, overdraw x32 (medium, 720p60) | 2 | 80.25 ms | 77.30–83.20 | 7.4 % | -106.50 ms (-57.0%) | 5.85 ms | 133.93 ms | 14.6 | 1 / 49 / 28 | ok | 20261205-145514, 20261205-145737 |
