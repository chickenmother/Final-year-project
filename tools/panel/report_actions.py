"""Report listing, graph plotting, and export actions mixin for ``PanelApp``."""
from __future__ import annotations

from pathlib import Path
from tkinter import filedialog

from tools import panel_model as pm
from tools.panel.system import open_folder
from tools.panel.widgets_right import show_report_dialog

ROOT = Path(__file__).resolve().parent.parent.parent


class ReportActionsMixin:
    """Graph and report management methods mixed into :class:`PanelApp`."""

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

    def _draw_graph(self):
        self.graph_panel.draw()

    def _set_graph_report(self, report):
        self.graph_panel.set_report(report)

    def _collect_live_sample(self, current, previous):
        self.graph_panel.collect_live_sample(self.state, current, previous)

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
            parent=self.root,
            defaultextension=".png",
            initialfile=f"{report.get('id') or 'live'}.png",
            title="Save run graph",
            filetypes=[("PNG", "*.png"), ("all files", "*.*")],
        )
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
            parent=self.root,
            defaultextension=".csv",
            initialfile=f"{report.get('id', 'report')}.csv",
            title="Export report samples",
            filetypes=[("CSV", "*.csv"), ("all files", "*.*")],
        )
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
        self._set_graph_report(report)  # graph follows the opened report
        show_report_dialog(
            self.root,
            report,
            self._save_csv,
            lambda report_id: self._open_folder(self._meta_for(report_id)),
        )
        self.status_var.set(f"report {report.get('id', '?')} loaded")

    def _refresh_reports(self):
        self.reports_panel.refresh(self.reports)
