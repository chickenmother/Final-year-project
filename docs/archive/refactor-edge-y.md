# Refactor `y_gateway.py` into Modular `Edge_Y/` Package

- **Issue**: #8
- **Branch**: `refactor/edge-y` (target: `dev`)

## Goal
Split monolithic `y_gateway.py` (2,105 lines) into a cohesive `Edge_Y/` package with explicit `GatewayContext` state injection while preserving exact wire protocols, report JSON/CSV schemas, and `game/simulation.py` physics/RNG (`selftest.py` hash `30f043222e75fabf0ec80d2cd7edf6df`).

## Files to change
- `Edge_Y/__init__.py` — package exports
- `Edge_Y/state.py` — constants, `GatewayContext`, and pure/state metric/window/config helpers
- `Edge_Y/transport.py` — `DelayLine` and X/Y/Z transport helpers (`broadcast`, `send_caps`, `send_stream`, `send_x_control`, `z_sender`, `submit_score`, etc.)
- `Edge_Y/stream.py` — mode failover/recovery, H.264/JPEG frame encoding, offload pixels, `apply_y_video`
- `Edge_Y/chain.py` — task stage chain execution (`chain_tick`, `run_chain`, `apply_stage`, `forward_chain`, `on_chain_game_over`)
- `Edge_Y/runner.py` — `TestRunner` lifecycle, scheduling, sampling, report writer
- `Edge_Y/handlers.py` — `on_x_msg`, `tick_loop`, `ping_loop`, `z_handler`, `dash_handler`, `x_session`
- `y_gateway.py` — thin entry point (`main`, `if __name__ == "__main__":`) and backward-compatible facade exports
- `tests/test_edge_y_core.py`, `tests/test_edge_y_stream_chain.py`, `tests/test_edge_y_runner_handlers.py`, `tests/test_testplan.py`
- `sync.txt` (and `README.md` if top-level module layout is listed)

## Steps
1. **Stage 0 (Setup)**: Open Issue #8, send Discord `impl-start`, branch `refactor/edge-y`, add this plan.
2. **Stage 1 (`state` & `transport`)**: Extract `GatewayContext` + helpers and `DelayLine` + transport helpers; add `tests/test_edge_y_core.py`; commit & push.
3. **Stage 2 (`stream` & `chain`)**: Extract streaming/video/mode helpers and chain execution helpers; add `tests/test_edge_y_stream_chain.py`; commit & push.
4. **Stage 3 (`runner`, `handlers`, facade)**: Extract `TestRunner` and WebSocket/tick handlers, reduce `y_gateway.py` to thin entry point with `if __name__ == "__main__":`, update `tests/test_testplan.py`, add `tests/test_edge_y_runner_handlers.py`; commit & push.
5. **Stage 4 (E2E Smoke, Sync, Finish)**: Verify isolated `8010–8012` smoke stack (`demo_plan()` via `tools/test_cli.py`), update `sync.txt`, run full verification suite, commit & push, send Discord `impl-done`, ask permission before opening PR.

## Validation
- `.\venv\Scripts\python.exe -m unittest discover -s tests -v`
- `.\venv\Scripts\python.exe selftest.py` (`30f043222e75fabf0ec80d2cd7edf6df`)
- `.\venv\Scripts\python.exe tools\results_sheet.py --check`
- Isolated-port (`8010–8012`) E2E smoke test with `x_server.py`, `y_gateway.py`, `z_client.py` (`FYP_TEST=1`), and `tools/test_cli.py`
- `git diff --check`

## Risks / rollback
- **Risk**: Subtle divergence from global-variable mutation order in `y_gateway.py` or breaking `tests/test_testplan.py` AST inspection of `TestRunner`.
- **Mitigation**: Keep `GatewayContext` fields identical to existing globals, cover every extracted function with unit tests, keep compatibility re-exports on `y_gateway.py`, update `tests/test_testplan.py` cleanly, and verify live via isolated `8010–8012` smoke run.
- **Rollback**: Each stage is a standalone Conventional Commit on `refactor/edge-y`; revert a commit or drop the branch before squash-merge into `dev`.
