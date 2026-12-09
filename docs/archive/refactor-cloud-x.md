# Refactor `x_server.py` into Modular `Cloud_X/` Package

- **Issue**: #12
- **Branch**: `refactor/cloud-x` (target: `dev`)

## Goal
Split monolithic `x_server.py` (713 lines) into a modular `Cloud_X/` package (`state.py`, `video.py`, `chain.py`, `handlers.py`) with explicit `ServerContext` and `SessionState` containers while preserving exact wire protocols (`X_BUILD = "ws3.5"`), report/telemetry schemas, and `selftest.py` hash (`30f043222e75fabf0ec80d2cd7edf6df`).

## Files to change
- `Cloud_X/__init__.py` — package exports
- `Cloud_X/state.py` — `X_BUILD`, `ServerContext`, `SessionState`, `x_size`, `send_summary`, `encoder_name`, `log_frame`, `reset_run_resources`
- `Cloud_X/video.py` — `apply_video`, `emit_frame`, `emit_pixels`
- `Cloud_X/chain.py` — `run_chain`, `handle_stage_message`
- `Cloud_X/handlers.py` — `build_stats_payload`, `handle_placement`, `handle_task_leaderboard`, `handle_x_message`, `handler`
- `x_server.py` — thin entry point (`main()`, `if __name__ == "__main__":`) and compatibility facade exports
- `tests/test_cloud_x_core.py`, `tests/test_cloud_x_chain.py`, `tests/test_cloud_x_handlers.py`
- `README.md` & `sync.txt`

## Steps
1. **Stage 0 (Setup)**: Open Issue #12, send Discord `impl-start`, branch `refactor/cloud-x` from `dev`, add this plan.
2. **Stage 1 (`state` & `video`)**: Extract `Cloud_X/state.py` and `Cloud_X/video.py`, wire `x_server.py`, add `tests/test_cloud_x_core.py`, commit & push.
3. **Stage 2 (`chain`)**: Extract `Cloud_X/chain.py`, wire `x_server.py`, add `tests/test_cloud_x_chain.py`, commit & push.
4. **Stage 3 (`handlers` & facade)**: Extract `Cloud_X/handlers.py`, reduce `x_server.py` to thin entry point/facade, add `tests/test_cloud_x_handlers.py`, commit & push.
5. **Stage 4 (E2E Smoke, Docs, Sync)**: Verify isolated `8010–8012` smoke test (`demo_plan`), update `README.md` and `sync.txt`, run final verification suite, commit & push, send Discord `impl-done`, ask permission before opening PR.

## Validation
- `.\venv\Scripts\python.exe -m unittest discover -s tests -q`
- `.\venv\Scripts\python.exe selftest.py` (`30f043222e75fabf0ec80d2cd7edf6df`)
- `.\venv\Scripts\python.exe tools\results_sheet.py --check`
- Isolated `8010–8012` E2E smoke test exercising refactored `Cloud_X/`, `Edge_Y/`, and `Client_Z/`
- `git diff --check`

## Risks / rollback
- **Risk**: Subtle state drift when extracting nested `handler(ws)` closures (`out`, `send`, `run_chain`, `emit_frame`) or breaking pinned Lab X expectations if wire keys changed.
- **Mitigation**: Keep `X_BUILD = "ws3.5"` and all JSON/binary formats byte-identical, cover every extracted function with unit tests, keep compatibility re-exports on `x_server.py`, and verify end-to-end on isolated `8010–8012`.
- **Rollback**: Revert individual stage commits on `refactor/cloud-x` or abandon the branch before PR merge into `dev`.
