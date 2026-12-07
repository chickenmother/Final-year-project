# The real-link condition — the missing third of the latency comparison

The matrix is 5 placements × {**no injection**, 100 ms injected, 300 ms spike}. Until this session
only the middle and the last existed: the *real-link* condition had no plan at all for All Cloud and
Offload A/B, and the two plans that did exist for the others were odd leftovers. That made
"how much does the injected delay cost each placement?" unanswerable, which is the first question a
reader asks of a latency table.

Four plans were written (`tools/plans/ws4_2_none_*.json`: the 100 ms plans with the delay event
removed) and run at 5 repeats.

## The step, per placement

| placement | real link (n) | 100 ms injected | step |
|---|---|---|---|
| All Cloud | **48.00 ms** (4) | 158.2 ms | **−110.2 ms** |
| Offload A/B | **47.00 ms** (3) | 159.1 ms | **−112.1 ms** |
| All Edge | **19.55 ms** (3) | 20.4 ms | −0.85 ms |
| client render | **9.20 ms** (3) | 11.0 ms | −1.80 ms |

The two patterns whose frames cross the X↔Y leg pay the full injection (~110 ms, i.e. the 100 ms
delay plus its own share of the real link). The two whose frames never cross it — All Edge renders on
Y, client render renders on Z — move by 1–2 ms, which is the noise floor. **That is the check the
table needed**: the 100 ms column is measuring the injection, not something else.

All four cells are gate-valid: 60 fps, `drops: 0`, `queue_max` 6 or less, and `placement_applied`
true.

## Why the repeats are 4/3/3/3, not 5

The last two rounds were refused with `Y error: a test is already running`, because a **dashboard
panel paused a test at 17:54:09** and Y held it paused for five minutes:

```
[17:54:09] test paused (panel)
[17:59:09] test paused for more than 300s; finishing the run
```

Two panel processes were running on Y's host; they have been stopped. Every cell still reported `ok`
at the time, which is the more serious problem — a cell that ran 3 of 5 times is not the cell — and
`run_matrix.py` now exits 4 and names the short plans instead.

## Caveats

- **A second session, marked `†` in the results table.** Tier code `2187e1d`; the main session was
  `b5ccad3`/`bb58464`. Same plans, same protocol, so the rows are comparable, but the table says
  which build produced them.
- **X dropped its link once during the matrix** (17:52:47, `SWITCH X -> Y`). The affected run was
  checked and is gate-valid; the client froze while the source changed, which is the link and not the
  decoder (no `stream resized` line).
- The aggregate table (`comparison_real_link.md`) is the one `run_matrix` produced, so it contains the
  failed attempts' bookkeeping; `runs/` holds the 13 reports that succeeded.
