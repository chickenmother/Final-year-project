# Plan: Refactor `tools/` Large Modules (`refactor/tools`, Issue #14)

## Goal
Perform a behavior-preserving modular split of the three largest modules in `tools/`:
1. `tools/results_sheet.py` → `tools/results/` (`registry.py`, `collect.py`, `render.py`) + thin `tools/results_sheet.py` facade/CLI.
2. `tools/panel/state_model.py` → `tools/panel/protocol.py` + `tools/panel/reports.py` + slim `tools/panel/state_model.py` facade.
3. `tools/test_panel.py` → `tools/panel/report_actions.py` + `tools/panel/app.py` + thin `tools/test_panel.py` launcher/facade.

All CLI entrypoints, facade imports (`tools.results_sheet`, `tools.panel_model`, `tools.test_panel`), frozen dataset registries (`LATEST`, `EXTRA`, `KEPT`, `STATUS`), and `selftest.py` hash (`30f043222e75fabf0ec80d2cd7edf6df`) stay completely unchanged.

## Files to change
- `docs/plans/refactor-tools.md` (this plan)
- `tools/results/__init__.py`, `tools/results/registry.py`, `tools/results/collect.py`, `tools/results/render.py`
- `tools/results_sheet.py`
- `tests/test_results_modules.py`
- `tools/panel/protocol.py`, `tools/panel/reports.py`, `tools/panel/state_model.py`, `tools/panel_model.py`
- `tools/panel/report_actions.py`, `tools/panel/app.py`, `tools/test_panel.py`
- `tests/test_panel_modules.py`
- `README.md`, `sync.txt`

## Steps
1. **Stage 1 (`tools/results/`)**: Extract dataset registry/constants (`registry.py`), report loading & cell math (`collect.py`), and Markdown rendering & generated-region splicing (`render.py`); keep `tools/results_sheet.py` as thin CLI + full facade (including `cmp` and `report_mod` used by `tools/coverage.py`); add `tests/test_results_modules.py`.
2. **Stage 2 (`tools/panel/` model split)**: Extract `tools/panel/protocol.py` and `tools/panel/reports.py` from `tools/panel/state_model.py`; update `tools/panel_model.py` and expand `tests/test_panel_modules.py`.
3. **Stage 3 (`tools/panel/` app split)**: Extract `ReportActionsMixin` into `tools/panel/report_actions.py` and `PanelApp` / `_raise_window` / `main` into `tools/panel/app.py`; reduce `tools/test_panel.py` to thin launcher/facade; extend `tests/test_panel_modules.py`.
4. **Stage 4 (Docs & Sync)**: Update `README.md` Directory Structure and append entry to `sync.txt`; send Discord `impl-done` notification; ask user before opening PR #? into `dev`.

## Validation
- `.\venv\Scripts\python.exe -m unittest discover -s tests -q`
- `.\venv\Scripts\python.exe -m unittest tests.test_docs_structure -v`
- `.\venv\Scripts\python.exe selftest.py` (hash must remain `30f043222e75fabf0ec80d2cd7edf6df`)
- `.\venv\Scripts\python.exe tools\results_sheet.py --check` (`81 of 81 required cells measured`)
- `.\venv\Scripts\python.exe tools\coverage.py`
- `.\venv\Scripts\python.exe tools\check_plans.py`
- `git diff --check`

## Risks / rollback
- **Risk**: Missing a re-export on `tools/results_sheet.py`, `tools/panel/state_model.py`, `tools/panel_model.py`, or `tools/test_panel.py`.
  - **Mitigation**: Facade parity unit tests assert identity (`is`) for every public symbol; `coverage.py`, `preflight.py`, `test_panel_smoke.py`, and `test_results_sheet.py` exercise callers directly.
- **Rollback**: Revert or reset `refactor/tools` commits cleanly without touching `dev`.
