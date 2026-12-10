# Refactoring Rules & Data Integrity

Read when splitting modules (`y_gateway.py`, `x_server.py`, `z_client.py`, `tools/`) or comparing performance before vs. after a code change.

## 1. Structural Refactoring (Behavior-Preserving)

- **One unit per branch/commit**: refactor one module at a time on a short-lived `refactor/<module>` branch (following the `tools/test_panel.py` → `tools/panel/` pattern).
- **Preserve public interfaces**: keep entry scripts (`x_server.py`, `y_gateway.py`, `z_client.py`, `.cmd` launchers), wire message schemas, report fields, and top-level helper facades intact; add a parity test (like `tests/test_panel_modules.py`) when extracting submodules.
- **No silent behavior drift**: do **not** alter `game/simulation.py` physics/RNG, timing/queue logic, or video presets inside a structural refactor commit.
- **Per-step gate**: every refactor commit must pass:
  ```powershell
  .\venv\Scripts\python.exe -m unittest discover -s tests -v
  .\venv\Scripts\python.exe selftest.py   # hash must remain 30f043222e75fabf0ec80d2cd7edf6df
  .\venv\Scripts\python.exe tools\results_sheet.py --check
  ```
- **Post-refactor equivalence spot-check**: after finishing tier refactors, run **one** short parity matrix (`4` base cells × `3` repeats = `12` runs at `720p60 medium 100 ms`: `All Cloud`, `Offload A/B`, `All Edge`, `client_render`) to verify medians remain within normal run-to-run spread (~±5%) of the locked `81/81` baseline. Do **not** re-run all `81` cells for pure code reorganization.

## 2. Dataset Separation Rule (Before vs. After)

| Change Type | How to Handle Benchmark Data | Registry in `tools/results_sheet.py` |
|---|---|---|
| **Locked pre-refactor baseline** | Frozen across all `81/81` cells (`dev` @ `4e0505d`) | `LATEST` + existing `EXTRA` |
| **Structural refactor spot-check** | 12-run parity dataset, documented in `docs/test_history.md` | `KEPT` only (**never** `EXTRA`) |
| **Behavior / optimization change** *(e.g., async X emit or GPU stage-D)* | Controlled **Before vs. After A/B** on the targeted cells only | `KEPT` only (**never** `EXTRA` or overwrite `81/81`) |

Never mix runs produced on different builds or renderers into the same `EXTRA` grid cell in `docs/tests_result.md`.
