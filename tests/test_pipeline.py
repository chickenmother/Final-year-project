"""Tests for the WS3.5 stage-chain executor model (``common/pipeline.py``)."""
import itertools
import json
import unittest

from common import pipeline
from common.pipeline import (
    PIXELS,
    STATE,
    Chain,
    ChannelStats,
    PipelineError,
    merge_channels,
    pixel_format,
    plan_tick,
)

STAGES = ("A", "B", "C", "D", "E")


def table(spec):
    """``table("XXYYY")`` -> A-E tiers (L stays on X, as the rules demand)."""
    return dict(zip(STAGES, spec), L="X")


class ClientRenderChannelTests(unittest.TestCase):
    """WS5: the state channel Y->Z and the report's "no encoder" shape."""

    def test_state_message_round_trip(self):
        snapshot = {"tick": 41, "score": 3, "workload": "medium"}
        raw = pipeline.client_state_message(41, 900, (1280, 720), snapshot)
        message = json.loads(raw)
        self.assertEqual(message["t"], "state")
        self.assertEqual(message["size"], [1280, 720])
        tick, seq, size, back = pipeline.parse_client_state(message)
        self.assertEqual((tick, seq, size), (41, 900, (1280, 720)))
        self.assertEqual(back, snapshot)
        self.assertLess(len(raw), 400, "state must stay far below a frame")

    def test_parse_rejects_a_message_without_a_snapshot(self):
        with self.assertRaises(PipelineError):
            pipeline.parse_client_state({"tick": 1, "seq": 1, "size": [1, 1]})
        with self.assertRaises(PipelineError):
            pipeline.parse_client_state({"tick": "x", "seq": 1, "size": [1, 1],
                                         "s": {}})

    def test_y_runs_abc_then_forwards_the_state_to_z(self):
        # WS5: Y's slice of client_render is exactly A,B,C; D (and E) are Z's,
        # and what crosses is the state, never pixels.
        chain = Chain(table("YYYZZ"))
        step = plan_tick(chain, "Y")
        self.assertEqual(step["run"], ["A", "B", "C"])
        self.assertEqual(step["forward"], "D")
        self.assertEqual(step["kind"], STATE)
        self.assertEqual(chain.local_run("D", "Z"), (["D", "E"], None))
        self.assertEqual(chain.local_run("D", "Y"), ([], "D"))

    def test_report_fields_drop_the_encoder_keys(self):
        chain = Chain(table("YYYZZ"))          # A,B,C on Y; D,E on Z
        fields = pipeline.report_fields({}, {}, chain=chain,
                                        pixels_fmt="jpeg85", encode_fps=60.0)
        self.assertTrue(fields["encode_skipped"])
        self.assertIsNone(fields["pixels_format"])
        self.assertIsNone(fields["encode_fps"])
        self.assertEqual(fields["stream_tier"], "Z")
        self.assertEqual(fields["render_tier"], "Z")
        self.assertEqual(fields["crossings"], 1)
        # A normal chain keeps the old shape.
        plain = pipeline.report_fields({}, {}, chain=Chain(table("YYYYY")),
                                       pixels_fmt="jpeg85", encode_fps=60.0)
        self.assertFalse(plain["encode_skipped"])
        self.assertEqual(plain["pixels_format"], "jpeg85")
        self.assertEqual(plain["encode_fps"], 60.0)


class ChainTests(unittest.TestCase):
    def test_presets_route_like_their_names(self):
        cloud = Chain(table("XXXXX"))
        self.assertEqual(cloud.stages_of("X"), list(STAGES))
        self.assertEqual(cloud.stages_of("Y"), [])
        self.assertEqual(cloud.stream_tier, "X")
        self.assertFalse(cloud.pixel_channel)
        self.assertEqual(cloud.first()["tier"], "X")

        offload = Chain(table("YYXXX"))
        self.assertEqual(offload.local_run("A", "Y"), (["A", "B"], "C"))
        self.assertEqual(offload.local_run("C", "X"), (["C", "D", "E"], None))
        self.assertEqual(offload.route("B")["kind"], STATE)
        self.assertTrue(offload.route("B")["crossing"])
        self.assertFalse(offload.route("C")["crossing"])

        edge = Chain(table("YYYYY"))
        self.assertEqual(edge.stream_tier, "Y")
        self.assertEqual(edge.local_run("A", "X"), ([], "A"))

    def test_render_encode_split_routes_pixels(self):
        chain = Chain(table("XXXXY"))
        self.assertTrue(chain.pixel_channel)
        self.assertEqual(chain.route("D")["kind"], PIXELS)
        self.assertEqual(chain.local_run("A", "X"), (["A", "B", "C", "D"], "E"))
        self.assertEqual(chain.local_run("E", "Y"), (["E"], None))

    def test_split_ab_routes_state_twice(self):
        chain = Chain(table("XYXXX"))     # A on X, B on Y, C back on X
        self.assertEqual(chain.route("A")["kind"], STATE)
        self.assertEqual(chain.route("B")["next"], "C")
        self.assertEqual(chain.route("B")["kind"], STATE)
        self.assertEqual(len(chain.crossings), 2)
        self.assertEqual(chain.local_run("A", "X"), (["A"], "B"))
        self.assertEqual(chain.local_run("B", "Y"), (["B"], "C"))

    def test_plan_tick_is_a_dry_run(self):
        cloud = Chain(table("XXXXX"))
        self.assertEqual(plan_tick(cloud, "Y"),
                         {"run": [], "forward": "A", "kind": STATE})
        self.assertEqual(plan_tick(cloud, "x")["run"], list(STAGES))
        self.assertIsNone(plan_tick(cloud, "X")["forward"])
        edge = Chain(table("YYYYY"))
        self.assertEqual(plan_tick(edge, "Y")["run"], list(STAGES))
        self.assertEqual(plan_tick(edge, "X")["forward"], "A")
        split = Chain(table("XXXXY"))
        plan = plan_tick(split, "X")
        self.assertEqual(plan["forward"], "E")
        self.assertEqual(plan["kind"], PIXELS)

    def test_unknown_stage_is_rejected(self):
        with self.assertRaises(PipelineError):
            Chain(table("XXXXX")).route("Z")

    def test_every_assignment_is_executable(self):
        """All 32 A-E tables: each stage runs once, forwards == crossings."""
        for spec in itertools.product("XY", repeat=5):
            spec = "".join(spec)
            chain = Chain(table(spec))
            order, tier = [], "Y"            # a tick starts wherever A runs
            tier = chain.owner("A")
            stage, forwards = "A", 0
            while stage is not None:
                run, stage = chain.local_run(stage, tier)
                self.assertTrue(run, f"{spec} stuck on {stage}")
                order.extend(run)
                if stage is not None:
                    forwards += 1
                    tier = chain.owner(stage)
            self.assertEqual(order, list(STAGES), spec)
            self.assertEqual(forwards, len(chain.crossings), spec)
            self.assertTrue(set(chain.tasks.values()) <= {"X", "Y"})


class WireFormatTests(unittest.TestCase):
    """The custom chain's messages must survive a JSON/binary round trip."""

    def test_stage_message_without_state(self):
        msg = pipeline.stage_message("a", 41, 900, "d ")
        data = json.loads(msg)
        self.assertEqual(data["t"], "stage")
        self.assertEqual(data["stage"], "A")
        self.assertNotIn("s", data)
        self.assertEqual(pipeline.parse_stage(data),
                         ("A", 41, 900, "d ", None))

    def test_stage_message_with_state(self):
        snap = {"tick": 41, "score": 3}
        data = json.loads(pipeline.stage_message("C", 41, 900, "", snap))
        self.assertEqual(data["s"], snap)
        self.assertEqual(pipeline.parse_stage(data), ("C", 41, 900, "", snap))
        with self.assertRaises(pipeline.PipelineError):
            pipeline.parse_stage({"stage": "Q", "tick": 1, "seq": 1})
        with self.assertRaises(pipeline.PipelineError):
            pipeline.parse_stage({"stage": "A", "tick": "x", "seq": 1})

    def test_final_and_stride_messages(self):
        data = json.loads(pipeline.final_message(7, 3, {"tick": 7}))
        self.assertEqual((data["t"], data["tick"], data["s"]),
                         ("final", 7, {"tick": 7}))
        stride = json.loads(pipeline.stride_message("x", 0))
        self.assertEqual(stride, {"t": "stride", "src": "x", "n": 0})

    def test_pixels_round_trip(self):
        payload = b"\xff\xd8jpegdata"
        snap = {"tick": 12, "hp": 10}
        msg = pipeline.pixels_message(12, 4, "jpeg85", (1280, 720), snap, payload)
        self.assertEqual(msg[:1], b"p")
        tick, seq, fmt, size, state, data = pipeline.parse_pixels(msg)
        self.assertEqual((tick, seq, fmt, size), (12, 4, "jpeg85", (1280, 720)))
        self.assertEqual(state, snap)
        self.assertEqual(data, payload)

    def test_pixels_rejects_other_or_truncated_messages(self):
        self.assertIsNone(pipeline.parse_pixels(b"x" + b"\x00" * 20))
        self.assertIsNone(pipeline.parse_pixels("not bytes"))
        self.assertIsNone(pipeline.parse_pixels(b"p" + b"\x00" * 4))
        msg = pipeline.pixels_message(1, 1, "raw", (2, 2), None, b"\x00" * 4)
        self.assertIsNone(pipeline.parse_pixels(msg[:-8]))

    def test_bytes_per_tick(self):
        self.assertEqual(pipeline.bytes_per_tick("state", 9000, 60), 527.3)
        self.assertEqual(pipeline.bytes_per_tick("state", 9000, 0), 0.0)


class FlowGateTests(unittest.TestCase):
    """One chain tick in flight: no rollback, but a dead peer must not freeze."""

    def test_one_permit_at_a_time(self):
        gate = pipeline.FlowGate(timeout=1.0)
        self.assertEqual(gate.begin(10, 100.0), pipeline.FlowGate.START)
        self.assertTrue(gate.busy)
        self.assertEqual(gate.begin(11, 100.1), pipeline.FlowGate.SKIP)
        self.assertEqual(gate.tick, 10)          # the held tick, not the new one
        gate.done()
        self.assertFalse(gate.busy)
        self.assertEqual(gate.begin(11, 100.2), pipeline.FlowGate.START)

    def test_timeout_releases_the_permit(self):
        gate = pipeline.FlowGate(timeout=0.5)
        gate.begin(1, 0.0)
        self.assertEqual(gate.begin(2, 0.4), pipeline.FlowGate.SKIP)
        self.assertEqual(gate.begin(2, 0.6), pipeline.FlowGate.TIMEOUT)
        self.assertEqual(gate.timeouts, 1)
        self.assertFalse(gate.busy)
        self.assertEqual(gate.begin(2, 0.7), pipeline.FlowGate.START)

    def test_reset_clears_the_permit_and_the_counter(self):
        gate = pipeline.FlowGate(timeout=0.1)
        gate.begin(1, 0.0)
        gate.begin(2, 1.0)                       # expires
        gate.reset()
        self.assertFalse(gate.busy)
        self.assertEqual(gate.timeouts, 0)

    def test_timeout_tracks_the_round_trip(self):
        self.assertEqual(pipeline.chain_timeout(0), 0.5)
        self.assertEqual(pipeline.chain_timeout(50), 0.5)
        self.assertEqual(pipeline.chain_timeout(200), 0.8)
        self.assertEqual(pipeline.chain_timeout(500), 2.0)

    def test_tick_stats_counts_rollbacks(self):
        clean = [{"t": 0, "tick": 10}, {"t": 1, "tick": 20},
                 {"t": 2, "tick": 30}]
        self.assertEqual(pipeline.tick_stats(clean), (10.0, 0))
        rolled = [{"t": 0, "tick": 10}, {"t": 1, "tick": 25},
                  {"t": 2, "tick": 20}, {"t": 3, "tick": 30}]
        rate, backwards = pipeline.tick_stats(rolled)
        self.assertEqual(backwards, 1)
        # Forward steps only: 15 ticks then 10 more over 3 s. The net advance would
        # be 6.67, and a bigger rollback made it negative in the wild (-60.4/s on an
        # Offload-C 1080p60 cell), which is not a rate of anything.
        self.assertEqual(rate, 8.33)

    def test_tick_stats_ignores_junk_and_short_runs(self):
        self.assertEqual(pipeline.tick_stats([]), (None, 0))
        self.assertEqual(pipeline.tick_stats([{"t": 0, "tick": 1}]), (None, 0))
        self.assertEqual(pipeline.tick_stats([None, {"t": 0}, {"tick": 3}]),
                         (None, 0))


class ReportFieldsTests(unittest.TestCase):
    """Every report has the WS3.5 keys, preset runs included (compare tooling)."""

    def test_preset_run_records_zero_crossings(self):
        fields = pipeline.report_fields({}, {})
        self.assertEqual(fields["crossings"], 0)
        self.assertEqual(fields["stalls"], 0)
        self.assertIsNone(fields["stream_tier"])
        self.assertIsNone(fields["pixels_format"])
        self.assertIsNone(fields["encode_fps"])
        self.assertEqual(fields["chain"], {})
        self.assertEqual(fields["channels"], {})
        self.assertEqual(fields["channels_x"], {})

    def test_chain_run_reports_crossings_and_channels(self):
        chain = Chain(table("XXYYY"))
        channels = {"stalls": 2, "encode_frames": 120,
                    "stage_p50": {"D": 1.2}, "pixel_fmt": "jpeg80"}
        x_channels = {"stalls": 1, "stage_p50": {"A": 0.4}}
        fields = pipeline.report_fields(channels, x_channels, chain,
                                       "jpeg80", 59.5)
        self.assertEqual(fields["crossings"], 1)
        self.assertEqual(fields["stream_tier"], "Y")
        self.assertEqual(fields["pixels_format"], "jpeg80")
        self.assertEqual(fields["stalls"], 3)
        self.assertEqual(fields["encode_fps"], 59.5)
        self.assertEqual(fields["chain"], chain.pattern)
        self.assertEqual(fields["stage_p50"], {"D": 1.2})
        self.assertEqual(fields["stage_p50_x"], {"A": 0.4})

    def test_chain_without_counters_still_has_a_shape(self):
        fields = pipeline.report_fields(None, None, Chain(table("YYYYY")))
        self.assertEqual(fields["crossings"], 0)
        self.assertEqual(fields["stream_tier"], "Y")
        self.assertIsNone(fields["pixels_format"])
        # flow-control keys exist on every report; a preset reports zeros
        self.assertIsNone(fields["ticks_per_s"])
        self.assertEqual(fields["tick_backwards"], 0)
        self.assertEqual(fields["chain_timeouts"], 0)

    def test_chain_run_records_flow_control(self):
        fields = pipeline.report_fields({}, {}, Chain(table("XXXXX")),
                                       ticks_per_s=16.5, tick_backwards=0,
                                       chain_timeouts=2)
        self.assertEqual(fields["ticks_per_s"], 16.5)
        self.assertEqual(fields["tick_backwards"], 0)
        self.assertEqual(fields["chain_timeouts"], 2)


class BuildGuardTests(unittest.TestCase):
    """A stale Cloud X must not look like a working chain (WAN safety net)."""

    def test_confirmed_chain_has_no_warning(self):
        chain = Chain(table("XXYYY"))
        self.assertEqual(pipeline.chain_warning(
            chain, {"t": "placement_ok", "custom": True, "x": "ws3.5"}), "")

    def test_preset_run_has_no_warning(self):
        # A preset reply carries no "custom"; that is correct when there is
        # no chain to confirm.
        self.assertEqual(pipeline.chain_warning(
            None, {"t": "placement_ok", "x": "ws3.5"}), "")

    def test_old_x_warns_with_its_build(self):
        chain = Chain(table("XXYYY"))
        message = pipeline.chain_warning(
            chain, {"t": "placement_ok", "tasks": {"C": "X", "D": "X"}})
        self.assertIn("unknown build", message)
        self.assertIn("did not confirm chain support", message)
        named = pipeline.chain_warning(chain, {"x": "ws3.4"})
        self.assertIn("ws3.4", named)


class ChannelStatsTests(unittest.TestCase):
    def test_counters_and_snapshot(self):
        stats = ChannelStats()
        stats.crossing(STATE, 1000)
        stats.crossing(STATE, 500)
        stats.crossing(PIXELS, 90_000)
        stats.stage("A", 2.0)
        stats.stage("A", 4.0)
        stats.encoded(3.0)
        stats.stall(12)
        stats.stall(13)
        snap = stats.snapshot()
        self.assertEqual(snap["state_msgs"], 2)
        self.assertEqual(snap["state_bytes"], 1500)
        self.assertEqual(snap["pixel_msgs"], 1)
        self.assertEqual(snap["pixel_bytes"], 90_000)
        self.assertEqual(snap["stalls"], 2)
        self.assertEqual(snap["stall_ticks"], [12, 13])
        self.assertEqual(snap["encode_frames"], 1)
        self.assertEqual(snap["stage_p50"]["A"], 3.0)
        self.assertIsNone(snap["stage_p50"]["E"])

    def test_merge_adds_both_sides(self):
        a, b = ChannelStats(), ChannelStats()
        a.crossing(STATE, 10)
        b.crossing(PIXELS, 20)
        b.encoded()
        b.stall(7)
        b.mirror(99)
        merged = merge_channels(a, b)
        self.assertIs(merged, a)
        self.assertEqual(merged.state_msgs, 1)
        self.assertEqual(merged.pixel_msgs, 1)
        self.assertEqual(merged.encode_frames, 1)
        self.assertEqual(merged.mirror_bytes, 99)
        self.assertEqual(merged.stall_ticks, [7])

    def test_pixel_format_labels(self):
        self.assertEqual(pixel_format(), "jpeg")
        self.assertEqual(pixel_format(quality=85), "jpeg85")
        self.assertEqual(pixel_format(raw=True, quality=85), "raw")


class ResyncTests(unittest.TestCase):
    """WS6: a resolution change must make the client resynchronise.

    Measured on the rig: after a 1080p60 cell, a 720p60 cell presented **0 fps** while
    the server believed it was streaming - twice, on two different Y restarts. The
    client only reset its decoder when the *source tag* changed, not when the frame
    size did.
    """

    class Frame:
        def __init__(self, w, h):
            self.width, self.height = w, h

    def test_a_new_size_needs_a_resync(self):
        from common.video import needs_resync
        self.assertTrue(needs_resync((1920, 1080), self.Frame(1280, 720)))
        self.assertTrue(needs_resync((1280, 720), self.Frame(1920, 1080)))

    def test_the_same_size_does_not(self):
        from common.video import needs_resync
        self.assertFalse(needs_resync((1920, 1080), self.Frame(1920, 1080)))

    def test_the_first_frame_after_a_reset_does_not(self):
        from common.video import needs_resync
        self.assertFalse(needs_resync(None, self.Frame(1920, 1080)))
        self.assertFalse(needs_resync((1920, 1080), None))


if __name__ == "__main__":
    unittest.main()
