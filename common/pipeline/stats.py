"""Per-run channel counters, FlowGate, tick stats, and report telemetry."""
from __future__ import annotations

from common.pipeline.chain import PIXELS, _stage
from common.placement import CLIENT_TIER, STAGES

DEFAULT_CHAIN_TIMEOUT = 0.5  # seconds; a dead peer must not freeze the loop


class ChannelStats:
    """Per-run counters for the WS3.5 report fields."""

    def __init__(self):
        self.state_msgs = 0
        self.state_bytes = 0
        self.pixel_msgs = 0
        self.pixel_bytes = 0
        self.mirror_msgs = 0
        self.mirror_bytes = 0
        self.pixel_fmt = None
        self.stalls = 0
        self.stall_ticks = []
        self.encode_frames = 0
        self.encode_ms = 0.0
        self.stage_ms = {stage: 0.0 for stage in STAGES}
        self.stage_n = {stage: 0 for stage in STAGES}

    def crossing(self, kind, nbytes):
        if kind == PIXELS:
            self.pixel_msgs += 1
            self.pixel_bytes += int(nbytes)
        else:
            self.state_msgs += 1
            self.state_bytes += int(nbytes)

    def stall(self, tick=None):
        self.stalls += 1
        if tick is not None and len(self.stall_ticks) < 50:
            self.stall_ticks.append(int(tick))

    def mirror(self, nbytes):
        """State echoed back to keep Y's mirror current (E ran on X)."""
        self.mirror_msgs += 1
        self.mirror_bytes += int(nbytes)

    def set_pixel_format(self, fmt):
        """Remember which pixel encoding the D->E channel actually used."""
        if fmt:
            self.pixel_fmt = str(fmt)

    def stage(self, stage, ms):
        stage = _stage(stage)
        self.stage_ms[stage] += float(ms)
        self.stage_n[stage] += 1

    def stage_p50(self):
        """Mean ms per stage (the report labels it ``stage_p50`` anyway)."""
        return {
            stage: (
                round(self.stage_ms[stage] / self.stage_n[stage], 2)
                if self.stage_n[stage]
                else None
            )
            for stage in STAGES
        }

    def encoded(self, ms=0.0):
        self.encode_frames += 1
        self.encode_ms += float(ms)

    def snapshot(self):
        return {
            "state_msgs": self.state_msgs,
            "state_bytes": self.state_bytes,
            "pixel_msgs": self.pixel_msgs,
            "pixel_bytes": self.pixel_bytes,
            "mirror_msgs": self.mirror_msgs,
            "mirror_bytes": self.mirror_bytes,
            "pixel_fmt": self.pixel_fmt,
            "stalls": self.stalls,
            "stall_ticks": list(self.stall_ticks),
            "encode_frames": self.encode_frames,
            "stage_p50": self.stage_p50(),
        }


def merge_channels(into, other):
    """Fold ``other``'s counters into ``into`` (in place) and return ``into``."""
    for name in (
        "state_msgs",
        "state_bytes",
        "pixel_msgs",
        "pixel_bytes",
        "mirror_msgs",
        "mirror_bytes",
        "stalls",
        "encode_frames",
        "encode_ms",
    ):
        setattr(into, name, getattr(into, name) + getattr(other, name))
    for stage in STAGES:
        into.stage_ms[stage] += other.stage_ms[stage]
        into.stage_n[stage] += other.stage_n[stage]
    for tick in other.stall_ticks:
        if len(into.stall_ticks) < 50:
            into.stall_ticks.append(tick)
    return into


class FlowGate:
    """One-in-flight flow control for a stage chain (WS3.5)."""

    START = "start"
    SKIP = "skip"
    TIMEOUT = "timeout"

    def __init__(self, timeout=DEFAULT_CHAIN_TIMEOUT):
        self.timeout = float(timeout)
        self.tick = None
        self.since = 0.0
        self.timeouts = 0

    @property
    def busy(self):
        return self.tick is not None

    def begin(self, tick, now):
        """START when this tick may run, SKIP or TIMEOUT otherwise."""
        if self.tick is None:
            self.tick = int(tick)
            self.since = float(now)
            return self.START
        if float(now) - self.since > self.timeout:
            self.timeouts += 1
            self.tick = None
            return self.TIMEOUT
        return self.SKIP

    def done(self):
        self.tick = None

    def reset(self):
        self.tick = None
        self.timeouts = 0


def chain_timeout(rtt_ms):
    """Timeout for one chain round trip: ``max(0.5 s, 4 x RTT)``."""
    return max(DEFAULT_CHAIN_TIMEOUT, 4 * max(float(rtt_ms or 0.0), 0.0) / 1000)


def tick_stats(samples):
    """``(ticks_per_s, backwards_steps)`` over a report's samples."""
    points = []
    for sample in samples or []:
        try:
            tick = int(sample["tick"])
            t = float(sample["t"])
        except (KeyError, TypeError, ValueError):
            continue
        points.append((t, tick))
    if len(points) < 2:
        return None, 0
    backwards = sum(
        1 for first, second in zip(points, points[1:]) if second[1] < first[1]
    )
    span = points[-1][0] - points[0][0]
    advance = sum(
        second[1] - first[1]
        for first, second in zip(points, points[1:])
        if second[1] > first[1]
    )
    rate = round(advance / span, 2) if span > 0 else None
    return rate, backwards


def report_fields(
    channels,
    x_channels,
    chain=None,
    pixels_fmt=None,
    encode_fps=None,
    ticks_per_s=None,
    tick_backwards=0,
    chain_timeouts=0,
):
    """The WS3.5 keys a report always carries."""
    channels = dict(channels or {})
    x_channels = dict(x_channels or {})
    stream_tier = chain.stream_tier if chain is not None else None
    render_tier = chain.owner("D") if chain is not None else None
    encode_skipped = bool(chain is not None and stream_tier == CLIENT_TIER)
    return {
        "chain": chain.pattern if chain is not None else {},
        "crossings": len(chain.crossings) if chain is not None else 0,
        "stream_tier": stream_tier,
        "render_tier": render_tier,
        "encode_skipped": encode_skipped,
        "pixels_format": (
            None
            if encode_skipped
            else (
                channels.get("pixel_fmt")
                or (pixels_fmt if chain is not None else None)
            )
        ),
        "channels": channels,
        "channels_x": x_channels,
        "stalls": (
            int(channels.get("stalls") or 0) + int(x_channels.get("stalls") or 0)
        ),
        "encode_fps": (
            encode_fps if chain is not None and not encode_skipped else None
        ),
        "stage_p50": channels.get("stage_p50") or {},
        "stage_p50_x": x_channels.get("stage_p50") or {},
        "ticks_per_s": ticks_per_s if chain is not None else None,
        "tick_backwards": int(tick_backwards) if chain is not None else 0,
        "chain_timeouts": int(chain_timeouts) if chain is not None else 0,
    }


def chain_warning(chain, reply):
    """Warn when Cloud X accepted the table but did not confirm custom chains."""
    if chain is None or bool((reply or {}).get("custom")):
        return ""
    build = (reply or {}).get("x") or "unknown build"
    return f"Cloud X ({build}) did not confirm chain support; pull X to ws3.5"


def bytes_per_tick(channel, nbytes, tick_rate):
    """KB/s label for a channel's payload (report + panel)."""
    if not tick_rate:
        return 0.0
    return round(int(nbytes) * float(tick_rate) / 1024.0, 1)
