# SPDX-License-Identifier: AGPL-3.0-or-later
"""Merging identical page resources: what becomes one object, and what must stay apart."""

import io

import pymupdf
import pytest

pytest.importorskip("numpy")
from PIL import Image  # noqa: E402

from gpdf.pipeline import merge, ocr  # noqa: E402

from .test_finish import assert_same_renders, layered_pdf, pixels  # noqa: E402


def picture(shade):
    b = io.BytesIO()
    im = Image.new("RGBA", (40, 40), (shade, 90, 30, 255))
    im.putpixel((3, 3), (0, 0, 0, 0))                     # a real mask: two objects per image
    im.save(b, "PNG")
    return b.getvalue()


def own_copies(doc, page, shades=(200,)):
    """Give ``page`` its own copy of each picture, mask and all, as a merged book has."""
    for k, shade in enumerate(shades):
        with pymupdf.open() as one:
            p = one.new_page(width=40, height=40)
            p.insert_image(p.rect, stream=picture(shade))
            page.show_pdf_page(pymupdf.Rect(10 + 50 * k, 10, 50 + 50 * k, 50), one, 0)


def count(doc, subtype):
    return sum(doc.xref_get_key(x, "Subtype")[1] == subtype for x in range(1, doc.xref_length()))


def test_text_in_strings_is_not_a_reference():
    text = r"<</A 5 0 R/B(see 5 0 R \) (5 0 R) \\)/C[5 0 R 15 0 R 5 0 R]/D/N5/E<35203020>>>"
    assert merge.references(text) == [5, 5, 15, 5]
    assert merge.repoint(text, {5: 7}) == (
        r"<</A 7 0 R/B(see 5 0 R \) (5 0 R) \\)/C[7 0 R 15 0 R 7 0 R]/D/N5/E<35203020>>>")


def test_copies_of_fonts_and_images_become_one(tmp_path):
    doc = pymupdf.open()
    for n in range(6):
        page = doc.new_page(width=200, height=200)
        own_copies(doc, page, (200, 40))
        page.insert_text((20, 150), f"Page {n + 1}")
    doc.save(tmp_path / "src.pdf", garbage=1)
    with pymupdf.open(tmp_path / "src.pdf") as src:
        assert count(src, "/Image") == 24                 # 6 pages, 2 pictures and 2 masks each
        ocr.save(src, tmp_path / "out.pdf")
    with pymupdf.open(tmp_path / "out.pdf") as out, pymupdf.open(tmp_path / "src.pdf") as src:
        assert count(out, "/Image") == 3                  # the two masks are the same too
        packed = src.tobytes(garbage=4, deflate=True, use_objstms=1)
    assert_same_renders(tmp_path / "src.pdf", tmp_path / "out.pdf")
    # about as small as MuPDF's merge; two short content streams a page stay separate
    assert (tmp_path / "out.pdf").stat().st_size <= len(packed) + 6 * 2 * 100


def test_layers_that_look_alike_stay_apart(tmp_path):
    layered_pdf(tmp_path / "plain.pdf", tagged=True)
    with pymupdf.open(tmp_path / "plain.pdf") as doc:
        for page in doc:
            own_copies(doc, page)
        doc.save(tmp_path / "src.pdf")
    sizes = {}
    for name, flag in (("kept.pdf", None), ("merged.pdf", True)):
        with pymupdf.open(tmp_path / "src.pdf") as doc:
            ocr.save(doc, tmp_path / name, merge=flag)
        assert_same_renders(tmp_path / "src.pdf", tmp_path / name)
        with pymupdf.open(tmp_path / name) as out:
            sizes[name] = count(out, "/Image")
            assert sorted(v["on"] for v in out.get_ocgs().values()) == [False, True]
            assert out[2].get_text() == pymupdf.open(tmp_path / "src.pdf")[2].get_text()
    assert sizes == {"kept.pdf": 6, "merged.pdf": 2}      # by default a layered file is left


def test_fields_links_and_notes_that_look_alike_stay_apart(tmp_path):
    doc = pymupdf.open()
    for _ in range(3):
        page = doc.new_page(width=200, height=200)
        w = pymupdf.Widget()
        w.field_name, w.field_type = "same", pymupdf.PDF_WIDGET_TYPE_TEXT
        w.rect, w.field_value = pymupdf.Rect(20, 20, 120, 40), "value"
        page.add_widget(w)
        page.add_text_annot((150, 150), "the same note")
    for page in doc:
        page.insert_link({"kind": pymupdf.LINK_GOTO, "page": 1, "to": pymupdf.Point(0, 0),
                          "from": pymupdf.Rect(20, 60, 120, 80)})
    doc.save(tmp_path / "src.pdf")
    with pymupdf.open(tmp_path / "src.pdf") as src:
        ocr.save(src, tmp_path / "out.pdf")
    with pymupdf.open(tmp_path / "out.pdf") as out:
        assert len({w.xref for p in out for w in p.widgets()}) == 3
        assert len({a.xref for p in out for a in p.annots()}) == 3
        assert len({link["xref"] for p in out for link in p.get_links()}) == 3
        page = out[0]                                     # the widget needs its page alive
        first = page.first_widget
        first.field_value = "changed"
        first.update()
        other = out[1]
        assert other.first_widget.field_value == "value"
    assert_same_renders(tmp_path / "src.pdf", tmp_path / "out.pdf")


def test_resources_inherited_from_the_page_tree_are_merged(tmp_path):
    doc = pymupdf.open()
    for _ in range(3):
        own_copies(doc, doc.new_page(width=200, height=200))
    root = int(doc.xref_get_key(doc.pdf_catalog(), "Pages")[1].split()[0])
    kind, res = doc.xref_get_key(doc[0].xref, "Resources")
    doc.xref_set_key(root, "Resources", res)
    doc.xref_set_key(doc[0].xref, "Resources", "null")
    doc.save(tmp_path / "src.pdf")
    before = [pixels(p) for p in pymupdf.open(tmp_path / "src.pdf")]
    with pymupdf.open(tmp_path / "src.pdf") as src:
        got = merge.merge_duplicates(src)
        assert got["objects"] >= 4 and got["bytes"] > 0
        ocr.save(src, tmp_path / "out.pdf", merge=False)
    with pymupdf.open(tmp_path / "out.pdf") as out:
        assert count(out, "/Image") == 2 and [pixels(p) for p in out] == before
