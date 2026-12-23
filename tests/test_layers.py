# SPDX-License-Identifier: AGPL-3.0-or-later
"""Layers (optional content) keep their state when pages are copied, restored, extracted
or inserted (REVIEW_REPORT.md #22). Every page is compared by its render."""

import pymupdf
import pytest

from gpdf import layers
from gpdf.core import textedit
from gpdf.core.document import PdfDocument, PdfEditError

HIDDEN, SHOWN = pymupdf.Rect(40, 150, 260, 250), pymupdf.Rect(40, 260, 260, 280)


def add_form(doc, body, resources="", extra=""):
    x = doc.get_new_xref()
    doc.update_object(x, f"<</Type/XObject/Subtype/Form/BBox[0 0 300 400]{extra}"
                         f"/Resources<<{resources}>>>>")
    doc.update_stream(x, body.encode(), new=1)
    return x


def layered_pdf(path, name="mark", pages=4, base_off=False, indirect=False):
    """Pages that use a hidden layer in every way a page can: 1 page content; 2 a form
    XObject inside a form XObject; 3 an annotation, by its own /OC and by its appearance;
    4 a membership dict (hidden when both layers are off). Page 1 also shows a layer."""
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page(width=300, height=400).insert_text((40, 60), f"{name} page {i + 1}")
    off, on = doc.add_ocg(f"{name} off", on=False), doc.add_ocg(f"{name} on")
    off2, unused = doc.add_ocg(f"{name} off 2", on=False), doc.add_ocg(f"{name} unused")
    doc[0].draw_rect(HIDDEN, fill=(0, 0, 0), oc=off)
    doc[0].draw_rect(SHOWN, fill=(0, 0, 1), oc=on)
    if pages > 1:
        inner = add_form(doc, "/OC /L BDC 40 150 220 100 re f EMC", f"/Properties<</L {off} 0 R>>")
        whole = add_form(doc, "40 20 220 50 re f", extra=f"/OC {off2} 0 R")
        outer = add_form(doc, "/In Do /Wh Do", f"/XObject<</In {inner} 0 R/Wh {whole} 0 R>>")
        page = doc[1]
        page.clean_contents()
        doc.xref_set_key(page.xref, "Resources/XObject", f"<</Fx {outer} 0 R>>")
        x = page.get_contents()[0]
        doc.update_stream(x, doc.xref_stream(x) + b"\nq /Fx Do Q\n")
    if pages > 2:
        for k in range(2):
            a = doc[2].add_rect_annot(pymupdf.Rect(40, 100 + 120 * k, 260, 200 + 120 * k))
            a.set_colors(fill=(0, 0, 0))
            a.update()
            if k:
                doc.xref_set_key(a.xref, "OC", f"{off} 0 R")
            else:
                ap = int(doc.xref_get_key(a.xref, "AP/N")[1].split()[0])
                doc.xref_set_key(ap, "Resources", f"<</Properties<</L {off2} 0 R>>>>")
                doc.update_stream(ap, b"/OC /L BDC " + doc.xref_stream(ap) + b" EMC")
    if pages > 3:
        both = doc.get_new_xref()
        doc.update_object(both, f"<</Type/OCMD/P/AnyOn/OCGs[{off} 0 R {off2} 0 R]>>")
        doc[3].draw_rect(HIDDEN, fill=(0, 0, 0), oc=both)
    cat = doc.pdf_catalog()
    order = f"[[(Group){off} 0 R[{on} 0 R]]{off2} 0 R {unused} 0 R]"
    config = (f"<</BaseState/OFF/ON[{on} 0 R {unused} 0 R]/Order{order}>>" if base_off else
              f"<</OFF[{off} 0 R {off2} 0 R]/Order{order}/Locked[{off} 0 R {unused} 0 R]"
              f"/RBGroups[[{off} 0 R {on} 0 R]]"
              f"/AS[<</Event/Print/Category[/Print]/OCGs[{off} 0 R {unused} 0 R]>>]>>")
    ocgs = f"[{off} 0 R {on} 0 R {off2} 0 R {unused} 0 R]"
    if indirect:
        refs = []
        for text in (ocgs, config):
            refs.append(doc.get_new_xref())
            doc.update_object(refs[-1], text)
        ocgs, config = (f" {x} 0 R" for x in refs)
        whole = doc.get_new_xref()
        doc.update_object(whole, f"<</OCGs{ocgs}/D{config}>>")
        doc.xref_set_key(cat, "OCProperties", f"{whole} 0 R")
    else:
        doc.xref_set_key(cat, "OCProperties", f"<</OCGs{ocgs}/D{config}>>")
    doc.save(path, garbage=1)
    doc.close()
    return path


def looks(raw):
    return [p.get_pixmap(dpi=40).samples for p in raw]


def states(raw):
    return sorted((o["name"], o["on"]) for o in raw.get_ocgs().values())


def check(doc, want, tmp_path, step):
    """The open document and the file it saves both look like ``want``."""
    assert looks(doc.raw) == want, step
    out = tmp_path / "check.pdf"
    out.write_bytes(doc.raw.tobytes(garbage=1))
    with pymupdf.open(out) as saved:
        assert not saved.is_repaired and looks(saved) == want, step


@pytest.fixture(params=["plain", "base-off", "indirect"])
def src(request, tmp_path):
    return layered_pdf(tmp_path / "src.pdf", base_off=request.param == "base-off",
                       indirect=request.param == "indirect")


@pytest.fixture
def doc(qapp, src):
    d = PdfDocument(src)
    yield d
    d.close()


def test_the_fixture_hides_what_it_should(src):
    with pymupdf.open(src) as raw:
        for i, page in enumerate(raw):
            pix = page.get_pixmap(dpi=72)
            assert pix.pixel(150, 200) == pix.pixel(150, 350) == (255, 255, 255), i
        assert raw[0].get_pixmap(dpi=72).pixel(150, 270) == (0, 0, 255)
        raw.xref_set_key(raw.pdf_catalog(), "OCProperties", "null")
        bare = looks(pymupdf.open("pdf", raw.tobytes()))
        assert all(a != b for a, b in zip(looks(raw), bare))    # each page hides something


@pytest.mark.parametrize("index", range(4))
def test_edit_undo_redo_and_a_failed_edit(doc, tmp_path, index):
    start, listed = looks(doc.raw), states(doc.raw)
    textedit.add_text(doc, index, 40, 90, "note")
    edited = looks(doc.raw)
    for step in ("undo", "redo", "undo", "redo"):
        assert getattr(doc, step)()
        check(doc, start if step == "undo" else edited, tmp_path, step)
    doc.undo()

    def fail(page):
        page.insert_text((40, 120), "half done")
        raise PdfEditError("no")

    with pytest.raises(PdfEditError):
        doc.edit_page(index, "Fail", fail)
    check(doc, start, tmp_path, "failed edit")
    assert states(doc.raw) == listed                    # no copies in the layer list


def test_ocr_style_replacement_and_undo(doc, tmp_path):
    start = looks(doc.raw)
    new = pymupdf.open()
    new.new_page(width=300, height=400).insert_text((40, 60), "read")
    doc.replace_page_bytes(1, "OCR page", new.tobytes())
    doc.undo()
    check(doc, start, tmp_path, "undo")


def test_duplicate_uses_the_same_layers(doc, tmp_path):
    a, b, c, d = looks(doc.raw)
    listed = states(doc.raw)
    doc.duplicate_pages([0, 1, 3])
    check(doc, [a, b, c, d, a, b, d], tmp_path, "duplicate")
    assert states(doc.raw) == listed
    with pymupdf.open("pdf", doc.raw.tobytes()) as other:       # switch the layer on
        num = {o["name"]: x for x, o in other.get_ocgs().items()}
        other.set_layer(-1, on=[num["mark off"]], off=[num["mark off 2"]])
        with pymupdf.open("pdf", other.tobytes()) as switched:
            now = looks(switched)
    assert now[0] == now[4] != a                                # it is one layer


@pytest.mark.parametrize("pages", [[0], [1], [2], [3], [0, 2, 3], [0, 1, 2, 3]])
def test_extract(doc, src, tmp_path, pages):
    out = tmp_path / "part.pdf"
    want = [looks(doc.raw)[i] for i in pages]
    doc.extract_pages(pages, out)
    with pymupdf.open(out) as part:
        assert looks(part) == want
        assert all(on == (n == "mark on") for n, on in states(part))
        assert len(set(states(part))) == len(states(part))  # one of each, however many runs
        assert "mark unused" not in dict(states(part))
    assert looks(doc.raw) == looks(pymupdf.open(src))


@pytest.mark.parametrize("target", ["none", "same names", "base-off"])
@pytest.mark.parametrize("how", ["file", "pages"])
def test_insert_from_another_file(doc, src, tmp_path, target, how):
    """The other file's layers join as new ones and look as they do there."""
    if target == "none":
        with pymupdf.open() as plain:
            for i in range(2):
                plain.new_page(width=300, height=400).insert_text((40, 60), f"plain {i}")
            plain.save(tmp_path / "to.pdf")
    else:
        layered_pdf(tmp_path / "to.pdf", pages=2, base_off=target == "base-off")
    to = PdfDocument(tmp_path / "to.pdf")
    try:
        x, y = looks(to.raw)
        before = states(to.raw)
        new = looks(doc.raw)
        catalog = to.raw.xref_get_key(to.raw.pdf_catalog(), "OCProperties")
        if how == "file":
            to.insert_file(src, 1)
        else:
            to.insert_pages_from(doc, range(4), 1)
        check(to, [x, *new, y], tmp_path, "insert")
        listed = states(to.raw)
        assert len(listed) == len(before) + 3           # not the unused one
        textedit.add_text(to, 1, 40, 90, "note")        # a later step on an inserted page
        edited = looks(to.raw)
        to.undo()
        check(to, [x, *new, y], tmp_path, "undo edit")
        to.undo()
        check(to, [x, y], tmp_path, "undo insert")
        assert states(to.raw) == before
        assert to.raw.xref_get_key(to.raw.pdf_catalog(), "OCProperties") == catalog
        to.redo()
        check(to, [x, *new, y], tmp_path, "redo insert")
        to.redo()
        check(to, edited, tmp_path, "redo edit")
        assert states(to.raw) == listed
    finally:
        to.close()


def test_the_rest_of_the_configuration_comes_along(qapp, tmp_path):
    doc = PdfDocument(layered_pdf(tmp_path / "src.pdf"))
    try:
        doc.extract_pages([0], tmp_path / "part.pdf")
    finally:
        doc.close()
    with pymupdf.open(tmp_path / "part.pdf") as part:
        num = {o["name"]: x for x, o in part.get_ocgs().items()}
        off, on = f"{num['mark off']} 0 R", f"{num['mark on']} 0 R"
        cat = part.pdf_catalog()
        props = int(part.xref_get_key(cat, "OCProperties")[1].split()[0])

        def got(key):
            return part.xref_get_key(props, f"D/{key}")[1]

        assert got("Locked") == f"[{off}]"
        assert got("RBGroups") == f"[[{off} {on}]]"
        assert got("AS") == f"[<</Event/Print/Category[/Print]/OCGs[{off}]>>]"
        assert got("Order") == f"[[(Group){off}[{on}]]]"


def test_an_intent_the_target_does_not_name_stays_hidden(qapp, tmp_path):
    """A layer with /Intent /Design hidden by a file that names Design: other viewers ignore
    such a layer, and show it, in a file that names only View."""
    path = layered_pdf(tmp_path / "src.pdf", pages=1)
    with pymupdf.open(path) as raw:
        off = next(x for x, o in raw.get_ocgs().items() if o["name"] == "mark off")
        raw.xref_set_key(off, "Intent", "/Design")
        raw.xref_set_key(raw.pdf_catalog(), "OCProperties/D/Intent", "[/View/Design]")
        raw.save(tmp_path / "design.pdf")
    with pymupdf.open(tmp_path / "design.pdf") as raw:
        want = looks(raw)
    layered_pdf(tmp_path / "to.pdf", name="to", pages=1)
    to = PdfDocument(tmp_path / "to.pdf")
    try:
        first = looks(to.raw)
        to.insert_file(tmp_path / "design.pdf", 1)
        check(to, first + want, tmp_path, "insert")
        new = next(x for x, o in to.raw.get_ocgs().items() if o["name"] == "mark off")
        assert to.raw.xref_get_key(new, "Intent")[1] == "/View"
    finally:
        to.close()


def test_a_file_without_layers_takes_the_plain_path(qapp, make_pdf, tmp_path, monkeypatch):
    path = make_pdf()

    def run():
        doc = PdfDocument(path)
        try:
            doc.raw.set_metadata({})
            doc.duplicate_pages([0, 2])
            textedit.add_text(doc, 1, 72, 120, "note")
            doc.undo()
            doc.insert_file(path, 0)
            assert not layers.has_layers(doc.raw)
            return doc.raw.tobytes(garbage=1, no_new_id=True)
        finally:
            doc.close()

    now = run()
    monkeypatch.setattr(layers, "insert_pages",
                        lambda dst, src, same=None, **kw: dst.insert_pdf(src, **kw) or {})
    assert run() == now
