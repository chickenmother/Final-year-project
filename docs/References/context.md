# Project Context

## Architecture & Topology

- **Pipeline**: `Cloud X` (`x_server.py`) → `Edge Y` (`y_gateway.py`) → `Client Z` (`z_client.py`). Input travels `Z → Y → X`; video/state flows `X → Y → Z`.
- **Task model**: `A–E` (`sim`, `AI/bots`, `hit/damage`, `render`, `encode`) run as presets (`All Cloud`, `Offload A/B`, `All Edge`, `client_render`, `legacy`) or custom `A–E` stage chains (`common/placement.py`, `common/pipeline.py`). `L` (SQLite leaderboard) is pinned to X; `U` (menus/HUD) is local to Z.

## Machines (Tailscale / LAN)

| Machine | Hostname | Typical Role | Address / Specs |
|---|---|---|---|
| Lab desktop | `matslabsungky` | **X** (Cloud) | `100.110.89.20` (Tailscale direct ~32 ms RTT, 12 CPUs, GTX 1070) |
| Home desktop | `chicken-mother` | **Y** (Middle Edge, dev host) | Tailscale ~32 ms to X; LAN to Z (16 CPUs, RTX 2070 SUPER) |
| Laptop 2 | `pc23-148d` | **Z** (End Client) | LAN to Y (8 CPUs, Intel Iris Xe) |
| Laptop 1 | `andoryuuuspc` | Alternate Y or Z | Portable test host |

One Y (`8000` Z, `8002` dashboard/test) and one Z at a time; X listens on `8001`. Start commands and `FYP_*` env vars live in `docs/References/commands.md`.

## Current Verified Baseline (`2026-12-08`)

- **Branch / commit**: `dev` @ `4e0505d` (`AGENTS.md` / reference refresh staged locally).
- **81/81 Design Coverage Complete**: all **81 of 81** required matrix cells measured (`13` `client render` cells waived in `tools/plans/design.json`) across `session_20261206/` (`131` runs) and the matched supplementary sessions (`condition_cross_20261207/`, `resolution_switch/`, `tier2_1080p60_capacity/`, `probe_1080p_capacity/`, `tier0_1080p30_baseline/`, `tier3_real_link/`, `tier4_spikes/`).
- **Automated gates**: `unittest` **446/446 OK**, `selftest.py` deterministic hash `30f043222e75fabf0ec80d2cd7edf6df`, `tools/results_sheet.py --check` OK, `tools/coverage.py` `81/81` exit `0`.
- **Rerun hygiene**: `tools/run_matrix.py --drain-rtt-ms 100` waits for X↔Y RTT `< 100 ms` between overloaded `1080p60` runs, eliminating earlier inter-run backlog carry-over (`audit_session.py` exit `0`, 0 not-quotable rows across all 138 newly archived runs).

## Where History Lives

Do **not** append chronological logs here — check:
- `docs/tests_result.md` — current results & analysis across all 81 cells
- `docs/test_history.md` — dataset changelog & audit comparisons
- `sync.txt` (read tail only) — chronological change & handoff log
