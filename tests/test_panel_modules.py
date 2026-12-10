"""Unit tests for the modular ``tools.panel`` package and compatibility facade."""
import queue
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.testplan import PlanError, TestPlan
from tools import panel_model as facade
from tools import test_panel
from tools.panel import app, link, plan_model, protocol, report_actions, reports, state_model, system
from tools.panel.widgets_right import EXTRA_METRIC_SPECS, METRIC_SPECS


class PanelFacadeParityTests(unittest.TestCase):
    def test_facade_reexports_plan_and_state_models(self):
        # Every public function/constant defined across plan_model, state_model,
        # protocol, and reports (plus documented private helpers) must resolve
        # to the exact same object on tools.panel_model.
        for mod in (plan_model, state_model, protocol, reports):
            for name, obj in vars(mod).items():
                if name.startswith("__") or isinstance(obj, types.ModuleType):
                    continue
                if getattr(obj, "__module__", None) != mod.__name__ and not isinstance(
                    obj, (str, int, float, tuple, dict, list)
                ):
                    continue
                if name.startswith("_") and name not in ("_segment_label", "_number"):
                    continue
                self.assertTrue(
                    hasattr(facade, name), f"{name!r} missing from tools.panel_model"
                )
                self.assertIs(
                    getattr(facade, name),
                    obj,
                    f"{name!r} on tools.panel_model differs from {mod.__name__}",
                )

    def test_metric_specs_match_model_keys(self):
        expected = set(state_model.metrics({}))
        declared = [key for key, _ in METRIC_SPECS + EXTRA_METRIC_SPECS]
        self.assertEqual(
            len(declared), len(set(declared)), "duplicate metric keys in widget specs"
        )
        self.assertEqual(set(declared), expected)

    def test_test_panel_facade_reexports_app_symbols(self):
        self.assertIs(test_panel.PanelApp, app.PanelApp)
        self.assertIs(test_panel._raise_window, app._raise_window)
        self.assertIs(test_panel.main, app.main)
        self.assertIs(test_panel.focus_window, system.focus_window)
        self.assertIs(test_panel.pm, facade)


class PanelProtocolTests(unittest.TestCase):
    def test_command_payload_builders_and_errors(self):
        self.assertEqual(protocol.hello_payload(), {"cmd": "hello"})
        self.assertEqual(protocol.list_payload(), {"cmd": "list_reports"})
        self.assertEqual(protocol.report_payload(42), {"cmd": "get_report", "id": "42"})
        self.assertEqual(protocol.x_stats_payload(False), {"cmd": "x_stats", "on": False})
        self.assertEqual(protocol.x_stop_payload(), {"cmd": "x_stop"})

        plan = TestPlan()
        self.assertEqual(protocol.start_payload(plan)["cmd"], "test_start")
        self.assertEqual(protocol.preview_payload(plan)["cmd"], "set_plan")
        self.assertEqual(protocol.control_payload("pause"), {"cmd": "test_pause"})
        with self.assertRaises(ValueError):
            protocol.control_payload("invalid_action")

        self.assertIsNone(protocol.x_video_payload("current"))
        self.assertEqual(
            protocol.x_video_payload("A0"), {"cmd": "x_video", "preset": "A0"}
        )

        self.assertEqual(
            protocol.placement_payload({"A": "X"}),
            {"cmd": "placement", "tasks": {"A": "X"}},
        )
        self.assertEqual(
            protocol.placement_payload("all_cloud"),
            {"cmd": "placement", "pattern": "all_cloud"},
        )
        with self.assertRaises(PlanError):
            protocol.placement_payload("nonexistent_pattern")

    def test_parse_message_valid_bytes_and_ignored_inputs(self):
        self.assertEqual(
            protocol.parse_message('{"t": "hello", "version": 1}')["kind"], "hello"
        )
        self.assertEqual(
            protocol.parse_message(b'{"mode": "X", "rtt": 12}')["kind"], "state"
        )
        self.assertIsNone(protocol.parse_message("{not-json"))
        self.assertIsNone(protocol.parse_message("[1, 2, 3]"))
        self.assertIsNone(protocol.parse_message('{"t": "unknown"}'))


class PanelReportsTests(unittest.TestCase):
    def test_live_sample_and_graph_caption(self):
        self.assertIsNone(reports.live_sample({"test": {"state": "idle"}}))
        sample = reports.live_sample(
            {
                "test": {"state": "running", "elapsed_s": 1.25},
                "e2e": 22.0,
                "rtt": 14.0,
                "delay_ms": 0.0,
                "x_fps": 60.0,
                "y_fps": 0.0,
                "z_stats": {"fps": 59.8},
                "mode": "X",
                "paused": False,
            }
        )
        self.assertEqual(sample["t"], 1.25)
        self.assertEqual(sample["z_fps"], 59.8)
        self.assertEqual(reports.graph_caption(None, live=True), "live (no run yet)")
        cap = reports.graph_caption(
            {
                "id": "r1",
                "plan": {"name": "smoke", "placement": "all_cloud"},
                "summary": {"e2e": {"n": 5, "p50": 18.2}},
            }
        )
        self.assertIn("r1", cap)
        self.assertIn("smoke", cap)
        self.assertIn("e2e p50 18.2", cap)

    def test_report_paths_csv_and_z_launch_helpers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(
                reports.report_folder({}, root), root / "logs" / "reports"
            )
            self.assertEqual(
                reports.report_png({"id": "run1", "folder": str(root / "r1")}, root),
                root / "r1" / "run1.png",
            )
        csv_text = reports.report_csv({"samples": [{"t": 0.1, "e2e": 12.0}]})
        self.assertIn("t,e2e", csv_text)
        self.assertIn("0.1,12.0", csv_text)

        self.assertEqual(reports.y_host("ws://192.168.1.5:8002"), "192.168.1.5")
        self.assertEqual(reports.y_host("ws://[::1]:8002"), "::1")
        env = reports.z_env({"SDL_VIDEODRIVER": "dummy"}, "ws://10.0.0.2:8002")
        self.assertEqual(env["FYP_TEST"], "1")
        self.assertEqual(env["FYP_Y_IP"], "10.0.0.2")
        self.assertNotIn("SDL_VIDEODRIVER", env)
        cmd = reports.z_command(ROOT, python="py.exe")
        self.assertEqual(cmd, ["py.exe", "-u", "z_client.py"])


class PanelSystemAndLinkTests(unittest.TestCase):
    def test_focus_window_nonexistent_is_safe(self):
        self.assertIsInstance(system.focus_window("no-such-window-xyz-999"), bool)

    def test_open_folder_missing_returns_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist"
            ok, msg = system.open_folder(missing)
            self.assertFalse(ok)
            self.assertIn("not found", msg)

    def test_launch_z_missing_python_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, msg = system.launch_z_process(tmp, "ws://127.0.0.1:8002")
            self.assertIsNone(proc)
            self.assertIn("python not found", msg)

    def test_ylink_close_and_send_before_start(self):
        inbox = queue.Queue()
        client = link.YLink("ws://127.0.0.1:9", inbox)
        try:
            client.close()
            self.assertFalse(client.send({"cmd": "hello"}))
        finally:
            client._loop.close()


class _DummyStatusVar:
    def __init__(self):
        self.value = ""

    def set(self, value):
        self.value = value


class _DummyGraphPanel:
    def __init__(self):
        self.live_samples = []
        self.graph_report = None
        self.collected = []

    def draw(self):
        pass

    def set_report(self, report):
        self.graph_report = report

    def collect_live_sample(self, state, current, previous):
        self.collected.append((state, current, previous))

    def current_report_payload(self):
        return {"id": "run42", "samples": [{"t": 0.1, "e2e": 12.0}]}


class _DummyReportHost(report_actions.ReportActionsMixin):
    def __init__(self):
        self.root = None
        self.link = None
        self.state = {"test": {"state": "running"}}
        self.reports = [{"id": "r1", "folder": "logs/reports/r1"}]
        self.report_cache = {}
        self.pending_csv = None
        self.pending_graph = None
        self.status_var = _DummyStatusVar()
        self.graph_panel = _DummyGraphPanel()
        self.sent = []

    def _send(self, payload, what):
        self.sent.append((payload, what))


class PanelReportActionsMixinTests(unittest.TestCase):
    def test_meta_for_and_collect_live_sample(self):
        host = _DummyReportHost()
        self.assertEqual(host._meta_for("r1")["folder"], "logs/reports/r1")
        self.assertEqual(host._meta_for("missing"), {"id": "missing"})
        self.assertEqual(host._meta_for(""), {})
        host._collect_live_sample("running", "warmup")
        self.assertEqual(len(host.graph_panel.collected), 1)
        host.live_samples = [{"t": 0.0}]
        self.assertEqual(host.live_samples, [{"t": 0.0}])

    def test_save_csv_and_on_save_graph_and_open_folder_paths(self):
        host = _DummyReportHost()
        rep = {"id": "rep1", "samples": [{"t": 0.1, "e2e": 15.0}]}
        with tempfile.TemporaryDirectory() as tmp:
            out_csv = Path(tmp) / "out.csv"
            with mock.patch.object(
                report_actions.filedialog, "asksaveasfilename", return_value=""
            ):
                self.assertIsNone(host._save_csv(rep))
                self.assertIsNone(host.on_save_graph())

            with mock.patch.object(
                report_actions.filedialog, "asksaveasfilename", return_value=str(out_csv)
            ):
                saved = host._save_csv(rep)
            self.assertEqual(saved, str(out_csv))
            self.assertIn("CSV saved", host.status_var.value)
            self.assertIn("0.1,15.0", out_csv.read_text(encoding="utf-8"))

            with mock.patch.object(
                report_actions.filedialog,
                "asksaveasfilename",
                return_value=str(Path(tmp) / "g.png"),
            ), mock.patch.object(
                report_actions.pm, "save_graph", side_effect=OSError("disk full")
            ):
                self.assertIsNone(host.on_save_graph())
                self.assertIn("graph export failed", host.status_var.value)

        with mock.patch.object(
            report_actions, "open_folder", return_value=(False, "missing dir")
        ):
            self.assertIsNone(host._open_folder({}))
            self.assertEqual(host.status_var.value, "missing dir")


if __name__ == "__main__":
    unittest.main()
