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
    """Short hash of HEAD at start-up (``<hash>+dirty`` if tracked files differ), or ``unknown``.

    The ``+dirty`` suffix matters for the archive: without it a run made on an
    uncommitted tree claims a commit that does not contain its behaviour, which is
    exactly the confusion this module exists to prevent. Untracked files are
    ignored - logs and reports would otherwise mark every run dirty.
    """
    root = pathlib.Path(__file__).resolve().parent.parent
    try:
        done = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=5)
        if done.returncode != 0:
            return "unknown"
        sha = done.stdout.strip() or "unknown"
    except Exception:                      # no git, no repo, no permission
        return "unknown"
    try:
        status = subprocess.run(["git", "-C", str(root), "status", "--porcelain",
                                 "--untracked-files=no"],
                                capture_output=True, text=True, timeout=5)
        if status.returncode == 0 and status.stdout.strip():
            return f"{sha}+dirty"
    except Exception:
        pass
    return sha
