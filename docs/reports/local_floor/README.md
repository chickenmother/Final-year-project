# Local-on-Z floor (baseline)

The same game running entirely on one machine with **no network**, measured with
`tools/local_bench.py` (same `Game`, seed, workload, input pattern and render size as the networked
runs, and the same WS3.4.1 "safe player" overlay so the match cannot end early).

**Why it exists:** it is the reference point that makes the other numbers interpretable. Instead of
"All Edge is 30 ms", the report can say **"All Edge costs +30 ms over local play; the cloud pattern
costs +187 ms"** — each network leg's price becomes visible.

## Measured so far

| host | mode | ticks/s | e2e p50 | p90 | report |
|---|---|---|---|---|---|
| home PC (`chicken-mother`) | windowed | 58.9 | **0.94 ms** | 1.21 ms | `20261201-112721` |
| home PC (`chicken-mother`) | headless | 59.0 | 0.92 ms | 1.10 ms | `20261201-112700` |
| **laptop Z** | windowed | — | **pending** | — | run the command below |

Windowed and headless differ by ~0.02 ms because render (≈0.6 ms) dominates: the local frame is
`step ≈0.09 ms + render ≈0.60 ms + present ≈0.20 ms`.

## Three-point comparison (`comparison_floor.md`)

Same workload (medium), 720p, seed 12345, `strafe`; the campaign rows are medians of 3 with 100 ms
injected on X↔Y:

| point | what it pays | e2e p50 | vs local |
|---|---|---|---|
| **local on Z** | nothing — the floor | 0.94 ms | — |
| **All Edge** | the Y→Z hop | 30.90 ms | **+29.96 ms** |
| **All Cloud** | the Y→Z hop + the X↔Y WAN leg | 188.10 ms | **+187.16 ms** |

The gap between All Cloud and All Edge (+157 ms) is the WAN leg; the gap between All Edge and local
(+30 ms) is the client link. **That decomposition is the point of this baseline.**

## Run it on the laptop

```powershell
cd C:\Users\User\Work\FYP\Final-year-project
.\venv\Scripts\python.exe tools\local_bench.py --workload medium --duration 20
```
It prints the new report id and writes `logs/reports/<id>/`. Copy that folder back here (or just the
`<id>.json`) and the row drops into the table above with
`.\compare.cmd --ids <laptop-id>,20261130-174504,20261130-174721 --baseline local`.

## Caveats

1. **Headless is a lower bound** — it skips a real present/compositor cost. Quote windowed runs.
2. The bench caps itself at 60 Hz like the real tick rate; if a machine cannot hold it, `ticks/s`
   and `z_fps` fall below 60 and the validity gate flags the row — that is the finding ("this
   client cannot host the game at this workload"), not a failed run.
3. Nothing here is networked: `rtt`/`rtt_zy` are 0 by definition, so the `rtt 0` gate is skipped for
   `placement: local` (the frame-rate gate still applies).
4. `FYP_LOCAL_RAW=1` removes the safe overlay, i.e. a normal match where the player can die — useful
   to see how long a real session lasts, not for a measurement.
