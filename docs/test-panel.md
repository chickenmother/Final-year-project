# Test Control Panel

Status: **WS2.1 implemented** (`1c20dce`), **WS2.2 implemented**
(`tools/test_panel.py`), **WS2.3 implemented** (X runtime `video`/`stats`/`stop`),
**WS3.1 implemented** (task router + All Cloud), **WS3.2 implemented**
(Offload A/B with the A+B/C split and the state upload) and **WS3.3 implemented**
(All Edge: X idle, L only).
This document is the protocol/report reference; the README has the short
version.

## Purpose

The panel turns a measurement into a **reproducible plan**: choose the test
mode/pattern, duration, warm-up and a timeline of delay/pause/mode/input events,
watch progress, pause or stop the run, and get a report with date/time, RTT,
injected delay, FPS and input→display latency.

## Roles

```
Tk panel (WS2.2) ──WebSocket──► Middle Y (TestRunner)
                                      │  timeline, samples, report
                                      ├──► Cloud X (start/pause/resume/stop; WS2.3: video/stats)
                                      └──► End Z test mode (input patterns, overlay, FPS/decode stats)
```

- **Y** owns the test state machine and writes the report. It already sits
  between Z and X, owns the `DelayLine` and has the dashboard socket.
- **Z** runs with `FYP_TEST=1`: it opens its normal pygame window, connects to
  Y, sends `hello`, and waits for test commands instead of showing the menu.
- **X** is started normally and listens for `video`/`stats`/`stop` from Y, so its
  encoder settings can change without a restart (WS2.3); the `FYP_X_*` values
  are only the startup defaults.

## Test plans

A plan is plain JSON. The full example lives in
`tools/plans/ws2_1_smoke.json`.

```json
{
  "name": "WS1.3-A1 delay sweep",
  "warmup_s": 5,
  "duration_s": 60,
  "seed": 12345,
  "workload": "light",
  "mode": "auto",
  "video_preset": "A1",
  "input_pattern": "strafe",
  "events": [
    {"at_s": 10, "kind": "delay",   "delay_ms": 100, "hold_s": 15},
    {"at_s": 25, "kind": "delay",   "delay_ms": 0},
    {"at_s": 35, "kind": "mode",    "mode": "edge",  "hold_s": 10},
    {"at_s": 50, "kind": "pause",   "hold_s": 5},
    {"at_s": 55, "kind": "pattern", "pattern": "shoot"}
  ]
}
```

| Field | Values | Meaning |
|---|---|---|
| `workload` | `light`, `medium`, `heavy` | game profile (bots/obstacles/bullets) |
| `mode` (legacy) | `auto`, `cloud`, `edge` | Y whole-pipeline: RTT auto-switch, force X, force Y |
| `placement` | `legacy`, `all_cloud`, `offload_ab`, `all_edge`, `client_render`, `custom` | WS3.1–WS3.3 task table; `client_render` (WS5) puts D+E on End Z (no encoder); `custom` (WS3.5) places each stage on its own |
| `placement_tasks` | `{"A":"X",…,"L":"X"}` | only with `placement: "custom"`: A–E plus L (L must stay on X) |
| `video_preset` | `current`, `A0`, `A1`, `A2`, `intra` | recorded in WS2.1; applied to X at runtime (WS2.3) |
| `x_video` | `{size, fps, bitrate, gop, intra_refresh}` | WS2.3: explicit Cloud X stream settings applied at start (`size` `1920x1080`/`1280x720`/`960x540`/`640x360` or `"960x540"`; `fps` 60/30/20/15 = stream rate) |
| `y_video` | same shape | WS2.3: same for Edge Y (Y rebuilds its own encoder; All Edge can now be 60 fps without restarting) |
| `input_pattern` | `idle`, `strafe`, `circle`, `figure8`, `shoot` | deterministic Z input |
| `warmup_s` | 0–60 | excluded from the measurement |
| `duration_s` | 0.1–600 | measurement window |
| `events[].at_s` | 0–`duration_s` | relative to the measurement start |

Event kinds:

- **delay** — sets the injected X↔Y RTT (`0–400 ms`). Holds until the next delay
  event or `hold_s`. Several delay events form a sequence (each window ends where the
  next one starts), but their **windows may not overlap**: a delay starting inside a
  previous window is rejected on Apply/Preview with a message naming both windows
  (`delay 200 ms at 120 s starts inside the window 50 → 150 s`). Leave `hold_s` empty
  for “until the next event or the end of the run”.
- **mode** — temporarily overrides Y’s RTT auto-switch; reverts to the plan’s
  `mode` after `hold_s`.
- **pause** — freezes the game/clock for `hold_s`; paused samples are excluded
  from summaries.
- **pattern** — changes the Z input pattern; persists until the next pattern.

## Safe / unattended runs

A measurement must not end early, and **Y enforces that for every test run**: the test-start
message carries a safe overlay (`player.max_hp=1000`, `player.obstacle_damage=0`,
`player.bot_damage=0`, `bot.bullet_damage=0`) which Z deep-merges onto its own config before the
match starts. Your `game_config.json` keeps its other tuning, and Z prints the effective values:

```
[13:30:49] test-safe config: hp=1000, obstacle_damage=0, bot_damage=0, bot_bullet_damage=0
```

- Set `FYP_TEST_SAFE=0` on Y when a run is *supposed* to end in a game over (e.g. testing the
  leaderboard submit path).
- `FYP_TEST=1` still runs the scripted inputs; the game window stays open.
- `tools/autoplay_z.ps1` remains useful for manual play with a fragile-free config, but tests no
  longer depend on it.
- With damage at zero, a test match never submits to L (no game over) — that is intentional.

## Protocol

The panel connects to Y’s dashboard WebSocket (port `8002`) and sends
`{"cmd":"hello"}` first so Y treats it as a panel (the legacy browser dashboard
keeps receiving the plain state push).

Panel → Y:

| Command | Payload | Effect |
|---|---|---|
| `test_start` | `{plan: {...}}` | validate + start a run |
| `test_pause` | — | pause clock/game/inputs |
| `test_resume` | — | resume |
| `test_stop` | — | stop, finalise report, return Z to ready |
| `set_plan` | `{plan: {...}}` | validate/preview without starting |
| `list_reports` | — | reply `{"t":"reports","reports":[...]}` |
| `get_report` | `{id}` | reply `{"t":"report","report":{...}}` |
| `x_video` | `{preset}` | WS2.3: `A0`/`A1`/`A2`/`intra` → forward `video` to X |
| `video` | `{target:"x"\|"y", size?, fps?}` | WS2.3 extension: explicit size/fps for one tier (Y rebuilds locally and answers `video_ok`; X answers through Y) |
| `x_stats` | `{on}` | WS2.3: subscribe/unsubscribe X encoder stats |
| `x_stop` | — | WS2.3: stop X stepping/streaming (process stays up) |
| `placement` | `{pattern}` or `{tasks:{...}}` | WS3.1: switch the router table; forwards the X-owned tasks to X (`client_render` rebuilds Y's chain — WS5) |
| `delay_ms` | number | legacy manual slider |

Y → Z (inside the normal data socket, on a control queue ahead of frames):

```json
{"t":"test","cmd":"start","workload":"light","seed":12345,
 "pattern":"strafe","plan":"WS1.3-A1 delay sweep"}
{"t":"test","cmd":"pause"}
{"t":"test","cmd":"resume"}
{"t":"test","cmd":"pattern","pattern":"shoot"}
{"t":"test","cmd":"stop"}
```

Y → X uses the existing `start`/`pause`/`resume`; the X↔Y `DelayLine` carries
the timeline delay events. WS2.3 adds the runtime control channel:

```json
{"t":"video","gop":120,"size":[960,540],"bitrate":4000000,"intra_refresh":false}
{"t":"stats","on":true}
{"t":"stop"}
{"t":"placement","tasks":{"A":"X","B":"X","C":"X","D":"X","E":"X","L":"X"}}
{"t":"state","tick":1234,"seq":77,"keys":"d ","s":{"tick":1234,"bots":[...], ...}}
{"t":"task","id":"L","op":"submit","entry":{"name":"player","score":420,...}}
{"t":"task","id":"L","op":"top","top":10}
```

The last one is WS3.2's Offload A/B channel: Y steps A+B and ships its post-A+B snapshot
(`game.snapshot()`, including the `contacts` queue), X restores it, runs C and streams. `in`
keeps its WS1 meaning (A+B+C on X).

X answers `{"t":"video_ok","encoder":"libx264","gop":120,"size":[960,540],
"bitrate":4000000,"intra_refresh":false}` (or `{"t":"error","command":"video",
"message":"..."}` while keeping the previous encoder), pushes
`{"t":"x_stats","fps":60.0,"encode_p50":5.0,"encode_p95":5.6,"keyframes_s":0.5,
"frame_kb":4.3,"frames":120}` at 1 Hz while `stats` is on, and replies
`{"t":"stopped"}`. Y copies `x_stats` into `state["x_stats"]`, `video_ok` into
`state["x_video"]`, and both into the report samples/environment.

The Y state (`state["test"]`) is pushed at 5 Hz:

```json
{"state":"running","name":"WS1.3-A1 delay sweep","warmup_s":5,"duration_s":60,
 "elapsed_s":12.3,"remaining_s":47.7,"progress":0.205,
 "mode":"X","mode_override":null,"pattern":"strafe","video_preset":"A1",
 "next_event":{"at_s":25,"kind":"delay","value":0,"label":"delay 0 ms"},
 "events":[...],"report_id":"20261119-173549","error":""}
```

### Z test mode

- Start with `FYP_TEST=1` (the launcher may be `run_z.cmd <Y_IP>`).
- The window opens normally and shows `TEST READY`, then `TEST RUNNING` /
  `TEST PAUSED` with the elapsed time.
- Manual ESC pause is disabled; the panel controls pause/stop.
- Input patterns are deterministic and can change mid-run.
- FPS/decode are sent with every input message so Y can record them.

## Reports

Y writes one **folder per run**, `logs/reports/<id>/`, holding the report and its graph:

```
logs/reports/20261126-154658/
    20261126-154658.json   the report (meta, events, samples, summary)
    20261126-154658.csv    the same samples as CSV
    20261126-154658.png    the run graph (e2e / RTT / delay, X/Y/Z fps, event markers)
```

Reports written before this layout (`logs/reports/<id>.json` + `.csv`) stay readable:
the listing, `common/report.load`, `tools/report_peek.py` and
`tools/compare_reports.py` accept both.

- **meta** — id, date/time, start/end, duration, plan, environment
  (thresholds, game config, Y version, video preset/runtime/applied, placement table/applied,
  per-task `task_stats`, Offload A/B `offload`, paused total).
- **events** — applied timeline events with elapsed/wall times (drawn as vertical
  markers on the graph).
- **samples** — 5 Hz: `t`, mode, RTT, injected delay, e2e, `e2e_raw`, Z↔Y RTT, X/Y/Z FPS,
  `x_encode`/`x_encode_p95`/`x_kf` (WS2.3), Z decode, tick/score/HP, paused flag.
  `e2e` is the **EMA** Z sends for the dashboard (`0.9·old + 0.1·new`, α at 120 Hz input);
  `e2e_raw` is the true latency of the last input's first frame. The comparison tool quotes
  `e2e_raw` when a report has it and records `e2e_source` (`raw`/`ema`) otherwise, because an
  EMA damps p90/p99 and smears every delay step (measured on a 100 ms run: p50 116.3 both ways,
  p99 121.1 EMA vs 127.3 raw).
  `rtt` is Y's own probe of the X↔Y round trip (one `{"t":"ping"}` every 200 ms,
  echoed by X with the same stamp, so it includes X's reply time). **Reports written
  before 2026-11-30 record `rtt 0.0`**: X answered `"pong"` to a `"pong"` request
  while Y sends `"ping"`, so nothing was ever measured and the RTT-based tier
  switch could not fire. Do not compare that column across the fix.
- **summary** — `n`, mean, p50, p90, p99, max for RTT, delay, e2e, e2e_raw, X/Y/Z FPS,
  X encode p50/p95, X keyframes/s, decode; paused samples excluded.

The graph is the same picture the panel draws live: `common/graph.scale()` produces
the geometry, `common/graph.png()` renders it with Pillow (no matplotlib), and the
panel's **Graph** frame paints the identical geometry on a Tk canvas. **Browse…**
opens the run folder in Explorer; **Save graph…** writes the current graph anywhere.

The raw per-frame logs remain in `logs/log_x.csv`, `logs/log_y.csv`,
`logs/log_z.csv`. Historical root logs are archived under `logs/raw/`.

## CLI (WS2.1)

```powershell
$env:FYP_TEST = "1"
.\run_z.cmd <Y_IP>

.\venv\Scripts\python.exe tools\test_cli.py `
    --y ws://<Y_IP>:8002 --plan tools\plans\ws2_1_smoke.json
```

`test_cli.py` prints the plan, progress and final summary, and fetches the
report after the run. Ctrl+C sends `test_stop`.

## WS2.2 — Tk panel

`tools/test_panel.py` (Tk 8.6, stdlib) is the desktop front end for the protocol
above; `tools/panel_model.py` is its headless half (plan building/validation,
timeline rows, progress/metrics formatting, dashboard payloads and message
parsing) and is covered by `tests/test_panel_model.py`.

```powershell
$env:FYP_TEST = "1"
.\run_z.cmd <Y_IP>

.\venv\Scripts\python.exe tools\test_panel.py `
    --y ws://<Y_IP>:8002 --plan tools\plans\ws2_1_smoke.json
```

The panel:

- edits the plan (name, warm-up/duration, seed, workload, mode, video preset,
  placement, input pattern) with Apply/Load/Save and the bundled plans in
  `tools/plans/`;
- edits timeline events (delay/mode/pattern/pause) and previews the timeline as
  ASCII bars, one row per event kind;
- sends `test_start` / `test_pause` / `test_resume` / `test_stop`, shows a
  progress bar, elapsed/remaining and the next event;
- shows live metrics from Y's state push (active tier, RTT both legs, injected
  delay, input→display as a smoothed value *and* the raw sample, X/Y/Z fps, X encode
  p50/p95, keyframes/s, frame KB, whether Z is attached, the window Z is actually
  displaying, placement table, per-task p50 for sim/render/encode, Z decode);
- lists reports from Y, opens one as JSON and exports its samples as CSV;
- launches End Z in test mode (`FYP_TEST=1`, `FYP_Y_IP` from the panel's Y
  address) and focuses the pygame window by its caption;
- links to `web/dashboard.html?ip=<Y_IP>` for remote monitoring.

Notes:

- The panel talks only to Y. It does not connect to X or Z itself.
- A websocket reader thread does the I/O and hands parsed messages to the Tk
  thread through a queue, so no Tk call happens off the main thread.
- The reader reconnects every 2 s while the panel is open; **Disconnect** stops
  it.
- `video_preset` applies at `test_start` and via **Apply video to X** (WS2.3);
  `placement` applies at `test_start` and via **Apply placement** (WS3.1).
- The **Z** row (WS5) sets the client's window policy without restarting it —
  `auto` (follows the stream, so Z never scales a frame), `fit` (clamps to Z's
  desktop) or `fixed` at the chosen size. It sends
  `{"cmd":"display","mode":…,"size":[…]}`; Z applies it on its next frame and
  reports the result back, which the *Z window* metric shows.

### Panel walkthrough (click by click)

**Before opening it**

1. Start **Cloud X** (`run_x.cmd`, lab PC) and **Middle Y** (`run_y.cmd <X_IP>`, this PC). Wait
   for `Y ready: … dashboard -> ws://<ip>:8002`.
2. Start **End Z** in test mode — `$env:FYP_TEST = "1"; .\run_z.cmd <Y_IP>` — or leave it to the
   panel's **Launch Z (test)** button. Without Z, `Start` fails with
   *"no End Z is connected"*.

**Open it**

3. `.\run_panel.cmd` (same PC) or `.\run_panel.cmd <Y_IP> [plan.json]`.
   Top-right should read `connected ws://<ip>:8002`; the status bar says
   *connected to Y (panel hello accepted)*. If it says `offline`, Y is not up / 8002 is blocked —
   the panel retries every 2 s (`Connect` / `Disconnect` force it).
   The window opens at 1200×900 (shrunk to the screen on a smaller display) and cannot go below
   1200×680 — that is the smallest size at which the *Task placement* grid keeps its labels.

**Choose the plan**

4. Pick a bundled plan from the **bundled:** dropdown (it loads as soon as you select), or
   **Load…** a JSON file, or type the fields yourself and press **Apply**.
   Fields: name, warm-up, duration, seed, workload, mode (legacy whole-pipeline), video preset,
   input pattern, placement (task table). The default is a blank 5+60 s light plan.
5. Timeline events: *at s* + *kind* (`delay`/`mode`/`pattern`/`pause`) + *value* + *hold s* →
   **Add**; select a row → **Remove**. The list shows each event's **hold** and its resulting
   **window** (`50 s` and `50 → 100 s`; `50 → end` when the hold is empty), so you can see how
   long a delay stays applied. The **Timeline** panel shows the resulting bars.
   `delay` = injected X↔Y ms, `mode` = temporary tier override, `pattern` = Z input,
   `pause` = freeze the clock (paused samples are excluded from the summary). Overlapping delay
   windows are rejected when you Apply or Preview.
6. **Preview** asks Y to validate the plan without starting; **Save as…** writes it under
   `tools/plans/`. Invalid values pop a *Plan error* dialog and appear in the status bar.

**Optional live controls (work before and during a run)**

7. **Apply video to X** — `A0`/`A1`/`A2`/`intra` rebuilds the X encoder (`current` = leave it).
   Intra-refresh needs Z started with `FYP_X_INTRA_REFRESH=1`. The **X**/**Y** rows under the
   preset apply an explicit *size* × *fps* to either tier (**Apply X** / **Apply Y**), which is
   how resolution and stream rate are varied without restarting a tier; the same values can be
   baked into a plan with `x_video`/`y_video`.
8. **Apply placement** — `legacy`/`all_cloud`/`offload_ab`/`all_edge`/`client_render`/`custom`. A non-legacy run pins
   streaming to the pattern's E tier (All Cloud and Offload on X, All Edge on Y); for `custom` it is
   E's own row. All Edge leaves X idle (L only) and makes the video preset inert. The *Task
   placement* rows are the selector: set `A`/`B`/`C`/`D`/`E` to `X` or `Y` directly (they grey out
   while a run is active) and the Placement combo switches itself to `custom` — the status bar says
   so, and no pull-down round-trip through `custom` is needed first.

**Run it**

9. **Start** → Y runs the warm-up, then the measurement. Watch the progress bar, elapsed,
   *next event*, the live metrics and the **Graph** frame (e2e / RTT / delay over time, and
   X/Y/Z fps) which redraws on every state push; **Pause** / **Resume** / **Terminate** act
   immediately (Terminate finalises the report). While a test is active the plan buttons
   (Apply/Load/Save/Preview/Remove/Launch Z) are disabled; the two Apply-* buttons stay usable.
10. At the end the status bar shows the report id and the **Reports** table refreshes. Y has
   written `logs/reports/<id>/` with the report, its CSV and the run's graph PNG.

**Reports and Z**

11. Select a report → the **Graph** switches to that run (fetched automatically), **Open JSON**
    opens the full report (with its own *Export CSV…* and *Browse folder…*), **Export CSV**
    chooses where to save. **Refresh** re-reads Y's list.
12. **Browse…** opens the run's folder in Explorer (`logs/reports/<id>/`), **Save graph…** writes
    the graph on screen to a PNG you pick. Deselecting the row returns the graph to the live run.
13. **Focus Z** brings the pygame window forward; **Browser dashboard** opens
    `web/dashboard.html?ip=<Y_IP>` for the live RTT/tier view in a browser.

**Reading the metrics**

| Metric | Meaning |
|---|---|
| active tier | X = cloud renders, Y = edge fallback |
| RTT X↔Y / Z↔Y | measured hops; `injected ms` is what the delay events add |
| input→display | Z's e2e for the last input (p50 in the report) |
| X fps / Y fps / Z fps | frames per second on each hop |
| X encode p50 / p95 | X's frame work (render+encode), p95 shows the spikes |
| X keyframes/s, frame KB | keyframe storms and the average frame size |
| X video | the encoder settings X confirmed |
| placement | the task table Y applied (`applied`/rejected) |
| chain (WS3.5) | full-width line: `N crossing(s) · stream <tier> · state <kB> · pixels <MB> · N stall(s)`; `-` for a preset, `⚠ …` for a build mismatch |
| sim / hit / render / encode p50 | per-task compute per tier (A+B, C, D, E) |
| offload | All Edge = —, Offload A/B = state upload KB/s |
| Z decode | Z's H.264 decode time |

**Common problems**

| Symptom | Fix |
|---|---|
| `offline` in the top right | Y not running or 8002 blocked; start Y, press Connect |
| *not connected to Y* when pressing Start | same as above — the panel only talks to Y |
| *no End Z is connected* | start Z with `FYP_TEST=1` (or **Launch Z (test)**) |
| Start stays greyed | a test is already active — Pause/Terminate first |
| Leaderboard says Y closed the link | Y is older than `bd9a1f5`; pull `dev` and restart |
| chain line shows `⚠ Cloud X (…) did not confirm chain support` | X is older than WS3.5 — pull `dev` on X and restart it, then re-apply the placement |
| Window looks cut off / a frame is missing | it will not shrink below 1200×680 (the size the placement grid needs); on a smaller screen scroll is not supported, so use a 1280-wide-or-better display |
| Graph is empty ("no samples yet") | nothing is running and no report is selected; press Start, or select a row in **Reports** (the panel fetches it) |
| Graph shows the live run but I want the saved one | click the report row; selecting nothing returns to the live view |
| Browse… says "folder not found here" | the panel and Y are on different machines — the report lives on Y's `logs/reports/` |

## WS2.3 — X runtime video/stats/stop

Implemented in `x_server.py` (+ `common/xstats.py` for the rolling numbers):

- `{"t":"video",...}`: rebuilds the H.264 encoder in a worker thread
  (`asyncio.to_thread`), drops queued frames and forces an IDR. A size change
  (A2) is safe mid-stream because End Z resets its decoder on that keyframe.
  A failed rebuild keeps the previous encoder and returns `error`.
- `{"t":"stats","on":true}`: `x_stats` once per second with `fps`,
  `encode_p50`, `encode_p95`, `keyframes_s`, `frame_kb`, `frames`. Snapshots
  younger than 0.5 s are skipped so a forced IDR right after a swap cannot
  read as 4 keyframes/s.
- `{"t":"stop"}`: stops stepping/streaming but keeps the process and the socket.

Y applies `plan.video_command()` at `test_start`, subscribes to stats, records
`environment.video_runtime`/`video_applied`, and samples `x_encode`,
`x_encode_p95` and `x_kf`. The panel shows X fps, encode p50/p95, keyframes/s,
frame KB and the confirmed preset.

For the explicit per-tier settings the same `test_start` applies `plan.x_video`
to X and `plan.y_video` to Y (Y rebuilds its own encoder and clears its Z
queues), records `environment.video_applied_y`, and keeps both tiers' effective
settings in `state["x_video"]`/`state["y_video"]` — the panel prints them on the
`video X / Y` line and prompts Z with the new stride.

Caveats:

- `intra` has no periodic IDR: End Z must already run with
  `FYP_X_INTRA_REFRESH=1`.
- The preset is applied at the start of a run; a mid-run switch is deliberate
  (panel button / `x_video`) and intended for WS1-style keyframe experiments.

## WS3.1 — task router + All Cloud

`common/placement.py` is the shared model; Y (`y_gateway.py`) is the router and
`x_server.py` accepts `{"t":"placement","tasks":{...}}`.

- Patterns: `legacy` (whole-pipeline), `all_cloud`, `offload_ab`, `all_edge`.
  A plan's `placement` field applies at `test_start`; the live command
  `{"cmd":"placement","pattern":"all_cloud"}` (or `{"tasks":{...}}`) switches it.
- Validation: `L` is pinned to X and a table that moves it is rejected; `U` is
  local to Z and cannot appear in a table; unknown tasks/tiers are rejected.
- X confirms with `placement_ok` (Y stores `state["x_placement"]` and
  `placement_applied: true`) or an `error`. X accepts C/D/E with all-or-neither
  of A/B, and the All Edge table (L only).
- Per-task metrics: Y times `sim` (A+B) and `hit` (C) plus its fallback
  `render`/`encode`, and merges X's `sim_p50`/`hit_p50`/`render_p50`/
  `encode_p50` plus the X↔Y and Z↔Y hops into `state["task_stats"]`, e.g.
```json
{"sim": {"Y": {"n": 120, "p50": 0.06, "p95": 0.08}, "X": {"n": 121, "p50": 0.02}},
 "hit": {"Y": {"n": 120, "p50": 0.01}, "X": {"n": 121, "p50": 0.01}},
 "render": {"X": {"n": 121, "p50": 0.6}},
 "encode": {"X": {"n": 121, "p50": 5.65}},
 "net": {"X": {"n": 1, "p50": 1.98}, "Z": {"n": 1, "p50": 1.9}}}
```

`x_stats.encode_p50` stays "render + encode" (the WS1/WS2 log column) for
comparability; `render_p50`, `sim_p50` and `hit_p50` are the splits.

When `mode: auto`, a non-legacy placement pins rendering to the pattern's D tier
(`render_tier()`), so the RTT fallback cannot move D to Y mid-run and turn an
All Cloud capture into a Y-rendered one.

The report records `environment.placement`, `placement_table`,
`placement_applied`, `task_stats` and (Offload A/B) `offload`, so All Cloud can
be compared with the later patterns.

## WS3.2 — Offload A/B

`Game.step()` is split into `step_ab()` and `step_c()`; `step()` still calls both,
and `tests/test_game_core.py` proves the split is behaviourally identical (600
ticks of medium workload, plus a remote-C tick-for-tick comparison).

- Y steps A+B every tick, ships the post-A+B snapshot as
  `{"t":"state","tick","seq","keys","s"}`, then applies C to its own copy so the
  fallback stays valid. Pending damage found during A/B travels in `s["contacts"]`.
- X restores the snapshot (`restore(state, effects=False)` keeps X's own
  particles), runs C, then renders/encodes D/E as usual.
- `state["offload"]` = `{"n", "bytes", "kb_s", "total"}`; the report stores it in
  `environment.offload`. Medium workload costs ~9 KB per tick (~530 KB/s at
  60 Hz) — that upload is the price of keeping A/B at the edge.
- C runs on **both** tiers (X applies it from the upload, Y applies it locally to
  stay authoritative); the duplication is deliberate and needed for the
  pre-placed fallback copy.

## WS3.3 — All Edge

`placement: all_edge` puts A–E on Y and leaves only **L** on X.

- Y sends the All Edge table; X replies `placement_ok` with `{L: X}`, clears its
  queues, stops streaming and stays idle (`edge_mode`) — a later `start` does
  not wake it.
- Y sends neither `start` nor `in` to X, so there is no frame traffic and no
  state upload (`environment.offload` stays zero).
- Rendering is pinned to Y by `render_tier()`, so Y's fallback encoder streams
  to Z. `FYP_Y_STREAM_EVERY=1` gives 60 fps (default 2 gives 30).
- Y owns the `game_over` event in this pattern and broadcasts it to Z.
- The plan's `video_preset` is inert here: WS2.3's runtime `video` command only
  controls X, and X is idle. Y's encoder is fixed by `FYP_Y_*` at startup.

## WS3.4 — L (SQLite on X) and U (leaderboard view on Z)

- `common/leaderboard.py` is the store: one SQLite table
  (`logs/leaderboard.db` on X), ordered by `score DESC, created ASC`, limit
  1–50, defaults for a missing name, and validation of score/deaths.
- X opens it at startup and handles `{"t":"task","id":"L","op":"submit"|"top"}`
  → `{"t":"task_result","id":"L","ok":true,"entry_id","rank","rows"}` (or
  `ok:false` + `error`).
- Y submits on game over (both the X-driven and the All Edge paths), with
  `source` = `manual`/`test` and the run's `placement`.
- Z asks with `{"t":"leaderboard_get","top":n}` on the data socket; Y forwards
  the `top` task and relays `{"t":"leaderboard","rows":[…],"count":n}`. If X is
  not linked, Y answers immediately with an error row set instead of hanging.
- U (`ui/leaderboard.py`) draws the ranked table and returns on
  `Esc`/`Enter`/click; the menu entry and the `L` key open it.
- Version check: Z sends `{"t":"version"}` before the fetch; Y answers
  `{"t":"version","y":"ws3.4","leaderboard":true,…}`. An older Y that does not
  answer (or closes the socket on the unknown message) is reported as
  *“Middle Y is an older build — restart it”* instead of a bare timeout.
- Guards: Y answers a leaderboard request that X ignores within 2.5 s
  (*“L did not answer…”*) and ignores unknown control messages instead of
  dropping the Z link.

## WS3.5 — free task placement (custom chains)

The presets are three points on one axis; `placement: "custom"` places **each**
stage (A simulation, B bot AI, C hit registration, D render, E encode)
independently, so all 32 assignments are expressible. L stays pinned to X and U
is local to Z by rule, so no table can move them.

- **Panel**: the *Task placement* frame under *Plan* has one row per stage plus
  a disabled `L` row (pinned) and a live cost label, e.g.
  `1 crossing(s) · state · stream from Y` or
  `1 crossing(s) · pixels · stream from Y · pixels channel (D≠E)`.
  The rows **are** the selector: `A`–`E` are pickable whenever the plan can be
  edited (they grey out during a run), picking a preset fills them, and editing
  any row switches the Placement combo to `custom` (the status bar says so).
  **Apply** stores the table on the plan, **Save** writes
  `placement_tasks`, and **Apply placement** pushes the table to Y's router.
- **Router**: Y sends `{"t":"placement","tasks":{…},"custom":true}`; X accepts
  any validated table and confirms `placement_ok` with `"custom":true` and its build
  (`"x":"ws3.5"`). A custom run pins `mode` to the chain's **stream tier** (E), not
  to D, and `on_game_start` re-applies that pin. If X confirms the table but not
  the chain (an older build), Y prints
  `WARNING: Cloud X (<build>) did not confirm chain support` and the live
  `chain (WS3.5)` line shows `⚠ …` — mixed builds are the first thing to check
  when a chain "runs" but looks like a single tier.
- **Execution**: a tick starts at A's tier. Each tier runs the longest local run
  of stages and forwards at a crossing: `{"t":"stage","stage":"C","tick":n,
  "seq":k,"keys":"d","s":{snapshot}}`. The tier that finishes the chain (E)
  streams; when E is on X it also sends `{"t":"final",…}` so Y's mirror copy
  stays current (counted as the `mirror` channel).
- **Pixels channel**: when D and E are on different tiers the crossing carries
  rendered pixels instead of the JSON state — one binary message,
  `b"p" | tick | seq | head_len | head{fmt,size,s} | pixels`. JPEG at the
  renderer's quality is the default (~88 KB/frame at 1280x720);
  `FYP_PIXELS_RAW=1` sends RGBA instead (~2.8 MB/frame) for the stall case.
- **Encoder-tick fix**: the sender declares its stride with
  `{"t":"stride","src":"x"|"y","n":0}`; `0` means "irregular", and Z then never
  treats a tick gap as a lost frame — no IDR storm, no freeze loop.
- **Report**: `environment.crossings`, `stream_tier`, `pixels_format`,
  `channels` (Y) and `channels_x` (X) with state/pixel message counts and bytes,
  `mirror`, `stalls`/`stall_ticks`, `encode_fps`, `stage_p50`/`stage_p50_x`.
  All of these keys exist on **every** report: a preset run records `crossings: 0`,
  `stalls: 0` and empty channels (`common/pipeline.report_fields`), so the
  comparison tooling reads one shape for presets and chains alike.
- **Plans**: `tools/plans/ws3_5_*.json` — `pipeline_on_y`, `split_ab`,
  `pixels`, `pixels_30s`, `pixels_raw`, `all_on_y` and `smoke_*` for the presets.
  `tools/report_peek.py <report.json>` prints the chain fields of one report.

## Environment

| Variable | Tier | Meaning |
|---|---|---|
| `FYP_TEST=1` | Z | unattended test mode; no menu; waits for Y commands |
| `FYP_GAME_CONFIG` | Z | alternate game config (the immortal test config) |
| `FYP_X_GOP`, `FYP_X_SIZE`, `FYP_X_BITRATE` | X | encoder defaults at startup (WS2.3 can change them at runtime) |
| `FYP_X_INTRA_REFRESH=1` | X and Z | intra-refresh; must match on both |
| `FYP_X_STREAM_EVERY`, `FYP_Y_STREAM_EVERY` | sender and Z | frame stride; must match |
| `FYP_HIGH_MS`, `FYP_LOW_MS`, `FYP_BAD_COUNT`, `FYP_RECOVER_S` | Y | RTT mode-switch thresholds |
| `FYP_Z_INPUT_HZ` | Z | input sample rate (default 120) |
| `FYP_PLAYER` | Y | name stored in the leaderboard entry (default `player`) |
| `FYP_TEST_SAFE=0` | Y | disable the safe test overlay (HP/damage), so a run can end in a game over |
| `FYP_PIXELS_RAW=1` | the tier that renders | send raw RGBA (not JPEG) over a D→E split (WS3.5); ~2.8 MB/frame at 1280x720 |

Test runs overlay a safe player (`max_hp=1000`, zero obstacle/bot/contact **and bullet** damage) on
Z's own config, so the match cannot end before `duration_s`. `tools/autoplay_z.ps1` still generates
an immortal config in `%TEMP%\fyp_ws1\game_config.json` for manual play.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `test_start` replies “no End Z is connected” | Z not in test mode / not connected | start Z with `FYP_TEST=1`; check Y’s “Z connected” |
| Test pauses immediately / no frames | duplicate Y or Z processes sharing ports | kill all but one Y and one Z; check `Get-NetTCPConnection -LocalPort 8000,8002` |
| Report has no X encode | X not linked, or `stats` never subscribed | WS2.3: the panel subscribes on start; check `x_stats` in Y's state and `X stats: on` in X's log |
| `x_video` replies “Cloud X is not linked” | Y has no X connection (mode Y) | start/reconnect X; presets then apply without restarting X |
| `video_ok` never arrives | encoder rebuild failed | check X's log for `video: encoder rebuild failed`; the previous encoder keeps streaming |
| Placement shows `applied: false` | X rejected the table | check the error line; L must stay on X, and only one tier may own all of A/B/C/D/E unless it is a custom chain |
| `offload` shows `-` | the run is not using Offload A/B | set `placement: offload_ab`; All Cloud has no state upload |
| Leaderboard says “Middle Y closed the link” / “older build” | Z has the ws3.4 code but Y is old | pull `dev` and restart Y (and X); `main` does not have WS3.x yet |
| Leaderboard says “L did not answer within 2.5 s” | X is old or unreachable | pull `dev` and restart X; check the X link in the panel |
| Leaderboard rows are empty after a game | X rejected/never stored the score (old X) | restart X from `dev`; replay the match to submit |
| `task_stats` empty | no X link, or the run has not started | start a plan with X linked; `sim` comes from Y's tick loop |
| Active tier flips to Y during a placement run | a placement run now pins rendering to its D tier | if it still flips, check `mode` is `auto` and the placement table is non-legacy |
| Pause does not resume | `pause` event with `hold_s`, or panel still paused | resume from the panel; verify `state["test"]["state"]` |
| Delay does not appear | event at/after `duration_s`, or next delay event resets it | check `events` and `state["delay_ms"]` |
| Z freezes after an intra-refresh gap | Z env missing `FYP_X_INTRA_REFRESH=1` | start X and Z with the same value |
| Report `duration_s` > plan duration | wall time includes warm-up + pauses | compare `plan.duration_s` and sample `t` |

## Files

- `common/testplan.py` — plan/event validation, presets, timeline, summary math.
- `common/report.py` — per-run report folders (JSON/CSV), history, safe load.
- `common/graph.py` — run graphs: `scale()` geometry + Pillow `png()` (no matplotlib).
- `common/xstats.py` — WS2.3 rolling encoder stats (fps, encode p50/p95, keyframes/s).
- `common/placement.py` — WS3.1 task table, patterns, per-task timings; WS3.5 `Chain`,
  `resolve_chain`, `describe_chain`.
- `common/pipeline.py` — WS3.5 chain routing (`local_run`, `plan_tick`), channel counters and the
  `stage`/`final`/`stride`/`pixels` wire format.
- `common/leaderboard.py` — WS3.4 L: SQLite score store (on X).
- `ui/leaderboard.py` — WS3.4 U: ranked score screen (on Z).
- `game/simulation.py` — WS3.2 `step_ab()` / `step_c()` split (`step()` = both); WS3.5
  `step_a()` + `step_b()` (`step_ab()` = both).
- `x_server.py` — game engine, H.264 renderer and the WS2.3 `video`/`stats`/`stop`
  handlers plus the WS3.1 `placement` acknowledgement.
- `y_gateway.py` — `TestRunner`, dashboard commands, delay/mode timeline,
  Z control queue, X/Y FPS windows, report finalisation, X preset/placement
  forwarding and the task router.
- `z_client.py` — `FYP_TEST=1`, test commands, input patterns, overlay, stats.
- `tools/test_cli.py` — WS2.1 driver.
- `tools/test_panel.py` — WS2.2 Tk panel (Tk + websocket shell).
- `tools/panel_model.py` — WS2.2 headless plan/progress/protocol logic.
- `tools/plans/ws2_1_smoke.json` — example plan.
- `tests/test_testplan.py`, `tests/test_report.py` — unit tests.
- `tests/test_graph.py` — geometry + PNG rendering (no display needed).
- `tests/test_panel_model.py`, `tests/test_panel_smoke.py` — WS2.2 tests.
- `tests/test_xstats.py` — WS2.3 encoder-stats tests.
- `tests/test_placement.py` — WS3.1 placement model tests + WS3.5 chain tests.
- `tests/test_pipeline.py` — WS3.5 routing, all-32-assignment property test and wire format.
- `tests/test_leaderboard.py` — WS3.4 L store tests.


