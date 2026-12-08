# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wait while another OCR engine runs on this machine.

Made in GPDF_F2R6, where the laptop was shared: the owner's own ``math-export`` jobs (MinerU)
ran for hours, and the review pass's engine stream had only a free-memory check. When memory
dipped above the limit between two of the owner's jobs, a second engine could have started on
the same GPU (two streams on one GPU gave llama.cpp "bad allocation" in F2R1).

``other_engines`` finds running engine processes (``math-export``, MinerU, Marker / Surya) by
their command lines, leaving out this process, its parent and any ``math-watch`` wrapper (its
command line names the engine it is about to run). ``wait_until_free`` polls until none is
left or a time limit passes. The process list comes from ``/proc`` on Linux and from
PowerShell's ``Get-CimInstance Win32_Process`` on Windows (no extra dependency); if it cannot
be read, the list is empty and nothing waits.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path

ENGINE_MARKERS = ("math-export", "mineru", "marker_single", "surya")


def list_processes() -> list[tuple[int, str]]:
    """(pid, command line) of the running processes, or [] if they cannot be read."""
    if sys.platform.startswith("linux"):
        out = []
        for d in Path("/proc").iterdir():
            if d.name.isdigit():
                try:
                    cl = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
                except OSError:
                    continue
                if cl:
                    out.append((int(d.name), cl))
        return out
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
               "Get-CimInstance Win32_Process | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=60)
            rows = json.loads(r.stdout or "[]")
        except (OSError, subprocess.SubprocessError, ValueError):
            return []
        if isinstance(rows, dict):
            rows = [rows]
        return [(int(x["ProcessId"]), x["CommandLine"]) for x in rows if x.get("CommandLine")]
    return []


def other_engines(procs: Iterable[tuple[int, str]], exclude: Iterable[int] = ()) -> list[tuple[int, str]]:
    """the engine processes among ``procs`` that are not in ``exclude`` and are not a math-watch wrapper"""
    skip = set(exclude)
    out = []
    for pid, cl in procs:
        low = cl.lower()
        if pid in skip or "math-watch" in low:
            continue
        if any(m in low for m in ENGINE_MARKERS):
            out.append((pid, cl))
    return out


def wait_until_free(minutes: float, poll: float = 20.0,
                    lister: Callable[[], list[tuple[int, str]]] | None = None,
                    exclude: Iterable[int] = (), sleep: Callable[[float], None] = time.sleep,
                    clock: Callable[[], float] = time.monotonic) -> list[tuple[int, str]]:
    """poll until no other engine runs or ``minutes`` pass; return the engines still running ([] = free)"""
    lister = lister or list_processes  # looked up at call time
    ex = set(exclude)
    t0 = clock()
    while True:
        busy = other_engines(lister(), ex)
        if not busy or clock() - t0 >= minutes * 60:
            return busy
        sleep(poll)
