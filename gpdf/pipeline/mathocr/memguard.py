# SPDX-License-Identifier: AGPL-3.0-or-later
"""A memory start-guard for long engine steps on a shared machine.

The OCR chain (MinerU tiers, Marker / Surya, a llama server) takes several GB. On a laptop that
is shared with other work, a step should not start when too little memory is free: it should
wait a while, and give up without starting anything if the memory does not come back.

No new dependency: free physical memory comes from the operating system (GlobalMemoryStatusEx on
Windows, MemAvailable in /proc/meminfo on Linux). Where neither is there, `free_gb` returns None
and the guard lets the step start (it cannot know)."""

from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

EXIT_NO_MEMORY = 4  # the step was not started: free memory stayed under the limit


def free_gb() -> float | None:
    """Free physical memory in GB (what a new process can still get without paging), or None."""
    if sys.platform == "win32":
        class _Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = _Status()
        st.dwLength = ctypes.sizeof(_Status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return None
        return st.ullAvailPhys / 2**30
    return _meminfo_gb(Path("/proc/meminfo"))


def _meminfo_gb(path: Path) -> float | None:
    try:
        for line in path.read_text("ascii", errors="replace").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 2**20  # the value is in kB
    except (OSError, ValueError, IndexError):
        pass
    return None


@dataclass
class GuardResult:
    ok: bool  # the step may start
    free: float | None  # GB free at the decision (None: unknown, the step may start)
    waited: float  # seconds spent waiting

    @property
    def reason(self) -> str:
        if self.free is None:
            return "free memory unknown on this system: not checked"
        return f"{self.free:.1f} GB free after waiting {self.waited:.0f} s"


def wait_for_free(min_gb: float, wait: float = 0.0, poll: float = 20.0,
                  free: Callable[[], float | None] = free_gb,
                  sleep: Callable[[float], None] = time.sleep,
                  now: Callable[[], float] = time.monotonic) -> GuardResult:
    """May a step that needs `min_gb` GB free start? Polls every `poll` seconds for at most
    `wait` seconds; `ok` is False when the memory stayed under the limit the whole time."""
    t0 = now()
    while True:
        f = free()
        if f is None or f >= min_gb:
            return GuardResult(True, f, now() - t0)
        if now() - t0 >= wait:
            return GuardResult(False, f, now() - t0)
        sleep(min(poll, max(0.0, wait - (now() - t0))) or poll)


class LowWater:
    """The lowest free memory seen while a step ran (call `sample()` from the step's poll loop)."""

    def __init__(self, free: Callable[[], float | None] = free_gb):
        self._free = free
        self.lowest: float | None = None

    def sample(self) -> None:
        f = self._free()
        if f is not None and (self.lowest is None or f < self.lowest):
            self.lowest = f
