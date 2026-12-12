# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli finishing steps: strip-text, set-metadata, toc-bookmarks."""

import hashlib
import io
import json

import pytest

pytest.importorskip("numpy")
PIL = pytest.importorskip("PIL")
import pymupdf  # noqa: E402
from PIL import Image  # noqa: E402

from gpdf import cli  # noqa: E402
from gpdf.pipeline import finish  # noqa: E402


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def png(w=120, h=80, shade=90):
    buf = io.BytesIO()
    Image.new("L", (w, h), shade).save(buf, "PNG")
    return buf.getvalue()


def scan_page(doc, text="Invisible OCR words here", rotation=0, visible=False):
    """An image page with a text layer (invisible unless ``visible``) and one line of vector art."""
    page = doc.new_page(width=300, height=400)
    page.insert_image(pymupdf.Rect(20, 20, 280, 380), stream=png())
    page.insert_text((30, 60), text, fontsize=11, render_mode=0 if visible else 3)
    page.insert_text((-4, 398), "edge", fontsize=8, render_mode=3)     # just off the page
    page.draw_line((20, 390), (280, 390))
    if rotation:
        page.set_rotation(rotation)
    return page


@pytest.fixture
def scans(tmp_path):
    path = tmp_path / "scans.pdf"
    doc = pymupdf.open()
    scan_page(doc)
    scan_page(doc, "Visible printed words", visible=True)
    scan_page(doc, "Rotated page words", rotation=90)
    doc.new_page(width=300, height=400)                                 # blank, no text
    doc.save(path, deflate=True)        # compressed, as in real scans (save deflates the rest)
    return path


def words(path):
    with pymupdf.open(path) as doc:
        return [len(p.get_text("words")) for p in doc]


def test_strip_text_removes_text_keeps_images_and_art(scans, tmp_path):
    before = sha(scans)
    out = tmp_path / "out.pdf"
    res = finish.strip_text(scans, out, "with-text")
    assert res["pages"] == [1, 2, 3]
    assert sha(scans) == before                                         # source untouched
    assert words(out) == [0, 0, 0, 0]
    with pymupdf.open(scans) as a, pymupdf.open(out) as b:
        assert len(b) == len(a)
        for i in range(len(a)):
            assert finish.image_hashes(a, i) == finish.image_hashes(b, i)
            assert len(b[i].get_drawings()) == len(a[i].get_drawings())
            assert b[i].rotation == a[i].rotation


def test_strip_text_only_the_chosen_pages(scans, tmp_path):
    out = tmp_path / "out.pdf"
    assert finish.strip_text(scans, out, "2-3")["pages"] == [2, 3]
    n = words(out)
    assert n[0] > 0 and n[1:3] == [0, 0]


def test_strip_text_never_blanks_a_page_without_an_image(tmp_path):
    src, out = tmp_path / "mixed.pdf", tmp_path / "out.pdf"
    doc = pymupdf.open()
    scan_page(doc)
    doc.new_page(width=300, height=400).insert_text((30, 60), "Born-digital printed text")
    doc.save(src, deflate=True)
    res = finish.strip_text(src, out, "with-text")
    assert res["pages"] == [1] and res["skipped_no_image"] == [2]
    assert words(out) == [0, 3]
    with pytest.raises(finish.FinishError, match="no page to strip"):
        finish.strip_text(src, tmp_path / "o2.pdf", "2")


def test_strip_text_keeps_links(tmp_path):
    src, out = tmp_path / "links.pdf", tmp_path / "out.pdf"
    doc = pymupdf.open()
    scan_page(doc)
    scan_page(doc, rotation=90)
    for page in doc:
        page.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(30, 40, 200, 70),
                          "page": 1 - page.number})
        page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(30, 90, 200, 110),
                          "uri": "https://example.org/"})
    doc.save(src, deflate=True)
    finish.strip_text(src, out, "all")
    with pymupdf.open(src) as a, pymupdf.open(out) as b:
        for i in range(2):
            assert b[i].get_text("words") == []
            assert list(b[i].annots()) == []                       # no redaction left over
            keep = ("kind", "from", "page", "uri")
            assert ([{k: ln.get(k) for k in keep} for ln in b[i].get_links()]
                    == [{k: ln.get(k) for k in keep} for ln in a[i].get_links()])


def test_strip_text_refusals(scans, tmp_path):
    out = tmp_path / "out.pdf"
    with pytest.raises(finish.FinishError, match="source file"):
        finish.strip_text(scans, scans, "all")
    out.write_bytes(b"old")
    with pytest.raises(finish.FinishError, match="already exists"):
        finish.strip_text(scans, out, "all")
    assert out.read_bytes() == b"old"
    with pytest.raises(finish.OcrError, match="outside"):
        finish.strip_text(scans, out, "9", force=True)
    with pytest.raises(finish.FinishError, match="no such file"):
        finish.strip_text(tmp_path / "missing.pdf", tmp_path / "x.pdf", "all")
    blank = tmp_path / "blank.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(blank)
    with pytest.raises(finish.FinishError, match="no page has text"):
        finish.strip_text(blank, tmp_path / "b.pdf", "with-text")
    assert not (tmp_path / "b.pdf").exists()


def test_cli_strip_text(scans, tmp_path, capsys):
    out = tmp_path / "out.pdf"
    assert cli.main(["strip-text", str(scans), "-o", str(out), "--pages", "1"]) == 0
    assert "text removed from 1 page(s): p. 1" in capsys.readouterr().out
    assert words(out)[0] == 0
    assert cli.main(["strip-text", str(scans), "-o", str(out), "--pages", "1"]) == 1
    assert "already exists" in capsys.readouterr().err


def test_set_metadata_changes_only_the_given_fields(scans, tmp_path):
    with pymupdf.open(scans) as d:
        d.set_metadata({"title": "Old", "author": "Someone", "subject": "Kept"})
        d.save(tmp_path / "in.pdf", deflate=True)
    src, out = tmp_path / "in.pdf", tmp_path / "out.pdf"
    before = sha(src)
    res = finish.set_metadata(src, out, {"title": "Factory Physics", "author": "A; B"})
    assert sha(src) == before
    assert res["changed"] == ["author", "title"] and not res["xmp"]
    with pymupdf.open(out) as d, pymupdf.open(src) as a:
        m = d.metadata
        assert (m["title"], m["author"], m["subject"]) == ("Factory Physics", "A; B", "Kept")
        assert finish.decoded_images(d) == finish.decoded_images(a)
        assert [p.get_text() for p in d] == [p.get_text() for p in a]


def test_set_metadata_clear_dates(scans, tmp_path):
    with pymupdf.open(scans) as d:
        d.set_metadata({"creationDate": "D:20200101000000", "modDate": "D:20210101000000"})
        d.save(tmp_path / "in.pdf", deflate=True)
    out = tmp_path / "out.pdf"
    res = finish.set_metadata(tmp_path / "in.pdf", out, {}, clear_dates=True)
    assert res["changed"] == ["dates"]
    with pymupdf.open(out) as d:
        assert d.metadata["creationDate"] == "" and d.metadata["modDate"] == ""


def test_set_metadata_refusals(scans, tmp_path):
    out = tmp_path / "out.pdf"
    with pytest.raises(finish.FinishError, match="nothing to change"):
        finish.set_metadata(scans, out, {"title": None})
    with pytest.raises(finish.FinishError, match="unknown"):
        finish.set_metadata(scans, out, {"isbn": "1"})
    with pytest.raises(finish.FinishError, match="source file"):
        finish.set_metadata(scans, scans, {"title": "T"})
    assert not out.exists()


def test_save_checked_removes_output_when_an_image_changed(scans, tmp_path):
    out = tmp_path / "out.pdf"
    doc = pymupdf.open(scans)
    xref = doc[0].get_images(full=True)[0][0]
    doc[0].replace_image(xref, stream=png(shade=200))
    with pytest.raises(finish.FinishError, match="image changed"):
        finish.save_checked(doc, scans, out)
    assert not out.exists()


def test_cli_set_metadata(scans, tmp_path, capsys):
    out = tmp_path / "out.pdf"
    assert cli.main(["set-metadata", str(scans), "-o", str(out), "--title", "T",
                     "--author", "A. Smith; B. Jones", "--clear-dates"]) == 0
    assert "set author, title, dates" in capsys.readouterr().out
    with pymupdf.open(out) as d:
        assert d.metadata["author"] == "A. Smith; B. Jones"
    assert cli.main(["set-metadata", str(scans), "-o", str(tmp_path / "x.pdf")]) == 1
    assert "nothing to change" in capsys.readouterr().err


def book_with_page_numbers(path, n=8, first_printed=1, offset=2):
    """``n`` pages; file page f carries a chapter heading and, from file page offset+1 on,
    the printed number f - offset at its foot."""
    doc = pymupdf.open()
    for f in range(1, n + 1):
        page = doc.new_page(width=300, height=400)
        page.insert_text((30, 50), f"Chapter heading {CHAPTERS[f - 1]} process", fontsize=12)
        page.insert_text((30, 100), "Body text of the page.", fontsize=10)
        if f > offset:
            page.insert_text((140, 385), str(f - offset), fontsize=9)
    doc.set_toc([[1, "Old bookmark", 1]])
    doc.save(path, deflate=True)
    return path


CHAPTERS = ["Contents", "Preface", "Variation", "Capability", "Sampling", "Inspection",
            "Reliability", "Appendix"]


def test_toc_bookmarks_places_printed_pages_and_writes(tmp_path):
    src = book_with_page_numbers(tmp_path / "b.pdf")
    spec = tmp_path / "spec.txt"
    spec.write_text("# from the printed contents\n1|f2|Preface\n1|1|Variation\n"
                    "2|2|Process capability\n1|4|Inspection\n", encoding="utf-8")
    out = tmp_path / "out.pdf"
    res = finish.toc_bookmarks(src, spec, out)
    assert res["written"] and not res["unplaced"] and res["offsets"] == [2]
    assert [w["title"] for w in res["weak"]] == []
    with pymupdf.open(out) as d:
        assert d.get_toc() == [[1, "Preface", 2], [1, "Variation", 3],
                               [2, "Process capability", 4], [1, "Inspection", 6]]


def test_toc_bookmarks_declared_offset_and_weak_entry(tmp_path):
    src = book_with_page_numbers(tmp_path / "b.pdf")
    spec = tmp_path / "spec.txt"
    spec.write_text("#offset 1-:2\n1|1|Variation\n1|3|Reliability\n", encoding="utf-8")
    res = finish.toc_bookmarks(src, spec)                          # check only
    assert not res["written"]
    assert [e["evidence"] for e in res["entries"]] == ["declared offset"] * 2
    (weak,) = res["weak"]                                          # p. 3 is Sampling
    assert weak["title"] == "Reliability" and weak["file"] == 5
    assert weak["best_near"] == {"file": 7, "match": 1.0}          # reported, not moved


def test_toc_bookmarks_unplaced_entry_writes_nothing(tmp_path):
    src = book_with_page_numbers(tmp_path / "b.pdf")
    spec = tmp_path / "spec.txt"
    spec.write_text("1|1|Variation\n1|40|Nowhere\n", encoding="utf-8")
    out = tmp_path / "out.pdf"
    res = finish.toc_bookmarks(src, spec, out)
    assert [e["title"] for e in res["unplaced"]] == ["Nowhere"]
    assert not res["written"] and not out.exists()


@pytest.mark.parametrize("spec, msg", [
    ("2|1|Starts at level two\n", "level 2 after level 0"),
    ("1|1|A\n3|2|B\n", "level 3 after level 1"),
    ("1|x|Bad page\n", "spec line 1"),
    ("just a title\n", "spec line 1"),
    ("# only a comment\n", "no entries"),
])
def test_toc_spec_errors(spec, msg):
    with pytest.raises(finish.FinishError, match=msg):
        finish.parse_toc_spec(spec)


def test_cli_toc_bookmarks(tmp_path, capsys):
    src = book_with_page_numbers(tmp_path / "b.pdf")
    spec = tmp_path / "spec.txt"
    spec.write_text("1|1|Variation\n1|3|Reliability\n", encoding="utf-8")
    out, rep = tmp_path / "out.pdf", tmp_path / "toc.json"
    assert cli.main(["toc-bookmarks", str(src), "--spec", str(spec), "-o", str(out),
                     "--report", str(rep)]) == 2                   # written, one weak entry
    text = capsys.readouterr().out
    assert "WEAK" in text and "Reliability" in text and f"wrote {out}" in text
    assert json.loads(rep.read_text("utf-8"))["weak"][0]["best_near"]["file"] == 7
    spec.write_text("1|1|Variation\n", encoding="utf-8")
    assert cli.main(["toc-bookmarks", str(src), "--spec", str(spec)]) == 0
    assert "check only" in capsys.readouterr().out
