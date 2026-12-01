"""WS5: the client's window policy (auto / fit / fixed) and its config parsing.

The 1080p60 rows were invalid because Z's window was fixed at 720p, so every
frame was software-scaled in Python on the client's main loop — a client-side
cost that has nothing to do with the placement being measured. ``auto`` (the new
default) follows the stream, so no scaling happens at all.
"""
import os
import unittest

from common import config as C
from common.display import window_target


class WindowTargetTests(unittest.TestCase):
    def test_auto_follows_the_stream_at_any_size(self):
        self.assertEqual(window_target("auto", (1920, 1080)), (1920, 1080))
        self.assertEqual(window_target("auto", (1280, 720)), (1280, 720))
        self.assertEqual(window_target("auto", (960, 540)), (960, 540))

    def test_auto_ignores_the_desktop_so_it_never_scales(self):
        # 1:1 is the measurement; "fit" is the clamped variant for small screens
        self.assertEqual(
            window_target("auto", (1920, 1080), desktop=(1366, 768)),
            (1920, 1080))

    def test_fit_clamps_a_large_stream_to_the_desktop(self):
        self.assertEqual(
            window_target("fit", (1920, 1080), desktop=(1366, 768)),
            (1364, 768))

    def test_fit_leaves_a_stream_that_fits_alone(self):
        self.assertEqual(
            window_target("fit", (1280, 720), desktop=(1920, 1080)),
            (1280, 720))
        self.assertEqual(
            window_target("fit", (960, 540), desktop=(1366, 768)), (960, 540))

    def test_fit_without_a_known_desktop_falls_back_to_the_stream(self):
        self.assertEqual(window_target("fit", (1920, 1080)), (1920, 1080))

    def test_fixed_keeps_its_own_size(self):
        self.assertEqual(
            window_target("fixed", (1920, 1080), fixed=(1280, 720)),
            (1280, 720))
        self.assertEqual(
            window_target("fixed", (640, 360), fixed=(960, 540)), (960, 540))


class WindowConfigTests(unittest.TestCase):
    def parse(self, raw):
        old = os.environ.get("FYP_WIN_SIZE")
        if raw is None:
            os.environ.pop("FYP_WIN_SIZE", None)
        else:
            os.environ["FYP_WIN_SIZE"] = raw
        try:
            return C._window("FYP_WIN_SIZE")
        finally:
            if old is None:
                os.environ.pop("FYP_WIN_SIZE", None)
            else:
                os.environ["FYP_WIN_SIZE"] = old

    def test_default_is_auto(self):
        self.assertEqual(self.parse(None), ("auto", (1280, 720)))

    def test_fit_and_auto_are_modes(self):
        self.assertEqual(self.parse("fit")[0], "fit")
        self.assertEqual(self.parse(" AUTO ")[0], "auto")

    def test_a_size_means_a_fixed_window(self):
        self.assertEqual(self.parse("1280x720"), ("fixed", (1280, 720)))
        self.assertEqual(self.parse("1920X1080"), ("fixed", (1920, 1080)))

    def test_garbage_falls_back_to_auto(self):
        self.assertEqual(self.parse("garbage")[0], "auto")
        self.assertEqual(self.parse("1920")[0], "auto")


if __name__ == "__main__":
    unittest.main()
