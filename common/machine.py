"""Machine-wide load during a run: what else was using the boxes we measured.

The per-tier sampler in :mod:`common.resources` answers *who pays* - the CPU and
RSS of each tier's own process. This module answers the other question a reader
needs: *what else was running*. Without it, a run whose numbers look odd can only
be argued about; with it, the archive says whether the machine was idle or busy
and which programs were busy.

Recorded per run (as ``environment.machine``):

* ``busy_avg_pct`` / ``busy_peak_pct`` - every process together, the figure Task
  Manager shows as CPU %. ``GetSystemTimes`` counts idle, kernel and user time in
  100 ns units, so busy is ``kernel + user - idle`` over the same wall time.
* ``ram_used_mb`` / ``ram_total_mb`` / ``ram_used_pct``.
* ``top`` - up to three ``[name, cores]`` pairs for the busiest processes over the
  run (``EnumProcesses`` + ``GetProcessTimes`` deltas). The tier processes appear
  here too, as ``python.exe``; that is expected and is stated with the numbers.

No new dependency: ctypes, the same way ``common/resources.py`` reads memory. Off
Windows every field is ``None`` and the module still imports.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class _FILETIME(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _as_int(ft):
    return (ft.high << 32) | ft.low


def _kernel32():
    if sys.platform != "win32":
        return None
    try:
        return ctypes.WinDLL("kernel32", use_last_error=True)
    except Exception:
        return None


def read_times():
    """``(idle, kernel, user)`` in 100 ns units, or ``None`` off Windows."""
    kernel32 = _kernel32()
    if kernel32 is None:
        return None
    try:
        idle, kern, user = _FILETIME(), _FILETIME(), _FILETIME()
        if not kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern),
                                       ctypes.byref(user)):
            return None
        return _as_int(idle), _as_int(kern), _as_int(user)
    except Exception:
        return None


def read_memory():
    """``(used_mb, total_mb)`` for physical RAM, or ``(None, None)``."""
    kernel32 = _kernel32()
    if kernel32 is None:
        return None, None
    try:
        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(stat)
        if not kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return None, None
        total = stat.ullTotalPhys / (1 << 20)
        used = total - stat.ullAvailPhys / (1 << 20)
        return round(used), round(total)
    except Exception:
        return None, None


def read_processes():
    """``{pid: (name, cpu_seconds)}`` for the processes we may open, or ``None``."""
    kernel32 = _kernel32()
    if kernel32 is None:
        return None
    try:
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        count = 1024
        pids = (wintypes.DWORD * count)()
        needed = wintypes.DWORD()
        if not psapi.EnumProcesses(ctypes.byref(pids), ctypes.sizeof(pids),
                                   ctypes.byref(needed)):
            return None
        out = {}
        for i in range(min(count, needed.value // ctypes.sizeof(wintypes.DWORD))):
            pid = pids[i]
            if not pid:
                continue
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,
                                          False, pid)
            if not handle:
                continue
            try:
                created, exited = _FILETIME(), _FILETIME()
                kern, user = _FILETIME(), _FILETIME()
                if not kernel32.GetProcessTimes(handle, ctypes.byref(created),
                                                ctypes.byref(exited),
                                                ctypes.byref(kern),
                                                ctypes.byref(user)):
                    continue
                size = wintypes.DWORD(260)
                buf = ctypes.create_unicode_buffer(260)
                if kernel32.QueryFullProcessImageNameW(handle, 0, buf,
                                                       ctypes.byref(size)):
                    name = os.path.basename(buf.value)
                else:
                    name = "pid %d" % pid
                out[pid] = (name, (_as_int(kern) + _as_int(user)) / 1e7)
            finally:
                kernel32.CloseHandle(handle)
        return out
    except Exception:
        return None


class MachineSampler:
    """Accumulates whole-machine load and the busiest programs over a run.

    Call ``sample()`` at 1-5 Hz (each call is one ``EnumProcesses`` pass, a few
    hundred microseconds here), ``reset()`` when a run starts and ``summary()``
    when the report is written.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._times = None
        self._procs = None
        self._wall = self._clock()
        self._busy = []
        self._top_peak = {}
        self.samples = 0
        self.reset()

    def reset(self):
        self._times = read_times()
        self._procs = read_processes()
        self._wall = self._clock()
        self._busy = []
        self._top_peak = {}
        self.samples = 0

    def sample(self):
        """One observation; returns the current view."""
        self.samples += 1
        busy = None
        previous_times = self._times
        self._times = read_times()
        if previous_times and self._times:
            idle_d = self._times[0] - previous_times[0]
            total_d = ((self._times[1] - previous_times[1])
                       + (self._times[2] - previous_times[2]))
            if total_d > 0:
                busy = round((total_d - idle_d) / total_d * 100.0, 1)
                self._busy.append(busy)
        used, total = read_memory()
        now = read_processes()
        wall = max(1e-6, self._clock() - self._wall)
        self._wall = self._clock()
        if now and self._procs:
            for pid, (name, cpu) in now.items():
                previous = self._procs.get(pid)
                if not previous:
                    continue
                cores = (cpu - previous[1]) / wall
                if cores > 0.02 and cores > self._top_peak.get(name, 0.0):
                    self._top_peak[name] = cores
        self._procs = now
        return {"busy_pct": busy, "ram_used_mb": used, "ram_total_mb": total}

    def summary(self):
        """End-of-run view: mean and peak busy, RAM, and the three busiest programs."""
        used, total = read_memory()
        top = sorted(self._top_peak.items(), key=lambda kv: -kv[1])[:3]
        return {
            "busy_avg_pct": (round(sum(self._busy) / len(self._busy), 1)
                             if self._busy else None),
            "busy_peak_pct": round(max(self._busy), 1) if self._busy else None,
            "ram_used_mb": used,
            "ram_total_mb": total,
            "ram_used_pct": (round(used / total * 100.0, 1)
                             if used and total else None),
            "top": [[name, round(cores, 2)] for name, cores in top],
            "samples": self.samples,
            "cpus": os.cpu_count() or 1,
        }
