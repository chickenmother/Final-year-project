"""WS2.2 Tk control panel: edit a test plan, drive Y's TestRunner, read reports.

Run it next to Middle Y (dashboard websocket on port 8002):

    .\\venv\\Scripts\\python.exe tools\\test_panel.py
    .\\venv\\Scripts\\python.exe tools\\test_panel.py --y ws://192.168.0.182:8002 ^
        --plan tools\\plans\\ws2_1_smoke.json

The panel never talks to X directly: Y owns the run state machine, runtime
video/placement forwarding, the timeline, and the report.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import queue
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.testplan import PlanError  # noqa: E402
from tools import panel_model as pm  # noqa: E402
from tools.panel.link import YLink  # noqa: E402
from tools.panel.system import (  # noqa: E402
    Z_CAPTION,
    focus_window,
    launch_z_process,
    open_folder,
)
from tools.panel.widgets_left import (  # noqa: E402
    EventsPanel,
    PlanFormPanel,
    TasksPanel,
    TimelinePanel,
)
from tools.panel.widgets_right import (  # noqa: E402
    GraphCanvas,
    MetricsPanel,
    ReportsPanel,
    RunPanel,
    show_report_dialog,
)

PLAN_DIR = ROOT / "tools" / "plans"


class PanelApp:
    """Tk coordinator around ``tools.panel`` widgets and one :class:`YLink`."""

    POLL_MS = 120

    def __init__(self, root, uri=pm.DEFAULT_Y_URI, plan=None):
        self.root = root
        self.inbox = queue.Queue()
        self.link = None
        self.state = {}
        self.reports = []
        self.report_cache = {}
        self.plan = plan or pm.blank_plan()
        self.z_process = None
        self.pending_csv = None
        self.pending_graph = None
        self._last_state = {}
        self._poll_id = None
        self.uri_var = tk.StringVar(value=uri or pm.DEFAULT_Y_URI)
        self.link_var = tk.StringVar(value="disconnected")
        self.status_var = tk.StringVar(value="ready")
        self.progress_var = tk.StringVar(value="idle")
        self.next_var = tk.StringVar(value="-")
        self.report_var = tk.StringVar(value="-")
        self.plan_file_var = tk.StringVar(value="")
        self.controls = {}
        self.frames = {}                # named LabelFrames, for layout checks
        self._build()
        self._load_plan_into_form(self.plan)
        self._refresh_plan_views()
        self._refresh_buttons("idle")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._poll_id = self.root.after(self.POLL_MS, self._poll)
        self.on_connect()

    @property
    def live_samples(self):
        return self.graph_panel.live_samples

    @live_samples.setter
    def live_samples(self, value):
        self.graph_panel.live_samples = value

    @property
    def graph_report(self):
        return self.graph_panel.graph_report

    @graph_report.setter
    def graph_report(self, value):
        self.graph_panel.graph_report = value

    # -- layout ------------------------------------------------------

    def _build(self):
        self.root.title("FYP test control panel (WS2.2)")
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        self.root.geometry(f"{min(1200, screen_w - 80)}x{min(900, screen_h - 100)}")
        # 1200 px keeps the 3-across placement grid labels intact.
        self.root.minsize(1200, 680)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        self._build_topbar()

        body = ttk.Frame(self.root, padding=(8, 0, 8, 6))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)          # Timeline events grows

        right = ttk.Frame(body)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(3, weight=1)         # Reports takes the slack

        self.plan_panel = PlanFormPanel(left, PLAN_DIR, {
            "on_placement_preset": self.on_placement_preset,
            "on_apply_video_tier": self.on_apply_video_tier,
            "on_apply_display": self.on_apply_display,
            "on_apply": self.on_apply,
            "on_load": self.on_load,
            "on_save": self.on_save,
            "on_preview": self.on_preview,
            "on_apply_video": self.on_apply_video,
            "on_apply_placement": self.on_apply_placement,
            "on_pick_plan": self.on_pick_plan,
        }, plan_file_var=self.plan_file_var)
        self.plan_panel.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        self.tasks_panel = TasksPanel(left, self.on_task_changed)
        self.tasks_panel.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        self.events_panel = EventsPanel(left, self.on_add_event,
                                        self.on_remove_event)
        self.events_panel.grid(row=2, column=0, sticky="nsew", pady=(0, 6))

        self.timeline_panel = TimelinePanel(left)
        self.timeline_panel.grid(row=3, column=0, sticky="ew")

        self.run_panel = RunPanel(right, {
            "on_start": self.on_start,
            "on_pause": self.on_pause,
            "on_resume": self.on_resume,
            "on_stop": self.on_stop,
        }, progress_var=self.progress_var, next_var=self.next_var)
        self.run_panel.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        self.metrics_panel = MetricsPanel(right)
        self.metrics_panel.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        self.graph_panel = GraphCanvas(right)
        self.graph_panel.grid(row=2, column=0, sticky="ew", pady=(0, 6))

        self.reports_panel = ReportsPanel(right, {
            "on_refresh_reports": self.on_refresh_reports,
            "on_open_report": self.on_open_report,
            "on_export_csv": self.on_export_csv,
            "on_browse_report": self.on_browse_report,
            "on_save_graph": self.on_save_graph,
            "on_launch_z": self.on_launch_z,
            "on_focus_z": self.on_focus_z,
            "on_select_report": self.on_select_report,
        })
        self.reports_panel.grid(row=3, column=0, sticky="nsew")

        self.frames = {
            "plan": self.plan_panel,
            "tasks": self.tasks_panel,
            "events": self.events_panel,
            "timeline": self.timeline_panel,
            "graph": self.graph_panel,
            "reports": self.reports_panel,
        }
        self.controls.update(self.plan_panel.controls)
        self.controls.update(self.events_panel.controls)
        self.controls.update(self.run_panel.controls)
        self.controls.update(self.reports_panel.controls)

        self.form_vars = self.plan_panel.form_vars
        self.video_vars = self.plan_panel.video_vars
        self.display_vars = self.plan_panel.display_vars
        self.placement_combo = self.plan_panel.placement_combo
        self.plan_picker = self.plan_panel.plan_picker
        self.task_vars = self.tasks_panel.task_vars
        self.task_combos = self.tasks_panel.task_combos
        self.chain_var = self.tasks_panel.chain_var
        self.event_vars = self.events_panel.event_vars
        self.event_tree = self.events_panel.event_tree
        self.timeline = self.timeline_panel.timeline
        self.bar = self.run_panel.bar
        self.metric_vars = self.metrics_panel.metric_vars
        self.canvas = self.graph_panel.canvas
        self.graph_var = self.graph_panel.graph_var
        self.report_tree = self.reports_panel.report_tree

        status = ttk.Frame(self.root, padding=(8, 2, 8, 6))
        status.grid(row=2, column=0, sticky="ew")
        status.columnconfigure(0, weight=1)
        ttk.Label(status, textvariable=self.status_var,
                  anchor="w").grid(row=0, column=0, sticky="ew")
        ttk.Label(status, textvariable=self.report_var,
                  anchor="e").grid(row=0, column=1, sticky="e")

    def _build_topbar(self):
        bar = ttk.Frame(self.root, padding=8)
        bar.grid(row=0, column=0, sticky="ew")
        bar.columnconfigure(1, weight=1)
        ttk.Label(bar, text="Middle Y:").grid(row=0, column=0, sticky="w")
        ttk.Entry(bar, textvariable=self.uri_var).grid(
            row=0, column=1, sticky="ew", padx=(4, 8))
        self.controls["connect"] = ttk.Button(bar, text="Connect",
                                              command=self.on_connect)
        self.controls["connect"].grid(row=0, column=2, padx=2)
        ttk.Button(bar, text="Disconnect",
                   command=self.on_disconnect).grid(row=0, column=3, padx=2)
        ttk.Label(bar, textvariable=self.link_var, width=30, anchor="e").grid(
            row=0, column=4, padx=(8, 4))
        ttk.Button(bar, text="Browser dashboard",
                   command=self.on_browser).grid(row=0, column=5, padx=(4, 0))

    # -- plan form ---------------------------------------------------

    def _load_plan_into_form(self, plan):
        self.plan_panel.load_plan(plan)
        self.tasks_panel.set_tasks(pm.tasks_for(plan))
        self._refresh_task_states()

    def _load_video_vars(self, plan):
        self.plan_panel.load_video_vars(plan)

    def _form_fields(self):
        return self.plan_panel.form_fields()

    def _tasks_from_form(self):
        return self.tasks_panel.tasks_from_form()

    def _set_task_vars(self, tasks):
        self.tasks_panel.set_tasks(tasks)

    def _update_chain_label(self):
        self.tasks_panel.update_chain_label()

    def _custom_selected(self):
        return self.form_vars["placement"].get().strip().lower() == "custom"

    def on_task_changed(self, _event=None):
        self._update_chain_label()
        if not self._custom_selected():
            self.form_vars["placement"].set("custom")
            self.status_var.set("placement switched to custom "
                                "(stage row edited)")
        self._refresh_task_states()

    def on_placement_preset(self, _event=None):
        preset = self.form_vars["placement"].get().strip().lower()
        if preset != "custom":
            self._set_task_vars(pm.preset_tasks(preset))
        self._refresh_task_states()

    def _refresh_task_states(self, current=None):
        editable = pm.buttons(current or pm.phase(self.state))["edit"]
        self.tasks_panel.refresh_states(editable)

    def _plan_error(self, exc):
        self.status_var.set(f"plan error: {exc}")
        messagebox.showerror("Plan error", str(exc), parent=self.root)
        return None

    def on_apply(self):
        """Validate the form and make it the active plan (``None`` on error)."""
        try:
            plan = pm.build_plan(self._form_fields(),
                                 self.plan.to_dict()["events"],
                                 self._tasks_from_form(),
                                 self.plan.x_video, self.plan.y_video)
        except PlanError as exc:
            return self._plan_error(exc)
        self.plan = plan
        self._load_plan_into_form(plan)
        self._refresh_plan_views()
        self.status_var.set(f"plan applied: {plan.name} "
                            f"[{pm.chain_summary(self._tasks_from_form())}]")
        return plan

    def on_pick_plan(self, _event=None):
        name = self.plan_file_var.get()
        if name:
            self._open_plan(PLAN_DIR / name)

    def on_load(self):
        path = filedialog.askopenfilename(
            parent=self.root, initialdir=str(PLAN_DIR), title="Open test plan",
            filetypes=[("plan JSON", "*.json"), ("all files", "*.*")])
        if path:
            self._open_plan(Path(path))

    def _open_plan(self, path):
        try:
            plan = pm.load_plan(path)
        except (PlanError, OSError) as exc:
            return self._plan_error(exc)
        self.plan = plan
        self._load_plan_into_form(plan)
        self._refresh_plan_views()
        self.plan_file_var.set(Path(path).name)
        self.status_var.set(f"loaded {Path(path).name}")

    def on_save(self):
        plan = self.on_apply()
        if plan is None:
            return None
        path = filedialog.asksaveasfilename(
            parent=self.root, initialdir=str(PLAN_DIR), defaultextension=".json",
            initialfile=f"{plan.name.replace(' ', '_')}.json",
            title="Save test plan", filetypes=[("plan JSON", "*.json")])
        if not path:
            return None
        try:
            pm.save_plan(path, plan)
        except OSError as exc:
            return self._plan_error(exc)
        self.plan_panel.refresh_picker(PLAN_DIR)
        self.plan_file_var.set(Path(path).name)
        self.status_var.set(f"saved {Path(path).name}")
        return plan

    def on_preview(self):
        plan = self.on_apply()
        if plan is not None:
            self._send(pm.preview_payload(plan), "preview plan")

    def on_apply_video(self):
        """Apply the selected preset to Cloud X without starting a run."""
        preset = self.form_vars["video_preset"].get()
        payload = pm.x_video_payload(preset)
        if payload is None:
            self.status_var.set("video preset 'current': X keeps its "
                                "startup encoder")
            return
        self._send(payload, f"apply video {preset} to X")

    def on_apply_video_tier(self, tier):
        """Apply an explicit size/fps to X or Y."""
        size = self.video_vars[f"{tier}_size"].get()
        fps = self.video_vars[f"{tier}_fps"].get()
        try:
            payload = pm.video_command(tier, size, fps)
        except PlanError as exc:
            return self._plan_error(exc)
        self._send(payload, f"video {tier.upper()} {size} @ {fps} fps")

    def on_apply_display(self):
        """Apply Z's window policy without restarting the client."""
        mode = self.display_vars["mode"].get()
        size = self.display_vars["size"].get()
        try:
            payload = pm.display_command(mode,
                                         size if mode == "fixed" else None)
        except PlanError as exc:
            return self._plan_error(exc)
        self._send(payload, f"Z window {mode}")

    def on_apply_placement(self):
        """Switch Y's router placement without starting a run."""
        pattern = self.form_vars["placement"].get().strip().lower()
        target = self._tasks_from_form() if pattern == "custom" else pattern
        try:
            payload = pm.placement_payload(target)
        except PlanError as exc:
            return self._plan_error(exc)
        self._send(payload, f"placement {pattern}")

    def _refresh_plan_views(self):
        self.events_panel.refresh(self.plan)
        self.timeline_panel.refresh(self.plan)

    def on_add_event(self):
        plan = self.on_apply()
        if plan is None:
            return
        try:
            plan = pm.add_event(plan, self.event_vars["at_s"].get(),
                                self.event_vars["kind"].get(),
                                self.event_vars["value"].get() or None,
                                self.event_vars["hold_s"].get() or None)
        except PlanError as exc:
            return self._plan_error(exc)
        self.plan = plan
        self._refresh_plan_views()
        self.status_var.set(f"{len(plan.events)} event(s) in the plan")

    def on_remove_event(self):
        index = self.events_panel.selected_index()
        if index is None:
            self.status_var.set("select an event to remove")
            return
        try:
            self.plan = pm.remove_event(self.plan, index)
        except PlanError as exc:
            return self._plan_error(exc)
        self._refresh_plan_views()
        self.status_var.set(f"{len(self.plan.events)} event(s) in the plan")

    def _refresh_buttons(self, current):
        state = pm.buttons(current)
        for key in ("start", "pause", "resume", "stop"):
            widget = self.controls.get(key)
            if widget is not None:
                widget.configure(state="normal" if state[key] else "disabled")
        for key in ("apply", "preview", "remove_event", "launch_z"):
            widget = self.controls.get(key)
            if widget is not None:
                widget.configure(state="normal" if state["edit"] else "disabled")
        if hasattr(self, "task_combos"):
            self._refresh_task_states(current)

    # -- Y link and run controls -------------------------------------

    def on_connect(self):
        uri = self.uri_var.get().strip() or pm.DEFAULT_Y_URI
        self.on_disconnect()
        self.link_var.set(f"connecting {uri}")
        self.link = YLink(uri, self.inbox)
        self.link.start()
        self.status_var.set(f"connecting to {uri}")

    def on_disconnect(self):
        link, self.link = self.link, None
        if link is not None:
            link.close()
        self.link_var.set("disconnected")

    def _send(self, payload, what):
        if self.link is None or not self.link.send(payload):
            self.status_var.set(f"{what}: not connected to Y")
            return False
        self.status_var.set(f"{what} sent to Y")
        return True

    def on_start(self):
        plan = self.on_apply()
        if plan is not None:
            self._send(pm.start_payload(plan), f"start {plan.name}")

    def on_pause(self):
        self._send(pm.control_payload("pause"), "pause")

    def on_resume(self):
        self._send(pm.control_payload("resume"), "resume")

    def on_stop(self):
        self._send(pm.control_payload("stop"), "terminate")

    def on_browser(self):
        page = ROOT / "web" / "dashboard.html"
        host = pm.y_host(self.uri_var.get()) or "127.0.0.1"
        if not page.is_file():
            self.status_var.set(f"missing {page}")
            return
        webbrowser.open(f"{page.as_uri()}?ip={host}")
        self.status_var.set(f"opened browser dashboard for {host}")

    # -- live state --------------------------------------------------

    def _poll(self):
        try:
            while True:
                self._handle(self.inbox.get_nowait())
        except queue.Empty:
            pass
        self._poll_id = self.root.after(self.POLL_MS, self._poll)

    def _handle(self, item):
        kind = item.get("kind")
        message = item.get("message") or item
        if kind == "link":
            connected = bool(item.get("connected"))
            detail = str(item.get("detail") or "")[:48]
            self.link_var.set(("connected  " if connected else "offline  ") +
                              detail)
            if not connected:
                self._refresh_buttons("idle")
        elif kind == "state":
            self.state = message
            self._apply_state()
        elif kind == "hello":
            self.reports = message.get("reports") or []
            self._refresh_reports()
            self.status_var.set("connected to Y (panel hello accepted)")
        elif kind == "reports":
            self.reports = message.get("reports") or []
            self._refresh_reports()
            self.status_var.set(f"{len(self.reports)} report(s) on Y")
        elif kind == "error":
            self.status_var.set(
                f"Y error ({message.get('command')}): {message.get('message')}")
        elif kind == "report":
            report = message.get("report") or {}
            report_id = str(report.get("id") or "")
            self.report_cache[report_id] = report
            self._set_graph_report(report)
            if self.pending_csv == report_id:
                self.pending_csv = None
                self._save_csv(report)
            elif self.pending_graph == report_id:
                self.pending_graph = None       # fetched only for the graph
            else:
                self._show_report(report)

    def _apply_state(self):
        view = pm.progress(self.state)
        self.progress_var.set(view["label"])
        self.bar.configure(value=view["progress"])
        self.next_var.set(view["next"])
        if view["report_id"]:
            self.report_var.set(f"report {view['report_id']}")
        self.metrics_panel.update_metrics(pm.metrics(self.state))
        previous = pm.phase(self._last_state)
        self._refresh_buttons(view["state"])
        self._collect_live_sample(view["state"], previous)
        if view["state"] == "finished" and previous != "finished":
            self.on_refresh_reports()
        self._last_state = self.state

    def _draw_graph(self):
        self.graph_panel.draw()

    def _set_graph_report(self, report):
        self.graph_panel.set_report(report)

    def _collect_live_sample(self, current, previous):
        self.graph_panel.collect_live_sample(self.state, current, previous)

    # -- reports -----------------------------------------------------

    def on_refresh_reports(self):
        if self.link is not None:
            self._send(pm.list_payload(), "list reports")

    def _selected_report_id(self):
        return self.reports_panel.selected_id()

    def _meta_for(self, report_id):
        for meta in self.reports or []:
            if str(meta.get("id")) == str(report_id):
                return meta
        return {"id": report_id} if report_id else {}

    def _selected_meta(self):
        return self._meta_for(self._selected_report_id())

    def on_select_report(self, _event=None):
        """Plot the selected report; fetch it when it is not cached yet."""
        report_id = self._selected_report_id()
        if not report_id:
            self._set_graph_report(None)
            return
        cached = self.report_cache.get(report_id)
        if cached is not None:
            self._set_graph_report(cached)
            return
        self.pending_graph = report_id
        self._send(pm.report_payload(report_id), f"graph {report_id}")

    def on_browse_report(self):
        self._open_folder(self._selected_meta())

    def _open_folder(self, meta):
        folder = pm.report_folder(meta, ROOT)
        ok, message = open_folder(folder)
        self.status_var.set(message)
        return folder if ok else None

    def on_save_graph(self):
        """Save the graph on screen (selected report or the live run) as PNG."""
        report = self.graph_panel.current_report_payload()
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".png",
            initialfile=f"{report.get('id') or 'live'}.png",
            title="Save run graph",
            filetypes=[("PNG", "*.png"), ("all files", "*.*")])
        if not path:
            return None
        try:
            pm.save_graph(report, path)
        except (OSError, ValueError) as exc:
            self.status_var.set(f"graph export failed: {exc}")
            return None
        self.status_var.set(f"graph saved: {path}")
        return path

    def on_open_report(self):
        report_id = self._selected_report_id()
        if not report_id:
            self.status_var.set("select a report first")
            return
        cached = self.report_cache.get(report_id)
        if cached is not None:
            self._show_report(cached)
        else:
            self._send(pm.report_payload(report_id), f"fetch report {report_id}")

    def on_export_csv(self):
        report_id = self._selected_report_id()
        if not report_id:
            self.status_var.set("select a report first")
            return
        cached = self.report_cache.get(report_id)
        if cached is not None:
            self._save_csv(cached)
        else:
            self.pending_csv = report_id
            self._send(pm.report_payload(report_id), f"fetch report {report_id}")

    def _save_csv(self, report):
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".csv",
            initialfile=f"{report.get('id', 'report')}.csv",
            title="Export report samples",
            filetypes=[("CSV", "*.csv"), ("all files", "*.*")])
        if not path:
            return None
        try:
            Path(path).write_text(pm.report_csv(report), encoding="utf-8")
        except OSError as exc:
            self.status_var.set(f"CSV export failed: {exc}")
            return None
        self.status_var.set(f"CSV saved: {path}")
        return path

    def _show_report(self, report):
        self._set_graph_report(report)          # graph follows the opened report
        show_report_dialog(
            self.root, report, self._save_csv,
            lambda report_id: self._open_folder(self._meta_for(report_id)),
        )
        self.status_var.set(f"report {report.get('id', '?')} loaded")

    def _refresh_reports(self):
        self.reports_panel.refresh(self.reports)

    # -- End Z -------------------------------------------------------

    def on_launch_z(self):
        if self.z_process is not None and self.z_process.poll() is None:
            return self.on_focus_z()
        proc, message = launch_z_process(ROOT, self.uri_var.get())
        if proc is None:
            messagebox.showerror("Launch Z", message, parent=self.root)
            return
        self.z_process = proc
        self.status_var.set(message)

    def on_focus_z(self):
        if focus_window(Z_CAPTION):
            self.status_var.set("End Z window focused")
        else:
            self.status_var.set("End Z window not found (looked for "
                                f"'{Z_CAPTION}')")

    # -- shutdown ----------------------------------------------------

    def on_close(self):
        if self._poll_id is not None:
            try:
                self.root.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None
        self.on_disconnect()
        self.root.destroy()


def _raise_window(root):
    """Center and bring the Tk window to the foreground on Windows."""
    root.update_idletasks()
    width = max(root.winfo_width(), root.winfo_reqwidth(), 1200)
    height = max(root.winfo_height(), root.winfo_reqheight(), 680)
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    width = min(width, max(640, screen_w - 80))
    height = min(height, max(480, screen_h - 100))
    x = max(20, (screen_w - width) // 2)
    y = max(20, (screen_h - height) // 2)
    root.geometry(f"{width}x{height}+{x}+{y}")
    root.deiconify()
    root.lift()
    root.attributes("-topmost", True)
    root.after(250, lambda: root.attributes("-topmost", False))
    root.focus_force()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--y", default=pm.DEFAULT_Y_URI,
                        help="Middle Y dashboard websocket (default: %(default)s)")
    parser.add_argument("--plan", default=None,
                        help="plan JSON to open on start (default: built-in)")
    args = parser.parse_args(argv)
    plan = None
    if args.plan:
        try:
            plan = pm.load_plan(args.plan)
        except (PlanError, OSError) as exc:
            print(f"cannot open {args.plan}: {exc}")
            return 2
    root = tk.Tk()
    PanelApp(root, uri=args.y, plan=plan)
    _raise_window(root)
    print(f"Panel window opened ({args.y}) — check foreground/taskbar; "
          "close window to exit.", flush=True)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
