"""Tests for the shared test-plan model."""
import ast
import json
from pathlib import Path
import unittest

from common.testplan import (
    SUMMARY_KEYS,
    Event,
    PlanError,
    TestPlan,
    demo_plan,
    parse_size,
    percentile,
    stream_every,
    summarize,
    video_payload,
    video_setting,
)


class TestPlanTests(unittest.TestCase):
    def test_valid_plan_round_trip(self):
        raw = {
            "name": "A1 delay sweep",
            "warmup_s": 5,
            "duration_s": 60,
            "seed": 42,
            "workload": "light",
            "mode": "auto",
            "video_preset": "A1",
            "input_pattern": "strafe",
            "events": [
                {"at_s": 25, "kind": "delay", "delay_ms": 0},
                {"at_s": 10, "kind": "delay", "delay_ms": 100, "hold_s": 15},
                {"at_s": 35, "kind": "mode", "mode": "edge", "hold_s": 10},
                {"at_s": 50, "kind": "pause", "hold_s": 5},
            ],
        }
        plan = TestPlan.from_dict(raw)
        self.assertEqual(plan.name, "A1 delay sweep")
        self.assertEqual(plan.video_settings()["gop"], 120)
        # to_dict sorts events by time
        times = [e["at_s"] for e in plan.to_dict()["events"]]
        self.assertEqual(times, sorted(times))
        again = TestPlan.from_dict(json.loads(json.dumps(plan.to_dict())))
        self.assertEqual(again.to_dict(), plan.to_dict())

    def test_mode_override_mapping(self):
        self.assertIsNone(TestPlan(mode="auto").mode_override())
        self.assertEqual(TestPlan(mode="cloud").mode_override(), "X")
        self.assertEqual(TestPlan(mode="edge").mode_override(), "Y")

    def test_rejects_bad_values(self):
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"duration_s": 0})
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"duration_s": 60,
                                "events": [{"at_s": 1, "kind": "delay",
                                            "delay_ms": 500}]})
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"duration_s": 60,
                                "events": [{"at_s": 61, "kind": "delay"}]})
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"duration_s": 60,
                                "events": [{"at_s": 1, "kind": "pause"}]})
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"workload": "insane"})
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"mode": "laggy"})
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"input_pattern": "jump"})

    def test_event_values_and_labels(self):
        delay = Event.from_dict({"at_s": 2, "kind": "delay", "delay_ms": 80})
        self.assertEqual(delay.value(), 80)
        self.assertIn("80", delay.label())
        mode = Event.from_dict({"at_s": 1, "kind": "mode", "mode": "edge"})
        self.assertEqual(mode.value(), "edge")
        pattern = Event.from_dict({"at_s": 1, "kind": "pattern",
                                   "pattern": "circle"})
        self.assertEqual(pattern.value(), "circle")

    def test_segments_cover_timeline(self):
        plan = TestPlan(
            duration_s=20,
            events=[
                Event(at_s=5, kind="delay", delay_ms=100, hold_s=5),
                Event(at_s=12, kind="mode", mode="edge", hold_s=3),
                Event(at_s=15, kind="pause", hold_s=2),
            ],
        )
        delay = [s for s in plan.segments() if s.kind == "delay"]
        self.assertEqual(delay[0].value, 0)
        self.assertTrue(any(s.value == 100 and s.start_s == 5 for s in delay))
        mode = [s for s in plan.segments() if s.kind == "mode"]
        self.assertTrue(any(s.value == "edge" for s in mode))
        pauses = [s for s in plan.segments() if s.kind == "pause"]
        self.assertEqual(pauses[0].start_s, 15)
        self.assertEqual(pauses[0].end_s, 17)

    def test_two_sequential_delay_windows_are_allowed(self):
        plan = TestPlan(duration_s=60, events=[
            Event(at_s=10, kind="delay", delay_ms=200, hold_s=20),
            Event(at_s=35, kind="delay", delay_ms=400, hold_s=10),
        ])
        plan.validate()
        delays = [s for s in plan.segments() if s.kind == "delay"]
        self.assertTrue(any(s.value == 200 and s.start_s == 10
                            and s.end_s == 30 for s in delays))
        self.assertTrue(any(s.value == 400 and s.start_s == 35
                            and s.end_s == 45 for s in delays))

    def test_overlapping_delay_windows_are_rejected(self):
        plan = TestPlan(duration_s=60, events=[
            Event(at_s=10, kind="delay", delay_ms=200, hold_s=20),
            Event(at_s=20, kind="delay", delay_ms=400, hold_s=10),
        ])
        with self.assertRaises(PlanError) as caught:
            plan.validate()
        self.assertIn("starts inside the window", str(caught.exception))
        self.assertIn("10 -> 30s", str(caught.exception))

    def test_render_overdraw_is_optional_and_bounded(self):
        # WS5 render load: the plan may ask for N x the raster work per frame.
        base = TestPlan.from_dict({"name": "x", "duration_s": 5})
        self.assertEqual(base.render_overdraw, 1)          # shipped game
        loaded = TestPlan.from_dict({"name": "x", "duration_s": 5,
                                     "render_overdraw": 8})
        self.assertEqual(loaded.render_overdraw, 8)
        self.assertEqual(loaded.to_dict()["render_overdraw"], 8)
        self.assertNotIn("render_overdraw", base.to_dict())
        # round trip through JSON (plans travel to the tiers)
        self.assertEqual(TestPlan.from_dict(json.loads(json.dumps(loaded.to_dict())))
                         .render_overdraw, 8)
        for bad in (0, -1, 65, "many", 2.5):
            with self.assertRaises(PlanError, msg=bad):
                TestPlan.from_dict({"name": "x", "duration_s": 5,
                                    "render_overdraw": bad})

    def test_client_overdraw_is_independent_of_y(self):
        # WS5: the client's renderer can be loaded while Y stays at 1 - the
        # asymmetry that a weak client (or a 3D title) has, and the only way to
        # ask "when does streaming become the cheaper client option".
        plan = TestPlan.from_dict({"name": "x", "duration_s": 5,
                                   "render_overdraw": 1, "client_overdraw": 16})
        self.assertEqual(plan.render_overdraw, 1)
        self.assertEqual(plan.client_overdraw, 16)
        self.assertEqual(plan.to_dict()["client_overdraw"], 16)
        self.assertNotIn("render_overdraw", plan.to_dict())   # still 1 -> omitted
        both = TestPlan.from_dict({"name": "x", "duration_s": 5,
                                   "render_overdraw": 4, "client_overdraw": 4})
        self.assertEqual((both.render_overdraw, both.client_overdraw), (4, 4))
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"name": "x", "duration_s": 5,
                                "client_overdraw": 0})

    def test_video_fps_maps_to_a_stream_stride(self):
        self.assertEqual(stream_every(60), 1)
        self.assertEqual(stream_every(30), 2)
        self.assertEqual(stream_every(20), 3)
        self.assertEqual(stream_every(15), 4)
        with self.assertRaises(PlanError) as caught:
            stream_every(45)
        self.assertIn("fps must be one of 60, 30, 20, 15",
                      str(caught.exception))

    def test_video_size_accepts_pairs_and_text(self):
        self.assertEqual(parse_size("960x540"), (960, 540))
        self.assertEqual(parse_size([1280, 720]), (1280, 720))
        self.assertEqual(parse_size((640, 360)), (640, 360))
        for bad in ("1000x1000", "960", "abcxdef", [1, 2, 3]):
            with self.assertRaises(PlanError, msg=bad):
                parse_size(bad)

    def test_video_setting_keeps_only_what_is_given(self):
        self.assertEqual(video_setting(None), {})
        self.assertEqual(video_setting({}), {})
        self.assertEqual(video_setting({"fps": 30}),
                         {"fps": 30, "stream_every": 2})
        self.assertEqual(video_setting({"size": "960x540", "fps": 20}),
                         {"size": [960, 540], "fps": 20, "stream_every": 3})
        self.assertEqual(video_setting({"bitrate": 2_000_000, "gop": 30}),
                         {"bitrate": 2_000_000, "gop": 30})
        with self.assertRaises(PlanError):
            video_setting({"size": "10x10"})
        with self.assertRaises(PlanError):
            video_setting({"gop": 0})
        with self.assertRaises(PlanError):
            video_setting({"bitrate": 5})
        with self.assertRaises(PlanError):
            video_setting("960x540")          # must be an object

    def test_plan_carries_explicit_per_tier_video(self):
        plan = TestPlan.from_dict({
            "name": "video", "duration_s": 10,
            "x_video": {"size": "960x540", "fps": 30},
            "y_video": {"size": "640x360", "fps": 20},
        })
        self.assertEqual(plan.x_video["stream_every"], 2)
        self.assertEqual(plan.y_video["size"], [640, 360])
        saved = plan.to_dict()
        self.assertEqual(saved["x_video"], {"size": [960, 540], "fps": 30,
                                            "stream_every": 2})
        self.assertEqual(saved["y_video"]["stream_every"], 3)
        # absent blocks stay absent so old plans are byte-identical
        plain = TestPlan.from_dict({"name": "plain", "duration_s": 5})
        self.assertNotIn("x_video", plain.to_dict())
        self.assertNotIn("y_video", plain.to_dict())

    def test_plan_rejects_a_bad_video_block(self):
        with self.assertRaises(PlanError) as caught:
            TestPlan.from_dict({"name": "bad", "x_video": {"fps": 45}})
        self.assertIn("fps must be one of", str(caught.exception))

    def test_percentile(self):
        self.assertIsNone(percentile([], 0.5))
        self.assertEqual(percentile([5], 0.9), 5)
        values = list(range(1, 101))
        self.assertAlmostEqual(percentile(values, 0.50), 50.5)
        self.assertAlmostEqual(percentile(values, 0.90), 90.1)

    def test_summary_skips_paused_and_missing(self):
        samples = [
            {"e2e": 10, "rtt": 30, "paused": False, "x_encode": None},
            {"e2e": 20, "rtt": 40, "paused": False},
            {"e2e": 999, "rtt": 999, "paused": True},
        ]
        summary = summarize(samples)
        self.assertEqual(summary["e2e"]["n"], 2)
        self.assertEqual(summary["e2e"]["max"], 20)
        self.assertEqual(summary["e2e"]["p50"], 15)
        self.assertEqual(summary["x_encode"]["n"], 0)

    def test_demo_plan_is_valid(self):
        plan = demo_plan()
        plan.validate()
        self.assertEqual(plan.duration_s, 10)
        self.assertEqual(len(plan.events), 2)

    def test_video_payload_for_presets(self):
        a0 = video_payload("A0")
        self.assertEqual(a0["t"], "video")
        self.assertEqual(a0["gop"], 30)
        self.assertEqual(a0["size"], [1280, 720])
        self.assertFalse(a0["intra_refresh"])
        a2 = video_payload("a2")                  # case-insensitive
        self.assertEqual(a2["size"], [960, 540])
        self.assertEqual(a2["gop"], 120)
        intra = video_payload("intra")
        self.assertTrue(intra["intra_refresh"])
        self.assertIsNone(video_payload("current"))
        self.assertIsNone(video_payload("nope"))
        json.dumps(a0)                            # must be wire-ready

    def test_video_command_matches_preset(self):
        plan = TestPlan(video_preset="A1")
        command = plan.video_command()
        self.assertEqual(command["gop"], 120)
        self.assertEqual(command["size"], [1280, 720])
        self.assertIsNone(TestPlan(video_preset="current").video_command())

    def test_summary_covers_runtime_video_metrics(self):
        self.assertIn("x_encode", SUMMARY_KEYS)
        self.assertIn("x_encode_p95", SUMMARY_KEYS)
        self.assertIn("x_kf", SUMMARY_KEYS)

    def test_placement_axis(self):
        self.assertEqual(TestPlan().placement, "legacy")
        plan = TestPlan.from_dict({"placement": "All_Cloud"})
        self.assertEqual(plan.placement, "all_cloud")
        self.assertEqual(plan.to_dict()["placement"], "all_cloud")
        table = plan.placement_table()
        self.assertEqual(table["L"], "X")
        self.assertEqual(table["A"], "X")
        self.assertIsNone(TestPlan(placement="legacy").placement_table())
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"placement": "k8s"})

    def test_custom_placement_round_trip(self):
        tasks = {"A": "X", "B": "Y", "C": "Y", "D": "Y", "E": "Y", "L": "X"}
        plan = TestPlan.from_dict({"placement": "custom",
                                   "placement_tasks": tasks})
        self.assertEqual(plan.placement, "custom")
        self.assertEqual(plan.placement_table(), tasks)
        data = plan.to_dict()
        self.assertEqual(data["placement_tasks"], tasks)
        again = TestPlan.from_dict(json.loads(json.dumps(data)))
        self.assertEqual(again.to_dict(), data)

    def test_custom_placement_is_validated(self):
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"placement": "custom"})          # no table
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"placement": "custom",
                                "placement_tasks": {"A": "X"}})  # incomplete
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"placement": "custom",
                                "placement_tasks": {"A": "X", "B": "X",
                                                    "C": "X", "D": "X",
                                                    "E": "X", "L": "Y"}})
        with self.assertRaises(PlanError):
            TestPlan.from_dict({"placement": "all_cloud",
                                "placement_tasks": {"A": "X"}})

    def test_presets_do_not_emit_a_task_table(self):
        data = TestPlan(placement="offload_ab").to_dict()
        self.assertNotIn("placement_tasks", data)



class LongNameTests(unittest.TestCase):
    def test_an_84_character_name_is_not_truncated(self):
        # two canonical plans are this long; truncating them made a report
        # impossible to match back to the plan it ran
        name = ("WS5 placement gap - A,B,C on X / D,E on Y "
                "(offload C: cloud sim, edge render+encode)")
        self.assertEqual(len(name), 84)
        plan = TestPlan.from_dict({"name": name})
        self.assertEqual(plan.name, name)


class YGatewayRunnerRegressionTests(unittest.TestCase):
    def test_test_runner_finish_calls_match_definition(self):
        # Prevents paused-timeout `self.finish(reason="paused timeout")` from
        # crashing ping_loop() with TypeError.
        import Edge_Y.runner
        import y_gateway

        self.assertIs(y_gateway.TestRunner, Edge_Y.runner.TestRunner)
        src = Path(__file__).resolve().parent.parent / "Edge_Y" / "runner.py"
        tree = ast.parse(src.read_text(encoding="utf-8"), filename=str(src))
        runner_cls = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "TestRunner"
        )
        finish_def = next(
            node for node in runner_cls.body
            if isinstance(node, ast.FunctionDef) and node.name == "finish"
        )
        params = [arg.arg for arg in finish_def.args.args if arg.arg != "self"]
        kwonly = [arg.arg for arg in finish_def.args.kwonlyargs]
        allowed_kw = set(params) | set(kwonly)
        calls = [
            node for node in ast.walk(runner_cls)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "self"
            and node.func.attr == "finish"
        ]
        self.assertGreaterEqual(len(calls), 2)
        for call in calls:
            self.assertLessEqual(len(call.args), len(params))
            for kw in call.keywords:
                self.assertIn(kw.arg, allowed_kw,
                              f"unexpected keyword {kw.arg!r} in self.finish()")


if __name__ == "__main__":
    unittest.main()
