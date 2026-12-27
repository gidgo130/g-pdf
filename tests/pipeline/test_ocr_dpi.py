# SPDX-License-Identifier: AGPL-3.0-or-later
"""The resolution the OCR step reads a page at: the sharpest of the page-sized images."""

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PIL")
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402

from gpdf.pipeline import ocr  # noqa: E402

from . import synth  # noqa: E402


def text_page(doc, background=None, logo=False):
    """A 300 dpi 1-bit text page; ``background`` (h, w) puts a white image of that size
    under it, over the whole page (the background of a layered scan after whitening)."""
    dark, *_ = synth.typeset(synth.spanish_lines(1))
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    if background:
        synth.put_image(page, synth.grey8(doc, np.full(background, 255, np.uint8)))
    synth.put_image(page, synth.g4(doc, synth.to_black(dark)))
    if logo:                                 # a small, very sharp picture in a corner
        grey = np.full((400, 400), 90, np.uint8)
        synth.put_image(page, synth.grey8(doc, grey), pymupdf.Rect(10, 10, 34, 34))
    return page


def test_white_background_does_not_set_the_resolution():
    doc = pymupdf.open()
    page = text_page(doc, background=(1, 1))
    assert ocr.source_dpi(page) == synth.OCR_DPI
    _, d, _, ink = ocr.render(page, ocr.source_dpi(page))
    assert d == synth.OCR_DPI and ink > ocr.BLANK_INK       # was read as a blank page


def test_low_resolution_background_under_a_sharp_layer():
    doc = pymupdf.open()
    h, w = round(synth.OCR_H / 72 * 100), round(synth.OCR_W / 72 * 100)
    assert ocr.source_dpi(text_page(doc, background=(h, w))) == synth.OCR_DPI


def test_small_sharp_picture_does_not_win():
    doc = pymupdf.open()
    assert ocr.source_dpi(text_page(doc, logo=True)) == synth.OCR_DPI


def test_one_pixel_image_alone_is_a_blank_page_not_an_error():
    doc = pymupdf.open()
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    synth.put_image(page, synth.grey8(doc, np.full((1, 1), 255, np.uint8)))
    d = ocr.source_dpi(page)
    assert d >= 1
    assert ocr.render(page, d)[3] < ocr.BLANK_INK
