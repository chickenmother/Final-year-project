# Discord Webhook Environment, Notifier, and Agent Rule Setup

## Goal

Configure a git-ignored `.env` holding the Discord webhook URL, add a stdlib-only webhook notifier (`common/notify.py`) wired into `tools/run_matrix.py` (sending on start, every ~5 minutes between cells/warm-up, and on finish), and document the notification rule in `docs/References/notifications.md` with a pointer in `AGENTS.md`.

## Files to change

- `docs/plans/discord-webhook-notifications.md` (new) — this plan.
- `.env` (new, git-ignored) — local `FYP_DISCORD_WEBHOOK=...` secret (never committed).
- `.env.example` (new) — tracked template without any secret.
- `common/notify.py` (new) — stdlib `.env` loader, `send_discord`, `ProgressNotifier`, and CLI ping entrypoint.
- `tools/run_matrix.py` (modified) — `--notify-interval` / `--no-notify` flags and `ProgressNotifier` hooks (start, between-cell 5-min progress, finish).
- `docs/References/notifications.md` (new) — task-specific notification rules and cadence.
- `AGENTS.md` (modified) — one-line pointer under `## References`.
- `tests/test_notify.py` (new) — unit tests for `.env` parsing, webhook resolution, HTTP wrapper, and `ProgressNotifier`.
- `sync.txt` (modified) — append handoff note (without any secret URL).

## Steps

1. Write this plan in `docs/plans/discord-webhook-notifications.md`.
2. Create git-ignored `.env` and tracked `.env.example`; confirm `.env` is ignored via `git check-ignore -v .env`.
3. Implement `common/notify.py`.
4. Wire `ProgressNotifier` into `tools/run_matrix.py`.
5. Document the rule in `docs/References/notifications.md` and add a pointer line in `AGENTS.md`.
6. Add `tests/test_notify.py`.
7. Verify with `unittest`, `selftest.py`, `results_sheet.py --check`, update `sync.txt`, send one live test ping via `python -m common.notify`, and confirm no leftover test Python processes.

## Validation

- `git check-ignore -v .env` confirms `.env` is ignored.
- `.\venv\Scripts\python.exe -m unittest discover -s tests -v` passes 100%.
- `.\venv\Scripts\python.exe selftest.py` and `.\venv\Scripts\python.exe tools\results_sheet.py --check` pass.
- `.\venv\Scripts\python.exe -m common.notify "..."` returns HTTP 2xx.

## Risks / rollback

- **Secret exposure**: Store the webhook URL strictly in `.env` (already in `.gitignore`) and verify with `git status -sb` before finishing.
- **Test interference**: Sending progress notifications only between cells (before the next cell's gap and 5 s warm-up) ensures 0 ms impact during 60 s measurement windows; failures are caught cleanly so a Discord outage never aborts a matrix run.
