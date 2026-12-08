# AGENTS Instructions

3-tier cloud-gaming latency simulator (**Cloud X → Edge Y → Client Z**). See `README.md` for architecture, task model (`A–E`, `L`, `U`), and placements.

## Stack & Environment

- **OS / Shell**: Windows 11, PowerShell 5.1 (`;` command separator, **never** `&&` or `||`; use PowerShell cmdlets, not POSIX `head`/`tail`/`grep`/`rm -rf`).
- **Python**: `Python 3.13.9` — always invoke `.\venv\Scripts\python.exe` from the repository root (bare `python` hits the Windows Store stub or runs outside `venv`).
- **Ports**: live tiers `Y→Z 8000`, `X 8001`, `Y dashboard/test 8002`; isolated smoke stack `8010–8012`.

## Verification Commands (Match Change Type)

- **Docs-only**:
  ```powershell
  .\venv\Scripts\python.exe tools\results_sheet.py --check
  .\venv\Scripts\python.exe -m unittest tests.test_docs_structure -v
  git diff --check
  ```
- **Any Python code**:
  ```powershell
  .\venv\Scripts\python.exe -m unittest discover -s tests -v
  .\venv\Scripts\python.exe selftest.py   # must preserve hash unless physics/RNG intentionally changed
  ```
- **Runtime / UI / CLI changes**: also run an isolated-port (`8010–8012`) or headless smoke check before handing back to the user; keep any manual user check minimal and specific.
- **Plans, archives, or results datasets**: also run `tools\check_plans.py`, `tools\audit_session.py --dataset <name>`, and `tools\coverage.py`.
- **Live multi-machine test batches**: run healthy plans (`1080p30`, `720p60`, `Offload D/E`) **before** overloaded `1080p60` Cloud/Offload plans, and pass `--drain-rtt-ms 100` to `tools\run_matrix.py` whenever `1080p60` Cloud/Offload cells are included.

## Boundaries

### Always
- **Plan first**: open/link a GitHub Issue (`#N`) for non-trivial bugs, refactors, or features, and write a short plan in `docs/plans/<name>.md` (`Goal`, `Files to change`, `Steps`, `Validation`, `Risks / rollback`; move to `docs/archive/` only after approval). Skip issues/plans for trivial 1-line typos or pure Q&A.
- **Test thoroughly**: write unit tests for **every new or refactored testable function** (happy path, edge cases, failure/timeout paths) and add a reproducing regression test for every reported bug fix; pass the matching verification commands before reporting done.
- **Sync & README**: append a dated entry before `END OF SYNC` in `sync.txt` after implementation; update `README.md` when user-facing paths, commands, or status change.
- **Process cleanup**: stop agent-spawned test processes/terminals and verify `Get-NetTCPConnection -LocalPort 8000,8001,8002 -State Listen` and `Get-CimInstance Win32_Process -Filter "Name='python.exe'"` — leave user-started long-running tiers alone.

### Ask First
- Opening a Pull Request, merging (`refactor/*`/`feature/*` → `dev`, `dev` → `main`), or creating release tags.
- Pulling, restarting, or deploying on pinned Lab X (`matslabsungky`).
- Adding pip dependencies (`requirements.txt`), changing wire/report schemas, or editing `game/simulation.py` physics/RNG (`selftest.py` hash pin).
- Modifying frozen `docs/reports/` archives or `tools/plans/design.json` waivers.

### Never
- **Never** commit directly to `main`, **never** force-push to `main` (or rewrite pushed history), and **never** develop on `release/*`.
- **Never** commit, print, or copy secrets from `.env` (including `FYP_DISCORD_WEBHOOK`) into tracked files (`AGENTS.md`, `docs/`, code, `.agents/`, or `sync.txt`).
- **Never** hand-edit inside `<!-- generated: begin ... -->` / `<!-- generated: end ... -->` blocks in `docs/tests_result.md` or `docs/test_history.md` (regenerate via `tools\results_sheet.py --write`).
- **Never** pool runs from a behavior-changing build into `EXTRA` in `tools/results_sheet.py` (keep the `81/81` baseline frozen; put post-change A/B datasets in `KEPT` only).
- **Never** kill user-started live tiers or the Tk panel while `logs\keep_panel.flag` exists without asking.

## Workflow Quick Rules

- **Git, commits & PRs**: work on short-lived `refactor/<module>` or `feature/<topic>` branches (target `dev`). Commit at **milestones** (one commit per working stage, tests passing — not per file, not one giant commit) using **Conventional Commits** (`<type>(<scope>): <short summary>`; types: `feat|fix|docs|test|refactor|chore|perf`; scopes: `x|y|z|game|common|panel|tools|docs|reports|chore`). **Push when each stage is done** after checking `git status --short` excludes `.env` and `logs/`. Open **one PR** when the feature/refactor is complete (ask first, include what/why/how tested + `Closes #N`), **squash-merge**, then delete the branch.
- **GitHub Issues & Skills**: use GitHub Issues for bug/implementation traceability; keep scripts in `tools/` (no separate `scripts/` folder). Store reusable multi-step runbooks in `.agents/skills/<name>/SKILL.md` — keep bug logs and experiment findings in GitHub Issues, `docs/notes/`, or `docs/test_history.md`.
- **Discord notifications (Option C)**: store webhook in git-ignored `.env` as `FYP_DISCORD_WEBHOOK=...` (template `.env.example`). Use `.\venv\Scripts\python.exe -m common.notify --kind <kind> ...` (headline + colored embed on `done`/`fail`/`error`):
  - **Implementations/refactors** (skip trivial 1-line typos/Q&A): notify at **`impl-start`** and **`impl-done`** (include unit-test / `selftest.py` results in `--tests`); **do not notify during intermediate unit testing**.
  - **Instant failure/error alerts**: notify immediately on unexpected blocking errors (`--kind error`) or failed live matrix cells (`ProgressNotifier` auto-alerts bypassing the timer).
  - **Live test batches**: `tools\run_matrix.py` sends `START`, ~5-min between-cell/warm-up `PROGRESS` (`--notify-interval 300`), instant `MATRIX FAIL`, and `DONE` (`--no-notify` disables).
- **Research scope & anti-staleness**: locate symbols/files via targeted search first and read needed line ranges only (never read all of `sync.txt` — tail ~80 lines — or bulk `docs/reports/*/runs/*.json`). Prefer primary web sources; save citations (`URL`, title, author, date) in `docs/notes/` for report/architecture claims. Keep `AGENTS.md` (~90–130 lines) and `docs/References/` strictly evergreen (no chronological diaries).

## On-Demand References (`docs/References/`, read ONLY when needed)

| Reference | Read when… |
|---|---|
| `docs/References/context.md` | checking current machine roles, IPs, ports, or baseline commit |
| `docs/References/commands.md` | looking up runtime env vars (`FYP_*`), isolated ports, or panel/CLI flags |
| `docs/References/placement.md` | creating, renaming, or moving files across top-level folders |
| `docs/References/branches.md` | creating branches, writing Conventional Commits, opening/merging PRs, or building node bundles |
| `docs/References/roadmap.md` | checking milestone status or upcoming workstreams |
| `docs/References/refactoring.md` | splitting modules, writing facade parity tests, or verifying post-refactor data |
| `docs/References/sync.md` | formatting a new `sync.txt` handoff entry (see its example) |
