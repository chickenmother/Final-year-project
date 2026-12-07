# Project context

- 3-tier: Cloud X → Edge Y → Client Z. Input Z→Y→X; video X→Y→Z.
- Runtime: X runs A–E + render/stream; Y is the decision proxy + fallback and holds the task
  router; Z is U; L is pinned to X. A plan can now place each stage of A–E on either tier.
- The README has the full architecture, task model A–E/L/U, and placement patterns (including the
  WS3.5 chain model and the D→E pixels channel).

## Machines (current assignment; not fixed)

| Machine | Role | Notes |
|---|---|---|
| Home desktop (chicken-mother) | Y (sometimes Z) | confirm current assignment |
| Lab desktop (matslabsungky) | X | pulled to `cda0f52` |
| Laptop1 (andoryuuuspc) | Y or Z | |
| Laptop2 (pc23-148d) | Z | |

Only one Y and one Z at a time. Placement is not fixed; I test combinations.

## Current status

- WS2.1 test runner/CLI shipped; WS2.2 Tk control panel shipped (`tools/test_panel.py` +
  `tools/panel_model.py`); WS2.3 X runtime `video`/`stats`/`stop` shipped (`common/xstats.py`);
  WS3.1 All Cloud, WS3.2 Offload A/B and WS3.3 All Edge shipped (`common/placement.py`,
  `game/simulation.py` A+B/C split); WS3.4 L (SQLite on X) + U leaderboard view shipped
  (`common/leaderboard.py`, `ui/leaderboard.py`); WS3.4.1 safe test overlay shipped.
- WS3.5 free placement shipped on `dev` (`feature/ws3.5-free-placement` fast-forwarded):
  `Chain`/`resolve_chain` (`common/placement.py`), `common/pipeline.py` (routing, counters,
  `stage`/`final`/`stride`/`pixels` wire format, `report_fields`), `step_a`/`step_b`
  (`game/simulation.py`), generic chain executors in `y_gateway.py`/`x_server.py`, panel A–E rows
  + a full-width `chain (WS3.5)` line, report `crossings`/`stream_tier`/`pixels_format`/
  `channels`/`stalls`/`encode_fps`/`stage_p50` (present on preset runs too, as 0/empty), and
  build stamps (`Y_BUILD`/`X_BUILD`) with a `chain_warning` when an old X accepts a custom table
  without confirming chain support. 241 tests; `tools/check_plans.py` loads all 30 plans.
- WS2.3 per-tier video shipped (resolution/fps axis): each tier keeps the settings in force in
  `x_video`/`y_video` and every render site, the pixels header, the encoder rebuild and the stream
  gating read them, so a swap cannot leave the encoder and the frames disagreeing (an A2 preset
  used to rebuild a 540p encoder while X kept rendering 720p). `stream_every(fps)` maps 60/30/20/15
  to 1/2/3/4 ticks; plans take optional `x_video`/`y_video` blocks applied at `test_start` (report
  `video_applied` / `video_applied_y`), the panel has **X**/**Y** size×fps rows with **Apply X**/
  **Apply Y**, and the dashboard accepts `{"cmd":"video","target":"x"|"y","size":[w,h],"fps":n}`
  (Y rebuilds locally; a stride is pushed to Z unless a chain is running).
- WS3.5 flow control shipped: `common/pipeline.FlowGate` keeps one chain tick in flight, so X's
  returning snapshot can no longer roll Y's game clock back (207/882 backwards samples before the
  fix). Reports carry `ticks_per_s`/`tick_backwards`/`chain_timeouts`; `FYP_CHAIN_TIMEOUT`
  overrides the default `max(0.5 s, 4×RTT)`. A chain therefore runs at 1/(round trip) tick/s —
  `20261126-163635` measured 60 tick/s at 0 ms and 4.7 tick/s at 200 ms with 0 backwards.
- Panel event list now shows each event's `hold` and `window`, `Remove` is visible (it was packed
  off-screen at 1 px), and overlapping delay windows are rejected on Apply/Preview.
- WS4.2 per-run folders + graph shipped: `logs/reports/<id>/` holds `<id>.json`, `<id>.csv` and
  `<id>.png`; `common/graph.py` produces the geometry (shared by the panel canvas and the PNG);
  the panel has a **Graph** frame above the (4-row) Reports list plus **Browse…** (Explorer) and
  **Save graph…**. Legacy flat reports stay readable.
- Lab X pulled to `cda0f52` (WS1.2) and needs a pull for WS2.3/WS3.x/WS3.5; those E2Es used a
  local X. No X/Y/Z left running (the E2E tiers were stopped). One Y and one Z at a time.
- WS1.3 complete: `20261123-153034`. WS2.2: `20261123-161423`. WS2.3: `20261123-164025`.
  WS3.1: `20261124-111232`. WS3.2: `20261124-115317` (536 KB/s upload). WS3.3: `20261124-120713`
  (X idle, Y 60 fps). WS3.4: L store + U view (direct submit rank 1, Z fetch through Y, 1-HP
  game-over row `20261124-124706`). Matched medium comparison: All Cloud `20261124-120640`
  e2e p50 14.85, Offload 15.70, All Edge 13.10 on one PC.
- WS3.5 local matrix (isolated ports 8010-8012, loopback): All Cloud 16.1 ms / Offload A/B 16.6 /
  All Edge 17.6 / A-B on X + C-E on Y 13.4 / split A/B 15.5 / A-D on X + E on Y (JPEG, 30 s
  medium) 28.1 at 60 fps / A-D on Y + E on X (raw) 30.0 at ~47 fps / A-E on Y 12.4. Reports:
  `20261124-143954`, `-144012`, `-144129`, `-144414`, `-144629`, `-145508`, `-145259`, `-144955`.
- WS2.3.1 video check (isolated loopback, light, 2+8 s): X `20261130-151435` 960x540@30 (x_fps 30,
  z_fps 30, e2e p50 20.0) and Y `20261130-151541` 640x360@30 (All Edge, y_fps 30, z_fps 30, e2e
  p50 6.9). Both reports carry the applied blocks.
- **WAN preset matrix done** (lab X on the cloud PC, Y on this laptop, Z beside Y; medium, 5+60 s):
  All Cloud `20261130-152809` e2e p50 76.6 / p90 96.1 (rtt 62.7), Offload A/B `20261130-152948`
  55.7 / 71.2 (rtt 40.9, upload 534.6 KB/s), All Edge `20261130-153112` 11.5 / 12.1 (rtt 32.8, not
  on its frame path). `e2e − rtt` = 13.9 / 14.8 / 11.5 vs local 14.85 / 15.70 / 13.10, i.e. the
  pipeline share and the ranking are RTT-invariant; All Edge is the only tight-p99 row (12.9 ms vs
  407 / 1531 ms — TCP + IDR bursts on the X rows). Table: `logs/reports/comparison_wan.md`.
  Caveat: the three rows ran at different RTTs and All Edge streamed at 30 fps
  (`FYP_Y_STREAM_EVERY=2`), so a matched matrix needs a fixed injected delay and
  `FYP_Y_STREAM_EVERY=1`.
- **Matched-RTT matrix done on this PC** (`ws4_2_wan_100ms_*.json`: delay event 100 ms at t=0, all rows
  720p60 via `x_video`/`y_video`; medium, 5+60 s): All Cloud `20261130-155244` e2e p50 117.1 / p90
  119.2 / p99 124.7 (rtt 102.8), Offload A/B `20261130-155409` 117.2 / 119.6 (rtt 102.9, 526 KB/s),
  All Edge `20261130-155543` **19.4 / 20.8 / 25.0** (rtt 103.5, not on its path; Y sustained 720p60,
  encode 4.94 ms). `e2e − rtt` = 14.3 ms on both X rows vs 14.85/15.70 local. This is the quotable
  placement table (`logs/reports/comparison_wan_emulated.md`); the real-WAN run
  `20261130-152809/152948/153112` (76.6 / 55.7 / 11.5) is the field version.
- **Chain matrix at the same 100 ms done** (`ws4_2_chain_100ms_*.json`, medium 3+20 s, 720p60 on both
  encoders): 0 crossings `20261130-160919` e2e p50 15.5 (60.0 tick/s); 1 state crossing
  `20261130-161015` 118.8 (+1 RTT, 8.6 tick/s); 1 pixels crossing `20261130-161043` 121.9 but only
  **1.9 tick/s with 44 gate timeouts**; 2 crossings `20261130-161111` 223.7 (+2 RTT, 4.6 tick/s).
  `e2e − n·rtt` 16.7 / 19.8 / 19.7 ms and `tick_backwards` 0 in all four: placement buys/removes
  network legs, it does not change per-tick cost. Table: `logs/reports/comparison_chain_100ms.md`.
- **Real-WAN chain field check done** (`ws4_2_wan_chain_*.json`, lab X ↔ this PC over Tailscale
  direct, ICMP 31 ms, no injected delay, medium 3+20 s, 720p60): 0 crossings `20261130-162720`
  e2e p50 15.9 @ 60 tick/s; 1 crossing `20261130-162750` 53.8 (20.4 tick/s = 49.1 ms/tick);
  2 crossings `20261130-162819` 88.4 (11.9 tick/s = 83.8 ms/tick) → **+34.7 ms per crossing** against
  the 31 ms ICMP RTT, 0 backwards/timeouts/stalls. Same shape as the emulated matrix. Caveat: Y's
  app-level RTT carries X's video queueing (43-48 ms here, 34 ms with X idle, 109 ms while X was
  streaming), so read per-crossing cost from `ticks/s` — `e2e − n·rtt` goes slightly negative at 2
  crossings. Table: `logs/reports/comparison_chain_wan.md`.
- Machine facts for the lab link: this PC is **chicken-mother** (100.90.88.64 home); the lab X is
  **matslabsungky** at 100.110.89.20 (public 133.17.164.238, Tailscale direct at 31 ms). Y dials
  `FYP_X_IP=100.110.89.20`; the public IP does not answer from here (lab firewall/NAT).
  and `e2e − n·rtt` (n = one per crossing, one for a preset streaming from X, none for All Edge), so
  a chain matrix is readable straight from the tool (F3 implemented; 16 tests in
  `tests/test_compare.py`).
- **WS4.2.1 campaign hardening shipped** (`v0.5.1-ws4.2`): `e2e_raw` (true per-frame latency) is
  sampled next to the dashboard EMA and the comparison tool quotes it (`e2e_source` records which);
  a 100 ms All Cloud run measured p50 116.3 both ways but p99 121.1 EMA vs 127.3 raw, so the
  archived tables' tails are conservative. Validity gates (`rtt 0`, backwards ticks, stalls,
  `z_fps < 57`) with `--require-valid`, `rtt_zy p50` in the table, `FYP_VIDEO_SIZE`/`FYP_VIDEO_FPS`
  to freeze one video setting per matrix, and `ws4_3_z_capacity.json` as the pre-campaign client
  check. **Bug fixed on the way**: a chain's E stage encoded every tick and ignored the stride, so a
  frozen 30 fps chain reported 30 fps while the wire carried 60 (verified fixed: z_fps 30.0).
- **Campaign runner shipped** (v0.5.2-ws4.2): `tools/run_matrix.py` + `common/campaign.py` run N
  repeats round-robin, gap and retry the Z-reconnect race, then write the comparison table and a
  session manifest (commit, host, Y/X URIs, declared + observed video, TCP link probe, per-cell
  attempts/report ids). README/commands.md document the two commands (capacity gate, then the
  matrix). `--require-valid` refuses a session with a failed cell (exit 2) or invalid row (exit 3).
- **First three-machine campaign measured** (Z on the laptop, X on the lab PC over Tailscale, Y here; 100 ms injected, 720p60, 3 repeats round-robin, 9/9 cells valid, every row `ok`): All Cloud 188.1 ms, Offload A/B 162.0 (-13.9%, 525-534 KB/s upload), **All Edge 30.2 ms (-83.9%)**, p90 47.7 vs 265.9/684.3, `e2e - rtt` 12.8-26.3 ms, Z 60 fps throughout. All Edge is 30 ms rather than 19 ms because the Y->Z hop is now real (~20-30 ms `rtt_zy`). Dataset + raw reports: `docs/reports/campaign_3machine/`.
- Released: `v0.5-ws3.5`, `v0.5.1-ws4.2`, `v0.5.2-ws4.2` and `v0.6-campaign` (dev and main identical
  at the tag). Next: the write-up/report — the numbers to quote are in `docs/reports/`, with the
  three-machine dataset as the headline; optional extras: chain matrix on the same three machines,
  more repeats per cell if the link stays as noisy as it was (p90 684 ms/1.7 s on the X rows).
  WS1.4 adaptive bitrate stays out of scope.
  Roadmap/schedule: `docs/References/roadmap.md`.

## WS5 test method (in progress, 2026-12-01)

- **W1 aggregation** (`common/compare.aggregate`, `compare.cmd --aggregate`): repeated cells are
  combined from the per-run p50s (n, median, min–max, spread) and a cell is valid only if every
  repeat is valid; the campaign reproduces 188.10 / 162.00 / 30.20 ms at n=3.
- **W2 figure** (`common/graph.bars`/`bars_png`, `compare.cmd --png`): the aggregate table as a PNG,
  archived with the campaign.
- **W3 stress set**: heavy + 720p60 is the usable stress point (All Cloud 199.40 ms, pipeline share
  23.30 → 33.60 ms = +44 %, All Edge 27.57 ms). heavy + 1080p60 saturated the testbed.
- **Z floor**: `tools/local_bench.py` (0.94 ms windowed on the home PC) gives the 3-point table
  0.94 → All Edge 30.9 → All Cloud 188.1, i.e. the game itself is ~1 % of the measured latency.
- **Client window policy** (W4a): the 1080p rows were invalid because Z's window was fixed at 720p and
  re-scaled every frame in Python (~8–10 ms on top of ~12 ms decode). `FYP_WIN_SIZE` is now a policy:
  `auto` (default; window follows the stream, no scaling) / `fit` (clamp to Z's desktop) / `WxH`
  (fixed, scales every frame), changeable at runtime with `{"cmd":"display",…}` and recorded as
  `environment.z_display`. The remaining half of that cliff is X (heavy+1080p encode ≈ 20.3 ms/frame).
- **Session handshake** (stabilised): start/stop share Z's frame socket, so the report's second test
  of a session used to fail — Z dropped its socket on `cmd: stop` and Y's next start was written into
  the dying one. Z now stays connected in test mode; Y holds the stream during the handshake and
  re-sends a start that is not acked in 3 s; the timeout is 20 s. In-band control is a documented
  limitation. **Verified 2026-12-01**: four consecutive starts in one session (two 1080p plans × 2
  repeats, `20261201-134726/134754/134907/134935`), no retries, no `reason: error`.
- **1080p60 is capacity evidence, not a placement row** (2026-12-01, `docs/reports/stress_set/`): with
  Z's window at 1:1 (`environment.z_display` = 1920x1080 auto) the client costs
  `11.65 ms decode + ≈8.2 ms present` ⇒ ~50 fps, Y produces 57–58 fps, X under heavy load needs
  `7.11 + 20.50 ms/frame` ⇒ ~36 fps before any network cost, and over the real WAN the All Cloud row
  collapses to 4 fps with a 3.7 s RTT probe (TCP backpressure). 720p60 remains the stress point.
- **Laptop floor measured** (2026-12-01, `docs/reports/local_floor/`): `tools/local_bench.py` on Z
  (`pc23-148d`, medium, windowed) = **0.84 ms** p50 / 0.99 p90 at **58.7 tick/s** (`20261201-151554`),
  slightly faster than the home PC (0.94 / 0.92 ms, 58.9 tick/s). The **ladder** is now complete:
  **local 0.84 → client_render 9.30 (+8.46) → All Edge 19.70 (+18.86) → All Cloud 178.65 (+177.81)** —
  the game itself is 0.5 % of the cloud number, the LAN hop + codec ≈19 ms, the WAN leg ≈159 ms.
  Trap fixed on the way: all three floor runs shared one plan name, so `--aggregate` would have merged
  two *machines* (and windowed with headless) into a single row; `local_bench` now puts the host and
  the headless flag in the plan name, and the ladder table is built per-report.
- **Legacy fallback measured** (2026-12-01, `docs/reports/legacy_fallback/`): 200 ms injected at t=10 s
  for 15 s, thresholds calibrated to the link (200/170 ms). Switch X→Y at **t≈11.6 s**, e2e collapses
  **~250 → ~25 ms** while the RTT is still ~300 ms, recovery Y→X at **t≈28.8 s**, and **X runs at 0 fps**
  throughout the fallback. With the shipped 80/50 ms defaults on this ~100 ms-baseline link, Y switched
  to edge *before* the test started — so legacy runs must calibrate and record `mode_final`.
- **1080p60 works in exactly one configuration** (2026-12-01): `client_render` at 1920×1080 (medium,
  n=2) = **12.50 ms** (10.80–14.20), `z_fps` **60.0**, 60.01 tick/s, `z_render` 3.6 ms, state channel
  unchanged (~33–35 MB/run), window 1:1. That is **+1.45 ms over 720p60 and no frames lost**, while
  every pixel-streaming row at 1080p60 is invalid (All Edge 46–47 fps, All Cloud 4 fps). The stress-set
  conclusion is now precise: it is the **codec**, not the resolution, this testbed cannot afford.
- **Campaign v2 measured** (2026-12-01, `docs/reports/campaign_v2/`) — the official dataset: three
  machines, 100 ms injected, 720p60, **4 patterns × 5 repeats round-robin, 20/20 runs valid, 0 retries**
  (all in one session — the WS5 handshake work paid off):
  All Cloud **178.65 ms** · Offload A/B **156.80** (−12.2 %) · All Edge **19.70** (−89.0 %) ·
  **Client render 9.30 ms (−94.8 %)**; `e2e − n·rtt` 16.85 / 14.80 / — / 6.00 ms; spread 3.3 / 3.5 /
  21.3 / 36.6 % (the spread grows as the median shrinks). The 100 ms injection never touches the two
  edge-side rows. Against campaign v1 the shape is identical; the absolute edge numbers track the LAN
  hop of the day (v1's `rtt_zy` was 20–30 ms, v2's 3–13 ms), which is why every row records it.
  Figure: `comparison_campaign_v2.png`; manifest with commit/hosts/link probe: `manifest.json`.
- **Also fixed the leg count for preset client_render rows** (`common.compare._legs`,
  `common.graph._legs_of`): a `client_render` report has no `placement_tasks`, so its chain label is
  `—` and the preset rule said "0 legs" — which silently blanked `e2e − n·rtt` for the fastest row.
  A render-on-Z row now always counts exactly one hop (its `rtt_zy`).
- **Campaign v3 measured (batch A, 2026-12-03, `docs/reports/campaign_v3/`)** — the first dataset with
  **resource instrumentation** (WS5 G). Three machines, 100 ms injected, medium, 720p60 unless stated,
  5 s + 60 s, **6 cells × 5 repeats, 30/30 valid, 0 retries**, one session:
  All Cloud **185.80 ms** · Offload A/B **159.40** (−14.2 %) · All Edge **16.80** (−91.0 %) ·
  client_render 720p **8.00** (−95.7 %) · client_render 1080p **13.30** (−92.8 %) · heavy + client_render
  **13.20** (−92.9 %). 1080p60 and the heavy profile both run at **60.0 fps with no frame loss** — true
  only because the codec is gone. They are not free, though, and the new instrumentation says what they
  cost: 1080p adds **+3.7 ms of client work** (render 0.8 → 3.4, present 1.1 → 2.2), heavy adds
  **+2.4 ms** (render 0.8 → 1.7) and a 2.4× bigger state message. An earlier n=2 pairing put 1080p at
  +1.45 ms; at n=5 the honest figure is the component pair above, with the rest of the e2e difference
  being that run's LAN hop (spread 37–67 % on the edge-side rows *is* the hop moving).
- **Who pays, measured in cores of one process** (`cpu_avg` from `common/resources.py`; Task Manager
  divides by logical CPUs, so multiply by 100/`logical_cpus` for machine %: X 12, Y 16, Z 8):
  All Cloud `X 0.85 / Y 0.06 / Z 0.69` (1.60 cores total) · Offload `0.93 / 0.08 / 0.68` (1.69) ·
  All Edge `0.00 / 0.90 / 0.68` (1.58) · client_render 720p `0 / 0.06 / 0.19` (**0.25**) ·
  1080p `0 / 0.06 / 0.41` (0.47) · heavy `0 / 0.11 / 0.25` (0.36). Placement is a **CPU transfer**, not a
  saving: All Cloud → All Edge moves 169 ms of latency and 0.85 core from X to Y while Z barely moves
  (0.69 → 0.68, −1.4 %). Only removing the codec cuts the client (0.68 → 0.19, 3.6×) *and* is 23× faster;
  across all three tiers it is 0.25 cores against 1.60 (6.4×). In All Cloud the client burns nearly as
  much CPU as the cloud (0.69 vs 0.85 cores = 8.6 % vs 7.1 % of those two machines).
- **The client's frame cost, decomposed** (`decode` / `copy` / `present` / `render`, now separate columns):
  720p decode path `4.8 + 1.2 + 1.4` = **7.4 ms/frame**; 720p render path `0.8 + 1.1` = **1.9**;
  1080p render path `3.4 + 2.2` = **5.6**; 1080p software decode **12.1** (+ copy ~3). So the renderer is
  **3.9× cheaper than decode+copy+present at 720p and 2.7× at 1080p** — the client-side margin for a
  state-based design, and it is the *only* reason 1080p60 fits.
- **The crossover, stated with numbers instead of hand-waving**: client_render is cheaper **iff**
  `render_per_frame < decode + copy`. Render scales with entity count only weakly — fitted from the two
  profiles as **0.7 ms fixed + ~1.2 µs per entity** (medium ~71 objects → 0.8 ms, heavy ~810 → 1.7 ms),
  so the `heavy` profile's 10× entities bought +0.9 ms. Reaching decode+copy (6.0 ms at 720p) would need
  ~4–6 k entities, and `sim` (0.23 ms at 50 bots) would reach ~20–30 ms/frame first — **the entity knob
  cannot flip it**. Resolution does not flip it either: both sides are pixel-bound, so 720p → 1080p
  moves decode+copy 6.0 → ~15 ms and render 0.8 → 3.4 ms (ratio 3.9 → 2.7). What does flip it is
  **per-pixel work** (3D/lighting, not object count) or a **hardware codec** (QSV/NVDEC ≈1–2 ms decode
  instead of 4.6–12.1) — which is exactly the hardware cells still to run, and why the claim must be
  stated as conditional rather than "client rendering always wins".
- **Bandwidth scales along a different axis, and that is the architectural argument**: the state channel
  is **O(entities), not O(pixels)** — measured **8,958 B/message at 720p and 8,959 B at 1080p** (3,902 vs
  3,901 messages: byte-identical traffic) = **537 KB/s at 60 Hz**, while `heavy` costs **21,814 B/msg
  (1.31 MB/s)**, i.e. 10× entities → 2.4× bytes. The codec's *achieved* rate that session was
  **240 KB/s** for All Edge (4.0 KB/frame at 60 fps) and **414 KB/s** for All Cloud (6.9 KB/frame at
  60 fps), so at 720p the state stream is **~2.2× more bytes** than the edge codec; it only wins as
  resolution climbs, because its curve is flat while the codec's is proportional to pixels. Particles
  are excluded from the snapshot by
  design, so cosmetic effects cost the state channel **0 bytes** and the codec both encode time and bits.
  `frame_kb` (achieved, per tier) is now recorded in each report; before this only the *configured*
  bitrate reached it.
- **Four stale-cache bugs of one family, all found by reading the campaign back** (each fixed and tested):
  a long-lived Y diluted a 60 s run's CPU to 0.6 % (sampler re-based at start); an idle X reported the
  *previous* run's 94 % CPU and 6.7 ms encode plus its task rows (caches cleared, X now reports idle
  cost honestly); Z's `decode`/`copy`/`render`/`present` survived into a `client_render` run that never
  decoded (zeroed at `cmd: start`, and Y records them as absent when D is on the client); and
  `state["channels"]` was only cleared for chain runs, so an All Cloud row claimed the preceding
  client_render run's 21.8 kB/message. Rule that came out of it: **any per-run number must be proven
  cleared at run start**, not merely overwritten when data arrives.
- **Pause guard regression fixed**: `TestRunner._elapsed` keyed off a `self.paused` attribute that does
  not exist, so the pause fix raised on every start ack; it is now keyed off `phase` and a pause is
  bounded by `PAUSE_LIMIT_S` (300 s) so an unattended campaign cannot wedge. Z's "not reachable" error
  now names the fix (`FYP_TEST=1`).
- **W5 `client_render` shipped and measured** (2026-12-01): `placement: "client_render"` puts **D and E
  on End Z**, so no encoder exists in the path — Y ships `{"t":"state",…}` (~9 KB/tick) and Z restores
  the snapshot into its own `Game` and draws it. Model: only D/E may sit on Z and E-on-Z implies D-on-Z
  (`CLIENT_TIER`/`CLIENT_STAGES`); `resolve_chain` gives one state crossing, `stream_tier "Z"`, no pixel
  channel. Report carries `render_tier`/`stream_tier`/`encode_skipped`/`z_render` plus the state channel
  bytes; `compare` and the aggregate figure price `e2e − n·rtt` with the **Z↔Y** probe for those rows.
  Y drops X's pixels and tells X that A–E are not its own, so an older X still idles cleanly.
  **Result (matched, medium 720p60, same link, n=2, both valid): client_render 11.05 ms vs All Edge
  19.55 ms (−8.50 ms, −43 %), 60.0 tick/s, 0 backwards/0 timeouts, `z_render` 0.70 ms, state
  537 KB/s.** The fourth placement point (render on X / Y / Z) plus the state-vs-pixels trade-off
  (bandwidth + the client holds authoritative state). Archived: `docs/reports/client_render/`.
- **Render-load sweep measured (2026-12-04, `docs/reports/render_load/`)** — the experiment the resource
  work was building towards. A plan field `render_overdraw: N` draws the scene N times per frame **at the
  same positions**, so pixels, state and bitrate are unchanged (a test asserts ×4 is *byte-identical* to
  ×1) and only raster cost scales. 12 cells (N ∈ {2,4,8,16,32,64} × client_render / All Edge), 2 repeats,
  **24/24 valid**. Result: **the server saturates first, at about half the load.** All Edge leaves 60 fps
  between ×16 and ×32 (Y must render *and* encode in 16.7 ms; encode alone is 5–6 ms → **Y 18.6 ms/frame,
  56.2 fps** at ×32), while `client_render` still holds **60.0 fps at ×32** (Z 10.2 ms) and only fails at
  ×64 (Z 19.9 ms, 49.4 fps). So "streaming rescues a game that is too heavy for the client" is **false on
  this testbed** — a streaming server renders the same scene plus an encode, so a client-rendered pipeline
  always has ~one encoder's worth of headroom more. What survives is the narrow, correct claim: streaming
  moves the render off the client at the price of paying it again (plus encoding) on the server. Reversing
  it needs the hardware cell: NVENC/QSV take the codec off the CPU (~2 ms encode, ~1.5 ms decode) and the
  comparison becomes "client CPU render" vs "server render + bounded codec cost".
- **Overload degrades in two different shapes, which was not in the plan**: at ×64 both are past budget —
  All Edge goes to 34.7 fps with e2e **100 ms** (fewer frames exist, Z's capped queue stays short: **loses
  frames, keeps latency**), while `client_render` goes to 49.4 fps with e2e **2,889 ms** (every tick still
  ships a snapshot and Z consumes them in order: **keeps a frame rate, loses synchrony**). The video path
  caps its queue at 30 frames then drops to the next keyframe; the state path has **no backpressure** — a
  fix (drop state messages when the client is behind) is recorded as future work. `tools/render_load.py`
  prints the **implied capacity** `1000 / ms-per-frame`, which is how headroom above the 60 Hz tick is
  quoted: at ×1, Y's pipeline could sustain **≈145 fps** (2.4× margin).
- **Z's window could come back off-screen after a borderless resize** (operator report: "in the taskbar but
  not on screen"). Cause: the 1080p fix makes a stream as big as the desktop `NOFRAME`, and switching
  between `NOFRAME` and a normal window makes SDL/Windows re-create the window — it returns hidden, parked
  at −32000. `common/win.ensure_visible()` now restores first (a minimised window reports a bogus 160×28
  rect), re-reads the real geometry and re-centres only when the window would be unusable, once per size
  change (never per frame, so it cannot steal focus mid-run). Verified on a real window: −32000 → centred
  in the work area, minimised → restored. Geometry is pure (`common/display.visible_position`,
  `is_off_screen`) and unit-tested.
- **Batch B measured (2026-12-04, `docs/reports/campaign_v3_b/`)** — 18/18 runs valid, 0 retries, three
  answers the matrix was missing:
  - **Transients are filtered by placement, not by a fallback.** A 300 ms spike for 5 s at t=25 costs All Cloud
    **+93 ms of p90** (p50 77.35, p90 170.70, max 577) and All Edge / client_render **~+2 ms** (p90 23.95 /
    13.30) — the two edge-side patterns never cross the X↔Y leg, so there is nothing to lose. (These plans
    carry no baseline delay event, so their absolute e2e is the real link, not the 100 ms emulation: not
    comparable with campaign v3's 185.80.)
  - **Offload D/E** (A,B,C on X · D,E on Y) fills the last placement gap and prices a *pixel* crossing per tick:
    **56.50 ms at 17.1 tick/s** (≈1/RTT), CPU 1/34/29 — between All Cloud (60 tick/s) and All Edge (16.80 ms,
    60 tick/s).
  - **1080p30 holds 30.0 fps** in every repeat (e2e 35.30 ms, spread 3.0 %, Z decode 8.8–9.3 + present 2.5,
    Y render 3.5 + encode 10.5–10.7, CPU Y 1.04 / Z 0.67 cores), where 1080p60 does not. The honest 1080p
    statement is therefore **"the codec, not the resolution, is what this rig cannot afford at 60 Hz"**.
  - Caveat recorded in the archive: `ws5_spike_legacy` is **not** a fallback-switching measurement — Y at 95 %
    of a core and X at 1 % show the legacy logic had already switched to the edge before the run (its shipped
    80/50 ms thresholds are tighter than this link). Switching behaviour stays in `legacy_fallback/`.
- **The hardware codec was measured and it did not help** (2026-12-05, `docs/reports/hardware_codec/`) — the
  cell the render-load boundary pointed at, run and **falsified** for this implementation. Y on `h264_nvenc`
  (RTX 2070 SUPER, confirmed in the banner), Z on `h264_qsv`, same 3 overdraw cells × 2 repeats, 12/12 valid:
  NVENC made the server **slower** (×32: 18.61 → **19.79 ms/frame**, 56.2 → **46.8 fps**; ×16: +3.9 ms), and
  the encode stage itself barely moved (4.5–5.6 vs 4.8–6.4 ms) — the growth is the per-frame pygame→yuv420p
  conversion, the upload and the session bookkeeping competing with the renderer for the same core. Z on QSV
  decoded at **18 fps vs software's 60** (1.07 vs 0.68 cores) because PyAV downloads every frame to system
  memory. So the boundary **moved inward, not outward**: a CPU renderer feeding a host-memory encoder pays more
  in copies than it saves in transform. The software baseline of campaigns v2/v3 is therefore the right one for
  every number in the report, and the hardware argument needs a **zero-copy** pipeline (D3D11 texture → NV12 →
  NVENC, NVDEC → texture → present) — different architecture, recorded as future work rather than attempted.
  Also measured: `z_decode` under-reports a hardware decoder's true cost (it times only `decode()`, 5.4 ms,
  while the frame download lands outside the stage), which is why the archive quotes the *effect* (18 fps) and
  not the stage figure. Y was restored to libx264 afterwards.
