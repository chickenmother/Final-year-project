"""Dark dashboard palette, typography, ttk styling, and pure UI helpers."""
from __future__ import annotations

PALETTE = {
    "bg": "#0f172a",
    "surface": "#1e293b",
    "surface_alt": "#162033",
    "surface_hover": "#334155",
    "border": "#334155",
    "input_bg": "#0b1220",
    "text": "#f1f5f9",
    "text_muted": "#94a3b8",
    "text_dim": "#64748b",
    "accent": "#38bdf8",
    "accent_hover": "#0ea5e9",
    "accent_text": "#082f49",
    "success": "#22c55e",
    "success_bg": "#14532d",
    "success_fg": "#bbf7d0",
    "warning": "#f59e0b",
    "warning_bg": "#451a03",
    "warning_fg": "#fde68a",
    "danger": "#ef4444",
    "danger_bg": "#450a0a",
    "danger_fg": "#fecaca",
    "neutral_bg": "#334155",
    "neutral_fg": "#cbd5e1",
    "graph_bg": "#0b1220",
    "graph_grid": "#1e293b",
    "graph_axis": "#94a3b8",
    "graph_title": "#e2e8f0",
    "row_odd": "#0b1220",
    "row_even": "#111c2e",
    "select_bg": "#0369a1",
    "select_fg": "#f8fafc",
}

FONTS = {
    "title": ("Segoe UI", 11, "bold"),
    "section": ("Segoe UI", 9, "bold"),
    "body": ("Segoe UI", 9),
    "small": ("Segoe UI", 8),
    "mono": ("Consolas", 9),
    "mono_bold": ("Consolas", 9, "bold"),
    "mono_small": ("Consolas", 8),
    "kpi_value": ("Consolas", 11, "bold"),
    "kpi_label": ("Segoe UI", 8, "bold"),
    "badge": ("Segoe UI", 8, "bold"),
}

GRAPH_COLOR_MAP = {
    "#c0392b": "#f87171",
    "#2c7fb8": "#38bdf8",
    "#7f8c8d": "#94a3b8",
    "#8e44ad": "#c084fc",
    "#16a085": "#34d399",
    "#d35400": "#fb923c",
}

_PHASE_STYLES = {
    "running": ("RUNNING", "success_bg", "success_fg"),
    "warmup": ("WARM-UP", "warning_bg", "warning_fg"),
    "starting": ("STARTING", "warning_bg", "warning_fg"),
    "paused": ("PAUSED", "warning_bg", "warning_fg"),
    "error": ("ERROR", "danger_bg", "danger_fg"),
    "failed": ("FAILED", "danger_bg", "danger_fg"),
}


def graph_series_color(color):
    """Map light-background graph hex colors onto dark-canvas high-contrast tones."""
    if not color:
        return PALETTE["accent"]
    key = str(color).strip().lower()
    return GRAPH_COLOR_MAP.get(key, str(color).strip())


def phase_badge(phase):
    """Return pill label and colors for the active test runner phase."""
    key = str(phase or "idle").strip().lower()
    if key == "finished":
        return {"text": "FINISHED", "bg": "#0c4a6e", "fg": "#bae6fd"}
    if key in _PHASE_STYLES:
        label, bg_key, fg_key = _PHASE_STYLES[key]
        return {"text": label, "bg": PALETTE[bg_key], "fg": PALETTE[fg_key]}
    return {"text": "IDLE", "bg": PALETTE["neutral_bg"], "fg": PALETTE["neutral_fg"]}


def link_badge(connected, detail=""):
    """Return pill label and colors for the Y dashboard link state."""
    note = str(detail or "").strip()[:40]
    suffix = f"  {note}" if note else ""
    if connected is True:
        return {
            "text": f"connected{suffix}",
            "bg": PALETTE["success_bg"],
            "fg": PALETTE["success_fg"],
        }
    if connected is None:
        return {
            "text": f"connecting{suffix}",
            "bg": PALETTE["warning_bg"],
            "fg": PALETTE["warning_fg"],
        }
    return {
        "text": f"offline{suffix}" if note else "disconnected",
        "bg": PALETTE["danger_bg"],
        "fg": PALETTE["danger_fg"],
    }


def filter_plan_names(names, query):
    """Filter bundled plan filenames using a case-insensitive substring query."""
    items = list(names or ())
    needle = str(query or "").strip().lower()
    if not needle:
        return items
    return [name for name in items if needle in str(name).lower()]


def _metric_val(metrics_dict, key):
    val = (metrics_dict or {}).get(key)
    if val is None:
        return "-"
    text = str(val).strip()
    return text or "-"


def _compact_text(text, limit=30):
    val = str(text or "-").strip() or "-"
    if len(val) <= limit:
        return val
    return val[: max(1, limit - 1)] + "\u2026"


def kpi_summary(metrics_dict):
    """Derive 6 Hero KPI card value/subtitle strings from ``pm.metrics(state)``."""
    data = metrics_dict or {}
    placement_name = _metric_val(data, "placement_name")
    placement_desc = _compact_text(_metric_val(data, "placement"), 30)
    e2e = _metric_val(data, "e2e")
    e2e_raw = _metric_val(data, "e2e_raw")
    delay = _metric_val(data, "delay")
    z_fps = _metric_val(data, "z_fps")
    x_fps = _metric_val(data, "x_fps")
    y_fps = _metric_val(data, "y_fps")
    rtt = _metric_val(data, "rtt")
    rtt_zy = _metric_val(data, "rtt_zy")
    cpu = _metric_val(data, "cpu")
    rss = _metric_val(data, "rss")
    stream_res = _metric_val(data, "stream_res")
    mode = _metric_val(data, "mode")
    linked = _metric_val(data, "linked")
    z_state = _metric_val(data, "z")
    return {
        "placement_value": placement_name,
        "placement_sub": placement_desc,
        "e2e_value": f"{e2e} ms" if e2e != "-" else "-",
        "e2e_sub": f"raw {e2e_raw} ms \u00b7 tier {mode}",
        "fps_value": f"{z_fps} fps" if z_fps != "-" else "-",
        "fps_sub": f"X {x_fps} \u00b7 Y {y_fps}",
        "delay_value": f"{delay} ms" if delay != "-" else "-",
        "delay_sub": f"RTT {rtt} \u00b7 Z\u2194Y {rtt_zy} ms",
        "cpu_value": cpu,
        "cpu_sub": f"RSS {rss}",
        "res_value": stream_res,
        "res_sub": f"tier {mode} \u00b7 X:{linked} \u00b7 Z:{z_state}",
        "tier_value": mode,
        "tier_sub": f"X:{linked} \u00b7 Z:{z_state}",
        "rtt_value": f"{rtt} ms" if rtt != "-" else "-",
        "rtt_sub": f"Z\u2194Y {rtt_zy} ms",
    }


def apply_theme(root):
    """Apply the dark slate ``clam`` ttk theme across the Tk panel root."""
    from tkinter import ttk

    p = PALETTE
    root.configure(background=p["bg"])
    root.option_add("*Font", FONTS["body"])
    root.option_add("*TCombobox*Listbox*Background", p["surface"])
    root.option_add("*TCombobox*Listbox*Foreground", p["text"])
    root.option_add("*TCombobox*Listbox*selectBackground", p["select_bg"])
    root.option_add("*TCombobox*Listbox*selectForeground", p["select_fg"])

    style = ttk.Style(root)
    style.theme_use("clam")

    # Frames & containers
    style.configure("TFrame", background=p["bg"])
    style.configure("Surface.TFrame", background=p["surface"])
    style.configure("CardInset.TFrame", background=p["surface_alt"])
    style.configure("Footer.TFrame", background=p["surface_alt"])
    style.configure("Topbar.TFrame", background=p["surface_alt"])

    # Labels
    style.configure("TLabel", background=p["surface"], foreground=p["text"],
                    font=FONTS["body"])
    style.configure("Bg.TLabel", background=p["bg"], foreground=p["text"],
                    font=FONTS["body"])
    style.configure("Topbar.TLabel", background=p["surface_alt"],
                    foreground=p["text_muted"], font=FONTS["body"])
    style.configure("TopbarTitle.TLabel", background=p["surface_alt"],
                    foreground=p["accent"], font=FONTS["title"])
    style.configure("Muted.TLabel", background=p["surface"],
                    foreground=p["text_muted"], font=FONTS["small"])
    style.configure("Accent.TLabel", background=p["surface"],
                    foreground=p["accent"], font=FONTS["mono_bold"])
    style.configure("Mono.TLabel", background=p["surface"],
                    foreground=p["text"], font=FONTS["mono"])
    style.configure("Footer.TLabel", background=p["surface_alt"],
                    foreground=p["text_muted"], font=FONTS["mono_small"])

    # Cards
    style.configure("Card.TLabelframe", background=p["surface"],
                    bordercolor=p["border"], lightcolor=p["border"],
                    darkcolor=p["border"], relief="solid", borderwidth=1)
    style.configure("Card.TLabelframe.Label", background=p["surface"],
                    foreground=p["accent"], font=FONTS["section"])

    # Buttons
    style.configure("TButton", background=p["surface_hover"],
                    foreground=p["text"], bordercolor=p["border"],
                    lightcolor=p["border"], darkcolor=p["border"],
                    padding=(8, 4), relief="flat", font=FONTS["body"])
    style.map("TButton",
              background=[("disabled", p["surface_alt"]),
                          ("pressed", p["border"]),
                          ("active", "#475569")],
              foreground=[("disabled", p["text_dim"]),
                          ("active", p["text"])])

    style.configure("Primary.TButton", background=p["accent"],
                    foreground=p["accent_text"], bordercolor=p["accent"],
                    lightcolor=p["accent"], darkcolor=p["accent"],
                    padding=(8, 4), relief="flat", font=FONTS["section"])
    style.map("Primary.TButton",
              background=[("disabled", p["surface_alt"]),
                          ("pressed", "#0284c7"),
                          ("active", p["accent_hover"])],
              foreground=[("disabled", p["text_dim"]),
                          ("active", p["accent_text"])])

    style.configure("Danger.TButton", background=p["danger_bg"],
                    foreground=p["danger_fg"], bordercolor=p["danger"],
                    lightcolor=p["danger"], darkcolor=p["danger"],
                    padding=(8, 4), relief="flat", font=FONTS["body"])
    style.map("Danger.TButton",
              background=[("disabled", p["surface_alt"]),
                          ("pressed", "#991b1b"),
                          ("active", "#7f1d1d")],
              foreground=[("disabled", p["text_dim"]),
                          ("active", p["danger_fg"])])

    # Inputs
    style.configure("TEntry", fieldbackground=p["input_bg"],
                    foreground=p["text"], insertcolor=p["accent"],
                    bordercolor=p["border"], lightcolor=p["border"],
                    darkcolor=p["border"], padding=(4, 3))
    style.map("TEntry",
              fieldbackground=[("disabled", p["surface_alt"]),
                               ("readonly", p["input_bg"])],
              foreground=[("disabled", p["text_dim"])])

    style.configure("TCombobox", fieldbackground=p["input_bg"],
                    foreground=p["text"], background=p["surface_hover"],
                    arrowcolor=p["text_muted"], bordercolor=p["border"],
                    lightcolor=p["border"], darkcolor=p["border"],
                    padding=(4, 2))
    style.map("TCombobox",
              fieldbackground=[("readonly", p["input_bg"]),
                               ("disabled", p["surface_alt"])],
              foreground=[("readonly", p["text"]),
                          ("disabled", p["text_dim"])],
              selectbackground=[("readonly", p["input_bg"])],
              selectforeground=[("readonly", p["text"])],
              background=[("active", "#475569"), ("disabled", p["surface_alt"])])

    # Notebook tabs
    style.configure("Metrics.TNotebook", background=p["surface"],
                    borderwidth=0, tabmargins=(0, 2, 0, 0))
    style.configure("Metrics.TNotebook.Tab", background=p["surface_alt"],
                    foreground=p["text_muted"], padding=(10, 4),
                    borderwidth=0, font=FONTS["small"])
    style.map("Metrics.TNotebook.Tab",
              background=[("selected", p["surface_hover"]),
                          ("active", p["border"])],
              foreground=[("selected", p["accent"]),
                          ("active", p["text"])])

    # Treeviews
    style.configure("Treeview", background=p["input_bg"],
                    fieldbackground=p["input_bg"], foreground=p["text"],
                    rowheight=22, borderwidth=0, font=FONTS["mono_small"])
    style.configure("Treeview.Heading", background=p["surface_alt"],
                    foreground=p["text_muted"], font=FONTS["small"],
                    relief="flat", borderwidth=0)
    style.map("Treeview",
              background=[("selected", p["select_bg"])],
              foreground=[("selected", p["select_fg"])])
    style.map("Treeview.Heading",
              background=[("active", p["surface_hover"])])

    # Progress bar, separators, scrollbars
    style.configure("Accent.Horizontal.TProgressbar",
                    troughcolor=p["input_bg"], background=p["accent"],
                    bordercolor=p["border"], lightcolor=p["accent"],
                    darkcolor=p["accent"], thickness=10)
    style.configure("TSeparator", background=p["border"])
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar",
                        troughcolor=p["input_bg"],
                        background=p["surface_hover"],
                        arrowcolor=p["text_muted"],
                        bordercolor=p["input_bg"],
                        lightcolor=p["surface_hover"],
                        darkcolor=p["surface_hover"],
                        relief="flat")

    return style
