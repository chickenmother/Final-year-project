# Stress set (does compute ever matter?)

Same three machines as the campaign (X lab over Tailscale, Y home, Z laptop), X↔Y delayed 100 ms,
but the **load** is turned up. Two attempts, one usable and one that found the testbed's cliff.

## Attempt 1 — heavy + 1080p60 @ 8 Mbps: **saturated, not measurable** (`comparison_stress.*`)

| row | result | why it failed the gates |
|---|---|---|
| capacity gate (medium, All Edge, 1080p60) | e2e p50 **1408 ms**, `z_fps 47` | e2e is already 818 ms at t=0.38 s — a per-frame cost, not a backlog: **Z's window is still 1280x720**, so every 1080p frame is software-downscaled per frame. Needs W4 (Z display size) before 1080p can be measured at all. |
| All Cloud (heavy, 1080p60) | e2e p50 **4964 ms**, x/y/z **4 fps**, `x_encode 20.3 ms`, `rtt 3806 ms` | X cannot encode 1080p60 in real time under the heavy sim (20.3 ms/frame ⇒ ~49 fps ceiling, and the loop also steps the game). The socket drowns: the RTT probe queues behind frames (3.8 s), so the whole pipeline degrades to 4 fps. |
| All Edge (heavy, 1080p60) | **aborted at 8.1 s, `reason: error`, 0 samples** | Y's run ended early with an error under the same overload. Not published as data; flagged for investigation. |

**Finding:** at 1080p60/8 Mbps this testbed saturates on *both* ends (client downscale, cloud encode),
so it measures hardware, not placement. The honest stress point is 720p60.

## Attempt 2 — heavy + 720p60: the usable stress set (`comparison_stress_720p.*`)

| pattern | n | e2e p50 (median) | min–max | spread | e2e − rtt | p90 | valid |
|---|---|---|---|---|---|---|---|
| all_cloud | 2 | **199.40 ms** | 185.40–213.40 | 14.0 % | **33.60 ms** | 884.62 ms | ok |
| all_edge | 2 | **27.57 ms** | 27.20–27.95 | 2.7 % | — | 30.73 ms | ok |

Versus the campaign (medium, 720p60, n=3): All Cloud 188.10 ms with a pipeline share of 23.30 ms;
All Edge 30.20 ms.

**Finding:** going medium → heavy at the same video setting grows the **pipeline share by +10.3 ms
(23.30 → 33.60 ms, +44 %)** while the network legs are unchanged. Compute does become visible under
load — and it is still roughly **one sixth of a single crossing** (33.6 vs 100 ms injected + link), so
the placement conclusion holds at this load. All Edge stays flat (30.2 → 27.6 ms, within noise).

## Caveats

- n=2 for the stress rows (vs 3 in the campaign): the stress set was a probe, not the final dataset.
  Campaign v2 (W7) will use 5.
- The heavy p90 (884 ms) shows the tail growing faster than the median — consistent with queueing on
  the cloud path, and another reason to quote min/median/max rather than a single number.
- The `reason: error` abort in attempt 1 is a real defect under overload; it needs Y's console to
  diagnose (`logs` from the Y window) and should be reproduced deliberately before W7.
