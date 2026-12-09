"""Test-plan model shared by the Y test runner and the control panel."""
from __future__ import annotations

from common.testplan.model import (  # noqa: F401
    EVENT_KINDS,
    INPUT_PATTERNS,
    MAX_DELAY_MS,
    MAX_DURATION_S,
    MAX_HOLD_S,
    MAX_RENDER_OVERDRAW,
    MAX_WARMUP_S,
    MODES,
    MODE_OVERRIDE,
    PLACEMENTS,
    WORKLOADS,
    Event,
    Segment,
    TestPlan,
    _choice,
    _num,
    _overdraw,
    demo_plan,
)
from common.testplan.stats import (  # noqa: F401
    SUMMARY_KEYS,
    percentile,
    summarize,
)
from common.testplan.video import (  # noqa: F401
    TICK_HZ,
    VIDEO_FPS,
    VIDEO_PRESETS,
    VIDEO_SETTINGS,
    VIDEO_SIZES,
    PlanError,
    _PRESET_NAMES,
    parse_size,
    stream_every,
    video_payload,
    video_setting,
)
