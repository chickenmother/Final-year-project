"""WS4.3: reproducible test-matrix runner (orchestration only).

`tools/test_cli.py` drives one run; a campaign needs several repeats per plan, a
gap so End Z can re-attach, a retry when Y answers "no End Z is connected", and
a manifest that records what was measured and under which conditions.  That
logic lives here so it can be unit-tested with fake runners and fake clocks;
`tools/run_matrix.py` is the thin CLI that shells out to the test runner.

Ordering is **round-robin by repeat** (all plans once, then all plans again)
rather than plan-by-plan, so a slow drift in the link or the machines is spread
across every cell instead of landing on whichever plan ran last.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path

REPORT_RE = re.compile(r"^report (\d{8}-\d{6})", re.MULTILINE)
# Y's answer when the test starts before Z finished re-attaching.
Z_RECONNECT = "no End Z is connected"


def report_id(output):
    """The report id in a test runner's output, or ``None``."""
    match = REPORT_RE.search(output or "")
    return match.group(1) if match else None


def needs_retry(output):
    """True when the only problem was Z not being attached yet."""
    return Z_RECONNECT in (output or "")


def plan_name(path):
    """``tools/plans/ws4_2_x.json`` -> ``ws4_2_x``."""
    return Path(str(path)).stem


def cells(plans, repeat=1):
    """``[(plan, repeat_index)]`` in round-robin order."""
    repeat = max(1, int(repeat))
    return [(plan, index) for index in range(1, repeat + 1) for plan in plans]


def median(values):
    """Median of the finite values, or ``None``."""
    data = [float(value) for value in values if value is not None
            and math.isfinite(float(value))]
    if not data:
        return None
    return round(sorted(data)[len(data) // 2] if len(data) % 2
                 else sum(sorted(data)[len(data) // 2 - 1:
                                 len(data) // 2 + 1]) / 2, 2)


def _tail(text, lines=3):
    rows = [row for row in (text or "").strip().splitlines() if row.strip()]
    return " | ".join(rows[-lines:])


def run_cells(items, run, sleep, gap_s=3.0, retries=2, on_progress=None,
              before_cell=None):
    """Run every ``(plan, repeat)`` cell, retrying the Z-reconnect case.

    ``run(plan_path) -> output_text`` and ``sleep(seconds)`` are injected so
    tests need neither a live stack nor real waiting.  Each cell records its
    attempts, the report id (``None`` when it never produced one) and a short
    note from the failed output.
    """
    results = []
    for plan, repeat in items:
        attempt, output, rid = 1, "", None
        while True:
            if gap_s:
                sleep(gap_s)            # let Z re-attach between runs
            if before_cell:
                before_cell(plan, repeat, attempt)
            output = run(plan)
            rid = report_id(output)
            if rid or not needs_retry(output) or attempt > retries:
                break
            attempt += 1
            if on_progress:
                on_progress(plan, repeat, attempt, "retrying after Z reconnect")
        row = {
            "plan": plan_name(plan),
            "path": str(plan),
            "repeat": repeat,
            "attempts": attempt,
            "report": rid,
            "ok": bool(rid),
            "note": "" if rid else _tail(output),
        }
        results.append(row)
        if on_progress:
            on_progress(plan, repeat, attempt,
                        f"report {rid}" if rid else "FAILED")
    return results


def observed_video(reports):
    """Per-tier video settings the reports actually recorded.

    The campaign freeze is Y's environment, which the runner cannot see (it may
    not even run on Y), so the manifest carries what each run applied instead:
    ``video_applied`` (X) and ``video_applied_y`` (Y).
    """
    out = []
    for report in reports or []:
        env = (report or {}).get("environment") or {}
        for key, tier in (("video_applied", "x"), ("video_applied_y", "y")):
            block = env.get(key) or {}
            if block.get("size"):
                out.append({"tier": tier,
                            "size": list(block.get("size") or []),
                            "fps": block.get("fps"),
                            "stream_every": block.get("stream_every")})
    return out


def manifest(cells, *, started=None, finished=None, commit="", branch="",
             host="", y_uri="", x_uri="", video=None, link=None,
             repeat=1, gap_s=3.0, comparison=None, extra=None):
    """Session manifest: what ran, where, against which build and link."""
    reports = [cell["report"] for cell in cells if cell.get("report")]
    return {
        "started": started or datetime.now().isoformat(timespec="seconds"),
        "finished": finished or datetime.now().isoformat(timespec="seconds"),
        "commit": commit,
        "branch": branch,
        "host": host,
        "y_uri": y_uri,
        "x_uri": x_uri,
        "video_freeze": dict(video or {}),
        "link": dict(link or {}),
        "repeat": int(repeat),
        "gap_s": float(gap_s),
        "cells": list(cells),
        "reports": reports,
        "ok": all(cell.get("ok") for cell in cells) and bool(cells),
        "comparison": str(comparison) if comparison else None,
        **(extra or {}),
    }


def write_manifest(path, data):
    """Write the manifest JSON (parents created); returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path
