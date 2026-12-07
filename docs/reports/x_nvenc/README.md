# Cloud X on NVENC — the accelerator measured on the box that owns it

The earlier hardware work rebuilt **Y** (`docs/reports/hardware_1080p/`) because only Y could be
restarted freely. This folder does it on **Cloud X**, the tier that renders *and* encodes, using the
instrumentation added on 2026-12-07: X now names its encoder in its stats, so a hardware arm is
self-identifying instead of indistinguishable from a software one.

Setup: **All Cloud, 1920×1080 @ 60 Hz, medium, 100 ms injected** — the cell whose collapse needs
explaining. X started with `FYP_X_ENCODER=h264_nvenc` (GTX 1070, Pascal NVENC); Y and Z unchanged.
3 repeats, same plan, same session as the software baseline.

## The two arms

| arm | X encode p50 | X busy | GPU encoder | X fps | Z fps | frames censored |
|---|---|---|---|---|---|---|
| `libx264` (`docs/reports/censoring_check/`, 3 runs) | **19.19 ms** | 18.1 % | **0.0 %** | 3.0 | 3.8 | 35 / 89 / 132 |
| `h264_nvenc` (this folder, 2 runs) | **18.24 ms** | 15.8 % | **14.5 / 15.4 %** | 4.0 / 0.0 | 4.2 / 0.1 | 132 / 151 |

The counters are the point: **0.0 %** proves the baseline never touched the accelerator, **14.5-15.4 %**
proves this arm did. `environment.codecs.x` records `h264_nvenc` in both kept runs, and
`environment.machine.x.gpu` names the card (GTX 1070).

**One run of this arm is excluded.** The first attempt, `20261207-160207`, had X and Y at 4 fps and Z at
**0.3 fps** in the same run - internally incoherent - and `tools/audit_session.py` marked it not
quotable on exactly that ground. It is kept in `logs/reports/`.

## What it shows

**Hardware encoding is worth 0.95 ms per frame here — 5 % of the stage — and changes nothing about the
collapse.** That is the same answer the Y-side experiment gave (12.1 → 12.2 ms at 1080p60), now
measured on the other machine with a different GPU, which is what makes it a property of the code
rather than of one box.

The reason is in the stage breakdown rather than in the codec: of the ~19 ms X spends per frame,
**8.1 ms is the CPU-side `RGBA → yuv420p` conversion** (measured directly), ~4 ms the transform and the
rest copy/upload. NVENC replaces the transform and adds an upload. To remove the conversion the frame
would have to be *born* on the GPU — a zero-copy renderer, which is future work.

## Caveat on this arm - and it is a real one

**End Z was degraded throughout this arm**: 0.3, 4.2 and 0.1 fps across the three attempts, against
3.8 fps in the baseline. Only one kept run had a working client, which is why the e2e and censored
columns here are **not** comparable with the baseline and are not claimed. The result this folder
stands on is the **encode stage**: 18.24 ms in both kept runs, against 19.19 ms for `libx264`, with
the GPU counters showing the accelerator active.

The Z-side regression appeared after an X link drop earlier in the afternoon and needs a look before
the next session (`logs/y.out`, 15:55-16:01). Until then this arm should be quoted for X's encode cost
and explicitly **not** for latency or client frame rate - which is what the audit's caveat on both rows
says, in the data rather than in a footnote.
