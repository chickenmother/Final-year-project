"""Tests for common/build.py - the identity a report is trusted against.

The point of the module is that a run's report can be traced to the code that
produced it, so the tests pin: a clean tree gives the bare hash, a tree with
modified tracked files is marked ``+dirty`` (otherwise a run claims a commit that
does not contain its behaviour), untracked files do not count, and a missing or
failing git degrades to ``unknown`` instead of raising.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.build as build       # noqa: E402


class _Done:
    def __init__(self, code, out=""):
        self.returncode, self.stdout = code, out


class BuildIdentityTests(unittest.TestCase):
    def setUp(self):
        self._run = build.subprocess.run
        build.commit.cache_clear()

    def tearDown(self):
        build.subprocess.run = self._run
        build.commit.cache_clear()

    def _fake(self, responses):
        """Answer the two git calls (rev-parse, status) from ``responses``."""
        seen = []

        def run(cmd, **kwargs):
            seen.append(cmd)
            return responses[min(len(seen) - 1, len(responses) - 1)]

        build.subprocess.run = run
        return seen

    def test_clean_tree_is_just_the_hash(self):
        self._fake([_Done(0, "abc1234\n"), _Done(0, "")])
        self.assertEqual(build.commit(), "abc1234")

    def test_modified_tracked_files_are_flagged(self):
        self._fake([_Done(0, "abc1234\n"), _Done(0, " M common/machine.py\n")])
        self.assertEqual(build.commit(), "abc1234+dirty")

    def test_untracked_files_are_asked_about_and_do_not_count(self):
        calls = self._fake([_Done(0, "abc1234\n"), _Done(0, "")])
        self.assertEqual(build.commit(), "abc1234")
        self.assertIn("--untracked-files=no", calls[1])

    def test_no_git_reports_unknown(self):
        self._fake([_Done(128, "")])
        self.assertEqual(build.commit(), "unknown")

    def test_a_failing_status_keeps_the_hash(self):
        # Losing the dirty check must not lose the identity as well.
        self._fake([_Done(0, "abc1234\n"), _Done(1, "")])
        self.assertEqual(build.commit(), "abc1234")


if __name__ == "__main__":
    unittest.main()
