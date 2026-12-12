# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finishing steps for a book PDF (gpdf-cli strip-text).

Every step writes a new file, never the source: through ``ocr.save`` (a temporary file in
the output's folder, reopened and checked, then renamed). Steps that must not touch the
page images compare every image stream of every page byte for byte before and after, and
write nothing if one changed. (An uncompressed stream is Flate-compressed on save: lossless, but
its raw bytes then differ from the source's.)
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf

from gpdf.pipeline.ocr import OcrError, parse_pages, save
from gpdf.pipeline.split import same_file

WITH_TEXT, ALL = "with-text", "all"


class FinishError(OcrError):
    pass


def image_hashes(doc, index) -> list[str]:
    """sha256 of every image stream page ``index`` (0-based) draws, in order."""
    return [hashlib.sha256(doc.xref_stream_raw(x)).hexdigest()
            for x, *_ in doc[index].get_images(full=True)]


def open_pdf(src) -> pymupdf.Document:
    src = Path(src)
    if not src.is_file():
        raise FinishError(f"no such file: {src}")
    try:
        doc = pymupdf.open(src)
    except Exception as e:
        raise FinishError(f"cannot open {src}: {e}") from None
    if not doc.is_pdf or doc.needs_pass:
        why = f"{src} is not a PDF" if not doc.is_pdf else f"{src} is password-protected"
        doc.close()
        raise FinishError(why)
    return doc


def check_output(src, out, force) -> None:
    """Refuse to write over the source, or over an existing file without ``force``."""
    if same_file(src, out):
        raise FinishError(f"{out} is the source file")
    if Path(out).exists() and not force:
        raise FinishError(f"{out} already exists (pass --force to replace it)")


def select_pages(doc, spec) -> list[int]:
    """0-based pages: ``with-text`` (every page with words), ``all``, or a 1-based range."""
    if spec == WITH_TEXT:
        return [p.number for p in doc if p.get_text("words")]
    if spec == ALL:
        return list(range(len(doc)))
    return parse_pages(spec, len(doc))


def strip_page_text(doc, index) -> None:
    """Remove every text object of page ``index``; images and vector art are kept.
    Redacted in the unrotated frame, past the page edges (OCR words can sit just
    outside them)."""
    page = doc[index]
    rot = page.rotation
    page.set_rotation(0)
    m = page.mediabox
    page.add_redact_annot(pymupdf.Rect(m.x0 - 2000, m.y0 - 2000, m.x1 + 2000, m.y1 + 2000))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    page.set_rotation(rot)


def strip_pages(doc, indices) -> None:
    """Strip the text of ``indices`` in place; raise (doc left half-done) if an image
    stream changed or text is left."""
    before = {i: image_hashes(doc, i) for i in indices}
    for i in indices:
        strip_page_text(doc, i)
    for i in indices:
        if image_hashes(doc, i) != before[i]:
            raise FinishError(f"an image stream changed on page {i + 1}: nothing written")
        if doc[i].get_text("words"):
            raise FinishError(f"text is left on page {i + 1}: nothing written")


def strip_text(src, out, pages=WITH_TEXT, force=False) -> dict:
    """Write ``out``: ``src`` without the text layer of ``pages`` (so `gpdf-cli ocr` can
    redo a poor OCR layer). Returns {"pages": [1-based], "output": str}."""
    src, out = Path(src), Path(out)
    check_output(src, out, force)
    doc = open_pdf(src)
    try:
        indices = select_pages(doc, pages)
        if not indices:
            raise FinishError("no page to strip (no page has text)" if pages == WITH_TEXT
                              else "no page selected")
        strip_pages(doc, indices)
        save(doc, out)
    finally:
        doc.close()
    return {"pages": [i + 1 for i in indices], "output": str(out)}
