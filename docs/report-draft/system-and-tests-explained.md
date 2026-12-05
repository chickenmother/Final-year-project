# How the system and the tests work

Briefing for discussion with the instructor. Written to be read without the codebase: plain
language first, numbers second, and the decisions still open at the end. Every number here is
traceable to a report folder listed in §15.

## 1. The question

Cloud gaming splits one game frame across a network. The usual argument is "put the heavy work in
the cloud", but the work is **ordered** — input must be processed before the scene can be rendered,
and rendered before it can be encoded. Every stage moved to the far machine inserts a network round
trip *into the middle of the frame*, and that cost is usually far larger than the compute saved.

This project builds a three-tier game plus a measurement harness to answer, quantitatively: **which
stage of a frame should run on which tier, and what does each choice cost in latency, throughput
and bandwidth?**

## 2. The three machines

| tier | role | machine used |
|---|---|---|
| **X — Cloud** | authoritative simulation, high-quality renderer, H.264 encoder | lab PC, reached over Tailscale (direct, ~32–38 ms TCP connect) |
| **Y — Edge** | router/proxy, fallback renderer, test runner, dashboard | home PC |
| **Z — Client** | display, input sampling, decode | laptop (~2 ms from Y) |

The important detail is that **Z is a separate machine from Y** — the intended deployment, where the
edge sits next to the user. Every configuration therefore pays a Y→Z hop; only the cloud patterns
pay the X↔Y hop as well.

## 3. How one frame is decomposed

The game runs a deterministic 60 Hz tick, split into named tasks:

- **A** input + movement/physics + damage detection (builds a "pending damage" queue)
- **B** bot AI + bullets (adds to that queue)
- **C** applies the damage: score, deaths, waves, pruning (consumes the queue)
- **D** render the frame
- **E** encode it (H.264, target bitrate + keyframe interval)
- **L** leaderboard write (SQLite, always on X) · **U** leaderboard screen (always on Z)

A **placement pattern** says which tier runs each of A–E.

## 4. The placement configurations

| pattern | A,B,C | D,E | Frame path |
|---|---|---|---|
| **All Cloud** | X | X | input → X → frame → Y → Z (one WAN round trip) |
| **Offload A/B** | A,B on Y, C on X | X | input → Y → X (state upload) → frame → Y → Z (one WAN round trip + upload) |
| **All Edge** | Y | Y | input → Y → frame → Z (**no WAN at all**) |
| **Client render** | Y | **Z** | input → Y → **state** → Z (no WAN, and **no encoder at all**) |
| **custom chains** | any split | any split | one network leg per boundary crossed |

Free placement allows any of the 32 A–E assignments (L is pinned to X, U is local to Z), so the
harness can price each individual split. *Client render* is the extreme end of that axis: rendering is
moved to the consumer, which removes the codec from the path entirely (section 11a).

## 5. The legacy whole-pipeline fallback (the baseline this work improves on)

Before task placement existed, the system could only move the *entire* pipeline. Y sat as a proxy:
X ran A–E while the link was healthy, and if the X↔Y round trip stayed above **80 ms** for **3
consecutive probes** (probes are 200 ms apart, so ≈0.6 s), Y took over **all five stages** itself
and streamed from there (`EDGE Y`). It returned to the cloud only after the RTT had been **below
50 ms for 3 s** (hysteresis, so it does not flap). `mode` is per plan: `auto` (this behaviour),
`cloud` (pin X), `edge` (pin Y).

It is the coarse, binary version of exactly the question this project asks:

| | legacy whole-pipeline | task placement (this work) |
|---|---|---|
| unit of movement | the entire A–E pipeline | any single stage, or any chain |
| trigger | RTT crosses 80/50 ms, 0.6 s up / 3 s down | a plan (or a measurement), per pattern |
| what it can express | "cloud" or "edge" | "keep D and E on X, move A and B", "render here, encode there" |
| cost model | none — it just switches | measured per stage, per crossing |
| effect on the expensive tier | X goes **idle** in edge mode (wasted) | X stays busy with what it is good at |
| recovery | 3 s of good RTT, and the cloud state is stale (X steps lock-step on forwarded input) → visible rewind | none needed; no state to reconcile |

It also has a measurement flaw worth naming: the RTT it reacts to includes **X's own processing**, so
a busy X looks "far away" and the fallback can fire even when the network is fine.

**Measured** (`docs/reports/legacy_fallback/`, three machines, medium, 720p60, 200 ms injected at
t=10 s for 15 s, thresholds calibrated to the link at 200/170 ms):

![legacy switch and recovery](../../docs/reports/legacy_fallback/legacy_switch_recovery.png)

| | value |
|---|---|
| switch X → Y | **t ≈ 11.6 s**, ~1.4–2 s after the delay was applied |
| latency before / after the switch | ~120–250 ms → **~20–30 ms** (while the RTT is still ~300 ms) |
| recovery Y → X | **t ≈ 28.8 s**, ~3.8 s after the delay cleared |
| X during fallback | **0 fps** — the whole cloud pipeline is idle |

The figure is the argument for this project in one picture: the fallback *does* recover the edge
latency, but only by moving everything, leaving X idle, and it cannot express anything in between.
Run with the **shipped defaults** (80/50 ms) on a link whose baseline is ~100 ms, Y switched to edge
*before the test started* and never returned — which is why every legacy run must record `mode_final`
and calibrate `FYP_HIGH_MS`/`FYP_LOW_MS` first.

**Methodological point:** placement runs **pin** the mode to the pattern's render tier, so the legacy
switch cannot fire in the middle of a placement measurement and corrupt it. That is why the campaign
rows stayed clean while the link drifted to 175 ms.

**Missing control:** no bundled plan uses `placement: legacy`, so the baseline has no recent measured
run under the current harness. A one-minute plan (`ws4_3_legacy_auto.json`: legacy + auto, delay
0 → 200 ms at t=10 s for 15 s → 0) would produce the canonical figure — e2e ≈ 200+ ms on cloud, a
step down to ~20–30 ms within ~0.6 s of the delay, then a step back ~3 s after it clears — showing
both the value and the coarseness of the legacy approach.

## 6. The measurement harness

A **test plan** is a small JSON file: workload (light/medium/heavy), duration, warm-up, input
pattern, seed, placement (or an explicit per-task table), optional video settings, and a **timeline
of events** (inject X ms of delay from second *n* to *m*, pause, switch mode/input).

Middle Y owns each run:

1. applies the plan (placement, video) and broadcasts `start` to X and Z;
2. steps the game at 60 Hz, routing each tick's tasks per the placement;
3. applies timeline events at their timestamps (e.g. raise the X↔Y delay to 100 ms);
4. samples **5 Hz** for the whole window;
5. writes a report folder: `<id>.json`, `<id>.csv`, `<id>.png`.

The report holds the plan, the environment (builds, the placement and video actually applied, the
crossings, the upload volume), the event log, the samples, and a summary of **p50/p90/p99/max** per
metric.

**Delay injection:** the X↔Y leg can be delayed by a fixed amount (one-way = injected/2). This is a
*model* of a WAN — deterministic and repeatable, but with no packet loss or jitter. It applies only
to X↔Y; the Y↔Z hop is the real local link.

## 7. What "latency" means here

| metric | definition |
|---|---|
| **e2e** (headline) | from the timestamp of an input at Z to the *first displayed frame* produced from it. Measured entirely on Z, so no clock sync is involved. |
| **e2e_raw** | the true per-frame value; the number the dashboard shows is a smoothed (EMA) version, which is why the report stores both |
| **rtt** | X↔Y probe every 200 ms (includes X's own processing — a busy X inflates it) |
| **rtt_zy** | Z↔Y probe, carried on the 120 Hz input messages (so it is quantised to ~8 ms) |
| **ticks/s** | how many game ticks were actually executed per second |
| **stage p50s** | per-task compute cost, recorded on the tier that ran it (sim, hit, render, encode, net) |

## 8. Flow control — the constraint that shapes the chain results

In the named patterns the pipeline is *pipelined*: the next tick can start before the previous frame
has been displayed, so all three run at 60 tick/s regardless of network delay.

For **custom chains**, the harness allows **one tick in flight**. Without it, a returning state from X
could overwrite a newer state on Y and the game clock would literally go backwards — it did, in 207
of 882 samples, before this was added. The consequence, accepted and documented: **a chain runs at
1/(round trip) ticks per second** — at 100 ms RTT, ≈8.6 tick/s for one crossing and ≈4.6 for two.
Chain rows must therefore be compared *per tick*, never on per-run totals.

Batching several ticks per crossing would "fix" the rate but change the game: damage is queued in
A/B and consumed in C, so running A/B × N then C × N discards N−1 ticks of damage. That option was
explicitly rejected.

## 9. What was run for the official dataset

1. **Capacity gate first** — can the client laptop actually decode 60 fps? (All Edge, 720p, 20 s).
   Result: **60 fps sustained**, so the whole matrix was fixed at **720p60 on both encoders**.
2. **Campaign** — X↔Y delayed a fixed **100 ms** so all patterns share one network condition; medium
   workload; 5 s warm-up + 60 s window; **5 repeats per pattern, run round-robin** so any drift in
   the link lands on every pattern; four patterns (All Cloud, Offload A/B, All Edge, Client render).
3. **Validity gates** (automatic) — a row is rejected if it has no samples, a zero RTT on the leg it
   actually pays, any backwards tick, any stall, or a client frame rate below 57 fps (chains are
   judged against their own tick rate instead). **All twenty runs passed, with no retries and no
   failed start**, in a single session (`docs/reports/campaign_v2/`).

## 10. The result

Medians of **5 repeats** (three physical machines, 100 ms injected, medium, 720p60):

| pattern | RTT | **e2e** | min–max | e2e − n·rtt | vs All Cloud | p90 | upload |
|---|---|---|---|---|---|---|---|
| All Cloud | 161.8 ms | **178.7 ms** | 174.7–180.6 | 16.9 ms | — | 207.3 ms | — |
| Offload A/B | 141.9 ms | 156.8 ms | 154.2–159.7 | 14.8 ms | **−21.9 ms (−12.2 %)** | 162.8 ms | ~520–535 KB/s |
| All Edge | (133.4, not paid) | **19.7 ms** | 18.2–22.4 | — | **−159.0 ms (−89.0 %)** | 23.2 ms | — |
| **Client render** | (133.4, not paid) | **9.3 ms** | 7.9–11.3 | 6.0 ms | **−169.4 ms (−94.8 %)** | 10.6 ms | 537 KB/s **down** |

1. **`e2e ≈ (number of network legs) × RTT + pipeline`**, with the pipeline share stable at 15–17 ms on
   the cloud rows and **6.0 ms when no codec is in the path** (client render). Placement buys or
   removes *network legs*; the remaining per-tick work is what the row quotes separately.
2. **Both edge-side patterns win decisively** because the 100 ms injection is on the X↔Y leg they never
   cross: All Edge −89 %, client render −94.8 %. The injected delay is visible in their RTT probe
   (133 ms) but not in their latency.
3. **All Edge costs 19.7 ms, not zero**, because the client is a separate machine: the edge tier pays
   the Y→Z hop (3–13 ms `rtt_zy` in this session) plus encode/decode. That is the intended deployment
   and must be stated exactly that way.
4. **Removing the codec is worth more than removing a short network leg**: encode+decode ≈10 ms, the
   LAN hop ≈4 ms. At 9 ms the run-to-run spread reaches 36.6 %, so quote min/median/max, not one
   number.

## 10. The result

Medians of 3 repeats (three physical machines, 100 ms injected, 720p60):

| pattern | RTT | **e2e** | e2e − RTT | vs All Cloud | p90 | upload |
|---|---|---|---|---|---|---|
| All Cloud | 164.8 ms | **188.1 ms** | 24.7 ms | — | 265.9 ms | — |
| Offload A/B | 143.2 ms | 162.0 ms | 19.2 ms | −26.1 ms (−13.9%) | 684.3 ms | 525–534 KB/s |
| All Edge | 135.1 ms | **30.2 ms** | — | **−157.9 ms (−83.9%)** | 47.7 ms | — |

1. **`e2e ≈ (number of WAN legs) × RTT + pipeline`**, with the pipeline share stable at 13–26 ms in
   every run. Placement buys or removes *network legs*; it does not change the per-tick compute.
2. **All Edge wins in every repeat** (−157.2 / −160.9 / −157.9 ms, ±1.2%) and its tail stays at
   42–50 ms while the cloud paths' tails reach 0.7 s and 1.7 s on that link.
3. **All Edge costs 30 ms, not zero**, because the client is a separate machine: the edge tier pays
   the Y→Z hop (~20–30 ms) instead of the WAN. That is the intended deployment and must be stated
   exactly that way.

## 11. The second half of the story: chains

With the game split freely, each boundary crossed costs one round trip. These four rows are from the
**single PC** with 100 ms injected, which isolates the crossing count as the only variable:

| chain | crossings | e2e p50 | tick rate |
|---|---|---|---|
| A–E on Y | 0 | 15.5 ms | 60.0 /s |
| A,B→X · C,D,E→Y | 1 | 118.8 ms | 8.6 /s |
| A–D→X · E→Y (pixels) | 1 | 121.9 ms | **1.9 /s (44 gate expiries)** |
| A→X · B→Y · C,D,E→X | 2 | 223.7 ms | 4.6 /s |

The same shape was then checked on the real link (X on the lab PC, Y and Z on one PC, no injected
delay): 15.9 / 53.8 / 88.4 ms for 0 / 1 / 2 crossings at 60 / 20.4 / 11.9 tick/s — **+34.7 ms per
crossing** against a 31 ms ICMP round trip. The "render here, encode there" split is the pathological
case: one 720p frame (~88 KB) per tick cannot feed the pipeline over a WAN, so it degrades to ~2 fps
even though its *latency* looks fine. Compute is cheap (render ≈2.6 ms, encode ≈3.3 ms against
~100 ms per crossing), which is why placement is a **throughput/compute** tool, not a latency tool.

Note for the report: the chain evidence is single-PC at 100 ms plus one two-machine field run — a
third-machine (Z on the laptop) chain matrix is *not* measured yet, unlike the preset campaign.

## 11a. Rendering on the client: deleting the codec

The extreme split is to move **D (render) and E (present) onto the client**: A/B/C run on the edge, Y
ships the authoritative game state (≈9 KB of JSON per tick) and Z draws it. **No encoder and no decoder
exist anywhere in the path** — the only per-tick cost is JSON serialise/parse plus a snapshot restore.

Measured on the three machines on one link, matched to All Edge (medium workload, 720p60, 5+60 s,
2 repeats each, no injected delay, all four runs valid):

| pattern | wire payload per tick | encode | decode | **e2e p50** | spread | p90 | tick/s |
|---|---|---|---|---|---|---|---|
| All Edge | H.264 720p60, 30–110 KB | Y ≈5 ms | Z 5.1 ms | **19.55 ms** | 5.6 % | 23.30 ms | — |
| **Client render** | JSON state, ≈9 KB | — | — | **11.05 ms** | 4.5 % | 12.73 ms | **60.0** |

**−8.50 ms (−43 %)**, and the chain holds the full 60 tick/s with 0 backwards steps and 0 gate
timeouts because nothing is returned to the sender (one leg, no round trip). The trade-off is real and
must be stated: **537 KB/s flows *to* the client**, the client must own the game code and hold the
authoritative state (a browser/phone thin client could not do this), and the trust model inverts — the
client can read and modify the state it renders. It is the fastest placement measured here, and the
clearest illustration that the codec (≈10 ms of the 15 ms pipeline) is worth more than a network leg
when the leg is short.

*(The numbers above are the matched pair from `docs/reports/client_render/`; campaign v3 re-measured the
same cells at n=5 and quotes 16.80 vs 8.00 ms — the ranking and the mechanism are identical, the
absolute values move with the LAN hop of the session.)*

**And it is the only configuration that does 1080p60.** The stress set found 1080p60 impossible
everywhere else — All Edge held 46–47 fps, All Cloud collapsed to 4 fps — both blocked by codec work
(Z decode 12.6 ms, X encode 20.5 ms). With no codec in the path, **1080p60 runs at 60.0 fps with no
frame loss**, and the price is now attributable rather than a single number: **+3.7 ms of client work**
(`z_render` 0.8 → 3.4 ms, `present` 1.1 → 2.2 ms) with the state channel **unchanged** (8,958 →
8,959 bytes per message). Campaign v3 measured 8.00 ms at 720p against 13.30 ms at 1080p; the part of
that difference not accounted for by the client's own work is that run's LAN hop. Resolution is nearly
free exactly where the payload is state rather than pixels.

## 11b. Who pays: the resource side of the same question

Latency says where the *frame* is; it does not say who does the *work*. Every tier therefore samples its
own process — CPU as **cores of one process** (`0.70` = 70 % of a single core; Task Manager divides by
logical CPUs, so multiply by `100 / logical_cpus` for the number a user sees), RSS in MB — sampled 4–5×
per second and re-based at the start of every run so a long-lived process cannot dilute a 60 s window.
Campaign v3 (same machines, same 100 ms, 5 repeats per cell):

| cell | X | Y | Z | total cores | Z per frame (ms) | RSS X/Y/Z (MB) |
|---|---|---|---|---|---|---|
| All Cloud | **0.85** | 0.06 | **0.69** | 1.60 | decode 4.8 + copy 1.2 + present 1.4 | 87 / 86 / 111 |
| Offload A/B | **0.93** | 0.08 | 0.68 | 1.69 | decode 4.6 + copy 1.2 + present 1.4 | 87 / 86 / 110 |
| All Edge | 0.00 | **0.90** | 0.68 | 1.58 | decode 4.8 + copy 1.1 + present 1.4 | 87 / 96 / 110 |
| client_render 720p | 0.00 | 0.06 | **0.19** | **0.25** | render 0.8 + present 1.1 | 87 / 87 / 108 |
| client_render 1080p | 0.00 | 0.06 | **0.41** | 0.47 | render 3.4 + present 2.2 | 87 / 88 / 120 |
| heavy + client_render | 0.00 | 0.11 | **0.25** | 0.36 | render 1.7 + present 0.9 | 87 / 86 / 108 |

*Cores of one process; the machines are not comparable in absolute terms (X 12, Y 16, Z 8 logical
CPUs), so read each column down the table, never across.*

Three readings matter, and the first one is the one that changes the argument:

1. **Placement is a transfer of cost, not a saving.** All Cloud → All Edge moves **169 ms** of latency
   and **0.85 core** of work from the cloud to the edge, and leaves the client where it was
   (0.69 → 0.68 cores, −1.4 %). A client that must decode pays for decoding whoever encoded.
2. **Deleting the codec is the only change that helps the client.** `client_render` takes Z from 0.68 to
   **0.19 cores** — a **3.6×** cut, because the decode (4.8 ms) and the PIL copy (1.2 ms) are simply
   gone — while also being **23× faster** than All Cloud. Across all three tiers it uses **0.25 cores
   against All Cloud's 1.60** (6.4×), and the producer side pays almost nothing (0.06 cores of sim +
   serialisation).
3. **The client's frame cost, decomposed.** On the decode path Z pays `decode 4.8 + copy 1.2 + present
   1.4` = **7.4 ms** per frame at 720p; on the render path `render 0.8 + present 1.1` = **1.9 ms**. At
   1080p the render path is `3.4 + 2.2` = **5.6 ms** against a software decode of **12.1 ms** (plus its
   copy). That ratio — the renderer is **3.9× cheaper than decode+copy+present at 720p and 2.7× at
   1080p** — is the whole reason a state-based client wins on this testbed, and it is also its boundary.

**The boundary, stated as a condition.** `client_render` is cheaper **iff**

> render\_per\_frame < decode + copy

and the two sides scale differently. Render scales with *entity count* only weakly: fitted from the two
profiles, **0.7 ms fixed + ~1.2 µs per entity**, so the `heavy` profile's 10× entities (5 → 50 bots, 40
→ 500 obstacles, 20 → 200 bullets/s) bought **+0.9 ms** (0.8 → 1.7 ms) — reaching the 6.0 ms
decode+copy of 720p would need **~4–6 k entities**, and the simulation (0.23 ms at 50 bots) would reach
~20–30 ms/frame long before that. Resolution does not flip it either: both sides are pixel-bound, so
720p → 1080p moves decode+copy from 6.0 to ~15 ms while render goes from 0.8 to 3.4 ms. What *does*
flip it is **per-pixel work** (3D, lighting,
post-processing — a heavier renderer rather than more objects) or a **hardware decoder** (QSV/NVDEC
≈1–2 ms instead of 4.6–12.1 ms, which moves the line to roughly "equal today"). Those are the cells
that would bound the claim empirically, and the reason it is written as a condition rather than as
"client rendering always wins".

**The bandwidth axis scales the other way.** The state channel is **O(entities), not O(pixels)**: measured
**8,958 bytes per message at 720p and 8,959 bytes at 1080p** (3,902 vs 3,901 messages — byte-identical
traffic), i.e. **537 KB/s** at 60 Hz and **1.31 MB/s** under the heavy workload (10× entities → 2.4×
bytes). The codec's *achieved* rate in the same session was **240 KB/s** for All Edge (4.0 KB/frame at
30 fps) and **414 KB/s** for All Cloud (6.9 KB/frame at 60 fps), so at 720p the state stream is
**~2.2× more bytes** than the edge codec; it only wins as the resolution climbs, because the codec's
cost is proportional to pixels and the state's is not. Cosmetic effects are the asymmetric case:
particles never enter the snapshot, so they cost the state channel **zero bytes** and the codec both
encode time and bits. Two axes, two answers — which is the honest shape of the result:

| | favours client rendering | favours the codec |
|---|---|---|
| **CPU** | a light renderer (ours: 1.9 vs 7.4 ms per frame) | a heavy per-pixel renderer, or a hardware decoder |
| **bandwidth** | high resolution (flat 537 KB/s at 720p *and* 1080p) | low resolution and a light scene (240 KB/s at 720p60) |

Archive: `docs/reports/campaign_v3/` (table, CSV, figure, session manifest, 30 raw reports).

## 11c. Where local rendering stops being viable — the render-load sweep

Section 11b's crossover was a *computed* boundary. It is now measured, with a knob that changes only the
renderer: **draw the scene N times per frame at the same positions**. Pixels, state and bitrate are
identical (a unit test asserts a ×4 frame is byte-for-byte equal to ×1), so the sweep adds raster work and
nothing else. Twelve cells, N ∈ {2,4,8,16,32,64} × {client render, All Edge}, 2 repeats, 24/24 valid
(`docs/reports/render_load/`):

| overdraw | client_render: Z ms/frame | Z fps | All Edge: Y ms/frame | Z fps |
|---|---|---|---|---|
| ×1 | 1.9 | 60.0 | 6.9 | 60.0 |
| ×8 | 2.9 | 60.0 | 10.7 | 60.0 |
| ×16 | 5.8 | 60.0 | 10.9 | 60.0 |
| **×32** | 10.2 | **60.0** | **18.6** | **56.2** |
| **×64** | **19.9** | **49.4** | **27.4** | **34.7** |

**The server breaks first, at about half the load.** All Edge leaves 60 fps between ×16 and ×32, because
Y must finish *render + encode* inside 16.7 ms and the encode alone is 5–6 ms; `client_render` still holds
60.0 fps at ×32 and only fails at ×64. The consequence is worth stating plainly, because it is the
opposite of the intuition the experiment was set up to confirm:

> **On this testbed, streaming never rescues a game that is too heavy for the client.** A streaming server
> renders the same scene *and* encodes it, so a client-rendered pipeline has roughly one encoder's worth of
> headroom more. What streaming buys is not "a heavier game than the client can draw" but "the client does
> not have to hold the game at all" — the CPU **transfer** of section 11b, and the resolution independence
> of section 11b's bandwidth table.

That is not a failure of the experiment; it is the result. It also names precisely what would reverse it:
take the codec off the CPU. With NVENC (≈2 ms of a dedicated engine instead of 5–6 ms of a core) and a
hardware decoder (≈1.5 ms instead of 4.8 ms), the server's per-frame CPU is just the render and the
client's is just a bounded decode — which is exactly why commercial cloud gaming is built that way, and why
the hardware cells are the next step rather than a nicety.

**The two pipelines fail differently, which was not planned.** At ×64 both are past budget:

| at ×64 | fps | e2e p50 | behaviour |
|---|---|---|---|
| All Edge | 34.7 | **100 ms** | the server is slow, so fewer frames exist; Z's queue is capped at 30 and it drops to the next keyframe → **loses frames, keeps latency** |
| client_render | 49.4 | **2,889 ms** | every tick still ships a snapshot and Z consumes them in order → **keeps a frame rate, loses synchrony** |

The state path has **no backpressure**: it reports 49 fps while showing a picture nearly three seconds old.
That is an implementation gap in this client-render path (the fix is the rule the video path already
follows — drop state when the client is behind), and it belongs next to the latency win as its cost:
**a state-based client that cannot keep up loses synchrony rather than frame rate.**

### 11c-i. The hardware codec was tried, and it did not move the boundary

The section above ends by naming what would reverse the result: taking the codec off the CPU. That was then
measured, and the answer was no — for a reason worth stating, because it is the difference between *the
argument* and *this implementation*.

| overdraw | libx264 (software) | **NVENC** | change |
|---|---|---|---|
| ×16 | 10.91 ms/frame → 60.0 fps | **14.77 → 60.0** | +3.9 ms |
| **×32** | 18.61 → **56.2 fps** | **19.79 → 46.8 fps** | **+1.2 ms, −9.4 fps** |
| ×64 | 27.37 → 34.7 fps | **29.52 → 30.3 fps** | +2.2 ms |

NVENC (RTX 2070 SUPER) did not reduce the encoder's CPU cost — it raised the server's per-frame cost and moved
the boundary *inward*. The encode stage itself was unchanged (4.5–5.6 ms vs 4.8–6.4 ms); what grew was the
CPU work around it: converting each pygame surface to yuv420p and uploading it, plus the NVENC session's own
bookkeeping, competing with the renderer on the same core. The client side is the same story: `h264_qsv`
decode ran at **18 fps against software's 60** (1.07 cores vs 0.68) because PyAV downloads every hardware
frame back to system memory.

So the honest statement is a bound on *this* pipeline, not on cloud gaming: **a CPU renderer feeding a
host-memory encoder pays more in copies than it saves in transform, and a decoder that downloads every frame
does too.** A zero-copy pipeline (D3D11 texture → NV12 → NVENC, and NVDEC → texture → present) is a different
architecture, out of scope here, and is where the hardware argument should be tested. Recording the
falsification, rather than dropping the experiment, is the point: the software-codec baseline in
§11b and this section is the correct one for every number in this report.

## 11d. When *is* streaming worth it? — the crossover, measured

Section 11c ended in a negative: with the same renderer on both ends, streaming loses at any load, because the
server renders the scene *and* encodes it. The missing ingredient is not more demand but **asymmetry** — a
client whose renderer costs more than the server's, which is what a weak client or a 3D title is. That can be
measured directly: a plan field `client_overdraw` loads **only the client's** renderer while the server stays at
×1 (`docs/reports/client_load/`, 16 runs, 2 per cell):

| client overdraw | Z render + present | Z CPU | Z fps | client_render e2e | reading |
|---|---|---|---|---|---|
| ×1 (shipped game) | 1.9 ms | 19 % | 60.0 | 8.00 ms | local rendering is 3.9× cheaper |
| ×16 | 5.6 | 39 % | 60.0 | 15.45 | still cheaper |
| **×32** | **9.9** | **65 %** | 60.0 | 16.65 | **streaming is cheaper** (All Edge: 60 % CPU) |
| **×48** | **14.2** | **91 %** | 60.0 | 32.30 | streaming ~1.5× cheaper |
| **×64** | **18.8** | **100 %** | **52.2** | **1,952 ms** | **streaming is the only smooth option** |

All Edge in the same session: Z 7.4 ms/frame, 60 % of one core, 60.0 fps.

**The crossover sits exactly where the client's render passes the decode path**: `0.28·N + 1.1 = 7.4 ⇒ N ≈ 22`,
i.e. **≈7 ms of client render per frame at 720p60**. Below it, rendering locally is the cheaper client option —
which is why the shipped 2D game is a client-render win on every axis. Above **≈17 ms** the client cannot hold
60 fps at all and streaming is the only option that does (measured at ×64: 52.2 fps locally against 60.0
streamed, with 1.95 s of latency on the state path because it has no backpressure).

**And that band is where real games live.** A 3D title on a client without a usable GPU path costs roughly
10–50 ms/frame — ×12 to ×60 of a 2D sprite blit, i.e. inside the region this table says streaming wins. That is
the honest form of the cloud-gaming argument, and it is a *measured* boundary rather than an assumption:

> Rendering locally on the client is the cheaper option **iff** the client's per-frame render cost is below the
> codec's per-frame cost (~7 ms at 720p60 here). A 2D sprite workload sits below; a 3D workload on a weak client
> sits above. Streaming moves the render to a machine that can afford it.

Two honest limits: the load is **synthetic** (N× the same scene, pixel-identical) — right shape as a cost model,
not a 3D benchmark; and the asymmetry is created by loading the client, not by making the server faster. The
symmetric case (`render_load/`) and the hardware attempt (`hardware_codec/`) bound the claim from the other two
sides.

## 12. The baselines: local floor, and the ladder up from it

| point | what it pays | e2e p50 | over the floor |
|---|---|---|---|
| **local on Z (laptop)** | nothing — the floor | **0.84 ms** | — |
| Client render | one LAN hop (state) + 0.7 ms render, **no codec** | **9.30 ms** | **+8.5 ms** |
| All Edge | the Y→Z hop + encode + decode | **19.70 ms** | **+18.9 ms** |
| All Cloud | the Y→Z hop + the X↔Y WAN leg + codec | **178.65 ms** | **+177.8 ms** |
| legacy auto | the whole-pipeline fallback (section 5) | 65.05 ms p50 while switching | — |

That ladder is the sentence the report needs: **the game itself is 0.5 % of the All Cloud number**;
the client hop plus codec costs ≈19 ms; deleting the codec recovers 10.4 ms of that; the WAN leg costs
the remaining ≈159 ms. Previously it could only say "All Edge is 30 ms" with no reference point.

Two floors were measured, and **the client laptop is the faster machine** (0.84 ms windowed, 58.7
tick/s, `20261201-151554`) against the home PC (0.94 ms windowed / 0.92 ms headless, 58.9 tick/s), so
no networked number can be blamed on a slow client. `tools/local_bench.py` measures it with the same
`Game`, seed, workload, input pattern (shared through `common.inputs.pattern_keys`) and render size as
the networked runs, plus the same WS3.4.1 safe overlay, stepping at 60 Hz and recording
`step` / `render` / `present` / input→display per tick. The local frame is ≈0.09 + 0.60 + 0.20 ms,
which is why windowed and headless agree to 0.02 ms.

Archive: `docs/reports/local_floor/` (all three floors, the per-report ladder table, and the caveat
that a floor is machine-specific — the plan name now carries the host so two machines cannot
aggregate into one row).



## 13. Known limitations (be upfront)

- **TCP transport**: head-of-line blocking and keyframe bursts explain the 0.7–1.7 s tails on the
  cloud paths.
- **The injected delay is a model**: no loss, no jitter; the real link's RTT drifted from 33 to
  175 ms during the session (which is why repeats are round-robin and the spread is quoted).
- **`rtt` includes X's own queueing**, and the cloud patterns keep X busy while All Edge leaves it
  idle — so RTT is comparable *within* a pattern, not across patterns.
- **One session, one link state**; one Z client; a single game instance per Y.
- **Coverage**: the headline is medium workload at 720p60; light/heavy and other video settings are
  measured but are not part of the headline table.
- **The legacy fallback's granularity is its own limitation**: 0.6 s to react, 3 s to recover, and a
  stale cloud state on switch-back (visible rewind). It cannot do anything in between "all cloud"
  and "all edge".
- **The client's own work is part of the measured latency, and it is configurable.** The first 1080p60
  stress runs failed the `z_fps` gate for a reason that had nothing to do with placement: Z's window
  was fixed at 720p, so every 1080p frame was re-scaled in Python on the client's main loop (~8–10 ms
  on top of ~12 ms decode). The window now follows the stream by default (`FYP_WIN_SIZE=auto`, i.e.
  1:1, no scaling) with `fit` (clamp to the client's desktop) and a fixed size kept only for
  deliberate "limited client" experiments; the policy in force is recorded in every report
  (`environment.z_display`). Any 1080p number must be read with that policy in mind, and the residual
  1080p ceiling is the **cloud encoder** (~20.3 ms/frame under heavy load ⇒ ≈49 fps), not the network.
- **Control is in-band.** A test's start/stop and the client's input share Z's video socket, so a
  saturated client delays control messages too; the start handshake therefore holds the stream and
  re-sends an unacknowledged start.

## 14. Decisions worth settling with the instructor

1. **Is the injected-delay model acceptable as the WAN representation**, or should the headline table
   be a real-WAN one with matched RTT (delay added on top of the link so all rows share one total)?
2. **Three repeats and a median with spread — enough**, or are confidence intervals wanted?
3. **All Edge framing**: agree that "edge beside the viewer" is the deployment, so the Y→Z hop
   belongs in the budget (30 ms) and the 19 ms single-PC number must not be quoted for it.
4. **Should the D/E pixel split be reported as a negative result** (a genuine finding) or moved to
   limitations?
5. **Video setting to freeze** for the final matrix: today's 720p60 (client capacity confirmed), or
   720p30 for a lighter, more typical mobile target?
6. **Baselines**: the local floor exists now (home PC 0.94 ms; laptop run pending) and the legacy
   auto run is queued. Confirm both belong in the report body (recommended) rather than an appendix.
7. **Scope check**: adaptive bitrate (congestion-responsive encoding) is explicitly out of scope —
   confirm that is acceptable.
8. **Evidence format**: which archived tables/figures belong in the report body versus an appendix.

## 15. Where it all lives / how to reproduce

- `docs/reports/campaign_3machine/` — the official dataset: session README, comparison table + CSV,
  session manifest (build `dea569c`, hosts, link probe, all nine report ids) and the nine raw reports
  (JSON/CSV/PNG).
- `docs/reports/` — the earlier single-PC and two-machine matrices (matched 100 ms, real WAN, chains,
  video axis) with the same layout.
- `README.md` (WS3.5 / WS4.2 / WS4.3 sections) — design, cost model, and every measured table with
  its report ids.
- Reproduce the campaign:
  `tools/run_matrix.py --repeat 3 --x-host 100.110.89.20 --plan tools\plans\ws4_2_wan_100ms_*.json --require-valid`
- Verification: **231 unit tests**, all **29** bundled plans validated by `tools/check_plans.py`, and
  a determinism self-test whose hash (`30f043…`) is identical on X and Y.



