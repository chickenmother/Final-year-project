---
name: refactor-module
description: >-
  Guides behavior-preserving refactoring of Python modules in this repository
  from branch creation and unit testing through milestone commits, isolated
  smoke tests, and squash-merge PR readiness. Use when splitting or refactoring
  x_server.py, y_gateway.py, z_client.py, tools/, or common/ modules.
---

# Refactor Module Runbook

Follow this sequence whenever refactoring a module so behavior stays identical
and every stage is tested, pushed, and ready for a clean squash-merged PR.

## Steps

1. **Notify start, branch, issue & short plan**:
   - Post implementation start to Discord (no notifications during intermediate unit tests):
     `.\venv\Scripts\python.exe -m common.notify --kind impl-start --scope refactor/<module> --issue <N> "<goal>"`
   - Create `refactor/<module>` from up-to-date `dev` (never work directly on `main`).
   - Open or reference GitHub Issue `#N` and write a short plan in
     `docs/plans/refactor-<module>.md` (`Goal`, `Files to change`, `Steps`,
     `Validation`, `Risks / rollback`).

2. **Preserve contracts & keep refactors local**:
   - Keep CLI flags, `.cmd` entry points, wire JSON/binary schemas, report fields,
     and top-level module exports intact via a compatibility facade where needed
     (pattern: [tools/panel_model.py](../../../tools/panel_model.py) backed by
     `tools/panel/`).
   - Never alter `game/simulation.py` physics/RNG, timing thresholds, or video
     presets inside a structural refactor.

3. **Decompose stage by stage with full unit tests**:
   - Split work into clear single-sentence stages (e.g., *"extract Y link router
     helpers"*, *"wire gateway loop to modular queue"*).
   - Write unit tests under `tests/` covering **every testable extracted function**
     (happy path, boundary values, malformed input, and timeout/failure paths),
     plus a facade/symbol parity test if public symbols were re-exported.

4. **Self-verify every stage before committing**:
   ```powershell
   .\venv\Scripts\python.exe -m unittest discover -s tests -v
   .\venv\Scripts\python.exe selftest.py   # hash must stay 30f043222e75fabf0ec80d2cd7edf6df
   .\venv\Scripts\python.exe tools\results_sheet.py --check
   ```
   - If the refactor touches `x_server.py`, `y_gateway.py`, or `z_client.py`,
     also run an isolated-port (`8010–8012`) end-to-end smoke run and clean up
     agent-spawned test processes afterwards.

5. **Milestone commit & push per working stage**:
   - Check `git status --short` first (verify `.env` and `logs/` are absent).
   - Commit one working stage with Conventional Commits (`refactor(<scope>): <short summary>`)
     using valid scopes (`x`, `y`, `z`, `game`, `common`, `panel`, `tools`, `docs`, `reports`, `chore`).
   - Push the `refactor/<module>` branch to `origin` after each completed stage.

6. **Post-refactor equivalence spot-check & PR (ask first)**:
   - After completing tier refactors, run a `12`-run equivalence spot-check
     (`720p60 medium 100 ms`: `All Cloud`, `Offload A/B`, `All Edge`, `client_render`
     × `3`) and register it in `KEPT` only in `tools/results_sheet.py` (never `EXTRA`).
   - Append a dated entry before `END OF SYNC` in `sync.txt`.
   - Notify implementation completion with final test results:
     `.\venv\Scripts\python.exe -m common.notify --kind impl-done --scope refactor/<module> --issue <N> --tests "<N>/<N> unittest OK, selftest OK" "<summary>"`
   - **Ask user permission** before opening the **single** PR into `dev` (body:
     what changed, why, how tested, `Closes #N`), squash-merging with a
     Conventional Commit message, and deleting `refactor/<module>`.
