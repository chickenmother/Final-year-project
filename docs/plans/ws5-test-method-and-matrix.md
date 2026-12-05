# WS5 — Test method, stress set, client-render pattern, matrix

Status: **active** (2026-12-01) — W1, W2, W3, W4, W5 and W7 are done and archived; **W6 is deferred by
decision** (the matrix document and plan index are not written). Owner: Y / home PC. Related:
`docs/reports/`, `docs/report-draft/`, `tools/run_matrix.py`, `common/compare.py`.

## Context

The harness already repeats and validates runs (`tools/run_matrix.py`: N repeats round-robin, gap,
retry, manifest, validity gates) and three-machine data exists
(`docs/reports/campaign_3machine/`). Missing before the final dataset:

1. **aggregation** across repeats with an aggregate figure (today the comparison lists runs, not
   configurations);
2. a **stress configuration** that makes compute visible (medium/720p60 is ~20–50× lighter than one
   network leg);
3. **client-side rendering** as a fourth placement point (D on Z);
4. a **curated plan library** and a **defined matrix**, with the laptop's location as a dimension.

## Decisions taken

1. Every table/figure reports **n, median, min, max** (mean secondary: with these tails it misleads).
   Aggregate the **per-run p50s**, not pooled samples — pooling hides run-to-run variance, which is
   what repeats exist to expose.
2. **No encode on Z.** Z is the viewer; `E` on Z is meaningless. The only task that moves to Z is
   **D (render)**, as its own named pattern.
3. The final dataset will be **re-collected** after these method changes (the current campaign stays
   as the reference until then).
4. **Z's location is a matrix dimension**: same LAN, Tailscale-direct, and a genuinely remote network
   (phone hotspot / another household) — owner will arrange the third case.

## Work items

### W1 — Aggregation in the comparison (2 h)
- [x] Group rows by **configuration** = plan + placement (+ video if it differs) and aggregate across
      repeats: `n`, `median`, `min`, `max`, `spread %` for `e2e` (p50 and p90), `e2e − n·rtt`,
      `ticks/s`, `upload`.
- [x] `--aggregate` in `tools/compare_reports.py`; per-run view stays available.
- [x] Own markdown layout for aggregated rows (configuration, n, median, min–max, spread, …).
- [x] Tests: median/min/max/spread, grouping, mixed validity, single-run degenerate case.

**Acceptance:** `compare.cmd --aggregate --ids …` prints one line per configuration; re-rendering the
campaign reproduces today's numbers with n=3 and a min/max range.

### W2 — Aggregate figure (2 h)
- [x] Bar = median e2e, whiskers = min/max, `n` annotated; second panel for `e2e − n·rtt`.
- [x] Rendered by Pillow through `common/graph.py` (no new dependency); saved next to the campaign
      (`docs/reports/<campaign>/aggregate.png`), same picture in the panel graph frame.
- [x] Tests: bar/whisker geometry, equal values, single configuration.

**Acceptance:** one PNG a reader can interpret without the repo.

### W3 — Stress set (30 min + ~10 min runs)
- [x] Plans: heavy workload, **1080p60**, **6–8 Mbps** (4 Mbps is too low for 1080p60).
- [x] Runs: capacity gate at 1080p60, local floor, All Edge, All Cloud (1–2 repeats).
- [x] Questions: does `e2e − n·rtt` grow with load? does the laptop hold 1080p60? does X's encoder?
- [x] Any row failing a gate is reported as a finding (owner: "yes it is just a result, so it's ok").

**Acceptance:** main (medium/720p) vs stress (heavy/1080p) side by side, invalid rows shown not hidden.

### W4 — Panel: Z display + small fixes (3 h)
- [x] **Window policy instead of a fixed size** (superseded the original "window size × present
      rate" idea): `FYP_WIN_SIZE` = `auto` (default, window follows the stream, no client-side
      scaling) | `fit` (clamp to Z's desktop) | `WxH` (fixed, scales every frame). Runtime
      `{"cmd":"display","mode":…,"size":[…]}` → Y relays → Z applies on its next frame, no restart;
      recorded as `environment.z_display` (Z reports it in every input message).
- [x] Panel metrics show **`e2e_raw`** beside the EMA, plus a **Z attached/absent** indicator and the
      window Z is actually displaying.
- [x] Quiet the `X link down` spam (print on state change only).
- [x] Exempt WAN-free rows (All Edge / all-on-Y) from the `rtt 0` gate.
- [x] Tests: window policies + config parsing (`tests/test_display.py`), panel command/label/metrics,
      gate exemption (`+12`, 264 total).

**Acceptance:** change Z's window from the panel mid-session; the report records it; 1080p becomes
measurable on the client side (X's encode is the remaining half of the cliff).

### W5 — `client_render` pattern: D on Z (1 day)
- [x] Pattern `placement: client_render`: A,B,C on Y, **D on Z**, E on Z (`E` = present the rendered
      surface, so **no encoder exists**); L stays on X. `common.placement.CLIENT_TIER`/`CLIENT_STAGES`
      and the validator let only D/E sit on Z, and only D-on-Z implies E-on-Z.
- [x] Y→Z **state channel** (`{"t":"state","tick","seq","size","s"}`, `common.pipeline
      .client_state_message`) with its own state/channel counters; Y's chain ends at Z, so the flow gate
      is released when the state is sent (a 60 tick/s chain, no round trip).
- [x] Z gains a `Game` + `restore()` + `render_surface()` (lazy import, only in this pattern) and a
      shared `paint()` so state frames and video frames sample latency identically.
- [x] Report: `render_tier: "Z"`, `stream_tier: "Z"`, `encode_skipped: true` (no pixel format, no
      encode rate), state-channel bytes, `z_render` per sample; the compare tool prices `e2e − n·rtt`
      with the **Z↔Y** probe and the `rtt 0` gate follows whichever RTT the row's leg uses.
- [x] Panel: `client_render` selectable (placement combo + `Apply placement`), chain line says
      "D/E/U on Z … (no encoder: Z draws the state)", metrics show **Z render ms**.
- [x] Tests: placement/Z-tier rules, state message round trip, "no encoder" report shape, the Z↔Y leg
      pricing, plan validation (270 total).

**Acceptance:** fourth comparable point — render on X / Y / Z — plus the state-vs-pixels bandwidth
contrast. Plan: `tools/plans/ws5_client_render.json`.

**Measured 2026-12-01** (medium, 720p60, same link, n=2, both valid): **client_render 11.05 ms**
(10.80–11.30, spread 4.5 %) vs matched **All Edge 19.55 ms** (19.00–20.10) — **−8.50 ms (−43 %)**. The
pattern deletes ≈10 ms of codec work (Y encode ~5 + Z decode 5.1) and adds ≈1.5 ms of JSON/restore;
the chain runs at 60.0 tick/s with 0 backwards steps and 0 gate timeouts (no round trip), the state
channel costs 9 KB/tick ≈ 537 KB/s, and `z_render` is 0.70 ms. Trade-off to state in the report: the
client needs the game code and holds the authoritative state (bandwidth + trust model), which a thin
client could not do. Caveat: `rtt_zy` is load-dependent (2.7–4.4 ms idle vs 12.8–14.1 ms while Z
decodes), so the pair is compared on `e2e` + per-tier costs. Archived:
`docs/reports/client_render/`.

### W6 — Plan library + matrix definition (1 h + discussion)
**Deferred 2026-12-01 by decision** — none of the three items below are done. What exists instead: the
README now quotes campaign v2, every archived report names its plan file, and `docs/reports/README.md`
is the report index. Still missing: the single matrix document (with `n` and expected runtime per cell),
the 39-plan index, and any statement of **Z's location** as a dimension (every run had Z on the LAN,
`rtt_zy` 3–13 ms).
- [ ] Audit `tools/plans/` (30 files): one canonical plan per configuration worth testing; the rest
      under `tools/plans/archive/` (still validated, out of the way).
- [ ] Matrix (to discuss): **placement** {all_cloud, offload_ab, all_edge, client_render, 2–3 chains
      that matter}; **workload** {medium main, heavy stress}; **video** {720p60, 1080p60, 720p30};
      **Z location** {same LAN, Tailscale-direct, remote}.
- [ ] Cost table: configs × repeats × ~60 s, so the matrix is chosen rather than exhaustive.

**Acceptance:** a written matrix with `n` and expected runtime, and only its plans in `tools/plans/`.

### W7 — Official campaign v2 (1–2 h machine time)
- [x] 5 repeats per configuration, spread across the session, `--require-valid`.
- [x] Aggregated table + figure + manifest under `docs/reports/campaign_v2/`; supersedes the current
      campaign table in the README.

**Done 2026-12-01**: 4 patterns (All Cloud, Offload A/B, All Edge, client render) × 5 repeats
round-robin on the three machines, every row `ok`, **no retry across 20 consecutive runs** in one
session. All Cloud 178.65 · Offload A/B 156.80 (−12.2 %) · All Edge 19.70 (−89.0 %) · **Client render
9.30 ms (−94.8 %)**; `e2e − n·rtt` 16.85 / 14.80 / — / 6.00 ms. Archived with table, CSV, aggregate
figure and session manifest; the README results section and the ladder now quote v2 (campaign v1 kept
as a one-line history note).

### W8 — Resource instrumentation + official campaign v3 (WS5 G, ~3 h machine time)
- [x] `common/resources.py`: per-process CPU in **cores of one process** (`process_time` deltas, so a
      0.69 means 69 % of *one* core — Task Manager divides by logical CPUs), RSS via
      `K32GetProcessMemoryInfo` with argtypes fixed, `cpus`/`logical_cpus` so machine % is derivable.
- [x] Samplers re-based at **run start** (`reset_resources` broadcast to X and Z, `Y_RESOURCES.reset()`),
      because a long-lived Y diluted a 60 s run to 0.6 %.
- [x] Z separates `present` (blit + flip) from `copy` (PIL→bytes) from `decode`; `client_render` records
      `render`. X/Y record `sim`/`hit`/`render`/`encode`.
- [x] Report carries `resources.{x,y,z}` (cpu_avg cores, cpu_peak per-core and *not* load, rss, logical
      cpus, encoder/decoder) and the sample series carries `cpu_x/cpu_y/cpu_z`, `rss_*`, `present`,
      `copy`; the aggregated table prints `CPU core % X/Y/Z` as a column.
- [x] **Every per-run number is cleared at start**: `x_stats`, `z_stats`, `task_stats`, Z's per-frame
      costs, and `state["channels"]` — four separate leaks of the previous run's values found by reading
      the campaign back (see `context.md`).
- [x] Achieved pixel-frame size recorded per tier (`environment.frame_kb{x,y}`, `sample.frame_kb`);
      before this only the configured 2/4 Mbps reached the report.
- [x] Campaign v3 batch A: 6 cells × 5 repeats, 30/30 valid, 0 retries; archived as
      `docs/reports/campaign_v3/`.

**Acceptance:** a table where each tier's cost is separately attributable, with the unit stated, and a
documented crossover for when a state-based client stops being the cheaper one.

### W9 — Render load: where local rendering stops being viable (WS5 H, ~15 min machine time)
- [x] Plan field `render_overdraw` (1..64): the renderer draws the scene N times per frame **at the same
      positions**, so pixels, state and bitrate are unchanged and only raster cost scales. A test asserts a
      ×4 frame is byte-identical to ×1. Y applies it for its own D stage and forwards it to Z.
- [x] 12 cells: N ∈ {2,4,8,16,32,64} × {client_render, All Edge}, 2 repeats, 24/24 valid.
- [x] `tools/render_load.py` prints e2e, achieved Z fps, the per-tier stage costs, the **limiting tier's
      ms/frame** and its **implied capacity** (`1000 / ms`), so headroom above the 60 Hz tick is quotable.
- [x] Archived: `docs/reports/render_load/`.

**Result:** the **server saturates first, at about half the load** — All Edge leaves 60 fps between ×16 and
×32 (Y 18.6 ms/frame: render *and* encode), while client_render still holds 60.0 fps at ×32 (Z 10.2 ms) and
fails at ×64. So streaming does **not** rescue a game that is too heavy for the client on this testbed; what
streaming buys is the CPU transfer and resolution independence, not a heavier renderer. Reversing the
boundary needs the codec off the CPU (NVENC/QSV). Overload also degrades in two shapes: the video path loses
frames and keeps latency (~100 ms), the state path keeps a frame rate and loses synchrony (2.9 s of e2e).

### W10 — Batch B: transients, the placement gap, and the definition the rig can afford
- [x] 300 ms spike for 5 s at t=25 on four patterns (3 repeats) — `docs/reports/campaign_v3_b/`.
- [x] **Offload C** (A,B,C on X · D,E on Y): the placement gap that costs one *pixel* crossing per tick.
- [x] **1080p30** All Edge (3 repeats, `--min-z-fps 29` because the plan declares 30 fps).

**Result:** the transient is filtered by **placement, not by a fallback** — the spike costs +93 ms of p90 on
All Cloud (max 577 ms) and ~+2 ms on All Edge / client_render, which never cross that leg. Offload C is the
price of a pixel crossing: **17.1 tick/s** (1/RTT) for 56.50 ms, between All Cloud's 60 tick/s and All Edge's
16.80 ms. And **1080p30 holds 30.0 fps** where 1080p60 does not, so the 1080p conclusion is "the codec, not
the resolution, is what this rig cannot afford at 60 Hz".

### W11 — The hardware cell (NVENC/QSV), and it came out negative
- [x] Y rebuilt on `h264_nvenc` (RTX 2070 SUPER, confirmed in the banner), Z on `h264_qsv`; same three
      overdraw cells × 2 repeats, **12/12 valid**.
- [x] Archived: `docs/reports/hardware_codec/` (table, latency table, manifest, 13 runs incl. the QSV probe).

**Result:** the boundary **moved inward**. NVENC made the server slower (×32: 18.61 → 19.79 ms/frame,
56.2 → 46.8 fps) because the per-frame pygame→yuv420p conversion, upload and session bookkeeping cost more
than the transform they replace; QSV decode ran at **18 fps** against software's 60. Both hardware paths are
dominated by host↔device copies. The software baseline is therefore the correct one for this report, and a
zero-copy pipeline is recorded as future work. The prediction in the report draft is marked **falsified**.

### W12 — The results document (`docs/tests_result.md`)

- [x] Aim, prerequisite, matrix, variables (**formula + unit + the way each
      column can mislead**), one sheet per pattern, findings, conclusion,
      boundaries.
- [x] Sheets are **generated** from the archived run folders by
      `tools/results_sheet.py` between marker pairs (`--check` fails on drift, so
      no number can disagree with the run it quotes); `tools/tier_costs.py`
      prints the who-pays table the dataset READMEs used to build by hand.
- [x] **Staleness audit** before writing: `e2e`, `rtt`, `fps` and `cpu_x` were
      never stale (today's re-check falls inside the recorded ranges). `present`,
      `cpu_z`, `z_render` and `copy` are *session*-dependent: the client's
      `present` is 1.4 ms with the window visible and 0.1–0.3 ms with it behind
      the console, which is what made the campaign and the load sweeps look
      inconsistent.
- [x] **Re-measured the whole matrix** on one build (`docs/reports/recheck_20261205/`,
      98 runs, panels closed, window visible) as a reproducibility check rather
      than a replacement: the WAN-side cells reproduce within a few percent, the
      edge-side cells moved with the Y↔Z hop (5–6 → 10–14 ms RTT between
      sessions), and All Edge tracks that hop almost one-for-one while client
      render moves about a third as much.
- [x] Two archive bugs surfaced by the audit and fixed: a *minimised* client
      window (17×40 icon rect) being centred by `ensure_visible`, and the
      `x32`-load cells measured before the knob reached the tier that renders
      (those rows are now marked ⚠ and excluded from every average, by one rule
      in `common.compare` that both the sheets and the cost table use).

**Acceptance:** every number in the document traces to an archived run, and
`python tools/results_sheet.py --check` is green.

## Progress log
| # | item | status | evidence |
|---|---|---|---|
| W1 | aggregation | **done 2026-12-01** | `--aggregate` reproduces the campaign: 188.10 / 162.00 / 30.20 ms with n=3, spread 7.2 / 0.5 / 12.3 %, all `ok`; 5 tests; archived as `docs/reports/campaign_3machine/comparison_campaign_aggregate.md` |
| W2 | aggregate figure | **done 2026-12-01** | `compare.cmd --png` -> `docs/reports/campaign_3machine/comparison_campaign_aggregate.png` (bar = median, whiskers = min/max, second panel = e2e - legs*rtt, All Edge `n/a`); 5 graph tests |
| W3 | stress set | **done 2026-12-01 (partial)** | heavy+720p60 (n=2, both `ok`): All Cloud 199.40 ms, pipeline share **23.30 -> 33.60 ms (+44 %)**, All Edge 27.57; heavy+1080p60 **saturated the testbed** (client downscale of 1080p into a 720p window, X encode 20.3 ms -> 4 fps, one run aborted `reason: error`) - needed W4 (Z display) before 1080p was measurable. **Resolved later the same day**: W4a removed the client downscale (`z_display` 1:1) and `client_render` at 1920x1080 holds 60 fps for 12.50 ms, so 1080p is measurable without a codec - see the 1080p addendum in `docs/reports/client_render/`. Archived: `docs/reports/stress_set/` |
| W4 | panel Z + fixes | **done 2026-12-01**: window policy `auto`/`fit`/`WxH` (client no longer scales a 1080p stream into a 720p window), runtime `display` command + `environment.z_display`, panel Z row / `e2e_raw` / Z-attached, quiet `X link down`, WAN-free `rtt 0` exemption; 12 tests. The present-rate half of the original row was **dropped by decision**: capping the present rate saves only the ~8 ms blit, it cannot make 1080p60 work, and `client_render` removes the decode as well | |
| W5 | client_render (D on Z) | **done 2026-12-01** — matched vs All Edge (medium, 720p60, same link, n=2, both `ok`): **11.05 vs 19.55 ms (−8.50 ms, −43 %)**, 60.0 tick/s, 0 backwards/0 timeouts, state 9 KB/tick ≈ 537 KB/s, `z_render` 0.70 ms, no encode/decode at all. Archived: `docs/reports/client_render/` | |
| W6 | plans + matrix | **deferred 2026-12-01 (decision)**: the matrix document, the 39-plan index and the cost table are not written; only the README campaign table was switched to v2. Recorded here so the gap is visible: the axis W6 wanted to document (Z's location — every run had Z on the LAN, `rtt_zy` 3–13 ms) is still unstated | |
| W7 | campaign v2 | **done 2026-12-01**: 20/20 runs valid, **0 retries**, one session. All Cloud **178.65** · Offload A/B **156.80** (−12.2 %) · All Edge **19.70** (−89.0 %) · Client render **9.30 ms** (−94.8 %); `e2e − n·rtt` 16.85 / 14.80 / — / 6.00 ms; spread 3.3 / 3.5 / 21.3 / 36.6 %. Archived: `docs/reports/campaign_v2/` | |

| W8 | resource instrumentation | **done 2026-12-03 (WS5 G)**: per-tier CPU/RSS in the report, table and panel; `CPU core % X/Y/Z` column; the client's cost split into decode/copy/present/render; four stale-cache leaks fixed (a quiet tier used to report the previous run's numbers); `frame_kb` records the *achieved* pixel size. Campaign v3 batch A: **6 cells × 5 repeats, 30/30 valid, 0 retries** — All Cloud **185.80** · Offload **159.40** · All Edge **16.80** · client_render 720p **8.00** · 1080p **13.30** · heavy **13.20 ms**, with `X/Y/Z` core % `85/6/69` · `93/8/68` · `0/90/68` · `0/6/19` · `0/6/41` · `0/11/25`. The aggregate's resource columns are medians of the repeats (they were the first run's until `AGG_METRICS` was fixed). Archived: `docs/reports/campaign_v3/` | |
| W12 | results document | **done 2026-12-05**: `docs/tests_result.md` — §0 provenance, §1 matrix, §2 patterns, §3 variables (formula/unit/caveat), §4.1–4.7 one sheet per pattern, §5.1–5.9 findings, §6 conclusion, §7 boundaries. Generated regions: `tools/results_sheet.py --check`; who-pays table: `tools/tier_costs.py`. Re-measurement: `docs/reports/recheck_20261205/` (98 runs) — WAN-side cells reproduce, edge-side cells track the Y↔Z hop, `present` 1.4 ms vs the 0.1–0.3 ms hidden-window floor |


## Risks / open questions

1. **1080p60 may fail the validity gates** (X encode or laptop decode) — accepted as a result; the
   stress table may carry `n < 3` valid rows and will say so.
2. **`client_render` competes with time** — if it slips it becomes documented future work (pattern,
   state channel, expected trade-off), not a silent gap.
3. **Z-location dimension needs a third network** — owner will use a phone hotspot or another
   household; DERP-relay behaviour is part of that finding.
4. Repeating one configuration back-to-back measures noise, not day-to-day variation: the official run
   spreads repeats across the session (round-robin already helps).
