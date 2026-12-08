# Roadmap, Schedule and Workstreams

Status: `2026-12-08` (**`dev` @ `4e0505d`**). Software baseline workstreams **WS0–WS5 and the complete 81/81 design matrix are finished and archived**. Remaining work before the **Jan 7 FYP submission** is structural refactoring, optional controlled A/B optimization/GPU experiments, and final report writing.

## Naming

- Workstreams: **WS0 Foundation**, **WS1 System performance**, **WS2 Test tooling**, **WS3 Task placement**, **WS3.5 Free placement**, **WS4 Validation & reporting**, **WS5 Test method & matrix**.
- Historical tags on `main`/`dev`: `v0.4-ws2.2`, `v0.5-ws3.5`, `v0.5.1-ws4.2`, `v0.5.2-ws4.2`, `v0.6-campaign`, `v0.7-ws5`, `v0.7.4-ws5`.

## Milestone Status

| State | Item | Outcome / Exit Criterion |
|---|---|---|
| **Done** | **WS0 Foundation** | Task-oriented game core (`A–E`), menus/overlays, 3-tier `X → Y → Z` pipeline |
| **Done** | **WS1 Performance** | A0/A1/A2 codec baselines, keyframe fix, post-fix verification, in-band RTT probe |
| **Done** | **WS2 Test tooling** | `test_cli.py`, modular `tools/panel/` Tk panel, X runtime `video`/`stats` control |
| **Done** | **WS3.1–3.4 Placement & L/U** | `All Cloud`, `Offload A/B`, `All Edge`, safe HP overlay, SQLite `L` + `U` screen |
| **Done** | **WS3.5 Free placement** | Generic `A–E` stage chains, `FlowGate` (`1/RTT`, 0 backwards), JPEG/raw pixels, build guard |
| **Done** | **WS4 / WS5 Methodology & 81/81 Matrix** | `client_render`, per-tier CPU/RSS/decode resources, `render_load`/`client_load` sweeps, HW codec falsification, `tools/audit_session.py`, RTT drain guard, **`81/81` required cells measured** (`docs/tests_result.md`) |
| **Next** | **Structural Refactoring** | Split monolithic `y_gateway.py` / `x_server.py` / `z_client.py` cleanly per `docs/References/refactoring.md`, keeping behavior & `selftest.py` hash identical + 12-run equivalence spot-check |
| **Optional** | **Post-Baseline A/B Arms** | Async `x_server` frame emit (fixing 1080p60 event-loop starvation) and/or ModernGL GPU stage-`D` renderer (`game/render_gpu.py`) — archived strictly in `KEPT`, never pooled into `81/81` |
| **Now → Jan 7** | **Final FYP Report & Release** | Draft/polish report (`docs/report-draft/`), final `dev` → `main` merge & submission tag |

## Old -> New Naming Map (Historical Reference)

| Old name | Current WS name |
|---|---|
| Milestone 1 / 2 | **WS0.1 / WS0.2** |
| Phase A (`logs/raw/phaseA_*`) | **WS1.1 Baseline** (`A0`/`A1`/`A2` are video presets) |
| Phase B | **WS1.2 Keyframe fix** + **WS1.3 Post-fix** |
| Phase 1 / 2 / 3 | **WS2.1 CLI** / **WS2.2 Tk panel** / **WS2.3 X runtime** |
| Milestones 3–5 / 6 | **WS3.1–3.4** / **WS3.5** |
| Final report / archive | **WS4.1–4.3** / **WS5** |

Historical filenames (`logs/raw/phaseA_*`, `docs/archive/GAME_MVP_PLAN.md`, old `sync.txt` entries) keep their original labels so archived evidence remains traceable.
