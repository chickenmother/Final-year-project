"""Stdlib-only Discord webhook notifier for implementations and test batches."""
from __future__ import annotations

import argparse
import inspect
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
ENV_KEY = "FYP_DISCORD_WEBHOOK"

EVENT_META = {
    "impl-start": ("🚀", "IMPL START", None),
    "impl-done": ("✅", "IMPL DONE", 0x2ECC71),
    "impl-fail": ("🚨", "IMPL FAIL", 0xE74C3C),
    "matrix-start": ("🚀", "START", None),
    "matrix-progress": ("📊", "PROGRESS", None),
    "matrix-fail": ("⚠️", "MATRIX FAIL", 0xE74C3C),
    "matrix-done": ("🏁", "DONE", 0x2ECC71),
    "matrix-done-issues": ("⚠️", "DONE WITH ISSUES", 0xF1C40F),
    "error": ("🚨", "ERROR", 0xE74C3C),
}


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


def build_event(kind, scope, summary, *, issue="", tests="", commit="", detail=""):
    """Build Option C payload ``(content_headline, embeds_or_none)`` for ``kind``."""
    if kind not in EVENT_META:
        raise ValueError(f"unknown notification kind: {kind!r}")
    icon, tag, color = EVENT_META[kind]
    issue_txt = str(issue or "").strip().lstrip("#")
    scope_txt = str(scope or "fyp").strip() or "fyp"
    scope_label = f"{scope_txt} (#{issue_txt})" if issue_txt else scope_txt

    parts = [f"{icon} [{tag}] {scope_label} — {str(summary or '').strip()}"]
    tests_txt = str(tests or "").strip()
    commit_txt = str(commit or "").strip()
    detail_txt = str(detail or "").strip()
    if tests_txt:
        parts.append(f"tests: {tests_txt}")
    if commit_txt:
        parts.append(f"commit: {commit_txt}")
    content = " | ".join(parts)[:1900]

    if color is None:
        return content, None

    fields = []
    if tests_txt:
        fields.append({"name": "Tests", "value": tests_txt[:1000], "inline": True})
    if commit_txt:
        fields.append({"name": "Commit", "value": commit_txt[:1000], "inline": True})
    if detail_txt:
        fields.append({"name": "Detail", "value": detail_txt[:1000], "inline": False})
    embed = {
        "title": f"{icon} [{tag}] {scope_label}"[:256],
        "description": str(summary or "").strip()[:1000],
        "color": color,
    }
    if fields:
        embed["fields"] = fields
    return content, [embed]


def send_discord(content, url=None, timeout=5.0, opener=None, embeds=None):
    """Post one message (plus optional embeds) to Discord; returns ``(ok, detail)``."""
    target = (webhook_url() if url is None else str(url)).strip()
    if not target:
        return False, "no webhook configured"
    body_obj = {"content": str(content)[:1900]}
    if embeds:
        body_obj["embeds"] = list(embeds)
    body = json.dumps(body_obj).encode("utf-8")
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


def send_event(kind, scope, summary, *, issue="", tests="", commit="",
               detail="", url=None, timeout=5.0, opener=None):
    """Format an Option C event and send it to Discord."""
    content, embeds = build_event(
        kind, scope, summary,
        issue=issue, tests=tests, commit=commit, detail=detail,
    )
    return send_discord(
        content, url=url, timeout=timeout, opener=opener, embeds=embeds,
    )


def _accepts_embeds(sender):
    if sender is send_discord:
        return True
    try:
        sig = inspect.signature(sender)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD or param.name == "embeds":
            return True
    return False


class ProgressNotifier:
    """Send start, periodic progress, instant fail alerts, and finish updates."""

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
        self._last_fail_count = 0

    @property
    def enabled(self):
        return bool(self.url)

    def _elapsed_min(self):
        if self._t0 is None:
            return 0.0
        return max(0.0, (self.clock() - self._t0) / 60.0)

    def _emit(self, content, embeds=None):
        if embeds and _accepts_embeds(self.sender):
            return self.sender(content, url=self.url, embeds=embeds)
        return self.sender(content, url=self.url)

    def start(self):
        """Send the initial run notification."""
        now = self.clock()
        self._t0 = now
        self._last = now
        self._last_fail_count = 0
        if not self.enabled:
            return False, "no webhook configured"
        if self.interval_s > 0:
            cadence = f"progress every {self.interval_s / 60.0:g} min between cells"
        else:
            cadence = "periodic updates off"
        return self._emit(
            f"🚀 [START] {self.label} — {self.total} run(s) ({cadence})"
        )

    def cell_done(self, done, ok_count, fail_count, plan_name, repeat, note):
        """Alert immediately on failure, or emit periodic progress between cells."""
        if not self.enabled:
            return None
        failed_now = (str(note) == "FAILED") or (int(fail_count) > self._last_fail_count)
        self._last_fail_count = max(self._last_fail_count, int(fail_count))
        if failed_now:
            content, embeds = build_event(
                "matrix-fail",
                self.label,
                f"cell {done}/{self.total} failed: {plan_name} #{repeat}",
                detail=f"{note} | elapsed {self._elapsed_min():.1f} min | ok={ok_count} failed={fail_count}",
            )
            return self._emit(content, embeds=embeds)

        if self.interval_s <= 0 or done >= self.total:
            return None
        now = self.clock()
        if self._last is not None and (now - self._last) < self.interval_s:
            return None
        self._last = now
        return self._emit(
            f"📊 [PROGRESS] {self.label}: {done}/{self.total} "
            f"({ok_count} ok, {fail_count} failed, {self._elapsed_min():.1f} min) "
            f"— last: {plan_name} #{repeat} ({note})"
        )

    def finish(self, ok_count, fail_count, invalid_count=0):
        """Send the completion summary notification (Option C headline + embed)."""
        if not self.enabled:
            return False, "no webhook configured"
        issues = bool(fail_count or invalid_count)
        kind = "matrix-done-issues" if issues else "matrix-done"
        icon, tag, color = EVENT_META[kind]
        elapsed = f"{self._elapsed_min():.1f} min"
        content = (
            f"{icon} [{tag}] {self.label}: {ok_count}/{self.total} ok, "
            f"{fail_count} failed, {invalid_count} invalid, {elapsed}"
        )
        embed = {
            "title": f"{icon} [{tag}] {self.label}"[:256],
            "color": color,
            "fields": [
                {"name": "Passed", "value": f"{ok_count}/{self.total}", "inline": True},
                {"name": "Failed", "value": str(fail_count), "inline": True},
                {"name": "Invalid", "value": str(invalid_count), "inline": True},
                {"name": "Elapsed", "value": elapsed, "inline": True},
            ],
        }
        return self._emit(content, embeds=[embed])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message", nargs="+", help="summary or message text to post")
    parser.add_argument("--kind", choices=sorted(EVENT_META), default=None,
                        help="send a structured Option C notification")
    parser.add_argument("--scope", default="fyp", help="branch/module scope for --kind")
    parser.add_argument("--issue", default="", help="GitHub issue number for --kind")
    parser.add_argument("--tests", default="", help="test summary for --kind")
    parser.add_argument("--commit", default="", help="commit hash/ref for --kind")
    parser.add_argument("--detail", default="", help="extra detail/error snippet for --kind")
    parser.add_argument("--url", default=None, help="override webhook URL")
    args = parser.parse_args(argv)
    text = " ".join(args.message)
    if args.kind:
        ok, detail = send_event(
            args.kind, args.scope, text,
            issue=args.issue, tests=args.tests, commit=args.commit,
            detail=args.detail, url=args.url,
        )
    else:
        ok, detail = send_discord(text, url=args.url)
    print(f"({ok}, {detail!r})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
