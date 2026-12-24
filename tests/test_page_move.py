# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moving pages changes their order and nothing else (REVIEW_REPORT.md #21): the form, the
attachments, page labels, XMP, layers, tags, bookmarks, links and viewer settings stay."""

import re

import pymupdf
import pytest

from gpdf.core.document import PdfDocument

XMP = "<x:xmpmeta xmlns:x='adobe:ns:meta/'>made up</x:xmpmeta>"


def rich_pdf(path):
    """Five pages with one of everything the catalog can hold; the page tree has two
    levels, and pages 4-5 inherit their size and rotation from their branch."""
    doc = pymupdf.open()
    for i in range(5):
        doc.new_page(width=300, height=400).insert_text((40, 60), f"page {i + 1}", fontsize=20)
    for i, name in ((1, "town"), (3, "total")):
        w = pymupdf.Widget()
        w.field_name, w.field_type = name, pymupdf.PDF_WIDGET_TYPE_TEXT
        w.field_value, w.rect = f"{name} value", pymupdf.Rect(40, 100, 200, 120)
        doc[i].add_widget(w)
    doc.embfile_add("notes.txt", b"attached")
    doc.set_xml_metadata(XMP)
    ocg = doc.add_ocg("draft mark", on=False)
    for page in doc:
        page.draw_rect(pymupdf.Rect(40, 200, 260, 380), fill=(0, 0, 0), oc=ocg)
    doc.set_toc([[1, "One", 1], [2, "Two", 2], [1, "Four", 4]])
    doc[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(40, 140, 100, 160),
                        "page": 3, "to": pymupdf.Point(0, 0)})
    cat, p = doc.pdf_catalog(), [doc.page_xref(i) for i in range(5)]
    root = int(doc.xref_get_key(cat, "Pages")[1].split()[0])
    left, right, names, tags = (doc.get_new_xref() for _ in range(4))
    doc.update_object(left, f"<</Type/Pages/Parent {root} 0 R/Count 3"
                            f"/Kids[{p[0]} 0 R {p[1]} 0 R {p[2]} 0 R]>>")
    doc.update_object(right, f"<</Type/Pages/Parent {root} 0 R/Count 2/Rotate 90"
                             f"/MediaBox[0 0 250 350]/Kids[{p[3]} 0 R {p[4]} 0 R]>>")
    doc.update_object(root, f"<</Type/Pages/Count 5/Kids[{left} 0 R {right} 0 R]>>")
    for i, x in enumerate(p):
        doc.xref_set_key(x, "Parent", f"{left if i < 3 else right} 0 R")
        if i > 2:
            doc.xref_set_key(x, "MediaBox", "null")
            doc.xref_set_key(x, "Rotate", "null")
    doc.update_object(names, f"<</Names[(sec4)[{p[3]} 0 R/Fit]]>>")
    doc.xref_set_key(cat, "Names/Dests", f"{names} 0 R")
    doc.update_object(tags, "<</Type/StructTreeRoot/K[]>>")
    kid = doc.get_new_xref()
    doc.update_object(kid, f"<</Type/StructElem/S/P/P {tags} 0 R/Pg {p[3]} 0 R/K 0>>")
    doc.xref_set_key(tags, "K", f"[{kid} 0 R]")
    doc[1].insert_link({"kind": pymupdf.LINK_NAMED, "from": pymupdf.Rect(40, 140, 100, 160),
                        "name": "sec4", "nameddest": "sec4"})
    for key, value in (
            ("StructTreeRoot", f"{tags} 0 R"), ("MarkInfo", "<</Marked true>>"),
            ("Lang", "(en-US)"), ("PageLayout", "/TwoPageRight"),
            ("ViewerPreferences", "<</DisplayDocTitle true>>"),
            ("OpenAction", f"[{p[2]} 0 R/Fit]"),
            ("PageLabels", "<</Nums[0<</S/r>>2<</S/D/P(A-)/St 7>>]>>")):
        doc.xref_set_key(cat, key, value)
    doc.save(path)
    doc.close()
    return path


def state(raw):
    """Everything that must follow the pages, with page numbers as page texts."""
    if hasattr(raw, "_resolved_names"):
        del raw._resolved_names
    text = [re.search(r"page \d", p.get_text())[0] for p in raw]
    cat = raw.pdf_catalog()
    return {
        "catalog": {k: raw.xref_get_key(cat, k) for k in raw.xref_get_keys(cat)},
        "fields": sorted((w.field_name, w.field_value, text[p.number])
                         for p in raw for w in p.widgets()),
        "form": raw.is_form_pdf,
        "attached": {n: raw.embfile_get(n) for n in raw.embfile_names()},
        "xmp": raw.get_xml_metadata(),
        "layers": sorted((o["name"], o["on"]) for o in raw.get_ocgs().values()),
        "toc": [(lvl, title, text[n - 1]) for lvl, title, n in raw.get_toc()],
        "links": sorted((text[p.number], link["kind"], text[link["page"]])
                        for p in raw for link in p.get_links()),
        "names": {k: text[v["page"]] for k, v in raw.resolve_names().items()},
        "tags": [raw.xref_object(x) for x in range(1, raw.xref_length())
                 if raw.xref_get_key(x, "Type")[1] in ("/StructElem", "/StructTreeRoot")],
        "looks": {t: (tuple(p.rect), p.rotation, p.get_pixmap(dpi=30).samples)
                  for t, p in zip(text, raw)},
    }


def order(raw):
    return [int(re.search(r"page (\d)", p.get_text())[1]) for p in raw]


@pytest.mark.parametrize("pages, dest, want", [
    ([0], 3, [2, 3, 1, 4, 5]), ([3, 4], 0, [4, 5, 1, 2, 3]), ([1], 5, [1, 3, 4, 5, 2])])
def test_a_move_changes_only_the_order(qapp, tmp_path, pages, dest, want):
    doc = PdfDocument(rich_pdf(tmp_path / "rich.pdf"))
    try:
        before = state(doc.raw)
        assert before["form"] and before["attached"] and before["toc"]    # fixture sanity
        assert before["layers"] == [("draft mark", False)]
        for name, step, pages_now in (
                ("move", lambda: doc.move_pages(pages, dest), want),
                ("undo", doc.undo, [1, 2, 3, 4, 5]), ("redo", doc.redo, want)):
            step()
            assert order(doc.raw) == pages_now, name
            assert state(doc.raw) == before, name
            out = tmp_path / f"{name}.pdf"
            doc.save_as(out)
            with pymupdf.open(out) as saved:
                assert not saved.is_repaired, name
                assert order(saved) == pages_now, name
                assert state(saved) == before, name
    finally:
        doc.close()


def test_page_labels_stay_with_the_position(qapp, tmp_path):
    """Like delete and insert: the numbering runs on in order, a moved page takes the label
    of its new place."""
    doc = PdfDocument(rich_pdf(tmp_path / "rich.pdf"))
    try:
        labels = [p.get_label() for p in doc.raw]
        assert labels == ["i", "ii", "A-7", "A-8", "A-9"]
        doc.move_pages([0], 3)
        assert [p.get_label() for p in doc.raw] == labels
    finally:
        doc.close()


def test_a_move_keeps_page_objects_and_tokens(qapp, tmp_path):
    doc = PdfDocument(rich_pdf(tmp_path / "rich.pdf"))
    try:
        tokens = [doc.page_token(i) for i in range(5)]
        doc.move_pages([4], 0)
        assert [doc.page_token(i) for i in range(5)] == [tokens[4], *tokens[:4]]
        doc.delete_pages([0])
        doc.undo()
        doc.undo()
        assert [doc.page_token(i) for i in range(5)] == tokens
    finally:
        doc.close()


@pytest.mark.parametrize("gone", [[0], [2], [3], [4], [1, 2], [2, 3], [3, 4], [0, 1, 2]])
def test_undoing_a_delete_keeps_size_and_rotation(qapp, tmp_path, gone):
    """#34: pages 4-5 inherit both from their branch of the page tree, page 3 has no
    /Rotate at all; undo may put any of them back under the other branch."""
    doc = PdfDocument(rich_pdf(tmp_path / "in.pdf"))
    try:
        before = state(doc.raw)
        for _ in range(2):  # and again after a redo
            doc.delete_pages(gone)
            doc.undo()
            assert state(doc.raw) == before
        doc.save_as(tmp_path / "out.pdf")
    finally:
        doc.close()
    with pymupdf.open(tmp_path / "out.pdf") as out:
        assert state(out)["looks"] == before["looks"]


def test_undoing_a_delete_gives_a_page_no_crop_box_from_another_branch(qapp, tmp_path):
    """A page without a /CropBox must not take the one of the branch it comes back to."""
    path = rich_pdf(tmp_path / "in.pdf")
    with pymupdf.open(path) as raw:
        branch = int(raw.xref_get_key(raw.page_xref(3), "Parent")[1].split()[0])
        raw.xref_set_key(branch, "CropBox", "[10 10 100 100]")
        raw.saveIncr()
    doc = PdfDocument(path)
    try:
        before = [(tuple(p.rect), p.rotation) for p in doc.raw]
        doc.delete_pages([2])
        doc.undo()
        assert [(tuple(p.rect), p.rotation) for p in doc.raw] == before
    finally:
        doc.close()


@pytest.mark.parametrize("gone", [[0], [2], [1, 2], [0, 1, 2, 3]])
def test_undoing_a_delete_keeps_page_labels_in_a_tree(qapp, tmp_path, gone):
    """#38: MuPDF shifts the label ranges on delete and on insert, and the two don't cancel
    out. Here the ranges are in objects of their own."""
    path = rich_pdf(tmp_path / "in.pdf")
    with pymupdf.open(path) as raw:
        top, kid = raw.get_new_xref(), raw.get_new_xref()
        raw.update_object(top, f"<</Kids[{kid} 0 R]>>")
        raw.update_object(kid, "<</Limits[0 2]/Nums[0<</S/r>>2<</S/D/P(A-)/St 7>>]>>")
        raw.xref_set_key(raw.pdf_catalog(), "PageLabels", f"{top} 0 R")
        raw.saveIncr()
    doc = PdfDocument(path)
    try:
        def labels():
            return [p.get_label() for p in doc.raw]
        assert labels() == ["i", "ii", "A-7", "A-8", "A-9"]
        doc.delete_pages(gone)
        less = labels()
        doc.undo()
        assert labels() == ["i", "ii", "A-7", "A-8", "A-9"]
        doc.redo()
        assert labels() == less
        doc.undo()
        assert labels() == ["i", "ii", "A-7", "A-8", "A-9"]
    finally:
        doc.close()
