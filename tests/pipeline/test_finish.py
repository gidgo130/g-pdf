# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli finishing steps: strip-text, set-metadata."""

import hashlib
import io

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
    assert finish.set_metadata(tmp_path / "in.pdf", out, {}, clear_dates=True)["changed"] == ["dates"]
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
