| Pattern | Report | chain | rtt p50 | e2e p50 | e2e − n·rtt | Δ vs baseline | p90 | X / Y / Z fps | ticks/s · back · timeouts | render p50 | encode p50 | upload | rtt_zy p50 | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | `20261130-152809` | — | 62.70 ms | 76.60 ms | 13.90 ms | +0.00 ms (+0.0%) | 96.12 ms | 60 / 60 / 60 | — | X 0.55 | X 6.99 | — | 3.90 ms | ok |
| offload_ab | `20261130-152948` | — | 40.90 ms | 55.70 ms | 14.80 ms | -20.90 ms (-27.3%) | 71.18 ms | 60 / 60 / 60 | — | X 0.55 | X 6.96 | 534.6 KB/s | 0.90 ms | ok |
| all_edge | `20261130-153112` | — | 32.80 ms | 11.50 ms | — | -65.10 ms (-85.0%) | 12.10 ms | 0 / 30 / 30 | — | X 0.57 / Y 1.41 | X 7.13 / Y 2.81 | — | 0.40 ms | ✗ z_fps 30 < 57 |
