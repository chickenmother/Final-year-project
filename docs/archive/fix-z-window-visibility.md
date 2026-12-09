# Fix Client Z Collapsed / Blank Titlebar-Only Window (`fix/z-window-visibility`)

- **Issue**: #20
- **Branch**: `fix/z-window-visibility` (target: `dev`)

## Goal

Fix the recurring Windows / TeamViewer / SDL2 bug where Client Z appears in the taskbar as a tiny titlebar-only strip (min/max/close buttons with zero visible client area or frozen blank surface), while keeping headless `dummy` tests green and physics/protocol untouched.

## Files to change

- `common/win.py` — add `compute_window_size`, `desktop_size`, `outer_size_for_client`, `window_needs_repair`, and harden `ensure_visible`.
- `Client_Z/state.py` — track `"needs_repair": False` and `"last_health_check": 0.0` in `default_display_state()`.
- `Client_Z/display.py` — add `paint_ready_screen()`, use `desktop_size()`, periodically recover collapsed/mismatched SDL surfaces in `apply_display()`, and mark `needs_repair` on SDL expose/restore/size events in `pump_events()`.
- `Client_Z/session.py`, `z_client.py` — paint an initial ready frame at startup so DWM receives a valid surface, set `verify=5` and `needs_repair=True` on every test `start`, and repair/repaint idle collapsed windows inside `input_loop()`.
- `tests/test_display.py`, `tests/test_client_z_core.py` — add pure + mock regression tests for all recovery paths.
- `sync.txt` — record the fix entry.

## Steps

1. Harden `common/win.py` window geometry calculation (`AdjustWindowRectEx`, collapsed `<64x64` client guard, real `desktop_size()`, and `window_needs_repair()`).
2. Update `Client_Z/state.py`, `Client_Z/display.py`, `Client_Z/session.py`, and `z_client.py` for startup painting, event-driven/periodic recovery, and per-run re-verification.
3. Add regression tests in `tests/test_display.py` and `tests/test_client_z_core.py`, run full verification (`unittest discover`, `selftest.py`, `results_sheet.py --check`, `test_docs_structure`, `git diff --check`), update `sync.txt`, push `fix/z-window-visibility`, and notify Discord `impl-done`.

## Validation

- `.\venv\Scripts\python.exe -m unittest discover -s tests -q`
- `.\venv\Scripts\python.exe selftest.py` (hash `30f043222e75fabf0ec80d2cd7edf6df` unchanged)
- `.\venv\Scripts\python.exe tools\results_sheet.py --check`
- `.\venv\Scripts\python.exe -m unittest tests.test_docs_structure -v`
- `git diff --check`

## Risks / rollback

- Must not break `SDL_VIDEODRIVER=dummy` headless unit tests (`window_needs_repair` and `desktop_size` explicitly skip dummy/non-Windows drivers cleanly).
- Must avoid calling `pygame.display.set_mode()` every frame when the window is already healthy (`window_needs_repair` returns `False` on normal frames, and health check runs at most every 2.0 s).
- Rollback: revert `fix/z-window-visibility` cleanly without affecting `dev` or X/Y.
