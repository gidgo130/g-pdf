# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli finishing steps: strip-text."""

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
