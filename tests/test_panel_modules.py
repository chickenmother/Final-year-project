"""Unit tests for the modular ``tools.panel`` package and compatibility facade."""
import queue
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.testplan import PlanError, TestPlan
from tools import panel_model as facade
from tools.panel import link, plan_model, protocol, reports, state_model, system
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


if __name__ == "__main__":
    unittest.main()
