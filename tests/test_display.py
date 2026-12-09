"""WS5: the client's window policy (auto / fit / fixed) and its config parsing.

The 1080p60 rows were invalid because Z's window was fixed at 720p, so every
frame was software-scaled in Python on the client's main loop — a client-side
cost that has nothing to do with the placement being measured. ``auto`` (the new
default) follows the stream, so no scaling happens at all.
"""
import os
import unittest

from common import config as C
from common.display import is_off_screen, visible_position, window_target
from common.win import compute_window_size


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


class WindowVisibilityTests(unittest.TestCase):
    """WS5 fix: a NOFRAME <-> windowed switch could park the window off-screen.

    The symptom was "I can see it in the taskbar but it is not on screen"; the
    client now checks where the window actually is and centres it when it would
    be unusable. The geometry is pure, so it is testable without a display.
    """

    WORK = (0, 0, 1920, 1040)          # 1920x1080 desktop minus a 40 px taskbar

    def test_centres_a_window_that_fits(self):
        self.assertEqual(visible_position((1280, 720), self.WORK), (320, 160))
        self.assertEqual(visible_position((1920, 1040), self.WORK), (0, 0))

    def test_pins_a_window_larger_than_the_area_instead_of_hiding_it(self):
        # A 1080p window on a 1040 px work area cannot be centred at a positive
        # offset; it must still be pinned to the top-left, never moved off screen.
        self.assertEqual(visible_position((1920, 1080), self.WORK), (0, 0))

    def test_off_screen_detects_the_windows_hidden_parking_spot(self):
        self.assertTrue(is_off_screen((-32000, -32000), (1280, 720), self.WORK))
        self.assertTrue(is_off_screen((2500, 100), (1280, 720), self.WORK))
        self.assertTrue(is_off_screen((100, -700), (1280, 720), self.WORK))

    def test_off_screen_tolerates_a_partly_visible_window(self):
        self.assertFalse(is_off_screen((0, 0), (1280, 720), self.WORK))
        self.assertFalse(is_off_screen((1200, 800), (1280, 720), self.WORK))
        # ... but not one that only overlaps by a few pixels
        self.assertTrue(is_off_screen((1910, 1030), (1280, 720), self.WORK))


class CollapsedWindowSizeTests(unittest.TestCase):
    """Regression: minimized/collapsed 160x28 / 0x0 windows must not invent bogus borders."""

    def test_normal_frame_preserves_window_border(self):
        self.assertEqual(
            compute_window_size((1280, 720), (1280, 720), (1296, 759)),
            (1296, 759),
        )

    def test_collapsed_client_ignores_minimized_titlebar_delta(self):
        # Prior bug: window_size(160, 28) - client_size(0, 0) yielded fake border (160, 28)
        self.assertEqual(
            compute_window_size((1280, 720), (0, 0), (160, 28)),
            (1280, 720),
        )
        self.assertEqual(
            compute_window_size((1280, 720), (12, 12), (160, 32)),
            (1280, 720),
        )

    def test_adjusted_size_from_win32_is_preferred(self):
        self.assertEqual(
            compute_window_size((1280, 720), (0, 0), (160, 28), adjusted_size=(1296, 759)),
            (1296, 759),
        )


if __name__ == "__main__":
    unittest.main()
