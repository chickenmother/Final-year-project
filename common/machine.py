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

* ``gpu`` - the accelerator, when the host has an NVIDIA card: its name and the
  average/peak of ``utilization.gpu``, ``.encoder`` and ``.decoder``, plus memory
  use. This is what lets a hardware-codec run *show* that the GPU was in use
  instead of claiming it - and what shows that a "load" cell was in fact all CPU,
  which is the limitation the overdraw axis has by construction.

No new dependency: ctypes for the Windows counters, the same way
``common/resources.py`` reads memory, and ``nvidia-smi`` for the GPU (absent on a
machine without an NVIDIA card, where ``gpu`` is ``None``). A ``nvidia-smi`` call
costs about 50 ms, so it is rate-limited to one every ``GPU_EVERY_S`` seconds: a
long-lived 1 Hz sampler would otherwise put a process spawn on the very machine
it is measuring. Off Windows every field is ``None`` and the module still imports.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# One line, no header, no units:
#   "NVIDIA GeForce RTX 2070 SUPER, 4, 62, 0, 1817, 8192"
GPU_COMMAND = ("nvidia-smi",
               "--query-gpu=name,utilization.gpu,utilization.encoder,"
               "utilization.decoder,memory.used,memory.total",
               "--format=csv,noheader,nounits", "-i", "0")
GPU_EVERY_S = 2.0       # nvidia-smi costs ~50 ms per call: see the module docstring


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



def _parse_gpu(line):
    """``nvidia-smi`` CSV line to a dict, or ``None`` when it is not one line.

    Some cards answer ``[N/A]`` for the encoder/decoder counters; those become
    ``None`` rather than raising, because the run is still valid without them.
    """
    parts = [part.strip() for part in str(line).strip().split(",")]
    if len(parts) < 6 or not parts[0]:
        return None

    def num(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    return {"name": parts[0], "util_pct": num(parts[1]),
            "encoder_pct": num(parts[2]), "decoder_pct": num(parts[3]),
            "mem_used_mb": num(parts[4]), "mem_total_mb": num(parts[5])}


def read_gpu():
    """One GPU observation, or ``None`` when the host has no NVIDIA accelerator.

    A machine without the card (or without the driver) is not an error: the
    experiments run on whatever is available, and the record says ``None``.
    """
    try:
        out = subprocess.run(GPU_COMMAND, capture_output=True, text=True,
                             timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    return _parse_gpu(out.stdout.splitlines()[0])


def gpu_summary(samples):
    """Average and peak per counter, plus the card's name; ``None`` if unmeasured."""
    if not samples:
        return None

    def column(key):
        return [s[key] for s in samples if s.get(key) is not None]

    def avg(values):
        return round(sum(values) / len(values), 1) if values else None

    def peak(values):
        return round(max(values), 1) if values else None

    util, enc, dec = column("util_pct"), column("encoder_pct"), column("decoder_pct")
    mem = column("mem_used_mb")
    total = samples[-1].get("mem_total_mb")
    return {"name": samples[-1].get("name"),
            "util_avg_pct": avg(util), "util_peak_pct": peak(util),
            "encoder_avg_pct": avg(enc), "encoder_peak_pct": peak(enc),
            "decoder_avg_pct": avg(dec), "decoder_peak_pct": peak(dec),
            "mem_used_mb": round(mem[-1]) if mem else None,
            "mem_total_mb": round(total) if total else None,
            "samples": len(samples)}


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
    when the report is written. The GPU is read at most once every
    ``gpu_every_s`` seconds whatever the caller's cadence, because that call
    spawns ``nvidia-smi`` and the point is "was the accelerator ever used", not a
    time series.
    """

    def __init__(self, clock=time.monotonic, gpu_reader=None,
                 gpu_every_s=GPU_EVERY_S):
        self._clock = clock
        self._times = None
        self._procs = None
        self._wall = self._clock()
        self._busy = []
        self._top_peak = {}
        # Read lazily through the module so a test can substitute it, and keep the
        # nvidia-smi spawn off the measured machine's hot path.
        self._gpu_reader = gpu_reader or read_gpu
        self._gpu_every = float(gpu_every_s)
        self.samples = 0
        self.reset()

    def reset(self):
        self._times = read_times()
        self._procs = read_processes()
        self._wall = self._clock()
        self._busy = []
        self._top_peak = {}
        self._gpu = []
        self._gpu_at = None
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
        now_mono = self._clock()
        if self._gpu_at is None or now_mono - self._gpu_at >= self._gpu_every:
            self._gpu_at = now_mono
            observation = self._gpu_reader()
            if observation:
                self._gpu.append(observation)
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
            # None on a host with no NVIDIA card - which is itself the answer to
            # "could the accelerator have been the limit here".
            "gpu": gpu_summary(self._gpu),
        }
