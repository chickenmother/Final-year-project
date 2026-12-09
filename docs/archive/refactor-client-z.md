# Refactor `z_client.py` into Modular `Client_Z/` Package

- **Issue**: #10
- **Branch**: `refactor/client-z` (target: `dev`)

## Goal
Split monolithic `z_client.py` (781 lines) into a modular `Client_Z/` package with explicit `ClientContext`, `PainterState`, and `DecoderState` containers while preserving exact wire protocols, display policies, telemetry keys, UI flows, and `selftest.py` hash (`30f043222e75fabf0ec80d2cd7edf6df`).

## Files to change
- `Client_Z/__init__.py` — package exports
- `Client_Z/state.py` — `KEYMAP`, `ClientContext`, `PainterState`, resource/foreground/display-policy/latency helpers
- `Client_Z/display.py` — window policy sizing (`apply_display`), HUD/FPS rendering (`paint_frame`, `format_overlay_text`), event pumping (`pump_events`), idle banner loop
- `Client_Z/decoder.py` — `DecoderState`, `is_tick_jump`, `decode_h264_frame`, `decode_jpeg_frame`, `present_client_state`
- `Client_Z/session.py` — `fetch_leaderboard`, `build_input_message`, `handle_control_message`, `input_loop`, `receiver_loop`, `run_session`, `run_test_mode`, `run_interactive_mode`
- `z_client.py` — thin entry point (`main()`, `if __name__ == "__main__":`) and backward-compatible facade exports
- `tests/test_client_z_core.py`, `tests/test_client_z_decoder.py`, `tests/test_client_z_session.py`
- `README.md` & `sync.txt`

## Steps
1. **Stage 0 (Setup)**: Close #8, open Issue #10, send Discord `impl-start`, branch `refactor/client-z` from `dev`, add this plan.
2. **Stage 1 (`state` & `display`)**: Extract `Client_Z/state.py` and `Client_Z/display.py`, wire `z_client.py`, add `tests/test_client_z_core.py`, commit & push.
3. **Stage 2 (`decoder`)**: Extract `Client_Z/decoder.py`, wire `z_client.py`, add `tests/test_client_z_decoder.py`, commit & push.
4. **Stage 3 (`session` & facade)**: Extract `Client_Z/session.py`, reduce `z_client.py` to thin entry point/facade, add `tests/test_client_z_session.py`, commit & push.
5. **Stage 4 (E2E Smoke, Docs, Sync)**: Run isolated `8010–8012` smoke test (`demo_plan`), update `README.md` and `sync.txt`, verify full test suite + `selftest.py`, commit & push, send Discord `impl-done`, ask permission before opening PR.

## Validation
- `.\venv\Scripts\python.exe -m unittest discover -s tests -q`
- `.\venv\Scripts\python.exe selftest.py` (`30f043222e75fabf0ec80d2cd7edf6df`)
- `.\venv\Scripts\python.exe tools\results_sheet.py --check`
- Isolated `8010–8012` E2E smoke test with `tools/test_cli.py` and headless `z_client.py`
- `git diff --check`

## Risks / rollback
- **Risk**: Headless pygame tests or display/WM checks failing on systems without a physical monitor; closure state mutations subtly drifting when moved into `ClientContext`.
- **Mitigation**: Guard pygame surface/display tests with `SDL_VIDEODRIVER=dummy`, isolate window-manager helpers cleanly, cover every function with happy-path and edge-case tests, and validate live via isolated `8010–8012` smoke run.
- **Rollback**: Revert individual stage commits on `refactor/client-z` or abandon the branch before PR merge into `dev`.
