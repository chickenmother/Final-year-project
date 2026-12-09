# Improve AGENTS.md and Reference Docs

## Goal

Rebalance `AGENTS.md` and `docs/References/` using progressive-disclosure and
context-engineering best practices before starting code refactoring: inline
high-frequency rules, test gates, and 3-tier boundaries into a ~95-125 line
root `AGENTS.md` (reducing extra tool-turn overhead), prune stale chronological
diaries from `context.md` / `branches.md` / `roadmap.md`, add refactoring
guardrails in `docs/References/refactoring.md`, and archive tiny redundant
reference files.

## Files to change

- `AGENTS.md` — rewrite as lean root guide with 3-tier boundaries, Conventional Commits / stage-push / PR rules, stronger testing rules, and GitHub Issue / Skill scope
- `.agents/skills/refactor-module/SKILL.md` — new reusable workspace runbook for upcoming module splits
- `docs/notes/agents-md-best-practices.md` — citation record of online sources consulted
- `docs/References/context.md` — prune stale logs to concise current topology (~30 lines)
- `docs/References/branches.md` — refresh to `dev`/`main`/`refactor/*`, milestone commits, stage push, squash-merge PRs, and Conventional Commits
- `docs/References/placement.md` — add `/.agents/skills` and clarify `/tools` hosts scripts (no `/scripts` folder)
- `docs/References/roadmap.md` — refresh status (`81/81` complete, upcoming refactoring + report)
- `docs/References/refactoring.md` — new guardrails for structural refactors vs A/B experiments
- `docs/archive/references/{plans,research,implementation,notifications}.md` — archive redundant tiny files
- `README.md` — update `docs/References/` bullet list and stale branch note
- `sync.txt` — append entry before `END OF SYNC`

## Steps

1. Write this plan and save research citations in `docs/notes/agents-md-best-practices.md`.
2. Rewrite `AGENTS.md` with stack/shell/commands, 3-tier boundaries (`Always` / `Ask First` / `Never`), inlined quick rules, anti-staleness rule, and progressive-disclosure table.
3. Refresh `context.md`, `branches.md`, `roadmap.md`, and create `refactoring.md`.
4. Archive `plans.md`, `research.md`, `implementation.md`, and `notifications.md` to `docs/archive/references/`, and update `README.md`.
5. Append `sync.txt` and run validation gates without committing or pushing.

## Validation

- Verify `AGENTS.md` <= 130 lines and `docs/References/context.md` <= 70 lines
- Verify every `docs/References/*.md` path in `AGENTS.md` and `README.md` exists
- `.\venv\Scripts\python.exe tools\results_sheet.py --check`
- `.\venv\Scripts\python.exe -m unittest discover -s tests -v`
- `.\venv\Scripts\python.exe selftest.py`
- `git diff --check`

## Risks / rollback

- User intends to review and potentially tweak `AGENTS.md` before committing; leaving changes uncommitted makes review and adjustments trivial (`git checkout` / edits).
