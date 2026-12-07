# Tests and results

What each placement of the pipeline costs, measured once on one build. Every
number below comes from **one session** — `docs/reports/recheck_20261205/`, 98
runs on 2026-12-05 — and is regenerated from those run folders by
`tools/results_sheet.py`, which fails (`--check`) if a table stops matching them.

## Aim

If the game already runs locally, what does each placement cost, and where does
each one break? Four questions, one table each:

1. **the ladder** — All Cloud, Offload A/B, Offload C, All Edge, client render;
2. **where local rendering stops paying** — the renderer draws the same frame N times;
3. **what a weak client changes** — only the client's renderer is loaded;
4. **what a transient does** — a 300 ms spike on the X↔Y leg.

## Rig and protocol

| role | host | logical CPUs | link |
|---|---|---|---|
| X — cloud | lab PC `matslabsungky` | 12 | Tailscale direct to Y |
| Y — middle | home PC `chicken-mother` | 16 | the same link; LAN to Z |
| Z — end | laptop | 8 | LAN to Y |

- **X↔Y carries an injected 100 ms delay** in the `100 ms injected` block, so the WAN cost is
  reproducible rather than a property of the evening. The `none (real link)` block ran without it.
- **Every run: 5 s warm-up + 60 s window** (~600 samples at 10 Hz), repeated round-robin.
- **One build**, three long-lived tier processes, dashboard closed, client window visible.
- **Gates** (`common.compare.validity`): samples present · the leg the row pays actually probed ·
  no tick ever stepped backwards · no channel stall · the client kept up (≥57 fps on a preset,
  ≥90 % of its own tick rate on a chain). A failing row keeps its place and prints `✗`.
- Rows whose declared render load was not applied are dropped from every average.

## How to read the numbers

| column | unit | caveat |
|---|---|---|
| `e2e p50`, `p90` | ms | `e2e_raw` — the per-sample latency, **not** the dashboard's EMA. `p90` is the tail this report quotes |
| `Z fps` | frames/s | a client at 60.0 fps can still be seconds behind — read it with `e2e` |
| `CPU X/Y/Z` | cores of **one process** | Task Manager shows a percentage of the whole machine: divide by 12 / 16 / 8 |
| `n (runs)` | count | 2–7 per combination; the range is the honest error bar, which is why the history file keeps the spread |
| `machine` load | whole-machine CPU busy (%), RAM, and the three busiest processes over the run | % / MB / names | recorded from 2026-12-05: every run of the grid session carries it, the 12 cells measured earlier record each tier's own CPU only. The tiers themselves appear in `top` as `python.exe` |
| `wire` | kbit/s on the leg the pattern pays for - X->Y for All Cloud and Offload A/B (`frame_kb.x`), Y->Z for All Edge, state down for client render, state up for Offload C | kbit/s | derived from the achieved frame size x the rate, **not** the configured bitrate; a chain's state rate is its tick rate, so its figure is small |

## 1. Combinations

One line per combination measured in the session. `stress (raster ×32)` is the load axis
(`render_overdraw`): the renderer draws each frame 32 times at the same positions, so pixels,
bitrate and state are unchanged and only raster cost scales.

<!-- generated: begin combinations -->
**Condition: 100 ms injected**

| placement | video | workload | condition | n (runs) | e2e p50 (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) | CPU X/Y/Z (cores) |
|---|---|---|---|---|---|---|---|---|---|
| All Cloud | 1280x720 @ 60 Hz | medium | 100 ms injected | 5 | 183.6 | 257.8 | 60.0 | 3391 | 0.87 / 0.07 / 0.70 |
| All Cloud | — | stress (raster ×32) | 100 ms injected | 2 | 234.6 | 612.1 | 58.9 | 3282 | 1.43 / 0.06 / 0.66 |
| Offload A/B | 1280x720 @ 60 Hz | medium | 100 ms injected | 5 | 156.4 | 203.7 | 60.0 | 3391 | 0.93 / 0.10 / 0.68 |
| Offload A/B | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 2 | 166.1 | 186.8 | 60.0 | 3318 | 1.35 / 0.08 / 0.68 |
| All Edge | 1280x720 @ 60 Hz | medium | 100 ms injected | 7 | 22.6 | 26.6 | 60.0 | 2015 | 0.00 / 0.92 / 0.67 |
| All Edge | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 4 | 73.0 | 84.7 | 51.7 ✗ | 1712 | 0.00 / 1.41 / 0.63 |
| client render | 1280x720 @ 60 Hz | medium | 100 ms injected | 5 | 10.3 | 12.0 | 60.0 | 4300 | 0.00 / 0.08 / 0.20 |
| client render | 1280x720 @ 60 Hz | stress (raster ×32) | 100 ms injected | 6 | 15.8 | 18.1 | 60.0 | 4300 | 0.00 / 0.06 / 0.74 |

**Condition: none (real link)**

| placement | video | workload | condition | n (runs) | e2e p50 (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) | CPU X/Y/Z (cores) |
|---|---|---|---|---|---|---|---|---|---|
| Offload C | 1280x720 @ 60 Hz | medium | none (real link) | 3 | 58.5 | 112.4 | 16.8 | 9 | 0.01 / 0.32 / 0.30 |
| Offload C | 1280x720 @ 60 Hz | stress (raster ×32) | none (real link) | 2 | 71.1 | 131.8 | 15.9 | 8 | 0.01 / 0.45 / 0.28 |
| All Edge | 1920x1080 @ 30 Hz | medium | none (real link) | 3 | 41.9 | 47.8 | 30.0 ✗ | 1991 | 0.00 / 1.10 / 0.71 |
| client render | 1280x720 @ 60 Hz | heavy | none (real link) | 5 | 10.7 | 12.4 | 60.0 | 10471 | 0.00 / 0.14 / 0.24 |
| client render | 1920x1080 @ 60 Hz | medium | none (real link) | 5 | 14.5 | 16.0 | 60.0 | 4300 | 0.00 / 0.07 / 0.44 |

**Condition: 300 ms spike on the X↔Y leg (5 s at t=25 s)**

| placement | video | workload | condition | n (runs) | e2e p50 (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) | CPU X/Y/Z (cores) |
|---|---|---|---|---|---|---|---|---|---|
| All Cloud | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 81.0 | 194.2 | 60.0 | 3429 | 0.89 / 0.08 / 0.70 |
| All Edge | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 22.6 | 25.9 | 60.0 | 2015 | 0.00 / 1.02 / 0.68 |
| client render | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 9.0 | 10.4 | 60.0 | 4300 | 0.00 / 0.08 / 0.18 |
| legacy auto | 1280x720 @ 60 Hz | medium | 300 ms spike (5 s @ t=25 s) | 3 | 20.5 | 81.3 | 60.0 | 2 | 0.56 / 0.43 / 0.67 |

<!-- generated: end combinations -->

Four footnotes to the table above:

- **Offload C sits in the `none (real link)` block** because its plan is a chain and carries no
  baseline delay event. A 100 ms-injected variant is on the backlog so the row becomes comparable;
  until then compare it by tick rate, not by latency.
- **`client render` does not cross the X↔Y leg**, so the latency condition is irrelevant to it —
  its state comes down the Y↔Z LAN. It appears under the condition its plan happens to declare.
- **`legacy auto` is a policy, not a placement** (†): it moves the pipeline when a threshold is
  crossed, so its row describes the state it spent the window in. In this session `x_fps` was 0.56,
  i.e. it did not switch.
- **One stress row shows `—` for video**: its plan lacked the video block when it ran. The plan is
  fixed and the row is re-measured in the next session.

## 2. Load sweeps

The two curves behind the `stress` column and the crossover finding. Same pixels, same bitrate,
same state — only the raster cost (or the client's share of it) changes.

<!-- generated: begin curves -->
**Render load — CPU rasterisation only: the renderer draws the same frame N times** (`render_overdraw`). This stresses the software renderer and nothing else; a GPU renderer would barely notice it, so the boundary below is a property of this implementation rather than of the placement.

| raster passes (×) | client render: Z render + present (ms) | client render: Z fps (1/s) | All Edge: Y render + encode (ms) | All Edge: Z fps (1/s) |
|---|---|---|---|---|
| ×2 | 2.5 | 60.0 | 7.5 | 60.0 |
| ×4 | 2.8 | 60.0 | 7.7 | 60.0 |
| ×8 | 3.8 | 60.0 | 10.7 | 60.0 |
| ×16 | 6.6 | 60.0 | 13.3 | 60.0 |
| ×32 | 11.4 | 60.0 | 19.3 | 51.7 |
| ×64 | 20.7 | 47.2 | 33.1 | 29.6 |

**Client load — only End Z's renderer is loaded** (`client_overdraw`, Y stays at ×1):

| client raster passes (×) | Z render + present (ms) | Z CPU (cores) | Z fps (1/s) | client render e2e p50 (ms) |
|---|---|---|---|---|
| ×4 | 3.1 | 0.24 | 60.0 | 10.0 |
| ×8 | 3.8 | 0.29 | 60.0 | 10.7 |
| ×12 | 5.4 | 0.39 | 60.0 | 12.9 |
| ×16 | 6.6 | 0.44 | 60.0 | 13.9 |
| ×32 | 11.6 | 0.74 | 60.0 | 15.1 |
| ×48 | 16.1 | 0.98 | 60.4 | 114.3 |
| ×64 | 20.8 | 1.00 | 47.1 | 3216.1 |

<!-- generated: end curves -->

## 3. Not in the grid

Three cells cannot be re-measured on the current build: the hardware-codec cell needs a different
encoder/decoder, the calibrated fallback sets its thresholds through the environment, and the floor
has no placement at all. They are kept in the repository and quoted from their own session.

<!-- generated: begin exceptions -->
| raster passes (×) | All Edge: e2e p50 (ms) | All Edge: Z fps (1/s) | client render: e2e p50 (ms) | client render: Z fps (1/s) | Z decoder |
|---|---|---|---|---|---|
| ×16 | 26.9 | 60.0 | 14.2 | 60.0 | `mixed: h264, h264_qsv` |
| ×32 | 80.8 | 46.8 | 15.4 | 60.0 | `h264` |
| ×64 | 112.9 | 30.3 | 2205.3 | 52.2 | `h264` |

| run | conditions | n (runs) | e2e p50 (ms) | Z fps (1/s) | why it is not a grid row |
|---|---|---|---|---|---|
| legacy fallback, calibrated | 720p60, medium, 200 ms for 15 s, pipeline moved to Y | 1 | 19.7 | 60.0 | the thresholds are environment settings, not a plan field |
| legacy fallback, calibrated | 720p60, medium, 200 ms for 15 s, pipeline stayed on X | 1 | 65.0 | 60.0 | the thresholds are environment settings, not a plan field |
| local play (floor) | one machine, no network, 720p60, medium | 3 | 0.92 | 58.9 | `tools/local_bench.py`: no placement, no tier to attribute |

<!-- generated: end exceptions -->

## 4. What the numbers say

**4.1 Placement is worth ~88 %, and the codec the last 12 ms.** On the 100 ms link: All Cloud
183.6 ms → Offload A/B 156.4 (−14.8 %) → All Edge 22.6 (−87.7 %) → client render 10.3 ms
(−94.4 %). The big step removes a **network leg**; the small one removes the **encoder and
decoder** (Y encode ~5 ms + Z decode ~4.8 ms, less ~1.5 ms of state restore).

**4.2 The ladder moves CPU; it does not remove it.** All Cloud puts 0.87 cores on X and 0.70 on
every client; All Edge puts 0.92 on Y; client render needs **0.20 on Z and nothing elsewhere**.
A streamed frame costs ~1.6 cores *somewhere* whichever tier renders, because a codec is always in
the path. Drawing the frame on the client costs about a third of what decoding it costs — that is
the result in one line, and it is why the pattern needs the game code on the client.

**4.3 Drawing locally holds 60 fps to ×32; the server breaks at half that load.** Client render
costs 11.4 ms per frame at ×32 and still holds 60.0 fps; at ×64 it costs 20.7 ms and drops to
47.2 fps. All Edge crosses the same line much earlier — 19.3 ms at ×32 (render **and** encode on
one tier) and 51.7 fps, 33.1 ms and 29.6 fps at ×64. Streaming therefore does not rescue a game
that is too heavy for the client: the server has to render it too, plus an encode.

**4.4 Overload fails in two shapes.** At ×64 the video path loses frames but keeps latency bounded
(All Edge 29.6 fps, e2e 116.9 ms — the ×64 row of `sheets.md`); the state path keeps its frame rate
and loses *synchrony* (client render 47.2 fps at 3,216.1 ms). The state path has no backpressure —
the fix is the rule the video path already follows, and it is recorded as future work.

**4.5 Streaming becomes the cheaper client at ≈ ×32.** With only Z's renderer loaded, its
per-frame cost rises 3.1 → 11.6 ms (×4 → ×32) for 0.24 → 0.74 cores, while the streamed path holds
60.0 fps at 0.92 cores on Y. The crossover is a **client render cost of ≈ 7 ms per frame**; past
×48 the client path starts queueing (114.3 ms) and at ×64 it collapses (3,216.1 ms) while the
stream is still smooth. The crossover is about one tier's per-frame cost, not about the network.

**4.6 A transient is filtered by placement, not by a fallback.** A 300 ms spike on the X↔Y leg
costs All Cloud 113.2 ms of p90 over its own median (81.0 ms p50 → 194.2 ms p90) while All Edge
(p90 25.9), client render (10.4) and the legacy row (81.3) barely move: the spike is not absorbed,
it is *not paid*, because those patterns have nothing on that leg. The legacy row shows what a
fallback adds instead: a 20.5 ms p50 with an 81.3 ms p90, i.e. the window is spent in two different
states.

**4.7 A pixel crossing costs a tick rate.** Offload C is the only flow-controlled chain here:
58.5 ms e2e, but **16.8 fps**, because it runs at one tick per round trip. Quoting its latency
without the tick rate would make it look like the second-best placement; it is fourth.

**4.8 Hardware encoding does not move this pipeline, and the reason is measurable.** Rebuilding Y on
`h264_nvenc` (RTX 2070 SUPER) and sampling the card (`environment.codecs` names the encoder,
`environment.machine.y.gpu` counts it: encoder utilisation **0.0 %** under `libx264`, **18.8 %**
under NVENC, so the hardware was demonstrably running) leaves the encode stage at **4.1 ms against
5.0 ms at 720p60** (−18 %, end-to-end unchanged at 14 ms) and **12.2 ms against 12.1 ms at
1080p60** — no change at all. The stage is not the transform: `H264Encoder.encode_surface` converts
every frame on the CPU (`tobytes` → `VideoFrame.from_bytes` → `reformat(yuv420p)`), which measures
**8.1 ms at 1080p**, more than the GPU saves, and the frame still has to be uploaded. Hardware pays
only from a zero-copy path — render on the GPU and encode the texture — which a software renderer
cannot provide; under the ×16–×64 loads of §4.3 it was *worse*, because the upload and the NVENC
session then compete with the renderer for the same cores. The same cell also shows where 1080p60
really saturates: render 4.7 + encode 12.1 = **16.8 ms against a 16.7 ms frame budget**, a knife
edge, with the queue drifting 62–2,188 ms across repeats and End Z at 50–56 fps. Both arms ran with
End Z on Y's host, so this comparison is within-session and its absolutes are not comparable to the
laptop-Z sessions.

## 5. Conclusion

**Placement is the dominant variable, and each step removes something different.** Moving the
pipeline off the cloud box removes a network leg (−88 % of the latency); removing the codec removes
the encode and the decode, and with them the tier that saturates first. Neither is free: a streamed
frame costs ~1.6 cores somewhere whichever tier renders, while client render costs 0.20 cores on the
client and nothing on the other two tiers — and the price is that the client needs the game code,
the authoritative state, and a backpressure rule this implementation does not yet have.

## 6. Boundaries

- **One link, one session.** X↔Y was injected at 100 ms; the `none` block used the real link, which
  drifts (63–165 ms across days). The Y↔Z LAN hop drifts too (5–6 ms in one session, 10–14 in
  another) and moves every edge-side absolute value by several ms — `docs/test_history.md` records
  the comparison.
- **Z is on the LAN.** A remote client adds a leg this matrix does not have — and client render,
  which sends state rather than pixels, is exactly the pattern whose ranking would change.
- **One game, one seed**, 2D sprites: the boundary in §4.3 is a boundary of this renderer.
- **A software renderer and a CPU codec.** Every figure comes from pygame software rasterisation
  plus `libx264`/`h264`; the accelerator sits at **0.0 %** unless a tier is rebuilt on NVENC (§4.8).
  The load axis is therefore **CPU rasterisation only** — a GPU renderer would barely notice ×64 —
  so the capacity boundary is a property of this implementation, not of the placement. §4.8 is not a
  verdict on GPU-accelerated pipelines, where the frame is born on the GPU and the encode is nearly
  free; it is a verdict on bolting a GPU codec onto a software renderer.
- **60 Hz ceiling.** A cell at 60.0 fps has unknown headroom; only the stage costs say how much.
- **What else ran on the machines** is recorded only from 2026-12-05 (`environment.machine`: busy %, RAM and the busiest three processes per tier); from 2026-12-07 it also names each tier's codec (`environment.codecs`) and, where the host has an NVIDIA card, the GPU's utilisation, encoder/decoder counters and memory (`environment.machine.*.gpu`). The earlier cells cannot be backfilled, and one of them - All Cloud at x32, 40.1 fps against 58.9 with identical stage costs - is exactly the case that field explains.
- **Small n.** 2–7 runs per combination; a difference smaller than the recorded range is not
  claimed as an ordering.

## 7. Where the evidence is

| what | where |
|---|---|
| the runs themselves | `docs/reports/recheck_20261205/runs/<id>/` (`.json`, `.csv`, `.png`) |
| the hardware arms of §4.8 | `docs/reports/hardware_1080p/` (README, both tables, 12 runs) |
| the session manifests | `docs/reports/recheck_20261205/manifest_*.json` |
| every run behind every median | `tools/results_sheet.py --full` → `docs/reports/recheck_20261205/sheets.md` |
| what was measured before, and why it changed | `docs/test_history.md` |
| how to re-measure | `tools/rerun_all.ps1`, `tools/archive_dataset.ps1` |

