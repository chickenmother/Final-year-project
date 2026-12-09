"""Tests for the WS2.2 panel model (no Tk, no websocket)."""
import json
import tempfile
import unittest
from pathlib import Path

from common.testplan import PlanError
from tools import panel_model as pm


class PlanEditingTests(unittest.TestCase):
    def test_blank_plan_is_valid(self):
        plan = pm.blank_plan()
        plan.validate()
        self.assertEqual(plan.events, [])

    def test_build_plan_coerces_form_strings(self):
        plan = pm.build_plan({"name": "form", "warmup_s": "2", "duration_s": "15",
                              "seed": "7", "workload": "LIGHT", "mode": "Cloud",
                              "video_preset": "a1", "input_pattern": "Strafe"})
        self.assertEqual(plan.duration_s, 15.0)
        self.assertEqual(plan.seed, 7)
        self.assertEqual(plan.workload, "light")
        self.assertEqual(plan.mode, "cloud")
        self.assertEqual(plan.video_preset, "A1")
        self.assertEqual(plan.input_pattern, "strafe")

    def test_build_plan_rejects_bad_values(self):
        with self.assertRaises(PlanError):
            pm.build_plan({"duration_s": "0"})
        with self.assertRaises(PlanError):
            pm.build_plan({"workload": "insane"})

    def test_update_plan_keeps_events(self):
        plan = pm.add_event(pm.blank_plan(), 5, "delay", 100)
        updated = pm.update_plan(plan, {"name": "renamed", "duration_s": 30})
        self.assertEqual(updated.name, "renamed")
        self.assertEqual(updated.duration_s, 30.0)
        self.assertEqual(len(updated.events), 1)
        self.assertEqual(plan.name, "WS2.2 panel run")   # original untouched

    def test_build_plan_carries_a_custom_table(self):
        fields = {"name": "split", "placement": "custom"}
        tasks = {"A": "X", "B": "Y", "C": "Y", "D": "Y", "E": "Y", "L": "X"}
        plan = pm.build_plan(fields, (), tasks)
        self.assertEqual(plan.placement, "custom")
        self.assertEqual(plan.placement_tasks, tasks)
        # a preset ignores the rows, so the plan stays preset-shaped
        preset = pm.build_plan({"placement": "all_cloud"}, (), tasks)
        self.assertEqual(preset.placement, "all_cloud")
        self.assertEqual(preset.placement_tasks, {})

    def test_update_plan_keeps_the_custom_table(self):
        tasks = {"A": "Y", "B": "Y", "C": "X", "D": "X", "E": "X", "L": "X"}
        plan = pm.build_plan({"name": "chain", "placement": "custom"}, (), tasks)
        updated = pm.update_plan(plan, {"duration_s": 45})
        self.assertEqual(updated.placement_tasks, tasks)
        self.assertEqual(updated.duration_s, 45.0)

    def test_preset_tasks_and_tasks_for(self):
        self.assertEqual(pm.preset_tasks("offload_ab")["A"], "Y")
        self.assertEqual(pm.preset_tasks("legacy")["A"], "X")
        self.assertEqual(pm.preset_tasks("legacy")["L"], "X")
        plan = pm.blank_plan()
        self.assertEqual(pm.tasks_for(plan), pm.preset_tasks("legacy"))
        tasks = {"A": "Y", "B": "Y", "C": "Y", "D": "Y", "E": "Y", "L": "X"}
        custom = pm.build_plan({"placement": "custom"}, (), tasks)
        self.assertEqual(pm.tasks_for(custom), tasks)

    def test_chain_line(self):
        self.assertEqual(pm.chain_line({}), "-")
        self.assertEqual(pm.chain_line({"channels": {}, "x_channels": {}}), "-")
        line = pm.chain_line({
            "chain_crossings": 1, "mode": "Y",
            "channels": {"stream_tier": "Y", "state_msgs": 10,
                         "state_bytes": 2048, "pixel_msgs": 0,
                         "pixel_bytes": 0, "stalls": 0},
            "x_channels": {"state_msgs": 5, "state_bytes": 1024,
                           "pixel_msgs": 2, "pixel_bytes": 3 * 1024 * 1024,
                           "stalls": 0},
        })
        self.assertIn("1 crossing(s)", line)
        self.assertIn("stream Y", line)
        self.assertIn("state 3 kB", line)
        self.assertIn("pixels 3.0 MB", line)
        self.assertIn("0 stall(s)", line)
        # A preset run has no chain counters, so the panel shows "-".
        self.assertEqual(pm.chain_line({"channels": {}, "x_channels": {},
                                        "chain_crossings": 0}), "-")
        # A chain that never crosses (A-E on Y) still reports its stream tier.
        self.assertEqual(pm.chain_line({"chain_crossings": 0,
                                        "channels": {"stream_tier": "Y"}}),
                         "0 crossing(s) · stream Y · 0 stall(s)")
        # ...and the counters' own crossing count is used when state lacks it.
        self.assertEqual(pm.chain_line({"channels": {"stream_tier": "X",
                                                     "crossings": 2}}),
                         "2 crossing(s) · stream X · 0 stall(s)")

    def test_chain_line_warning_wins(self):
        """A stale Cloud X must be visible even with live counters (WS3.5)."""
        line = pm.chain_line({
            "chain_warning": "Cloud X (ws3.4) did not confirm chain support",
            "channels": {"stream_tier": "Y", "stalls": 0},
        })
        self.assertTrue(line.startswith("⚠ "))
        self.assertIn("did not confirm chain support", line)

    def test_graph_caption_and_report_folders(self):
        self.assertEqual(pm.graph_caption(None, live=True), "live (no run yet)")
        self.assertEqual(pm.graph_caption(None), "-")
        report = {"id": "20261126-151214",
                  "plan": {"name": "split", "placement": "custom"},
                  "summary": {"e2e": {"n": 10, "p50": 15.1}}}
        caption = pm.graph_caption(report)
        self.assertIn("20261126-151214", caption)
        self.assertIn("split", caption)
        self.assertIn("custom", caption)
        self.assertIn("15.1", caption)
        # a per-run folder wins over the flat file path
        root = Path(r"C:\repo")
        self.assertEqual(pm.report_folder(
            {"folder": str(root / "logs" / "reports" / "20261126-151214"),
             "file": "ignored"}, root),
            root / "logs" / "reports" / "20261126-151214")
        self.assertEqual(pm.report_folder(
            {"file": str(root / "logs" / "reports" / "20261119-171500.json")},
            root), root / "logs" / "reports")
        self.assertEqual(pm.report_folder({}, root), root / "logs" / "reports")
        self.assertEqual(
            pm.report_png({"id": "20261126-151214",
                           "folder": str(root / "run")}, root),
            root / "run" / "20261126-151214.png")

    def test_live_sample_reads_a_state_push(self):
        idle = {"test": {"state": "idle"}}
        self.assertIsNone(pm.live_sample(idle))
        self.assertIsNone(pm.live_sample({"test": {"state": "finished"}}))
        state = {"test": {"state": "running", "elapsed_s": 5.5},
                 "e2e": 12.0, "rtt": 4.0, "delay_ms": 100, "rtt_zy": 1.5,
                 "x_fps": 60.0, "y_fps": 59.0, "mode": "Y",
                 "z_stats": {"fps": 58.5}}
        sample = pm.live_sample(state)
        self.assertEqual(sample["t"], 5.5)
        self.assertEqual((sample["e2e"], sample["rtt"], sample["delay"]),
                         (12.0, 4.0, 100.0))
        self.assertEqual(sample["z_fps"], 58.5)
        self.assertEqual(sample["mode"], "Y")
        geometry = pm.graph_geometry([sample, dict(sample, t=6.5)],
                                     300, 160)
        self.assertFalse(geometry["empty"])

    def test_load_decoder_and_gates_cells(self):
        """WS5: the panel must show the load, the codec path and the gates.

        Each of these has cost us a run: a stress row is unreadable without its
        overdraw, a run was believed to be on NVENC while the encoder had fallen
        back to software, and invalid cells were only discovered at archive time.
        """
        state = {"render_overdraw": 32, "client_overdraw": 8,
                 "z_decoder": "h264_qsv", "y_frame_kb": 4.1,
                 "rtt": 104.0, "z_connected": True, "stalls": 0,
                 "z_stats": {"fps": 60.0}}
        self.assertEqual(pm.load_cell(state), "x32 / x8")
        self.assertEqual(pm.load_cell({}), "x1 / x1")
        self.assertEqual(pm.decoder_cell(state), "h264_qsv (hw)")
        self.assertEqual(pm.decoder_cell({"z_decoder": "h264"}), "h264 (sw)")
        self.assertEqual(pm.decoder_cell({}), "-")
        self.assertEqual(pm.gates_cell(state), "ok")

        # ... and each failure mode is named, not just flagged
        self.assertIn("rtt 0", pm.gates_cell(dict(state, rtt=0.0)))
        self.assertIn("z_fps", pm.gates_cell(dict(state, z_stats={"fps": 41.0})))
        self.assertIn("stalls", pm.gates_cell(dict(state, stalls=3)))
        self.assertIn("no Z", pm.gates_cell(dict(state, z_connected=False)))
        self.assertEqual(pm.panels_cell({"panels": 1}), "1")
        self.assertTrue(pm.panels_cell({"panels": 2}).startswith("2"))
        # the live metrics dict carries them (the panel binds these keys)
        live = pm.metrics(state)
        for key in ("load", "decoder", "y_kb", "gates", "panels"):
            self.assertIn(key, live)

    def test_save_graph_writes_a_png(self):
        report = {"id": "live", "samples": [{"t": 0, "e2e": 10},
                                            {"t": 1, "e2e": 20}],
                  "events": []}
        with tempfile.TemporaryDirectory() as tmp:
            path = pm.save_graph(report, Path(tmp) / "graph.png",
                                 width=320, height=180)
            self.assertTrue(Path(path).is_file())
            self.assertEqual(Path(path).read_bytes()[:4], b"\x89PNG")

    def test_event_rows_show_the_hold_and_the_window(self):
        plan = pm.build_plan({"name": "events", "duration_s": 60,
                              "placement": "legacy"}, ())
        plan = pm.add_event(plan, 10, "delay", 200, 20)
        plan = pm.add_event(plan, 40, "delay", 400, None)
        rows = pm.event_rows(plan)
        self.assertEqual(rows[0]["hold"], "20 s")
        self.assertEqual(rows[0]["window"], "10 → 30 s")
        self.assertEqual(rows[1]["hold"], "—")
        self.assertEqual(rows[1]["window"], "40 s → end")
        # the panel's own label helper used to hide the hold entirely
        self.assertEqual(rows[0]["label"], "delay 200 ms")

    def test_overlapping_delays_are_refused_by_add_event(self):
        plan = pm.build_plan({"name": "events", "duration_s": 60}, ())
        plan = pm.add_event(plan, 10, "delay", 200, 20)
        with self.assertRaises(PlanError) as caught:
            pm.add_event(plan, 20, "delay", 400, 10)
        self.assertIn("starts inside the window", str(caught.exception))

    def test_chain_line_shows_the_tick_rate_and_timeouts(self):
        line = pm.chain_line({"chain_crossings": 2,
                              "channels": {"stream_tier": "Y"},
                              "chain_ticks_s": 16.5, "chain_timeouts": 0})
        self.assertIn("16.5 tick/s", line)
        self.assertNotIn("timeout", line)
        flagged = pm.chain_line({"channels": {"stream_tier": "Y"},
                                 "chain_ticks_s": 4.0, "chain_timeouts": 2})
        self.assertIn("4.0 tick/s", flagged)
        self.assertIn("2 timeout(s)", flagged)

    def test_chain_summary_and_titles(self):
        self.assertIn("legacy", pm.chain_summary({}))
        summary = pm.chain_summary(pm.preset_tasks("offload_ab"))
        self.assertIn("1 crossing", summary)
        self.assertIn("state", summary)
        self.assertIn("stream from X", summary)
        split = dict(pm.preset_tasks("all_cloud"), E="Y")
        self.assertIn("pixels channel", pm.chain_summary(split))
        self.assertEqual(pm.stage_title("A"), "A simulation")
        self.assertEqual(pm.stage_title("L"), "L leaderboard")
        self.assertEqual(pm.TASK_ROWS, ("A", "B", "C", "D", "E", "L"))

    def test_plan_text_round_trip(self):
        plan = pm.add_event(pm.blank_plan(), 5, "pause", hold_s=2)
        again = pm.plan_from_text(pm.plan_text(plan))
        self.assertEqual(again.to_dict(), plan.to_dict())

    def test_plan_from_text_reports_bad_input(self):
        with self.assertRaises(PlanError):
            pm.plan_from_text("{not json", source="broken.json")
        with self.assertRaises(PlanError):
            pm.plan_from_text(json.dumps({"duration_s": 0}))
        with self.assertRaises(PlanError):
            pm.plan_from_text(json.dumps([1, 2, 3]))

    def test_plan_from_text_tolerates_bom(self):
        plan = pm.blank_plan("bom")
        again = pm.plan_from_text("\ufeff" + json.dumps(plan.to_dict()))
        self.assertEqual(again.to_dict(), plan.to_dict())


    def test_save_and_load_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plans" / "custom.json"
            plan = pm.add_event(pm.blank_plan("saved"), 3, "mode", "edge")
            written = pm.save_plan(path, plan)
            self.assertEqual(written, path)
            loaded = pm.load_plan(path)
            self.assertEqual(loaded.to_dict(), plan.to_dict())
            self.assertEqual(pm.plan_files(path.parent), [path])
            self.assertEqual(pm.plan_files(Path(tmp) / "missing"), [])

    def test_custom_table_survives_save_and_load(self):
        """The panel's Save/Load path must keep a per-stage table (WS3.5)."""
        tasks = {"A": "X", "B": "Y", "C": "X", "D": "X", "E": "X", "L": "X"}
        plan = pm.build_plan({"name": "A X B Y C X", "placement": "custom",
                              "workload": "medium"}, (), tasks)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "split.json"
            pm.save_plan(path, plan)
            loaded = pm.load_plan(path)
            self.assertEqual(loaded.placement, "custom")
            self.assertEqual(loaded.placement_tasks, tasks)
            self.assertEqual(loaded.to_dict()["placement_tasks"], tasks)
            self.assertEqual(pm.tasks_for(loaded), tasks)
            self.assertEqual(pm.chain_summary(pm.tasks_for(loaded)),
                             "2 crossing(s) · state · stream from X")

    def test_add_event_variants(self):
        plan = pm.blank_plan()
        plan = pm.add_event(plan, "5", "delay", "100", "3")
        plan = pm.add_event(plan, 10, "mode", "edge", 4)
        plan = pm.add_event(plan, 20, "pattern", "shoot")
        plan = pm.add_event(plan, 30, "pause", None, 2)
        self.assertEqual([e.kind for e in plan.sorted_events()],
                         ["delay", "mode", "pattern", "pause"])
        self.assertEqual(plan.sorted_events()[0].delay_ms, 100)
        self.assertEqual(plan.sorted_events()[0].hold_s, 3.0)
        self.assertEqual(plan.sorted_events()[2].pattern, "shoot")

    def test_add_event_rejects_bad_kind_and_out_of_window(self):
        plan = pm.blank_plan("window")
        with self.assertRaises(PlanError):
            pm.add_event(plan, 1, "teleport")
        with self.assertRaises(PlanError):
            pm.add_event(plan, plan.duration_s + 5, "delay", 10)
        with self.assertRaises(PlanError):
            pm.add_event(plan, 1, "delay", 999)

    def test_remove_event(self):
        plan = pm.blank_plan()
        plan = pm.add_event(plan, 10, "delay", 50)
        plan = pm.add_event(plan, 20, "pause", None, 3)
        trimmed = pm.remove_event(plan, 0)
        self.assertEqual([e.kind for e in trimmed.events], ["pause"])
        with self.assertRaises(PlanError):
            pm.remove_event(plan, 5)

    def test_event_rows_are_sorted(self):
        plan = pm.blank_plan()
        plan = pm.add_event(plan, 20, "pause", None, 2)
        plan = pm.add_event(plan, 5, "delay", 80)
        rows = pm.event_rows(plan)
        self.assertEqual([row["at_s"] for row in rows], ["5", "20"])
        self.assertEqual(rows[0]["index"], 0)
        self.assertEqual(rows[1]["kind"], "pause")

    def test_timeline_rows(self):
        plan = pm.blank_plan("timeline")
        plan = pm.add_event(plan, 0, "delay", 100, 30)
        plan = pm.add_event(plan, 30, "pause", None, 10)
        rows = {row["kind"]: row for row in pm.timeline_rows(plan, width=20)}
        self.assertEqual(set(rows), set(pm.EVENT_KINDS))
        for row in rows.values():
            self.assertEqual(len(row["bar"]), 20)
        # the baseline delay/mode/pattern segments cover the whole window
        self.assertEqual(rows["delay"]["bar"], "=" * 20)
        self.assertEqual(rows["mode"]["bar"], "M" * 20)
        self.assertEqual(rows["pattern"]["bar"], "i" * 20)
        # pause only marks its own hold window
        self.assertIn("x", rows["pause"]["bar"])
        self.assertIn(" ", rows["pause"]["bar"])
        self.assertIn("100 ms", rows["delay"]["labels"])
        self.assertIn("0-60s strafe", rows["pattern"]["labels"])
        self.assertIn("x= pause", pm.timeline_legend())


class LiveStateTests(unittest.TestCase):
    def test_progress_idle_and_running(self):
        idle = pm.progress({})
        self.assertEqual(idle["state"], "idle")
        self.assertEqual(idle["progress"], 0.0)
        state = {"test": {"state": "running", "elapsed_s": 12.34,
                          "duration_s": 60, "remaining_s": 47.66,
                          "progress": 0.2,
                          "next_event": {"label": "delay 0 ms"}}}
        running = pm.progress(state)
        self.assertEqual(running["label"], "running 12.3/60.0 s")
        self.assertEqual(running["next"], "delay 0 ms")
        self.assertAlmostEqual(running["progress"], 0.2)

    def test_progress_warmup_finished_error_and_clamp(self):
        warmup = pm.progress({"test": {"state": "warmup", "warmup_left_s": 3.5}})
        self.assertIn("warm-up 3.5 s", warmup["label"])
        finished = pm.progress({"test": {"state": "finished", "elapsed_s": 60}})
        self.assertIn("finished after 60.0 s", finished["label"])
        failed = pm.progress({"test": {"state": "error", "error": "no Z"}})
        self.assertIn("no Z", failed["label"])
        clamped = pm.progress({"test": {"state": "running", "progress": 5}})
        self.assertEqual(clamped["progress"], 1.0)

    def test_metrics_formatting(self):
        state = {"mode": "X", "linked": True, "paused": False,
                 "rtt": 63.04, "delay_ms": 0, "e2e": 79.2, "rtt_zy": None,
                 "x_fps": 60, "y_fps": 30.02,
                 "z_stats": {"fps": 59.8, "decode": 2.9}}
        values = pm.metrics(state)
        self.assertEqual(values["mode"], "X")
        self.assertEqual(values["linked"], "yes")
        self.assertEqual(values["rtt"], "63")
        self.assertEqual(values["e2e"], "79")
        self.assertEqual(values["y_fps"], "30.0")
        self.assertEqual(values["z_fps"], "59.8")
        self.assertEqual(values["rtt_zy"], "-")
        self.assertEqual(pm.metrics({})["mode"], "-")
        self.assertEqual(pm.fmt("abc"), "abc")

    def test_metrics_from_x_stats_and_applied_video(self):
        state = {"x_stats": {"encode_p50": 5.44, "encode_p95": 8.06,
                             "keyframes_s": 0.52, "frame_kb": 110.4},
                 "x_video": {"size": [1280, 720], "gop": 120,
                             "intra_refresh": False}}
        values = pm.metrics(state)
        self.assertEqual(values["x_encode"], "5.4")
        self.assertEqual(values["x_encode_p95"], "8.1")
        self.assertEqual(values["x_kf"], "0.52")
        self.assertEqual(values["x_kb"], "110.4")
        self.assertEqual(values["x_video"], "1280x720 GOP 120")
        intra = pm.metrics({"x_video": {"size": [960, 540], "gop": 120,
                                        "intra_refresh": True}})
        self.assertEqual(intra["x_video"], "960x540 GOP 120 intra")
        self.assertEqual(pm.metrics({})["x_encode"], "-")
        self.assertEqual(pm.video_label(None), "-")

    def test_metrics_placement_and_task_lines(self):
        state = {"placement": {"A": "X", "B": "X", "C": "X", "D": "X",
                               "E": "X", "L": "X"},
                 "task_stats": {"sim": {"X": {"n": 60, "p50": 1.2},
                                        "Y": {"n": 60, "p50": 0.4}},
                                "render": {"X": {"n": 60, "p50": 2.5}},
                                "encode": {}}}
        values = pm.metrics(state)
        self.assertIn("A/B/C/D/E/L on X", values["placement"])
        self.assertEqual(values["task_sim"], "X 1.2 / Y 0.40")
        self.assertEqual(values["task_render"], "X 2.5")
        self.assertEqual(values["task_encode"], "-")
        self.assertEqual(pm.metrics({})["placement"], "legacy whole-pipeline")

    def test_sub_millisecond_task_p50_keeps_two_decimals(self):
        state = {"task_stats": {"sim": {"X": {"p50": 0.02},
                                        "Y": {"p50": 0.014}}}}
        self.assertEqual(pm.metrics(state)["task_sim"], "X 0.02 / Y 0.01")

    def test_hit_and_offload_lines(self):
        state = {"task_stats": {"hit": {"X": {"p50": 0.42}, "Y": {"p50": 0.31}}},
                 "offload": {"n": 58, "bytes": 62000, "kb_s": 60.5,
                             "total": 744000}}
        values = pm.metrics(state)
        self.assertEqual(values["task_hit"], "X 0.42 / Y 0.31")
        self.assertEqual(values["offload"], "60.5 KB/s · 727 kB")
        self.assertEqual(pm.metrics({})["task_hit"], "-")
        self.assertEqual(pm.metrics({})["offload"], "-")

    def test_placement_payload(self):
        self.assertEqual(pm.placement_payload("all_cloud"),
                         {"cmd": "placement", "pattern": "all_cloud"})
        self.assertEqual(pm.placement_payload("legacy"),
                         {"cmd": "placement", "pattern": "legacy"})
        with self.assertRaises(PlanError):
            pm.placement_payload("k8s")


    def test_buttons_per_phase(self):
        self.assertTrue(pm.buttons("idle")["start"])
        self.assertFalse(pm.buttons("running")["start"])
        self.assertTrue(pm.buttons("running")["pause"])
        self.assertTrue(pm.buttons("paused")["resume"])
        self.assertTrue(pm.buttons("warmup")["stop"])
        self.assertFalse(pm.buttons("warmup")["edit"])
        self.assertFalse(pm.buttons("starting")["pause"])
        self.assertTrue(pm.buttons("finished")["start"])
        self.assertTrue(pm.buttons("error")["edit"])


class ProtocolTests(unittest.TestCase):
    def test_payloads(self):
        plan = pm.blank_plan("payload")
        self.assertEqual(pm.hello_payload(), {"cmd": "hello"})
        self.assertEqual(pm.start_payload(plan)["plan"], plan.to_dict())
        self.assertEqual(pm.preview_payload(plan)["cmd"], "set_plan")
        self.assertEqual(pm.control_payload("pause"), {"cmd": "test_pause"})
        self.assertEqual(pm.control_payload("stop"), {"cmd": "test_stop"})
        self.assertEqual(pm.report_payload(7), {"cmd": "get_report", "id": "7"})
        self.assertEqual(pm.list_payload(), {"cmd": "list_reports"})
        with self.assertRaises(ValueError):
            pm.control_payload("launch")

    def test_video_command_targets_and_partial_settings(self):
        self.assertEqual(pm.video_command("y", "960x540", 30),
                         {"cmd": "video", "target": "y", "size": [960, 540],
                          "fps": 30, "stream_every": 2})
        self.assertEqual(pm.video_command("X", None, "20"),
                         {"cmd": "video", "target": "x", "fps": 20,
                          "stream_every": 3})
        self.assertEqual(pm.video_command("x"), {"cmd": "video",
                                                 "target": "x"})
        with self.assertRaises(PlanError):
            pm.video_command("z", "960x540", 30)
        with self.assertRaises(PlanError):
            pm.video_command("x", "999x999", 30)

    def test_display_command_and_label(self):
        # WS5: Z's window policy. auto/fit carry no size; fixed carries one.
        self.assertEqual(pm.display_command("auto"), {"cmd": "display",
                                                      "mode": "auto"})
        self.assertEqual(pm.display_command("FIT", "1920x1080"),
                         {"cmd": "display", "mode": "fit"})
        self.assertEqual(pm.display_command("fixed", "960x540"),
                         {"cmd": "display", "mode": "fixed",
                          "size": [960, 540]})
        self.assertEqual(pm.display_command(None), {"cmd": "display",
                                                    "mode": "auto"})
        with self.assertRaises(PlanError):
            pm.display_command("stretch")
        with self.assertRaises(PlanError):
            pm.display_command("fixed", "999x999")
        self.assertEqual(pm.display_label(None), "-")
        self.assertEqual(pm.display_label({"mode": "auto",
                                           "size": [1920, 1080]}),
                         "1920x1080 auto")
        self.assertEqual(pm.display_label({"mode": "fixed"}), "? fixed")
        self.assertEqual(pm.metrics({})["z_display"], "-")
        self.assertEqual(pm.metrics({"z_connected": True, "z_display": {
            "mode": "auto", "size": [1920, 1080]}})["z"], "attached")
        self.assertEqual(pm.metrics({})["z"], "absent")
        self.assertEqual(pm.metrics({"e2e_raw": 128.4})["e2e_raw"], "128")

    def test_video_choices_and_labels(self):
        sizes, rates = pm.video_choices()
        self.assertEqual(sizes[0], "1920x1080")
        self.assertIn("960x540", sizes)
        self.assertEqual(rates, ["60", "30", "20", "15"])
        self.assertEqual(pm.video_label({}), "-")
        self.assertEqual(pm.video_label({"size": [960, 540], "gop": 120}),
                         "960x540 GOP 120")
        self.assertEqual(pm.video_label({"size": [960, 540], "fps": 30,
                                         "gop": 10}),
                         "960x540 @ 30 fps · GOP 10")

    def test_build_plan_keeps_the_explicit_video_blocks(self):
        plan = pm.build_plan({"name": "v", "placement": "legacy"}, (), None,
                             {"size": "960x540", "fps": 30},
                             {"fps": 20})
        self.assertEqual(plan.x_video["stream_every"], 2)
        self.assertEqual(plan.y_video["fps"], 20)
        self.assertEqual(plan.to_dict()["x_video"]["size"], [960, 540])

    def test_x_runtime_payloads(self):
        self.assertEqual(pm.x_video_payload("A1"),
                         {"cmd": "x_video", "preset": "A1"})
        self.assertEqual(pm.x_video_payload("intra"),
                         {"cmd": "x_video", "preset": "intra"})
        self.assertIsNone(pm.x_video_payload("current"))
        self.assertEqual(pm.x_stats_payload(), {"cmd": "x_stats", "on": True})
        self.assertEqual(pm.x_stats_payload(False),
                         {"cmd": "x_stats", "on": False})
        self.assertEqual(pm.x_stop_payload(), {"cmd": "x_stop"})

    def test_parse_message(self):
        state = {"mode": "X", "rtt": 60, "test": {"state": "running"}}
        self.assertEqual(pm.parse_message(json.dumps(state))["kind"], "state")
        self.assertEqual(pm.parse_message(b'{"t": "hello", "reports": []}')["kind"],
                         "hello")
        self.assertEqual(pm.parse_message('{"t": "report", "report": {}}')["kind"],
                         "report")
        self.assertEqual(pm.parse_message('{"t": "error", "message": "x"}')["kind"],
                         "error")
        self.assertIsNone(pm.parse_message("not json"))
        self.assertIsNone(pm.parse_message("[1, 2]"))
        self.assertIsNone(pm.parse_message('{"t": "snap"}'))

    def test_phase_helper(self):
        self.assertEqual(pm.phase({}), "idle")
        self.assertEqual(pm.phase({"test": {"state": "paused"}}), "paused")


class ReportTests(unittest.TestCase):
    def test_summary_line(self):
        summary = {"e2e": {"n": 5, "p50": 79.24, "p90": 108.9},
                   "rtt": {"n": 5, "p50": 63.0}, "z_fps": {"n": 0}}
        line = pm.summary_line(summary)
        self.assertIn("e2e p50 79.2", line)
        self.assertIn("rtt p50 63.0", line)
        self.assertNotIn("z_fps", line)
        self.assertEqual(pm.summary_line({}), "-")

    def test_report_rows(self):
        rows = pm.report_rows([
            {"id": "20261123-153034", "date": "2026-11-23", "time": "15:30:34",
             "name": "WS1.3-A1", "summary": {"e2e": {"n": 1, "p50": 79.0}}},
            {"id": "x"},
        ])
        self.assertEqual(rows[0]["id"], "20261123-153034")
        self.assertEqual(rows[0]["when"], "2026-11-23 15:30:34")
        self.assertIn("e2e p50 79.0", rows[0]["detail"])
        self.assertEqual(rows[1]["detail"], "-")

    def test_report_csv(self):
        report = {"samples": [{"t": 0, "e2e": 10},
                              {"t": 1, "e2e": 20, "mode": "X"}]}
        lines = pm.report_csv(report).strip().splitlines()
        self.assertEqual(lines[0], "t,e2e,mode")
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].startswith("0,10"))
        self.assertEqual(pm.report_csv({}).strip(), "t")


class EndZTests(unittest.TestCase):
    def test_y_host(self):
        self.assertEqual(pm.y_host("ws://127.0.0.1:8002"), "127.0.0.1")
        self.assertEqual(pm.y_host("ws://192.168.0.182:8002/"), "192.168.0.182")
        self.assertEqual(pm.y_host("ws://[::1]:8002"), "::1")
        self.assertEqual(pm.y_host("192.168.0.5"), "192.168.0.5")
        self.assertEqual(pm.y_host(""), "")

    def test_z_env(self):
        env = pm.z_env({"SDL_VIDEODRIVER": "dummy", "PATH": "x"},
                       "ws://192.168.0.182:8002")
        self.assertEqual(env["FYP_TEST"], "1")
        self.assertEqual(env["FYP_Y_IP"], "192.168.0.182")
        self.assertNotIn("SDL_VIDEODRIVER", env)
        self.assertEqual(env["PATH"], "x")
        self.assertEqual(pm.z_env({}, "")["FYP_Y_IP"], "127.0.0.1")

    def test_z_command(self):
        command = pm.z_command(Path("C:/repo"))
        self.assertTrue(command[0].replace("\\", "/").endswith(
            "venv/Scripts/python.exe"))
        self.assertEqual(command[1:], ["-u", "z_client.py"])


class PlacementNameAndNextTests(unittest.TestCase):
    def test_placement_label_variants(self):
        self.assertEqual(pm.placement_label("all_cloud"), "All Cloud")
        self.assertEqual(pm.placement_label("offload_ab"), "Offload A/B")
        self.assertEqual(pm.placement_label("all_edge"), "All Edge")
        self.assertEqual(pm.placement_label("client_render"), "Client Render")
        self.assertEqual(pm.placement_label("legacy"), "Legacy")
        self.assertEqual(
            pm.placement_label("custom", {"A": "X", "B": "X", "C": "X", "D": "Y", "E": "Y"}),
            "Offload D/E",
        )
        self.assertEqual(
            pm.placement_label("custom", {"A": "X", "B": "Y", "C": "X", "D": "Y", "E": "Y"}),
            "Custom",
        )

    def test_placement_name_and_next_test_progress(self):
        self.assertEqual(pm.placement_name({}), "-")
        self.assertEqual(
            pm.placement_name({"placement_pattern": "all_cloud", "placement": {"A": "X"}}),
            "All Cloud",
        )
        self.assertEqual(pm.metrics({"placement_pattern": "all_edge"})["placement_name"], "All Edge")

        only_event = pm.progress({"test": {"state": "running", "next_event": {"label": "delay 100ms @ 0s"}}})
        self.assertEqual(only_event["next"], "delay 100ms @ 0s")

        only_next = pm.progress({"next_test": "Offload A/B (#2)", "test": {"state": "running"}})
        self.assertEqual(only_next["next"], "Offload A/B (#2)")

        both = pm.progress({
            "next_test": "All Edge (#1)",
            "test": {"state": "running", "next_event": {"label": "delay 300ms @ 25s"}},
        })
        self.assertEqual(both["next"], "delay 300ms @ 25s \u00b7 next: All Edge (#1)")

    def test_stream_res_hz_and_overdraw_preservation(self):
        self.assertEqual(pm.stream_res_hz({}), "-")
        self.assertEqual(
            pm.stream_res_hz({
                "placement_pattern": "all_cloud",
                "mode": "X",
                "x_video": {"size": [1920, 1080], "fps": 60},
                "y_video": {"size": [960, 540], "fps": 30},
            }),
            "1920x1080 @ 60 Hz",
        )
        self.assertEqual(
            pm.stream_res_hz({
                "placement_pattern": "all_edge",
                "mode": "Y",
                "x_video": {"size": [1920, 1080], "fps": 60},
                "y_video": {"size": [1280, 720], "fps": 60},
            }),
            "1280x720 @ 60 Hz",
        )
        self.assertEqual(
            pm.stream_res_hz({
                "placement_pattern": "client_render",
                "mode": "Z",
                "z_display": {"mode": "auto", "size": [1920, 1080]},
            }),
            "1920x1080",
        )
        built = pm.build_plan(
            {"name": "stress", "placement": "all_cloud"},
            (),
            None,
            {"size": "1920x1080", "fps": 60},
            render_overdraw=32,
            client_overdraw=8,
        )
        self.assertEqual(built.render_overdraw, 32)
        self.assertEqual(built.client_overdraw, 8)
        updated = pm.update_plan(built, {"duration_s": 30})
        self.assertEqual(updated.render_overdraw, 32)
        self.assertEqual(updated.x_video["size"], [1920, 1080])


if __name__ == "__main__":
    unittest.main()


