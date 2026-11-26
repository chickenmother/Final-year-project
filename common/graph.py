"""Per-run graphs for the test reports (WS4.2).

``scale()`` turns a run's samples into plain geometry — panels, series points,
ticks and event markers — so the Tk panel can draw it on a Canvas and
:func:`png` can render the very same picture with Pillow (already a dependency
on every tier).  No matplotlib: the pinned requirements stay untouched and the
graph looks identical on X, Y and Z.

Nothing here imports tkinter, pygame or websockets, so it is unit-testable and
usable from Y when it writes ``logs/reports/<id>/<id>.png``.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# (key, legend label, colour) — keep the labels ASCII: the PNG uses a font that
# must resolve the same way on every machine.
LATENCY = (("e2e", "input->display", "#c0392b"),
           ("rtt", "RTT X<->Y", "#2c7fb8"),
           ("delay", "injected", "#7f8c8d"))
FPS = (("x_fps", "X fps", "#8e44ad"),
       ("y_fps", "Y fps", "#16a085"),
       ("z_fps", "Z fps", "#d35400"))
PANELS = (("latency (ms)", LATENCY), ("fps", FPS))

EVENT_COLOURS = {"delay": "#7f8c8d", "mode": "#c0392b",
                 "pattern": "#16a085", "pause": "#8e44ad"}


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def series(samples, keys):
    """``{key: [(t, value), ...]}`` for the keys present in ``samples``."""
    out = {key: [] for key in keys}
    for sample in samples or []:
        if not isinstance(sample, dict):
            continue
        t = _number(sample.get("t"))
        if t is None:
            continue
        for key in keys:
            value = _number(sample.get(key))
            if value is not None:
                out[key].append((t, value))
    return out


def _nice_max(value, floor):
    """Round a peak up to a readable axis top (1, 1.5, 2, 2.5 … 10 x 10**n)."""
    value = max(float(value or 0.0), float(floor))
    magnitude = 10 ** math.floor(math.log10(value))
    for factor in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if value <= magnitude * factor + 1e-9:
            return magnitude * factor
    return magnitude * 10


def _nice_step(span, target=5):
    """Tick spacing that gives ~``target`` readable labels over ``span``."""
    raw = span / target if target else span
    for step in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600):
        if raw <= step:
            return float(step)
    return 600.0


def scale(samples, width, height, events=None, panels=PANELS,
          left=46, right=12, top=28, bottom=28, gap=20):
    """Pure geometry for one graph (no I/O, no Tk).

    Returns ``{"width", "height", "panels": [...], "events": [...],
    "x_ticks": [...], "x_max", "empty"}``.  Every point is already in pixel
    coordinates, so a Canvas and Pillow draw exactly the same picture.
    """
    width, height = max(160, int(width)), max(110, int(height))
    samples = [s for s in (samples or []) if isinstance(s, dict)]
    times = [t for t in (_number(s.get("t")) for s in samples) if t is not None]
    x_max = max(times) if times else 0.0
    x0, x1 = left, max(left + 10, width - right)
    rows = len(panels)
    usable = height - top - bottom - gap * (rows - 1)
    panel_h = max(24.0, usable / rows)
    out = {"width": width, "height": height, "x_max": x_max,
           "left": x0, "right": x1, "panels": [], "events": [],
           "x_ticks": [], "empty": not samples}

    def px(t):
        return x0 + (x1 - x0) * (t / x_max) if x_max > 0 else x0

    for index, (title, entries) in enumerate(panels):
        ptop = top + index * (panel_h + gap)
        pbot = ptop + panel_h
        values = series(samples, [key for key, _label, _colour in entries])
        peak = max((value for points in values.values()
                    for _t, value in points), default=0.0)
        y_max = _nice_max(peak, 10.0)
        block = {"title": title, "top": ptop, "bottom": pbot,
                 "y_max": y_max, "y_ticks": [], "series": []}
        for fraction in (0.0, 0.5, 1.0):
            value = y_max * fraction
            block["y_ticks"].append(
                {"value": value, "y": pbot - (pbot - ptop) * fraction,
                 "label": f"{value:g}"})
        for key, label, colour in entries:
            points = [(px(t), pbot - (pbot - ptop) * (value / y_max))
                      for t, value in values.get(key, [])]
            if points:                       # keep the legend clean
                block["series"].append({"key": key, "label": label,
                                        "color": colour, "points": points})
        out["panels"].append(block)

    if x_max > 0:
        step = _nice_step(x_max)
        t = 0.0
        while t <= x_max + 1e-9:
            label = f"{int(t)}s" if abs(t - round(t)) < 1e-9 else f"{t:g}s"
            out["x_ticks"].append({"t": t, "x": px(t), "label": label})
            t += step
    for event in events or []:
        if not isinstance(event, dict):
            continue
        at = _number(event.get("at_s"))
        if at is None or at > x_max:
            continue
        kind = str(event.get("kind") or "")
        out["events"].append({"x": px(at), "kind": kind,
                              "color": EVENT_COLOURS.get(kind, "#444444"),
                              "label": f"{kind} {event.get('value', '')}".strip()})
    return out


def _font(size):
    """A TrueType font when one is present, else Pillow's bitmap default."""
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "Helvetica.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except (OSError, ValueError):
            continue
    return ImageFont.load_default()


def png(report, path, width=900, height=430):
    """Render a report's samples + events to a PNG; return the path."""
    report = report or {}
    geometry = scale(report.get("samples"), width, height, report.get("events"))
    image = Image.new("RGB", (geometry["width"], geometry["height"]), "#ffffff")
    draw = ImageDraw.Draw(image)
    font, small = _font(12), _font(9)
    plan = report.get("plan") or {}
    heading = "  ".join(str(part) for part in (
        report.get("id", "report"), plan.get("name", ""), plan.get("workload", ""),
        plan.get("placement", "")) if part)
    draw.text((geometry["left"], 2), heading, fill="#333333", font=small)
    if geometry["empty"]:
        draw.text((geometry["left"], geometry["height"] / 2 - 6), "no samples",
                  fill="#888888", font=font)

    for block in geometry["panels"]:
        for tick in block["y_ticks"]:
            draw.line([(geometry["left"], tick["y"]),
                       (geometry["right"], tick["y"])], fill="#e4e4e4")
            draw.text((4, tick["y"] - 6), tick["label"], fill="#666666",
                      font=small)
        draw.text((geometry["left"], block["top"] - 12), block["title"],
                  fill="#222222", font=small)
        legend_x = geometry["right"] - 4
        for entry in reversed(block["series"]):
            text_w = draw.textlength(entry["label"], font=small)
            legend_x -= text_w
            draw.text((legend_x, block["top"] - 12), entry["label"],
                      fill=entry["color"], font=small)
            legend_x -= 14
            draw.rectangle([legend_x, block["top"] - 9,
                            legend_x + 8, block["top"] - 2],
                           fill=entry["color"])
            legend_x -= 10
        for entry in block["series"]:
            if len(entry["points"]) > 1:
                draw.line(entry["points"], fill=entry["color"], width=1)

    top = geometry["panels"][0]["top"] if geometry["panels"] else 0
    bottom = geometry["panels"][-1]["bottom"] if geometry["panels"] else 0
    for marker in geometry["events"]:
        draw.line([(marker["x"], top), (marker["x"], bottom)],
                  fill=marker["color"])
    for tick in geometry["x_ticks"]:
        draw.text((tick["x"] - 10, geometry["height"] - 16), tick["label"],
                  fill="#666666", font=small)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path
