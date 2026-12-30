# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli jbig2: store the 1-bit scans of a PDF as lossless JBIG2, about half the size of
CCITT G4 on clean 600 dpi print, with every pixel the same.

The encoder is g-pdf's own, written from the standard (ITU-T T.88): each image is one
generic region, arithmetic-coded with template 0 and typical prediction (a row equal to
the one above costs one decision). That mode is lossless by definition. The symbol modes,
which swap look-alike letters for one another, are not implemented.

An image is replaced only when it gets smaller. Left as they are, and listed: masks,
images with a mask, a /Decode array or a colour space other than DeviceGray, and images
that already are JBIG2. The written file is compared with the source before it is put in
place: every image pixel for pixel, a rendering of every page, the text, bookmarks, page
labels, links and metadata. MuPDF is the decoder that judges; the tests ask PDFium too.
"""

from __future__ import annotations

import os
import struct
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pymupdf

from gpdf.pipeline import ocr
from gpdf.pipeline.ocr import OcrError
from gpdf.pipeline.scanclean.clean import compare
from gpdf.pipeline.scanclean.pixels import pix
from gpdf.pipeline.split import same_file

CHECK_DPI = 100
MAX_JOBS = 16
ROWS = 512                  # rows whose contexts are worked out at a time
ALREADY = "already JBIG2"
LARGER = "would get larger"


class Jbig2Error(OcrError):
    """A refusal or failure with a message meant for the user."""


# ---------------------------------------------------------------- the arithmetic coder
# T.88 table E.1: Qe, next state after the more probable symbol, after the less probable
# one, and whether the latter swaps which symbol is the more probable
QE = ((0x5601, 1, 1, 1), (0x3401, 2, 6, 0), (0x1801, 3, 9, 0), (0x0AC1, 4, 12, 0),
      (0x0521, 5, 29, 0), (0x0221, 38, 33, 0), (0x5601, 7, 6, 1), (0x5401, 8, 14, 0),
      (0x4801, 9, 14, 0), (0x3801, 10, 14, 0), (0x3001, 11, 17, 0), (0x2401, 12, 18, 0),
      (0x1C01, 13, 20, 0), (0x1601, 29, 21, 0), (0x5601, 15, 14, 1), (0x5401, 16, 14, 0),
      (0x5101, 17, 15, 0), (0x4801, 18, 16, 0), (0x3801, 19, 17, 0), (0x3401, 20, 18, 0),
      (0x3001, 21, 19, 0), (0x2801, 22, 19, 0), (0x2401, 23, 20, 0), (0x2201, 24, 21, 0),
      (0x1C01, 25, 22, 0), (0x1801, 26, 23, 0), (0x1601, 27, 24, 0), (0x1401, 28, 25, 0),
      (0x1201, 29, 26, 0), (0x1101, 30, 27, 0), (0x0AC1, 31, 28, 0), (0x09C1, 32, 29, 0),
      (0x08A1, 33, 30, 0), (0x0521, 34, 31, 0), (0x0441, 35, 32, 0), (0x02A1, 36, 33, 0),
      (0x0221, 37, 34, 0), (0x0141, 38, 35, 0), (0x0111, 39, 36, 0), (0x0085, 40, 37, 0),
      (0x0049, 41, 38, 0), (0x0025, 42, 39, 0), (0x0015, 43, 40, 0), (0x0009, 44, 41, 0),
      (0x0005, 45, 42, 0), (0x0001, 45, 43, 0), (0x5601, 46, 46, 0))


# the same per state and more probable symbol m, as 2 * state + m:
# (Qe, m, the next one after m, the next one after the other symbol)
STEP = tuple((qe, m, 2 * mps + m, 2 * lps + (m ^ swap))
             for qe, mps, lps, swap in QE for m in (0, 1))


def arithmetic(runs) -> bytes:
    """The MQ coder of T.88 annex E. ``runs``: (2 * context + bit, how many times in a row)
    of every decision. A run of the more probable symbol is taken in one step as far as
    the interval needs no renormalising, which is what makes plain Python fast enough:
    most of a page is white."""
    state = [0] * 65536
    step = STEP
    a, c, ct = 0x8000, 0, 12
    out = bytearray(1)                                    # one byte before the first

    def byte_out(c):
        """Move the finished top bits of ``c`` to ``out``: (what is left, bits to go)."""
        if out[-1] != 0xFF and c >= 0x8000000:            # carry into the last byte
            out[-1] += 1
            c &= 0x7FFFFFF
        if out[-1] == 0xFF:                               # bit stuffing
            out.append(c >> 20)
            return c & 0xFFFFF, 7
        out.append(c >> 19)
        return c & 0x7FFFF, 8

    for symbol, n in runs:
        cx = symbol >> 1
        qe, m, after_m, after_other = step[state[cx]]
        if symbol & 1 == m and a - n * qe >= 0x8000:      # most decisions end here
            a -= n * qe
            c += n * qe
            continue
        while n:
            qe, m, after_m, after_other = step[state[cx]]
            if symbol & 1 == m:
                k = min(n, (a - 0x8000) // qe)            # steps without renormalising
                a -= k * qe
                c += k * qe
                n -= k
                if not n:
                    break
                a -= qe
                if a < qe:
                    a = qe
                else:
                    c += qe
                state[cx] = after_m
            else:
                a -= qe
                if a < qe:
                    c += qe
                else:
                    a = qe
                state[cx] = after_other
            n -= 1
            shift = 16 - a.bit_length()
            a <<= shift
            while shift >= ct:
                shift -= ct
                c, ct = byte_out(c << ct)
            c <<= shift
            ct -= shift
    top = c + a                                           # flush
    c |= 0xFFFF
    if c >= top:
        c -= 0x8000
    c, ct = byte_out(c << ct)
    byte_out(c << ct)
    if out[-1] != 0xFF:
        out.append(0xFF)
    out.append(0xAC)
    return bytes(out[1:])


# ---------------------------------------------------------------- the generic region
# template 0: the 16 pixels a pixel is predicted from, lowest bit first (rows up, columns
# right), the four adaptive ones at their usual places
TEMPLATE = ((0, -1), (0, -2), (0, -3), (0, -4), (1, 3), (1, 2), (1, 1), (1, 0), (1, -1),
            (1, -2), (1, -3), (2, 2), (2, 1), (2, 0), (2, -1), (2, -2))
ADAPTIVE = bytes((3, 0xFF, 0xFD, 0xFF, 2, 0xFE, 0xFE, 0xFE))
SAME_ROW = 0x9B25           # the context of "this row equals the one above, or not"


def _runs(ink):
    """The coder's input for the image ``ink`` (bool, True = black), in runs."""
    h, w = ink.shape
    same = np.empty(h, bool)
    same[0] = not ink[0].any()
    same[1:] = (ink[1:] == ink[:-1]).all(1)
    turned = np.diff(np.r_[False, same].astype(np.int8)) != 0
    padded = np.zeros((h + 2, w + 8), np.uint16)
    padded[2:, 4:w + 4] = ink
    for y in range(0, h, ROWS):
        rows = slice(y, min(h, y + ROWS))
        n = rows.stop - y
        context = np.zeros((n, w), np.uint16)
        for bit, (up, right) in enumerate(TEMPLATE):
            context |= padded[y + 2 - up:y + 2 - up + n, 4 + right:4 + right + w] << bit
        symbols = np.empty((n, w + 1), np.uint32)
        symbols[:, 0] = SAME_ROW << 1 | turned[rows]
        symbols[:, 1:] = context.astype(np.uint32) << 1 | ink[rows]
        coded = np.ones((n, w + 1), bool)
        coded[same[rows], 1:] = False
        symbols = symbols[coded]
        starts = np.r_[0, np.flatnonzero(symbols[1:] != symbols[:-1]) + 1]
        yield from zip(symbols[starts].tolist(), np.diff(np.r_[starts, len(symbols)]).tolist())


def encode(ink) -> bytes:
    """The JBIG2 data a PDF embeds for the image ``ink`` (bool H x W, True = black): a page
    information segment and one immediate lossless generic region."""
    h, w = ink.shape
    data = arithmetic(_runs(ink))
    page = struct.pack(">IIIIBH", w, h, 0, 0, 0, 0)
    region = struct.pack(">IIIIB", w, h, 0, 0, 0) + b"\x08" + ADAPTIVE + data
    return (struct.pack(">IBBBI", 0, 48, 0, 1, len(page)) + page
            + struct.pack(">IBBBI", 1, 38, 0, 1, len(region)) + region)


# ---------------------------------------------------------------- the PDF
def _key(doc, xref, key) -> str:
    kind, value = doc.xref_get_key(xref, key)
    return "" if kind == "null" else value


def one_bit_images(doc) -> tuple[list[int], dict[int, str]]:
    """(images to encode, {image left as it is: why}) of the 1-bit images of ``doc``."""
    images = [x for x in range(1, doc.xref_length()) if _key(doc, x, "Subtype") == "/Image"]
    masks = set()
    for x in images:
        for key in ("SMask", "Mask"):
            kind, value = doc.xref_get_key(x, key)
            if kind == "xref":
                masks.add(int(value.split()[0]))
    todo, left = [], {}
    for x in images:
        stencil = _key(doc, x, "ImageMask") == "true"
        if not stencil and _key(doc, x, "BitsPerComponent") != "1":
            continue
        if "JBIG2Decode" in _key(doc, x, "Filter"):
            left[x] = ALREADY
        elif stencil or x in masks:
            left[x] = "a mask"
        elif _key(doc, x, "SMask") or _key(doc, x, "Mask"):
            left[x] = "has a mask"
        elif _key(doc, x, "Decode"):
            left[x] = "has a /Decode array"
        elif _key(doc, x, "ColorSpace") != "/DeviceGray":
            left[x] = "not DeviceGray"
        else:
            todo.append(x)
    return todo, left


def _encode_packed(job) -> bytes:
    data, h, w = job
    bits = np.unpackbits(np.frombuffer(data, np.uint8).reshape(h, -1), axis=1, count=w)
    return encode(bits.astype(bool))


def _compare_pages(job) -> list[int]:
    """The pages (1-based) of ``job`` = (source, new file, 0-based pages) whose images or
    rendering differ."""
    src, new, pages = job
    bad = []
    with pymupdf.open(src) as a, pymupdf.open(new) as b:
        for i in pages:
            ims, jms = a[i].get_images(full=True), b[i].get_images(full=True)
            same = len(ims) == len(jms) and all(
                a.xref_stream(x[0]) == b.xref_stream(y[0])         # decoded, 1-bit rows
                or np.array_equal(pix(a, x[0]), pix(b, y[0])) for x, y in zip(ims, jms))
            if not same or (a[i].get_pixmap(dpi=CHECK_DPI).samples
                            != b[i].get_pixmap(dpi=CHECK_DPI).samples):
                bad.append(i + 1)
    return bad


def _map(jobs, function, items):
    """``function`` over ``items`` in order, at most 2 x ``jobs`` of them waiting."""
    if jobs == 1:
        yield from map(function, items)
        return
    with ProcessPoolExecutor(jobs) as pool:
        waiting = []
        for item in items:
            waiting.append(pool.submit(function, item))
            if len(waiting) >= 2 * jobs:
                yield waiting.pop(0).result()
        while waiting:
            yield waiting.pop(0).result()


def store_as_jbig2(src, out, jobs=None, force=False, progress=None) -> dict:
    """Write ``out``: ``src`` with its 1-bit scans as JBIG2 where that is smaller. Returns
    {"images": replaced, "bytes_before", "bytes_after": of the replaced images, "left":
    {why: [pages, 1-based]}, "written": bool, "size_before", "size_after"}; nothing is
    written when no image gets smaller."""
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise Jbig2Error(f"no such file: {src}")
    if same_file(src, out):
        raise Jbig2Error("the output must be a different file from the source")
    if out.exists() and not force:
        raise Jbig2Error(f"{out} already exists (pass --force to replace it)")
    jobs = max(1, jobs or min(MAX_JOBS, (os.cpu_count() or 2) - 1))
    try:
        doc = pymupdf.open(src)
    except Exception as e:
        raise Jbig2Error(f"cannot open {src}: {e}") from None
    try:
        if not doc.is_pdf or doc.needs_pass:
            raise Jbig2Error(f"{src} is not a PDF" if not doc.is_pdf
                             else f"{src} is password-protected")
        used = {}                                         # image -> pages that draw it
        for page in doc:
            for im in page.get_images(full=True):
                for x in {im[0], im[1]} - {0}:
                    used.setdefault(x, []).append(page.number + 1)
        todo, left = one_bit_images(doc)

        def packed():
            for x in todo:
                ink = pix(doc, x)[..., 0] < 128
                yield np.packbits(ink, axis=1).tobytes(), *ink.shape

        done = before = after = 0
        steps = len(todo) + len(doc)
        for k, (x, data) in enumerate(zip(todo, _map(jobs, _encode_packed, packed()))):
            old = len(doc.xref_stream_raw(x))
            if len(data) < old:
                doc.update_stream(x, data, compress=False)       # the other keys stay
                doc.xref_set_key(x, "Filter", "/JBIG2Decode")
                doc.xref_set_key(x, "DecodeParms", "null")
                done, before, after = done + 1, before + old, after + len(data)
            else:
                left[x] = LARGER
            if progress:
                progress(k + 1, steps)
        why = {}
        for x, reason in left.items():
            why.setdefault(reason, set()).update(used.get(x, []))
        result = {"images": done, "bytes_before": before, "bytes_after": after,
                  "left": {r: sorted(p) for r, p in sorted(why.items())}, "written": bool(done),
                  "size_before": src.stat().st_size, "size_after": None}
        if not done:
            return result

        def check(tmp):
            with pymupdf.open(src) as a, pymupdf.open(tmp) as b:
                compare(a, b)
            parts = [range(i, min(i + 8, len(doc))) for i in range(0, len(doc), 8)]
            bad, n = [], len(todo)
            for part, got in zip(parts, _map(jobs, _compare_pages,
                                             ((str(src), str(tmp), list(p)) for p in parts))):
                bad += got
                n += len(part)
                if progress:
                    progress(n, steps)
            if bad:
                raise Jbig2Error("the new file failed its check, nothing written: the image or "
                                 f"rendering differs on p. {', '.join(map(str, bad[:12]))}"
                                 + (" ..." if len(bad) > 12 else ""))

        out.parent.mkdir(parents=True, exist_ok=True)
        ocr.save(doc, out, check=check)
        result["size_after"] = out.stat().st_size
        return result
    finally:
        doc.close()
