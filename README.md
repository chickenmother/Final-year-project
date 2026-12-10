# 3-Tier Vertical Cloud Gaming Latency Simulator

**Mitigating the main drawback of cloud gaming — latency — with edge computing**

| | |
|---|---|
| **Author** | Andrew Sung |
| **Supervisor** | Noriko Matsumoto |
| **Institution** | Kyushu Sangyo University, Department of Information Science |
| **Programme** | Final Year Project |
| **Academic Year** | 2025/2026 |
| **Status** | Working prototype — Python 3.13.9 on Windows; WS1–WS4.2 shipped (game core, runner/CLI, Tk panel, X runtime video, All Cloud / Offload A/B / All Edge, L+U leaderboard, comparison tooling, campaign runner); **WS5 measured, with resource instrumentation** — campaign v3 (30/30 valid: All Cloud 185.80 · Offload A/B 159.40 · All Edge 16.80 · **Client render 8.00 ms**, 1080p 13.30, heavy 13.20) plus batch B (18/18: spikes, Offload D/E 56.50 ms @ 17.1 tick/s, 1080p30 at 30.0 fps), local floor 0.84 ms, legacy-fallback figure, per-tier CPU/RSS answering *who pays*, and a render-load sweep that locates the boundary (server saturates at ×16–×32, client at ×64); remaining: the hardware-codec cell and the final report |

A final year project modelling a **3-tier vertical cloud gaming architecture** — **End Node (Z) → Middle Edge Gateway (Y) → Cloud Server (X)** — under simulated network latency degradation.

Cloud gaming's main weakness is latency: every frame is rendered far away and must travel to the player, so a degraded cloud link directly hurts responsiveness. This simulator shows how an intermediate **edge** tier mitigates that. While the path to the cloud is healthy, Cloud X runs the game and streams high-quality frames. When the measured round-trip time degrades, Middle Y — which keeps a deterministic copy of the game running at all times — takes over rendering locally at lower quality, cutting the player out of the slow cloud leg. The active tier, the measured RTT, the cloud lag and the end-to-end input→display latency are observable live in a browser dashboard, and the test control panel can run scripted measurement plans.

---

## Architecture

### Baseline (implemented)

```
End Node (Z)  ──►  Middle Edge Gateway (Y)  ──►  Cloud Server (X)
 input sampler       decision proxy /             heavy game-state +
 + latency monitor   local fallback renderer      execution engine
        ◄────────────────  video frames  ────────────────
```

| Tier | Process | Endpoint | Role |
|------|---------|----------|------|
| **Cloud X** | `x_server.py` | `ws://X_IP:8001` | **Baseline:** A–E game engine, 1280×720 H.264 render/stream (JPEG fallback). Planned: pinned L; in Offload/All Edge it may run only C–E or L |
| **Middle Y** | `y_gateway.py` | `ws://Y_IP:8000` (to Z)<br>`ws://Y_IP:8002` (dashboard/test) | **Baseline:** decision proxy, sequencer, full A–E fallback, RTT/dashboard/test runner. Planned: task router/placement table + local A/B copies |
| **End Z** | `z_client.py` | connects to `ws://Y_IP:8000` | **Baseline:** input sampler (120 Hz), latency monitor, display. U (menu/overlay/leaderboard) is local to Z; leaderboard view planned |

Input travels **up** the chain (Z → Y → X) and video travels **down** (X → Y → Z). This is the **whole-pipeline baseline**. The task-level patterns below move individual tasks (A–E) between X and Y, while **U stays on Z** and **L is pinned to X**. Z contains no game logic and no image assets — it only samples input and blits frames. X and Y run the same deterministic runtime core (`game/simulation.py`), which is what makes the fallback seamless. `common/game.py` is the legacy deterministic game kept only as the `selftest.py` cross-tier oracle.

#### Message flow

1. **Input up** — every tick, Z sends JSON `{"keys": "...", "n": <seq>, "e2e": <ms>, "fps": ..., "decode": ...}` to Y.
2. **Sequencing** — Y advances its own copy of the game, then forwards `{"t":"in","tick":<n>,"keys":"...","seq":<n>}` to X. X only steps when `tick == game.tick + 1`; a larger jump triggers `need_snap` and a full state resync.
3. **Frames down** — every frame starts with a source byte: `X`/`Y` = JPEG (`source + struct.pack("!II", tick, seq) + JPEG bytes`), `x`/`y` = H.264 (`source + keyframe byte + struct.pack("!II", tick, seq) + H.264 bytes`). Z advertises support with `{"t":"hello","h264":true}`; Y relays the combined capability to X as `{"t":"caps","h264":…}`, so X uses H.264 only when every connected Z can decode it. On an H.264 tick gap Z waits for a keyframe and sends `want_idr`, which Y relays as `{"t":"need_idr"}` so X emits an IDR.
4. **Telemetry** — Y pings X and pushes dashboard state every 0.2 s. Z measures the **Z↔Y** hop itself: every 6th input (`FYP_Z_PING_EVERY`) carries `{"pts": <clock>}`, Y echoes it, and Z reports both its end-to-end latency and `rzy` in the next input so the dashboard can show both legs separately.
5. **Test control** — a panel connects to Y on 8002, sends `{"cmd":"hello"}`, then `test_start`/`test_pause`/`test_resume`/`test_stop` with a JSON plan. Y runs the timeline, drives Z/X, applies the X↔Y `DelayLine` and writes a report. See [docs/test-panel.md](docs/test-panel.md).

#### Middle Y — decision proxy + local fallback

- **Data path (`tick_loop`)** — while a game is active, Y advances its own game every tick, forwards the input to X and renders a lower-quality fallback while in `EDGE Y`.
- **Monitoring path (`ping_loop`)** — pings X every 0.2 s, smooths the RTT and switches modes with `HIGH_MS`/`LOW_MS`/`BAD_COUNT`/`RECOVER_S`.
- **Delay injection** — the `DelayLine` pair holds every X-facing message by `RTT/2` in each direction. The dashboard slider and the test timeline both use it.
- **Real link loss** — if X disappears, Y switches to `EDGE Y` immediately, re-dials every 2 s and resumes with an IDR when the cloud link returns.

### Task model (A–U)

The archived plan defines these semantic tasks; the count is not fixed — split only if profiling shows a hotspot.

| ID | Task | State | Default placement | Current code |
|----|------|-------|-------------------|--------------|
| **A** | World simulation: movement, spawning, physics, HP, score | Stateful | X (movable) | `game/simulation.py` (waves/HP/score; pathfinding is B) |
| **B** | AI / pathfinding / bot decisions | Needs A state | X (movable candidate) | Simple bot movement/fire in `game/simulation.py`; no pathfinding |
| **C** | Hit registration: bullets vs bots/player/obstacles | Entity state | X (movable) | `game/hitreg.py` |
| **D** | Rendering: world, HP bars, particles | Stateful visual | X (movable) | `game/render.py` |
| **E** | Video encoding: JPEG/H.264 | Stateless per frame | X (movable) | `common/video.py` |
| **L** | Leaderboard / results store | Persistent SQLite | **X pinned** | `common/leaderboard.py` (SQLite on X; `task`/`task_result`) |
| **U** | UI / menu / leaderboard display | Local | **Z (not offloaded)** | `ui/menu.py`, `ui/overlay.py`, `ui/config_menu.py`, `ui/leaderboard.py` |

Dependency graph:

```
Input -> A simulation -> B AI -> C hit registration -> A (HP/score)
                         -> D render -> E encode -> Z
Game over -> L submit/top -> U display
```

Rules:

- **L is pinned to X** — a placement message that tries to move it is rejected and logged.
- **U is local to Z** and never appears in the router table.
- **F–K and M–T are reserved** for future task splits; the semantic task count is not fixed.

### Placement patterns

The whole-pipeline baseline stays available as the comparison mode (`placement: legacy`). The task-level patterns move individual tasks (A–E) between X and Y; Y holds the placement table and pre-placed copies, so no live code migration is needed.

| Pattern | X responsibilities | Y responsibilities | Z | Status |
|---|---|---|---|---|
| **All Cloud** | A B C D E L | task router/relay | U | **Implemented (WS3.1)** |
| **Offload A/B** | C D E L | A B + router | U | **Implemented (WS3.2)** |
| **All Edge** | L | A B C D E + router | U | **Implemented (WS3.3)** |
| **Pinned L** | L (pinned) + the A–E pattern | router | U | Rule across patterns |
| **Custom (WS3.5)** | any subset of A–E | any subset + router | U | **Implemented (WS3.5)** |
| **Client render (WS5)** | L | A B C + router | **D E** + U | **Implemented (WS5)** |
| **Legacy whole-pipeline** | A–E when healthy; idle in edge | A–E in `EDGE Y` | U | Implemented |

Router / protocol (WS3.1/WS3.2 implemented):

- Y holds the placement table (`{"A":"X", ...}`) in `state["placement"]`; the plan's `placement` field or the live `{"cmd":"placement","pattern":...}` switches it.
- Y forwards the whole table via `{"t":"placement","tasks":{...}}`; X replies `placement_ok` (with the tasks it owns) or an `error`. **L is rejected from any placement that tries to move it; U never appears in the table.**
- **All Cloud**: X steps A+B and C itself. **Offload A/B**: Y steps A+B, ships its post-A+B state each tick (`{"t":"state",...}`, ~9 KB at medium workload) and X restores it and runs only C–E. **All Edge**: Y runs A–E and renders to Z; X keeps only L, is told to stay idle and receives neither start nor input.
- Per-task timings (`sim` = A+B, `hit` = C, `render` = D, `encode` = E, `net` = hop) are collected on both tiers and merged into `state["task_stats"]` and the report; Offload A/B also records the upload rate/total in `environment.offload`.
- **L** (leaderboard store) stays on X even in All Edge: Y submits `{"t":"task","id":"L","op":"submit",…}` when a match ends and X answers `task_result`; Z asks for the top rows with `{"t":"leaderboard_get","top":n}` and receives `{"t":"leaderboard","rows":[…]}`.
- **Custom (WS3.5)**: each stage is placed on its own (`placement: "custom"` + `placement_tasks`); Y starts the tick at A's tier and both tiers forward at every tier change — JSON state, or pixels when D and E are split (`{"t":"stage"}`, `{"t":"final"}`, binary `p` frames). See the WS3.5 section below for the crossings, the pixel channel and the report fields.
- **Client render (WS5)**: `placement: "client_render"` puts **D and E on Z** — Y steps A/B/C and ships the snapshot over a **state channel** (`{"t":"state","tick","seq","size","s"}`), and Z restores it into its own `Game` and draws it. **No encoder runs anywhere** (E is the local present step), so the comparison point is *state over the wire* instead of *pixels over the wire*: ~7–8 KB per tick of JSON against a 30–110 KB H.264 frame. Y drops X's pixels and tells X that A–E are not its own, so X idles with only L. The report records `render_tier: "Z"`, `stream_tier: "Z"`, `encode_skipped: true`, the state-channel bytes and Z's `z_render` per tick, and the comparison tool prices `e2e − n·rtt` with the **Z↔Y** probe (the only leg such a run pays).

### Pattern axes

| Axis | Values | Current |
|---|---|---|
| **Placement pattern** | All Cloud / Offload A/B / All Edge / Client render / custom (+ legacy) | WS3.1 All Cloud; WS3.2/WS3.3 the rest; WS3.5 any A–E split; WS5 D+E on Z |
| **Legacy mode** | `auto` / `cloud` / `edge` | Implemented (whole-pipeline fallback) |
| **Video preset** | A0 / A1 / A2 / intra / current | Recorded + applied at runtime (WS2.3) |
| Workload | light / medium / heavy | Implemented |
| Input pattern | idle / strafe / circle / figure8 / shoot | WS2.1 |
| Delay timeline | delay / mode / pause | WS2.1 |

The test plan has `mode` (legacy whole-pipeline), `video_preset` (video) and `placement` (task table). Placement and legacy `mode` are independent: `mode` decides which tier renders, `placement` decides which tasks run where. The test panel's placement selector is the task pattern, not A0/A1/A2.

### Implementation status

- **Implemented:** whole-pipeline baseline; A–E game core (split into A / B / C for placement); U menu/overlay/config/leaderboard; H.264/JPEG; Y fallback; test runner/reports; Z test mode; WS2.2 Tk control panel; WS2.3 X runtime `video`/`stats`/`stop`; WS3.1 All Cloud; WS3.2 Offload A/B; WS3.3 All Edge; WS3.4 L (SQLite on X) + U leaderboard view; WS3.4.1 safe test overlay; WS3.5 free placement (chain executor + pixels channel).
- **Partial:** B (no pathfinding); F–K/M–T task splits are reserved.
- **Planned:** the formal WS4.2 cross-pattern report over the real WAN link (WS4.3 docs/archive ongoing).



---

## Directory Structure

```
FYP/
├── README.md                    # this file
├── requirements.txt             # pinned packages (identical on all 3 machines)
├── .gitignore                   # venv, caches, logs, secrets, IDE files
├── run_local.cmd                # single-PC demo: X, Y and Z on 127.0.0.1
├── run_local_gpu.cmd            # live windowed local GPU bench on Z/X/Y (+ --push)
├── run_panel.cmd                # WS2.2 test control panel (Y_IP [plan.json])
├── compare.cmd                  # WS4.2 report comparison (any cwd; see WS4.2)
├── run_x.cmd / run_y.cmd / run_z.cmd
├── run_z_test.cmd               # Client Z unattended test launcher (FYP_TEST=1, gpu/cpu)
├── selftest.py                  # determinism / resync check (run on X and Y)
├── game_config.json             # editable gameplay tuning
├── x_server.py                  # Cloud X — entry point and Cloud_X compatibility facade
├── Cloud_X/                     # modular Cloud X server package
│   ├── state.py                 # ServerContext, SessionState, X_BUILD, send-wait/CSV/resource helpers
│   ├── video.py                 # H.264 encoder rebuild (apply_video), frame/pixel packet emission
│   ├── chain.py                 # WS3.5 custom stage-chain execution
│   └── handlers.py              # 1 Hz x_stats payload, placement/leaderboard dispatch, WebSocket handler
├── y_gateway.py                 # Middle Y — entry point and Edge_Y compatibility facade
├── Edge_Y/                      # modular Edge Y gateway package
│   ├── state.py                 # GatewayContext container, constants, window/offload helpers
│   ├── transport.py             # DelayLine links and X/Y/Z control/frame transport
│   ├── stream.py                # mode failover/recovery, H.264/JPEG fallback, Y video rebuild
│   ├── chain.py                 # WS3.5 custom stage-chain execution
│   ├── runner.py                # TestRunner plan clock, timeline events, samples and reports
│   └── handlers.py              # WebSocket handlers (X/Z/dashboard) and tick/ping loops
├── z_client.py                  # End Z — entry point and Client_Z compatibility facade
├── Client_Z/                    # modular End Node Z package
│   ├── state.py                 # ClientContext, PainterState, KEYMAP, display-policy/latency helpers
│   ├── display.py               # window policy sizing, HUD/FPS overlay paint, events, idle view
│   ├── decoder.py               # H.264/JPEG frame decoding and client_render state presentation
│   └── session.py               # WebSocket loops, input sampler, leaderboard fetch, mode runners
├── AGENTS.md                    # agent workflow, machine table, no-push/pull
├── sync.txt                     # live cross-tier handoff log (root)
├── common/
│   ├── config.py                # env-overridable addresses, ports, codecs, thresholds
│   ├── game.py                  # legacy deterministic core (selftest oracle only)
│   ├── leaderboard.py           # WS3.4 L: SQLite score store (lives on X)
│   ├── compare/                 # WS4.2 report comparison package (validity, metrics, render)
│   ├── net.py                   # LAN address helper for startup banners
│   ├── placement.py             # WS3.1 task table, patterns, per-task timings, WS3.5 chain model
│   ├── pipeline/                # WS3.5 chain execution model package (chain, stats, wire)
│   ├── report.py                # test report JSON/CSV + history
│   ├── testplan/                # plan/event validation & summary package (video, stats, model)
│   ├── video.py                 # PyAV H.264 encoder/decoder
│   ├── xstats.py                # WS2.3 rolling X encoder stats (fps/encode/keyframes)
│   └── win.py                   # 1 ms Windows timer helper
├── game/                        # runtime game core (used by X and Y)
│   ├── entities.py              # player, bot, obstacle, bullet, particle
│   ├── simulation.py            # HP, bullets, bots, waves, snapshot/restore
│   ├── hitreg.py                # spatial grid and damage helpers
│   ├── effects.py               # pooled explosion particles
│   ├── render.py                # world/HP/particle renderer (+ opt-in GPU dispatch)
│   ├── render_gpu.py            # opt-in Hybrid 2A+2B OpenGL 3.3 GPU renderer (ModernGL + WGL)
│   ├── gl_wgl.py                # pure-Python ctypes Win32 WGL OpenGL 3.3 backend fallback
│   ├── settings.py              # game_config.json loader/validator
│   └── workload.py              # light / medium / heavy profiles
├── ui/                          # Z pygame menus and overlays
│   ├── menu.py
│   ├── config_menu.py
│   ├── leaderboard.py           # WS3.4 U: ranked score screen (local on Z)
│   └── overlay.py
├── web/
│   └── dashboard.html           # live mode/RTT/lag/game state + latency slider
├── tools/
│   ├── test_cli.py              # WS2.1 test driver
│   ├── gpu_bench.py             # GPU shader latency benchmark & preview PNG generator
│   ├── compare_reports.py       # WS4.2 cross-pattern comparison (md/csv)
│   ├── report_peek.py           # print one report's summary + WS3.5 chain fields
│   ├── check_plans.py           # load/validate every bundled plan (schema gate)
│   ├── test_panel.py            # WS2.2 Tk control panel thin launcher + facade
│   ├── panel_model.py           # WS2.2 headless panel compatibility facade
│   ├── panel/                   # modular Tk panel UI, model, protocol & report actions
│   │   ├── plan_model.py        # plan/event/chain validation & editing helpers
│   │   ├── state_model.py       # live telemetry formatting & UI state helpers
│   │   ├── protocol.py          # dashboard command payloads & message classifier
│   │   ├── reports.py           # graph geometry/PNG, report CSV & End-Z launcher helpers
│   │   ├── widgets_left.py      # plan form, tasks, events, timeline widgets
│   │   ├── widgets_right.py     # run controls, metrics, graph, reports widgets
│   │   ├── link.py              # background YLink dashboard websocket client
│   │   ├── system.py            # End Z launch/focus & folder open helpers
│   │   ├── report_actions.py    # ReportActionsMixin (graph/CSV/report actions)
│   │   ├── app.py               # PanelApp coordinator & CLI entrypoint
│   │   └── theme.py             # dark slate ttk palette, status pills, KPI & filter helpers
│   ├── results_sheet.py         # generated table CLI & tools.results compatibility facade
│   ├── results/                 # modular results-sheet generator package
│   │   ├── registry.py          # frozen dataset lists, axis orders, cell-design loader
│   │   ├── collect.py           # report classification, pooling, wire/e2e math
│   │   └── render.py            # Markdown table renderers & region splicing
│   ├── coverage.py              # 81-cell design coverage verifier
│   ├── autoplay_z.ps1           # immortal config + unattended Z launcher
│   └── plans/
│       ├── ws1_1_a0.json        # WS1.1 baseline (preset A0)
│       ├── ws1_1_a1.json        # WS1.1 baseline (preset A1)
│       ├── ws1_1_a2.json        # WS1.1 baseline (preset A2)
│       ├── ws1_3_a1.json        # WS1.3 post-fix (preset A1)
│       ├── ws2_1_smoke.json     # WS2.1 runner smoke
│       ├── ws3_1_all_cloud.json # WS3.1 All Cloud + preset A1
│       ├── ws3_1_all_cloud_medium.json # WS3.1 All Cloud, matched medium run
│       ├── ws3_2_offload_ab.json # WS3.2 Offload A/B (medium) + preset A1
│       ├── ws3_3_all_edge.json  # WS3.3 All Edge (medium)
│       ├── ws3_5_pipeline_on_y.json / ws3_5_split_ab.json / ws3_5_pixels*.json
│       ├── ws3_5_all_on_y.json  # WS3.5 custom chains (short runs)
│       └── ws3_5_smoke_*.json   # WS3.5 regression smoke (10 s, three presets)
├── tests/
│   ├── test_game_core.py
│   ├── test_testplan.py
│   ├── test_report.py
│   ├── test_gpu_pipeline.py     # GPU shader, NVENC fallback, and async encode tests
│   ├── test_panel_model.py      # WS2.2 plan/progress/protocol logic
│   ├── test_panel_smoke.py      # WS2.2 Tk build + close
│   ├── test_xstats.py           # WS2.3 rolling encoder stats
│   ├── test_placement.py        # WS3.1 task table / patterns / timings
│   ├── test_leaderboard.py      # WS3.4 L store
│   └── test_compare.py          # WS4.2 comparison logic
├── docs/
│   ├── test-panel.md            # test protocol, reports, panel guide
│   ├── tests_result.md          # the results: one table per test combination (generated)
│   ├── test_history.md          # what was measured when, and what changed
│   ├── reports/                 # archived datasets (current one holds the runs)
│   ├── plans/                   # WS5 method, plan index
│   ├── notes/
│   │   ├── .gitkeep
│   │   └── latency-notes.md     # Wi-Fi/DERP findings and threshold calibration
│   ├── guides/
│   │   └── .gitkeep
│   ├── plans/
│   │   └── .gitkeep
│   ├── References/
│   │   ├── commands.md
│   │   ├── context.md
│   │   ├── implementation.md
│   │   ├── placement.md
│   │   ├── plans.md
│   │   ├── research.md
│   │   └── sync.md
│   └── archive/
│       └── GAME_MVP_PLAN.md     # historical milestone plan
├── images/                      # required on X and Y only (Z needs none)
│   ├── background.png
│   ├── bullet.png
│   ├── player.jpg
│   └── rock.png
└── logs/                        # git-ignored runtime data
    ├── .gitkeep
    ├── log_x.csv / log_y.csv / log_z.csv
    ├── reports/                 # test JSON/CSV reports
    └── raw/                     # archived historical logs
```

`venv/`, `__pycache__/`, `*.pyc`, `.env*`, `logs/*` and the generated `log_*.csv` files are excluded from version control — see `.gitignore`.

---

## Prerequisites

### Required on all three machines

- **Python 3.13.9.** X and Y run the same deterministic game, so the interpreter version must match (Python only guarantees `random.random()` — not `randrange` — across versions). Mixing versions can make the `selftest.py` hashes differ.
- **Packages** from `requirements.txt` on every machine:
  - `pygame==2.6.1` — display, input, surface scaling and JPEG decoding on Z
  - `Pillow==11.3.0` — JPEG encoding on X and Y
  - `websockets==15.0.1` — async client/server transport used by all three tiers
  - `av==19.0.2` — PyAV H.264 encoding on X/Y and decoding on Z; without it X/Y fall back to JPEG and Z cannot decode H.264
- **The four image assets** in `images/` — required on **X and Y**; Z does not load them.
- **Windows is recommended but not required.** `common/win.py` calls `timeBeginPeriod(1)` so 60 Hz ticks are not quantised to the default 15.6 ms timer.
- **A browser** on any machine for `web/dashboard.html`.
- **Three machines** on one LAN or reachable through a mesh overlay, with these ports free:

  | Port | Bound by | Purpose |
  |------|----------|---------|
  | `8001` | Cloud X | accepts the WebSocket from Middle Y |
  | `8000` | Middle Y | accepts the WebSocket from End Z |
  | `8002` | Middle Y | dashboard feed / test protocol (plain WebSocket, **not HTTP**) |

- **No full-tunnel VPN while testing.** Tailscale is the supported exception because it routes only the tailnet addresses.

### Network options

| Mode | When to use | Extra software |
|------|-------------|----------------|
| **Single LAN** | X, Y and Z are on the same network | none |
| **Mesh overlay** | X, Y and Z are on different networks | Tailscale (ZeroTier/NetBird work the same way) |

---

## Before You Start — Record Your Addresses

| Value | How to find it | Your value |
|-------|----------------|------------|
| `<X_LAN_IP>` | `ipconfig` on Cloud X | |
| `<Y_LAN_IP>` | `ipconfig` on Middle Y | |
| `<Z_LAN_IP>` | `ipconfig` on End Z | |
| `<X_TAILNET_NAME>` | `tailscale status` on Cloud X | |
| `<Y_TAILNET_NAME>` | `tailscale status` on Middle Y | |
| `<Z_TAILNET_NAME>` | `tailscale status` on End Z | |
| `<X_TAILNET_IP>` | `tailscale ip -4` on Cloud X | |
| `<Y_TAILNET_IP>` | `tailscale ip -4` on Middle Y | |
| `<Z_TAILNET_IP>` | `tailscale ip -4` on End Z | |

Then derive the addresses the commands need:

| Placeholder | Use this value |
|-------------|----------------|
| `<X_ADDRESS>` | X LAN IP on a same-LAN run; X tailnet name or tailnet IP over Tailscale |
| `<Y_ADDRESS>` | Y LAN IP on a same-LAN run; Y tailnet name or tailnet IP over Tailscale |
| `<Y_DASHBOARD_ADDRESS>` | `127.0.0.1` when the browser runs on Y; otherwise `<Y_ADDRESS>` |

On macOS/Linux use `ip addr` or `ifconfig` instead of `ipconfig`. If MagicDNS is disabled, use the `100.x` address from `tailscale ip -4`.

Each tier only dials the peer named in its launcher:

| Tier | Dials | Variable |
|------|-------|----------|
| Middle Y | Cloud X | `FYP_X_IP` = `<X_ADDRESS>` |
| End Z | Middle Y | `FYP_Y_IP` = `<Y_ADDRESS>` |

`common/config.py` is the same file everywhere; the `run_*.cmd` launchers set those variables.

---

## Start the System

### Firewall (once per machine)

On **Cloud X**, in an admin PowerShell:

```powershell
New-NetFirewallRule -DisplayName "FYP Cloud X 8001" -Direction Inbound `
    -Protocol TCP -LocalPort 8001 -Action Allow -Profile Private
```

On **Middle Y**:

```powershell
New-NetFirewallRule -DisplayName "FYP Edge Y 8000 8002" -Direction Inbound `
    -Protocol TCP -LocalPort 8000,8002 -Action Allow -Profile Private
```

If `Get-NetConnectionProfile` reports `Public`, run
`Set-NetConnectionProfile -InterfaceAlias "<name>" -NetworkCategory Private`.
The Tailscale adapter is normally Private. If your rule is Private-only and the active adapter
is Public, either change the category or create the rule with `-Profile Any` (Administrator).

### Start the tiers — in this order

Run from the repository root so the `common` package imports correctly and the CSV logs land in `logs/`.

```powershell
.\run_x.cmd
.\run_y.cmd <X_LAN_IP>            # Middle Y -> "connected to X at ws://..."
.\run_z.cmd <Y_LAN_IP>            # End Z     -> opens the 1280x720 menu
```

End Z starts with a local menu: VS Bot, workload selection (light/medium/heavy), disabled
Leaderboard/Multiplayer placeholders and Exit. Click **VS BOT** or press Enter/Space to start a
match. In game, `Esc` opens the pause overlay (Resume/Retry/Main Menu); `Esc`/`R` resumes,
`T` retries, `M` returns to the menu. Player death opens a game-over screen. The menu works even
when X/Y are down.

#### Tailscale / different networks

Run `tailscale up` once on each machine and confirm the peers are visible before starting. Then
use the tailnet names or `100.x` addresses:

```powershell
.\run_x.cmd
.\run_y.cmd <X_TAILNET_NAME>      # or <X_TAILNET_IP>
.\run_z.cmd <Y_TAILNET_NAME>      # or <Y_TAILNET_IP>
```

X and Y reconnect automatically, so the order is not critical; starting X first avoids an initial
`X link down` message. If `tailscale ping <peer>` reports `via DERP`, expect a higher baseline RTT
and tune the thresholds (see [Configuration](#configuration)).

### Single-machine demo

Easiest: run `.\run_local.cmd`, which opens X, Y and Z on `127.0.0.1` (and stops stale FYP
processes first). Or start the three tiers manually as `.\run_x.cmd`,
`.\run_y.cmd 127.0.0.1`, `.\run_z.cmd 127.0.0.1`.

For an unattended test run, also set `FYP_TEST=1` before starting Z (the game window stays
open; the window shows `TEST READY` and waits for Y’s test commands).

---

## Open the Dashboard

`web/dashboard.html` is a static page that opens a WebSocket to Y on port `8002`. Y does not
serve the page, and **`8002` is not an HTTP page** — do not browse to `http://<Y_ADDRESS>:8002`.
Open the file instead.

**Prerequisite:** Y must be running and listening:

```powershell
Get-NetTCPConnection -LocalPort 8002 -State Listen
```

### Method 1 — double-click

Open `web/dashboard.html`; when prompted, enter Y's address:

| Browser runs on | Enter |
|-----------------|-------|
| the same machine as Y | `127.0.0.1` |
| another LAN machine | `<Y_LAN_IP>` |
| another Tailscale machine | `<Y_TAILNET_NAME>` or `<Y_TAILNET_IP>` |

### Method 2 — URL with the `?ip=` query parameter

```text
web/dashboard.html?ip=<Y_DASHBOARD_ADDRESS>
```

When opening from disk, the query must be part of the file URL:

```text
file:///C:/path/to/FYP/web/dashboard.html?ip=127.0.0.1
```

### Method 3 — local HTTP server

From the repository root:

```powershell
.\venv\Scripts\python.exe -m http.server 8080
```

Then open:

```text
http://localhost:8080/web/dashboard.html?ip=127.0.0.1
```

Replace `127.0.0.1` with `<Y_LAN_IP>` or `<Y_TAILNET_NAME>` when the browser is on another
machine. Stop the server with `Ctrl+C` when done.

### What the Dashboard Shows

- **Active node** — `CLOUD X` (green) or `EDGE Y` (orange), updated every 0.2 s.
- **RTT X↔Y** — the smoothed round-trip time Y measures with its ping/pong loop (the cloud leg).
- **RTT Z↔Y** — measured by End Z and reported back to Y (the last-mile leg).
- **X lag** — how many ticks ahead Y's local simulation is compared with the newest X frame.
- **input→display (Z)** — end-to-end latency reported by End Z.
- **Cloud X link** — `up`/`DOWN`, whether Y currently holds a WebSocket to X.
- **dashboard** — whether the browser is connected to Y (it retries every second).
- **Injected X↔Y latency (RTT)** — a 0–400 ms slider (the same `DelayLine` used by test plans).

### Latency Injection

Moving the slider sends `{"delay_ms": value}` to Y, which sets both `DelayLine` instances to
`value / 2000` seconds — half the RTT per direction:

- **uplink** — every message Y sends to X (inputs, pings) is held for that delay;
- **downlink** — every message X sends to Y (pongs, snapshots, frames) is held for that delay.

Increase the slider past `HIGH_MS` and, after `BAD_COUNT` consecutive samples, Y switches to
`EDGE Y`; bring it below `LOW_MS` for `RECOVER_S` and the mode returns to `CLOUD X`. A real link
failure is handled too: if the X connection drops, Y switches to `EDGE Y` immediately and keeps
the game running; it re-dials X every 2 s and returns to `CLOUD X` once the RTT is healthy.
Because X asks for a snapshot on every connection, the game state continues instead of restarting.

---

## Test Control Panel

### WS2.1 — runner/CLI (implemented)

Y accepts a test protocol on the dashboard WebSocket (8002). A plan selects the workload, legacy
mode (`auto`/`cloud`/`edge`), X video preset (recorded now; applied at runtime in WS2.3), Z input
pattern (`idle`/`strafe`/`circle`/`figure8`/`shoot`), warm-up/measurement duration and a timeline
of events (`delay`, `mode`, `pause`, `pattern`). The **placement pattern** (All Cloud / Offload
A/B / All Edge / Pinned L) is a separate planned axis for the task router; until it exists,
`mode` only controls the legacy whole-pipeline fallback.

```powershell
# Cloud X and Middle Y run normally. Start Z in test mode:
$env:FYP_TEST = "1"
.\run_z.cmd <Y_ADDRESS>

# Drive a plan through Y:
.\venv\Scripts\python.exe tools\test_cli.py `
    --y ws://<Y_DASHBOARD_ADDRESS>:8002 --plan tools\plans\ws2_1_smoke.json
```

For unattended runs the match must be unable to end. **Test runs now enforce that themselves**:
Y sends a safe overlay with the test start (`player.max_hp=1000`, `obstacle_damage=0`,
`bot_damage=0`, `bot.bullet_damage=0`) and Z merges it onto its own config, so a normal
`game_config.json` (or a deliberately fragile one) still runs the full duration. `FYP_TEST_SAFE=0`
on Y disables the overlay when a run is supposed to end in a game over. Z logs the effective
values as `test-safe config: hp=…, …`.

Y writes `logs/reports/<id>/<id>.json`, `.csv` and `.png` (one folder per run — see
[Reports](#reports)): date/time, plan, environment, applied events,
5 Hz samples (mode, RTT, injected delay, e2e, X/Y/Z FPS, decode/encode when available) and
p50/p90/p99/max summaries. Paused samples are excluded from the summaries. The CLI prints the
summary when the run finishes; the raw per-frame logs remain in `logs/log_x/y/z.csv`.

WS2.1 command reference and the report schema: [docs/test-panel.md](docs/test-panel.md).

### WS2.2 — Tk control panel (implemented)

`tools/test_panel.py` is a stdlib Tk (8.6) panel for the same protocol; `tools/panel_model.py`
holds its headless plan/progress/protocol logic so it can be unit-tested without a display.
It is a **desktop window on the Middle Y PC** (not a web page).

```powershell
# Wait for Middle Y to print "Y ready" first (it must be listening on 8002).
.\run_panel.cmd                                  # Y on this PC
.\run_panel.cmd 192.168.0.182                    # Y on another machine
.\run_panel.cmd 192.168.0.182 tools\plans\ws3_1_all_cloud.json   # open a plan

# or the same thing without the launcher:
.\venv\Scripts\python.exe tools\test_panel.py --y ws://127.0.0.1:8002
```

Then: pick a plan (or edit the fields) → **Apply** → **Start**. Pause/Resume/Terminate drive Y;
the panel auto-connects on open and retries every 2 s if Y is not up yet.

```powershell
# Cloud X and Middle Y run normally; start End Z in test mode (or use the panel's button):
$env:FYP_TEST = "1"
.\run_z.cmd <Y_ADDRESS>

.\venv\Scripts\python.exe tools\test_panel.py `
    --y ws://<Y_DASHBOARD_ADDRESS>:8002 --plan tools\plans\ws2_1_smoke.json
```

What it does:

- plan editor (name, warm-up/duration, seed, workload, mode, video preset, placement, input
  pattern) with Load/Save/Apply/Preview and the bundled plans in `tools/plans/`;
- timeline event editor (delay/mode/pattern/pause) and an ASCII timeline preview;
- **Start / Pause / Resume / Terminate**, a progress bar, elapsed/remaining and the next event;
- live Y/X/Z metrics (active tier, RTT both legs, injected delay, input→display, X/Y/Z fps, decode);
- report history from Y, JSON viewer and CSV export;
- **Launch Z (test)** (`FYP_TEST=1`, `FYP_Y_IP` taken from the panel's Y address) and **Focus Z**
  for the pygame window;
- a link back to the browser dashboard (`web/dashboard.html?ip=<Y_ADDRESS>`) as a remote monitor.

The panel never talks to X directly — Y owns the run, the timeline and the report; **Apply video
to X** and **Apply placement** (and a plan's `video_preset`/`placement` at start) are forwarded by
Y. The live metrics show X fps, encode p50/p95, keyframes/s, frame KB, the confirmed preset, the
placement table and per-task p50s (sim/render/encode for X and Y).

### WS2.3 — X runtime video/stats/stop (implemented)

`x_server.py` accepts three control messages from Y, so the encoder no longer needs a restart
between presets:

| Command | Payload | Effect |
|---|---|---|
| `video` | `{gop, size:[w,h], bitrate, intra_refresh, fps}` | rebuild the H.264 encoder in a worker thread, drop queued frames, force an IDR, announce the new stream stride to Z; replies `video_ok` with the encoder actually used and the applied `size`/`fps`/`stream_every`, or an `error` (the previous encoder stays) |
| `stats` | `{on: true/false}` | push `x_stats` (`fps`, `encode_p50`, `encode_p95`, `keyframes_s`, `frame_kb`, `frames`) at 1 Hz |
| `stop` | — | stop stepping/streaming without killing the process; replies `stopped` |

How to drive it:

- **Panel:** pick a preset, press **Apply video to X**; or set the plan's video preset — Y applies
  it on `test_start`. The **X**/**Y** rows next to the preset apply an explicit
  *size* × *fps* to either tier at runtime (**Apply X** / **Apply Y**).
- **Y dashboard protocol:** `{"cmd":"x_video","preset":"A1"}`, `{"cmd":"x_stats","on":true}`,
  `{"cmd":"x_stop"}`, and `{"cmd":"video","target":"x"|"y","size":[w,h],"fps":n}`.
- **Plan:** optional `x_video` / `y_video` objects (`size`, `fps`, `bitrate`, `gop`,
  `intra_refresh`), applied at `test_start` and recorded in the report as
  `environment.video_applied` (X, what it confirmed) and `video_applied_y` (Y).

Resolution and fps are *experimental axes*, so both tiers keep one source of truth for "what is in
force": X renders, encodes, sizes its pixels-message header and gates its stream from `x_video`,
and Y does the same from `y_video`. Changing a tier therefore cannot leave the encoder and the
frames disagreeing (an A2 preset used to rebuild a 540p encoder while X kept rendering 720p).
`fps` is the **stream** rate (`60 / every`): 60, 30, 20 or 15; the simulation tick stays 60, so
determinism is untouched. Sizes are `1920x1080`, `1280x720`, `960x540` or `640x360`.

The report now records `environment.video_runtime` (`applied (WS2.3)` / `current (fixed)`),
`video_applied` (what X confirmed), `video_applied_y` (what Y applied) and the samples carry
`x_encode`, `x_encode_p95` and `x_kf` (summarised as p50/p90/p99/max like the other metrics).

Caveats:

- A resolution change mid-stream forces an IDR; End Z resets its decoder on that keyframe, which is
  why the swap is safe while streaming (verified at 60 fps, and again at 960x540@30 / 640x360@30).
- `intra` switches x264 to intra-refresh, which has **no periodic IDR**; End Z must already be
  running with `FYP_X_INTRA_REFRESH=1` (the same rule as a normal start).
- A rebuild failure keeps the old encoder and reports an error; the run continues.
- A stream-rate change is announced to Z (`{"t":"stride"}`); a chain keeps stride `0` (irregular).

### WS3.1 — task router + All Cloud (implemented)

`common/placement.py` holds the A–E/L table, the patterns, the pinned-L/U rules and the per-task
timing collector; Y applies the plan's `placement` (or a live `{"cmd":"placement","pattern":...}`)
and forwards the whole table to X.

- **All Cloud** (`A B C D E L` on X, `U` on Z) is the reference pattern; X steps A+B then C.
- **L is pinned to X**: `validate()` rejects any table that moves it. `U` is local to Z and never
  appears in a table.
- A placement run with `mode: auto` **pins rendering to the pattern's D tier** (`render_tier()`),
  so the legacy RTT fallback cannot quietly move D to Y and invalidate a capture.
- Per-task timings (`sim` = A+B, `hit` = C, `render` = D, `encode` = E, `net` = hop) are collected
  on both tiers and merged into `state["task_stats"]` and the report's `environment.task_stats`.

### WS3.2 — Offload A/B (implemented)

`Game.step()` is now `step_ab()` (A: movement/spawning/physics and B: bot decisions) followed by
`step_c()` (C: damage, score, pruning, waves, death). Calling `step()` is exactly the old
behaviour: `tests/test_game_core.py` asserts the two paths stay identical over 600 ticks, and that
a remote C reproduces a local C tick for tick.

- **Y** steps A+B, ships the post-A+B state (`{"t":"state",...}`, ~9 KB at medium workload) and
  then applies C to its own copy so its fallback stays valid.
- **X** restores that state and runs only C, D, E (and L when it lands).
- Damage discovered during A/B travels in the snapshot (`contacts`), so the tier that owns C
  applies exactly what the other tier found.
- X accepts a placement when it owns C, D, E and either all of A/B or neither (All Edge is handled
  by WS3.3 below).
- The report records `environment.placement`, `placement_applied`, `task_stats` and
  `environment.offload` (`{"n", "bytes", "kb_s", "total"}`) — the upload is the price of the
  pattern.
- Reproducible plan: `tools/plans/ws3_2_offload_ab.json` (medium, A1, 5+60 s).

Local E2E `20261124-115317` (all tiers on one PC, medium workload, A1): `sim Y 0.06 ms`,
`hit X 0.01 / Y 0.01 ms`, `render X 0.63 ms`, `encode X 5.67 ms`, `net X 2.34 / Z 3.6 ms`,
X 59.8 / Z 59.9 fps, e2e p50 15.7 ms, upload **531–536 KB/s, 2.7 MB total**.

### WS3.3 — All Edge (implemented)

Y owns A–E and renders to Z itself; X keeps only **L**, is switched to idle (no start, no input,
no stream) and does no work for the frame path. There is **no state upload**.

- X accepts an All Edge table, replies `placement_ok` with `{L: X}` and stays idle even if a
  `start` arrives (`edge_mode`).
- Y detects `game_over` itself in this pattern (X no longer sends it) and broadcasts it to Z.
- The plan's `video_preset` only applies to X, so it is inert here. Y starts from `FYP_Y_*`
  (`FYP_Y_STREAM_EVERY=1` gives 60 fps instead of the 30 fps default) and can be changed at
  runtime with `y_video` in the plan or the panel's **Y** row (WS2.3 extension).
- Reproducible plan: `tools/plans/ws3_3_all_edge.json` (medium, 5+60 s).

### WS3.4 — L (SQLite on X) and the U leaderboard view (implemented)

**L** is a small SQLite table in `common/leaderboard.py`, opened by X at
`logs/leaderboard.db`. It is pinned to X in every pattern, including All Edge.

- Y submits on game over (manual or test run) with
  `{"t":"task","id":"L","op":"submit","entry":{name, score, deaths, workload, seed, placement, source}}`;
  X answers `task_result` with `{ok, entry_id, rank, rows}`.
- Z asks for the table with `{"t":"leaderboard_get","top":n}` on its normal data socket; Y
  forwards `{"t":"task","id":"L","op":"top"}` and relays the answer as
  `{"t":"leaderboard","rows":[…],"count":n}`.
- **U** (`ui/leaderboard.py`) is a local pygame screen: menu → **LEADERBOARD (L)** or the `L` key,
  ranked rows (score desc, then submission time), with `Esc/Enter/click` to return. It renders
  from the relayed rows only — no game logic, no X/Z dependence beyond the fetch.
- Rows record `source` (`manual`/`test`) and `placement`, so test runs can be filtered in the
  report; `name` comes from `FYP_PLAYER` (default `player`).
- A `{"t":"version"}` probe lets Z name an out-of-date Middle Y instead of timing out, and Y
  answers an unanswered L request after 2.5 s with a clear error.
- Evidence (local): a direct X submit returned rank 1 and the row, Z's `leaderboard_get` returned
  the same row through Y, and a 1-HP test match (reported as `game over`) added a second row with
  `source: test`. The U screen renders both rows (`%TEMP%\ws34_u.png` during the check).

### WS3.5 — free task placement (implemented)

The three WS3 patterns are three points on one axis. WS3.5 lets a plan place **each stage**
independently, so all 32 A–E assignments are expressible; the presets stay as they are.

- **Model** (`common/placement.py`): `resolve_chain(tasks)` returns the tier per stage, the
  crossings (`A→B`, `B→C`, …), the **stream tier** (E) and `pixel_channel` (D and E apart);
  `describe_chain()` is the one-line panel text.
- **Plan** (`common/testplan.py`): `placement: "custom"` plus `placement_tasks`
  (`{"A":"X","B":"Y",…,"L":"X"}`). The table is validated on load (L stays on X, no local U) and
  is only serialised for `custom`, so preset plans are unchanged.
- **Panel** (`tools/test_panel.py`): a *Task placement* frame with one row per stage (A–E) plus L
  (disabled: pinned) and a live cost label (`1 crossing(s) · state · stream from Y`). The rows are
  the selector: they are editable whenever the plan is (they grey out during a run), picking a
  preset fills them, and touching one switches Placement to `custom` for you. Apply stores the
  table on the plan, Save writes `placement_tasks`, and *Apply placement* pushes the table to
  Y's router.
- **Execution** (`common/pipeline.py` + both gateways): a tick starts at A's tier; each tier runs
  the longest local run of stages and forwards at a crossing. `game/simulation.py` now splits
  `step_ab` into `step_a` (input/physics/contacts/shooting) and `step_b` (bot AI, bullets), with
  tests proving `step_a`+`step_b` = `step_ab` = the original fused tick.
- **Flow control** (`common/pipeline.FlowGate`): one tick in flight. Y does not start a chain tick
  while the previous round trip is outstanding, so X's returning snapshot can never overwrite a
  newer Y state — without the gate the game clock *went backwards* in 207 of 882 samples of a
  two-crossing run. The permit is released when the tick returns, or expires after
  `max(0.5 s, 4×RTT)` (`FYP_CHAIN_TIMEOUT` overrides) with a stall counted and one warning, so a
  dead X cannot freeze Y. The honest consequence: **a chain runs at 1/(round trip) ticks per
  second** — a 200 ms RTT with two crossings gives ~4.7 tick/s, not 60. The report records
  `ticks_per_s`, `tick_backwards` (must be 0) and `chain_timeouts`.
- **Channels**: crossings carry JSON state (~7-8 KB/tick at medium) — or, when D and E are split,
  **rendered pixels**: JPEG at the renderer's quality (~88 KB/frame at 1280x720) or RGBA with
  `FYP_PIXELS_RAW=1` (~2.8 MB/frame, opt-in). Stalls are counted, never fatal.
- **Encoder-tick fix**: the sender declares its stride (`{"t":"stride","src":"x","n":0}` = irregular).
  Z no longer treats a gap as a lost frame in that case, so a chain cannot fall into the
  gap → IDR → freeze loop. Frames keep their source tick, sequence and `seq` as before.
- **Report**: `crossings`, `stream_tier`, `pixels_format`, `channels`/`channels_x` (state/pixel
  messages and bytes, mirror echo, stalls), `encode_fps` and `stage_p50`/`stage_p50_x`. Every
  report carries these keys — a preset run records `crossings: 0`, `stalls: 0` and empty channels,
  so the comparison tooling sees one shape for all patterns (`common/pipeline.report_fields`).
- **Build guard**: WS3.5 changes both gateways and Z, so the tiers must share a commit. Y stamps
  `Y_BUILD` (`ws3.5`) in `{"t":"version"}`; X stamps `X_BUILD` in every `placement_ok`. If an older
  X accepts a custom table without echoing `custom: true`, Y prints
  `WARNING: Cloud X (<build>) did not confirm chain support` and the panel's **chain (WS3.5)**
  line shows `⚠ …` — a stale lab X cannot silently produce a one-tier "chain".

Reproducible plans: `tools/plans/ws3_5_pipeline_on_y.json` (A/B on X, C/D/E on Y),
`ws3_5_split_ab.json` (A on X, B on Y, C-E on X), `ws3_5_pixels.json` / `ws3_5_pixels_30s.json`
(A-D on X, E on Y), `ws3_5_pixels_raw.json` (raw, D on Y, E on X), `ws3_5_all_on_y.json`, plus
`ws3_5_smoke_*.json` for the three presets.

Local matrix (isolated ports 8010-8012, 1280x720 H.264, loopback so RTT ≈ 0):

| chain | crossings | Z fps | e2e p50 |
|---|---|---|---|
| All Cloud | 0 | 60.0 | 16.1 ms |
| Offload A/B | 1 state | 60.0 | 16.6 ms |
| All Edge | 0 | 30.0 | 17.6 ms |
| A/B on X, C/D/E on Y | 1 state | 60.0 | 13.4 ms |
| A on X, B on Y, C/D/E on X | 2 state | 60.0 | 15.5 ms |
| A-D on X, E on Y (JPEG, 30 s medium) | 1 pixels | 60.0 | 28.1 ms |
| A-D on Y, E on X (raw) | 1 pixels | ~47 | 30.0 ms |
| A-E on Y | 0 | 60.0 | 12.4 ms |

The pixels split is what WS3.5 adds to the study: the same pipeline with D and E on different
tiers pays the frame transfer (JPEG ~15 ms, raw ~120 MB/s and a frame-rate drop) instead of the
state upload.

The chain rows above were measured before the flow-control gate, so their e2e p90s include the
rollback artefact. Re-measured with the gate (`A/D/E on Y`, B/C on X, heavy, 2 crossings):
0 ms → e2e p50 22.8 ms / p90 26.1 ms at 60 tick/s, **0 backwards**; 200 ms injected →
p50 191.7 ms / p90 220.1 ms at 4.7 tick/s (≈ 1/round trip). Report `20261126-163635`.

**Cost model (why a split cannot hide latency).** A tick is ordered `A → B → C → D → E`, so a stage
placed on the far tier costs one network leg per direction **whenever it lies between input and
render**, regardless of what it computes — one-way delay is `injected / 2` (`y_gateway.py:511`).
Measured per-stage p50 on this workload (`20261126-163635`): A 0.03, B 0.51, C 0.05, D 2.55,
E 3.29 ms. At 200 ms injected, one crossing costs 100 ms to save at most 3.29 ms of compute —
~30× against for the most expensive stage, ~2000× for hit registration. So placement is a
*compute/throughput* tool here, not a latency tool: only a configuration with **no pre-render
stage on the far tier** keeps the WAN off the latency path. All Edge measured 17.6 ms p50 with
200 ms injected (report `20261130-144047`) — unaffected — while All Cloud and every pre-render
split pay roughly one RTT (one leg up, one down) per displayed frame. Hiding that RTT needs
pipelining/prediction or tick batching, not a better placement.

### WS4.2 — comparison report (tooling implemented)

Each run is stored as a folder — `logs/reports/<id>/` with the report `.json`, its `.csv` and a
graph `.png` — and the panel shows that graph above the report list (**Graph** frame: e2e / RTT /
delay, X/Y/Z fps, timeline events as markers). Selecting a report plots it; **Browse…** opens the
run folder in Explorer; **Save graph…** writes the PNG anywhere. The graph is drawn from
`common/graph.scale()` and rendered by Pillow, so no new dependency is involved and the live canvas
and the saved PNG are the same picture.

`tools/compare_reports.py` + `common/compare.py` build the cross-pattern table straight from Y's
reports: it picks the newest report per placement (optionally filtered by workload), prints
markdown, and writes `.md`/`.csv`. It adds the Δ against a baseline, the measured `rtt p50` and
`e2e − rtt` (the pipeline's own share of the latency, blank when the frame path skips the X↔Y leg),
and shows the tier that rendered/encoded, the per-task p50s and the Offload A/B upload.

`--workload` keeps the *newest* report per placement, so a WAN table can silently pick up an older
local run of the same workload (its `rtt` is 0). Use `--ids` for a matrix you actually ran
together.

Every table in this WS4.2 section is archived — with its `.csv`, the report ids and the exact
regeneration command — in **[docs/reports/](docs/reports/)**; that folder also says which table to
quote for which claim. **The WS5 results are in [docs/tests_result.md](docs/tests_result.md)**:
one line per test combination (placement × video × load × latency condition) with its measured
data, generated from the newest archived session by `tools/results_sheet.py` (`--check` fails if a
table stops matching the runs). What was measured on earlier builds, and what changed between
sessions, is in [docs/test_history.md](docs/test_history.md).

**What the numbers are made of (WS4.2.1).** `e2e` in an old report is the *EMA* Z sent for the
dashboard, which damps p90/p99 and smears every delay step. Since WS4.2.1 Z also sends `e2e_raw`
(the true latency of each input's first frame); the comparison tool quotes raw when present and
prints `e2e_source` (`raw`/`ema`) so a mixed table cannot mislead. Measured on the same 100 ms
run: p50 116.3 either way, p99 121.1 (EMA) vs 127.3 (raw) — the archived tables (and everything
before 2026-11-30 17:00) are EMA-era; campaign rows are raw.

The tool also prints `rtt_zy p50` (the Z↔Y hop, first-class now that Z is its own machine) and a
`valid` verdict: a row is rejected when it has no samples, `rtt 0`, any backwards tick, any stall,
or `z_fps` below `--min-z-fps` (default 57 — a laptop that cannot decode 60 fps measures itself, not
the placement). `--require-valid` exits 2 if any row fails, so a campaign table cannot be published
"green" by accident. To keep one video setting across a whole matrix, set `FYP_VIDEO_SIZE` /
`FYP_VIDEO_FPS` on Y at start (see Configuration); the applied values land in
`video_applied`/`video_applied_y`.

`tools/plans/ws4_3_z_capacity.json` is the pre-campaign check: All Edge at 720p60 for 20 s, so
`z_fps` answers "can this client decode 60 fps?" before the matrix is recorded.

Run it from the project root with the venv interpreter, or use `.\compare.cmd`, which `cd`s to the
project root first — that works from any directory and keeps `--out` inside the repo (a bare
`compare_reports.py` is not on `PATH`, and `.\venv\Scripts\python.exe` does not exist in the parent
folder).

```powershell
# newest report per placement, any workload
.\venv\Scripts\python.exe tools\compare_reports.py
# ... or from any directory (the launcher cd's to the project root):
.\compare.cmd

# matched runs, written next to the reports
.\venv\Scripts\python.exe tools\compare_reports.py --workload medium `
    --out logs\reports\comparison.md --csv logs\reports\comparison.csv

# explicit reports (e.g. the three WAN runs)
.\venv\Scripts\python.exe tools\compare_reports.py `
    --ids 20261124-120640,20261124-115317,20261124-120713 --json
```

Generated from the matched local runs (medium, 2 s warm-up + 12 s, A1 where it applies). This
measures **pipeline depth**, not the WAN effect (RTT ≈ 0 here):

| Pattern | Report | e2e p50 | Δ vs baseline | p90 | X / Y / Z fps | render p50 | encode p50 | upload |
|---|---|---|---|---|---|---|---|---|
| all_cloud | `20261124-120640` | 14.85 ms | +0.00 ms (+0.0%) | 16.02 ms | 60 / 60 / 60 | X 0.70 / Y 1.55 | X 5.83 / Y 3.20 | — |
| offload_ab | `20261124-115317` | 15.70 ms | +0.85 ms (+5.7%) | 16.32 ms | 60 / 60 / 60 | X 0.60 | X 5.65 | 535.9 KB/s |
| all_edge | `20261124-120713` | 13.10 ms | −1.75 ms (−11.8%) | 14.58 ms | 0 / 60 / 60 | Y 1.68 | Y 3.06 | — |

On one machine All Edge wins on latency because the frame path is Y→Z (one hop) instead of X→Y→Z,
but it renders on the weaker node (1.68 ms vs 0.70 ms) and cannot use X's encoder. All Cloud pays
an extra hop but keeps the fast renderer; Offload A/B keeps X's fast D/E and pays ~9 KB/tick of
state upload.

### WS4.2 — matched-RTT matrix: WAN emulated on one PC (measured, the primary table)

The three presets on **one PC** with the X↔Y leg delayed by a fixed **100 ms** (`delay` event at
`at_s: 0`, no hold = the whole window) and **all three rows at 720p/60** (`x_video` on the X rows,
`y_video` on All Edge — the WS2.3.1 per-tier settings, which is why All Edge can finally match the
X rows' frame rate without a restart). Bundled plans: `ws4_2_wan_100ms_*.json`, medium, 5 + 60 s:

| Pattern | Report | rtt p50 | e2e p50 | e2e − rtt | Δ vs baseline | p90 / p99 | X / Y / Z fps | render p50 | encode p50 | upload |
|---|---|---|---|---|---|---|---|---|---|---|
| all_cloud | `20261130-155244` | 102.80 ms | 117.10 ms | 14.30 ms | +0.00 ms (+0.0%) | 119.20 / 124.71 ms | 60 / 60 / 60 | X 0.67 | X 5.96 | — |
| offload_ab | `20261130-155409` | 102.90 ms | 117.20 ms | 14.30 ms | +0.10 ms (+0.1%) | 119.64 / 125.30 ms | 60 / 60 / 60 | X 0.57 | X 5.56 | 526.0 KB/s |
| all_edge | `20261130-155543` | 103.50 ms | 19.40 ms | — | −97.70 ms (−83.4%) | 20.76 / 25.00 ms | 0 / 60 / 60 | X 0.57 / Y 0.60 | X 5.56 / Y 4.94 | — |

This is the **defensible** comparison: one stack, one RTT (±0.7 ms across the rows), one video
setting, so the Δ column is placement and nothing else.

- **All Edge is 97.7 ms (83%) faster** at the same resolution and frame rate, with a p99 of 25 ms
  against 125 ms. The 100 ms on the X↔Y link simply is not on its path.
- **Offload A/B is +0.1 ms over All Cloud** — statistically nothing — and pays 526 KB/s of state
  upload for it on this workload. That is the WS3.2 result restated at a controlled RTT: the A/B
  split moves ~0.06 ms of compute and adds a serialised leg.
- **`e2e − rtt` is 14.3 ms on both X rows**, versus 14.85 / 15.70 ms measured locally with no
  injected delay — so the pipeline share is stable and `e2e ≈ rtt + pipeline` holds to a few tenths
  of a millisecond.
- y encode 4.94 ms at 720p60 (60 fps sustained) against X's 5.56–5.96 ms: on this medium workload
  the laptop's encoder is not the bottleneck the WS3.3 notes assumed at 30 fps.
- The 400 ms / 1.5 s p99 spikes of the real-WAN run below are **absent** here (p99 124.7 ms), which
  pins them on the link (keyframe bursts + head-of-line blocking), not on the pipeline.

### WS4.2 — chain matrix at the same 100 ms (measured)

The four WS3.5 chains on one PC, same fixed 100 ms injection and 720p60 on both encoders
(`ws4_2_chain_100ms_*.json`, medium, 3 + 20 s), so the only variable is **how many times a tick
crosses the X↔Y link**:

| chain | Report | crossings | rtt p50 | e2e p50 | e2e − n·rtt | Δ vs 0 crossings | ticks/s · back · timeouts |
|---|---|---|---|---|---|---|---|
| A,B,C,D,E→Y | `20261130-160919` | 0 | 103.00 ms | 15.50 ms | — | +0.00 ms (+0.0%) | 60.0 · 0 · 0 |
| A,B→X · C,D,E→Y | `20261130-161015` | 1 state | 102.10 ms | 118.80 ms | 16.70 ms | +103.30 ms (+666.5%) | 8.6 · 0 · 0 |
| A,B,C,D→X · E→Y | `20261130-161043` | 1 pixels | 102.10 ms | 121.90 ms | 19.80 ms | +106.40 ms (+686.5%) | 1.9 · 0 · **44** |
| A→X · B→Y · C,D,E→X | `20261130-161111` | 2 state | 102.00 ms | 223.70 ms | 19.70 ms | +208.20 ms (+1343.2%) | 4.6 · 0 · 0 |

- **Each crossing costs exactly one RTT**: +103 / +208 ms for 1 / 2 crossings. Flow control then
  sets the rate — 8.6 and 4.6 tick/s, i.e. `1/(round trip)` — which is why these rows must be read
  per tick, never on per-run totals.
- **The pipeline share (`e2e − n·rtt`) is 16.7 / 19.8 / 19.7 ms in every row.** Placement changes
  the number of network legs, not the per-tick compute: this is the WS3.5 cost model measured
  directly rather than inferred.
- **0 crossings runs at 60 tick/s and 15.5 ms** — the same class as the All Edge preset (19.4 ms
  at 720p60), so a "chain" that never crosses costs only bookkeeping.
- **The D/E pixel split is the pathological case**: 1 crossing in *latency* (121.9 ms) but only
  **1.9 tick/s with 44 gate timeouts**. One 720p JPEG (~88 KB) per tick over a 100 ms link cannot
  feed the gate; the run stays coherent (0 backwards) but is effectively a 2 fps game. Splitting
  render and encode across a WAN is not viable at this video setting — the local 30 s rows in WS3.5
  (60 fps, 28.1 ms) hid that because the link had no delay.
- `tick_backwards` is 0 in all four runs: the gate holds even when it is expiring.

Table generated with `.\compare.cmd --ids 20261130-160919,20261130-161015,20261130-161043,20261130-161111
--baseline custom --out logs\reports\comparison_chain_100ms.md`; the tool now prints `chain` and
`ticks/s · back · timeouts` and computes `e2e − n·rtt` with `n` = the legs the frame path pays
(one per crossing, one for a preset that streams from X, none for All Edge).

### WS4.2 — chain matrix on the real WAN (field check)

Same three chains on the real link (lab X ↔ this PC, Tailscale direct, ICMP 31 ms, **no injected
delay**), medium, 3 + 20 s, 720p60 (`ws4_2_wan_chain_*.json`):

| chain | Report | rtt p50 | e2e p50 | Δ vs 0 crossings | ticks/s · back · timeouts | per-tick round trip |
|---|---|---|---|---|---|---|
| A,B,C,D,E→Y | `20261130-162720` | 34.10 ms | 15.90 ms | +0.00 ms (+0.0%) | 60.0 · 0 · 0 | — |
| A,B→X · C,D,E→Y | `20261130-162750` | 43.00 ms | 53.80 ms | +37.90 ms (+238.4%) | 20.4 · 0 · 0 | 49.1 ms |
| A→X · B→Y · C,D,E→X | `20261130-162819` | 47.60 ms | 88.40 ms | +72.50 ms (+456.0%) | 11.9 · 0 · 0 | 83.8 ms |

- **Same shape as the emulated matrix**: the 0-crossing chain is untouched by the link (15.9 ms),
  and each crossing adds one round trip — 49.1 ms of tick period at 1 crossing, 83.8 ms at 2, i.e.
  **+34.7 ms per crossing against a 31 ms ICMP RTT**.
- Read the per-crossing cost from `ticks/s`, not from `e2e − n·rtt`: the app-level ping shares X's
  socket with the 720p60 stream, so it carries queueing (34–48 ms measured against 31 ms ICMP) and
  subtracting n×ping over-subtracts — that is why the 2-crossing row's `e2e − 2·rtt` is slightly
  negative (−6.8 ms). The tick rate is the honest denominator: one round trip per crossing.
- 0 backwards, 0 timeouts, 0 stalls in all three runs, with Y holding 60 fps on the control row and
  20.4 / 11.9 tick/s on the crossing rows.
- Side note on the RTT probe (documented limitation, seen from outside): Y read **109 ms** while X
  was streaming video at the start of the session and **34 ms** during the idle-X control run. The
  ping rides the same TCP connection as the frames, so a busy X inflates it.

### WS4.2 — the same three presets over the real WAN (measured)

Field corroboration of the table above, with the link's own (drifting) RTT and All Edge at its
default 30 fps — keep this for "it also works on a real network", quote the matched matrix for
placement claims.

Lab topology: **X** on the cloud PC, **Y** on the laptop, **Z** beside Y. Bundled plans
(`ws3_1_all_cloud_medium.json`, `ws3_2_offload_ab.json`, `ws3_3_all_edge.json`), medium, 5 + 60 s:

| Pattern | Report | rtt p50 | e2e p50 | e2e − rtt | p90 / p99 | X / Y / Z fps | upload |
|---|---|---|---|---|---|---|---|
| all_cloud | `20261130-152809` | 62.70 ms | 76.60 ms | 13.90 ms | 96.12 / 406.73 ms | 60 / 60 / 60 | — |
| offload_ab | `20261130-152948` | 40.90 ms | 55.70 ms | 14.80 ms | 71.18 / 1531.20 ms | 60 / 60 / 60 | 534.6 KB/s |
| all_edge | `20261130-153112` | 32.80 ms | 11.50 ms | — | 12.10 / 12.90 ms | 0 / 30 / 30 | — |

(Table generated by `tools/compare_reports.py --ids … --out logs/reports/comparison_wan.md`; `rtt`
and `e2e − rtt` are columns of the tool as of this run.)

What it says:

- **`e2e ≈ rtt + pipeline`.** The pipeline share is 13.9 / 14.8 / 11.5 ms over the WAN versus
  14.85 / 15.70 / 13.10 ms on one machine — the same ranking, within ~1 ms. So the placement
  result is *RTT-invariant* and the absolute latency is set by the network, which is the cost model
  in WS3.5 measured from the other side.
- **All Edge does not touch the X↔Y leg at all** (11.5 ms while X↔Y RTT was 32.8 ms), and it is the
  only row with a tight p99 (12.9 ms vs 407 / 1531 ms). That is the deliverable's main result: with
  no pre-render stage on the far tier the WAN is off the latency path.
- **The X rows' p99 are the TCP/IDR artefact**, not placement: 407 ms (All Cloud) and 1.5 s
  (Offload) are keyframe bursts plus head-of-line blocking on a ~40-63 ms link
  (`Known Limitations`). p50/p90 stay in the `rtt + pipeline` band.

Caveats for this table (read before quoting a Δ):

1. **The three rows did not share one RTT** (62.7 / 40.9 / 32.8 ms) — the lab link drifts. The
   `Δ vs baseline` column therefore mixes placement with network; the matched-RTT matrix above is
   the controlled version of this measurement.
2. **All Edge streamed at 30 fps** (`FYP_Y_STREAM_EVERY=2`, its default) while the X rows streamed
   60 fps, so it also encodes fewer frames. The matched matrix sets `y_video` to 720p60 instead.
3. `e2e − rtt` is blank for All Edge by design: the measured X↔Y RTT is not on its frame path.
4. Old reports (before the probe fix) have `rtt 0.0`, so `e2e − rtt` equals `e2e` there. Only rows
   with a real RTT are comparable this way.

### WS4.3 — running a campaign (tooling implemented)

`tools/run_matrix.py` turns the hand-run ritual into one command: N repeats per plan, run
**round-robin** (so drift hits every cell, not whichever plan went last), a gap before each run so
End Z re-attaches, a retry for the `no End Z is connected` race, then a comparison table **and** a
session manifest. Logic lives in `common/campaign.py` so it is unit-tested with a fake runner and a
fake clock.

```powershell
# capacity gate first: does this client hold 60 fps?
.\venv\Scripts\python.exe tools\run_matrix.py --repeat 1 --x-host 100.110.89.20 `
    --plan tools\plans\ws4_3_z_capacity.json --out logs\reports\z_capacity.md

# the matrix (3 repeats per cell, frozen video set on Y's environment)
.\venv\Scripts\python.exe tools\run_matrix.py --repeat 3 --x-host 100.110.89.20 `
    --plan tools\plans\ws4_2_wan_100ms_all_cloud.json `
    --plan tools\plans\ws4_2_wan_100ms_offload_ab.json `
    --plan tools\plans\ws4_2_wan_100ms_all_edge.json `
    --require-valid --out logs\reports\comparison_campaign.md
```

The manifest (`<out>.manifest.json`) records the commit and branch, host, Y/X URIs, the declared
video freeze from Y's environment, the **observed** per-tier video settings read back from the
reports, a TCP link probe to X (min/median connect time, the outside view of the path), every cell
with its attempts and report id, and whether the session was fully valid. Exit codes: `2` when a
cell produced no report, `3` when `--require-valid` was set and a comparison row failed a gate.

#### The official campaign — v3 (measured 2026-12-03)

Same topology and the same injected 100 ms, **6 cells × 5 repeats round-robin, 30/30 valid, 0 retries
in one session**. v3 adds the thing v2 could not say: **who pays**. Every tier samples its own process —
CPU as *cores of one process* (`0.69` = 69 % of a single core; Task Manager divides by logical CPUs:
X 12, Y 16, Z 8), RSS in MB — and Z's per-frame cost is split into decode / copy / present / render.
Reports in `docs/reports/campaign_v3/`.

| cell | e2e p50 | min–max | Δ vs All Cloud | e2e − n·rtt | Z fps | **CPU core % X / Y / Z** |
|---|---|---|---|---|---|---|
| all_cloud (medium 720p60) | **185.80 ms** | 179.40–190.20 | — | 16.50 ms | 59.8 | **85 / 6 / 69** |
| offload_ab | 159.40 ms | 156.20–165.60 | **−26.40 ms (−14.2 %)** | 9.95 ms | 59.9 | 93 / 8 / 68 |
| all_edge | **16.80 ms** | 16.40–21.95 | **−169.00 ms (−91.0 %)** | — | 60.0 | **0 / 90 / 68** |
| client_render 720p | **8.00 ms** | 6.20–11.60 | **−177.80 ms (−95.7 %)** | 5.30 ms | 60.0 | **0 / 6 / 19** |
| client_render 1080p | 13.30 ms | 9.80–14.80 | **−172.50 ms (−92.8 %)** | 7.80 ms | **60.0** | 0 / 6 / 41 |
| heavy + client_render | 13.20 ms | 7.70–13.80 | **−172.60 ms (−92.9 %)** | 10.10 ms | **60.0** | 0 / 11 / 25 |

| cell | total cores | Z per frame (ms) | RSS X / Y / Z (MB) |
|---|---|---|---|
| all_cloud | 1.60 | decode 4.8 + copy 1.2 + present 1.4 | 87 / 86 / 111 |
| all_edge | 1.58 | decode 4.8 + copy 1.1 + present 1.4 | 87 / 96 / 110 |
| client_render 720p | **0.25** | render 0.8 + present 1.1 | 87 / 87 / 108 |
| client_render 1080p | 0.47 | render 3.4 + present 2.2 | 87 / 88 / 120 |

- **Placement transfers cost, it does not remove it.** All Cloud → All Edge: **−169 ms** of latency and
  **0.85 core** moved from X to Y, while the client goes 0.69 → 0.68 cores (**−1.4 %**). A client that
  must decode pays for decoding whoever encoded.
- **Deleting the codec is the only change that helps the client**: 0.68 → **0.19 cores (3.6×)** *and*
  **23× faster**; across three tiers 1.60 → 0.25 cores (6.4×). In All Cloud the client burns nearly as
  much CPU as the cloud (0.69 vs 0.85 cores = 8.6 % vs 7.1 % of those machines).
- **The client's per-frame margin is the whole story, and it is now explicit**: 720p render path
  **1.9 ms** (render 0.8 + present 1.1) against decode+copy+present **7.4 ms** (3.9×); at 1080p
  **5.6 ms** against ~15 ms (2.7×). `client_render` is cheaper **iff** `render < decode + copy`; entity
  count barely moves it (heavy's 10× entities bought +0.9 ms of render, and `sim` collapses first), but
  a heavier **per-pixel** renderer or a **hardware decoder** would move it — hence the hardware cells.
- **1080p60 and the heavy profile both run at 60.0 fps with no frame loss**, and their price is
  attributable: 1080p **+3.7 ms of client work** (render 0.8 → 3.4, present 1.1 → 2.2), heavy
  **+2.4 ms** plus a 2.4× bigger state message.
- **Bandwidth scales along the other axis**: the state channel is **O(entities), not O(pixels)** —
  8,958 B/message at 720p and **8,959 B at 1080p** (byte-identical, 537 KB/s), against 21,814 B
  (1.31 MB/s) for heavy; the codec's achieved rate is **240 KB/s** (All Edge, 4.0 KB/frame at 60 fps)
  and **414 KB/s** (All Cloud, 6.9 KB/frame at 60 fps). At 720p the state stream is **~2.2× more bytes**
  and only wins as resolution climbs.
- The edge-side rows' large spread (33–67 %) **is the LAN hop**: `rtt_zy` moved 2.6–10.1 ms across the
  30 runs, while the pipeline share stayed at ~5 ms (client_render) and ~10–12 ms (All Edge).

#### Batch B: transients, the least-tested hybrid, and the 1080p definition that works

18/18 runs valid, 0 retries (`docs/reports/campaign_v3_b/`). Three things the campaign table alone could not say:

**A 300 ms spike for 5 s is filtered by placement, not by a fallback** — the spike is injected on the X↔Y leg:

| spike → | e2e p50 | **p90** | max | Z fps | CPU X/Y/Z |
|---|---|---|---|---|---|
| All Cloud | 77.35 ms | **170.70 ms** | 576.7 | 60.0 | 91 / 5 / 65 |
| All Edge | 21.30 | 23.95 | 31.8 | 60.0 | 0 / 88 / 67 |
| client_render | 11.90 | 13.30 | 38.4 | 60.0 | 0 / 6 / 18 |

+93 ms of p90 on All Cloud against **+2.7 ms / +1.4 ms** on the two patterns that never cross that leg — no
mode switch, no recovery window, nothing on that link to lose. (These plans carry no baseline delay event, so
their absolute e2e is the real link and is *not* comparable with campaign v3's 185.80 ms.)

**Offload D/E — the last placement gap — prices a *pixel* crossing per tick**: A,B,C on X and D,E on Y gives
**56.50 ms at 17.1 tick/s** (≈1/RTT, CPU 1/34/29), between All Cloud (60 tick/s at 185.80 ms) and All Edge
(16.80 ms at 60 tick/s). Whatever the latency, a pixel crossing caps the tick rate.

**1080p30 holds 30.0 fps where 1080p60 does not**: 35.30 ms, spread 3.0 %, Z decode 8.8–9.3 + present 2.5 ms,
Y render 3.5 + encode 10.5–10.7 ms (CPU Y 1.04 / Z 0.67 cores). So the 1080p conclusion is precise: **the
codec, not the resolution, is what this rig cannot afford at 60 Hz** — halve the rate and 1080p is comfortable;
remove the codec and 1080p60 runs at 60.0 fps.

#### How heavy can the game get before local rendering stops working? (render load)

A plan field `render_overdraw` draws the scene N times per frame **at the same positions** — identical pixels,
identical state, identical bitrate (a test pins ×4 ≡ ×1), so only raster cost scales. 12 cells × 2 repeats,
24/24 valid (`docs/reports/render_load/`):

| overdraw | client_render: Z ms/frame | Z fps | All Edge: Y ms/frame | Z fps |
|---|---|---|---|---|
| ×1 | 1.9 | 60.0 | 6.9 | 60.0 |
| ×16 | 5.8 | 60.0 | 10.9 | 60.0 |
| **×32** | 10.2 | **60.0** | **18.6** | **56.2** |
| **×64** | **19.9** | **49.4** | **27.4** | **34.7** |

- **The server saturates first, at about half the load**: All Edge leaves 60 fps between ×16 and ×32 because Y
  must render *and* encode in 16.7 ms (encode alone is 5–6 ms); client_render still holds 60.0 fps at ×32 and
  only fails at ×64. So **streaming does not rescue a game that is too heavy for the client** on this testbed —
  it pays for the render again, plus an encode. What streaming buys is the CPU transfer and the
  resolution-independent channel, not a heavier renderer. Reversing the boundary needs the codec off the CPU
  (NVENC/QSV), which is the next cell.
- **Overload degrades in two shapes**: at ×64 All Edge keeps latency bounded (100 ms, loses frames) while
  client_render reaches **2,889 ms** of e2e — the state path has no backpressure, so a slow client falls behind
  instead of dropping. Recorded as the cost next to the latency win.
- `tools/render_load.py` prints the **implied capacity** (`1000 / ms-per-frame`): at ×1 Y's pipeline could
  sustain ≈145 fps, i.e. the rig has ~2.4× headroom over the 60 Hz tick at the shipped load.

#### The official campaign — v2 (measured 2026-12-01, superseded by v3)

X on the lab PC (`100.110.89.20`, Tailscale direct), Y on the home PC, **Z on its own laptop** — the
topology the study is about, not the single-PC development setup. Medium workload, 720p60 both
encoders, X↔Y delayed a fixed **100 ms**, **4 patterns × 5 repeats round-robin**, every row valid and
**no retry across 20 consecutive runs** (reports in `docs/reports/campaign_v2/`):

| pattern | rtt p50 (X↔Y) | rtt_zy p50 | e2e p50 | min–max | e2e − n·rtt | Δ vs All Cloud | p90 | spread |
|---|---|---|---|---|---|---|---|---|
| all_cloud | 161.80 ms | 6.50 ms | **178.65 ms** | 174.70–180.55 | 16.85 ms | +0.00 ms (+0.0%) | 207.30 ms | 3.3 % |
| offload_ab | 141.90 ms | 4.70 ms | 156.80 ms | 154.20–159.70 | 14.80 ms | −21.85 ms (−12.2%) | 162.84 ms | 3.5 % |
| all_edge | (134.40, not paid) | 9.60 ms | **19.70 ms** | 18.20–22.40 | — | **−158.95 ms (−89.0%)** | 23.15 ms | 21.3 % |
| client_render | (134.40, not paid) | 3.30 ms | **9.30 ms** | 7.90–11.30 | 6.00 ms | **−169.35 ms (−94.8%)** | 10.60 ms | 36.6 % |

- **The ranking is unchanged and now has five repeats per row**: All Cloud ≫ Offload A/B > All Edge >
  Client render. Both edge-side patterns win because the 100 ms injection is on the X↔Y leg they never
  cross — it shows in their RTT probe (~134 ms) but not in their latency.
- **`e2e − n·rtt` is flat at 15–17 ms on the cloud rows and 6.0 ms with no codec**: placement buys or
  removes *network legs*; the per-tick pipeline work is what the row quotes separately.
- **The spread grows as the median shrinks** (3.3 % → 36.6 %): at 9 ms a millisecond is 11 % of the
  row, so quote min–median–max, never a single number.
- Campaign **v1** (`docs/reports/campaign_3machine/`, 3 repeats, three patterns, 2026-11-30) measured
  188.10 / 162.00 / 30.20 ms on the same topology. The shape is identical; the absolute edge-side
  numbers track that session's LAN hop (`rtt_zy` was 20–30 ms then, 3–13 ms now), which is why every
  row records it. **v3 supersedes this table** (same ranking, plus the resource columns and two more
  cells); keep v2 only as the "before the resource instrumentation" reference.

#### The ladder: from your own machine up to the cloud (`tools/local_bench.py`, measured)

The same game running entirely on **one machine, no network**, with the same seed, workload, input
pattern and render size (and the same safe-player overlay as the tests). It is what every remote
number is compared against:

| point | what it pays | e2e p50 | over the floor |
|---|---|---|---|
| **local on the client laptop** | nothing — the floor | **0.84 ms** | — |
| Client render (state Y→Z, no codec) | one LAN hop + a 0.8 ms render | 8.00 ms | **+7.16 ms** |
| All Edge | the Y→Z hop + encode + decode | 16.80 ms | **+15.96 ms** |
| All Cloud | the Y→Z hop + the X↔Y WAN leg + codec | 185.80 ms | **+184.96 ms** |

`step ≈0.09 ms + render ≈0.60 ms + present ≈0.20 ms` explains the floor: the game is cheap, so almost
all of every remote number is network — **the game itself is 0.5 % of the All Cloud number**. The
ladder in one line: **0.84 ms local → +7.2 ms with state over the LAN → +16.0 ms with encode + decode
→ +185.0 ms with the WAN leg.** The client laptop (0.84 ms) is slightly faster than the home PC
(0.94 ms windowed / 0.92 ms headless), so no networked number can be blamed on a slow client.
(The rungs are campaign v3 medians; the floor is its own single-machine run, so read the differences as
±1 ms of LAN noise.)
Archived in `docs/reports/local_floor/`; run it anywhere with
`tools/local_bench.py --workload medium --duration 20`.

---

## Branching and releases

Development integrates on `dev` plus short-lived `refactor/<module>` and `feature/<topic>` branches; `main` is stable and tagged. The X/Y/Z split is a **release/packaging** step, not a development branch split. At release time create `release/x`, `release/y`, `release/z` from a stable `main` tag (or generate `dist/x|y|z` bundles); each contains only that node’s entry point and the shared modules it imports. `tests/`, `tools/`, `docs/`, `AGENTS.md` and `sync.txt` stay on `dev`/`main`. Details: [docs/References/branches.md](docs/References/branches.md).

---

## Configuration

### Gameplay configuration

Gameplay values live in `game_config.json` and are loaded by `game/settings.py`. Start Z and press
**C** (or click **GAME CONFIG**) to open the visual editor. Changes are saved immediately, shown
on the dashboard, and applied on the next game start.

The editor groups settings by **World**, **Player**, **Bot**, **Obstacle**, **Effects** and the
selected **Profile**. Use Up/Down to select, Left/Right to change (Shift = 5x), 1/2/3 to edit a
workload profile, `S` to save, `R` to reload, `D` to make the current profile the default, and Esc
to return. Out-of-range values are clamped; missing values fall back to defaults. The `start`
message carries the config to Y and X, so all three tiers use the same values.

### Network and streaming configuration

Network and streaming tunables live in `common/config.py`:

| Constant | Env var | Default | Meaning |
|----------|---------|---------|---------|
| `X_HOST` | `FYP_X_HOST` | `0.0.0.0` | interface Cloud X binds |
| `Y_HOST` | `FYP_Y_HOST` | `0.0.0.0` | interface Middle Y binds |
| `X_IP` | `FYP_X_IP` | `127.0.0.1` | address Middle Y dials (Cloud X) |
| `Y_IP` | `FYP_Y_IP` | `127.0.0.1` | address End Z and the dashboard dial (Middle Y) |
| `X_PORT` | `FYP_X_PORT` | `8001` | port Cloud X listens on for Y |
| `Y_PORT_Z` | `FYP_Y_PORT_Z` | `8000` | port Middle Y listens on for Z |
| `Y_PORT_DASH` | `FYP_Y_PORT_DASH` | `8002` | dashboard/test port on Middle Y |
| `PING_INTERVAL`, `PING_TIMEOUT` | `FYP_PING_INTERVAL`, `FYP_PING_TIMEOUT` | `15`, `15` | WebSocket keepalive (s) |
| `RECONNECT_S` | — | `2.0` | wait before re-dialling a lost peer |
| `TICK_RATE` | — | `60` | simulation ticks per second |
| `X_STREAM_EVERY` | `FYP_X_STREAM_EVERY` | `1` | X renders every Nth tick (1 → 60 fps). **Z must match** |
| `Y_STREAM_EVERY` | `FYP_Y_STREAM_EVERY` | `2` | Y renders every Nth tick (30 fps). **Z must match** |
| `WIN_MODE`, `WIN_W`, `WIN_H` | `FYP_WIN_SIZE` | `auto` | window policy on Z: `auto` follows the stream (no client-side scaling), `fit` clamps to Z's desktop, `WxH` fixes the window and scales every frame |
| `X_SIZE` | `FYP_X_SIZE` | `1280x720` | Cloud X capture size |
| `X_QUALITY` | `FYP_X_QUALITY` | `80` | Cloud X JPEG quality |
| `X_CODEC`, `X_ENCODER` | `FYP_X_CODEC`, `FYP_X_ENCODER` | `h264`, `libx264` | stream codec and encoder |
| `X_BITRATE` | `FYP_X_BITRATE` | `4000000` | target H.264 bitrate (4 Mbps) |
| `X_GOP` | `FYP_X_GOP` | `120` | keyframe interval; scene-cut IDRs disabled |
| `X_INTRA_REFRESH` | `FYP_X_INTRA_REFRESH` | off | no periodic IDR; **set the same value on Z** |
| `RENDERER` | `FYP_RENDERER` | `cpu` | opt-in `gpu` selects the Hybrid 2A+2B ModernGL shader in `game/render_gpu.py` (with automatic CPU fallback) |
| `GPU_QUALITY` | `FYP_GPU_QUALITY` | `medium` | baseline shader tier (`low`/`medium`/`high`/`ultra`); `render_overdraw` escalates dynamically |
| `ASYNC_ENCODE` | `FYP_ASYNC_ENCODE` | `0` | opt-in (`1`) offloads Cloud X H.264 encoding onto a 1-worker thread pool |
| `Y_SIZE` | `FYP_Y_SIZE` | `960x540` | Edge Y capture size |
| `Y_QUALITY` | `FYP_Y_QUALITY` | `55` | Edge Y JPEG quality |
| `Y_CODEC`, `Y_ENCODER` | `FYP_Y_CODEC`, `FYP_Y_ENCODER` | `h264`, `libx264` | fallback stream codec/encoder |
| `Y_BITRATE` | `FYP_Y_BITRATE` | `2000000` | Edge H.264 bitrate |
| `Y_GOP` | `FYP_Y_GOP` | `10` | Edge keyframe interval |
| — | `FYP_VIDEO_SIZE`, `FYP_VIDEO_FPS` | unset | campaign freeze: overrides every plan's `x_video`/`y_video` (e.g. `1280x720`, `30`), so a whole matrix shares one video setting; recorded in `video_applied`/`video_applied_y` |
| — | `SDL_VIDEODRIVER` | unset | set to `dummy` for headless CI runs (`run_local_gpu.cmd` clears it for live windows) |
| `HIGH_MS` | `FYP_HIGH_MS` | `80` | RTT above which a sample is “bad” (X → Y) |
| `LOW_MS` | `FYP_LOW_MS` | `50` | RTT below which recovery can begin (Y → X) |
| `BAD_COUNT` | `FYP_BAD_COUNT` | `3` | consecutive bad samples before switching to Y |
| `RECOVER_S` | `FYP_RECOVER_S` | `3.0` | seconds below `LOW_MS` before returning to X |
| `Z_INPUT_HZ` | `FYP_Z_INPUT_HZ` | `120` | Z input sampling rate |
| `Z_PING_EVERY` | `FYP_Z_PING_EVERY` | `6` | every Nth input carries a Z↔Y probe |
| — | `FYP_TEST` | unset | Z test mode (`1`); waits for Y commands |
| — | `FYP_GAME_CONFIG` | unset | path to an alternate game config (test immortality) |

### Tune for your network

`HIGH_MS`/`LOW_MS` are calibrated for a healthy LAN (sub-millisecond RTT), where the mode changes
only when the slider injects delay. **Every deployment has a different baseline**, so measure it
before a run:

1. Start X and Y with the dashboard slider at `0`.
2. Watch `rtt_ms` on the dashboard or in `logs/log_y.csv` for ~30 s.
3. Set thresholds above that baseline:

   ```powershell
   $env:FYP_HIGH_MS   = "<baseline + 35>"
   $env:FYP_LOW_MS    = "<baseline + 15>"
   $env:FYP_RECOVER_S = "3.0"
   ```

   Use the same values on every run so results are comparable.

On a LAN the baseline is typically 1–5 ms. On Tailscale it may be 20–80 ms; if
`tailscale ping <peer>` reports `via DERP`, expect the higher end and set both thresholds above it.
Otherwise Y may sit in fallback permanently or flap. The same applies to
`FYP_BAD_COUNT` (require a longer bad streak on a noisy link).

---

## Output & Logs

All three tiers write into **`logs/`** (git-ignored except `.gitkeep`); files are truncated on each
start. `logs/reports/<id>/` holds one folder per test run (report `.json`, `.csv` and the graph
`.png`; older flat `logs/reports/<id>.json` files still load); `logs/raw/` holds archived
historical logs.

`logs/log_x.csv` — written by Cloud X for every rendered frame:

| Column | Meaning |
|--------|---------|
| `unix_time` | wall-clock timestamp of the render |
| `tick` | game tick in the frame header |
| `seq` | input sequence in the frame header |
| `codec` | `h264` or `jpeg` |
| `key` | `1` for an IDR/keyframe |
| `encode_ms` | render + encode time |
| `frame_bytes` | encoded payload size |

`logs/log_y.csv` — written by Middle Y every 0.2 s:

| Column | Meaning |
|--------|---------|
| `unix_time` | wall-clock timestamp |
| `mode` | active tier (`X` or `Y`) |
| `rtt_ms` | smoothed X↔Y RTT |
| `injected_delay_ms` | current injected X↔Y delay |
| `e2e_ms_from_Z` | last input→display latency reported by Z |
| `rtt_zy_ms_from_Z` | Z↔Y RTT reported by Z |
| `x_link` | `1` while the WebSocket to X is up |

`logs/log_z.csv` — written by End Z for every displayed frame matching an input:

| Column | Meaning |
|--------|---------|
| `unix_time` | wall-clock timestamp of display |
| `source` | tier that produced the frame (`X`/`Y`) |
| `codec` | `h264` or `jpeg` |
| `tick` | game tick carried in the frame header |
| `first` | `1` for the first frame for this input seq |
| `e2e_ms` | input→display latency |
| `decode_ms` | decode time (H.264, off the event loop) |
| `rtt_zy_ms` | current Z↔Y RTT |

Use only `first=1` rows for latency statistics; repeats for the same input would inflate p50. The
`e2e_ms` sent to Y and shown on the dashboard is updated only on `first=1` frames. Y flushes on
every sample; Z flushes every 30 frames.

Test reports (`logs/reports/<id>/` with `.json` + `.csv` + the graph `.png`) contain the plan,
environment, events, 5 Hz samples and the p50/p90/p99/max summary; see
[docs/test-panel.md](docs/test-panel.md).

---

## Verification

### Determinism / resync

Run on **both** Cloud X and Middle Y:

```powershell
.\venv\Scripts\python.exe selftest.py
```

It plays a fixed 3000-tick script, performs a JSON round-trip and restore on a differently-seeded
instance, and prints:

```
host: <machine> | <OS build>
python <ver> | pygame <ver> | pillow <ver> | websockets <ver>
ticks 3000 score <n> deaths <n> hash <md5>
resync OK
render bytes: <X bytes> (X) <Y bytes> (Y)
```

The **hash must be identical on both machines** and `resync OK` must be printed. Compare the
version lines too: a different Python version is the most likely reason for a mismatch.

### Unit tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

Covers the game core (including the `step_a`/`step_b`/`step_c` splits), config clamping,
snapshot/restore determinism, test-plan validation/timeline (including delay-window overlap),
report writing and per-run folders, the graph geometry, the panel model and the WS3.5
placement/chain model with its flow-control gate, the X↔Y RTT probe and the per-tier video
settings (`stream_every`, size/fps blocks, dashboard command), the client window policy
(`auto`/`fit`/`fixed`), the WAN-free exemption of the `rtt 0` gate, the per-tier resource sampler and
the "a run reports its own numbers" cache rules (285 tests).
`tools/check_plans.py` loads and
validates every bundled plan, so a plan-schema change cannot silently break
`tools/plans/*.json`.

### Test runner

```powershell
.\venv\Scripts\python.exe tools\test_cli.py `
    --y ws://127.0.0.1:8002 --plan tools\plans\ws2_1_smoke.json
```

### X capacity check

Start X alone, play for a minute, then inspect `logs/log_x.csv`: `encode_ms` is render+encode,
`frame_bytes` the encoded size, and `key` marks IDRs. On the reference machine (libx264 ultrafast,
GOP 120, VBV) render+encode is **~5–6 ms** at 720p/60, average bitrate **~3–4 Mbps**, and
keyframes are **~100–120 KB**.

A keyframe must fit the uplink's burst budget: 120 KB at 20 Mbps is ~48 ms, which is the periodic
hitch. GOP 120 makes those bursts rare (0.5/s); `FYP_X_INTRA_REFRESH=1` on X and Z removes them
entirely (max frame ~20–50 KB).

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `X link down (ConnectionRefusedError ...)` on Y | X not running, wrong `FYP_X_IP`, wrong port, or firewall | Start X; `Test-NetConnection <X_ADDRESS> -Port 8001` from Y; add the inbound rule |
| Z shows `reconnecting to Y ...` | Y not running or port 8000 blocked | Start Y; `Test-NetConnection <Y_ADDRESS> -Port 8000` from Z |
| Dashboard says `disconnected - retrying` | Wrong address in `?ip=`, or port 8002 blocked | Re-open with `web/dashboard.html?ip=<Y_DASHBOARD_ADDRESS>`; check the Y firewall rule |
| Dashboard opens but stays `connecting` | Y not running, wrong address, or 8002 blocked | Run `Get-NetTCPConnection -LocalPort 8002 -State Listen` on Y; retry with `?ip=127.0.0.1` |
| `selftest.py` hashes differ | Different Python versions on X and Y (most likely), or a modified `common/game.py` | Install the same 3.13.x and the pinned `requirements.txt` on both, then re-run |
| Mode never switches when the slider moves | Slider on a dashboard attached to a different Y, or X link is down | Check the dashboard's `Cloud X link` field; edit `HIGH_MS`/`LOW_MS` only for a high real baseline |
| The startup banner shows a `10.x` address | A full-tunnel VPN owns the default route | Quit the full-tunnel VPN, then restart the tier. A `100.x` address is normal when Tailscale is connected. |
| `OSError: [WinError 10048]` (port in use) | Another instance or another app holds the port | `Get-NetTCPConnection -LocalPort 8001 -State Listen`, stop that process |
| **Two Ys or two Zs are running** | Duplicate launchers (or stale processes) share the dashboard/game state | `Get-CimInstance Win32_Process -Filter "Name='python.exe'"` → kill all but **one** Y and **one** Z; `run_local.cmd` also clears stale FYP processes |
| Z window never appears, but the terminal is running | `SDL_VIDEODRIVER=dummy` inherited from a test shell, or an old X/Y holds the ports | Re-run `run_local.cmd`; for a manual Z start, `set SDL_VIDEODRIVER=` first |
| Frame rate drops, `encode_ms` above ~16 ms in `logs/log_x.csv` | X render+encode is the bottleneck | Set `X_STREAM_EVERY=2` (30 fps) **on X and Z**, or lower `X_SIZE`/`X_QUALITY` |
| Z shows ~3 fps or only keyframes in `EDGE Y` | `FYP_Y_STREAM_EVERY` differs between Y and Z | Use the same `FYP_Y_STREAM_EVERY` (and `FYP_X_STREAM_EVERY`) on the sender and Z |
| Periodic 50 fps hitch / latency spike every ~2 s | A 100–120 KB keyframe burst exceeds the uplink budget | Keep GOP 120 + VBV, try `FYP_X_SIZE=960x540`, or `FYP_X_INTRA_REFRESH=1` on **X and Z** |
| Intra-refresh: Z freezes after a gap | Z is not started with `FYP_X_INTRA_REFRESH=1` | Restart Z with the same value as X |
| Many X↔Y switches with a ~30 ms baseline | Default 80/50 thresholds are too tight for a WAN | Calibrate `FYP_HIGH_MS` ≈ p50 + 35, `FYP_LOW_MS` ≈ p50 + 15, raise `FYP_BAD_COUNT` |
| `test_start` replies “no End Z is connected” | Z not in test mode / not connected | Start Z with `FYP_TEST=1`; check Y’s `Z connected` |
| Z’s `z_fps` collapses and `e2e` jumps to ~1 s after a resolution change | Z’s window is fixed at another size, so every frame is software-scaled on the client | `FYP_WIN_SIZE=auto` (the default) or press **Apply Z** with `auto`; `fit` for a small screen |
| Test pauses immediately / no frames | Duplicate Y/Z processes or a paused runner | Kill duplicates; check `state["test"]["state"]`; resume from the panel |
| Report has no X encode | WS2.3 X `stats` not implemented yet | Expected in WS2.1/2.2; use `logs/log_x.csv` |
| Report `duration_s` > plan duration | Wall time includes warm-up and pauses | Compare `plan.duration_s` with sample `t` |

Keep the machines awake for the demo (`powercfg /change standby-timeout-ac 0`) and, if you merge
`logs/log_y.csv` with `logs/log_z.csv` by `unix_time`, synchronise the clocks (`w32tm /resync`).
The `rtt_ms` and `e2e_ms` columns are measured inside one process and do not depend on clock sync.

---

## Known Limitations

- **TCP transport.** All traffic is WebSocket over TCP. The simulator models *constant* one-way
  delay only — there is no packet loss, reordering or jitter, and a stalled TCP segment stalls
  every later frame (head-of-line blocking). A production cloud-gaming stack would use UDP/WebRTC.
- **Control shares the frame socket.** A test's `start`/`stop` and the client's input messages travel
  on the same WebSocket as the video, so a saturated client delays *test control* as well as frames
  (that is why the start handshake holds the stream and re-sends once). Out-of-band signalling is
  future work.
- **The client's own scaling is part of the pipeline.** A window smaller than the stream is a real
  cost (Z spends ~8–10 ms per 1080p frame scaling to 720p), so `FYP_WIN_SIZE=auto` is the default
  and the applied window is recorded in `environment.z_display`; a fixed window is kept only for
  deliberate "limited client" experiments.
- **Measured RTT includes X's own processing.** The `ping` is answered from the same loop that
  renders frames, so a busy X inflates `rtt_ms`. This is realistic “cloud lag”, but it is not
  network-only. (Until 2026-11-30 nothing answered it at all — X replied `pong` only to a `pong`
  request, while Y sends `ping` — so every older report shows `rtt 0.0`; `tests/test_net.py`
  now pins the contract.)
- **Lock-step replay.** X advances only on inputs forwarded by Y, so in `CLOUD X` mode the frame Z
  displays corresponds to a state roughly one RTT old. Switching back from `EDGE Y` can therefore
  show a brief rewind.
- **Injection point.** The dashboard slider and the test timeline delay only the X↔Y leg — exactly
  the cloud leg the edge tier is meant to hide; the Z↔Y hop is untouched.
- **One game, one input.** Multiple Z clients can watch, but they share a single input state and
  there is one game instance per Y.
- **Encoding settings.** X and Y use H.264 at a target bitrate/GOP with JPEG fallback; there is no
  adaptive bitrate or congestion control. X uses a VBV buffer (0.5 s), no scene-cut IDRs, and
  optionally intra-refresh. A dropped frame is repaired by the next keyframe, or sooner when Z
  requests an IDR. WS2.3 can switch GOP/resolution/intra-refresh at runtime, but the *choice* is
  still manual (panel/plan).
- **Task-level placement is implemented for A–E.** All Cloud (WS3.1), Offload A/B (WS3.2),
  All Edge (WS3.3) and any custom A–E chain (WS3.5) run and are measured; L stays pinned to X and
  U is local to Z by rule. `F`–`K`/`M`–`T` splits are reserved, B has no pathfinding, and every
  pattern so far was validated on loopback — the WAN numbers are still being collected (WS4.2),
  which is where the crossings show their real RTT cost. `mode` remains the legacy whole-pipeline
  fallback and is independent of `placement`.
- **Mixed builds across tiers are the main operational risk.** WS3.5 changed *both* gateways and
  Z's frame handling, so all three tiers must run the same commit. Y now stamps its build
  (`Y_BUILD`) in `{"t":"version"}` and X stamps `X_BUILD` in every `placement_ok`; if a stale X
  accepts a custom table without confirming chain support, Y prints a warning and the panel's
  `chain (WS3.5)` line shows it instead of quietly running the chain on one tier.
- **Leaderboard / U.** L is a SQLite file on X and U renders the ranked table on Z (WS3.4).
  Test runs are stored too, tagged `source: test`, so filter them out for a player-only table.
- **Test panel UI.** WS2.1 (protocol/CLI) and WS2.2 (Tk panel) both exist; the CLI stays the
  scriptable path, the panel the interactive one. Neither renders video itself — watch Z's window
  or the browser dashboard.
- **WS1.1 archive (historical).** A0/A1/A2 (GOP30 vs GOP120 vs 540p on the old X) are only reproducible with
  the old `4f189b9` code. The current lab X is at `cda0f52` (WS1.2); WS1.3 post-fix verification is complete (`20261123-153034`); the current RTT is higher, so a repeat is queued.
  The `logs/raw/phaseA_*` folder names are historical; `docs/References/roadmap.md` maps them.

---

## Documentation

- [docs/test-panel.md](docs/test-panel.md) — test protocol, plan/report schema, WS2.2/WS2.3 plan.
- [docs/reports/](docs/reports/) — the archived comparison tables (`.md` + `.csv`) for presets and
  chains, with report ids, the plans that produced them, how to regenerate them and which to quote.
- [docs/References/roadmap.md](docs/References/roadmap.md) — workstreams, milestone status, and next steps.
- [docs/References/branches.md](docs/References/branches.md) — branch model (`dev`/`main`/`refactor/*`/`release/*`) and node bundles.
- [docs/notes/latency-notes.md](docs/notes/latency-notes.md) — Wi-Fi/client-isolation/DERP findings and threshold calibration.
- [docs/References/context.md](docs/References/context.md) — current topology, machines, and verified baseline.
- [docs/References/commands.md](docs/References/commands.md) — setup/run/test commands.
- [docs/References/placement.md](docs/References/placement.md) — folder rules and root-file policy.
- [docs/References/refactoring.md](docs/References/refactoring.md) — structural refactoring guardrails and dataset separation rules.
- [docs/References/sync.md](docs/References/sync.md) — sync entry format (`AGENTS.md` holds the inlined plan, notification, and research rules).
- [docs/archive/GAME_MVP_PLAN.md](docs/archive/GAME_MVP_PLAN.md) — historical milestone plan.
- `AGENTS.md` — root agent instructions, tiered test commands, 3-tier boundaries, and reference index.
- `sync.txt` — live cross-tier handoff log (root; updated by the machines).

---

## License

Academic research project — provided as-is for educational use.







