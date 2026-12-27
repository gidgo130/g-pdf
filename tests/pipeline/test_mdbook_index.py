# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli md-index: index.md and manifest.json from the Markdown files' front matter."""

import json

import pytest

from gpdf import cli
from gpdf.pipeline.mdbook import index as I


def write(path, fields, body="text\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    front = "---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n"
                              for k, v in fields.items()) + "---\n\n"
    path.write_text(front + body, encoding="utf-8", newline="\n")


@pytest.fixture
def library(tmp_path):
    md = tmp_path / "md"
    (tmp_path / "ocr").mkdir()
    for slug in ("bread", "ovens of the world"):
        (tmp_path / "ocr" / f"{slug}.pdf").write_bytes(b"%PDF-1.4")
    base = {"title": "A Handbook of Bread", "authors": ["A. Baker", "C. Miller"], "edition": "2nd",
            "year": 2001, "publisher": "Crumb Press", "language": "en",
            "source_file": "bread scan.pdf", "pdf": "../../ocr/bread.pdf"}
    write(md / "bread" / "bread.md", {**base, "pages": 120, "ocr": "full"})
    write(md / "bread" / "00-front-matter.md", {**base, "pages": "1-8", "printed_pages": None,
                                                "ocr": "full", "chapter": "Front matter"})
    write(md / "bread" / "01-flour.md", {**base, "pages": "9-60", "printed_pages": "1-52",
                                         "ocr": "full", "chapter": "1 Flour | Water"})
    write(md / "bread" / "notes.md", {"title": "not a chapter file"})
    write(md / "ovens of the world" / "ovens of the world.md",
          {"title": "Ovens", "authors": [], "edition": None, "year": None, "publisher": None,
           "language": "es", "source_file": None, "pdf": "../../ocr/ovens of the world.pdf",
           "pages": 40, "ocr": "none"})
    (md / "loose").mkdir()                                    # no <slug>/<slug>.md: not a book
    books = tmp_path / "books"
    books.mkdir()
    (books / "bread.json").write_text(json.dumps({"title": "x", "notes": "Second printing."}), "utf-8")
    return md, books


def test_index_and_manifest(library):
    md, books = library
    r = I.write_index(md, books, title="Bakery books")
    assert r["books"] == 2 and r["chapters"] == 2
    assert r["index_missing"] == [] and r["manifest_missing"] == [] and r["index_links"] == 6
    manifest = json.loads((md / "manifest.json").read_text("utf-8"))
    bread, ovens = manifest["books"]
    assert manifest["schema"] == 1 and list(bread) == list(I.KEYS)
    assert bread["pdf"] == "../ocr/bread.pdf" and bread["markdown"] == "bread/bread.md"
    assert bread["pages"] == 120 and bread["notes"] == "Second printing."
    assert bread["chapters"] == [
        {"file": "bread/00-front-matter.md", "chapter": "Front matter", "pages": "1-8",
         "printed_pages": None},
        {"file": "bread/01-flour.md", "chapter": "1 Flour | Water", "pages": "9-60",
         "printed_pages": "1-52"}]
    assert ovens["notes"] is None and ovens["chapters"] == []
    index = (md / "index.md").read_text("utf-8")
    assert index.startswith("# Bakery books\n\n" + I.INTRO + "\n\n| Slug |")
    assert ("| `bread` | A Handbook of Bread | A. Baker; C. Miller | 2nd | 2001 | en | 120 | full | "
            "[PDF](../ocr/bread.pdf) | [bread.md](bread/bread.md) |") in index
    assert "[PDF](../ocr/ovens%20of%20the%20world.pdf)" in index and "| — | — | es |" in index
    assert "## A Handbook of Bread (`bread`)\n\nSecond printing.\n\n- [Front matter]" in index
    assert "- [1 Flour | Water](bread/01-flour.md) (file pages 9-60, printed 1-52)" in index


def test_rerun_is_identical_and_needs_force(library, capsys):
    md, books = library
    assert cli.main(["md-index", str(md), "--books", str(books)]) == 0
    first = [(md / n).read_bytes() for n in ("index.md", "manifest.json")]
    assert cli.main(["md-index", str(md), "--books", str(books)]) == 1
    assert "--force" in capsys.readouterr().err
    assert cli.main(["md-index", str(md), "--books", str(books), "--force"]) == 0
    assert [(md / n).read_bytes() for n in ("index.md", "manifest.json")] == first


def test_extra_entries_intro_and_dead_links(library, tmp_path, capsys):
    md, books = library
    extra = tmp_path / "extra.json"
    extra.write_text(json.dumps([{"slug": "handbook", "title": "A Web Handbook",
                                  "pdf": "../web/handbook.pdf", "markdown": "../web/handbook.md",
                                  "chapters": [{"file": "../web/01.md", "chapter": "One"}]}]), "utf-8")
    intro = tmp_path / "intro.md"
    intro.write_text("Books about baking.\n", "utf-8")
    assert cli.main(["md-index", str(md), "--extra", str(extra), "--intro", str(intro)]) == 2
    out = capsys.readouterr().out
    assert "3 books" in out and "../web/handbook.pdf" in out
    index = (md / "index.md").read_text("utf-8")
    assert index.startswith("# Index\n\nBooks about baking.\n\n") and "`handbook`" in index
    (tmp_path / "web").mkdir()
    for n in ("handbook.pdf", "handbook.md", "01.md"):
        (tmp_path / "web" / n).write_text("x", "utf-8")
    assert cli.main(["md-index", str(md), "--check"]) == 0          # reads; writes nothing
    (tmp_path / "ocr" / "bread.pdf").unlink()
    assert cli.main(["md-index", str(md), "--check"]) == 2
    assert "../ocr/bread.pdf" in capsys.readouterr().out


def test_refusals(library, tmp_path, capsys):
    md, _ = library
    assert cli.main(["md-index", str(tmp_path / "none")]) == 1
    assert cli.main(["md-index", str(md), "--check"]) == 1          # nothing to check yet
    (tmp_path / "empty").mkdir()
    assert cli.main(["md-index", str(tmp_path / "empty")]) == 1
    assert "no book folders" in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"slug": "bread", "title": "Twice"}]), "utf-8")
    assert cli.main(["md-index", str(md), "--extra", str(bad)]) == 1
    assert "more than one entry" in capsys.readouterr().err
    bad.write_text(json.dumps([{"slug": "x", "title": "T", "colour": "red"}]), "utf-8")
    assert cli.main(["md-index", str(md), "--extra", str(bad)]) == 1
    (md / "plain" ).mkdir()
    (md / "plain" / "plain.md").write_text("no front matter\n", "utf-8")
    assert cli.main(["md-index", str(md)]) == 1
    assert "front matter" in capsys.readouterr().err


def test_check_reads_percent_escapes_in_index_links(library, tmp_path):
    """A hand-edited index may escape more than spaces: (, ), ' and accented letters."""
    md, _ = library
    assert cli.main(["md-index", str(md)]) == 0
    name = "Ovens (2nd) - Guía d'horno.pdf"
    (tmp_path / "ocr" / name).write_bytes(b"%PDF-1.4")
    index = (md / "index.md").read_text("utf-8")
    assert index.count("](../ocr/bread.pdf)") == 1
    index = index.replace("](../ocr/bread.pdf)",
                          "](../ocr/Ovens%20%282nd%29%20-%20Gu%C3%ADa%20d%27horno.pdf)")
    found = I.check_links(md, index, (md / "manifest.json").read_text("utf-8"))
    assert found["index_links"] == 6 and found["index_missing"] == []
    (tmp_path / "ocr" / "100%25 rye.pdf").write_bytes(b"%PDF-1.4")        # a real % in a file name
    found = I.check_links(md, "[a](../ocr/100%25%20rye.pdf) [b](../ocr/100%2525%20rye.pdf)", '{"books": []}')
    assert found["index_links"] == 2 and found["index_missing"] == []
    assert I.check_links(md, "[a](../ocr/Ovens%20%28none%29.pdf)",
                         '{"books": []}')["index_missing"] == ["../ocr/Ovens (none).pdf"]


def test_a_file_name_with_brackets_gets_a_whole_link(library, tmp_path, capsys):
    md, _ = library
    (tmp_path / "ocr" / "Ovens (2nd).pdf").write_bytes(b"%PDF-1.4")
    write(md / "ovens2" / "ovens2.md", {"title": "Ovens", "authors": [], "language": "en", "pages": 4,
                                         "ocr": "none", "pdf": "../../ocr/Ovens (2nd).pdf"})
    assert cli.main(["md-index", str(md)]) == 0
    assert "every link leads to a file" in capsys.readouterr().out
    assert "](../ocr/Ovens%20%282nd%29.pdf)" in (md / "index.md").read_text("utf-8")
    (tmp_path / "ocr" / "Ovens (2nd).pdf").unlink()
    assert cli.main(["md-index", str(md), "--check"]) == 2
    assert "../ocr/Ovens (2nd).pdf" in capsys.readouterr().out
