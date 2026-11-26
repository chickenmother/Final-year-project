"""Per-test report files shared by Y and the Tk control panel.

A run owns one folder: ``logs/reports/<id>/`` holding ``<id>.json`` (what the
panel shows), ``<id>.csv`` (the same samples for spreadsheets) and ``<id>.png``
(the run graph, written by :mod:`common.graph`).  Reports written before the
folder layout stay valid: the listing and the loader read both the flat files
and the per-run folders.

The modules deliberately avoid pygame/av so they can be imported by tests and
by the Y tier without pulling in video dependencies.
"""
from __future__ import annotations

import csv
import json
import os
import time
from pathlib import Path

from common.testplan import TestPlan, summarize


def report_dir(root=None):
    """Return (and create) the report directory."""
    path = Path(root or ".") / "logs" / "reports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_id(when=None):
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(when))


def run_dir(directory, report_id, create=True):
    """Folder that owns one run's artefacts (``logs/reports/<id>/``)."""
    path = Path(directory) / str(report_id)
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def iter_reports(directory):
    """Report JSON paths, newest id first (per-run folders and legacy files)."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    paths = list(directory.glob("*.json")) + list(directory.glob("*/*.json"))
    return sorted(paths, key=lambda item: item.name, reverse=True)


def build(plan, started_at, ended_at, samples, events, environment=None,
          report_id=None):
    """Build the JSON-serialisable report dictionary."""
    if not isinstance(plan, TestPlan):
        raise TypeError("plan must be a TestPlan")
    start = time.time() if started_at is None else float(started_at)
    end = time.time() if ended_at is None else float(ended_at)
    local = time.localtime(start)
    return {
        "id": report_id or new_id(start),
        "date": time.strftime("%Y-%m-%d", local),
        "time": time.strftime("%H:%M:%S", local),
        "ended_time": time.strftime("%H:%M:%S", time.localtime(end)),
        "started_unix": round(start, 3),
        "ended_unix": round(end, 3),
        "duration_s": round(max(0.0, end - start), 2),
        "plan": plan.to_dict(),
        "environment": environment or {},
        "events": events or [],
        "samples": samples or [],
        "summary": summarize(samples or []),
    }


def _csv_fields(report):
    keys = []
    for sample in report.get("samples", []):
        for key in sample:
            if key not in keys:
                keys.append(key)
    return keys or ["t"]


def write(directory, report):
    """Write ``<id>/<id>.json`` + ``<id>.csv``; return the paths (and folder)."""
    directory = Path(directory)
    report_id = str(report["id"])
    folder = run_dir(directory, report_id)
    json_path = folder / f"{report_id}.json"
    csv_path = folder / f"{report_id}.csv"
    tmp = json_path.with_name(json_path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    os.replace(tmp, json_path)

    fields = _csv_fields(report)
    with open(csv_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for sample in report.get("samples", []):
            writer.writerow(sample)
    return {"dir": str(folder), "json": str(json_path), "csv": str(csv_path),
            "png": str(folder / f"{report_id}.png")}


def _meta(report):
    plan = report.get("plan") or {}
    return {
        "id": report.get("id"),
        "date": report.get("date"),
        "time": report.get("time"),
        "duration_s": report.get("duration_s"),
        "name": plan.get("name"),
        "mode": plan.get("mode"),
        "workload": plan.get("workload"),
        "video_preset": plan.get("video_preset"),
        "summary": report.get("summary", {}),
    }


def list_reports(directory, limit=50):
    """Newest-first metadata for the panel/report history."""
    out = []
    for path in iter_reports(directory):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                report = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(report, dict):
            continue
        meta = _meta(report)
        meta["file"] = str(path)
        meta["folder"] = str(path.parent)
        out.append(meta)
        if len(out) >= limit:
            break
    return out


def load(directory, report_id):
    """Load one report by id (a bare id, a filename or a full path)."""
    directory = Path(directory)
    name = Path(str(report_id)).name
    if not name.endswith(".json"):
        name += ".json"
    stem = Path(name).stem
    candidates = [directory / stem / name,      # per-run folder
                  directory / name]             # legacy flat file
    for path in candidates:
        if path.is_file():
            with open(path, "r", encoding="utf-8") as handle:
                report = json.load(handle)
            if not isinstance(report, dict):
                raise ValueError(f"{path} is not a report object")
            return report
    raise FileNotFoundError(f"report {stem} not found in {directory}")
