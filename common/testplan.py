"""Test-plan model shared by the Y test runner and the control panel.

A plan is deliberately small and JSON-friendly: the panel edits it, Y validates
it, applies it to the running match, and the report embeds it so a capture can
be reproduced later.

Timeline values are relative to the start of the measurement window (after the
warm-up).  Events do not have to be written in order; validation sorts them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math

WORKLOADS = ("light", "medium", "heavy")
MODES = ("auto", "cloud", "edge")
INPUT_PATTERNS = ("idle", "strafe", "circle", "figure8", "shoot")
EVENT_KINDS = ("delay", "mode", "pause", "pattern")
VIDEO_PRESETS = ("current", "A0", "A1", "A2", "intra")
# WS3.1 task placement axis; "legacy" keeps the whole-pipeline RTT fallback.
# WS3.5 adds "custom": an explicit per-stage table (placement_tasks).
PLACEMENTS = ("legacy", "all_cloud", "offload_ab", "all_edge", "client_render",
              "custom")

MAX_DELAY_MS = 400
MAX_DURATION_S = 600.0
MAX_WARMUP_S = 60.0
MAX_HOLD_S = 600.0
MAX_RENDER_OVERDRAW = 64     # WS5: per-frame render overdraw cap

MODE_OVERRIDE = {"auto": None, "cloud": "X", "edge": "Y"}

# Runtime X switching lands in WS2.3; the values are still recorded in the
# plan/report so a capture identifies which preset was intended.
VIDEO_SETTINGS = {
    "A0": {"gop": 30, "size": (1280, 720), "bitrate": 4_000_000,
           "intra_refresh": False},
    "A1": {"gop": 120, "size": (1280, 720), "bitrate": 4_000_000,
           "intra_refresh": False},
    "A2": {"gop": 120, "size": (960, 540), "bitrate": 4_000_000,
           "intra_refresh": False},
    "intra": {"gop": 120, "size": (1280, 720), "bitrate": 4_000_000,
              "intra_refresh": True},
}

# Explicit per-tier video settings (WS2.3 extension).  "fps" is the STREAM
# rate (60 Hz simulation / every N ticks), not the simulation tick rate, so
# changing it never touches determinism.  Fixed lists keep the comparison
# tables tidy; the runtime command accepts the same values.
VIDEO_SIZES = ((1920, 1080), (1280, 720), (960, 540), (640, 360))
VIDEO_FPS = (60, 30, 20, 15)
TICK_HZ = 60            # common.config.TICK_RATE; duplicated to avoid a cycle

SUMMARY_KEYS = ("rtt", "delay", "e2e", "e2e_raw", "rtt_zy", "x_fps", "y_fps",
                "z_fps", "x_encode", "x_encode_p95", "x_kf", "z_decode",
                "z_render", "present", "copy", "cpu_x", "cpu_y", "cpu_z",
                "rss_x", "rss_y", "rss_z")

_PRESET_NAMES = {preset.lower(): preset for preset in VIDEO_PRESETS}


def stream_every(fps):
    """Ticks between streamed frames for a target fps (60 Hz simulation)."""
    try:
        value = int(fps)
    except (TypeError, ValueError):
        raise PlanError(f"fps must be one of {', '.join(map(str, VIDEO_FPS))}") from None
    if value not in VIDEO_FPS:
        raise PlanError(f"fps must be one of {', '.join(map(str, VIDEO_FPS))}")
    return max(1, TICK_HZ // value)


def parse_size(raw, name="size"):
    """``[w, h]``, ``(w, h)`` or ``"960x540"`` -> validated ``(w, h)``."""
    token = raw
    if isinstance(token, str):
        parts = token.lower().replace(" ", "").split("x")
        if len(parts) != 2:
            raise PlanError(f"{name} must look like 960x540")
        token = parts
    try:
        size = (int(token[0]), int(token[1]))
    except (TypeError, ValueError, IndexError):
        raise PlanError(f"{name} must be a [width, height] pair") from None
    if size not in VIDEO_SIZES:
        options = ", ".join(f"{w}x{h}" for w, h in VIDEO_SIZES)
        raise PlanError(f"{name} must be one of {options}")
    return size


def video_setting(raw, name="video"):
    """Validate a partial video block; only the keys given are returned.

    A tier fills whatever is missing with its own startup values, so
    ``{"fps": 30}`` means "keep the size, stream at 30 fps".  The returned
    dict always carries ``stream_every`` next to ``fps`` so the streaming loop
    does not have to recompute it.
    """
    if raw in (None, {}, ""):
        return {}
    if not isinstance(raw, dict):
        raise PlanError(f"{name} must be an object")
    out = {}
    if raw.get("size") is not None:
        size = parse_size(raw["size"], f"{name}.size")
        out["size"] = [size[0], size[1]]
    if raw.get("fps") is not None:
        fps = int(raw["fps"]) if str(raw["fps"]).strip() else None
        if fps is not None:
            out["fps"] = fps
            out["stream_every"] = stream_every(fps)
    if raw.get("bitrate") is not None:
        try:
            bitrate = int(raw["bitrate"])
        except (TypeError, ValueError):
            raise PlanError(f"{name}.bitrate must be an integer") from None
        if not 100_000 <= bitrate <= 20_000_000:
            raise PlanError(f"{name}.bitrate must be 100000..20000000")
        out["bitrate"] = bitrate
    if raw.get("gop") is not None:
        try:
            gop = int(raw["gop"])
        except (TypeError, ValueError):
            raise PlanError(f"{name}.gop must be an integer") from None
        if not 1 <= gop <= 600:
            raise PlanError(f"{name}.gop must be 1..600")
        out["gop"] = gop
    if raw.get("intra_refresh") is not None:
        out["intra_refresh"] = bool(raw["intra_refresh"])
    return out


def video_payload(preset):
    """Cloud X runtime ``video`` command for a preset, or ``None``.

    ``None`` means "leave X alone": ``current`` keeps whatever FYP_X_* values
    X started with.  WS2.3 sends this to X; WS2.1/2.2 only recorded the name.
    """
    canonical = _PRESET_NAMES.get(str(preset or "").strip().lower())
    settings = VIDEO_SETTINGS.get(canonical)
    if settings is None:
        return None
    return {
        "t": "video",
        "gop": int(settings["gop"]),
        "size": [int(settings["size"][0]), int(settings["size"][1])],
        "bitrate": int(settings["bitrate"]),
        "intra_refresh": bool(settings["intra_refresh"]),
    }



class PlanError(ValueError):
    """Invalid plan; the message is meant for the control panel."""


def _num(raw, name, default=None):
    try:
        value = float(default if raw is None else raw)
    except (TypeError, ValueError):
        raise PlanError(f"{name} must be a number") from None
    if not math.isfinite(value):
        raise PlanError(f"{name} must be finite")
    return value


def _choice(raw, name, choices, default):
    value = str(raw if raw is not None else default).strip().lower()
    canonical = {str(choice).lower(): choice for choice in choices}
    if value not in canonical:
        raise PlanError(f"{name} must be one of {', '.join(choices)}")
    return canonical[value]


def _overdraw(raw):
    """Per-frame render overdraw (WS5): integer 1..MAX_RENDER_OVERDRAW, 1 = normal."""
    if raw is None:
        return 1
    if isinstance(raw, bool):
        raise PlanError("render_overdraw must be an integer")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise PlanError("render_overdraw must be an integer") from None
    if isinstance(raw, float) and float(raw) != value:
        raise PlanError("render_overdraw must be an integer")
    if not 1 <= value <= MAX_RENDER_OVERDRAW:
        raise PlanError(f"render_overdraw must be 1..{MAX_RENDER_OVERDRAW}")
    return value


@dataclass
class Event:
    at_s: float
    kind: str
    delay_ms: int = 0
    mode: str = ""
    pattern: str = ""
    hold_s: float | None = None

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            raise PlanError("each event must be an object")
        kind = _choice(raw.get("kind"), "event kind", EVENT_KINDS, "")
        if raw.get("at_s") is None:
            raise PlanError("event at_s is required")
        at_s = _num(raw.get("at_s"), "event at_s")
        hold = raw.get("hold_s")
        hold_s = None if hold is None else _num(hold, "event hold_s")
        ev = cls(at_s=at_s, kind=kind, hold_s=hold_s)
        if kind == "delay":
            try:
                ev.delay_ms = int(raw.get("delay_ms", 0))
            except (TypeError, ValueError):
                raise PlanError("delay_ms must be an integer") from None
        elif kind == "mode":
            ev.mode = _choice(raw.get("mode"), "event mode", MODES, "auto")
        elif kind == "pattern":
            ev.pattern = _choice(raw.get("pattern"), "event pattern",
                                 INPUT_PATTERNS, "idle")
        return ev

    def to_dict(self):
        out = {"at_s": round(float(self.at_s), 2), "kind": self.kind}
        if self.kind == "delay":
            out["delay_ms"] = int(self.delay_ms)
        elif self.kind == "mode":
            out["mode"] = self.mode
        elif self.kind == "pattern":
            out["pattern"] = self.pattern
        if self.hold_s is not None:
            out["hold_s"] = round(float(self.hold_s), 2)
        return out

    def value(self):
        if self.kind == "delay":
            return self.delay_ms
        if self.kind == "mode":
            return self.mode
        if self.kind == "pattern":
            return self.pattern
        return "pause"

    def label(self):
        if self.kind == "delay":
            return f"delay {self.delay_ms} ms"
        if self.kind == "mode":
            return f"mode {self.mode}"
        if self.kind == "pattern":
            return f"input {self.pattern}"
        return f"pause {self.hold_s or 0:g} s"


@dataclass
class Segment:
    """Display/runner-friendly part of the timeline."""

    kind: str
    start_s: float
    end_s: float
    value: object
    event_index: int = -1


@dataclass
class TestPlan:
    name: str = "untitled"
    warmup_s: float = 5.0
    duration_s: float = 60.0
    seed: int = 12345
    workload: str = "light"
    mode: str = "auto"
    video_preset: str = "current"
    # Explicit per-tier video settings (WS2.3 extension), applied at test start:
    # {"size": [w, h], "fps": n, "stream_every": k, "bitrate": b, "gop": g,
    #  "intra_refresh": bool}.  Empty means "the tier keeps its startup values".
    x_video: dict = field(default_factory=dict)
    y_video: dict = field(default_factory=dict)
    placement: str = "legacy"
    placement_tasks: dict = field(default_factory=dict)
    input_pattern: str = "strafe"
    events: list[Event] = field(default_factory=list)
    # WS5 "render load": draw the scene this many times per frame (identical
    # pixels, N x the raster work). 1 = the shipped game. Y applies it and
    # forwards it to End Z, so a client_render run can be loaded too.
    render_overdraw: int = 1
    # ... and the same knob for the CLIENT's own renderer only. Loading Z while
    # Y stays at 1 is how a weak client (no GPU path, or a 3D title) is modelled:
    # the two ends then render the same scene at different costs, which is the
    # asymmetry streaming exists for.
    client_overdraw: int = 1

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            raise PlanError("plan must be a JSON object")
        # 120, not 80: two canonical plans have 84-character names (the Offload-C
        # placement gap and the legacy spike), and cutting them meant a report
        # could not be matched back to the plan it ran.
        name = str(raw.get("name") or "untitled").strip()[:120] or "untitled"
        try:
            seed = int(raw.get("seed", 12345))
        except (TypeError, ValueError):
            raise PlanError("seed must be an integer") from None
        events = [Event.from_dict(e) for e in (raw.get("events") or [])]
        plan = cls(
            name=name,
            warmup_s=_num(raw.get("warmup_s"), "warmup_s", 5.0),
            duration_s=_num(raw.get("duration_s"), "duration_s", 60.0),
            seed=seed,
            workload=_choice(raw.get("workload"), "workload", WORKLOADS, "light"),
            mode=_choice(raw.get("mode"), "mode", MODES, "auto"),
            video_preset=_choice(raw.get("video_preset"), "video_preset",
                                 VIDEO_PRESETS, "current"),
            x_video=video_setting(raw.get("x_video"), "x_video"),
            y_video=video_setting(raw.get("y_video"), "y_video"),
            placement=_choice(raw.get("placement"), "placement", PLACEMENTS,
                              "legacy"),
            placement_tasks={str(key).strip().upper(): str(value).strip().upper()
                             for key, value in
                             (raw.get("placement_tasks") or {}).items()},
            input_pattern=_choice(raw.get("input_pattern"), "input_pattern",
                                  INPUT_PATTERNS, "strafe"),
            events=events,
            render_overdraw=_overdraw(raw.get("render_overdraw")),
            client_overdraw=_overdraw(raw.get("client_overdraw")),
        )
        plan.validate()
        return plan

    def to_dict(self):
        out = {
            "name": self.name,
            "warmup_s": round(float(self.warmup_s), 2),
            "duration_s": round(float(self.duration_s), 2),
            "seed": int(self.seed),
            "workload": self.workload,
            "mode": self.mode,
            "video_preset": self.video_preset,
            "placement": self.placement,
            "input_pattern": self.input_pattern,
            "events": [e.to_dict() for e in self.sorted_events()],
        }
        if self.placement == "custom":
            out["placement_tasks"] = dict(self.placement_tasks)
        if self.x_video:
            out["x_video"] = dict(self.x_video)
        if self.y_video:
            out["y_video"] = dict(self.y_video)
        if self.render_overdraw != 1:
            out["render_overdraw"] = int(self.render_overdraw)
        if self.client_overdraw != 1:
            out["client_overdraw"] = int(self.client_overdraw)
        return out

    def validate(self):
        if not self.name:
            raise PlanError("plan name must not be empty")
        if not 0.0 <= self.warmup_s <= MAX_WARMUP_S:
            raise PlanError(f"warmup_s must be 0..{MAX_WARMUP_S:g}")
        if not 0.1 <= self.duration_s <= MAX_DURATION_S:
            raise PlanError(f"duration_s must be 0.1..{MAX_DURATION_S:g}")
        if self.workload not in WORKLOADS:
            raise PlanError("workload is invalid")
        if self.mode not in MODES:
            raise PlanError("mode is invalid")
        if self.video_preset not in VIDEO_PRESETS:
            raise PlanError("video_preset is invalid")
        # Re-validate the explicit blocks: a plan built in code (tests) or
        # edited in the panel must not reach a tier with a bad size/fps.
        video_setting(self.x_video, "x_video")
        video_setting(self.y_video, "y_video")
        if not 1 <= int(self.render_overdraw) <= MAX_RENDER_OVERDRAW:
            raise PlanError(f"render_overdraw must be 1..{MAX_RENDER_OVERDRAW}")
        if not 1 <= int(self.client_overdraw) <= MAX_RENDER_OVERDRAW:
            raise PlanError(f"client_overdraw must be 1..{MAX_RENDER_OVERDRAW}")
        if self.placement not in PLACEMENTS:
            raise PlanError("placement is invalid")
        if self.placement == "custom":
            if not self.placement_tasks:
                raise PlanError("custom placement needs a task table")
            from common.placement import PlacementError, validate
            try:
                validate(self.placement_tasks, require_all=True)
            except PlacementError as exc:
                raise PlanError(str(exc)) from None
        elif self.placement_tasks:
            raise PlanError("placement_tasks is only used when placement is "
                            "'custom'")
        if self.input_pattern not in INPUT_PATTERNS:
            raise PlanError("input_pattern is invalid")
        for ev in self.events:
            if not 0.0 <= ev.at_s <= self.duration_s:
                raise PlanError(
                    f"event at {ev.at_s:g}s is outside the measurement window")
            if ev.hold_s is not None and not 0.1 <= ev.hold_s <= MAX_HOLD_S:
                raise PlanError(f"event hold_s must be 0.1..{MAX_HOLD_S:g}")
            if ev.kind == "delay":
                if not 0 <= ev.delay_ms <= MAX_DELAY_MS:
                    raise PlanError(f"delay_ms must be 0..{MAX_DELAY_MS}")
            elif ev.kind == "mode":
                if ev.mode not in MODES:
                    raise PlanError("event mode is invalid")
            elif ev.kind == "pattern":
                if ev.pattern not in INPUT_PATTERNS:
                    raise PlanError("event pattern is invalid")
            elif ev.kind == "pause" and ev.hold_s is None:
                raise PlanError("pause events need hold_s")
        return self._check_delay_windows()

    def _check_delay_windows(self):
        """Reject overlapping delay windows: the hold reset would cut them short.

        Sequential windows are fine (each one is cut at the next event's
        ``at_s``), but two windows that overlap have no defined winner — the
        older event's reset can clear the newer delay early.
        """
        windows = sorted((ev for ev in self.events
                          if ev.kind == "delay" and ev.hold_s),
                         key=lambda ev: ev.at_s)
        for previous, current in zip(windows, windows[1:]):
            end = previous.at_s + float(previous.hold_s)
            if current.at_s < end:
                raise PlanError(
                    f"delay {current.delay_ms} ms at {current.at_s:g}s starts "
                    f"inside the window {previous.at_s:g} -> {end:g}s "
                    f"({previous.delay_ms} ms)")
        return self

    def sorted_events(self):
        return sorted(self.events, key=lambda e: (e.at_s, EVENT_KINDS.index(e.kind)))

    def mode_override(self):
        return MODE_OVERRIDE.get(self.mode)

    def video_settings(self):
        settings = VIDEO_SETTINGS.get(self.video_preset)
        return dict(settings) if settings else None

    def video_command(self):
        """Runtime X ``video`` command for this plan; ``None`` for ``current``."""
        return video_payload(self.video_preset)

    def placement_table(self):
        """Task table for this plan's placement; ``None`` for ``legacy``."""
        if self.placement == "legacy":
            return None
        # Imported lazily: common.placement imports this module's percentile.
        from common.placement import pattern_table, validate
        if self.placement == "custom":
            return validate(self.placement_tasks, require_all=True)
        return pattern_table(self.placement)

    def segments(self):
        """Return non-overlapping display segments for the timeline UI."""
        events = self.sorted_events()
        result = []

        def add(kind, start, stop, value, index=-1):
            if stop > start:
                result.append(Segment(kind, round(start, 2), round(stop, 2),
                                      value, index))

        by_kind = {kind: [e for e in events if e.kind == kind] for kind in EVENT_KINDS}
        add("delay", 0.0, self.duration_s, 0)
        for i, ev in enumerate(by_kind["delay"]):
            stop = self.duration_s
            if i + 1 < len(by_kind["delay"]):
                stop = by_kind["delay"][i + 1].at_s
            if ev.hold_s is not None:
                stop = min(stop, ev.at_s + ev.hold_s)
            add("delay", ev.at_s, stop, ev.delay_ms, events.index(ev))
        add("mode", 0.0, self.duration_s, self.mode)
        for i, ev in enumerate(by_kind["mode"]):
            stop = self.duration_s
            if i + 1 < len(by_kind["mode"]):
                stop = by_kind["mode"][i + 1].at_s
            if ev.hold_s is not None:
                stop = min(stop, ev.at_s + ev.hold_s)
            add("mode", ev.at_s, stop, ev.mode, events.index(ev))
        add("pattern", 0.0, self.duration_s, self.input_pattern)
        for i, ev in enumerate(by_kind["pattern"]):
            stop = self.duration_s
            if i + 1 < len(by_kind["pattern"]):
                stop = by_kind["pattern"][i + 1].at_s
            add("pattern", ev.at_s, stop, ev.pattern, events.index(ev))
        for ev in by_kind["pause"]:
            add("pause", ev.at_s, min(self.duration_s, ev.at_s + ev.hold_s),
                "pause", events.index(ev))
        return result


def percentile(values, q):
    """Linear-interpolated percentile (q in 0..1); None for no values."""
    data = sorted(values)
    if not data:
        return None
    if len(data) == 1:
        return data[0]
    pos = (len(data) - 1) * max(0.0, min(1.0, q))
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return data[lo]
    return data[lo] + (data[hi] - data[lo]) * (pos - lo)


def summarize(samples, keys=SUMMARY_KEYS):
    """p50/p90/p99/max for each metric, skipping paused/invalid samples."""
    result = {}
    for key in keys:
        values = []
        for sample in samples:
            if sample.get("paused"):
                continue
            value = sample.get(key)
            if value is None or isinstance(value, bool):
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                values.append(value)
        if not values:
            result[key] = {"n": 0}
            continue
        result[key] = {
            "n": len(values),
            "mean": round(sum(values) / len(values), 2),
            "p50": round(percentile(values, 0.50), 2),
            "p90": round(percentile(values, 0.90), 2),
            "p99": round(percentile(values, 0.99), 2),
            "max": round(max(values), 2),
        }
    return result


def demo_plan():
    """Small plan used by tools/test_cli.py and the smoke test."""
    return TestPlan(
        name="delay/pause smoke",
        warmup_s=2.0,
        duration_s=10.0,
        workload="light",
        mode="auto",
        input_pattern="strafe",
        events=[
            Event(at_s=2.0, kind="delay", delay_ms=100, hold_s=3.0),
            Event(at_s=6.0, kind="pause", hold_s=2.0),
        ],
    )

