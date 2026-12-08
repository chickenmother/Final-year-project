# Branching, Commits, PRs and Releases

Status: `2026-12-08`. Active integration branch is `dev`; `main` holds tagged stable/submission milestones. Read when creating branches, writing commits, opening PRs, tagging releases, or packaging node bundles.

## Workflow Summary

- **Branches**: work on short-lived `refactor/<module>` or `feature/<topic>` branches off `dev`; target PRs into `dev`. Keep `main` stable and tagged (`dev` → `main` only with explicit approval). Never commit directly to `main`, never force-push to `main`, and never develop on `release/*`.
- **Milestone commits**: commit once per working stage (one coherent, single-sentence milestone such as *"extract Y delay-queue helper"* — not per file, and not one giant commit at the end). Every commit must pass tests first.
- **Push per stage**: push the working branch whenever a stage completes so work is never left unpushed across sessions. Always check `git status --short` first so `.env` and `logs/` never sneak in.
- **Pull Requests**: open **one PR** per completed feature or refactor (not per stage) after asking permission. The PR body must state **what changed**, **why**, **how it was tested**, and reference **`Closes #N`** if linked to a GitHub Issue. **Squash-merge** with a Conventional Commit message, then **delete the branch**.
- **Pin Lab X**: do **not** pull, commit, or restart on pinned Lab X (`matslabsungky`) unless explicitly asked.

## Conventional Commits (Adopted Going Forward)

```text
<type>(<scope>): <short summary>

<optional body: what changed and why>
```

- **Types**: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `perf`
- **Scopes**: `x`, `y`, `z`, `game`, `common`, `panel`, `tools`, `docs`, `reports`, `chore`

## Branch & Tag Model

| Ref | Purpose | Lifetime |
|---|---|---|
| `main` | stable, tagged FYP milestones & final submission (PR/merge only, never direct commit/force-push) | long-lived |
| `dev` | primary integration branch | long-lived |
| `refactor/<module>` | structural split of one module (e.g. `refactor/y-gateway`) | short-lived (deleted on squash merge) |
| `feature/<topic>` | isolated feature or experiment (e.g. `feature/gpu-renderer`) | short-lived (deleted on squash merge) |
| `release/x\|y\|z` | deploy-only node snapshots cut from a `main` tag | release-only |
| `hotfix/*` | urgent fix from `main`, merged back to `main` and `dev` | short-lived |

## Why One Monorepo Instead of Node Branches

- X and Y both import `common/` and `game/simulation.py`; Z imports `common/`, `game/settings.py`, `game/workload.py`, and `ui/`. Splitting dev branches would duplicate shared code and break cross-tier tests (`tools/`, `tests/`, `docs/`, `AGENTS.md`, `sync.txt`).
- Split X/Y/Z **only at release time** into `release/x|y|z` (or `dist/x|y|z` bundles).

## Node Bundles (Release Packaging)

| Node | Include | Exclude |
|---|---|---|
| **X** | `x_server.py`, `Cloud_X/`, `common/`, `game/`, `run_x.cmd`, `requirements.txt`, `game_config.json`, `selftest.py`, `images/` | `Edge_Y/`, `Client_Z/`, Y/Z entry points, `ui/`, `web/`, `tools/`, `tests/`, `docs/` |
| **Y** | `y_gateway.py`, `Edge_Y/`, `common/`, `game/`, `web/`, `run_y.cmd`, `requirements.txt`, `game_config.json`, `selftest.py`, `images/` | `Cloud_X/`, `Client_Z/`, X/Z entry points, `ui/`, `tools/`, `tests/`, `docs/` |
| **Z** | `z_client.py`, `Client_Z/`, `common/`, `game/__init__.py`, `game/settings.py`, `game/workload.py`, `ui/`, `game_config.json`, `run_z.cmd`, `requirements.txt` | `Cloud_X/`, `Edge_Y/`, X/Y entry points, `web/`, `tools/`, `tests/`, `docs/`, `images/` |

Node bundles exclude `tests/`, `tools/`, `docs/`, `AGENTS.md`, `sync.txt`, `.agents/`, `venv/`, and `logs/`, and must be import-smoke-tested before deploy.
