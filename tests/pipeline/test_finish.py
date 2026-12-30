# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli finishing steps: strip-text, set-metadata, toc-bookmarks, split-chapters."""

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


# --- split-chapters --------------------------------------------------------------------

BOOK_TOC = [[1, "Front", 1], [1, "Chapter 1", 3], [2, "1.1 Start", 3], [2, "1.2 More", 5],
            [3, "1.2.1 Deep", 5], [2, "1.3 Last", 6], [1, "Chapter 2", 7], [2, "2.1 Only", 8]]


@pytest.fixture
def book(tmp_path):
    """Ten text pages (an image on p. 5), nested bookmarks, a title and an author."""
    path = tmp_path / "book.pdf"
    doc = pymupdf.open()
    for i in range(10):
        page = doc.new_page(width=300, height=400)
        page.insert_text((30, 60), f"Page {i + 1} words", fontsize=11)
        if i == 4:
            page.insert_image(pymupdf.Rect(20, 100, 280, 300), stream=png())
    doc.set_toc(BOOK_TOC)
    doc.set_metadata({"title": "A Book", "author": "A. Author"})
    doc.save(path, deflate=True)
    return path


def spec_file(tmp_path, text):
    path = tmp_path / "parts.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_split_chapters_writes_each_part(book, tmp_path):
    before = sha(book)
    spec = spec_file(tmp_path, "# Book\nfront.pdf|1-2\nch1.pdf | 3-6\nch2.pdf|7-9\n")
    res = finish.split_chapters(book, spec, tmp_path / "parts")
    assert sha(book) == before
    assert [p["pages"] for p in res["parts"]] == [2, 4, 3] and res["total_pages"] == 9
    assert res["left_out"] == [10] and res["overlap"] == []
    with pymupdf.open(book) as src, pymupdf.open(tmp_path / "parts" / "ch1.pdf") as ch1:
        assert [p.get_text() for p in ch1] == [src[i].get_text() for i in range(2, 6)]
        assert finish.decoded_images(ch1)[2] == finish.decoded_images(src)[4] != []
        assert ch1.get_toc() == [[1, "Chapter 1", 1], [2, "1.1 Start", 1],
                                 [2, "1.2 More", 3], [3, "1.2.1 Deep", 3], [2, "1.3 Last", 4]]
        assert ch1.metadata["title"] == "Chapter 1" and ch1.metadata["author"] == ""
    assert res["parts"][0]["start"] == "Page 1 words"
    assert res["parts"][1]["size"] == (tmp_path / "parts" / "ch1.pdf").stat().st_size


def test_part_toc_moves_up_a_bookmark_whose_parent_is_outside():
    assert finish.part_toc(BOOK_TOC, 4, 6) == [[1, "1.2 More", 2], [2, "1.2.1 Deep", 2],
                                               [1, "1.3 Last", 3]]     # 1.3 stays a sibling
    assert finish.part_toc(BOOK_TOC, 8, 10) == [[1, "2.1 Only", 1]]
    assert finish.part_toc(BOOK_TOC + [[1, "No target", -1]], 10, 10) == []


def test_split_chapters_reports_overlap_and_checks_without_writing(book, tmp_path):
    spec = spec_file(tmp_path, "a.pdf|1-5\nb.pdf|5-10\n")
    res = finish.split_chapters(book, spec)
    assert res["overlap"] == [5] and res["left_out"] == [] and not res["written"]
    assert "output" not in res["parts"][0] and res["parts"][1]["start"] == "Page 5 words"
    assert finish.page_ranges([1, 2, 3, 7, 9, 10]) == "1-3, 7, 9-10"


@pytest.mark.parametrize("text, msg", [
    ("a.pdf 1-3\n", "expected name.pdf"),
    ("a.pdf|x-3\n", "expected name.pdf"),
    ("a.pdf|1-3|x\n", "expected name.pdf"),
    ("a.pdf|5-11\n", "outside 1-10"),
    ("a.pdf|4-3\n", "outside 1-10"),
    ("../a.pdf|1-3\n", "plain .pdf"),
    ("a.txt|1-3\n", "plain .pdf"),
    ("a.pdf|1-3\nA.PDF|4-5\n", "named twice"),
    ("# nothing\n", "no parts"),
])
def test_split_spec_errors(text, msg):
    with pytest.raises(finish.FinishError, match=msg):
        finish.parse_split_spec(text, 10)


def test_split_chapters_refusals(book, tmp_path):
    out = tmp_path / "parts"
    out.mkdir()
    (out / "b.pdf").write_bytes(b"old")
    spec = spec_file(tmp_path, "a.pdf|1-2\nb.pdf|3-4\n")
    with pytest.raises(finish.FinishError, match="already exists"):
        finish.split_chapters(book, spec, out)
    assert not (out / "a.pdf").exists()                     # all checked before any write
    finish.split_chapters(book, spec, out, force=True)
    assert (out / "b.pdf").read_bytes() != b"old"
    with pytest.raises(finish.FinishError, match="is the source"):
        finish.split_chapters(book, spec_file(tmp_path, "book.pdf|1-2\n"), tmp_path,
                              force=True)


def test_split_chapters_removes_a_file_that_differs(book, tmp_path, monkeypatch):
    real_save = finish.save

    def bad_save(doc, out, **kw):
        doc[1].insert_text((30, 90), "extra", fontsize=11)
        real_save(doc, out, **kw)

    monkeypatch.setattr(finish, "save", bad_save)
    with pytest.raises(finish.FinishError, match="page 2 .source p. 4. differs"):
        finish.split_chapters(book, spec_file(tmp_path, "ch.pdf|3-5\n"), tmp_path / "o")
    assert not (tmp_path / "o" / "ch.pdf").exists()


def test_cli_split_chapters(book, tmp_path, capsys):
    spec = spec_file(tmp_path, "front.pdf|1-2\nch1.pdf|3-6\n")
    out = tmp_path / "parts"
    assert cli.main(["split-chapters", str(book), "--spec", str(spec)]) == 0
    text = capsys.readouterr().out
    assert "check only" in text and "left out: 7-10" in text and not out.exists()
    assert cli.main(["split-chapters", str(book), "--spec", str(spec), "-o", str(out)]) == 0
    text = capsys.readouterr().out
    assert "6 pages in 2 files" in text and "ch1.pdf" in text and "KB" in text
    assert cli.main(["split-chapters", str(book), "--spec", str(spec), "-o", str(out)]) == 1
    assert "already exists" in capsys.readouterr().err


def test_bookmark_parts():
    names = lambda parts: [(p["name"], p["from"], p["to"]) for p in parts]  # noqa: E731
    assert names(finish.bookmark_parts(BOOK_TOC, 10)) == [
        ("01-front.pdf", 1, 2), ("02-chapter-1.pdf", 3, 6), ("03-chapter-2.pdf", 7, 10)]
    assert names(finish.bookmark_parts(BOOK_TOC, 10, level=2)) == [   # 1.1 shares p. 3
        ("01-front.pdf", 1, 2), ("02-chapter-1.pdf", 3, 4), ("03-1-2-more.pdf", 5, 5),
        ("04-1-3-last.pdf", 6, 6), ("05-chapter-2.pdf", 7, 7), ("06-2-1-only.pdf", 8, 10)]
    odd = [[1, "Later: Part B", 5], [1, "Ünïcode A", 3], [1, "No target", -1], [1, "***", 9]]
    assert names(finish.bookmark_parts(odd, 10)) == [
        ("01-unicode-a.pdf", 3, 4), ("02-later-part-b.pdf", 5, 8), ("03-part.pdf", 9, 10)]
    with pytest.raises(finish.FinishError, match="no bookmark at level 1"):
        finish.bookmark_parts([[1, "No target", -1]], 10)
    long = "Chapter 2: Process Units and Degrees of Freedom Analysis"     # cut between words
    assert finish._slug(long) == "chapter-2-process-units-and-degrees-of-freedom"
    assert finish._slug("x" * 60) == "x" * 50


def test_split_chapters_from_bookmarks_writes_an_editable_spec(book, tmp_path):
    spec = tmp_path / "parts.txt"
    res = finish.split_chapters(book, level=1, out_dir=tmp_path / "o", write_spec=spec)
    assert sorted(f.name for f in (tmp_path / "o").iterdir()) == [
        "01-front.pdf", "02-chapter-1.pdf", "03-chapter-2.pdf"]
    assert res["total_pages"] == 10 and res["left_out"] == []
    again = finish.split_chapters(book, spec)                       # the spec reads back
    assert [(p["name"], p["from"], p["to"]) for p in again["parts"]] == \
        [(p["name"], p["from"], p["to"]) for p in res["parts"]]
    with pytest.raises(finish.FinishError, match="already exists"):
        finish.split_chapters(book, level=1, write_spec=spec)
    with pytest.raises(finish.FinishError, match="either a spec or a bookmark level"):
        finish.split_chapters(book, spec, level=1)
    with pytest.raises(finish.FinishError, match="either a spec or a bookmark level"):
        finish.split_chapters(book)


def layered_pdf(path, tagged=False, scan=False):
    """Three pages, each with a grey panel in an ON layer and a yellow highlight in an OFF
    layer; the two layers' dictionaries are identical (as in McGraw-Hill InDesign books,
    where many files' "Shade" layers look alike). ``tagged``: page 3's text is in the
    structure tree, whose ActualText ends in a soft hyphen where the page draws "-".
    ``scan``: each page also draws an image under the layers and its text is invisible
    (an OCR layer), so strip-text takes it and stripping leaves the render unchanged."""
    doc = pymupdf.open()
    on, off = doc.add_ocg("Shade", on=True), doc.add_ocg("Shade", on=False)
    assert doc.xref_object(on) == doc.xref_object(off)
    for i in range(3):
        page = doc.new_page(width=200, height=200)
        if scan:
            page.insert_image(pymupdf.Rect(0, 0, 200, 200), stream=png(200, 200, 230))
        page.draw_rect(pymupdf.Rect(10, 10, 100, 100), color=None, fill=(0.8, 0.8, 0.8), oc=on)
        page.draw_rect(pymupdf.Rect(50, 50, 150, 150), color=None, fill=(1, 1, 0), oc=off)
        page.insert_text((20, 180), f"Page {i + 1} hy-", fontsize=11,
                         render_mode=3 if scan else 0)
    if tagged:
        page = doc[2]
        cx = page.get_contents()[-1]
        doc.update_stream(cx, doc.xref_stream(cx).replace(b"BT", b"/P <</MCID 0>> BDC BT", 1)
                          .replace(b"ET", b"ET EMC", 1))
        root, elem, parents = doc.get_new_xref(), doc.get_new_xref(), doc.get_new_xref()
        actual = "<FEFF" + "Page 3 hy\xad".encode("utf-16-be").hex().upper() + ">"
        doc.update_object(elem, f"<</Type/StructElem/S/P/P {root} 0 R/Pg {page.xref} 0 R"
                                f"/K 0/ActualText{actual}>>")
        doc.update_object(parents, f"<</Nums[0[{elem} 0 R]]>>")
        doc.update_object(root, f"<</Type/StructTreeRoot/K[{elem} 0 R]/ParentTree {parents} 0 R>>")
        doc.xref_set_key(doc.pdf_catalog(), "StructTreeRoot", f"{root} 0 R")
        doc.xref_set_key(doc.pdf_catalog(), "MarkInfo", "<</Marked true>>")
        doc.xref_set_key(page.xref, "StructParents", "0")
    doc.set_toc([[1, "One", 1], [1, "Two", 2], [1, "Three", 3]])
    doc.save(path)
    return path


def pixels(page):
    return page.get_pixmap(dpi=72).samples


def assert_same_renders(src, out, pages=None):
    """Each of ``pages`` (0-based; default all) of ``out`` renders as in ``src``."""
    with pymupdf.open(src) as s, pymupdf.open(out) as o:
        assert len(o) == len(s)
        for k in range(len(s)) if pages is None else pages:
            assert pixels(o[k]) == pixels(s[k]), f"page {k + 1} renders differently"


def test_written_files_use_object_streams(tmp_path):
    """Small objects are packed together: one 1,056-page book went from 95.7 to 80.9 MB."""
    doc = pymupdf.open()
    for n in range(40):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {n + 1}")
    for page in doc:
        for k in range(5):
            page.insert_link({"kind": pymupdf.LINK_GOTO, "page": k, "to": pymupdf.Point(0, 0),
                              "from": pymupdf.Rect(72, 80 + 20 * k, 200, 95 + 20 * k)})
    src, loose = tmp_path / "src.pdf", tmp_path / "loose.pdf"
    doc.save(src)
    doc.save(loose, garbage=2, deflate=True)
    finish.set_metadata(src, tmp_path / "out.pdf", {"title": "Packed"})
    data = (tmp_path / "out.pdf").read_bytes()
    assert b"/ObjStm" in data and len(data) < .5 * loose.stat().st_size
    with pymupdf.open(tmp_path / "out.pdf") as out:
        assert not out.is_repaired and out.metadata["title"] == "Packed"
        assert all(len(p.get_links()) == 5 for p in out)
    assert_same_renders(src, tmp_path / "out.pdf")


# A garbage=3+ save merges the fixture's two identical layer dicts, so the ON panel
# vanishes from every page: each command that writes a file must keep them apart.

def test_strip_text_keeps_layer_states(tmp_path):
    src = layered_pdf(tmp_path / "src.pdf", scan=True)
    res = finish.strip_text(src, tmp_path / "out.pdf")
    assert res["pages"] == [1, 2, 3]
    assert words(tmp_path / "out.pdf") == [0, 0, 0]
    assert_same_renders(src, tmp_path / "out.pdf")


def test_set_metadata_keeps_layer_states(tmp_path):
    src = layered_pdf(tmp_path / "src.pdf")
    finish.set_metadata(src, tmp_path / "out.pdf", {"title": "Layers"})
    assert_same_renders(src, tmp_path / "out.pdf")


def test_toc_bookmarks_keeps_layer_states(tmp_path):
    src = layered_pdf(tmp_path / "src.pdf")
    spec = tmp_path / "toc.txt"
    spec.write_text("1|f1|Page 1\n1|f2|Page 2\n", encoding="utf-8")
    res = finish.toc_bookmarks(src, spec, tmp_path / "out.pdf")
    assert res["written"]
    assert_same_renders(src, tmp_path / "out.pdf")


def test_split_chapters_keeps_layer_states(tmp_path):
    """insert_pdf dropped /OCProperties (the OFF highlight showed) and a garbage=3+ save
    merged the two identical layer dicts (the ON panel vanished)."""
    src = layered_pdf(tmp_path / "src.pdf")
    finish.split_chapters(src, spec_file(tmp_path, "a.pdf|1-2\nb.pdf|2-3\n"), tmp_path / "o")
    with pymupdf.open(src) as s:
        for name, first in (("a.pdf", 0), ("b.pdf", 1)):
            with pymupdf.open(tmp_path / "o" / name) as part:
                assert len(part) == 2
                for k in range(2):
                    assert pixels(part[k]) == pixels(s[first + k]), (name, k)


def test_split_chapters_check_catches_a_lost_layer_state(tmp_path, monkeypatch):
    real_save = finish.save

    def bad_save(doc, out, **kw):                           # the old insert_pdf loss
        doc.xref_set_key(doc.pdf_catalog(), "OCProperties", "null")
        real_save(doc, out, **kw)

    monkeypatch.setattr(finish, "save", bad_save)
    src = layered_pdf(tmp_path / "src.pdf")
    with pytest.raises(finish.FinishError, match="page 1 .source p. 2. differs"):
        finish.split_chapters(src, spec_file(tmp_path, "ch.pdf|2-3\n"), tmp_path / "o")
    assert not (tmp_path / "o" / "ch.pdf").exists()


def test_split_chapters_tagged_pages(tmp_path):
    """The structure tree is dropped (it made a 33-page part 110 MB); its ActualText soft
    hyphens then extract as the "-" the page draws, which the check must accept."""
    src = layered_pdf(tmp_path / "src.pdf", tagged=True)
    with pymupdf.open(src) as s:
        assert "hy\xad" in s[2].get_text()
    finish.split_chapters(src, spec_file(tmp_path, "ch.pdf|2-3\n"), tmp_path / "o")
    with pymupdf.open(tmp_path / "o" / "ch.pdf") as part:
        assert part.xref_get_key(part.pdf_catalog(), "StructTreeRoot") == ("null", "null")
        assert "hy-" in part[1].get_text()


def test_split_chapters_document_info_is_only_the_first_bookmark(book, tmp_path):
    with pymupdf.open(book) as d:
        d.set_xml_metadata("<x:xmpmeta xmlns:x='adobe:ns:meta/'>A. Author</x:xmpmeta>")
        d.set_metadata({**d.metadata, "creationDate": "D:20181123072139",
                        "modDate": "D:20181123161817"})
        d.save(tmp_path / "xmp.pdf")
    finish.split_chapters(tmp_path / "xmp.pdf",
                          spec_file(tmp_path, "ch.pdf|3-6\nnone.pdf|9-10\n"), tmp_path / "o")
    with pymupdf.open(tmp_path / "o" / "none.pdf") as part:                # no bookmark
        assert {k: v for k, v in part.metadata.items() if v and k != "format"} == {}
    with pymupdf.open(tmp_path / "o" / "ch.pdf") as part:
        assert {k: v for k, v in part.metadata.items() if v and k != "format"} == {
            "title": "Chapter 1"}
        assert part.get_xml_metadata() == ""
        objects = [part.xref_object(x).encode() + (part.xref_stream(x) or b"")
                   for x in range(1, part.xref_length())]
        objects.append(part.pdf_trailer().encode())
    assert not [o for o in objects if b"A. Author" in o or b"20181123" in o]


def test_cli_split_chapters_from_bookmarks(book, tmp_path, capsys):
    spec = tmp_path / "parts.txt"
    assert cli.main(["split-chapters", str(book), "--from-bookmarks", "--level", "2",
                     "--write-spec", str(spec)]) == 0
    text = capsys.readouterr().out
    assert "06-2-1-only.pdf" in text and "10 pages in 6 files" in text
    assert "wrote the spec" in text and "no PDF written" in text and spec.exists()
    assert cli.main(["split-chapters", str(book), "--spec", str(spec), "--level", "2"]) == 1
    assert "--level N (1 or more) goes with --from-bookmarks" in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:                        # argparse: one or the other
        cli.main(["split-chapters", str(book), "--spec", str(spec), "--from-bookmarks"])
    assert e.value.code == 1


# --- --force and page labels -----------------------------------------------------------

@pytest.mark.parametrize("command", ["split-chapters", "set-metadata", "toc-bookmarks"])
def test_a_failed_check_keeps_the_earlier_file(book, tmp_path, monkeypatch, command):
    """--force replaces the output only after the new file passed its check."""
    out = tmp_path / "o" / "ch.pdf"
    out.parent.mkdir()
    out.write_bytes(b"the earlier good file")
    real_save = finish.save

    def bad_save(doc, target, **kw):
        doc[0].insert_image(pymupdf.Rect(0, 0, 50, 50), stream=png(shade=10))
        real_save(doc, target, **kw)

    monkeypatch.setattr(finish, "save", bad_save)
    with pytest.raises(finish.FinishError, match="differs|changed"):
        if command == "split-chapters":
            finish.split_chapters(book, spec_file(tmp_path, "ch.pdf|3-5\n"), out.parent, force=True)
        elif command == "set-metadata":
            finish.set_metadata(book, out, {"title": "New"}, force=True)
        else:
            finish.toc_bookmarks(book, spec_file(tmp_path, "1|f1|Page\n"), out, force=True)
    assert out.read_bytes() == b"the earlier good file"
    assert [p.name for p in out.parent.iterdir()] == ["ch.pdf"]     # no temporary file left


def test_split_chapters_keeps_each_parts_page_labels(book, tmp_path):
    with pymupdf.open(book) as d:
        d.xref_set_key(d.pdf_catalog(), "PageLabels",
                       r"<</Nums[0<</S/r>>3<</S/D>>7<</P(B\(1\)-)/S/D/St 5>>9<</P(End)>>]>>")
        d.save(tmp_path / "labels.pdf")
    want = [p.get_label() for p in pymupdf.open(tmp_path / "labels.pdf")]
    assert want[:8] == ["i", "ii", "iii", "1", "2", "3", "4", want[7]]
    spec = spec_file(tmp_path, "a.pdf|2-5\nb.pdf|6-7\nc.pdf|9-10\nd.pdf|10\n")
    finish.split_chapters(tmp_path / "labels.pdf", spec, tmp_path / "o")
    for name, first, last in (("a", 2, 5), ("b", 6, 7), ("c", 9, 10), ("d", 10, 10)):
        with pymupdf.open(tmp_path / "o" / f"{name}.pdf") as part:
            assert [p.get_label() for p in part] == want[first - 1:last], name


def test_split_chapters_says_when_the_form_definition_is_dropped(book, tmp_path, capsys):
    spec = spec_file(tmp_path, "a.pdf|1-2\n")
    assert finish.split_chapters(book, spec, tmp_path / "o")["form_dropped"] is False
    assert not finish.open_pdf(tmp_path / "o" / "a.pdf").get_page_labels()
    with pymupdf.open(book) as d:
        w = pymupdf.Widget()
        w.field_name, w.field_type = "name", pymupdf.PDF_WIDGET_TYPE_TEXT
        w.field_value, w.rect = "x", pymupdf.Rect(30, 100, 200, 120)
        d[0].add_widget(w)
        d.save(tmp_path / "form.pdf")
    assert cli.main(["split-chapters", str(tmp_path / "form.pdf"), "--spec", str(spec),
                     "-o", str(tmp_path / "f")]) == 0
    assert "form definition is not copied" in capsys.readouterr().out
