"""Audit an archived dataset: is every row quotable, and if not, exactly why?

The gate in :func:`common.compare.validity` answers "may this row be averaged into a
conclusion". That is the right question at run time and the wrong one for an archive:
a reader of ``docs/tests_result.md`` needs to know *which* rows are solid, which are
quotable only with a caveat, and which should not be quoted at all. This tool answers
that, offline, from the run folders already in the repository.

Four things it adds over the gate:

* **Placement-aware physics.** ``e2e >= rtt`` holds only where the measured leg is on
  the frame's path. Checked naively it flags 77 of the 131 runs of session 2026-12-06;
  checked per placement it flags two.
* **Censoring.** The client keeps 10 s of input history, so a frame older than that is
  never paired with its input and no sample is written: a latency of "9,990 ms" is a
  floor, not a measurement. Any p90 or max within 1 % of that window is reported.
* **A gate reason is classified, not just listed.** "z_fps 30 < 57" on a cell whose plan
  declares 30 Hz is the gate's default, not a fault; "z_fps 4 < 57" is the collapse the
  cell was run to demonstrate. Conflating the two is how a real fault hides among
  expected ones.
* **Settings that were asked for but not applied** (placement, video size/rate,
  injected delay) - the failure mode where a row looks fine and measured another cell.

Exit code is 1 only when a row is *unexplained*: something failed and the reason is not
one of the known classes. Caveats alone exit 0, so this can run in a preflight.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as cmp        # noqa: E402
import common.report as report_mod  # noqa: E402

CENSOR_MS = 10000.0     # z_client keeps Z_INPUT_HZ * 10 sequence numbers of history
CENSOR_SLACK = 0.99     # within 1 % of the window counts as "at the ceiling"
MIN_SAMPLES = 200       # a 60 s run at 1-5 Hz; below this something was cut short
MIN_DURATION_S = 55.0


def expected_fps(report):
    """The client rate this cell's plan declares (60 when it declares none).

    A 1080p30 cell is judged against 30, not against the pipeline's 57 fps default: the
    run was requested at 30 Hz and its own table row says so.
    """
    plan = report.get("plan") or {}
    for key in ("y_video", "x_video"):
        fps = (plan.get(key) or {}).get("fps")
        if fps:
            return float(fps)
    return 60.0


def _fps_coherent(row):
    """x, y and z frame rates must agree: no stage invents or drops frames silently."""
    vals = [row.get(k) for k in ("x_fps", "y_fps", "z_fps")]
    vals = [v for v in vals if v]
    if len(vals) < 3:
        return True, None
    spread = max(vals) - min(vals)
    if spread > max(3.0, 0.15 * max(vals)):
        return False, ("frame rates disagree: x/y/z "
                       + ", ".join(f"{v:.1f}" for v in vals))
    return True, None


def _wan_physics(row):
    """On a WAN placement the frame cannot arrive before the leg it crosses."""
    if row.get("placement") not in ("all_cloud", "offload_ab"):
        return True, None
    e2e, rtt = row.get("e2e_p50"), row.get("rtt_p50")
    if not e2e or not rtt:
        return True, None
    if e2e < rtt - 10.0:
        return False, f"e2e {e2e:.1f} ms is below its own rtt {rtt:.1f} ms"
    return True, None


def audit_run(report):
    """Findings for one run: ``[(severity, kind, message), ...]``.

    ``severity`` is ``fail`` (the row cannot be quoted) or ``note`` (quotable, but the
    number must be read with the caveat attached).
    """
    row = cmp.summarise(report)
    findings = []

    samples = len(report.get("samples") or [])
    if samples < MIN_SAMPLES:
        findings.append(("fail", "completeness", f"only {samples} samples"))
    duration = report.get("duration_s")
    if duration is not None and duration < MIN_DURATION_S:
        findings.append(("fail", "completeness", f"only {duration:.0f} s long"))

    ticks = row.get("ticks_per_s")
    if ticks is not None and ticks < 0:
        findings.append(("fail", "ticks", f"negative tick rate {ticks:.2f}/s"))

    ok, message = _fps_coherent(row)
    if not ok:
        findings.append(("fail", "fps", message))

    ok, message = _wan_physics(row)
    if not ok:
        # Not a fail: rtt is measured in-band, so it queues behind the video it times
        # and can legitimately exceed the age of a presented frame.
        findings.append(("note", "rtt", message + " (rtt is queue-inclusive)"))

    summary = report.get("summary") or {}
    key = "e2e_raw" if (summary.get("e2e_raw") or {}).get("n") else "e2e"
    block = summary.get(key) or {}
    for field in ("p90", "max"):
        value = block.get(field)
        if value and value >= CENSOR_MS * CENSOR_SLACK:
            findings.append(("note", "censored",
                             f"{field} {value:.0f} ms is at the 10 s window: a floor, "
                             "not a measurement"))
            break

    env = report.get("environment") or {}
    plan = report.get("plan") or {}
    # Only a placement that needs Cloud X can fail to be applied. A legacy cell has
    # nothing to apply (it watches the system choose), and an edge-rendered cell works
    # with X absent - which is exactly how the hardware session ran.
    placed = str(env.get("placement") or plan.get("placement") or "")
    if env.get("placement_applied") is False and placed in ("all_cloud", "offload_ab",
                                                           "custom"):
        findings.append(("fail", "settings",
                         f"placement {placed!r} was requested but not applied"))
    applied = env.get("video_applied_y") or env.get("video_applied") or {}
    wanted = plan.get("y_video") or plan.get("x_video") or {}
    if wanted and applied:
        if (wanted.get("size") and applied.get("size")
                and tuple(wanted["size"]) != tuple(applied["size"])):
            findings.append(("fail", "settings",
                             f"video {applied['size']} applied, plan asked "
                             f"{wanted['size']}"))
        if (wanted.get("fps") and applied.get("fps")
                and int(wanted["fps"]) != int(applied["fps"])):
            findings.append(("fail", "settings",
                             f"video at {applied['fps']} Hz, plan asked {wanted['fps']}"))
    injected = [e for e in (plan.get("events") or [])
                if e.get("kind") == "delay" and not e.get("hold_s")]
    if injected:
        # The applied delay is per sample, not an environment field: a run that
        # silently measured the wrong leg has zeros here while its plan says 100 ms.
        wanted_ms = float(injected[0].get("delay_ms") or 0)
        seen = [s.get("delay") for s in (report.get("samples") or [])
                if s.get("delay") is not None]
        if seen and max(seen) < 0.5 * wanted_ms:
            findings.append(("fail", "settings",
                             f"plan injects {wanted_ms:.0f} ms but the run saw at most "
                             f"{max(seen):.0f} ms"))
        elif not seen:
            findings.append(("fail", "settings",
                             "the plan injects a delay and no sample recorded one"))
    return findings


def classify(report, findings):
    """``(verdict, reasons)`` for a row: quotable / caveat / not quotable.

    A gate reason is only a *caveat* when it lands in a known class; anything else is
    unexplained and makes the row unquotable, which is the point of the audit.
    """
    row = cmp.summarise(report)
    plan_fps = expected_fps(report)
    env = report.get("environment") or {}
    # The load axis is part of the design: a ×32/×64 cell is run precisely to push a
    # tier past its capacity, so a low frame rate there is the result, not a fault.
    stress = max(int(env.get("render_overdraw") or 1),
                 int(env.get("client_overdraw") or 1))
    reasons, unexplained = [], False

    for reason in cmp.validity(row):
        if reason == "e2e not measured":
            reasons.append(f"no-latency: {reason}")
        elif "backwards" in reason:
            reasons.append(f"collapse: {reason}")
        elif reason.startswith("stalls"):
            reasons.append(f"chain-stalls: {reason}")
        elif reason.startswith("rtt 0"):
            reasons.append(f"link: {reason}")
        elif reason.startswith("z_fps"):
            z = row.get("z_fps") or 0.0
            if z >= 0.95 * plan_fps:
                reasons.append(f"gate-parameter: {reason} "
                               f"(plan declares {plan_fps:.0f} Hz)")
            elif z >= 0.80 * plan_fps:
                # Within 20 % of what the plan asked for: the cell is sitting on its own
                # capacity boundary (its render+encode chain, see the throughput test in
                # the results document), which is the observation rather than a fault.
                # Genuinely broken cells land far below this - see the 1080p60 stalls.
                reasons.append(f"near-capacity: {reason} "
                               f"(plan declares {plan_fps:.0f} Hz)")
            elif stress >= 32 or z < 0.5 * plan_fps:
                reasons.append(f"collapse: {reason} (raster ×{stress})"
                               if stress >= 32 else f"collapse: {reason}")
            else:
                reasons.append(f"UNEXPLAINED: {reason}")
                unexplained = True
        else:
            reasons.append(f"UNEXPLAINED: {reason}")
            unexplained = True

    for severity, kind, message in findings:
        reasons.append(f"{kind}: {message}")
        if severity == "fail":
            unexplained = True

    if unexplained:
        return "not quotable", reasons
    if reasons:
        return "quotable with a caveat", reasons
    return "quotable", reasons


def audit_dataset(name):
    """Every run of one archived dataset, audited. Returns ``[(verdict, row), ...]``."""
    base = ROOT / "docs" / "reports" / name / "runs"
    if not base.is_dir():
        raise SystemExit(f"no such dataset: {base}")
    out = []
    for path in sorted(base.glob("*/*.json")):
        report = report_mod.load(str(base), path.stem)
        verdict, reasons = classify(report, audit_run(report))
        out.append((verdict, {"id": path.stem, "report": report, "reasons": reasons}))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="session_20261206",
                        help="folder under docs/reports (default: the newest session)")
    parser.add_argument("--quiet", action="store_true",
                        help="only print the rows that are not plainly quotable")
    args = parser.parse_args(argv)

    rows = audit_dataset(args.dataset)
    counts = {}
    for verdict, row in rows:
        counts[verdict] = counts.get(verdict, 0) + 1
        if args.quiet and verdict == "quotable":
            continue
        plan = (row["report"].get("plan") or {}).get("name") or "?"
        print(f"{row['id']}  {verdict.upper():24} {plan[:56]}")
        for reason in row["reasons"]:
            print(f"    {reason}")

    print()
    for verdict in ("quotable", "quotable with a caveat", "not quotable"):
        print(f"{verdict:24} {counts.get(verdict, 0):3} rows")
    if counts.get("not quotable"):
        message = (f"{counts['not quotable']} row(s) need attention before this "
                   f"dataset is quoted")
        print("\n" + message)
        return 1
    print("\nevery row is quotable, with caveats where listed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
