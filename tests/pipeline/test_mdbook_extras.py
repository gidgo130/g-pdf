# SPDX-License-Identifier: AGPL-3.0-or-later
"""Restoring text a math-export page left out (md-assemble's restore step), on synthetic
pages: a missing layer sentence that Tesseract reads on the page comes back; one it does not
read is hidden text, never restored; a trusted layer needs no Tesseract; running heads, table
rows and number lists are not prose; the page's own banner drops come back first; Tesseract
reads each page once."""

import collections

import pymupdf

from gpdf.pipeline import tesseract
from gpdf.pipeline.mdbook import extras

KEPT = "The gardeners planted seven rows of tomatoes beside the northern fence before the rain."
LOST = "Every morning the baker counted loaves and wrote the totals inside a small green notebook."


def page_with(*paras):
    doc = pymupdf.open()
    pg = doc.new_page(width=612, height=792)
    y = 60
    for p in paras:
        pg.insert_textbox(pymupdf.Rect(60, y, 552, y + 80), p, fontsize=11)
        y += 100
    return doc, pg


def everything(page):
    """A stand-in for Tesseract that reads the whole layer: everything is printed."""
    return extras.triples(page.get_text())


def nothing(page):
    return collections.Counter()


def test_missing_sentence_read_on_the_image_is_restored():
    doc, pg = page_with(KEPT + " " + LOST)
    banners, blocks, recall = extras.page_extras(pg, KEPT, [], seen=everything)
    assert banners == [] and blocks == [LOST]
    assert recall < 0.6


def test_layer_text_not_on_the_image_is_hidden_text():
    doc, pg = page_with(KEPT + " " + LOST)
    hidden = []
    _, blocks, _ = extras.page_extras(pg, KEPT, [], seen=nothing, rejected=hidden)
    assert blocks == [] and hidden == [LOST]


def test_trusted_layer_needs_no_tesseract():
    doc, pg = page_with(KEPT + " " + LOST)
    _, blocks, _ = extras.page_extras(pg, KEPT, [], seen=None, trusted=True)
    assert blocks == [LOST]


def test_text_on_the_page_or_the_next_is_not_restored():
    doc, pg = page_with(KEPT + " " + LOST)
    assert extras.page_extras(pg, KEPT + "\n" + LOST, [], seen=everything)[1] == []
    assert extras.page_extras(pg, KEPT, [], context=LOST, seen=everything)[1] == []


def test_running_heads_tables_and_numbers_are_not_prose():
    head = "Every morning the baker counted loaves and wrote the totals inside a small notebook."
    flags = [{"type": "dropped", "what": "running_head", "text": head}]
    doc, pg = page_with(KEPT, LOST)
    assert extras.page_extras(pg, KEPT, [], seen=everything)[1] == [LOST]     # control
    assert extras.page_extras(pg, KEPT, flags, seen=everything)[1] == []
    row = "Station | Loaves baked | Loaves sold | Totals kept in the notebook | Remarks."
    nums = "Totals 12 14 16 18 20 22 24 26 for the bakery loaves counted this morning."
    doc, pg = page_with(KEPT, row, nums)
    assert extras.page_extras(pg, KEPT, [], seen=everything)[1] == []


def test_a_short_caption_is_restored():
    cap = "Figure 2.4 Loaves per morning."
    doc, pg = page_with(KEPT, cap)
    assert extras.page_extras(pg, KEPT, [], seen=everything)[1] == [cap]


def test_banner_drops_come_back_unless_the_page_has_them():
    flags = [{"type": "dropped", "what": "banner", "text": "PART NUMBER  REV  DATE"}]
    doc, pg = page_with(KEPT)
    assert extras.page_extras(pg, KEPT, flags, seen=everything)[0] == ["PART NUMBER REV DATE"]
    assert extras.page_extras(pg, KEPT + "\nPART NUMBER REV DATE", flags, seen=everything)[0] == []
    assert extras.banner_check(KEPT, flags) == ["PART NUMBER  REV  DATE"]
    assert extras.banner_check(KEPT + " part number rev date", flags) == []


def test_image_text_reads_each_page_once(monkeypatch):
    calls = []

    def fake(t, image, lang, dpi):
        calls.append((lang, dpi))
        return LOST
    monkeypatch.setattr(tesseract, "recognize_text", fake)
    doc, pg = page_with(KEPT)
    seen = extras.ImageText(tesseract.Tesseract("tesseract", "5.3.0", "", ["spa"]), "spa")
    assert seen(pg) == extras.triples(LOST)
    assert seen.text(pg) == LOST
    assert calls == [("spa", 300)]


def test_tesseract_language_of_a_book():
    assert extras.tess_lang("es") == "spa" and extras.tess_lang("en") == "eng"
    assert extras.tess_lang("eng+spa") == "eng+spa"

