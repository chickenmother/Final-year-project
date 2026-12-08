# Tier 0 - 1080p30 baseline (100 ms injected)

12 runs, 2026-12-08 12:13-12:25, four placements x 3 repeats at **1920x1080 @ 30 Hz**,
medium workload, with the 100 ms injected WAN leg.

| placement | e2e p50 (ms) | p90 (ms) | Z fps | notes |
|---|---|---|---|---|
| All Cloud | 197.4 | 244.4 | 30.0 | fits 33.3 ms budget cleanly (`CPU 111/8/75`) |
| Offload A/B | 177.3 | 196.9 | 29.9 | fits 33.3 ms budget cleanly (`CPU 116/10/71`) |
| Offload D/E | 178.0 | 202.0 | 3.2 | 6.3 ticks/s lockstep chain; `stream_every=2` emits every 2nd tick |
| All Edge | 36.2 | 43.8 | 30.0 | edge LAN only (`CPU 1/108/70`) |

Dropping from 60 Hz (`16.67 ms` budget) to 30 Hz (`33.33 ms` budget) resolves the Cloud X
software collapse completely: `All Cloud` and `Offload A/B` hold 30.0 fps cleanly, confirming
the 1080p60 collapse is CPU/event-loop capacity rather than network bandwidth.
