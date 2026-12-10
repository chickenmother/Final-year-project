"""Frozen dataset registry, axis ordering constants, and cell-design helpers."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent

DOC = ROOT / "docs" / "tests_result.md"
HISTORY = ROOT / "docs" / "test_history.md"

# A median this close to the client's 10 s input window can be a floor;
# below it the censored frames cannot have shaped the median.
CENSOR_SHADOW_MS = 5000.0

LATEST = "session_20261206"

# Local floors are read by the baseline block, not by the grid: a local run has
# no placement and no injected condition, so it cannot be a combination row.
LOCAL_DATASETS = ("local_floor", "local_floor_on_z")
# A second session whose rows belong in the same table (the real-link condition, measured
# after the main session). Marked in the table so a reader can see which build produced
# them; the protocol is identical.
EXTRA = (
    "condition_cross_20261207",
    "resolution_switch",
    "tier2_1080p60_capacity",
    "probe_1080p_capacity",
    "tier0_1080p30_baseline",
    "tier3_real_link",
    "tier4_spikes",
)
KEPT = (
    "recheck_20261205",
    "hardware_codec",
    "legacy_fallback",
    "local_floor",
    "local_floor_on_z",
    "hardware_1080p",
    "censoring_check",
    "x_nvenc",
    "native_render",
    "condition_cross_20261207",
    "resolution_switch",
    "tier2_1080p60_capacity",
    "probe_1080p_capacity",
    "tier0_1080p30_baseline",
    "tier3_real_link",
    "tier4_spikes",
    "refactor_parity_20261209",
    "gpu_ab_20261210",
)
# Why a dataset is kept, when "cannot be re-measured" would be wrong.
STATUS = {
    "hardware_1080p": "kept (encoder A/B, one build)",
    "condition_cross_20261207": "kept (real-link condition, 13 runs)",
    "resolution_switch": "kept (window-fix verification, 4 runs)",
    "tier2_1080p60_capacity": "kept (tier 2, 1080p60 at capacity, 30 runs)",
    "probe_1080p_capacity": "kept (1080p30 control + send-wait probes, 4 runs)",
    "tier0_1080p30_baseline": "kept (tier 0, 1080p30 100 ms baseline, 12 runs)",
    "tier3_real_link": "kept (tier 3, real-link grid with drain-isolated reruns, 66 runs)",
    "tier4_spikes": "kept (tier 4, 300 ms spike grid with drain-isolated reruns, 60 runs)",
    "refactor_parity_20261209": "kept (post-refactor equivalence spot-check, 12 runs)",
    "gpu_ab_20261210": "kept (GPU OpenGL 3.3 + h264_nvenc A/B matrix, 30 runs, TeamViewer-free)",
    "local_floor_on_z": "kept (the local floor on End Z, 27 runs)",
    "censoring_check": "kept (fix confirmation, 3 runs)",
    "x_nvenc": "kept (cloud-GPU arm, 3 runs)",
    "native_render": "kept (render-size A/B, 3 runs)",
    "recheck_20261205": "superseded (previous session)",
}

PLACEMENTS = {
    "all_cloud": "All Cloud",
    "offload_ab": "Offload A/B",
    "custom": "Offload D/E",
    "all_edge": "All Edge",
    "client_render": "client render",
    "legacy": "legacy auto",
}
ORDER = ["All Cloud", "Offload A/B", "Offload D/E", "All Edge", "client render", "legacy auto"]
# The axes in the order the document reads them: condition first (nothing
# injected, the baseline injection, then the transient), then resolution/rate,
# then load. Placement keeps ORDER above.
CONDITION_ORDER = [
    "none (real link)",
    "100 ms injected",
    "300 ms spike (5 s @ t=25 s)",
]
VIDEO_ORDER = ["1280x720 @ 60 Hz", "1920x1080 @ 30 Hz", "1920x1080 @ 60 Hz"]
WORKLOAD_ORDER = ["medium", "heavy", "stress (raster ×32)"]
SPIKE_TITLE = "300 ms spike on the X↔Y leg (5 s at t=25 s)"

REGIONS = {
    DOC: ("baseline", "combinations", "curves", "exceptions"),
    HISTORY: ("catalogue",),
}
FULL_SHEET = ROOT / "docs" / "reports" / LATEST / "sheets.md"


def _rank(value, order):
    return order.index(value) if value in order else len(order)


def row_sort_key(cell):
    """Placement, then resolution/rate, then load - the document's reading order."""
    placement, video, workload, _condition = cell
    return (
        _rank(placement, ORDER),
        _rank(video, VIDEO_ORDER),
        _rank(workload, WORKLOAD_ORDER),
    )


def designed_cells():
    """The cells the design requires, so an unrun cell still gets a row.

    Imported lazily: coverage imports this module for the cell definition, so a
    module-level import would be circular.
    """
    try:
        from tools import coverage

        cells, _waived = coverage.expand(coverage.load_design())
        return cells
    except Exception:  # a broken design must not kill the doc
        return set()
