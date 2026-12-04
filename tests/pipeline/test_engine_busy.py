# SPDX-License-Identifier: AGPL-3.0-or-later
"""math-watch --wait-engines: one GPU engine at a time on a shared machine (GPDF_F2R6)."""

import sys

from gpdf.pipeline.mathocr import busy

PROCS = [
    (10, r"C:\venv\python.exe C:\venv\gpdf-cli.exe math-export book.pdf --out md/_work --pages 1-593"),
    (11, r"C:\mineru\python.exe C:\mineru\mineru-kit.exe parse crops -o read"),
    (12, r"C:\venv\gpdf-cli.exe math-watch --log x.log -- gpdf-cli math-export a.pdf"),
    (13, r"C:\Windows\explorer.exe"),
    (14, r"python -m surya.ocr_error.server"),
]


def test_engines_are_found_and_wrappers_and_self_are_left_out():
    found = [p for p, _ in busy.other_engines(PROCS, exclude={14})]
    assert found == [10, 11]  # 12 is a math-watch wrapper, 13 no engine, 14 excluded (self)


def test_wait_returns_at_once_when_no_engine_runs():
    calls = []
    left = busy.wait_until_free(5, lister=lambda: [(13, "explorer.exe")], sleep=calls.append)
    assert left == [] and calls == []


def test_wait_polls_until_the_other_engine_ends():
    seq = [PROCS[:1], PROCS[:1], [(13, "explorer.exe")]]
    calls = []
    left = busy.wait_until_free(5, poll=7, lister=lambda: seq.pop(0), sleep=calls.append)
    assert left == [] and calls == [7, 7]


def test_wait_gives_up_after_the_limit_and_names_the_engine():
    t = [0.0]

    def sleep(s):
        t[0] += s

    left = busy.wait_until_free(1, poll=20, lister=lambda: PROCS[:1], sleep=sleep, clock=lambda: t[0])
    assert [p for p, _ in left] == [10] and t[0] >= 60


def test_cli_starts_nothing_while_another_engine_runs(tmp_path, monkeypatch, capsys):
    from gpdf.cli import main
    monkeypatch.setattr(busy, "list_processes", lambda: PROCS[:1])
    marker = tmp_path / "ran.txt"
    rc = main(["math-watch", "--wait-engines", "0", "--log", str(tmp_path / "a.log"), "--step", "s", "--",
               sys.executable, "-c", f"open(r'{marker}', 'w').write('x')"])
    assert rc == 3 and not marker.exists()
    assert "another engine still runs" in capsys.readouterr().out


def test_cli_runs_the_step_when_the_machine_is_free(tmp_path, monkeypatch):
    from gpdf.cli import main
    monkeypatch.setattr(busy, "list_processes", lambda: [(13, "explorer.exe")])
    marker = tmp_path / "ran.txt"
    rc = main(["math-watch", "--wait-engines", "1", "--stall", "5", "--log", str(tmp_path / "b.log"), "--",
               sys.executable, "-c", f"open(r'{marker}', 'w').write('x')"])
    assert rc == 0 and marker.exists()


def test_the_process_list_can_be_read_here():
    procs = busy.list_processes()
    assert isinstance(procs, list)
    assert all(isinstance(p, int) and isinstance(c, str) for p, c in procs)
