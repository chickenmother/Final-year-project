"""Tests for the shared network helpers (``common/net.py``).

The X<->Y RTT probe is a two-sided contract: Y sends ``{"t": "ping", "ts": ...}``
and only reacts to ``{"t": "pong", "ts": ...}``.  Before this test existed X
answered a message nobody sent, so every report recorded ``rtt 0.0`` and the
RTT-based tier switch could never fire.
"""
import unittest

from common import net


class PingReplyTests(unittest.TestCase):
    def test_ping_is_echoed_with_its_stamp(self):
        self.assertEqual(net.ping_reply({"t": "ping", "ts": 123.5}),
                         {"t": "pong", "ts": 123.5})

    def test_missing_stamp_is_tolerated(self):
        self.assertEqual(net.ping_reply({"t": "ping"}),
                         {"t": "pong", "ts": None})

    def test_other_messages_are_not_answered(self):
        for message in ({"t": "snap"}, {"t": "caps", "h264": True},
                        {"t": "placement", "tasks": {}}, {"t": "pong"},
                        {}, None, "ping", 42, ["ping"]):
            self.assertIsNone(net.ping_reply(message), repr(message))

    def test_contract_matches_the_y_side(self):
        """What Y sends, Y must be able to recognise when it comes back."""
        request = {"t": "ping", "ts": 10.0}
        reply = net.ping_reply(request)
        self.assertEqual(reply["t"], "pong")        # y_gateway.on_x_msg
        self.assertEqual(reply["ts"], request["ts"])  # (time.monotonic() - ts)


if __name__ == "__main__":
    unittest.main()
