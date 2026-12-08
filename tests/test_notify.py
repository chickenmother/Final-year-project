"""Tests for common.notify (Discord webhook loader, sender, and progress)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import notify  # noqa: E402


class _FakeResponse:
    def __init__(self, status=204):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class DotenvTests(unittest.TestCase):
    def test_load_dotenv_parses_comments_and_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "# comment\n"
                "\n"
                "FYP_DISCORD_WEBHOOK=\"https://example.invalid/hook\"\n"
                "OTHER='plain'\n"
                "BAD_LINE_NO_EQUALS\n",
                encoding="utf-8",
            )
            parsed = notify.load_dotenv(env_file)
            self.assertEqual(parsed, {
                "FYP_DISCORD_WEBHOOK": "https://example.invalid/hook",
                "OTHER": "plain",
            })

    def test_load_dotenv_missing_file_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(notify.load_dotenv(Path(tmp) / "missing.env"), {})

    def test_webhook_url_prefers_environ_over_dotenv(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "FYP_DISCORD_WEBHOOK=https://example.invalid/from_file\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(notify.webhook_url(env_file),
                                 "https://example.invalid/from_file")
                self.assertEqual(notify.webhook_url(Path(tmp) / "none.env"), "")
            with mock.patch.dict(os.environ, {
                "FYP_DISCORD_WEBHOOK": "https://example.invalid/from_env",
            }, clear=True):
                self.assertEqual(notify.webhook_url(env_file),
                                 "https://example.invalid/from_env")


class SendDiscordTests(unittest.TestCase):
    def test_empty_url_returns_false(self):
        ok, detail = notify.send_discord("hello", url="")
        self.assertFalse(ok)
        self.assertIn("no webhook", detail)

    def test_posts_json_headers_and_truncates(self):
        seen = []

        def fake_opener(req, timeout=0):
            seen.append((req, timeout))
            return _FakeResponse(204)

        long_msg = "x" * 2500
        ok, detail = notify.send_discord(
            long_msg, url="https://example.invalid/hook",
            timeout=3.5, opener=fake_opener,
        )
        self.assertTrue(ok)
        self.assertEqual(detail, "HTTP 204")
        self.assertEqual(len(seen), 1)
        req, timeout = seen[0]
        self.assertEqual(timeout, 3.5)
        self.assertEqual(req.get_method(), "POST")
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(headers["content-type"], "application/json")
        self.assertTrue(headers["user-agent"])
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(len(payload["content"]), 1900)

    def test_network_error_is_swallowed(self):
        def failing_opener(_req, timeout=0):
            raise OSError("boom")

        ok, detail = notify.send_discord(
            "hi", url="https://example.invalid/hook", opener=failing_opener,
        )
        self.assertFalse(ok)
        self.assertIn("OSError", detail)


class ProgressNotifierTests(unittest.TestCase):
    def test_start_periodic_and_finish_cadence(self):
        t = [100.0]
        sent = []

        def fake_sender(msg, url=None):
            sent.append((t[0], msg, url))
            return True, "HTTP 204"

        pn = notify.ProgressNotifier(
            "tier0", total=3, interval_s=300.0,
            url="https://example.invalid/hook",
            clock=lambda: t[0], sender=fake_sender,
        )
        self.assertTrue(pn.enabled)
        pn.start()
        self.assertEqual(len(sent), 1)
        self.assertIn("[START]", sent[0][1])

        # Before interval_s elapses -> silent
        t[0] = 250.0
        self.assertIsNone(pn.cell_done(1, 1, 0, "p1", 1, "report 1"))
        self.assertEqual(len(sent), 1)

        # At/after interval_s and before last cell -> progress sent
        t[0] = 405.0
        pn.cell_done(2, 2, 0, "p2", 1, "report 2")
        self.assertEqual(len(sent), 2)
        self.assertIn("[PROGRESS] tier0: 2/3", sent[1][1])

        # Final cell (done == total) does not duplicate finish()
        t[0] = 800.0
        self.assertIsNone(pn.cell_done(3, 3, 0, "p3", 1, "report 3"))
        self.assertEqual(len(sent), 2)

        pn.finish(3, 0, 0)
        self.assertEqual(len(sent), 3)
        self.assertIn("[DONE] tier0: 3/3 ok", sent[2][1])

    def test_disabled_notifier_sends_nothing(self):
        sent = []
        pn = notify.ProgressNotifier(
            "tier0", total=2, url="",
            sender=lambda msg, url=None: sent.append(msg),
        )
        self.assertFalse(pn.enabled)
        pn.start()
        pn.cell_done(1, 1, 0, "p1", 1, "ok")
        pn.finish(2, 0, 0)
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
