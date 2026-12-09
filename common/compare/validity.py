"""Measurement validity gates, leg-RTT attribution, and annotation helpers."""
from __future__ import annotations

MIN_Z_FPS = 57.0  # below this the client, not the placement, is the limit


def _legs(row):
    """Network legs the frame path pays: one per chain crossing, else 0/1."""
    if str(row.get("render_tier") or "").strip().upper() == "Z":
        return 1
    if (row.get("chain") or "—") != "—":
        return int(row.get("crossings") or 0)
    return 1 if str(row.get("mode_final") or "").upper() == "X" else 0


def _leg_rtt(row, rtt=None):
    """RTT that prices one crossing for this row (WS5)."""
    tier = str(row.get("render_tier") or "").strip().upper()
    if not tier:
        label = str(row.get("chain") or "")
        tier = "Z" if "→Z" in label else ""
    if tier == "Z":
        return row.get("rtt_zy_p50")
    return rtt if rtt is not None else row.get("rtt_p50")


def validity(row, min_z_fps=MIN_Z_FPS):
    """Reasons a row cannot be quoted as data; an empty list means usable."""
    problems = []
    if not row.get("samples"):
        problems.append("no samples")
    elif row.get("e2e_source") == "raw" and row.get("e2e_p50") is None:
        problems.append("e2e not measured")
    chain = str(row.get("chain") or "—")
    wan_free = chain != "—" and int(row.get("crossings") or 0) == 0
    leg_rtt = _leg_rtt(row, row.get("rtt_p50"))
    if not leg_rtt and row.get("placement") != "local" and not wan_free:
        problems.append("rtt 0")
    backwards = int(row.get("tick_backwards") or 0)
    if backwards:
        problems.append(f"{backwards} backwards")
    stalls = int(row.get("stalls") or 0)
    if stalls:
        problems.append(f"{stalls} stalls")
    z_fps = row.get("z_fps")
    if z_fps is not None:
        ticks = row.get("ticks_per_s")
        target = row.get("target_fps")
        declares_slower = (
            target is not None
            and ticks is not None
            and float(target) < 0.95 * float(ticks)
        )
        if ticks and not declares_slower:
            floor = 0.9 * float(ticks)
            if float(z_fps) < floor:
                problems.append(
                    f"z_fps {float(z_fps):.1f} < {floor:.1f}"
                    f" (chain {float(ticks):.1f} tick/s)"
                )
        else:
            goal = float(row.get("target_fps") or 60.0)
            floor = float(min_z_fps) if goal >= 60.0 else round(0.9 * goal, 1)
            if float(z_fps) < floor:
                problems.append(f"z_fps {float(z_fps):.0f} < {floor:.0f}")
    return problems


def load_applied(report):
    """True unless the plan asked for a render load the tier did not apply."""
    env = report.get("environment") or {}
    want = max(
        int(env.get("render_overdraw") or 1),
        int(env.get("client_overdraw") or 1),
    )
    if want <= 1:
        return True
    if (report.get("plan") or {}).get("placement") == "client_render":
        got = (((report.get("summary") or {}).get("z_render")) or {}).get("p50") or 0
    else:
        stats = (env.get("task_stats") or {}).get("render") or {}
        entry = stats.get("X") or stats.get("Y") or stats.get("Z") or {}
        got = (entry or {}).get("p50") or 0
    return float(got) >= max(0.15, 0.08 * want)


def annotate(rows, min_z_fps=MIN_Z_FPS):
    """Add ``valid``/``invalid_reason``; keeps reasons an aggregate already found."""
    out = []
    for row in rows:
        row = dict(row)
        problems = set()
        prior = (row.get("invalid_reason") or "").strip()
        if prior:
            problems.update(part.strip() for part in prior.split(";") if part.strip())
        problems.update(validity(row, min_z_fps))
        row["invalid_reason"] = "; ".join(sorted(problems))
        row["valid"] = not problems
        out.append(row)
    return out
