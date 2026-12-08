"""Right-column Tk widgets: run controls, metrics, live/report graph, reports."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import ttk

from tools.panel import state_model as sm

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
    ("placement", "placement"),
    ("chain", "chain (WS3.5)"),
    ("x_video", "video X"),
    ("y_video", "video Y"),
)


class RunPanel(ttk.LabelFrame):
    """Run progress bar, next-event indicator, and Start/Pause/Resume/Terminate."""

    def __init__(self, parent, callbacks, progress_var=None, next_var=None):
        super().__init__(parent, text="Run", padding=6)
        self.columnconfigure(0, weight=1)
        self.progress_var = progress_var or tk.StringVar(value="idle")
        self.next_var = next_var or tk.StringVar(value="-")
        self.controls = {}

        ttk.Label(self, textvariable=self.progress_var,
                  font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        self.bar = ttk.Progressbar(self, maximum=1.0)
        self.bar.grid(row=1, column=0, sticky="ew", pady=4)
        info = ttk.Frame(self)
        info.grid(row=2, column=0, sticky="ew")
        ttk.Label(info, text="next event:").pack(side="left")
        ttk.Label(info, textvariable=self.next_var).pack(side="left",
                                                         padx=(4, 0))
        buttons = ttk.Frame(self)
        buttons.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        for key, text, cb_key in (("start", "Start", "on_start"),
                                  ("pause", "Pause", "on_pause"),
                                  ("resume", "Resume", "on_resume"),
                                  ("stop", "Terminate", "on_stop")):
            self.controls[key] = ttk.Button(buttons, text=text,
                                            command=callbacks[cb_key])
            self.controls[key].pack(side="left", padx=(0, 4))


class MetricsPanel(ttk.LabelFrame):
    """Live two-column metrics grid and full-width placement/video rows."""

    def __init__(self, parent):
        super().__init__(parent, text="Live metrics", padding=6)
        self.metric_vars = {}
        for index, (key, title) in enumerate(METRIC_SPECS):
            row, column = divmod(index, 2)
            ttk.Label(self, text=title).grid(row=row, column=column * 2,
                                             sticky="w", padx=(0, 4), pady=1)
            var = tk.StringVar(value="-")
            self.metric_vars[key] = var
            ttk.Label(self, textvariable=var, width=16, anchor="w",
                      font=("Consolas", 9)).grid(row=row, column=column * 2 + 1,
                                                 sticky="w", padx=(0, 14),
                                                 pady=1)
        grid_rows = (len(METRIC_SPECS) + 1) // 2
        for offset, (key, label) in enumerate(EXTRA_METRIC_SPECS):
            holder = ttk.Frame(self)
            holder.grid(row=grid_rows + offset, column=0, columnspan=4,
                        sticky="w", pady=(2, 0))
            ttk.Label(holder, text=label).pack(side="left", padx=(0, 4))
            var = tk.StringVar(value="-")
            self.metric_vars[key] = var
            ttk.Label(holder, textvariable=var, anchor="w", wraplength=980,
                      justify="left",
                      font=("Consolas", 9)).pack(side="left")
        ttk.Label(self, text="intra-refresh needs Z started with "
                             "FYP_X_INTRA_REFRESH=1",
                  foreground="#666").grid(row=grid_rows + len(EXTRA_METRIC_SPECS),
                                          column=0, columnspan=4, sticky="w",
                                          pady=(4, 0))

    def update_metrics(self, values):
        for key, var in self.metric_vars.items():
            var.set(values.get(key, "-"))


class GraphCanvas(ttk.LabelFrame):
    """WS4.2: live or selected-report graph (same geometry as the PNG)."""

    def __init__(self, parent):
        super().__init__(parent, text="Graph", padding=6)
        self.live_samples = []
        self.graph_report = None
        self.graph_var = tk.StringVar(value="live (no run yet)")
        ttk.Label(self, textvariable=self.graph_var, foreground="#375",
                  font=("Consolas", 8)).pack(anchor="w")
        self.canvas = tk.Canvas(self, height=170, background="#ffffff",
                                highlightthickness=1, highlightbackground="#ccc")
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
        height = max(110, self.canvas.winfo_height() or 170)
        try:
            geometry = sm.graph_geometry(samples, width, height, events)
        except Exception:                     # a graph must never break the UI
            return
        left, right = geometry["left"], geometry["right"]
        if geometry["empty"]:
            self.canvas.create_text((left + right) / 2, height / 2,
                                    text="no samples yet", fill="#999")
        for block in geometry["panels"]:
            for tick in block["y_ticks"]:
                self.canvas.create_line(left, tick["y"], right, tick["y"],
                                        fill="#e8e8e8")
                self.canvas.create_text(3, tick["y"], text=tick["label"],
                                        anchor="w", fill="#666",
                                        font=("Consolas", 7))
            self.canvas.create_text(left, block["top"] - 10, text=block["title"],
                                    anchor="w", fill="#222",
                                    font=("Consolas", 8))
            legend_x = right - 2
            for entry in reversed(block["series"]):
                text_id = self.canvas.create_text(
                    legend_x, block["top"] - 10, text=entry["label"], anchor="e",
                    fill=entry["color"], font=("Consolas", 7))
                box = self.canvas.bbox(text_id)
                legend_x = (box[0] if box else legend_x) - 12
                self.canvas.create_rectangle(
                    legend_x, block["top"] - 13, legend_x + 8, block["top"] - 6,
                    fill=entry["color"], outline="")
                legend_x -= 8
            for entry in block["series"]:
                points = [coord for point in entry["points"] for coord in point]
                if len(points) >= 4:
                    self.canvas.create_line(*points, fill=entry["color"], width=1)
        for marker in geometry["events"]:
            self.canvas.create_line(marker["x"], geometry["panels"][0]["top"],
                                    marker["x"], geometry["panels"][-1]["bottom"],
                                    fill=marker["color"], dash=(2, 3))
        for tick in geometry["x_ticks"]:
            self.canvas.create_text(tick["x"], height - 6, text=tick["label"],
                                    fill="#666", font=("Consolas", 7))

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
        super().__init__(parent, text="Reports", padding=6)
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
        self.report_tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, orient="vertical",
                               command=self.report_tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        hscroll = ttk.Scrollbar(self, orient="horizontal",
                                command=self.report_tree.xview)
        hscroll.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.report_tree.configure(yscrollcommand=scroll.set,
                                   xscrollcommand=hscroll.set)

        row = ttk.Frame(self)
        row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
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
            row, text="Launch Z (test)", command=callbacks["on_launch_z"])
        self.controls["launch_z"].pack(side="left")
        ttk.Button(row, text="Focus Z",
                   command=callbacks["on_focus_z"]).pack(side="left", padx=4)
        self.report_tree.bind("<<TreeviewSelect>>", callbacks["on_select_report"])

    def refresh(self, reports):
        self.report_tree.delete(*self.report_tree.get_children())
        for row in sm.report_rows(reports):
            iid = row["id"]
            if self.report_tree.exists(iid):
                continue
            self.report_tree.insert("", "end", iid=iid,
                                    values=(row["id"], row["when"],
                                            row["name"], row["detail"]))

    def selected_id(self):
        selection = self.report_tree.selection()
        return selection[0] if selection else ""


def show_report_dialog(parent, report, on_export_csv, on_browse):
    """Open a Toplevel JSON viewer for one report."""
    window = tk.Toplevel(parent)
    window.title(f"Report {report.get('id', '?')}")
    window.geometry("820x600")
    bar = ttk.Frame(window, padding=(6, 6))
    bar.pack(side="bottom", fill="x")
    ttk.Button(bar, text="Export CSV\u2026",
               command=lambda: on_export_csv(report)).pack(side="left")
    ttk.Button(bar, text="Browse folder\u2026",
               command=lambda: on_browse(report.get("id"))).pack(side="left",
                                                                 padx=4)
    ttk.Button(bar, text="Close", command=window.destroy).pack(side="right")
    text = tk.Text(window, wrap="none", font=("Consolas", 9))
    text.pack(side="top", fill="both", expand=True)
    text.insert("1.0", json.dumps(report, indent=2))
    text.configure(state="disabled")
    return window
