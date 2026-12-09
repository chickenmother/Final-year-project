"""Unit and Tk UI tests for the redesigned control panel (``tools.panel``)."""
import gc
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.panel import theme  # noqa: E402

try:
    import tkinter as tk
    from tools import test_panel
    from tools.panel.widgets_right import (
        EXTRA_METRIC_SPECS,
        METRIC_SPECS,
        METRIC_TABS,
        show_report_dialog,
    )
    TK_AVAILABLE = True
except Exception:            # pragma: no cover - headless environments
    TK_AVAILABLE = False


class ThemeHelperTests(unittest.TestCase):
    """Pure headless tests for color mapping, badges, filtering, and KPI cards."""

    def test_graph_series_color_maps_known_and_preserves_unknown(self):
        self.assertEqual(theme.graph_series_color("#c0392b"), "#f87171")
        self.assertEqual(theme.graph_series_color("#2C7FB8"), "#38bdf8")
        self.assertEqual(theme.graph_series_color("#123456"), "#123456")
        self.assertEqual(theme.graph_series_color(""), theme.PALETTE["accent"])
        self.assertEqual(theme.graph_series_color(None), theme.PALETTE["accent"])

    def test_phase_badge_variants(self):
        self.assertEqual(theme.phase_badge("running")["text"], "RUNNING")
        self.assertEqual(theme.phase_badge("running")["bg"], theme.PALETTE["success_bg"])
        self.assertEqual(theme.phase_badge("warmup")["text"], "WARM-UP")
        self.assertEqual(theme.phase_badge("starting")["text"], "STARTING")
        self.assertEqual(theme.phase_badge("paused")["text"], "PAUSED")
        self.assertEqual(theme.phase_badge("finished")["text"], "FINISHED")
        self.assertEqual(theme.phase_badge("error")["bg"], theme.PALETTE["danger_bg"])
        self.assertEqual(theme.phase_badge("idle")["text"], "IDLE")
        self.assertEqual(theme.phase_badge(None)["text"], "IDLE")

    def test_link_badge_states_and_truncation(self):
        conn = theme.link_badge(True, "ws://127.0.0.1:8002/" + "x" * 60)
        self.assertTrue(conn["text"].startswith("connected  "))
        self.assertLessEqual(len(conn["text"]), len("connected  ") + 40)
        self.assertEqual(conn["bg"], theme.PALETTE["success_bg"])

        wait = theme.link_badge(None, "ws://127.0.0.1:8002")
        self.assertTrue(wait["text"].startswith("connecting"))
        self.assertEqual(wait["bg"], theme.PALETTE["warning_bg"])

        off_detail = theme.link_badge(False, "refused")
        self.assertEqual(off_detail["text"], "offline  refused")
        self.assertEqual(off_detail["bg"], theme.PALETTE["danger_bg"])

        off_empty = theme.link_badge(False, "")
        self.assertEqual(off_empty["text"], "disconnected")

    def test_filter_plan_names(self):
        names = ["grid_all_cloud_720p60.json", "ws3_3_all_edge.json", "smoke.json"]
        self.assertEqual(theme.filter_plan_names(names, ""), names)
        self.assertEqual(theme.filter_plan_names(names, "   "), names)
        self.assertEqual(theme.filter_plan_names(names, "CLOUD"),
                         ["grid_all_cloud_720p60.json"])
        self.assertEqual(theme.filter_plan_names(names, "missing"), [])

    def test_kpi_summary_populated_and_empty(self):
        full = theme.kpi_summary({
            "placement_name": "All Cloud",
            "placement": "A/B/C/D/E/L on X, U on Z",
            "e2e": "21.5",
            "e2e_raw": "18.0",
            "delay": "100",
            "z_fps": "59.8",
            "x_fps": "60.0",
            "y_fps": "60.0",
            "rtt": "31",
            "rtt_zy": "2",
            "cpu": "83 / 9 / 62 %",
            "rss": "120 / 90 / 80 MB",
            "stream_res": "1920x1080 @ 60 Hz",
            "mode": "cloud",
            "linked": "yes",
            "z": "attached",
        })
        self.assertEqual(full["placement_value"], "All Cloud")
        self.assertIn("A/B/C/D/E/L on X", full["placement_sub"])
        self.assertEqual(full["e2e_value"], "21.5 ms")
        self.assertEqual(full["e2e_sub"], "raw 18.0 ms \u00b7 tier cloud")
        self.assertEqual(full["fps_value"], "59.8 fps")
        self.assertEqual(full["fps_sub"], "X 60.0 \u00b7 Y 60.0")
        self.assertEqual(full["delay_value"], "100 ms")
        self.assertEqual(full["delay_sub"], "RTT 31 \u00b7 Z\u2194Y 2 ms")
        self.assertEqual(full["cpu_value"], "83 / 9 / 62 %")
        self.assertEqual(full["cpu_sub"], "RSS 120 / 90 / 80 MB")
        self.assertEqual(full["res_value"], "1920x1080 @ 60 Hz")
        self.assertEqual(full["res_sub"], "tier cloud \u00b7 X:yes \u00b7 Z:attached")

        empty = theme.kpi_summary({})
        self.assertEqual(empty["placement_value"], "-")
        self.assertEqual(empty["e2e_value"], "-")
        self.assertEqual(empty["fps_value"], "-")
        self.assertEqual(empty["delay_value"], "-")
        self.assertEqual(empty["cpu_value"], "-")
        self.assertEqual(empty["res_value"], "-")


@unittest.skipUnless(TK_AVAILABLE, "tkinter is not available")
class PanelUiTests(unittest.TestCase):
    def tearDown(self):
        gc.collect()

    def _new_app(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:      # pragma: no cover
            self.skipTest(f"no Tk display: {exc}")
        root.withdraw()
        return root, test_panel.PanelApp(root, uri="ws://127.0.0.1:9", plan=None)

    def test_theme_and_metrics_tabs_cover_all_keys(self):
        root, app = self._new_app()
        try:
            root.update()
            self.assertEqual(app.style.theme_use(), "clam")
            self.assertEqual(root.cget("background"), theme.PALETTE["bg"])
            expected_keys = {k for k, _ in METRIC_SPECS + EXTRA_METRIC_SPECS}
            tab_keys = {k for _, keys in METRIC_TABS for k in keys}
            self.assertEqual(set(app.metric_vars), expected_keys)
            self.assertEqual(tab_keys, expected_keys)
            self.assertEqual(
                [app.metrics_panel.notebook.tab(tid, "text")
                 for tid in app.metrics_panel.notebook.tabs()],
                ["Overview", "Latency & Tasks", "Video & Encode", "System"],
            )

            app.metrics_panel.update_metrics({
                "placement_name": "All Edge",
                "placement": "A/B/C/D/E on Y, L on X, U on Z",
                "e2e": "19", "e2e_raw": "17", "delay": "0",
                "z_fps": "60.0", "x_fps": "60.0", "y_fps": "59.9",
                "rtt": "32", "rtt_zy": "2",
                "cpu": "1 / 90 / 60 %", "rss": "60 / 95 / 80 MB",
                "stream_res": "1280x720 @ 60 Hz",
                "mode": "edge", "linked": "yes", "z": "attached",
            })
            self.assertEqual(app.metrics_panel.kpi_vars["placement_value"].get(), "All Edge")
            self.assertEqual(app.metrics_panel.kpi_vars["e2e_value"].get(), "19 ms")
            self.assertEqual(app.metrics_panel.kpi_vars["fps_value"].get(), "60.0 fps")
            self.assertEqual(app.metrics_panel.kpi_vars["delay_value"].get(), "0 ms")
            self.assertEqual(app.metrics_panel.kpi_vars["cpu_value"].get(), "1 / 90 / 60 %")
            self.assertEqual(app.metrics_panel.kpi_vars["res_value"].get(), "1280x720 @ 60 Hz")
            self.assertEqual(app.metric_vars["mode"].get(), "edge")
            self.assertEqual(app.metric_vars["placement_name"].get(), "All Edge")

            app.metrics_panel.update_metrics({})
            self.assertEqual(app.metrics_panel.kpi_vars["placement_value"].get(), "-")
            self.assertEqual(app.metrics_panel.kpi_vars["e2e_value"].get(), "-")
        finally:
            app.on_close()

    def test_plan_filter_and_status_pills(self):
        root, app = self._new_app()
        try:
            root.update()
            total = len(app.plan_panel.plan_picker["values"])
            self.assertGreater(total, 10)
            app.plan_panel.filter_var.set("all_cloud")
            root.update()
            narrowed = list(app.plan_panel.plan_picker["values"])
            self.assertGreaterEqual(len(narrowed), 1)
            self.assertLess(len(narrowed), total)
            self.assertTrue(all("all_cloud" in name.lower() for name in narrowed))

            app.plan_panel.filter_var.set("")
            root.update()
            self.assertEqual(len(app.plan_panel.plan_picker["values"]), total)

            app.form_vars["placement"].set("offload_ab")
            app.on_placement_preset()
            app.on_apply()
            self.assertEqual(app.next_var.get(), "queued: Offload A/B")

            app.video_vars["x_size"].set("1920x1080")
            app.plan.render_overdraw = 32
            sent_payloads = []
            app.link = type("FakeLink", (), {
                "send": lambda _self, payload: sent_payloads.append(payload) or True,
                "close": lambda _self: None,
            })()
            applied = app.on_apply()
            self.assertEqual(applied.x_video["size"], [1920, 1080])
            self.assertEqual(applied.render_overdraw, 32)
            cmds = [p.get("cmd") for p in sent_payloads]
            self.assertIn("set_plan", cmds)
            self.assertIn("placement", cmds)
            self.assertIn("video", cmds)
            x_vid = [p for p in sent_payloads if p.get("cmd") == "video" and p.get("target") == "x"]
            self.assertEqual(x_vid[0]["size"], [1920, 1080])

            app.run_panel.set_phase("running")
            self.assertEqual(app.run_panel.phase_pill.cget("text"), "RUNNING")
            app._set_link_badge(True, "ok")
            self.assertIn("connected", app.link_var.get())
            self.assertEqual(app.link_pill.cget("bg"), theme.PALETTE["success_bg"])
        finally:
            app.on_close()

    def test_right_column_layout_fits_graph_and_reports(self):
        root, app = self._new_app()
        try:
            root.geometry("1200x900+40+20")
            root.deiconify()
            for _ in range(8):
                root.update()
            self.assertGreaterEqual(app.graph_panel.canvas.winfo_height(), 150)
            self.assertGreaterEqual(app.reports_panel.winfo_height(), 120)
            self.assertLessEqual(
                app.metrics_panel.winfo_height(), 370,
                f"MetricsPanel unexpectedly tall: {app.metrics_panel.winfo_height()} px",
            )

            win = show_report_dialog(
                root,
                {"id": "20261209-demo", "summary": {"e2e": {"p50": 15.0}}},
                lambda _r: None,
                lambda _i: None,
            )
            root.update()
            self.assertEqual(win.cget("background"), theme.PALETTE["bg"])
            win.destroy()
        finally:
            app.on_close()


if __name__ == "__main__":
    unittest.main()
