# Redesign Tk Test Control Panel UI (`feature/panel-ui-redesign`)

- **Issue**: #18
- **Branch**: `feature/panel-ui-redesign` (target: `dev`)

## Goal

Modernize the Tk desktop Test Control Panel (`tools/panel/`) with a dark slate developer dashboard theme and a decluttered Hero KPI card + 4-tab metrics layout (`Overview`, `Latency & Tasks`, `Video & Encode`, `System`), plus semantic phase/link status pills and a live plan filter, while preserving 100% backward compatibility with `tools/panel_model.py`, dashboard wire protocol, and all `tests/test_panel_smoke.py` contracts. Zero new `pip` dependencies.

## Files to change

- `tools/panel/theme.py` (new) — dark slate palette, typography, semantic `phase_badge` / `link_badge` / `kpi_summary` / `filter_plan_names` / `graph_series_color` helpers, and `apply_theme(root)`.
- `tools/panel/widgets_right.py` — dark `RunPanel` (with live phase pill), `MetricsPanel` (4 KPI cards + 4-tab `ttk.Notebook` grouping all 36 `METRIC_SPECS + EXTRA_METRIC_SPECS`), dark `GraphCanvas`, dark striped `ReportsPanel`, and dark `show_report_dialog`.
- `tools/panel/widgets_left.py` — dark `PlanFormPanel` with live plan filter, `TasksPanel` (keeping `task_combos` state contracts), striped `EventsPanel`, and dark `TimelinePanel`.
- `tools/panel/app.py` — apply `apply_theme(root)`, modernized topbar with semantic link pill, phase pill updates, and modernized footer status bar.
- `tests/test_panel_ui.py` (new) — headless pure helper unit tests + Tk UI smoke/geometry checks.
- `README.md`, `sync.txt` — document `tools/panel/theme.py` and record the redesign handoff entry.

## Steps

1. Add `tools/panel/theme.py` with `PALETTE`, `FONTS`, pure badge/KPI/filter/graph-color helpers, and `apply_theme(root)` (`clam` ttk styling).
2. Rework `tools/panel/widgets_right.py` (`RunPanel`, `MetricsPanel`, `GraphCanvas`, `ReportsPanel`, `show_report_dialog`) and run `test_panel_model` + `test_panel_smoke`; commit & push milestone.
3. Rework `tools/panel/widgets_left.py` and `tools/panel/app.py` (topbar, left forms, live plan filter, footer) and run `test_panel_model` + `test_panel_smoke`; commit & push milestone.
4. Add `tests/test_panel_ui.py`, run full `unittest` + `selftest.py` + `results_sheet.py --check` + `test_docs_structure`, verify isolated `8010–8012` live panel connection to `y_gateway.py`, update `README.md` + `sync.txt`, commit & push milestone, and send `impl-done` notification.

## Validation

- `.\venv\Scripts\python.exe -m unittest tests.test_panel_model tests.test_panel_smoke tests.test_panel_ui -v`
- `.\venv\Scripts\python.exe -m unittest discover -s tests -q`
- `.\venv\Scripts\python.exe selftest.py` (hash `30f043222e75fabf0ec80d2cd7edf6df` unchanged)
- `.\venv\Scripts\python.exe tools\results_sheet.py --check` & `tests.test_docs_structure`
- Isolated `8010–8012` live `PanelApp` ↔ `y_gateway.py` handshake + state telemetry smoke check, followed by clean process/port teardown.

## Risks / rollback

- Windows `clam` `TCombobox` readonly fields can render pale unless explicit `style.map` readonly/disabled colors are configured — handled in `apply_theme()`.
- Layout changes must keep `app.frames` keys, left/right row ordering, editable `task_combos` state, and `EventsPanel` child geometry intact for `tests/test_panel_smoke.py`.
- Rollback is clean: revert or close branch `feature/panel-ui-redesign` without affecting `dev`, simulation, or protocol.
