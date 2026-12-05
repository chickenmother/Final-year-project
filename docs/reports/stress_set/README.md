# Stress set (does compute ever matter?)

> **Status: superseded - runs kept locally.** This folder keeps the published tables and the
> session manifest. The raw run folders (one `.json` / `.csv` / `.png` per report) are **not** in
> the repository, because `logs/` is git-ignored; they are on the measurement machine at
> `logs/reports/archive/stress_set/runs/`.
>
> Every number the report quotes comes from [docs/tests_result.md](../../tests_result.md), which
> uses one session on one build (`docs/reports/recheck_20261205/`). What this dataset measured,
> and what changed since, is recorded in [docs/test_history.md](../../test_history.md).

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

## Attempt 3 — 1080p60 with the client window fixed: **still past the cliff, now measured** (2026-12-01)

Attempt 1 blamed Z's fixed 720p window for part of the 1080p failure. That specific cause is now gone
(W4a): Z's window follows the stream (`FYP_WIN_SIZE=auto`), every report records
`environment.z_display`, and this run's reports confirm `{"mode":"auto","size":[1920,1080]}` on a
1920x1080 panel — a 1:1 window with **no client-side scaling**. Reports:
`logs/reports/ws5_capacity_1080p.md`, `ws5_stress_edge_1080p.md`, `ws5_stress_cloud_1080p.md`
(raw reports `20261201-134601`, `20261201-134726`, `20261201-134754`, `20261201-134907`,
`20261201-134935`).

| row | n | z_fps | z_decode p50 | other | verdict |
|---|---|---|---|---|---|
| capacity gate (medium, All Edge, 1080p60) | 1 | 50.4 | **11.65 ms** | y_fps 60, e2e 913 ms | invalid (`z_fps 50 < 57`) |
| All Edge (heavy, 1080p60) | 2 | **46.7 / 46.1** | 12.6 ms | y_fps 57 / 58, e2e 883 / 1646 ms | invalid (`z_fps 46/47`) |
| All Cloud (heavy, 1080p60) | 2 | **3.7 / 11.9** | 10.6 / 11.2 | x_fps **4 / 1**, rtt **3684 / 7315 ms** | invalid; path collapse |

**Decomposition of the client ceiling.** With the window at 1:1 the client's per-frame cost is now
`1/z_fps ≈ 19.8 ms = 11.65 ms decode + ≈8.2 ms present` (a 1920x1080 software blit + flip on the
laptop). Before W4a the same laptop ran 47–54 fps; it now runs 46–50 fps, so the downscale was real
but small — **the present path, not the window policy, is what caps 1080p60 on this client**.

**The rest of the cliff is not the client.** All Edge at 1080p60 also has Y producing only 57–58 fps
(Y render 5.4–5.6 + encode 12.8–14.0 ms/frame), and All Cloud over the real WAN collapses to
**4 fps with a 3.7 s RTT probe** — TCP backpressure once the 8 Mbps/1080p stream exceeds the uplink,
which is why X's loop cannot step the game at all. This reproduces attempt 1's `x/y/z 4 fps` exactly.

X's compute ceiling is now quotable in isolation: **render 7.11/7.16 + encode 20.50/20.62 ms per frame
⇒ ≈36 fps** at 1080p under the heavy workload *before* any network cost, i.e. All Cloud could not hold
1080p60 even on a perfect link. Table: `comparison_stress_1080p_auto.md` / `.csv`.

**Finding:** 1080p60/8 Mbps is past this testbed's capacity at *every* tier with a codec in the path —
client present (~50 fps), edge encode (~57 fps), cloud render+encode (~36 fps) and the WAN path
(4 fps) — so these rows are **capacity evidence, not placement measurements**, and they stay out of the
headline table. The usable stress point remains 720p60. Making 1080p60 a measurement row would need a
pipelined client present path (decode frame *n+1* while blitting *n*, which would fit 12 ms of decode
inside a 16.7 ms frame), a faster X and a faster link — all out of scope here and recorded as future
work.

**Update (same day): one configuration *does* do 1080p60 — the codec-free one.** `client_render`
(D+E on End Z, no encoder anywhere) holds **60.0 fps at 1920×1080 for 12.50 ms** (10.80–14.20, n=2,
`z_fps` 60.0, `z_render` 3.6 ms), i.e. +1.45 ms over the 720p60 row and **no frames lost** — because the
wire payload is game state, which does not care about resolution. See
`docs/reports/client_render/README.md` (addendum). The capacity finding above stands for every
pixel-streaming configuration; it is the *codec*, not the resolution, that this testbed cannot afford.

**Correction (same day, later): All Edge at 1080p60 is *marginal*, not impossible — and the original
"invalid" verdict measured throughput starvation, not the client.** Re-measured after the resource
instrumentation was added (`20261201-183040`, `20261201-183217`, heavy, n=2):

| | this morning (stress set) | re-measured |
|---|---|---|
| e2e p50 | 883 / 1646 ms | **59.20 / 50.25 ms** |
| `z_fps` | 46.7 / 46.1 | **59.7 / 59.9** (valid) |
| `rtt_zy` p50 | 825 / 1517 ms | 37 / 43 ms |
| Z per frame | decode 12.6 ms (copy/present not yet measured) | decode 8.6 + copy 2.9 + present 1.7 = **13.2 ms** |
| Y per frame | render 5.4 + encode **13.8** ms | render 4.0 + encode **9.97** ms |

The morning runs were **backlogged**: Y's 1080p encode took 13.8 ms against a 16.7 ms budget, so the
producer fell below 60 fps, the queue grew, the RTT probe (which shares the socket) inflated to 800–1500 ms
and the client starved to 46 fps. With Y at 9.97 ms both ends fit inside 16.7 ms and the row is valid.

So the honest statement is: **All Edge at 1080p60 sits on the cliff with ~2 ms of margin** — it holds
60 fps when the encoder stays under its share, and collapses into a backlog (not a gradual slowdown)
when it does not. Two corollaries worth carrying into the report:

- **`rtt_zy` inflates with client load** (37–43 ms here while the real LAN hop is a few ms), because the
  probe shares Z's socket and Z is at 79 % of its frame budget. Do not read it as wire latency on a
  saturated client.
- A **backlog is not a slower row, it is a different regime**: once the producer is below the consumer's
  rate, e2e and the RTT probe both grow without bound, which is why the validity gate (fps) caught it.

## Caveats

- n=2 for the stress rows (vs 3 in the campaign): the stress set was a probe, not the final dataset.
  Campaign v2 (W7) will use 5.
- The heavy p90 (884 ms) shows the tail growing faster than the median — consistent with queueing on
  the cloud path, and another reason to quote min/median/max rather than a single number.
- The `reason: error` abort in attempt 1 no longer reproduces: with the WS5 handshake fixes, both
  runs of both 1080p plans completed in a single session (`#1 try 1`, `#2 try 1`, no retries), so the
  abort was the lost-start defect, now fixed and logged in `environment.error` when it does happen.
