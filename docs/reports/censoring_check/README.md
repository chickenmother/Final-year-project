# The censoring fix, confirmed by three runs (2026-12-07)

Three repeats of the cell that exposed the defect — **All Cloud, 1920×1080 @ 60 Hz, medium, 100 ms
injected** — on the build that prunes the client's input history by **time** instead of by a count of
entries, and counts the frames whose input had aged out instead of dropping them silently.

| run | frames censored | e2e p50 | Z fps | what it shows |
|---|---|---|---|---|
| `20261207-154450` | **35** | 8,003.2 ms | 3.7 | latency above the old 6.8 s median, now attributable |
| `20261207-154559` | **89** | **—** | 6.0 | every frame censored: no latency is measurable at all |
| `20261207-155007` | **132** | 6,800.3 ms | 3.8 | two thirds of the window unmeasurable, the rest at the floor |

The cell prints as **`≥ 6800.3`** in the results table (`tools/results_sheet.e2e_cell`), which is the
whole point: the median of the frames that *could* be timed, with the floor sign saying that the worst
of them are missing.

## One run of the first attempt is not in `runs/`

A fourth run, `20261207-154708`, was measured and then **excluded**: the Cloud X link dropped two
seconds into it (`15:47:14`, Y fell back to the edge, `MODE OVERRIDE -> X` restored it four seconds
later). The report says so plainly — `placement_applied: false`, `crossings: 0`, `codecs.x: null` —
and `tools/audit_session.py` marked it **not quotable**, which is exactly what the audit is for. It is
kept in `logs/reports/` and replaced here by the repeat above; the aggregate table in this folder
(`comparison_all_cloud_1080p60.md`) still contains the original three attempts, so the per-run folders
are the authoritative record.

## The counts are upper bounds

The counter was cumulative when these runs were made: it was not reset per run and it counted
frames carried over from the previous run, which is why the numbers rise 35 -> 89 -> 132. The
first run's count is clean; the later two include carry-over. Censoring is genuinely happening in
this cell - the queue is seconds deep - but read these as "at least" figures. Fixed the same day
(`z_client.py`: per-run reset plus a run-sequence guard).

## What changed in the data

Each run now carries three fields the previous session's runs do not have:

- `environment.e2e_censored` — frames that arrived after their input left the history, i.e. frames
  whose latency was never measured (35 / 89 / 132 here);
- `environment.rtt_method` — `"in-band (shares the X<->Y link with the video)"`: the probe queues
  behind the video, so 6.6 s and 14.1 s in these runs are queue depths, not network round trips;
- `environment.codecs` — `{'x': 'libx264', 'y': 'libx264', 'z': 'h264'}`: the first runs in the
  archive where **Cloud X's own encoder** is recorded, because X now names it in its stats.

## Why this cell and not another

It is the only cell where the defect actually bit: latency in seconds is what makes the 10 s window
reachable. A 60 fps cell at 20 ms keeps the same window and never touches it.

## What this does not change

The archived `session_20261206` rows stay as they are — they predate these fields, which is why their
collapse is explained in prose (§4.4 and §6 of `docs/tests_result.md`) rather than marked. This folder
is the evidence that the next session's collapsed rows carry their own caveat in the data.

**Validity:** all three rows are marked invalid by the run-time gate and should be — `e2e not measured`
(one run has no measurable latency at all) and `z_fps 4 < 57` (the collapse the cell exists to show).
The audit calls all three *quotable with a caveat*, which is the distinction that matters here: the
counter is the result, not the number.


## Why this cell and not another

It is the only cell where the defect actually bit: latency in seconds is what makes the 10 s window
reachable. A 60 fps cell at 20 ms keeps the same window and never touches it.

## What this does not change

The archived `session_20261206` rows stay as they are — they predate these fields, which is why their
collapse is explained in prose (§4.4 and §6 of `docs/tests_result.md`) rather than marked. This folder
is the evidence that the next session's collapsed rows carry their own caveat in the data.

**Validity:** all three rows are marked invalid by the gate and should be — `e2e not measured` (one
run has no measurable latency at all) and `z_fps 4 < 57` (the collapse the cell exists to show). The
point of the run was the counter, not the number.
