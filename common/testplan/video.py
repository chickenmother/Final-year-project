"""Video preset definitions, size/FPS parsing, and validation for test plans."""
from __future__ import annotations

VIDEO_PRESETS = ("current", "A0", "A1", "A2", "intra")

# Runtime X switching lands in WS2.3; the values are still recorded in the
# plan/report so a capture identifies which preset was intended.
VIDEO_SETTINGS = {
    "A0": {
        "gop": 30,
        "size": (1280, 720),
        "bitrate": 4_000_000,
        "intra_refresh": False,
    },
    "A1": {
        "gop": 120,
        "size": (1280, 720),
        "bitrate": 4_000_000,
        "intra_refresh": False,
    },
    "A2": {
        "gop": 120,
        "size": (960, 540),
        "bitrate": 4_000_000,
        "intra_refresh": False,
    },
    "intra": {
        "gop": 120,
        "size": (1280, 720),
        "bitrate": 4_000_000,
        "intra_refresh": True,
    },
}

VIDEO_SIZES = ((1920, 1080), (1280, 720), (960, 540), (640, 360))
VIDEO_FPS = (60, 30, 20, 15)
TICK_HZ = 60  # common.config.TICK_RATE; duplicated to avoid a cycle

_PRESET_NAMES = {preset.lower(): preset for preset in VIDEO_PRESETS}


class PlanError(ValueError):
    """Invalid plan; the message is meant for the control panel."""


def stream_every(fps):
    """Ticks between streamed frames for a target fps (60 Hz simulation)."""
    try:
        value = int(fps)
    except (TypeError, ValueError):
        raise PlanError(
            f"fps must be one of {', '.join(map(str, VIDEO_FPS))}"
        ) from None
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
    """Validate a partial video block; only the keys given are returned."""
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
    """Cloud X runtime ``video`` command for a preset, or ``None``."""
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
