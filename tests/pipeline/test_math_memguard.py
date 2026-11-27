# SPDX-License-Identifier: AGPL-3.0-or-later
"""The memory start-guard: a long engine step on a shared machine starts only when enough
physical memory is free; otherwise it waits, and gives up without starting anything."""

import sys

from gpdf import cli
from gpdf.pipeline.mathocr import memguard


class Clock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def test_free_gb_reads_this_machine():
    f = memguard.free_gb()
    assert f is None or 0 < f < 4096


def test_meminfo_available_is_read_in_gb(tmp_path):
    p = tmp_path / "meminfo"
    p.write_text("MemTotal:       32000000 kB\nMemFree:  1 kB\nMemAvailable:   13631488 kB\n", "ascii")
    assert memguard._meminfo_gb(p) == 13.0
    assert memguard._meminfo_gb(tmp_path / "missing") is None


def test_enough_memory_starts_at_once():
    c = Clock()
    g = memguard.wait_for_free(12.0, wait=600, free=lambda: 12.5, sleep=c.sleep, now=c.now)
    assert (g.ok, g.free, g.waited, c.sleeps) == (True, 12.5, 0.0, [])


def test_low_memory_without_wait_refuses_without_sleeping():
    c = Clock()
    g = memguard.wait_for_free(13.0, free=lambda: 12.9, sleep=c.sleep, now=c.now)
    assert (g.ok, g.free, c.sleeps) == (False, 12.9, [])
    assert "12.9 GB free" in g.reason


def test_waits_until_the_memory_comes_back():
    c = Clock()
    seen = iter([11.0, 12.4, 12.9, 13.2])
    g = memguard.wait_for_free(13.0, wait=600, poll=20, free=lambda: next(seen), sleep=c.sleep,
                               now=c.now)
    assert (g.ok, g.free, g.waited) == (True, 13.2, 60.0)


def test_gives_up_when_the_wait_is_over():
    c = Clock()
    g = memguard.wait_for_free(13.0, wait=50, poll=20, free=lambda: 12.5, sleep=c.sleep, now=c.now)
    assert (g.ok, g.free) == (False, 12.5)
    assert sum(c.sleeps) == 50 and g.waited == 50


def test_unknown_free_memory_lets_the_step_start():
    g = memguard.wait_for_free(13.0, free=lambda: None)
    assert g.ok and g.free is None and "not checked" in g.reason


def test_low_water_keeps_the_lowest_sample():
    seen = iter([12.5, 7.2, None, 9.0])
    low = memguard.LowWater(free=lambda: next(seen))
    for _ in range(4):
        low.sample()
    assert low.lowest == 7.2


def test_math_watch_does_not_start_the_step_when_memory_is_short(tmp_path, capsys):
    marker = tmp_path / "started.txt"
    code = f"import pathlib; pathlib.Path(r'{marker}').write_text('x')"
    rc = cli.main(["math-watch", "--log", str(tmp_path / "s.log"), "--min-free-gb", "1000000",
                   "--step", "g01", "--", sys.executable, "-c", code])
    if memguard.free_gb() is None:  # a system the guard cannot read: the step runs
        assert rc == 0 and marker.exists()
        return
    assert rc == memguard.EXIT_NO_MEMORY
    assert not marker.exists() and not (tmp_path / "s.log").exists()
    assert "g01: not started" in capsys.readouterr().out


def test_math_watch_runs_the_step_and_reports_the_low_water(tmp_path, capsys):
    marker = tmp_path / "started.txt"
    code = f"import pathlib; pathlib.Path(r'{marker}').write_text('x')"
    rc = cli.main(["math-watch", "--log", str(tmp_path / "s.log"), "--min-free-gb", "0.001",
                   "--step", "g02", "--", sys.executable, "-c", code])
    assert rc == 0 and marker.exists()
    out = capsys.readouterr().out
    assert "g02: done" in out
    assert ("lowest free memory" in out) == (memguard.free_gb() is not None)
