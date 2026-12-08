# Fix `y_gateway.py` `PAUSE_LIMIT_S` Crash That Killed `ping_loop()`

## Goal

Fix a `TypeError` in `y_gateway.py` where `TestRunner.tick()` called `self.finish(reason="paused timeout")` after a run remained paused past `PAUSE_LIMIT_S` (300 s), while `TestRunner.finish(self)` accepted no `reason` parameter — silently killing `ping_loop()` and leaving subsequent tests frozen in `warmup`.

## Files to change

- `docs/plans/fix-y-pause-timeout-crash.md` (new) — this plan.
- `y_gateway.py` (modified) — add `reason="duration"` to `TestRunner.finish` and guard `test_runner.tick(now)` inside `ping_loop()`.
- `tests/test_testplan.py` (modified) — AST regression test checking `self.finish(...)` call sites in `TestRunner` match `TestRunner.finish`'s signature.
- `sync.txt` (modified) — append handoff entry.

## Steps

1. Write this plan in `docs/plans/fix-y-pause-timeout-crash.md`.
2. Update `TestRunner.finish(self, reason="duration")` in `y_gateway.py` and guard `test_runner.tick(now)` in `ping_loop()`.
3. Add an AST regression test in `tests/test_testplan.py` validating `TestRunner.finish` call sites.
4. Run full unittest suite, `selftest.py`, and `results_sheet.py --check`, append to `sync.txt`, and verify no leftover test processes.

## Validation

- `.\venv\Scripts\python.exe -m unittest discover -s tests -v` passes 100%.
- `.\venv\Scripts\python.exe selftest.py` and `.\venv\Scripts\python.exe tools\results_sheet.py --check` pass.

## Risks / rollback

- Minimal 2-place change in `y_gateway.py`; preserves normal `"duration"` stop reason while fixing `"paused timeout"` and preventing silent `ping_loop()` death.
