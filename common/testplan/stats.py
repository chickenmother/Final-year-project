"""Percentile and summary statistics shared by testplan, reports, and placement."""
from __future__ import annotations

import math

SUMMARY_KEYS = (
    "rtt", "delay", "e2e", "e2e_raw", "rtt_zy", "x_fps", "y_fps",
    "z_fps", "x_encode", "x_encode_p95", "x_kf", "z_decode",
    "z_render", "present", "copy", "cpu_x", "cpu_y", "cpu_z",
    "rss_x", "rss_y", "rss_z",
)


def percentile(values, q):
    """Linear-interpolated percentile (q in 0..1); ``None`` for no values."""
    data = sorted(values)
    if not data:
        return None
    if len(data) == 1:
        return data[0]
    pos = (len(data) - 1) * max(0.0, min(1.0, q))
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return data[lo]
    return data[lo] + (data[hi] - data[lo]) * (pos - lo)


def summarize(samples, keys=SUMMARY_KEYS):
    """p50/p90/p99/max for each metric, skipping paused/invalid samples."""
    result = {}
    for key in keys:
        values = []
        for sample in samples:
            if sample.get("paused"):
                continue
            value = sample.get(key)
            if value is None or isinstance(value, bool):
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                values.append(value)
        if not values:
            result[key] = {"n": 0}
            continue
        result[key] = {
            "n": len(values),
            "mean": round(sum(values) / len(values), 2),
            "p50": round(percentile(values, 0.50), 2),
            "p90": round(percentile(values, 0.90), 2),
            "p99": round(percentile(values, 0.99), 2),
            "max": round(max(values), 2),
        }
    return result
