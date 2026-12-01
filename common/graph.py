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


BAR_COLOURS = {"all_cloud": "#c0392b", "offload_ab": "#2c7fb8",
               "all_edge": "#16a085", "local": "#7f8c8d",
               "custom": "#8e44ad", "legacy": "#d35400"}
BAR_PANELS = ("e2e p50 (ms)", "e2e − legs·rtt (ms)")


def _short(label, limit=16):
    label = str(label or "")
    return label if len(label) <= limit else label[:limit - 1] + "…"


def _legs_of(row):
    legs = row.get("legs")
    if legs is not None:
        return int(legs)
    if str(row.get("render_tier") or "").strip().upper() == "Z":
        return 1            # WS5: a render-on-Z row always pays one hop
    chain = row.get("chain") or "—"
    if chain != "—":
        return int(row.get("crossings") or 0)
    return 1 if str(row.get("mode_final") or "").upper() == "X" else 0


def _leg_rtt_of(row):
    """RTT that prices one leg (WS5).

    A row whose render runs on End Z (``client_render``) crosses Y<->Z, so it is
    priced with the Z<->Y probe - the same rule as ``common.compare``.  Using
    the X<->Y probe there produced a *negative* pipeline share (the X probe is
    not on that path at all) and the bar chart crashed on it.
    """
    tier = str(row.get("render_tier") or "").strip().upper()
    if not tier:
        tier = "Z" if "→Z" in str(row.get("chain") or "") else ""
    if tier == "Z":
        return _number(row.get("rtt_zy_p50"))
    return _number(row.get("rtt_p50"))


def _bar_values(row, panel):
    """Value (and whiskers) for one row in one panel, or ``None``."""
    e2e = _number(row.get("e2e_p50"))
    if e2e is None:
        return None
    if panel == 0:
        return {"value": e2e,
                "low": _number(row.get("e2e_min")) or e2e,
                "high": _number(row.get("e2e_max")) or e2e}
    # panel 1: the latency the pipeline owns (e2e minus the legs it pays)
    legs, rtt = _legs_of(row), _leg_rtt_of(row)
    if not legs or rtt is None:
        return None
    value = round(e2e - legs * rtt, 2)
    if value <= 0:
        # A non-positive residual means the probe was inflated by load (or the
        # row pays no leg); a zero bar would read as "no pipeline cost".
        return None
    return {"value": value, "low": None, "high": None}


def bars(rows, width, height, left=64, right=16, top=34, bottom=46, gap=26,
         panels=BAR_PANELS):
    """Geometry for the per-configuration chart (bar = median, whisker = min/max).

    Pure numbers, like :func:`scale`: Pillow and the panel draw the same picture.
    Rows are expected from ``common.compare.aggregate()``.
    """
    width, height = max(240, int(width)), max(160, int(height))
    rows = [row for row in (rows or []) if isinstance(row, dict)]
    x0, x1 = left, max(left + 10, width - right)
    count = max(1, len(rows))
    usable = height - top - bottom - gap * (max(1, len(panels)) - 1)
    panel_h = max(30.0, usable / max(1, len(panels)))
    slot = (x1 - x0) / count
    bar_w = max(6.0, min(48.0, slot * 0.55))
    out = {"width": width, "height": height, "left": x0, "right": x1,
           "panels": [], "empty": not rows}

    for index, title in enumerate(panels):
        ptop = top + index * (panel_h + gap)
        pbot = ptop + panel_h
        values = [_bar_values(row, index) for row in rows]
        peak = max([entry["value"] for entry in values if entry] or [0.0])
        y_max = _nice_max(peak, 10.0)
        block = {"title": title, "top": ptop, "bottom": pbot, "y_max": y_max,
                 "y_ticks": [], "bars": []}
        for fraction in (0.0, 0.5, 1.0):
            value = y_max * fraction
            block["y_ticks"].append(
                {"value": value, "y": pbot - (pbot - ptop) * fraction,
                 "label": f"{value:g}"})

        def to_y(value):
            # Clamp inside the panel: a value above y_max, or a negative one (an
            # inflated probe), must never invert the rectangle - Pillow raises
            # "y1 must be >= y0" and the whole figure is lost.
            fraction = min(1.0, max(0.0, float(value) / y_max))
            return pbot - (pbot - ptop) * fraction

        for row_index, (row, entry) in enumerate(zip(rows, values)):
            centre = x0 + slot * (row_index + 0.5)
            item = {"label": _short(row.get("placement")),
                    "plan": _short(row.get("plan"), 22),
                    "n": row.get("n") or 1,
                    "centre": centre, "width": bar_w,
                    "color": BAR_COLOURS.get(row.get("placement"), "#555555")}
            if entry is None:
                item["value"] = None
            else:
                item.update(value=entry["value"], y=to_y(entry["value"]),
                            low=(None if entry["low"] is None
                                 else to_y(entry["low"])),
                            high=(None if entry["high"] is None
                                  else to_y(entry["high"])))
            block["bars"].append(item)
        out["panels"].append(block)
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


def bars_png(rows, path, width=900, height=430, heading=""):
    """Render the aggregate chart (bar = median, whisker = min/max); returns the path."""
    geometry = bars(rows, width, height)
    image = Image.new("RGB", (geometry["width"], geometry["height"]), "#ffffff")
    draw = ImageDraw.Draw(image)
    font, small, tiny = _font(12), _font(9), _font(8)
    if heading:
        draw.text((geometry["left"], 2), heading, fill="#333333", font=small)
    if geometry["empty"]:
        draw.text((geometry["left"], geometry["height"] / 2),
                  "no aggregated rows", fill="#888888", font=font)

    for block in geometry["panels"]:
        for tick in block["y_ticks"]:
            draw.line([(geometry["left"], tick["y"]),
                       (geometry["right"], tick["y"])], fill="#e4e4e4")
            draw.text((4, tick["y"] - 6), tick["label"], fill="#666666",
                      font=small)
        draw.text((geometry["left"], block["top"] - 14), block["title"],
                  fill="#222222", font=small)
        for bar in block["bars"]:
            if bar.get("value") is None:
                draw.text((bar["centre"] - 9, block["bottom"] - 10), "n/a",
                          fill="#999999", font=tiny)
                continue
            left = bar["centre"] - bar["width"] / 2
            right = bar["centre"] + bar["width"] / 2
            draw.rectangle([left, bar["y"], right, block["bottom"]],
                           fill=bar["color"], outline="#333333")
            if bar.get("high") is not None and bar.get("low") is not None:
                draw.line([(bar["centre"], bar["low"]),
                           (bar["centre"], bar["high"])], fill="#222222")
                for y in (bar["low"], bar["high"]):
                    draw.line([(bar["centre"] - 5, y), (bar["centre"] + 5, y)],
                              fill="#222222")
            draw.text((left, bar["y"] - 11), f"{bar['value']:.1f}",
                      fill="#222222", font=tiny)
            label = bar["label"] + (f" (n={bar['n']})" if bar["n"] > 1 else "")
            draw.text((bar["centre"] - 18, block["bottom"] + 2), label,
                      fill="#333333", font=tiny)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path
