| Pattern | Report | chain | rtt p50 | e2e p50 | e2e − n·rtt | Δ vs baseline | p90 | X / Y / Z fps | ticks/s · back · timeouts | render p50 | encode p50 | upload | rtt_zy p50 | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| custom | `20261130-162720` | A,B,C,D,E→Y | 34.10 ms | 15.90 ms | — | +0.00 ms (+0.0%) | 17.32 ms | 0 / 60 / 60 | 60.0 · 0 · 0 | Y 0.67 | Y 4.92 | — | 7.20 ms | ok |
| custom | `20261130-162750` | A,B→X · C,D,E→Y | 43.00 ms | 53.80 ms | 10.80 ms | +37.90 ms (+238.4%) | 55.02 ms | 0 / 20 / 21 | 20.4 · 0 · 0 | Y 0.58 | Y 4.82 | — | 1.10 ms | ok |
| custom | `20261130-162819` | A→X · B→Y · C,D,E→X | 47.60 ms | 88.40 ms | -6.80 ms | +72.50 ms (+456.0%) | 90.28 ms | 12 / 12 / 12 | 11.9 · 0 · 0 | X 0.53 / Y 0.58 | X 6.12 / Y 4.82 | — | 1.00 ms | ok |
