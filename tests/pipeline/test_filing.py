# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli library-copy: files into a library folder under their names, each checked."""

import json

import pytest

from gpdf import cli
from gpdf.pipeline import filing


@pytest.fixture
def files(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.pdf").write_bytes(b"%PDF-1.4 a" * 50)
    (src / "b.pdf").write_bytes(b"%PDF-1.4 b" * 70)
    spec = src / "library.txt"
    spec.write_text("# the baking shelf\n\na.pdf|Baker - Bread 2e.pdf\n"
                    f"{src / 'b.pdf'}|Miller 2001 - Ovens a survey.pdf\n", "utf-8")
    return src, spec, tmp_path / "Library" / "Baking"


def test_copies_are_named_and_checked(files, capsys):
    src, spec, lib = files
    record = src / "record.json"
    assert cli.main(["library-copy", str(spec), "--to", str(lib), "--record", str(record)]) == 0
    assert sorted(p.name for p in lib.iterdir()) == ["Baker - Bread 2e.pdf",
                                                     "Miller 2001 - Ovens a survey.pdf"]
    assert (lib / "Baker - Bread 2e.pdf").read_bytes() == (src / "a.pdf").read_bytes()
    rec = json.loads(record.read_text("utf-8"))
    assert rec["counts"] == {"copied": 2, "same": 0, "replaced": 0, "refused": 0, "missing": 0}
    assert rec["files"][0]["sha256"] == filing.sha256(src / "a.pdf") and rec["files"][0]["bytes"] == 500
    assert "2 copied" in capsys.readouterr().out
    assert cli.main(["library-copy", str(spec), "--to", str(lib)]) == 0     # again: nothing to do
    assert "2 already there" in capsys.readouterr().out


def test_other_bytes_are_never_replaced_unless_asked(files, capsys):
    src, spec, lib = files
    lib.mkdir(parents=True)
    (lib / "Baker - Bread 2e.pdf").write_bytes(b"an older file")
    assert cli.main(["library-copy", str(spec), "--to", str(lib)]) == 2
    assert (lib / "Baker - Bread 2e.pdf").read_bytes() == b"an older file"
    assert "--replace" in capsys.readouterr().out
    assert (lib / "Miller 2001 - Ovens a survey.pdf").exists()              # the other one went in
    assert cli.main(["library-copy", str(spec), "--to", str(lib), "--replace"]) == 0
    assert (lib / "Baker - Bread 2e.pdf").read_bytes() == (src / "a.pdf").read_bytes()
    assert sorted(p.name for p in lib.iterdir()) == ["Baker - Bread 2e.pdf",
                                                     "Miller 2001 - Ovens a survey.pdf"]


def test_dry_run_and_missing_source(files, capsys):
    src, spec, lib = files
    assert cli.main(["library-copy", str(spec), "--to", str(lib), "--dry-run"]) == 0
    assert not lib.exists() and "would copy" in capsys.readouterr().out
    (src / "a.pdf").unlink()
    assert cli.main(["library-copy", str(spec), "--to", str(lib)]) == 2
    assert "not found" in capsys.readouterr().out
    assert [p.name for p in lib.iterdir()] == ["Miller 2001 - Ovens a survey.pdf"]


def test_a_copy_that_does_not_match_is_not_put_in_place(files, monkeypatch, capsys):
    src, spec, lib = files
    real = filing.shutil.copy2

    def bad_copy(a, b):
        real(a, b)
        with open(b, "ab") as f:
            f.write(b"!")

    monkeypatch.setattr(filing.shutil, "copy2", bad_copy)
    assert cli.main(["library-copy", str(spec), "--to", str(lib)]) == 1
    assert "does not match" in capsys.readouterr().err
    assert list(lib.iterdir()) == []                                        # no half-made file


def test_spec_is_checked(tmp_path):
    for text in ("a.pdf\n", "a.pdf|\n", "a.pdf|x/y.pdf\n", "a.pdf|n.pdf\nb.pdf|N.pdf\n", "# only\n"):
        with pytest.raises(filing.FilingError):
            filing.parse_spec(text, tmp_path)
    rows = filing.parse_spec("sub/a.pdf|A.pdf\n", tmp_path)
    assert rows == [(tmp_path / "sub" / "a.pdf", "A.pdf")]
