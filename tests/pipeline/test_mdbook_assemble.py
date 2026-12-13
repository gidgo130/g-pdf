# SPDX-License-Identifier: AGPL-3.0-or-later
"""md-assemble on a synthetic book (a PDF with bookmarks and a math-export folder): chapter
files from the bookmarks, front matter, page markers and headings; flagged inventions,
running heads and engine remarks removed; dropped labels and kept drops put back; text the
engine left out restored from the text layer; the output folder is never emptied; a re-run
writes the same bytes; the book file is checked; the command line."""

import collections
import json

import pymupdf
import pytest

from gpdf import cli
from gpdf.pipeline import tesseract
from gpdf.pipeline.mdbook import assemble as A

LAYER = {
    1: "Quality Handbook. A book about bread.",
    2: "Contents. Bakery basics. Ovens and loaves.",
    3: "1 Bakery basics. The gardeners planted seven rows of tomatoes beside the northern fence.",
    4: "1.1 Flour. Every morning the baker counted loaves and wrote the totals inside a small "
       "green notebook. Travellers crossing the valley usually stopped at the bridge to water "
       "their tired horses.",
    5: "2 Ovens and loaves. Ovens were lit before dawn so the first loaves cooled by six.",
    6: "2.1 Heat. The stones held their heat for hours after the fire went out.",
}
PAGES = {
    1: ("i", "# Quality Handbook\n\nA book about bread.\n"),
    2: ("ii", "## Contents\n\nBakery basics 3\n\nOvens and loaves 5\n"),
    3: ("1", "# 1 Bakery basics\n\nThe gardeners planted seven rows of tomatoes beside the "
             "northern fence.\n"),
    4: ("2", "Bakery basics\n\n# 1.1 Flour\n\nEvery morning the baker counted loaves and wrote "
             "the totals inside a small green notebook.\n\nThe image is too blurry to read.\n"
             "\nQuantum lighthouses harmonize purple elephants through magnetic sandwiches.\n"),
    5: ("", "## Ovens and loaves\n\nOvens were lit before dawn so the first loaves cooled by "
            "six.\n\n[Figure 2.1: A brick oven]\n"),
    6: ("4", "## 2.1 Heat\n\nThe stones held their heat for hours after the fire went out.\n"
             "\n第二章 热\n"),
}
FLAGS = {
    4: [{"type": "invention_suspect", "start": "Quantum lighthouses harmonize", "rule": ["stock"]}],
    5: [{"type": "label_inferred", "value": "3"},
        {"type": "dropped", "what": "running_foot", "text": "Example 7"},
        {"type": "dropped", "what": "running_head", "text": "TABLE 2.1 Oven temperatures"}],
}
TOC = [[1, "Contents", 2], [1, "Chapter 1: Bakery basics", 3], [2, "1.1 Flour", 4],
       [1, "Chapter 2: Ovens and loaves", 5]]
BOOK = {"title": "Quality Handbook", "authors": ["A. Baker"], "edition": "2nd", "year": 2001,
        "publisher": "Crumb Press", "language": "en", "source_file": "handbook.pdf",
        "chapter_level": 1, "layer_trusted": True}


def make_book(tmp_path, pages=PAGES, flags=FLAGS):
    doc = pymupdf.open()
    for n in sorted(LAYER):
        pg = doc.new_page(width=612, height=792)
        pg.insert_textbox(pymupdf.Rect(60, 60, 552, 700), LAYER[n], fontsize=11)
    doc.set_toc(TOC)
    pdf = tmp_path / "final.pdf"
    doc.save(str(pdf))
    export = tmp_path / "export"
    (export / "pages").mkdir(parents=True)
    for n, (printed, body) in pages.items():
        (export / "pages" / f"p{n:03d}.md").write_text(
            f'<!-- page printed="{printed}" file="{n}" -->\n{body}', encoding="utf-8", newline="\n")
        if n in flags:
            (export / "pages" / f"p{n:03d}.flags.json").write_text(json.dumps(flags[n]), "utf-8")
    (export / "text.md").write_text("\n".join(b for _, b in pages.values()), encoding="utf-8")
    return export, pdf


@pytest.fixture
def book(tmp_path):
    export, pdf = make_book(tmp_path)
    return export, pdf, tmp_path / "md" / "handbook"


def test_chapter_files_from_the_bookmarks(book):
    export, pdf, out = book
    r = A.assemble(export, pdf, dict(BOOK), out)
    assert r["written"] == ["00-front-matter.md", "01-chapter-1-bakery-basics.md",     # contents
                            "02-chapter-2-ovens-and-loaves.md", "handbook.md"]       # = front
    assert r["chapters"][0] == {"file": "00-front-matter.md", "chapter": "Front matter",
                                "pages": "1-2", "printed_pages": "i-ii"}
    assert sorted(p.name for p in out.iterdir()) == sorted(r["written"])
    ch1 = (out / "01-chapter-1-bakery-basics.md").read_text(encoding="utf-8")
    assert ch1.startswith('---\ntitle: "Quality Handbook"\nauthors: ["A. Baker"]\nedition: "2nd"\n'
                          'year: 2001\npublisher: "Crumb Press"\nlanguage: "en"\n'
                          'source_file: "handbook.pdf"\npdf: "../../final.pdf"\npages: "3-4"\n'
                          'printed_pages: "1-2"\nocr: "none"\nchapter: "Chapter 1: Bakery basics"\n---\n')
    assert "<!-- page 3 (printed p. 1) -->" in ch1 and "<!-- page 4 (printed p. 2) -->" in ch1
    whole = (out / "handbook.md").read_text(encoding="utf-8")
    assert whole.count("<!-- page ") == 6 and "pages: 6\n" in whole
    assert "<!-- page 5 (printed p. ~3) -->" in whole
    assert r["missing"] == [] and r["converted"] == 6


def test_headings_by_section_number(book):
    export, pdf, out = book
    A.assemble(export, pdf, dict(BOOK), out)
    ch1 = (out / "01-chapter-1-bakery-basics.md").read_text(encoding="utf-8")
    ch2 = (out / "02-chapter-2-ovens-and-loaves.md").read_text(encoding="utf-8")
    assert "\n# 1 Bakery basics\n" in ch1 and "\n## 1.1 Flour\n" in ch1
    assert "\n# 2 Ovens and loaves\n" in ch2 and "\n## 2.1 Heat\n" in ch2
    assert "*Figure 2.1: A brick oven* [figure: page 5]" in ch2


def test_inventions_remarks_and_labels(book):
    export, pdf, out = book
    r = A.assemble(export, pdf, dict(BOOK), out)
    whole = (out / "handbook.md").read_text(encoding="utf-8")
    assert "Quantum" not in whole and "too blurry" not in whole
    assert r["inventions_removed"] == {4: [{"why": "flagged invention", "text":
                                            "Quantum lighthouses harmonize purple elephants "
                                            "through magnetic sandwiches."}]}
    assert r["remarks_removed"] == {4: ["The image is too blurry to read."]}
    assert r["labels_kept"] == {5: ["TABLE 2.1 Oven temperatures"]}
    assert "\nTABLE 2.1 Oven temperatures\n" in whole
    assert "第二章" in whole                       # other scripts are kept unless asked


def test_book_rules(book):
    export, pdf, out = book
    rules = dict(BOOK, running_heads="^Bakery basics$", keep_dropped=r"^Example \d+$",
                 drop_cjk_cyrillic=True)
    r = A.assemble(export, pdf, rules, out)
    whole = (out / "handbook.md").read_text(encoding="utf-8")
    assert r["running_heads"] == {4: ["Bakery basics"]}
    assert r["dropped_kept"] == {5: ["Example 7"]} and "\nExample 7\n" in whole
    assert "第二章" not in whole
    assert {"why": "CJK/Cyrillic line", "text": "第二章 热"} in r["inventions_removed"][6]


def test_weak_invention_kept_when_the_text_layer_holds_it(tmp_path):
    flags = {4: [{"type": "invention_suspect", "start": "Every morning the baker", "share": 0.1}]}
    export, pdf = make_book(tmp_path, flags=flags)
    r = A.assemble(export, pdf, dict(BOOK), tmp_path / "out")
    assert r["inventions_removed"] == {} and 4 in r["inventions_kept_in_layer"]


def test_left_out_text_restored_under_a_label(book):
    export, pdf, out = book
    r = A.assemble(export, pdf, dict(BOOK), out)
    whole = (out / "handbook.md").read_text(encoding="utf-8")
    assert ("*[not in the conversion above, restored: page 4]*\n\n> Travellers crossing the "
            "valley usually stopped at the bridge to water their tired horses.") in whole
    assert r["extras"][4]["blocks"] == 1


def test_restore_step_uses_tesseract_unless_trusted(book):
    export, pdf, out = book
    untrusted = {k: v for k, v in BOOK.items() if k != "layer_trusted"}
    with pytest.raises(A.MdBookError, match="needs Tesseract"):
        A.assemble(export, pdf, untrusted, out)
    hidden = A.assemble(export, pdf, untrusted, out, seen=lambda page: collections.Counter())
    assert hidden["extras"] == {} and 4 in hidden["layer_text_unconfirmed"]


def test_output_folder_is_never_emptied(book):
    export, pdf, out = book
    out.mkdir(parents=True)
    (out / "notes.md").write_text("mine", encoding="utf-8")
    with pytest.raises(A.MdBookError, match="not empty"):
        A.assemble(export, pdf, dict(BOOK), out)
    r = A.assemble(export, pdf, dict(BOOK), out, force=True)
    assert (out / "notes.md").read_text(encoding="utf-8") == "mine"
    assert r["other_files"] == ["notes.md"]


def test_a_rerun_writes_the_same_bytes(book):
    export, pdf, out = book
    A.assemble(export, pdf, dict(BOOK), out)
    first = {p.name: p.read_bytes() for p in out.iterdir()}
    A.assemble(export, pdf, dict(BOOK), out, force=True)
    assert {p.name: p.read_bytes() for p in out.iterdir()} == first


def test_book_file_is_checked(tmp_path):
    for bad, msg in (({"language": "en"}, "needs 'title'"),
                     (dict(BOOK, chapter_levl=2), "unknown key 'chapter_levl'"),
                     (dict(BOOK, chapter_level="2"), "must be int"),
                     (dict(BOOK, running_heads="(["), "not a valid pattern")):
        with pytest.raises(A.MdBookError, match=msg):
            A.check_book(bad)
    f = tmp_path / "book.json"
    f.write_text("{not json", encoding="utf-8")
    with pytest.raises(A.MdBookError, match="cannot read the book file"):
        A.load_book(f)


def test_export_and_pdf_must_match(tmp_path):
    pages = {**PAGES, 9: ("9", "Too far.\n")}
    export, pdf = make_book(tmp_path, pages=pages)
    with pytest.raises(A.MdBookError, match="pages the PDF does not"):
        A.assemble(export, pdf, dict(BOOK), tmp_path / "out")
    with pytest.raises(A.MdBookError, match="not a math-export folder"):
        A.assemble(tmp_path, pdf, dict(BOOK), tmp_path / "out2")


def test_missing_page_is_marked(tmp_path):
    pages = {k: v for k, v in PAGES.items() if k != 6}
    export, pdf = make_book(tmp_path, pages=pages)
    r = A.assemble(export, pdf, dict(BOOK), tmp_path / "out")
    assert r["missing"] == [6]
    assert "<!-- page 6: not converted -->" in (tmp_path / "out" / "out.md").read_text("utf-8")



def test_a_book_without_bookmarks_is_one_file(tmp_path):
    export, pdf = make_book(tmp_path)
    doc = pymupdf.open(pdf)
    doc.set_toc([])
    doc.save(str(tmp_path / "plain.pdf"))
    r = A.assemble(export, tmp_path / "plain.pdf", dict(BOOK), tmp_path / "out")
    assert r["written"] == ["out.md"] and r["chapters"] == []
    whole = (tmp_path / "out" / "out.md").read_text(encoding="utf-8")
    assert whole.count("<!-- page ") == 6
    assert "\n# Quality Handbook\n" in whole       # no page is known to open a chapter: the
    assert "\n## 1 Bakery basics\n" in whole       # book's title is the one # heading

def test_command_line(book, tmp_path, capsys):
    export, pdf, out = book
    bf = tmp_path / "book.json"
    bf.write_text(json.dumps(BOOK), encoding="utf-8")
    rep = tmp_path / "report.json"
    code = cli.main(["md-assemble", str(export), "--pdf", str(pdf), "--book", str(bf),
                     "-o", str(out), "--name", "bread", "--report", str(rep)])
    assert code == cli.EXIT_OK
    assert (out / "bread.md").is_file()
    assert json.loads(rep.read_text(encoding="utf-8"))["extras"]["4"]["blocks"] == 1
    assert "6/6 pages converted" in capsys.readouterr().out
    assert cli.main(["md-assemble", str(export), "--pdf", str(pdf), "--book", str(bf),
                     "-o", str(out)]) == cli.EXIT_ERROR
    assert "not empty" in capsys.readouterr().err


def test_command_line_without_tesseract(book, tmp_path, monkeypatch, capsys):
    export, pdf, out = book
    bf = tmp_path / "book.json"
    bf.write_text(json.dumps({k: v for k, v in BOOK.items() if k != "layer_trusted"}), "utf-8")

    def missing(langs, explicit=None):
        raise tesseract.TesseractError("Tesseract not found")
    monkeypatch.setattr(tesseract, "prepare", missing)
    assert cli.main(["md-assemble", str(export), "--pdf", str(pdf), "--book", str(bf),
                     "-o", str(out)]) == cli.EXIT_ERROR
    assert "Tesseract not found" in capsys.readouterr().err
    assert not out.exists()
