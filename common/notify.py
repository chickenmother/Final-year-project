"""Stdlib-only Discord webhook notifier for long-running test batches."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
ENV_KEY = "FYP_DISCORD_WEBHOOK"


def load_dotenv(path=None):
    """Parse ``KEY=VALUE`` pairs from ``.env``; returns ``{}`` if absent."""
    target = Path(path) if path is not None else ROOT / ".env"
    if not target.is_file():
        return {}
    out = {}
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        out[key] = value
    return out


def webhook_url(env_path=None):
    """Return the configured Discord webhook URL, or ``""`` if unset."""
    value = (os.environ.get(ENV_KEY) or "").strip()
    if value:
        return value
    return (load_dotenv(env_path).get(ENV_KEY) or "").strip()


def send_discord(content, url=None, timeout=5.0, opener=None):
    """Post one message to Discord; never raises, returns ``(ok, detail)``."""
    target = (webhook_url() if url is None else str(url)).strip()
    if not target:
        return False, "no webhook configured"
    body = json.dumps({"content": str(content)[:1900]}).encode("utf-8")
    req = urllib.request.Request(
        target,
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "FYP-TestRunner/1.0",
        },
        method="POST",
    )
    fn = opener or urllib.request.urlopen
    try:
        with fn(req, timeout=float(timeout)) as resp:
            status = getattr(resp, "status", None)
            if status is None and hasattr(resp, "getcode"):
                status = resp.getcode()
            code = int(status or 200)
            if 200 <= code < 300:
                return True, f"HTTP {code}"
            return False, f"HTTP {code}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


class ProgressNotifier:
    """Send start, periodic between-cell progress, and finish updates."""

    def __init__(self, label, total, interval_s=300.0, url=None,
                 clock=time.monotonic, sender=send_discord):
        self.label = str(label or "matrix")
        self.total = max(0, int(total))
        self.interval_s = max(0.0, float(interval_s))
        self.url = (webhook_url() if url is None else str(url)).strip()
        self.clock = clock
        self.sender = sender
        self._t0 = None
        self._last = None

    @property
    def enabled(self):
        return bool(self.url)

    def _elapsed_min(self):
        if self._t0 is None:
            return 0.0
        return max(0.0, (self.clock() - self._t0) / 60.0)

    def start(self):
        """Send the initial run notification."""
        now = self.clock()
        self._t0 = now
        self._last = now
        if not self.enabled:
            return False, "no webhook configured"
        if self.interval_s > 0:
            cadence = f"progress every {self.interval_s / 60.0:g} min between cells"
        else:
            cadence = "periodic updates off"
        return self.sender(
            f"[START] {self.label} — {self.total} run(s) ({cadence})",
            url=self.url,
        )

    def cell_done(self, done, ok_count, fail_count, plan_name, repeat, note):
        """Emit a progress message between cells once ``interval_s`` elapses."""
        if not self.enabled or self.interval_s <= 0 or done >= self.total:
            return None
        now = self.clock()
        if self._last is not None and (now - self._last) < self.interval_s:
            return None
        self._last = now
        return self.sender(
            f"[PROGRESS] {self.label}: {done}/{self.total} "
            f"({ok_count} ok, {fail_count} failed, {self._elapsed_min():.1f} min) "
            f"— last: {plan_name} #{repeat} ({note})",
            url=self.url,
        )

    def finish(self, ok_count, fail_count, invalid_count=0):
        """Send the completion summary notification."""
        if not self.enabled:
            return False, "no webhook configured"
        tag = "[DONE WITH ISSUES]" if (fail_count or invalid_count) else "[DONE]"
        return self.sender(
            f"{tag} {self.label}: {ok_count}/{self.total} ok, "
            f"{fail_count} failed, {invalid_count} invalid, "
            f"{self._elapsed_min():.1f} min",
            url=self.url,
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message", nargs="+", help="message text to post")
    parser.add_argument("--url", default=None, help="override webhook URL")
    args = parser.parse_args(argv)
    ok, detail = send_discord(" ".join(args.message), url=args.url)
    print(f"({ok}, {detail!r})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
