"""Print one report's summary + WS3.5 chain fields.

    python tools/report_peek.py logs/reports/20261126-151214
    python tools/report_peek.py logs/reports/20261126-151214/20261126-151214.json

A report id (with or without ``.json``) resolves inside the per-run folder and
falls back to the legacy flat file, so either form works.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import report as report_mod  # noqa: E402


path = Path(sys.argv[1])
if path.is_dir():
    path = path / f"{path.name}.json"
if not path.is_file():                       # a bare id: look it up
    path = next((candidate for candidate in
                 report_mod.iter_reports(path.parent)
                 if candidate.stem == path.stem), path)
with open(path, encoding="utf-8") as handle:
    report = json.load(handle)
print(f"report: {path}")
png = path.with_suffix(".png")
print(f"graph : {png if png.is_file() else '(not written)'}")
print(json.dumps(report.get("summary"), indent=1))
env = report.get("environment") or {}
for key in ("placement", "placement_table", "mode_final", "crossings",
            "stream_tier", "pixels_format", "stalls", "encode_fps",
            "stage_p50", "stage_p50_x", "channels", "channels_x", "chain"):
    if key in env:
        print(f"{key}: {json.dumps(env[key])}")
