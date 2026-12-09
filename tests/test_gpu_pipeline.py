"""Unit and GPU smoke tests for the opt-in Hybrid 2A+2B pipeline."""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import pygame

from Cloud_X import state as cx_state
from Cloud_X import video as cx_video
from common import config as C
from common.video import H264Encoder, NVENC_OPTION_PROFILES
from game import render, render_gpu
from game.entities import Bot, Bullet, Obstacle, Particle
from game.simulation import Game


class GpuShaderParamsTests(unittest.TestCase):
    def test_named_quality_tiers(self) -> None:
        self.assertEqual(
            render_gpu.gpu_shader_params("low", overdraw=1),
            {"tier": "low", "steps": 12, "octaves": 1, "shadows": 0, "max_lights": 8, "vol_steps": 0},
        )
        self.assertEqual(
            render_gpu.gpu_shader_params("medium", overdraw=1),
            {"tier": "medium", "steps": 24, "octaves": 3, "shadows": 0, "max_lights": 12, "vol_steps": 3},
        )
        self.assertEqual(
            render_gpu.gpu_shader_params("high", overdraw=1),
            {"tier": "high", "steps": 36, "octaves": 4, "shadows": 1, "max_lights": 20, "vol_steps": 6},
        )
        self.assertEqual(
            render_gpu.gpu_shader_params("ultra", overdraw=1),
            {"tier": "ultra", "steps": 60, "octaves": 5, "shadows": 1, "max_lights": 24, "vol_steps": 14},
        )
        self.assertEqual(
            render_gpu.gpu_shader_params("stress", overdraw=1),
            {"tier": "stress", "steps": 80, "octaves": 5, "shadows": 1, "max_lights": 28, "vol_steps": 28},
        )

    def test_invalid_or_env_default_quality_and_overdraw_escalation(self) -> None:
        with mock.patch.dict(os.environ, {"FYP_GPU_QUALITY": "low"}):
            self.assertEqual(render_gpu.gpu_shader_params(None, 1)["tier"], "low")
            self.assertEqual(render_gpu.gpu_shader_params(None, 2)["tier"], "medium")
            self.assertEqual(render_gpu.gpu_shader_params(None, 8)["tier"], "high")
            self.assertEqual(render_gpu.gpu_shader_params(None, 16)["tier"], "high")
            self.assertEqual(render_gpu.gpu_shader_params(None, 32)["tier"], "ultra")
            over48 = render_gpu.gpu_shader_params(None, 48)
            self.assertEqual(over48["tier"], "stress")
            over64 = render_gpu.gpu_shader_params(None, 64)
            self.assertEqual(over64["tier"], "stress")
            self.assertGreater(over64["steps"], 80)
            self.assertGreater(over64["vol_steps"], 20)
            self.assertLessEqual(over64["steps"], 128)

        # Invalid/negative inputs clamp gracefully without raising
        self.assertEqual(render_gpu.gpu_shader_params("unknown-tier", -5)["tier"], "medium")
        self.assertEqual(render_gpu.gpu_shader_params("low", "bad-int")["tier"], "low")
        # Explicit higher quality is never downgraded by overdraw=1
        self.assertEqual(render_gpu.gpu_shader_params("ultra", 1)["tier"], "ultra")

    def test_glsl_avoids_reserved_builtin_overloads_and_leading_blanks(self) -> None:
        self.assertTrue(render_gpu._VERT_SRC.startswith("#version 330 core\n"))
        self.assertTrue(render_gpu._FRAG_SRC.startswith("#version 330 core\n"))
        for builtin in ("noise1", "noise2", "noise3", "noise4"):
            self.assertNotIn(f" {builtin}(", render_gpu._FRAG_SRC)


class PackSceneUniformsTests(unittest.TestCase):
    def test_combat_scene_uniforms_and_lengths(self) -> None:
        game = Game("medium", seed=12345)
        for t in range(40):
            keys = {"d", " "} if t % 2 == 0 else {"w"}
            game.step(keys)
        u = render_gpu.pack_scene_uniforms(game, (1920, 1080))

        self.assertEqual(len(u["player"]), 4)
        self.assertTrue(0.0 <= u["player"][0] <= 1.0)
        self.assertTrue(0.0 <= u["player"][1] <= 1.0)
        self.assertGreater(u["player"][2], 0.0)
        self.assertEqual(len(u["rocks"]), render_gpu.MAX_ROCKS)
        self.assertEqual(len(u["bots"]), render_gpu.MAX_BOTS)
        self.assertEqual(len(u["bullets"]), render_gpu.MAX_BULLETS)
        self.assertEqual(len(u["particles"]), render_gpu.MAX_PARTICLES)
        self.assertGreater(u["rock_count"], 0)
        self.assertGreater(u["time_s"], 0.0)

    def test_capping_and_empty_scene(self) -> None:
        game = Game("light", seed=1)
        game.obstacles = [Obstacle(i * 10, i * 5, 32, 32) for i in range(render_gpu.MAX_ROCKS + 10)]
        game.bots = [Bot(i * 10, 100) for i in range(render_gpu.MAX_BOTS + 5)]
        game.bullets = [Bullet(i * 5, 50, 0, -100, "player" if i % 2 == 0 else "bot") for i in range(render_gpu.MAX_BULLETS + 4)]
        game.effects.particles = [Particle(10.0, 20.0, 0.0, 0.0, 0.5, (255, 180, 60), 2.0) for _ in range(render_gpu.MAX_PARTICLES + 7)]

        capped = render_gpu.pack_scene_uniforms(game, (1280, 720))
        self.assertEqual(capped["rock_count"], render_gpu.MAX_ROCKS)
        self.assertEqual(capped["bot_count"], render_gpu.MAX_BOTS)
        self.assertEqual(capped["bullet_count"], render_gpu.MAX_BULLETS)
        self.assertEqual(capped["particle_count"], render_gpu.MAX_PARTICLES)

        # Empty entity lists pad cleanly with zeros
        game.obstacles.clear()
        game.bots.clear()
        game.bullets.clear()
        game.effects.particles.clear()
        empty = render_gpu.pack_scene_uniforms(game, (1280, 720))
        self.assertEqual(empty["rock_count"], 0)
        self.assertEqual(empty["bot_count"], 0)
        self.assertEqual(empty["bullet_count"], 0)
        self.assertEqual(empty["particle_count"], 0)
        self.assertEqual(empty["rocks"][0], (0.0, 0.0, 0.0, 0.0))


class RendererDispatchFallbackTests(unittest.TestCase):
    def tearDown(self) -> None:
        render.set_renderer("cpu")

    def test_default_cpu_mode_and_gpu_fallback(self) -> None:
        self.assertEqual(render.renderer_mode(), "cpu")
        game = Game("light", seed=7)
        surf_cpu = render.render_surface(game, (320, 180))
        self.assertIsInstance(surf_cpu, pygame.Surface)
        self.assertEqual(surf_cpu.get_size(), (320, 180))

        sentinel = pygame.Surface((320, 180))
        render.set_renderer("gpu")
        with mock.patch.object(render_gpu, "render_gpu_surface", return_value=sentinel) as gpu_fn:
            out = render.render_surface(game, (320, 180))
        self.assertIs(out, sentinel)
        gpu_fn.assert_called_once()

        # Exception in GPU renderer locks _GPU_FAILED and only calls GPU once per failure
        render.set_renderer("gpu")
        with mock.patch.object(render_gpu, "render_gpu_surface", side_effect=RuntimeError("no gl")) as fail_fn:
            with mock.patch("builtins.print") as p:
                out1 = render.render_surface(game, (320, 180))
                out2 = render.render_surface(game, (320, 180))
        self.assertEqual(fail_fn.call_count, 1)
        self.assertEqual(p.call_count, 1)
        self.assertEqual(out1.get_size(), (320, 180))
        self.assertEqual(out2.get_size(), (320, 180))
        # Explicit set_renderer("gpu") resets the failure lock
        render.set_renderer("gpu")
        with mock.patch.object(render_gpu, "render_gpu_surface", return_value=sentinel) as retry_fn:
            self.assertIs(render.render_surface(game, (320, 180)), sentinel)
        retry_fn.assert_called_once()


class NvencFallbackProfileTests(unittest.TestCase):
    def test_nvenc_tries_all_profiles_before_libx264(self) -> None:
        seen: list[tuple[str, dict]] = []

        class _FakeCodec:
            def __init__(self, name: str) -> None:
                self._name = name
                self.width = self.height = 0
                self.pix_fmt = None
                self.time_base = self.framerate = None
                self.bit_rate = self.gop_size = self.max_b_frames = 0
                self.options: dict = {}

            def open(self) -> None:
                seen.append((self._name, dict(self.options)))
                if self._name == "h264_nvenc":
                    raise RuntimeError("nvenc rejected profile")

            def encode(self, frame):
                return []

        with mock.patch("common.video.av.CodecContext.create", side_effect=lambda name, mode: _FakeCodec(name)):
            enc = H264Encoder((1280, 720), 60, encoder="h264_nvenc")

        self.assertEqual(enc.name, "libx264")
        nvenc_tried = [opts for cname, opts in seen if cname == "h264_nvenc"]
        self.assertEqual(nvenc_tried, [dict(p) for p in NVENC_OPTION_PROFILES])
        self.assertEqual(seen[-1][0], "libx264")

    def test_nvenc_succeeds_on_secondary_profile(self) -> None:
        seen: list[dict] = []

        class _FakeCodec:
            def __init__(self, name: str) -> None:
                self._name = name
                self.options: dict = {}

            def open(self) -> None:
                seen.append(dict(self.options))
                if len(seen) == 1:
                    raise RuntimeError("tune=ull unsupported on older driver")

            def encode(self, frame):
                return []

        with mock.patch("common.video.av.CodecContext.create", side_effect=lambda name, mode: _FakeCodec(name)):
            enc = H264Encoder((1280, 720), 60, encoder="h264_nvenc")

        self.assertEqual(enc.name, "h264_nvenc")
        self.assertEqual(seen, [dict(NVENC_OPTION_PROFILES[0]), dict(NVENC_OPTION_PROFILES[1])])


class AsyncEncodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ctx = cx_state.ServerContext(
            game=SimpleNamespace(tick=5, render_surface=lambda size, fast=True: "surf"),
            resources=SimpleNamespace(reset=lambda: None),
            machine=SimpleNamespace(reset=lambda: None),
        )
        self.ctx.x_video = cx_state.default_x_video()
        self.ctx.x_video["stream_every"] = 1

    def tearDown(self) -> None:
        cx_video.close_encode_pool(self.ctx)

    def test_emit_frame_sync_vs_async_and_safe_close(self) -> None:
        threads_seen: list[str] = []

        class _Enc:
            name = "h264_nvenc"

            def __init__(self) -> None:
                self.closed = False
                self.forced = 0

            def force_keyframe(self) -> None:
                self.forced += 1

            def encode_surface(self, frame):
                threads_seen.append(threading.current_thread().name)
                return [(b"pkt", True)]

            def close(self) -> None:
                self.closed = True

        async def run_both() -> None:
            enc1 = _Enc()
            self.ctx.x_encoder = enc1
            sess = cx_state.SessionState(z_h264=True, force_key=True)

            with mock.patch.object(C, "ASYNC_ENCODE", False):
                n_sync = await cx_video.emit_frame(self.ctx, sess, seq=1)
            self.assertEqual(n_sync, 3)
            self.assertEqual(threads_seen[-1], threading.current_thread().name)

            sess2 = cx_state.SessionState(z_h264=True, force_key=True)
            with mock.patch.object(C, "ASYNC_ENCODE", True):
                n_async = await cx_video.emit_frame(self.ctx, sess2, seq=2)
            self.assertEqual(n_async, 3)
            self.assertTrue(threads_seen[-1].startswith("x_encode"))
            self.assertEqual(len(sess2.out["queue"]), 1)

            # Replacing encoder while async pool exists closes old encoder on pool cleanly
            res = await cx_video.apply_video(
                self.ctx,
                {"size": [1280, 720], "fps": 60, "bitrate": 4_000_000, "gop": 60},
                encoder_cls=lambda *a, **kw: _Enc(),
            )
            self.assertEqual(res["t"], "video_ok")
            cx_video.close_encode_pool(self.ctx)
            self.assertTrue(enc1.closed)
            self.assertIsNone(self.ctx.encode_pool)

        asyncio.run(run_both())


class WglBackendFallbackTests(unittest.TestCase):
    def tearDown(self) -> None:
        render_gpu.reset_renderer()

    def test_auto_falls_back_to_wgl_when_moderngl_blocked(self) -> None:
        fake_wgl = mock.Mock()
        fake_wgl.info.return_value = {"backend": "wgl", "renderer": "Fake GPU", "vendor": "Fake", "version": "3.3"}
        with mock.patch.dict(os.environ, {"FYP_GL_BACKEND": "auto"}):
            with mock.patch.object(render_gpu, "_GpuRenderer", side_effect=NameError("name 'mgl' is not defined")):
                with mock.patch("game.gl_wgl.WglRenderer", return_value=fake_wgl) as wgl_cls:
                    backend = render_gpu._create_renderer()
        self.assertIs(backend, fake_wgl)
        wgl_cls.assert_called_once()


@unittest.skipUnless(render_gpu.is_available(), "OpenGL 3.3 context unavailable")
class RealGpuSmokeTests(unittest.TestCase):
    def tearDown(self) -> None:
        render.set_renderer("cpu")
        render_gpu.reset_renderer()

    def test_gpu_renders_varying_nonblack_frames_and_right_side_up(self) -> None:
        game = Game("medium", seed=42)
        for _ in range(15):
            game.step({"d", " "})

        s_low = render_gpu.render_gpu_surface(game, (640, 360), overdraw=1, quality="low")
        self.assertIsInstance(s_low, pygame.Surface)
        self.assertEqual(s_low.get_size(), (640, 360))
        samples = {s_low.get_at((x, y))[:3] for x in range(40, 600, 80) for y in range(40, 320, 60)}
        self.assertGreater(len(samples), 8)

        s_ultra = render_gpu.render_gpu_surface(game, (1920, 1080), overdraw=32, quality="ultra")
        self.assertEqual(s_ultra.get_size(), (1920, 1080))

        # Orientation sanity: place player near bottom center vs top center (isolated empty scene)
        empty_game = Game("light", seed=1)
        empty_game.obstacles.clear()
        empty_game.bots.clear()
        empty_game.bullets.clear()
        empty_game.effects.particles.clear()
        w, h = empty_game.workload.width, empty_game.workload.height
        empty_game.player.rect.center = (w // 2, int(h * 0.15))
        surf_top = render_gpu.render_gpu_surface(empty_game, (320, 180), quality="low")
        top_luma = sum(surf_top.get_at((160, int(180 * 0.15)))[:3])

        empty_game.player.rect.center = (w // 2, int(h * 0.85))
        surf_bot = render_gpu.render_gpu_surface(empty_game, (320, 180), quality="low")
        away_top_luma = sum(surf_bot.get_at((160, int(180 * 0.15)))[:3])
        self.assertGreater(top_luma, away_top_luma + 40)

    @unittest.skipUnless(sys.platform == "win32", "WGL backend is Windows-only")
    def test_wgl_backend_renders_and_orientates_cleanly(self) -> None:
        render_gpu.reset_renderer()
        try:
            with mock.patch.dict(os.environ, {"FYP_GL_BACKEND": "wgl"}):
                info = render_gpu.renderer_info()
                self.assertEqual(info.get("backend"), "wgl")
                game = Game("medium", seed=42)
                for _ in range(15):
                    game.step({"d", " "})
                surf = render_gpu.render_gpu_surface(game, (640, 360), overdraw=1, quality="low")
                self.assertEqual(surf.get_size(), (640, 360))
                samples = {surf.get_at((x, y))[:3] for x in range(40, 600, 80) for y in range(40, 320, 60)}
                self.assertGreater(len(samples), 8)
        finally:
            render_gpu.reset_renderer()


if __name__ == "__main__":
    unittest.main()
