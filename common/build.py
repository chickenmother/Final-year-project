"""Which commit is this tier running? - the identity a report needs to be trusted.

A protocol string (``Y_BUILD = "ws3.5"``) says which *messages* a tier speaks; it
does not say whether the process was restarted after a pull. That cost a session
twice: Z ran a checkout two commits behind and the only symptom was a field the
report did not have. This reads the commit the process was **started from**, so a
report can say so - and ``tools/preflight.py`` can refuse to start a session while
the three tiers disagree.

Cached: the answer cannot change while the process lives.
"""
import functools
import pathlib
import subprocess


@functools.lru_cache(maxsize=1)
def commit():
    """Short hash of the repository HEAD at start-up, or ``unknown``."""
    root = pathlib.Path(__file__).resolve().parent.parent
    try:
        done = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=5)
        if done.returncode == 0:
            return done.stdout.strip() or "unknown"
    except Exception:                      # no git, no repo, no permission
        pass
    return "unknown"
