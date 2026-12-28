# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli library-copy: files into a library folder under their names, each checked;
gpdf-cli replace-file: a checked file in place of others, which are kept."""

import hashlib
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
    assert cli.main(["library-copy", str(spec), "--to", str(lib), "--replace"]) == 1
    assert "--keep" in capsys.readouterr().err                              # nowhere to keep it
    assert (lib / "Baker - Bread 2e.pdf").read_bytes() == b"an older file"
    keep, record = src / "replaced", src / "record.json"
    args = ["library-copy", str(spec), "--to", str(lib), "--replace", "--keep", str(keep)]
    assert cli.main([*args, "--dry-run"]) == 0
    assert not keep.exists() and (lib / "Baker - Bread 2e.pdf").read_bytes() == b"an older file"
    assert cli.main([*args, "--record", str(record)]) == 0
    assert (lib / "Baker - Bread 2e.pdf").read_bytes() == (src / "a.pdf").read_bytes()
    assert [p.name for p in keep.iterdir()] == ["Baker - Bread 2e.pdf"]     # the old file is kept
    assert (keep / "Baker - Bread 2e.pdf").read_bytes() == b"an older file"
    row = json.loads(record.read_text("utf-8"))["files"][0]
    assert row["status"] == "replaced" and row["kept"] == str(keep / "Baker - Bread 2e.pdf")
    assert row["old_bytes"] == 13 and row["old_sha256"] == filing.sha256(keep / "Baker - Bread 2e.pdf")
    assert sorted(p.name for p in lib.iterdir()) == ["Baker - Bread 2e.pdf",
                                                     "Miller 2001 - Ovens a survey.pdf"]


def test_replace_never_overwrites_a_kept_file(files, capsys):
    src, spec, lib = files
    lib.mkdir(parents=True)
    keep = src / "replaced"
    keep.mkdir()
    (lib / "Baker - Bread 2e.pdf").write_bytes(b"an older file")
    (keep / "Baker - Bread 2e.pdf").write_bytes(b"a still older file, kept before")
    args = ["library-copy", str(spec), "--to", str(lib), "--replace", "--keep", str(keep)]
    assert cli.main(args) == 2
    assert "already keeps a different file" in capsys.readouterr().out
    assert (lib / "Baker - Bread 2e.pdf").read_bytes() == b"an older file"
    assert (keep / "Baker - Bread 2e.pdf").read_bytes() == b"a still older file, kept before"
    (keep / "Baker - Bread 2e.pdf").write_bytes(b"an older file")           # the same old file: fine
    assert cli.main(args) == 0
    assert (lib / "Baker - Bread 2e.pdf").read_bytes() == (src / "a.pdf").read_bytes()
    assert cli.main(["library-copy", str(spec), "--to", str(lib), "--replace", "--keep", str(lib)]) == 1
    assert "library folder itself" in capsys.readouterr().err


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


@pytest.fixture
def placed(tmp_path):
    """A new file, and the old one in a working folder and (under a library name) a library."""
    new = tmp_path / "work" / "clean.pdf"
    new.parent.mkdir()
    new.write_bytes(b"%PDF-1.4 cleaned" * 40)
    a, b = tmp_path / "ocr" / "bread.pdf", tmp_path / "Library" / "Baker - Bread 2e.pdf"
    for target in (a, b):
        target.parent.mkdir()
        target.write_bytes(b"%PDF-1.4 as scanned" * 30)
    return new, a, b, tmp_path / "kept"


def test_replace_file_keeps_what_it_replaces(placed, capsys):
    new, a, b, keep = placed
    old, record = a.read_bytes(), keep.parent / "record.json"
    args = ["replace-file", str(new), str(a), str(b), "--keep", str(keep),
            "--sha256", filing.sha256(new).upper(), "--record", str(record)]
    assert cli.main(args) == 0
    assert a.read_bytes() == b.read_bytes() == new.read_bytes()
    assert sorted(p.name for p in keep.iterdir()) == ["Baker - Bread 2e.pdf", "bread.pdf"]
    assert all(p.read_bytes() == old for p in keep.iterdir())
    rec = json.loads(record.read_text("utf-8"))
    assert rec["sha256"] == filing.sha256(new) and rec["bytes"] == len(new.read_bytes())
    assert rec["counts"] == {"replaced": 2, "same": 0, "refused": 0, "missing": 0}
    assert rec["files"][0]["old_sha256"] == hashlib.sha256(old).hexdigest()
    assert rec["files"][1]["kept"] == str(keep / "Baker - Bread 2e.pdf")
    assert "2 replaced" in capsys.readouterr().out
    assert sorted(p.name for p in a.parent.iterdir()) == ["bread.pdf"]      # no temporary file left
    assert cli.main(args) == 0                                              # again: nothing to do
    assert "2 already the new file" in capsys.readouterr().out
    assert all(p.read_bytes() == old for p in keep.iterdir())


def test_replace_file_never_overwrites_a_kept_file(placed, capsys):
    new, a, b, keep = placed
    keep.mkdir()
    (keep / "bread.pdf").write_bytes(b"an earlier version, kept before")
    old = a.read_bytes()
    gone = a.parent / "not there.pdf"
    assert cli.main(["replace-file", str(new), str(a), str(gone), str(b), "--keep", str(keep)]) == 2
    out = capsys.readouterr().out
    assert a.read_bytes() == old and "NOT replaced" in out and "not found" in out
    assert (keep / "bread.pdf").read_bytes() == b"an earlier version, kept before"
    assert b.read_bytes() == new.read_bytes() and not gone.exists()         # the good one went in
    assert (keep / "Baker - Bread 2e.pdf").read_bytes() == old


def test_replace_file_refusals_and_dry_run(placed, capsys):
    new, a, b, keep = placed
    old = a.read_bytes()
    assert cli.main(["replace-file", str(new), str(a), "--keep", str(keep), "--dry-run"]) == 0
    assert a.read_bytes() == old and not keep.exists()
    assert "would be replaced" in capsys.readouterr().out
    assert cli.main(["replace-file", str(new), str(a), "--keep", str(keep),
                     "--sha256", "0" * 64]) == 1
    assert "not the file that was checked" in capsys.readouterr().err
    assert cli.main(["replace-file", str(new.with_name("no.pdf")), str(a), "--keep", str(keep)]) == 1
    assert cli.main(["replace-file", str(new), str(new), "--keep", str(keep)]) == 1
    assert cli.main(["replace-file", str(new), str(a), "--keep", str(a.parent)]) == 1
    assert "folder of" in capsys.readouterr().err
    assert a.read_bytes() == b.read_bytes() == old and not keep.exists()


def test_replace_file_two_old_files_of_one_name(placed, capsys):
    """Two targets with the same name and different bytes cannot both be kept under it: the
    second is left, and a dry run says so too."""
    new, a, b, keep = placed
    twin = b.parent / a.name
    twin.write_bytes(b"another old version")
    for extra, code in ((["--dry-run"], 2), ([], 2)):
        assert cli.main(["replace-file", str(new), str(a), str(twin), "--keep", str(keep), *extra]) == code
        out = capsys.readouterr().out
        assert "NOT replaced" in out and ("1 would be replaced" if extra else "1 replaced") in out
    assert a.read_bytes() == new.read_bytes() and twin.read_bytes() == b"another old version"
