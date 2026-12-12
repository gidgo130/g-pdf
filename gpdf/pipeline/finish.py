# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finishing steps for a book PDF (gpdf-cli strip-text, set-metadata).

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
META_FIELDS = ("title", "author", "subject", "keywords", "creator", "producer")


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


def decoded_images(doc) -> list[list[str]]:
    """Per page, sha256 of every decoded image stream (equal across a lossless re-save)."""
    return [[hashlib.sha256(doc.xref_stream(x) or b"").hexdigest()
             for x, *_ in p.get_images(full=True)] for p in doc]


def check_same_images(src_doc, out) -> None:
    """Raise unless ``out`` has the source's page count and the same decoded images."""
    with pymupdf.open(out) as new:
        if len(new) != len(src_doc):
            raise FinishError(f"the written file has {len(new)} pages, expected {len(src_doc)}")
        if decoded_images(new) != decoded_images(src_doc):
            raise FinishError("an image changed in the written file")


def save_checked(doc, src, out) -> None:
    """Save ``doc`` to ``out`` and check its images against the source file ``src``.
    A failed check removes ``out``."""
    save(doc, out)
    with pymupdf.open(src) as ref:
        try:
            check_same_images(ref, out)
        except FinishError:
            Path(out).unlink(missing_ok=True)
            raise


def set_metadata(src, out, fields, clear_dates=False, force=False) -> dict:
    """Write ``out``: ``src`` with the document-info ``fields`` given (title, author, subject,
    keywords, creator, producer; None = keep) and, with ``clear_dates``, no creation or
    modification date. XMP metadata is not changed;
    the result says whether the file has any."""
    src, out = Path(src), Path(out)
    bad = sorted(set(fields) - set(META_FIELDS))
    if bad:
        raise FinishError(f"unknown metadata field(s): {', '.join(bad)}")
    change = {k: v for k, v in fields.items() if v is not None}
    if not change and not clear_dates:
        raise FinishError("nothing to change (give a field or --clear-dates)")
    check_output(src, out, force)
    doc = open_pdf(src)
    try:
        meta = {k: v for k, v in (doc.metadata or {}).items()
                if k in META_FIELDS + ("creationDate", "modDate")}
        meta.update(change)
        if clear_dates:
            meta.update(creationDate="", modDate="")
        doc.set_metadata(meta)
        xmp = bool(doc.get_xml_metadata().strip())
        save_checked(doc, src, out)
    finally:
        doc.close()
    return {"metadata": meta, "changed": sorted(change) + (["dates"] if clear_dates else []),
            "xmp": xmp, "output": str(out)}
