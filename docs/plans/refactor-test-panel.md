# Refactor Test Panel (`tools/test_panel.py` + `tools/panel_model.py`)

## Goal

Modularize the Tk test control panel (`tools/test_panel.py`, 1,242 lines) and its headless model (`tools/panel_model.py`, 801 lines) into a clean `tools/panel/` subpackage while keeping 100% backward compatibility for `run_panel.cmd`, `tools/rerun_all.ps1`, all existing tests, and runtime behavior. No tier, game, protocol, or report code is touched, so test results cannot be affected.

## Files to change

- `docs/plans/refactor-test-panel.md` (new) — this plan.
- `tools/panel/__init__.py` (new) — subpackage marker.
- `tools/panel/plan_model.py` (new) — plan editing, event rows, timeline formatting, and task/chain helpers.
- `tools/panel/state_model.py` (new) — live state formatting, protocol payloads, graph/report helpers, and End Z helpers.
- `tools/panel/link.py` (new) — `YLink` WebSocket client thread.
- `tools/panel/system.py` (new) — `Z_CAPTION`, `focus_window`, `open_folder`, `launch_z_process`.
- `tools/panel/widgets_left.py` (new) — `PlanFormPanel`, `TasksPanel`, `EventsPanel`, `TimelinePanel`.
- `tools/panel/widgets_right.py` (new) — `METRIC_SPECS`, `EXTRA_METRIC_SPECS`, `RunPanel`, `MetricsPanel`, `GraphCanvas`, `ReportsPanel`, `show_report_dialog`.
- `tools/panel_model.py` (modified) — compatibility facade re-exporting all symbols from `tools.panel.plan_model` and `tools.panel.state_model`.
- `tools/test_panel.py` (modified) — clean `PanelApp` coordinator and CLI entry point preserving all existing attributes/methods.
- `tests/test_panel_modules.py` (new) — unit tests for facade parity, metric key parity, OS helpers, and `YLink` safety.
- `sync.txt` (modified) — append handoff entry after verification.

## Steps

1. Write this plan in `docs/plans/refactor-test-panel.md`.
2. Create `tools/panel/` and split `tools/panel_model.py` into `plan_model.py` and `state_model.py`, keeping `tools/panel_model.py` as a full compatibility facade.
3. Extract `YLink` into `tools/panel/link.py` and OS/process helpers into `tools/panel/system.py`.
4. Extract left-column `ttk.LabelFrame` panels into `tools/panel/widgets_left.py` and right-column `ttk.LabelFrame` panels (plus `show_report_dialog`) into `tools/panel/widgets_right.py`.
5. Rewrite `tools/test_panel.py` as a thin coordinator around the extracted modules, preserving all test-inspected attributes (`frames`, `controls`, `form_vars`, `video_vars`, `display_vars`, `task_vars`, `task_combos`, `chain_var`, `event_vars`, `event_tree`, `timeline`, `bar`, `metric_vars`, `canvas`, `graph_var`, `report_tree`, `live_samples`, `graph_report`, etc.) and callbacks.
6. Add `tests/test_panel_modules.py` covering facade parity, `METRIC_SPECS` consistency, `system.py` edge cases, and `YLink` construction/close safety.
7. Run the full unittest suite, `selftest.py`, and `tools/results_sheet.py --check`, append to `sync.txt`, and verify zero stale Python listeners/processes.

## Validation

- `.\venv\Scripts\python.exe -m unittest discover -s tests -v` (all tests pass, including `test_panel_model`, `test_panel_smoke`, `test_panel_modules`, `test_resources`).
- `.\venv\Scripts\python.exe selftest.py` (determinism/resync hashes match).
- `.\venv\Scripts\python.exe tools\results_sheet.py --check` (docs remain in sync).
- `Get-NetTCPConnection -LocalPort 8000,8001,8002 -State Listen` and `Get-CimInstance Win32_Process -Filter "Name='python.exe'"` show no stale processes.

## Risks / rollback

- **Tk widget hierarchy or grid layout regression**: `tests/test_panel_smoke.py` inspects `app.frames` grid rows and `app.controls["remove_event"].master` child widths. Subclassing `ttk.LabelFrame` directly and keeping the exact grid layout inside `EventsPanel` prevents overlap or collapse.
- **Import path regression**: `tools/panel_model.py` and `tools/test_panel.py` keep all public and test-accessed exports so callers (`run_panel.cmd`, `tests/`) need no changes.
- **Rollback**: all changes are isolated to `tools/` and `tests/`; `git checkout` on those paths restores the original panel immediately without affecting any tier or archived report.
