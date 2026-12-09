# Plan: Refactor `common/` Large Modules (`refactor/common`, Issue #16)

## Goal
Convert the three largest library modules in `common/` into cohesive subpackages while maintaining 100% backwards-compatible `__init__.py` re-exports for all callers and tests:
1. `common/compare.py` (617 lines) → `common/compare/` (`validity.py`, `metrics.py`, `render.py`, `__init__.py`)
2. `common/testplan.py` (554 lines) → `common/testplan/` (`video.py`, `stats.py`, `model.py`, `__init__.py`)
3. `common/pipeline.py` (470 lines) → `common/pipeline/` (`chain.py`, `stats.py`, `wire.py`, `__init__.py`)

Wire/report schemas, `selftest.py` hash (`30f043222e75fabf0ec80d2cd7edf6df`), and `81/81` benchmark archives remain untouched.

## Files to change
- `docs/plans/refactor-common.md` (this plan)
- `common/compare/` (`__init__.py`, `validity.py`, `metrics.py`, `render.py`), replacing `common/compare.py`
- `common/testplan/` (`__init__.py`, `video.py`, `stats.py`, `model.py`), replacing `common/testplan.py`
- `common/pipeline/` (`__init__.py`, `chain.py`, `stats.py`, `wire.py`), replacing `common/pipeline.py`
- `tests/test_common_modules.py`
- `README.md`, `sync.txt`

## Steps
1. **Stage 1 (`common/compare/`)**: Extract validity gates (`validity.py`), metric summarization & aggregation (`metrics.py`), and comparison rendering (`render.py`); remove `common/compare.py` and re-export all symbols via `common/compare/__init__.py`. Verify & commit.
2. **Stage 2 (`common/testplan/`)**: Extract video presets/parsing (`video.py`), percentile & summary stats (`stats.py`), and `Event`/`Segment`/`TestPlan` models (`model.py`); remove `common/testplan.py` and re-export via `common/testplan/__init__.py`. Verify & commit.
3. **Stage 3 (`common/pipeline/` + `tests/test_common_modules.py`)**: Extract `Chain`/routing (`chain.py`), `ChannelStats`/`FlowGate`/report telemetry (`stats.py`), and wire serialization (`wire.py`); remove `common/pipeline.py`; add facade parity + edge-case tests in `tests/test_common_modules.py`. Verify & commit.
4. **Stage 4 (Smoke test + Docs/Sync)**: Run isolated `8010–8012` E2E smoke test, update `README.md` & `sync.txt`, run final checks, send Discord `impl-done` notification, and ask user before opening PR #? into `dev`.

## Validation
- `.\venv\Scripts\python.exe -m unittest discover -s tests -q`
- `.\venv\Scripts\python.exe -m unittest tests.test_docs_structure -v`
- `.\venv\Scripts\python.exe selftest.py` (hash must remain `30f043222e75fabf0ec80d2cd7edf6df`)
- `.\venv\Scripts\python.exe tools\results_sheet.py --check` (`81 of 81 required cells measured`)
- `.\venv\Scripts\python.exe tools\coverage.py`
- `.\venv\Scripts\python.exe tools\check_plans.py`
- Isolated `8010–8012` E2E smoke test (`x_server.py` + `y_gateway.py` + headless `z_client.py` + `tools/test_cli.py`)
- `git diff --check`

## Risks / rollback
- **Risk**: Old `.py` file coexisting with subpackage directory on Windows, or circular imports between submodules.
  - **Mitigation**: `git rm` each legacy `.py` file before creating its package, enforce strict acyclic submodule dependencies (`validity -> metrics -> render`, `video/stats -> model`, `chain -> stats/wire`), and assert facade identity parity in `tests/test_common_modules.py`.
- **Rollback**: Revert or reset commits on `refactor/common` without affecting `dev`.
