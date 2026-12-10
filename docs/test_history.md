# Test history

`docs/tests_result.md` quotes **one** measurement per cell: the newest verified
session. This file is the record around it — what was measured when, what changed
between sessions, what the audit corrected in the report, and what is still to be
measured. Every retired dataset's raw runs are still on the measurement machine
(`logs/reports/archive/<dataset>/runs/`); they are not in the repository because
`logs/` is git-ignored, and 26 MB of per-run JSON does not belong in a checkout.

## Current and kept datasets

Datasets whose runs are in the repository. Everything in the results document is
regenerated from these; `--check` fails if it drifts.

<!-- generated: begin catalogue -->
| dataset | measured | commit | runs | cells | verdict | status |
|---|---|---|---|---|---|---|
| `session_20261206/` | 2026-12-06 | `d0e37d3` | 131 | 131 | 131/131 ok | current |
| `recheck_20261205/` | 2026-12-05 | `5101ce3` | 98 | 98 | 98/98 ok | superseded (previous session) |
| `hardware_codec/` | 2026-12-05 | `bba4d1a` | 13 | 12 | 12/12 ok | kept (cannot be re-measured) |
| `legacy_fallback/` | 2026-12-01 | `see README` | 2 | — | — | kept (cannot be re-measured) |
| `local_floor/` | 2026-12-01 | `see README` | 3 | — | — | kept (cannot be re-measured) |
| `local_floor_on_z/` | 2026-12-07 | `see README` | 27 | — | — | kept (the local floor on End Z, 27 runs) |
| `hardware_1080p/` | 2026-12-07 | `1e7c66d` | 12 | 12 | 12/12 ok | kept (encoder A/B, one build) |
| `censoring_check/` | 2026-12-07 | `1b577c1` | 3 | 3 | 3/3 ok | kept (fix confirmation, 3 runs) |
| `x_nvenc/` | 2026-12-07 | `339c8ab` | 2 | 3 | 3/3 ok | kept (cloud-GPU arm, 3 runs) |
| `native_render/` | 2026-12-07 | `1246342` | 3 | 3 | 3/3 ok | kept (render-size A/B, 3 runs) |
| `condition_cross_20261207/` | 2026-12-07 | `79f348c` | 13 | 20 | 13/20 ok, 7 failed | kept (real-link condition, 13 runs) |
| `resolution_switch/` | 2026-12-07 | `aafdfda` | 4 | 4 | 4/4 ok | kept (window-fix verification, 4 runs) |
| `tier2_1080p60_capacity/` | 2026-12-07 | `see README` | 30 | — | — | kept (tier 2, 1080p60 at capacity, 30 runs) |
| `probe_1080p_capacity/` | 2026-12-07 | `see README` | 5 | — | — | kept (1080p30 control + send-wait probes, 4 runs) |
| `tier0_1080p30_baseline/` | 2026-12-08 | `a1f1b01` | 12 | 12 | 12/12 ok | kept (tier 0, 1080p30 100 ms baseline, 12 runs) |
| `tier3_real_link/` | 2026-12-08 | `a1f1b01` | 66 | 66 | 66/66 ok | kept (tier 3, real-link grid with drain-isolated reruns, 66 runs) |
| `tier4_spikes/` | 2026-12-08 | `a1f1b01` | 60 | 60 | 60/60 ok | kept (tier 4, 300 ms spike grid with drain-isolated reruns, 60 runs) |
| `refactor_parity_20261209/` | 2026-12-09 | `4838366` | 12 | 12 | 12/12 ok | kept (post-refactor equivalence spot-check, 12 runs) |
| `gpu_ab_20261210/` | 2026-12-10 | `51171f9` | 30 | 30 | 30/30 ok | kept (GPU OpenGL 3.3 + h264_nvenc A/B matrix, 30 runs, TeamViewer-free) |

<!-- generated: end catalogue -->

The non-current datasets are the exception to the one-dataset-at-a-time rule. Three of
them cannot be measured on the current build at all (a different encoder/decoder, a
fallback threshold set through the environment, and a single machine with no tiers), so
removing them would leave those findings without evidence. `hardware_1080p` can be
re-measured but is kept apart on purpose, because its two arms need Y rebuilt with a
different encoder between them. `recheck_20261205` is the previous session, kept as the
reproducibility comparison the numbers in the sections below are drawn from.

## Retired datasets (runs kept locally)

| dataset | measured | runs | what it showed | why it was replaced |
|---|---|---|---|---|
| `campaign_v3/` | 2026-12-03 | 30 | the ladder with per-tier resources: 185.8 / 159.4 / 16.8 / 8.0 ms | re-measured with the client window visible and the load verified |
| `campaign_v3_b/` | 2026-12-04 | 18 | the 300 ms transient, the Offload-C gap, 1080p30 | same cells re-measured; its legacy rows behaved differently |
| `render_load/` | 2026-12-04 | 24 | the render-load curve, 20 s windows | unified to 60 s windows |
| `client_load/` | 2026-12-05 | 28 | the client-load crossover, four sessions | one session, 60 s windows, one protocol |
| `stress_matrix/` | 2026-12-05 | 14 | every pattern at ×32 | two cells predate the load reaching the rendering tier |
| `client_render/` | 2026-12-01 | 6 | the first matched pair (11.05 vs 19.55 ms, n=2) | superseded by the campaign cells |
| `campaign_v2/` | 2026-12-01 | 20 | 4 patterns × 5 repeats | superseded by campaign v3 |
| `campaign_3machine/` | 2026-11-30 | 9 | campaign v1: 3 repeats, 3 patterns | superseded by campaign v2 |
| `stress_set/` | 2026-11-30 | 13 | the first heavy/1080p attempt | its 1080p60 conclusion was corrected by `campaign_v3_b` |

## What the re-measurement changed

The whole matrix was measured three times: first across five sessions (2026-12-01 to 12-05), then
in one session on 2026-12-05, and again on 2026-12-06 in the session the results document now
quotes (`session_20261206`, 131 runs). The
differences are the reason this file exists — the "first session" numbers come from the retired
datasets, whose runs are now local.

| cell | first session | re-measured | Δ | why |
|---|---|---|---|---|
| All Cloud, 720p60, 100 ms | 185.8 ms (campaign_v3, n=5) | 183.6 ms (n=5) | −2.2 ms (−1.2 %) | within range |
| Offload A/B, 720p60, 100 ms | 159.4 ms (campaign_v3, n=5) | 156.4 ms (n=5) | −3.0 ms (−1.9 %) | within range |
| Offload D/E, 720p60, no injection | 56.5 ms (campaign_v3_b, n=3) | 58.5 ms (n=3) | +2.0 ms (+3.6 %) | within range |
| All Edge, 720p60, 100 ms | 16.8 ms (campaign_v3, n=5) | 22.6 ms (n=7) | +5.8 ms (+34.5 %) | Y↔Z hop 5.5 → 11.9 ms |
| client render, 720p60, 100 ms | 8.0 ms (campaign_v3, n=5) | 10.3 ms (n=5) | +2.3 ms (+28.8 %) | same hop, state only |
| client render, 1080p60 | 13.3 ms (campaign_v3, n=5) | 14.5 ms (n=5) | +1.2 ms (+9.0 %) | within range |
| client render, heavy 720p60 | 13.2 ms (campaign_v3, n=5) | 10.7 ms (n=5) | −2.5 ms (−18.9 %) | see the runs; its spread is 58 % |
| All Edge ×32 | 66.0 ms (render_load, n=2) | 73.0 ms (n=4) | +7.0 ms (+10.6 %) | same hop, under load |
| client render ×32 | 15.5 ms (render_load, n=2) | 16.0 ms (n=4) | +0.5 ms (+3.4 %) | within range |
| Offload A/B ×32 | 165.6 ms (stress_matrix, n=2) | 166.1 ms (n=2) | +0.5 ms (+0.3 %) | within range |
| Offload D/E ×32 | 73.6 ms (stress_matrix, n=2) | 71.1 ms (n=2) | −2.6 ms (−3.5 %) | within range |
| **All Cloud ×32** | **981.0 ms, 40.1 fps** (stress_matrix, n=1) | **234.6 ms, 58.9 fps** (n=2) | −746.4 ms (−76.1 %) | **does not reproduce** — see below |
| client render ×48 | 32.3 ms (client_load, n=2) | 114.3 ms (n=2) | +82.0 ms | one step from the ×64 cliff |
| client render ×64 | 1,952.2 ms (client_load, n=2) | 3,216.1 ms (n=2) | +1,263.8 ms | both past the cliff |

Three things this table is used for:

1. **The WAN-side cells reproduce** (−1.9 % to +3.6 %), so the placement result belongs to the
   pipeline and the injected 100 ms, not to the evening.
2. **The edge-side cells move with the LAN hop.** All Edge moves ~2.5× as far as client render, and
   not because it carries more per tick — its video frame is smaller than the client-render state
   snapshot — but because the video path is *paced* by that hop: a frame that arrives late is a
   frame the viewer waits for, while a late state message is superseded by the next tick.
3. **All Cloud ×32 sits on the boundary.** 40.1 fps in one session and 58.9 in the other, with
   *identical* stage costs (X render 9.0 ms, encode 15.0 ms in both). Below ~41 fps the video queue
   stops draining, so a 30 % difference in frame rate becomes a 4× difference in latency (981 →
   235 ms). The results document calls that cell a boundary, not a collapse.

The same comparison for the transient block (those plans carry no baseline injection, so they are
comparable only with each other):

| spike cell (720p60, medium, 300 ms for 5 s) | first session (campaign_v3_b, n=3) | re-measured (n=3) | note |
|---|---|---|---|
| All Cloud | 77.4 ms p50 / 170.7 ms p90 | 81.0 / 194.2 | pays the spike |
| All Edge | 21.3 / 24.0 | 22.6 / 25.9 | never crosses the leg |
| client render | 11.9 / 13.3 | 9.0 / 10.4 | never crosses the leg |
| legacy auto | 20.6 / 23.6, X already idle | 20.5 / 81.3, X still at 0.56 | **the fallback did not switch the second time** — same plan, different link |

## What the audit changed in the report

Before this document was written the numbers came from several sessions, and an audit of the fields
found four things that had been read as measurement when they were not:

1. **`present` did not mean what it was first thought to mean - twice.** The first reading was
   that the client pays 1.4 ms with its window visible and 0.1-0.3 ms when it sits behind the
   console, which made the load sweeps look inconsistent with the campaign. A controlled run on
   2026-12-06 settled it: with the window **foreground** (`z_foreground: true`) the current build
   reads **0.3 ms**. The 1.4 ms belonged to the build before the client started sizing its window
   1:1 (DPI-aware, `SW_RESTORE`, client area measured instead of the frame). So the number moved
   with the *build*, not only with the window state; both effects exist, and neither can be read
   without knowing which build produced the row. `environment.builds` and `environment.z_foreground`
   now travel with it, and the pre-flight gate records `present` as a note rather than failing.

2. **Two ×32 cells had been measured before the load reached the tier that renders** — the plan
   asked for 32 raster passes and the tier drew once. One rule now excludes such rows from every
   average (`common.compare.load_applied`), and they print `⚠` instead of quietly lowering a median.
3. **Offload D/E was described as shipping "one JPEG per tick".** The reports record
   `state_msgs 972`, `pixel_msgs 0`: what crosses is the *state*, and what it costs is a tick rate
   (flow control at 1/RTT), not bandwidth. The finding was rewritten around that.
4. **The legacy fallback row is not repeatable.** With its shipped thresholds it moved the pipeline
   before one session's window opened, and never switched in the other. It is now quoted as a policy
   with the state it spent the window in, not as a placement.

5. **Machine-wide load was never recorded.** Every report says what each tier's own process used; none says what else shared the box. That is why the one case where an outside program appears to have mattered - All Cloud at x32, 40.1 fps in one session against 58.9 in the next, with identical stage costs (X render 9.0 ms, encode 15.0 ms) - could not be confirmed or attributed. `common/machine.py` now samples the whole machine per run (CPU busy, RAM, and the three busiest processes by CPU) and all three tiers report it as `environment.machine`; the earlier runs cannot be backfilled, so the grid session re-measures those cells with the field present. The sampler already names what it finds: on the measurement host during this work it was `Code.exe` at 1.29 cores and `chrome.exe` at 0.89 on a machine 19.5 % busy.

Also fixed along the way: a **minimised client window** (a 17×40 icon rectangle) was being centred
by `ensure_visible` instead of restored, which is why one session's `present` was wrong.

Measured, not guessed: **what a dashboard panel costs.** Two panels were connected part-way through
the recheck, so the same cell has runs with and without them. Y's own CPU moved 0.06 → 0.07–0.08
cores and `e2e` did not move outside its repeat spread — a panel is its own process and does not
enter any tier's CPU. That is why the protocol says "dashboard closed" and the boundary note says
the effect is bounded.

## Backlog

The target grid is 5 placements (legacy excluded) × 2 video × 3 load × 2 conditions = 54 runnable
combinations (client render has no spike variants — it never crosses the injected leg).

**What exists is smaller than that, in three separate ways, and they were confused once already in
this project, so they are stated plainly:**

1. **The plans cover 31 of the 54 cells, not all of them.** `tools/plans/grid_*.json` (42 files,
   generated by `tools/make_grid_plans.py`, validated like the rest of the library) describe **31
   distinct cells**; the light-workload row and several video × condition combinations were never
   generated.
2. **The runs cover 11 of those 31.** `tools/plans/grid_order.txt` lists the 42 files in priority
   order and `tools/rerun_all.ps1` runs the first eleven as `grid_tier1` and the rest as `grid_rest`.
   The 2026-12-06 session ran `grid_tier1` and **`grid_rest` never fired** — `logs/rerun_all.log` goes
   from `grid_tier1 17:39:19` straight to the spike set at 18:17, so 31 of the 42 plans were never
   attempted. That is the single biggest reason the results table has 28 rows.
3. **Four cells had no plan at all — fixed on 2026-12-07.** The *real-link* condition was never
   generated for All Cloud or Offload A/B, and the All Edge / client render real-link cells existed
   only as oddly-named plans from an earlier era. `tools/plans/ws4_2_none_*.json` now covers all
   four placements, `rerun_all.ps1` runs them as the `condition_cross` dataset (5 repeats), and
   they are archived as `docs/reports/condition_cross_20261207/`. That is what makes the **matched
   {none, 100 ms, spike} triple** possible at the 720p60 medium base cell — the comparison the
   matrix was designed for.

**What happens to the rows already quoted.** They are *replaced*, not patched. All 34 plans behind
them are already in `rerun_all.ps1` (the four campaign presets, the two client-render variants,
Offload D/E, 1080p30, the four spikes and both load sweeps), so a full run re-measures those cells at
5 s + 60 s **with** `environment.machine` present; the archive is then rebuilt from that session and
every row in `docs/tests_result.md` carries the machine's own load. The numbers in this file stay as
the *first session* - that is the reproducibility comparison, and it is why they were kept.
Nothing is backfilled: a run's machine load cannot be reconstructed after the fact, which is the
whole reason the sampler exists.

| tier | cells | what it adds | runs × 3 | time |
|---|---|---|---|---|
| **1** | 11 | 720p60 heavy × four streaming patterns · Offload D/E with the 100 ms baseline (finally comparable on latency) · 720p60 spike × Offload A/B and Offload D/E · 1080p60 medium × four streaming patterns | 33 | ~40 min |
| **2** | 14 | 1080p60 heavy and ×32 for every placement, including client render | 42 | ~50 min |
| **3** | 16 | every streaming cell under a spike **while the renderer is loaded** (heavy and ×32) — the realistic bad case | 48 | ~1 h |
| **also** | 25 plans | re-run the load sweeps at 60 s, so no cell in the table is a 20 s window | 50 | ~55 min |

Still open beyond the grid:

- **reduced client capacity** (`FYP_Z_CPUS=0,1`): the missing half of the crossover — we vary the
  client's *demand* but never its *capacity*. ~10 lines in `z_client.py` + 6 cells × 3.
- **a VM sensitivity check** (optional): the same cell on the host and in a VM, to show the
  virtualisation penalty is a constant offset rather than a reordering. 2 runs.
- **run the audit in the preflight** so a new session cannot be archived with an unexplained row:
  `tools/audit_session.py` already exits non-zero for one, it is just not wired into the gate yet.

**Blocked at the time of writing (2026-12-05 19:40):** X's link closed at 18:16 and the tier
processes have been idle since, so the grid cannot be measured until X is restarted and Y and Z are
brought up again. Nothing else is outstanding.

## Validity audit of the archived session (2026-12-07)

The archived session is plan B: if the hardware direction does not land, the essay is written from
these runs. That makes "are these rows valid" a question that has to be answered with a check, not a
feeling, so `tools/audit_session.py` now audits an archived dataset offline:

```
.\venv\Scripts\python.exe tools\audit_session.py --dataset session_20261206
```

It adds four things the run-time gate cannot know: **placement-aware physics** (`e2e >= rtt` only
where the measured leg is on the frame's path — checked naively it flags 77 of the 131 runs, checked
per placement it flags two), a **censoring detector** (latency within 1 % of the client's 10 s input
window is a floor, not a measurement), **classification of every gate reason** into a known class,
and **verification that the settings the plan asked for were the ones applied** (placement, video
size and rate, injected delay).

**Result for `session_20261206`:**

| verdict | rows |
|---|---|
| quotable | **111** |
| quotable with a caveat | **20** |
| not quotable | **0** |

The 20 caveats, and nothing else:

| class | rows | reading |
|---|---|---|
| collapse at 1080p60 (All Cloud) | 3 | 4 fps; latency censored at the 10 s window |
| collapse at 1080p60 (Offload A/B) | 3 | 4.5 fps and **no latency sample at all** |
| collapse at 1080p60 (Offload D/E) | 3 | one state rollback per run; 174 ms at 6.5 fps |
| gate parameter (1080p30) | 3 | the plan declares 30 Hz, the gate default is 57 |
| collapse at raster ×64 | 6 | the load the cell exists to apply |
| `e2e` just below its own `rtt` | 2 | 10–12 ms; `rtt` is measured in-band and queues behind the video it times |

**The Y/Z build gap is inert.** `git diff bb58464 b5ccad3` is a two-line removal in `z_client.py`
(a machine-sampling call) plus twenty lines of `preflight.py` wording — nothing on the latency,
encode, render or report path. The session README states the gap; this check is why it is a caveat
and not a defect.

**What the audit does not cover:** X's commit (it reports its protocol string, not a hash), the
client's 10 s window itself (the fix is in Priority 2), and anything the run did not record. Those
are named in the session README rather than papered over.



## The resolution-change defect (2026-12-07)

Found while instrumenting the 1080p60 stall, and it explains a symptom that had been written off as a
vague "client degradation".

**Symptom.** Two runs back to back in one session — All Cloud at 1920x1080 then All Cloud at 1280x720
— produced, for the *second* run: `x_fps 60`, **`y_fps 0`**, `z_fps 0.2`, `e2e` never measured,
`y_stream = {drops: 1, queue_max: 31}`. Every frame the server sent was queued and none was
presented.

**Isolation.** The same 720p plan, run alone on a freshly restarted Y: `x/y/z` all 60 fps, e2e 141 ms,
row `ok`. So the trigger is the **transition**, not the plan.

**Fingerprint.** On the broken run, Y logged `X video applied: [1280, 720]` **twice** — X confirmed a
video change twice within three seconds, i.e. the encoder was rebuilt twice under a live stream.

**Cause on the client side, and it is clear in the code.** Z re-created its decoder only when the
*source tag* changed (`dec_src != src`), not when the frame size did. A resolution change on the same
source therefore left a stale decoder context, and the client presented nothing while the server
believed it was streaming.

**Fix** (`common/video.needs_resync` + `z_client`): when a decoded frame's size differs from the
previous one, reset the decoder, clear the source tag and request a keyframe — the same path a source
change takes. Three tests pin the rule (new size resyncs, same size does not, the first frame after a
reset does not).

**What it invalidates, and what it does not.** Any dataset whose runs alternated resolutions
run-by-run is suspect for its **client-side** numbers. Assessed:

| dataset | affects | status |
|---|---|---|
| `hardware_1080p` NVENC arm | z_fps 0.3 / 0 / 4.2 | quoted for Y's encode cost only — now with a mechanism instead of a shrug |
| `x_nvenc` | z_fps 4.2 / 0.1 | quoted for X's encode cost only |
| `session_20261206` | 720p60 and 1080p60 cells interleaved, all rows reported sane `z_fps` | **unaffected** — the guard is not needed when every cell keeps its size |
| `native_render` | single resolution | unaffected |

The remaining open question is on X's side: **why it confirmed the video command twice** on a size
change. The client fix makes the transition survivable whatever the reason, but the double apply
should be found before another mixed-resolution session is archived.


## The two measuring defects, fixed (2026-12-07)

The audit left two faults that could mislead a reader, and both are fixed in the code now:

1. **The input history was pruned by sequence count, not by time.** Z kept `Z_INPUT_HZ x 10`
   entries, which is 10 s only while inputs keep flowing at 120 Hz. A collapsed stream stops the
   sequence and not the clock, so the window silently stretched to whatever the backlog was. It now
   prunes by time (`common/inputs.prune_sent`), and every frame whose input had aged out is
   **counted**, not silently missing from the percentiles.
2. **Nothing recorded that latency had been censored**, and nothing said how the `rtt` column was
   obtained. A run now carries `environment.e2e_censored` (frames that could not be timed) and
   `environment.rtt_method` (in-band, i.e. queue-inclusive). The sheet prints `≥` before a median
   whose cell had censored frames, so the edge of the ruler cannot be read as the measurement.

What this changes for the archive: **nothing retroactively** - the 131 runs in `session_20261206`
predate both fields, which is why their 1080p60 rows are explained in prose (§4.4 and §6 of the
results, and the audit table above) rather than marked. What it guarantees is that the next session's
collapsed rows carry their own caveat in the data.

**A bug in that counter, found later the same day.** `censored` was never reset per run and counted
frames whose sequence number came from the *previous* run, so it accumulated across a session
(1, 2, 3 ... 8) and every run after the first looked worse than it was. It is now per-run and
bounded to this run's sequence numbers. The archived counts (35 / 89 / 132 in `censoring_check/`)
are therefore **upper bounds**: the presence of censoring in that cell is real - the queue is
seconds deep - but the later runs' counts include carry-over. The marker in the table now fires
only when a cell's median is within the window's shadow (5 s of the 10 s history), so a 48 ms row
with a handful of untimed frames is no longer labelled.

**Confirmed end to end the same afternoon** (`docs/reports/censoring_check/`, `1b577c1`): three
valid repeats of All Cloud at 1080p60 reported **35, 89 and 132** censored frames, one of them with
no measurable latency at all, and the table now prints the cell as **`≥ 6800.3`**. The same runs
record `environment.rtt_method` and — for the first time in this archive — **Cloud X's own encoder**
(`codecs.x = libx264`).

That session also produced the first real catch by the audit tool: a fourth run had its Cloud X link
drop two seconds in, fell back to the edge, and reported `placement_applied: false` with
`codecs.x: null`. `tools/audit_session.py` marked it **not quotable** and it was replaced by a
repeat, which is the difference between a check that is written down and one that is used.

## Session 2026-12-06 - archived, and what it settled

The evening session ran the whole of option B in one go: `campaign_v3` (30), the eleven
`grid_tier1` combinations (33), the four spike cells (12), Offload D/E (3), 1080p30 (3),
`render_load` (24), `client_load` (16) and `stress_matrix` (10) - **131 quoted runs**, no failed
cells and no retries. It is archived as `docs/reports/session_20261206/` and it is what
`docs/tests_result.md` is now generated from (`--check` fails if the two drift apart).

**Where the data is.** `docs/reports/session_20261206/runs/<id>/`, committed - the working-tree
copies in `logs/reports/` are git-ignored and are only the source. Three pre-session probe runs
(16:37, 16:58, 17:03 - the same All Edge 720p60 plan) were deliberately left out of `runs/`: the
campaign already measures that cell five times, so including them would have turned it into n = 8
and made one row of the table incomparable with the rest. The README records them.

**What the session changed in the report.**

* `present` reads **0.3 ms** on this build with the client window foreground (the 1.4 ms in the
  older rows was the pre-1:1-sizing build), so the client-render cells moved by -26 %.
* `super stress - All Cloud x32` held **60.0 fps / 162 ms** here, against 58.9 / 235 last session
  and 40.1 / 981 before that: the knife-edge cell now has three observations, which is the
  boundary claim, not a contradiction.
* The 1080p60 streaming cells fail as predicted - All Cloud 4.1 fps and 6.8 s of backlog,
  Offload A/B 4.5 fps with **no latency measured at all** (the client never showed a frame),
  Offload D/E 6.5 fps with a state rollback - and each is now labelled instead of given a number.
* `client renderer x48` / `x64` read 286-319 ms and 7.6-7.7 s, against 114 ms and 3.2 s last
  session: those cells are backlog-dominated, so the range is the honest form.
* **All Cloud and Offload A/B came out level** (158.2 vs 159.1 ms, +0.6 %) after being 14.8 %
  apart in the previous session. Both cross the injected leg, so the split of tasks between X and Y
  is not what latency depends on - the crossing is. The report now says that, and says the A/B
  *rank* is not a stable finding.

**Two tooling faults were found by comparing, and fixed** (`5ae916d`): a negative tick rate
(`-60.4/s`, the net advance after a rollback) and `0.0 ms` for latency that was never measured.
Archiving then exposed two more, fixed before the tables were written: the sheet printed the
*stored* summary while the gate judged the *repaired* one (so a cell read `0.0 ms` and was labelled
"e2e not measured" at the same time), and a rollback could produce a negative `wire` rate. Both now
come from `compare.summarise`, which is the one place that repairs them.

**Caveat on the session itself.** Y ran `b5ccad3` and Z `bb58464` - the tiers disagreed - and X's
commit is not recorded at all (it reports its protocol string). `environment.builds` has carried the
right field since; the README states it, and the next session re-measures on one commit.

**Still open:** the 10 s input-history window that censors e2e above ~10 s, the `rtt` that queues
behind the video it measures, the unexplained 4 fps of All Cloud at 1080p60, and grid tiers 2-3.

## The hardware question, re-asked properly (2026-12-07)

The first hardware cell (`hardware_codec/`) measured NVENC **under the overdraw sweep** and found it
slower. That was challenged on a fair point, and the challenge was right: **overdraw is a CPU-only
stressor**, so it loads exactly what a GPU does not accelerate and can only ever penalise a hardware
codec. The rule that follows from it is now recorded in the report — overdraw is labelled *CPU
rasterisation* and is a boundary of this implementation, not of the placement.

The question was then put where the encoder has work to do: **1080p60**, where the software encode is
12 ms/frame against 5 ms at 720p. Twelve runs, two arms, one build
(`docs/reports/hardware_1080p/`).

| cell | `libx264` | `h264_nvenc` | GPU encoder counter |
|---|---|---|---|
| 720p60, Y encode | 5.0 ms | **4.1 ms** | 0.0 % → 8.9 % |
| 1080p60, Y encode | 12.1 ms | **12.2 ms** | 0.0 % → 18.8 % |

**Answer: at 1080p the codec choice disappears**, because `encode_surface` converts each frame on the
CPU (`tobytes` → `from_bytes` → `reformat(yuv420p)`) and that conversion measures **8.1 ms at
1080p** — more than the transform a GPU would remove — while the frame still has to be uploaded.

Two instrumentation gaps were closed to make this answerable at all, and both are permanent:

- **`environment.codecs`** — which codec each tier actually ran. Without it a hardware run and a
  software run are indistinguishable in the archive.
- **`environment.machine.*.gpu`** — the card's use, encoder and decoder percentage and memory, read
  through `nvidia-smi` at most every 2 s so the sampler does not load the machine it measures. The
  counters are what turn "the GPU was idle during the CPU load cells" from an assertion into evidence.

**Caveat on this session:** End Z ran on Y's host (the laptop client was not attached) in both arms,
so the comparison is within-session and symmetric, and its absolute values are not comparable to the
laptop-Z sessions. Cloud X was down, so the cells carry `rtt 0` and are marked invalid by the gate.



```powershell
# the plan files for the rest of the grid (idempotent; writes tools/plans/grid_order.txt)
.\venv\Scripts\python.exe tools\make_grid_plans.py

# one session, one build, dashboard dropped first (5 s + 60 s per run)
powershell -ExecutionPolicy Bypass -File tools\rerun_all.ps1                 # everything
powershell -ExecutionPolicy Bypass -File tools\rerun_all.ps1 -Only grid_tier1 # just tier 1

# archive a re-measured dataset from its aggregate tables + manifest
.\tools\archive_dataset.ps1 -Dataset recheck_20261205 -Copy "campaign_v3=comparison_campaign"

# keep the two documents honest
.\venv\Scripts\python.exe tools\results_sheet.py --check
.\venv\Scripts\python.exe tools\results_sheet.py --full    # per-run evidence, on demand
```

