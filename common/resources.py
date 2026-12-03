"""Per-tier resource sampling (WS5 G): CPU, memory, and the client's present cost.

The game itself costs about 0.84 ms/frame on the client, so almost every
millisecond a run measures is network or codec. These numbers answer **who pays**
for it: process CPU and resident memory per tier, and (on Z) the present cost.

No new dependency: CPU comes from ``time.process_time()`` and the resident set
from ``K32GetProcessMemoryInfo`` through ctypes on Windows. Elsewhere the memory
part reports ``None`` and the module still imports, so the same code runs on all
three machines.

Two caveats that must travel with any figure quoted from here:

* CPU% is **not** energy. The defensible proxy is *core-seconds of CPU per run*
  (``cpu_s``); watts would need a power meter.
* The three machines are different, so compare one tier **across patterns**,
  never X against Y against Z.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes


class _MemoryCounters(ctypes.Structure):
    """``PROCESS_MEMORY_COUNTERS`` — the fields we report are the working sets."""

    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _memory_reader():
    """``() -> (working_set_mb, peak_working_set_mb)``, or ``None`` off Windows."""
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        probe = getattr(kernel32, "K32GetProcessMemoryInfo", None)
        if probe is None:                       # older Windows: psapi export
            probe = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        # Without argtypes ctypes passes the -1 pseudo-handle as a 32-bit int and
        # the call fails (that is why RSS came back empty before).
        probe.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MemoryCounters),
                          wintypes.DWORD]
        probe.restype = wintypes.BOOL
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = kernel32.GetCurrentProcess()

        def read():
            counters = _MemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            if not probe(handle, ctypes.byref(counters), counters.cb):
                return None, None
            return (counters.WorkingSetSize / (1 << 20),
                    counters.PeakWorkingSetSize / (1 << 20))

        rss, _peak = read()                      # probe now, never mid-run
        if rss is None:
            return None
        return read
    except Exception:                            # no API, no crash: CPU still works
        return None


class ResourceSampler:
    """Tracks this process's CPU and memory; ``sample()`` returns the current view.

    ``cpu_avg`` is cores used since the sampler was created (0.35 = 35 % of one
    core). ``cpu_peak`` is the largest value seen over the caller's sample
    windows, so it depends on how often ``sample()`` is called — every tier uses
    5 Hz or slower, which is stated with the numbers. Peak is **per core and can
    exceed 100 %**: libx264's thread pool spreads one encode across every core,
    so a burst reads ~1000 % on a 12-core machine. Quote ``cpu_avg`` as the load
    and ``cpu_peak`` only as "it bursts".
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._read_mem = _memory_reader()
        self._cpu0 = time.process_time()
        self._wall0 = self._clock()
        self._last_cpu = self._cpu0
        self._last_wall = self._wall0
        self.cpu_peak = 0.0
        self.rss_peak = 0.0

    def sample(self):
        """``{"cpu_s", "cpu_avg", "cpu_peak", "rss_mb", "cpus"}`` for this process.

        ``cpu_avg`` is **cores**, not machine load: 0.69 means 69 % of *one* core.
        Divide by ``cpus`` (the logical processor count) to get the figure Windows
        Task Manager shows for the process.
        """
        now = self._clock()
        cpu = time.process_time()
        step = now - self._last_wall
        if step > 0:
            pct = (cpu - self._last_cpu) / step * 100.0
            if pct > self.cpu_peak:
                self.cpu_peak = pct
        self._last_cpu, self._last_wall = cpu, now
        rss = None
        if self._read_mem is not None:
            rss, peak = self._read_mem()
            if peak and peak > self.rss_peak:
                self.rss_peak = peak
        wall = now - self._wall0
        return {
            "cpu_s": round(cpu - self._cpu0, 2),
            "cpu_avg": round((cpu - self._cpu0) / wall, 3) if wall > 0 else 0.0,
            "cpu_peak": round(self.cpu_peak, 1),
            "rss_mb": None if rss is None else round(rss, 1),
            "cpus": os.cpu_count() or 1,
        }

    def reset(self):
        """Re-base the counters (called at test start, so averages are per run)."""
        self._cpu0 = time.process_time()
        self._wall0 = self._clock()
        self._last_cpu = self._cpu0
        self._last_wall = self._wall0
        self.cpu_peak = 0.0
        self.rss_peak = 0.0

    def summary(self):
        """End-of-run view: adds the peaks the per-sample dicts cannot carry."""
        out = self.sample()
        out["cpu_peak"] = round(self.cpu_peak, 1)
        out["rss_peak"] = round(self.rss_peak, 1) if self.rss_peak else None
        return out
