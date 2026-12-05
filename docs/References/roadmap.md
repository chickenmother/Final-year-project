# Roadmap, schedule and workstreams

Status: 2026-12-05, **`dev` at `af2c357`** (WS5 complete *including* resource instrumentation and the
results documents: campaign v3 batch A 30/30 valid with per-tier CPU/RSS, `client_render` at
720p/1080p and heavy, legacy-fallback figure, local floor on both machines, the load sweeps, and the
document pair `docs/tests_result.md` (one line per test combination, generated from the newest
session) + `docs/test_history.md` (what was measured before, what changed, what is left to run)).
`main` is still at `v0.6-campaign`; merge `dev` → `main` for the submission snapshot. Previous tags:
`v0.7.4-ws5` (campaign v2 + docs), `v0.7-ws5` (campaign v2), `v0.6-campaign`, `v0.5.2-ws4.2`,
`v0.5.1-ws4.2`, `v0.5-ws3.5`, `v0.4-ws2.2`. This file is the single source of truth for
workstreams, schedule and current progress; the dev/feature/release model is in
`docs/References/branches.md`.

## Naming

- Workstreams: **WS0 Foundation**, **WS1 System performance**, **WS2 Test tooling**,
  **WS3 Task placement**, **WS4 Validation & reporting**.
- Item IDs are `WS<t>.<n>` (for example `WS2.2`). An experiment adds the video preset:
  `WS1.1-A0`, `WS1.3-A1`. A report is identified by its workstream/preset and timestamp.
- `A0`, `A1`, `A2`, `intra`, `current` are **video presets**, not phases or workstreams.
- Historical labels (`Phase A/B`, `Phase 1/2/3`, `Milestones 1-6`) are retained only
  in archived evidence; the mapping is below.

## Overview

- **WS0 Foundation** - game core, menu/overlay, baseline 3-tier pipeline.
- **WS1 System performance** - X video/latency: baseline, keyframe fix, post-fix, network.
- **WS2 Test tooling** - runner/CLI, Tk control panel, X runtime control.
- **WS3 Task placement** - router, All Cloud / Offload A/B / All Edge / Pinned L, L/U metrics.
- **WS3.5 Free placement** - any A-E split as a stage chain (5 stages, 32 assignments), pixels
  channel for D→E, panel row editor, per-run crossing/stall counters.
- **WS4 Validation & reporting** - local/lab validation, comparison report, docs/archive.

## Schedule (sequence, not calendar dates)

| Order | Item | Work | Exit criterion | Effort |
|---|---|---|---|---|
| **Done** | WS5 W7 | Campaign v2 | 4 patterns × 5 repeats on the three machines, `--require-valid`, aggregate table + figure | 20/20 valid, **All Cloud 178.65 · Offload 156.80 · All Edge 19.70 · Client render 9.30 ms**; archived `docs/reports/campaign_v2/` | 1 session |
| **Done** | WS5 W8 | Resource instrumentation + campaign v3 | per-tier CPU (cores of one process) / RSS / decode-copy-present-render in the report, table and panel; every per-run number cleared at start; 6 cells × 5 repeats | 30/30 valid: **All Cloud 179.90 · Offload 154.70 · All Edge 16.90 · client_render 11.40 (1080p 10.70, heavy 10.70)**, `CPU core % X/Y/Z` `90/6/70` · `0/98/67` · `0/4/21`; archived `docs/reports/campaign_v3/` | 1 session |
| **Done** | WS1.3 | Post-fix smoke on the pulled lab X; one Y/Z; `ws1_3_a1.json`; report + X log | report `20261123-153034`; p50 79.2 / p90 108.94 vs WS1.1-A1 62.4 / 85.8 | 1 session |
| **Done** | WS2.2 | `tools/test_panel.py` Tk panel | start/pause/resume/terminate, timeline, live metrics, reports, Z window; E2E run `20261123-161423` | 2-3 sessions |
| **Done** | WS2.3 | X `video` / `stats` / `stop` | panel switches presets without restarting X; E2E `20261123-164025` (live A1→A2, 60 fps) | 1-2 sessions |
| **Done** | WS3.1 | Y task router + All Cloud | A-E/L placed on X; per-task metrics; E2E `20261124-111232` | 2 sessions |
| **Done** | WS3.2 | Offload A/B | A/B on Y; C-E/L on X; E2E `20261124-115317`; comparison report | 2 sessions |
| **Done** | WS3.3 | All Edge + Pinned L | C/D/E on Y; L on X; E2E `20261124-120713` | 2 sessions |
| **Done** | WS3.4 | L SQLite + U leaderboard view | store on X, submit/top through Y, ranked screen on Z | 2 sessions |
| **Done** | WS3.5 | Free placement (any A–E chain) | F1 model/plan/panel + F2 chain executor, pixels channel, build guard; 8-run local matrix below | 4 sessions |
| **Done** | WS4.2 | Comparison report | matched-RTT + real-WAN matrices for presets and chains; chain/tick columns; tables archived in `docs/reports/` | 3 sessions |
| **Now** | WS4.3 | Docs/archive/final report | merge `dev` → `main`, tag `v0.5-ws3.5`, README/AGENTS/sync consistent, report written | ongoing |
| **Done** | WS5 | Test method: aggregation, stress set, baselines, client policy | W1 aggregate (`--aggregate`, n/median/spread), W2 aggregate figure (`--png`), W3 stress set, Z floor (`local_bench.py`, 0.84 ms on the laptop), W4 panel/window policy (`FYP_WIN_SIZE=auto/fit/WxH`) + stable start handshake, W5 `client_render` (D+E on Z, no codec), W7 campaign v2 (20/20 valid) | done 2026-12-01; **W6** (matrix document + plan index) deferred by decision; the W4 present-rate control was dropped (it saves only the ~8 ms blit and cannot make 1080p60 work) |

Dependencies: WS1.3 is done (report archived) but a repeat is worth doing once the network/RTT is
recalibrated. WS2.2, WS2.3 and WS3.1–WS3.4 are done: all three placement patterns run with per-task
metrics and (for Offload A/B) the upload cost, and L/U provide the leaderboard. WS4.2 (the formal
comparison report) is the remaining research deliverable; WS4.3 runs throughout.
Adjust the sequence to the FYP deadline.

## Current state (verified 2026-11-26)

- Repo released as **`v0.5-ws3.5`**: `dev` and `main` point at the same tree (the merge commit that
  carries the tag); the previous tag was `v0.4-ws2.2`.
- WS3.4.1 (safe test overlay) and WS3.5 (free task placement) are implemented, documented and
  validated on loopback **and** over the WAN: preset and chain matrices are measured, and the
  tables are archived in `docs/reports/`.
- Lab X is at `cda0f52` (WS1.2) and must be pulled to the current commit for the next lab run;
  the WS3.1–WS3.5 checks used a local X. Y now warns (`chain_warning`, panel `⚠`) if a stale X
  accepts a custom table without confirming chain support.
- No X/Y/Z left running: the E2E tiers were stopped after the run (AGENTS cleanup rule).
- Reports: WS1.1 A0/A1/A2, WS1.3-A1 `20261123-153034`, WS2.2 `20261123-161423`, WS2.3
  `20261123-164025`, WS3.1 All Cloud `20261124-111232`, WS3.2 Offload A/B `20261124-115317`,
  WS3.3 All Edge `20261124-120713`, the 1-HP game-over run `20261124-124706` and the WS3.5
  chain matrix (below).
  Matched medium comparison on one PC: All Cloud `20261124-120640` e2e p50 14.85,
  Offload A/B 15.70 (536 KB/s upload), All Edge 13.10 (Y render 1.68 ms, encode 3.06 ms).
- WS3.4 evidence: direct X submit → rank 1; Z `leaderboard_get` → same row through Y;
  1-HP match → second row with `source: test`; U screen rendered both rows.
- WS3.5 evidence (isolated ports 8010-8012, 1280x720 H.264, local loopback):

  | chain | crossings | Z fps | e2e p50 | report |
  |---|---|---|---|---|
  | All Cloud (regression) | 0 | 60.0 | 16.1 | `20261124-143954` |
  | Offload A/B (regression) | 1 state | 60.0 | 16.6 | `20261124-144012` |
  | All Edge (regression) | 0 | 30.0 | 17.6 | `20261124-144129` |
  | A/B on X, C/D/E on Y | 1 state | 60.0 | 13.4 | `20261124-144414` |
  | A on X, B on Y, C/D/E on X | 2 state | 60.0 | 15.5 | `20261124-144629` |
  | A-D on X, E on Y (pixels, 30 s medium) | 1 pixels | 60.0 | 28.1 | `20261124-145508` |
  | A-D on Y, E on X (pixels raw) | 1 pixels | ~47 | 30.0 | `20261124-145259` |
  | A-E on Y | 0 | 60.0 | 12.4 | `20261124-144955` |

  The JPEG D→E hop costs ~15 ms of e2e at 1280x720/60 (88 KB per frame); raw costs
  ~120 MB/s and drops Z to ~47 fps without a stall or an IDR loop, because the sender
  declares its stride so Z never mistakes a gap for a lost packet.

  The chain rows above predate the flow-control gate (`common/pipeline.FlowGate`, one tick in
  flight). Re-measured with it (`A/D/E on Y`, B/C on X, heavy, 2 crossings, `20261126-163635`):
  0 ms → e2e p50 22.8 / p90 26.1 ms at 60 tick/s and **0 backwards**; 200 ms → p50 191.7 /
  p90 220.1 ms at 4.7 tick/s, i.e. 1/round trip. Before the gate the same run reported 207 of 882
  samples with the game tick going backwards and a fake 16.5 tick/s.
- Validation gate: 241 unit tests, selftest hash `30f043...`, `tools/check_plans.py` (30/30 plans).

## Current progress

| Item | Status | Notes |
|---|---|---|
| WS0.1 Game core | Done | task-oriented core, entities, waves, snapshot/restore |
| WS0.2 Menu/overlay/game-over | Done | menu, pause/game-over overlays, config editor; the ranked screen landed in WS3.4 |
| WS0.3 Baseline 3-tier | Done | X authoritative + Y fallback + Z display |
| WS1.1 Baseline | Done/archived | presets A0/A1/A2 under `logs/raw/phaseA_*` |
| WS1.2 Keyframe fix | Code done | `7d54592`; lab X at `cda0f52`; local 60 fps, 0 skips, 0.55 kf/s |
| WS1.3 Post-fix verification | Done | report `20261123-153034` (mode X); e2e p50 79.2 / p90 108.94; WS1.1-A1 was 62.4 / 85.8 |
| WS1.4 Network/adaptive | Planned | delay timeline exists; adaptive bitrate later |
| WS2.1 Test runner/CLI | Done | `1c20dce`; 27 tests; plan/report protocol |
| WS2.2 Tk panel | Done | `tools/test_panel.py` + `panel_model.py`; 28 new tests; E2E run `20261123-161423` |
| WS2.3 X runtime video | Done | `video`/`stats`/`stop` + `common/xstats.py`; E2E `20261123-164025` |
| WS2.3.1 Per-tier resolution/fps | Done | `x_video`/`y_video` state drives render+encode+header+gating (the A2 preset used to rebuild a 540p encoder while X rendered 720p); `stream_every(fps)` 60/30/20/15; plan blocks, panel **X**/**Y** rows, `{"cmd":"video","target":…}`; live `20261130-151435` (X 960x540@30, x_fps 30) + `20261130-151541` (Y 640x360@30, y_fps 30, `video_applied_y`) |
| WS3.1 Router + All Cloud | Done | `common/placement.py`; All Cloud applied, L pinned; E2E `20261124-111232` |
| WS3.2 Offload A/B | Done | `step_ab`/`step_c` split, `state` upload, `offload` metrics; E2E `20261124-115317` |
| WS3.3 All Edge + Pinned L | Done | A-E on Y, X idle (L only), no upload; E2E `20261124-120713` |
| WS3.4 L/U + metrics | Done | SQLite L on X, submit/top via Y, U screen on Z; 107 tests |
| WS3.4.1 Safe test overlay | Done | `safe` config on `test_start`, Z deep-merges; `FYP_TEST_SAFE=0` opt-out |
| WS3.5 Free placement (F1) | Done | `Chain`/`resolve_chain`/`describe_chain`, `placement: custom` + `placement_tasks`, panel A-E rows, L pinned |
| WS3.5 Chain executor (F2) | Done | `common/pipeline.py` routing + wire format, `step_a`/`step_b`, Y/X generic executors, pixels channel (JPEG/raw), stride declaration |
| WS3.5 Reporting + build guard | Done | `pipeline.report_fields` (every report has `crossings`/`stalls`, 0 on presets), `Y_BUILD`/`X_BUILD` stamps, `chain_warning` + panel `⚠` |
| WS3.5 Flow control | Done | `pipeline.FlowGate` one tick in flight; report `ticks_per_s`/`tick_backwards`/`chain_timeouts`; `FYP_CHAIN_TIMEOUT`; live run `20261126-163635` shows 0 backwards |
| WS3.5 Chain matrix (100 ms) | Done | 100 ms injected, 720p60, medium (3+20 s): 0 crossings 15.5 ms @60 tick/s, 1 state crossing 118.8 (+1 RTT, 8.6 tick/s), 1 pixels crossing 121.9 but 1.9 tick/s with 44 gate timeouts, 2 crossings 223.7 (+2 RTT, 4.6 tick/s); pipeline share 16.7-19.7 ms in every row; `20261130-160919/161015/161043/161111` |
| WS3.5 WAN chain (field) | Done | real link (lab X ↔ home PC, Tailscale direct, ICMP 31 ms), no injected delay: 0 ✕ 15.9 ms @ 60 tick/s, 1 ✕ 53.8 (20.4 tick/s), 2 ✕ 88.4 (11.9 tick/s) → **+34.7 ms per crossing** against a 31 ms ICMP RTT; 0 backwards/timeouts/stalls; `20261130-162720/162750/162819` |
| WS3.5 Panel events | Done | event list shows `hold` + `window`; `Remove` visible (pack→grid); overlapping delay windows rejected on Apply/Preview |
| WS1.4 RTT probe | Fixed | X now answers Y's `{"t":"ping"}` (it used to answer a `pong` nobody sent, so every report had `rtt 0.0`); `common/net.ping_reply` + 4 tests; live `20261130-144047` shows 0.8 ms baseline / 201.3 ms at 200 ms injected |
| WS4.2 Per-run folders + graph | Done | `logs/reports/<id>/` with json/csv/png; `common/graph.py` geometry + Pillow PNG; panel **Graph** frame above Reports; **Browse…** in Explorer |
| WS4.1 Local/lab validation | Ongoing | repeatable runs; duplicate-process hygiene |
| WS4.2 Comparison report | Done | `common/compare.py` + `tools/compare_reports.py` + `compare.cmd`; 23 tests; columns `chain`, `rtt p50`, `e2e − n·rtt`, `ticks/s · back · timeouts`, `rtt_zy p50`, `valid`; **matched-RTT preset matrix** `155244/155409/155543` (117.1 / 117.2 / 19.4 ms), **chain matrix** `160919/161015/161043/161111`, **real-WAN** presets + chains; tables archived under `docs/reports/` |
| WS4.3 Three-machine campaign | Done | first official dataset: X lab (Tailscale, 32-38 ms connect) + Y home + Z laptop, 100 ms injected, 720p60, 3 repeats round-robin, 9/9 cells valid, no retries needed. Medians: All Cloud 188.1, Offload 162.0 (-13.9%), All Edge **30.2 ms (-83.9%)**; e2e-rtt 12.8-26.3 ms; Z held 60 fps. Reports + manifest in `docs/reports/campaign_3machine/` |
| WS4.3 Local floor + legacy baseline | Done (tooling) | `tools/local_bench.py` (same Game/seed/pattern, safe overlay, step/render/present per tick) + `ws4_3_legacy_auto.json`; floor measured 0.94 ms windowed / 0.92 headless on the home PC (58.9 tick/s); three-point table local 0.94 -> All Edge 30.9 (+30.0) -> All Cloud 188.1 (+187.2); 4 plans/tests added, 30 plans |
| WS4.3 Campaign runner | Done | `common/campaign.py` + `tools/run_matrix.py`: round-robin repeats, gap + retry for the Z-reconnect race, session manifest (commit/host/URIs/freeze/observed video/link probe/cells) and the comparison table; 14 tests |
| WS4.2.1 Campaign hardening | Done | `e2e_raw` sampled next to the EMA (100 ms run: p99 121.1 EMA vs 127.3 raw), comparison prefers raw with `e2e_source`; validity gates (`rtt 0`, backwards, stalls, `z_fps < 57`) + `--require-valid`; `FYP_VIDEO_SIZE`/`FYP_VIDEO_FPS` freeze one video setting per matrix; **chain E-stage now honours the stride** (it encoded every tick while reporting 30 fps); `ws4_3_z_capacity.json` |
| WS4.3 Docs/archive | Ongoing | this roadmap; README/AGENTS/sync |
| WS5 Baselines | Done | `client_render` matched vs All Edge **11.05 vs 19.55 ms**; laptop floor **0.84 ms** → ladder +8.46 / +18.86 / +177.81 ms; legacy fallback switch t≈11.6 s, recovery t≈28.8 s, X at 0 fps; stress set corrected (1080p60 All Edge is *marginal*, not impossible) |
| WS5 G Resources | Done | `common/resources.py` (cores of one process, RSS, `logical_cpus`); report `resources.{x,y,z}` + `cpu_*`/`rss_*`/`present`/`copy` per sample; `CPU core % X/Y/Z` column; four stale-cache leaks fixed; `frame_kb` (achieved) recorded. Findings: placement is a CPU **transfer** (Z 0.69 → 0.68 cores from All Cloud to All Edge) and only removing the codec cuts the client (0.68 → 0.19 cores, 23× faster); state channel is **O(entities) not O(pixels)** (8,958 B/msg at both 720p and 1080p) |
| WS5 H Render load | Done | `render_overdraw` plan field (N× the raster work, identical pixels — a test pins ×4 ≡ ×1) + `tools/render_load.py` (limiting tier's ms/frame and **implied capacity**). Sweep N ∈ {2,4,8,16,32,64} × {client_render, All Edge}, 24/24 valid: **the server saturates first** — All Edge leaves 60 fps between ×16 and ×32 (Y 18.6 ms/frame), client_render holds 60.0 fps to ×32 and fails at ×64. So streaming does not rescue a too-heavy game here: it pays the render again plus an encode. Overload degrades differently — video loses frames at bounded latency (100 ms), state keeps fps and loses synchrony (2.9 s). Archived: `docs/reports/render_load/` |


Measured video axis (WS2.3.1, isolated loopback, light workload, 2+8 s):

| run | tier | settings | stream fps | e2e p50 |
|---|---|---|---|---|
| `20261130-151435` | X (All Cloud) | 960x540 @ 30 (every 2 ticks) | x 30 / z 30 | 20.0 ms |
| `20261130-151541` | Y (All Edge) | 640x360 @ 30 (every 2 ticks) | y 30 / z 30 | 6.9 ms |

Both swapped live from the 1280x720/960x540 start-up encoders and the report recorded the applied
blocks (`video_applied` / `video_applied_y`). The All Edge row is the cheap-encode case: 640x360@30
is ~4.5× fewer pixels per second than 1280x720@60, so e2e p50 falls from 13-17 ms to 6.9 ms — the
render/encode budget, not the network, is what that configuration buys.

### WS1.1 baseline results (archived)

- A0 GOP30/720p: e2e p50 62.6 / p90 83.96 ms; ~2.0 keyframes/s; keyframes 99-224 KB.
- A1 GOP120/720p: e2e p50 62.4 / p90 85.8 ms; raw X log lost.
- A2 GOP120/540p: e2e p50 53.2 / p90 77.54 ms; ~0.5 keyframes/s; keyframes ~205 KB; one 321 ms outlier.

### WS1.2 local verification (earlier isolated test)

60.2 fps, 0 skipped ticks, 0.55 keyframes/s, 97-117 KB frames, encode ~5.5 ms,
first-frame e2e ~13.1 ms, decode ~3.9 ms; intra-refresh max frame ~17 KB.

## Next step

1. Keep the WS1.3 `20261123-153034`, WS2.2 `20261123-161423`, WS2.3 `20261123-164025`, WS3.1 `20261124-111232`, WS3.2 `20261124-115317`, WS3.3 `20261124-120713`, comparison `20261124-120640`, game-over `20261124-124706`, WS3.5 matrix, RTT probe `20261130-144047`, video `20261130-151435/-151541` and WAN preset reports `20261130-152809/152948/153112` with the archive.
2. **Done 2026-11-30, in two tiers of evidence.** (a) Matched-RTT matrix on one PC with the X↔Y leg
   delayed a fixed 100 ms and all rows at 720p60 (`ws4_2_wan_100ms_*.json`): All Cloud
   `20261130-155244` 117.1 ms, Offload A/B `20261130-155409` 117.2 (+0.1, 526 KB/s), All Edge
   `20261130-155543` **19.4 ms** with a 25 ms p99 — placement is the only variable, `e2e − rtt`
   14.3 ms on both X rows matches the 14.85/15.70 local values. (b) Real-WAN run of the same three
   presets: 76.6 / 55.7 / 11.5 ms at rtt 62.7 / 40.9 / 32.8 (unmatched RTT, All Edge at 30 fps) —
   the field version. Quote (a) for placement claims; (b) shows it holds on a real link.
   Tables: `logs/reports/comparison_wan_emulated.md` and `comparison_wan.md`.
3. **Done 2026-11-30:** the WS3.5 chain matrix at the same 100 ms (`ws4_2_chain_100ms_*.json`,
   medium 3+20 s, 720p60 both tiers) — 0 crossings `20261130-160919` 15.5 ms @ 60 tick/s; 1 state
   crossing `20261130-161015` 118.8 (+1 RTT, 8.6 tick/s); 1 pixels crossing `20261130-161043`
   121.9 but **1.9 tick/s and 44 gate timeouts** (720p JPEG per tick over a 100 ms link cannot feed
   the gate); 2 crossings `20261130-161111` 223.7 (+2 RTT, 4.6 tick/s). `e2e − n·rtt` = 16.7 /
   19.8 / 19.7 ms → placement changes the number of legs, not the per-tick cost. `tick_backwards`
   0 in all four. Table: `logs/reports/comparison_chain_100ms.md`.
   Optional follow-up: one chain confirmation on the real WAN (`pipeline_on_y`), and F3 is now
   implemented (chain + ticks/s · back · timeouts + `e2e − n·rtt` columns).
4. **Done 2026-11-30:** the same chains on the real link (lab X ↔ this PC, Tailscale direct, ICMP
   31 ms, no injected delay; `ws4_2_wan_chain_*.json`): 0 ✕ `20261130-162720` 15.9 ms @ 60 tick/s,
   1 ✕ `20261130-162750` 53.8 (49.1 ms/tick), 2 ✕ `20261130-162819` 88.4 (83.8 ms/tick) →
   **+34.7 ms per crossing** against a 31 ms ICMP RTT, with 0 backwards/timeouts/stalls. Same shape
   as the emulated matrix, so the cost is the link's round trip and not the injection. Read it from
   `ticks/s`: the app-level ping carries X's video queueing (34-48 ms vs 31 ms ICMP), so
   `e2e − n·rtt` goes slightly negative at 2 crossings.
5. Fine tuning after the WAN runs (the user's call), then WS4.3: fold the WAN tables into the
   README/docs, merge `dev` → `main` and tag the release (`v0.5-ws3.5` or later).
   **Rejected on the way (2026-11-30):** tick batching. `game/simulation.py` builds the pending-damage
   queue in `step_a`/`step_b` and consumes it in `step_c`, so `A×N` then `B,C×N` would discard N−1
   ticks of damage — a different game, not a faster one. Overlapping ticks would need
   prediction/rollback. Consequence for the tables: preset rows stay at 60 tick/s at any RTT (they are
   pipelined) while chain rows run at ~1/RTT, so chain rows are compared **per tick**, never on
   per-run totals.

## Old -> new mapping

| Old name | New name |
|---|---|
| Phase A | **WS1.1 Baseline** |
| A0 / A1 / A2 | **video presets** used by `WS1.1-A0/-A1/-A2` (not phases) |
| Phase B | **WS1.2 Keyframe fix** + **WS1.3 Post-fix verification** |
| Phase 1 | **WS2.1 Test runner** |
| Phase 2 | **WS2.2 Tk panel** |
| Phase 3 | **WS2.3 X runtime control** |
| Task placement / Milestones 3-5 | **WS3.1-WS3.4** |
| Milestone 1 / 2 | **WS0.1 / WS0.2** |
| Milestone 6 | **WS3.5 (stretch)** |
| Final report | **WS4.1-WS4.3** |

## Historical names (retained, not rewritten)

- `logs/raw/phaseA_*` and `logs/raw/phaseA_README.md` - raw WS1.1 evidence; git-ignored.
- `logs/reports/2026*` - historical report data; the old `plan.name` values remain inside.
- `docs/archive/GAME_MVP_PLAN.md` - historical Milestones 1-6 plan.
- Existing `sync.txt` entries and commit messages - handoff/commit history.

Active docs, code, plans and new reports use WS names. The historical paths are kept so the
evidence stays traceable; this file is the mapping.

## Risks / blockers

- Duplicate Y/Z processes invalidate runs; only one pair at a time (AGENTS cleanup rule).
- **All three tiers must run the same commit for a WAN run.** The lab X is at `cda0f52`; WS3.5
  changed both gateways and Z's frame handling. Pull X *and* Y (and Z), then confirm
  `X tasks: … (build ws3.5)` on Y. A stale X shows up as `⚠` on the panel's chain line rather than
  a silently one-tier chain.
- The D→E pixel split re-renders on the sending tier for the JPEG payload (correct, not optimal),
  and only 8 of the 32 A–E assignments have been run live (the model test covers all 32).
- WS4.2 needs the WAN numbers; final report and release tag wait for them (and for the tuning the
  user still wants).
- No commit/push unless explicitly requested; lab X no pull until asked.

## Related docs

- `README.md` - architecture, baseline, task model, commands.
- `docs/test-panel.md` - protocol/report schema, WS2.2 panel guide, WS2.3 plan.
- `docs/References/context.md` - topology, machines, current status.
- `docs/References/commands.md` - setup/run/test commands.
- `AGENTS.md` - universal rules and references.
- `sync.txt` - cross-tier handoff log.
- `docs/References/branches.md` - branch model and node packaging.