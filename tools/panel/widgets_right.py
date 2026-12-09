"""Right-column Tk widgets: run control, KPI cards, tabbed metrics, graph, reports."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import ttk

from tools.panel import state_model as sm
from tools.panel.theme import (
    FONTS,
    PALETTE,
    graph_series_color,
    kpi_summary,
    phase_badge,
)

METRIC_SPECS = (
    ("mode", "active tier"),
    ("linked", "X linked"),
    ("paused", "paused"),
    ("rtt", "RTT X<->Y ms"),
    ("delay", "injected ms"),
    ("e2e", "input->display ms"),
    ("e2e_raw", "raw ms"),
    ("rtt_zy", "RTT Z<->Y ms"),
    ("z", "Z"),
    ("z_display", "Z window"),
    ("x_fps", "X fps"),
    ("y_fps", "Y fps"),
    ("z_fps", "Z fps"),
    ("x_encode", "X encode p50 ms"),
    ("x_encode_p95", "p95 ms"),
    ("x_kf", "X keyframes/s"),
    ("x_kb", "frame KB"),
    ("task_sim", "sim p50 X / Y"),
    ("task_hit", "hit p50 X / Y"),
    ("task_render", "render p50 X / Y"),
    ("task_encode", "encode p50 X / Y"),
    ("offload", "offload (A/B state)"),
    ("z_decode", "Z decode ms"),
    ("z_render", "Z render ms"),
    ("z_present", "Z present ms"),
    ("load", "render load Y / Z"),
    ("decoder", "Z decoder"),
    ("y_kb", "Y frame KB"),
    ("gates", "gates"),
    ("panels", "panels"),
    ("cpu", "CPU core % X/Y/Z"),
    ("rss", "RSS MB X/Y/Z"),
)

EXTRA_METRIC_SPECS = (
    ("placement_name", "placement name"),
    ("placement", "placement"),
    ("chain", "chain (WS3.5)"),
    ("stream_res", "stream res"),
    ("x_video", "video X"),
    ("y_video", "video Y"),
)

_METRIC_LABELS = dict(METRIC_SPECS + EXTRA_METRIC_SPECS)
_WIDE_KEYS = {"placement", "chain"}

METRIC_TABS = (
    ("Overview", ("placement_name", "placement", "chain", "stream_res", "mode",
                  "linked", "z", "paused")),
    ("Latency & Tasks", ("e2e", "e2e_raw", "rtt", "delay", "rtt_zy", "offload",
                         "task_sim", "task_hit", "task_render", "task_encode")),
    ("Video & Encode", ("x_video", "y_video", "x_fps", "y_fps", "z_fps",
                        "x_encode", "x_encode_p95", "x_kf", "x_kb", "y_kb")),
    ("System", ("cpu", "rss", "z_display", "decoder", "load", "z_decode",
                "z_render", "z_present", "gates", "panels")),
)

_KPI_CARDS = (
    ("PLACEMENT", "placement_value", "placement_sub", PALETTE["accent"]),
    ("E2E LATENCY", "e2e_value", "e2e_sub", "#bae6fd"),
    ("Z FPS", "fps_value", "fps_sub", PALETTE["success"]),
    ("DELAY / RTT", "delay_value", "delay_sub", PALETTE["warning"]),
    ("CPU X / Y / Z", "cpu_value", "cpu_sub", "#c084fc"),
    ("RES & HZ", "res_value", "res_sub", "#38bdf8"),
)


class RunPanel(ttk.LabelFrame):
    """Run phase pill, progress bar, next-event indicator, and Start/Pause/Terminate."""

    def __init__(self, parent, callbacks, progress_var=None, next_var=None):
        super().__init__(parent, text="Run Control", style="Card.TLabelframe",
                         padding=(8, 6))
        self.columnconfigure(0, weight=1)
        self.progress_var = progress_var or tk.StringVar(value="idle")
        self.next_var = next_var or tk.StringVar(value="-")
        self.controls = {}

        top = ttk.Frame(self, style="Surface.TFrame")
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)

        pill = phase_badge("idle")
        self.phase_pill = tk.Label(
            top,
            text=pill["text"],
            bg=pill["bg"],
            fg=pill["fg"],
            font=FONTS["badge"],
            padx=8,
            pady=2,
        )
        self.phase_pill.grid(row=0, column=0, sticky="w", padx=(0, 8))

        ttk.Label(top, textvariable=self.progress_var,
                  font=FONTS["title"]).grid(row=0, column=1, sticky="w")

        next_box = ttk.Frame(top, style="Surface.TFrame")
        next_box.grid(row=0, column=2, sticky="e")
        ttk.Label(next_box, text="next:", style="Muted.TLabel").pack(side="left")
        ttk.Label(next_box, textvariable=self.next_var,
                  style="Accent.TLabel").pack(side="left", padx=(4, 0))

        self.bar = ttk.Progressbar(
            self, maximum=1.0, style="Accent.Horizontal.TProgressbar")
        self.bar.grid(row=1, column=0, sticky="ew", pady=(5, 5))

        buttons = ttk.Frame(self, style="Surface.TFrame")
        buttons.grid(row=2, column=0, sticky="ew")
        btn_specs = (
            ("start", "Start", "on_start", "Primary.TButton"),
            ("pause", "Pause", "on_pause", "TButton"),
            ("resume", "Resume", "on_resume", "TButton"),
            ("stop", "Terminate", "on_stop", "Danger.TButton"),
        )
        for key, text, cb_key, btn_style in btn_specs:
            self.controls[key] = ttk.Button(
                buttons, text=text, style=btn_style, command=callbacks[cb_key])
            self.controls[key].pack(side="left", padx=(0, 6))

    def set_phase(self, phase_name):
        """Update the colored phase badge from the active runner phase."""
        pill = phase_badge(phase_name)
        self.phase_pill.configure(text=pill["text"], bg=pill["bg"], fg=pill["fg"])


class MetricsPanel(ttk.LabelFrame):
    """6 Key Pick-Up KPI cards (3x2) above a grouped 4-tab telemetry notebook."""

    def __init__(self, parent):
        super().__init__(parent, text="Live Telemetry", style="Card.TLabelframe",
                         padding=(8, 4))
        self.columnconfigure(0, weight=1)
        self.metric_vars = {
            key: tk.StringVar(value="-")
            for key in _METRIC_LABELS
        }
        self.kpi_vars = {}
        self.tabs = {}

        kpi_grid = ttk.Frame(self, style="Surface.TFrame")
        kpi_grid.grid(row=0, column=0, sticky="ew", pady=(0, 3))
        cols = 3
        for col in range(cols):
            kpi_grid.columnconfigure(col, weight=1, uniform="kpi")
        for idx, (title, val_key, sub_key, accent_fg) in enumerate(_KPI_CARDS):
            r_idx, c_idx = divmod(idx, cols)
            card = tk.Frame(
                kpi_grid,
                bg=PALETTE["surface_alt"],
                highlightbackground=PALETTE["border"],
                highlightthickness=1,
                padx=7,
                pady=3,
            )
            pad_r = 0 if c_idx == cols - 1 else 5
            pad_b = 4 if r_idx == 0 else 0
            card.grid(row=r_idx, column=c_idx, sticky="nsew",
                      padx=(0, pad_r), pady=(0, pad_b))
            tk.Label(
                card,
                text=title,
                bg=PALETTE["surface_alt"],
                fg=PALETTE["text_muted"],
                font=FONTS["kpi_label"],
                anchor="w",
            ).pack(anchor="w")
            val_var = tk.StringVar(value="-")
            sub_var = tk.StringVar(value="-")
            self.kpi_vars[val_key] = val_var
            self.kpi_vars[sub_key] = sub_var
            tk.Label(
                card,
                textvariable=val_var,
                bg=PALETTE["surface_alt"],
                fg=accent_fg,
                font=FONTS["kpi_value"],
                anchor="w",
            ).pack(anchor="w")
            tk.Label(
                card,
                textvariable=sub_var,
                bg=PALETTE["surface_alt"],
                fg=PALETTE["text_dim"],
                font=FONTS["mono_small"],
                anchor="w",
            ).pack(anchor="w")

        self.notebook = ttk.Notebook(self, style="Metrics.TNotebook")
        self.notebook.grid(row=1, column=0, sticky="nsew")
        for tab_name, keys in METRIC_TABS:
            frame = ttk.Frame(self.notebook, style="Surface.TFrame",
                              padding=(6, 4))
            self._populate_tab(frame, tab_name, keys)
            self.notebook.add(frame, text=tab_name)
            self.tabs[tab_name] = frame

    def _populate_tab(self, frame, tab_name, keys):
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(3, weight=1)
        wide = [key for key in keys if key in _WIDE_KEYS]
        paired = [key for key in keys if key not in _WIDE_KEYS]

        row = 0
        for key in wide:
            ttk.Label(frame, text=_METRIC_LABELS[key],
                      style="Muted.TLabel").grid(
                row=row, column=0, sticky="nw", padx=(0, 8), pady=1)
            var = self.metric_vars.setdefault(key, tk.StringVar(value="-"))
            ttk.Label(frame, textvariable=var, style="Mono.TLabel",
                      wraplength=420, justify="left", anchor="w").grid(
                row=row, column=1, columnspan=3, sticky="ew", pady=1)
            row += 1

        for idx, key in enumerate(paired):
            r_off, col = divmod(idx, 2)
            target_row = row + r_off
            ttk.Label(frame, text=_METRIC_LABELS[key],
                      style="Muted.TLabel").grid(
                row=target_row, column=col * 2, sticky="w",
                padx=(0, 6), pady=1)
            var = self.metric_vars.setdefault(key, tk.StringVar(value="-"))
            ttk.Label(frame, textvariable=var, style="Mono.TLabel",
                      anchor="w").grid(
                row=target_row, column=col * 2 + 1, sticky="ew",
                padx=(0, 10), pady=1)

        if paired:
            row += (len(paired) + 1) // 2
        if tab_name == "Video & Encode":
            ttk.Label(
                frame,
                text="intra-refresh needs Z started with FYP_X_INTRA_REFRESH=1",
                style="Muted.TLabel",
            ).grid(row=row, column=0, columnspan=4, sticky="w", pady=(2, 0))

    def update_metrics(self, values):
        data = values or {}
        for key, var in self.metric_vars.items():
            var.set(data.get(key, "-"))
        summary = kpi_summary(data)
        for key, var in self.kpi_vars.items():
            var.set(summary.get(key, "-"))


class GraphCanvas(ttk.LabelFrame):
    """WS4.2: live or selected-report graph rendered on the dark dashboard canvas."""

    def __init__(self, parent):
        super().__init__(parent, text="Live / Report Graph",
                         style="Card.TLabelframe", padding=(8, 6))
        self.live_samples = []
        self.graph_report = None
        self.graph_var = tk.StringVar(value="live (no run yet)")
        ttk.Label(self, textvariable=self.graph_var, style="Accent.TLabel",
                  font=FONTS["mono_small"]).pack(anchor="w", pady=(0, 3))
        self.canvas = tk.Canvas(
            self,
            height=150,
            background=PALETTE["graph_bg"],
            highlightthickness=1,
            highlightbackground=PALETTE["border"],
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self.draw())

    def draw(self):
        """Redraw the canvas from the selected report, else the live run."""
        report = self.graph_report
        samples = (report or {}).get("samples") if report else self.live_samples
        events = (report or {}).get("events") if report else ()
        self.graph_var.set(sm.graph_caption(report, live=not report))
        self.canvas.delete("all")
        width = max(160, self.canvas.winfo_width() or 360)
        height = max(110, self.canvas.winfo_height() or 180)
        try:
            geometry = sm.graph_geometry(samples, width, height, events)
        except Exception:                     # a graph must never break the UI
            return
        left, right = geometry["left"], geometry["right"]
        if geometry["empty"]:
            self.canvas.create_text((left + right) / 2, height / 2,
                                    text="no samples yet",
                                    fill=PALETTE["text_dim"],
                                    font=FONTS["body"])
        for block in geometry["panels"]:
            for tick in block["y_ticks"]:
                self.canvas.create_line(left, tick["y"], right, tick["y"],
                                        fill=PALETTE["graph_grid"])
                self.canvas.create_text(4, tick["y"], text=tick["label"],
                                        anchor="w", fill=PALETTE["graph_axis"],
                                        font=("Consolas", 7))
            self.canvas.create_text(left, block["top"] - 10, text=block["title"],
                                    anchor="w", fill=PALETTE["graph_title"],
                                    font=FONTS["mono_small"])
            legend_x = right - 2
            for entry in reversed(block["series"]):
                color = graph_series_color(entry["color"])
                text_id = self.canvas.create_text(
                    legend_x, block["top"] - 10, text=entry["label"],
                    anchor="e", fill=color, font=("Consolas", 7))
                box = self.canvas.bbox(text_id)
                legend_x = (box[0] if box else legend_x) - 12
                self.canvas.create_rectangle(
                    legend_x, block["top"] - 13, legend_x + 8, block["top"] - 6,
                    fill=color, outline="")
                legend_x -= 8
            for entry in block["series"]:
                color = graph_series_color(entry["color"])
                points = [coord for point in entry["points"] for coord in point]
                if len(points) >= 4:
                    self.canvas.create_line(*points, fill=color, width=2)
        for marker in geometry["events"]:
            m_color = graph_series_color(marker["color"])
            self.canvas.create_line(marker["x"], geometry["panels"][0]["top"],
                                    marker["x"], geometry["panels"][-1]["bottom"],
                                    fill=m_color, dash=(2, 3))
        for tick in geometry["x_ticks"]:
            self.canvas.create_text(tick["x"], height - 6, text=tick["label"],
                                    fill=PALETTE["graph_axis"],
                                    font=("Consolas", 7))

    def set_report(self, report):
        """Show a report's graph (``None`` returns to the live view)."""
        self.graph_report = report or None
        self.draw()

    def collect_live_sample(self, state, current, previous):
        """Keep the running graph fed (and start a fresh one per run)."""
        if current in ("starting", "warmup") and previous not in (
                "starting", "warmup", "running", "paused"):
            self.live_samples = []
            self.graph_report = None
        if current in ("warmup", "running", "paused"):
            sample = sm.live_sample(state)
            if sample is not None:
                self.live_samples.append(sample)
                del self.live_samples[:-1200]      # 20 min at 1 Hz
            self.draw()

    def current_report_payload(self):
        return self.graph_report or {"id": "live",
                                     "samples": list(self.live_samples),
                                     "events": []}


class ReportsPanel(ttk.LabelFrame):
    """Report list, export/browse actions, and End Z launcher buttons."""

    def __init__(self, parent, callbacks):
        super().__init__(parent, text="Reports & Client Z",
                         style="Card.TLabelframe", padding=(8, 4))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.controls = {}

        self.report_tree = ttk.Treeview(
            self, columns=("id", "when", "name", "detail"), show="headings",
            height=4, selectmode="browse")
        for column, title, width in (("id", "id", 130), ("when", "when", 145),
                                     ("name", "plan", 170),
                                     ("detail", "summary", 260)):
            self.report_tree.heading(column, text=title)
            self.report_tree.column(column, width=width, anchor="w")
        self.report_tree.tag_configure("odd", background=PALETTE["row_odd"])
        self.report_tree.tag_configure("even", background=PALETTE["row_even"])
        self.report_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, orient="vertical",
                               command=self.report_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        hscroll = ttk.Scrollbar(self, orient="horizontal",
                                command=self.report_tree.xview)
        hscroll.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.report_tree.configure(yscrollcommand=scroll.set,
                                   xscrollcommand=hscroll.set)

        row = ttk.Frame(self, style="Surface.TFrame")
        row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(row, text="Refresh",
                   command=callbacks["on_refresh_reports"]).pack(side="left")
        ttk.Button(row, text="Open JSON",
                   command=callbacks["on_open_report"]).pack(side="left", padx=4)
        ttk.Button(row, text="Export CSV",
                   command=callbacks["on_export_csv"]).pack(side="left")
        ttk.Button(row, text="Browse\u2026",
                   command=callbacks["on_browse_report"]).pack(side="left",
                                                               padx=4)
        ttk.Button(row, text="Save graph\u2026",
                   command=callbacks["on_save_graph"]).pack(side="left")
        ttk.Separator(row, orient="vertical").pack(side="left", fill="y",
                                                   padx=8)
        self.controls["launch_z"] = ttk.Button(
            row, text="Launch Z (test)", style="Primary.TButton",
            command=callbacks["on_launch_z"])
        self.controls["launch_z"].pack(side="left")
        ttk.Button(row, text="Focus Z",
                   command=callbacks["on_focus_z"]).pack(side="left", padx=4)
        self.report_tree.bind("<<TreeviewSelect>>", callbacks["on_select_report"])

    def refresh(self, reports):
        self.report_tree.delete(*self.report_tree.get_children())
        idx = 0
        for row in sm.report_rows(reports):
            iid = row["id"]
            if self.report_tree.exists(iid):
                continue
            tag = "even" if idx % 2 == 0 else "odd"
            self.report_tree.insert("", "end", iid=iid, tags=(tag,),
                                    values=(row["id"], row["when"],
                                            row["name"], row["detail"]))
            idx += 1

    def selected_id(self):
        selection = self.report_tree.selection()
        return selection[0] if selection else ""


def show_report_dialog(parent, report, on_export_csv, on_browse):
    """Open a dark-themed Toplevel JSON viewer for one report."""
    window = tk.Toplevel(parent)
    window.title(f"Report {report.get('id', '?')}")
    window.geometry("820x600")
    window.configure(background=PALETTE["bg"])
    window.columnconfigure(0, weight=1)
    window.rowconfigure(0, weight=1)

    viewer = ttk.Frame(window, padding=(8, 8, 8, 4))
    viewer.grid(row=0, column=0, sticky="nsew")
    viewer.columnconfigure(0, weight=1)
    viewer.rowconfigure(0, weight=1)

    text = tk.Text(
        viewer,
        wrap="none",
        font=FONTS["mono"],
        background=PALETTE["input_bg"],
        foreground=PALETTE["text"],
        insertbackground=PALETTE["accent"],
        selectbackground=PALETTE["select_bg"],
        selectforeground=PALETTE["select_fg"],
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=PALETTE["border"],
        padx=8,
        pady=8,
    )
    text.grid(row=0, column=0, sticky="nsew")
    yscroll = ttk.Scrollbar(viewer, orient="vertical", command=text.yview)
    yscroll.grid(row=0, column=1, sticky="ns")
    xscroll = ttk.Scrollbar(viewer, orient="horizontal", command=text.xview)
    xscroll.grid(row=1, column=0, sticky="ew")
    text.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
    text.insert("1.0", json.dumps(report, indent=2))
    text.configure(state="disabled")

    bar = ttk.Frame(window, style="Footer.TFrame", padding=(8, 6))
    bar.grid(row=1, column=0, sticky="ew")
    ttk.Button(bar, text="Export CSV\u2026",
               command=lambda: on_export_csv(report)).pack(side="left")
    ttk.Button(bar, text="Browse folder\u2026",
               command=lambda: on_browse(report.get("id"))).pack(side="left",
                                                                 padx=6)
    ttk.Button(bar, text="Close", command=window.destroy).pack(side="right")
    return window
