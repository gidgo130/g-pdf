# SPDX-License-Identifier: AGPL-3.0-or-later
"""A DjVu scan as a PDF with the scan's own pixels, resolution and text layer.

DjVuLibre's ddjvu and djvused (GPL, external programs, see mathocr/djvu.py) read the
DjVu. A page with only a black-and-white layer becomes a 1-bit CCITT G4 image, every
pixel as ddjvu gives it at the scan's own resolution, decoded again and compared. A page
with a colour or picture layer is drawn by ddjvu at the same resolution and stored as a
JPEG, because its layers have no counterpart in a plain PDF image.

The hidden text goes in word by word as invisible Unicode text in a font without
glyphs, the way Tesseract writes its text, so any script can be searched and copied.
"""

from __future__ import annotations

import hashlib
import os
import re
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pymupdf

from gpdf.pipeline import ocr
from gpdf.pipeline.images import image_xobject
from gpdf.pipeline.jbig2 import MAX_JOBS, _map
from gpdf.pipeline.mathocr import djvu
from gpdf.pipeline.scanclean.pixels import g4_bytes, jpeg_bytes, pix
from gpdf.pipeline.split import same_file

JPEG_QUALITY = 90
FALLBACK_DPI = 300              # DjVuLibre's own, when a page gives no resolution
FONT_NAME = "GlyphLessFont"     # the text export reads such a layer word by word
ADVANCE = 500                   # width of every character, in 1/1000 of the font size
COLOUR = re.compile(r"^\s*(BG44|BG2k|BGjp|FG44|FG2k|FGjp|FGbz|PM44|BM44)\b", re.M)
DESCENDS = set("gjpqy,;()[]{}Q")
TOKEN = re.compile(rb'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', re.S)


class DjvuImportError(ocr.OcrError):
    """A refusal or failure with a message meant for the user."""


@dataclass
class PageInfo:
    dpi: int = FALLBACK_DPI
    plain: bool = False         # a black-and-white layer and nothing else


# ------------------------------------------------------------------------- reading
def page_infos(dump: str, count: int) -> list[PageInfo]:
    """Resolution and layers of every page, from djvused's ``dump``. A page the dump does
    not describe is taken as one with colour (its pixels decide in the end)."""
    out = [PageInfo() for _ in range(count)]
    starts = [m for m in re.finditer(r"^\s*FORM:(\w+)[^\n]*", dump, re.M)]
    n = 0
    for m, nxt in zip(starts, [*starts[1:], None]):
        if m[1] != "DJVU":
            continue
        n += 1
        number = re.search(r"\[P(\d+)\]\s*$", m[0])
        k = int(number[1]) if number else n
        body = dump[m.end():nxt.start() if nxt else None]
        dpi = re.search(r"\bINFO\b.*?(\d+) dpi", body)
        if 1 <= k <= count and dpi:
            out[k - 1] = PageInfo(int(dpi[1]) or FALLBACK_DPI, not COLOUR.search(body))
    return out


def _string(token: bytes) -> str:
    raw = re.sub(rb"\\([0-7]{1,3}|.)", lambda m: bytes([int(m[1], 8) & 255])
                 if m[1].isdigit() else {b"n": b"\n", b"t": b"\t", b"r": b"\r"}.get(m[1], m[1]),
                 token[1:-1], flags=re.S)
    return raw.decode("utf-8", "replace")


def read_text(data: bytes) -> list[list[list[tuple]]]:
    """djvused's print-txt as pages of lines of (x0, y0, x1, y1, text), in the pixels of
    the page, y upwards. A zone finer than a word is joined to its word; text that hangs
    on a line or a whole page stays one piece per line of text."""
    pages, stack = [], []
    for m in TOKEN.finditer(data):
        t = m[0]
        if t == b"(":
            stack.append([])
        elif t != b")":
            if stack:
                stack[-1].append(_string(t) if t[:1] == b'"' else t.decode("ascii", "replace"))
        elif stack:
            zone = stack.pop()
            if stack:
                stack[-1].append(zone)
            else:
                pages.append(_lines(zone))
    return pages


def _pieces(zone) -> list[tuple]:
    kind, box, rest = zone[0], tuple(int(v) for v in zone[1:5]), zone[5:]
    kids = [z for z in rest if isinstance(z, list)]
    if not kids:
        text = [s for s in "".join(rest).splitlines() if s.strip()]
        x0, y0, x1, y1 = box
        step = (y1 - y0) / max(1, len(text))
        return [(x0, y1 - (k + 1) * step, x1, y1 - k * step, " ".join(s.split()))
                for k, s in enumerate(text)]
    if kind == "word" or all(z[0] == "char" for z in kids):
        text = "".join(s for z in kids for s in z[5:] if isinstance(s, str)).strip()
        return [(*box, text)] if text else []
    return [p for z in kids for p in _pieces(z)]


def _lines(zone) -> list[list[tuple]]:
    """The lines under ``zone``; words that hang on no line are a line each."""
    out = []
    for z in zone[5:]:
        if isinstance(z, list):
            out += [_pieces(z)] if z[0] in ("line", "word", "char") else _lines(z)
    if not out:
        out = [[p] for p in _pieces(zone)]
    return [ln for ln in out if ln]


def turned(piece, rotation: int, width: int, height: int):
    """A piece's box on the page as shown: DjVu turns a page ``rotation`` quarter turns
    counter-clockwise; ``width`` and ``height`` are the page's before that."""
    x0, y0, x1, y1, text = piece
    for _ in range(rotation % 4):
        x0, y0, x1, y1 = height - y1, x0, height - y0, x1
        width, height = height, width
    return x0, y0, x1, y1, text


# ------------------------------------------------------------------------- pages
def read_pnm(data: bytes):
    """A ddjvu picture: (array, True for a 1-bit one whose True is ink)."""
    m = re.match(rb"(P[456])\s+(?:#[^\n]*\n\s*)*(\d+)\s+(\d+)\s+(?:(\d+)\s)?", data)
    if not m:
        raise DjvuImportError("ddjvu gave no picture")
    w, h = int(m[2]), int(m[3])
    if m[1] == b"P4":                       # one white space after the height, then bits
        start = m.end(3) + 1
        row = (w + 7) // 8
        bits = np.frombuffer(data, np.uint8, row * h, start).reshape(h, row)
        return np.unpackbits(bits, axis=1, count=w).astype(bool), True
    n = 1 if m[1] == b"P5" else 3
    return np.frombuffer(data, np.uint8, w * h * n, m.end()).reshape(h, w, n), False


def convert_page(job) -> tuple:
    """(kind, width, height, channels, data, DecodeParms) of a page: "1-bit" or "colour"."""
    ddjvu, src, number, plain = job
    args = [ddjvu, "-format=pbm" if plain else "-format=ppm", f"-page={number}",
            "-subsample=1", src, "-"]
    try:
        r = subprocess.run(args, capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise DjvuImportError(f"p. {number}: ddjvu failed: {e}") from None
    if r.returncode or not r.stdout:
        raise DjvuImportError(f"p. {number}: ddjvu failed (exit {r.returncode}): "
                              f"{r.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    a, ink = read_pnm(r.stdout)
    if not ink:
        grey = (a[..., :1] == a).all()
        if not (grey and np.isin(a[..., 0], (0, 255)).all()):
            a = a[..., :1] if grey else a
            return "colour", a.shape[1], a.shape[0], a.shape[2], jpeg_bytes(a, JPEG_QUALITY), None
        a = a[..., 0] == 0                  # colour layers that hold only black and white
    data, parms = g4_bytes(~a)
    with pymupdf.open() as doc:             # read it back as g-pdf will
        x = image_xobject(doc, a.shape[1], a.shape[0], 1, 1, data, "/CCITTFaxDecode", parms)
        if not np.array_equal(pix(doc, x)[..., 0] < 128, a):
            raise DjvuImportError(f"p. {number}: the stored image is not the DjVu's")
    return "1-bit", a.shape[1], a.shape[0], 1, data, parms


# ------------------------------------------------------------------------- text
def blank_font() -> bytes:
    """A TrueType font with two empty glyphs."""
    tables = {
        b"cmap": struct.pack(">HHHHL", 0, 1, 3, 1, 12)
        + struct.pack(">HHHHHHHHHHHH", 4, 24, 0, 2, 2, 0, 0, 0xFFFF, 0, 0xFFFF, 1, 0),
        b"glyf": b"\0" * 4,
        b"head": struct.pack(">LLLLHHQQhhhhHHhhh", 0x10000, 0x10000, 0, 0x5F0F3CF5, 0, 1000,
                             0, 0, 0, -210, ADVANCE, 790, 0, 8, 2, 0, 0),
        b"hhea": struct.pack(">LhhhHhhhhhhhhhhhH", 0x10000, 790, -210, 0, ADVANCE, 0, 0, 0,
                             1, 0, 0, 0, 0, 0, 0, 0, 2),
        b"hmtx": struct.pack(">HhHh", ADVANCE, 0, ADVANCE, 0),
        b"loca": struct.pack(">HHH", 0, 0, 0),
        b"maxp": struct.pack(">LHHHHHHHHHHHHHH", 0x10000, 2, *[0] * 4, 1, *[0] * 8),
        b"post": struct.pack(">LLhhLLLLL", 0x30000, 0, 0, 0, 1, 0, 0, 0, 0),
    }

    def total(b):
        b += b"\0" * (-len(b) % 4)
        return sum(struct.unpack(f">{len(b) // 4}L", b)) & 0xFFFFFFFF

    head = struct.pack(">LHHHH", 0x10000, len(tables), 128, 3, len(tables) * 16 - 128)
    at, rows, body = len(head) + 16 * len(tables), b"", b""
    for tag, b in tables.items():
        rows += struct.pack(">4sLLL", tag, total(b), at + len(body), len(b))
        body += b + b"\0" * (-len(b) % 4)
    font = bytearray(head + rows + body)
    where = font.index(struct.pack(">LLL", 0x10000, 0, 0x5F0F3CF5)) + 4
    struct.pack_into(">L", font, where, (0xB1B0AFBA - total(bytes(font))) & 0xFFFFFFFF)
    return bytes(font)


def _object(doc, text, stream=None) -> int:
    x = doc.get_new_xref()
    doc.update_object(x, text)
    if stream is not None:
        doc.update_stream(x, stream)
    return x


def text_font(doc) -> int:
    """The invisible font: a character's code is its UTF-16 value, every glyph is empty."""
    program = blank_font()
    file = _object(doc, f"<</Length1 {len(program)}>>", program)
    gids = _object(doc, "<<>>", b"\0\1" * 65536)
    unicode = _object(doc, "<<>>", b"""/CIDInit /ProcSet findresource begin
12 dict begin begincmap
/CIDSystemInfo <</Registry (Adobe) /Ordering (UCS) /Supplement 0>> def
/CMapName /Adobe-Identity-UCS def /CMapType 2 def
1 begincodespacerange <0000> <FFFF> endcodespacerange
1 beginbfrange <0000> <FFFF> <0000> endbfrange
endcmap CMapName currentdict /CMap defineresource pop end end""")
    about = _object(doc, f"<</Type/FontDescriptor/FontName/{FONT_NAME}/Flags 5/Ascent 790"
                         f"/Descent -210/CapHeight 790/ItalicAngle 0/StemV 80"
                         f"/FontBBox[0 -210 {ADVANCE} 790]/FontFile2 {file} 0 R>>")
    cid = _object(doc, f"<</Type/Font/Subtype/CIDFontType2/BaseFont/{FONT_NAME}"
                       f"/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
                       f"/FontDescriptor {about} 0 R/DW {ADVANCE}/CIDToGIDMap {gids} 0 R>>")
    return _object(doc, f"<</Type/Font/Subtype/Type0/BaseFont/{FONT_NAME}/Encoding/Identity-H"
                        f"/DescendantFonts[{cid} 0 R]/ToUnicode {unicode} 0 R>>")


def text_content(lines, dpi: int) -> str:
    """The invisible text of a page: every piece stretched over its box."""
    k, out = 72 / dpi, ["BT 3 Tr"]
    for line in lines:
        tall = max(p[3] for p in line) - min(p[1] for p in line)
        for x0, y0, x1, y1, text in line:
            size = max(1, min(tall, 1.6 * (y1 - y0)) * k)
            # a stored box ends at the ink: below the baseline only with a descender
            base = y0 * k + (.21 * size if DESCENDS & set(text) else 0)
            # every piece ends with a space: PDFium leaves out a lone character without one,
            # whose empty glyph it takes for a piece of no width
            code = text.encode("utf-16-be", "replace")
            stretch = 100 * max(1, x1 - x0) * k / (len(code) / 2 * ADVANCE / 1000 * size)
            out.append(f"/F0 {size:.2f} Tf {stretch:.2f} Tz 1 0 0 1 {x0 * k:.2f} {base:.2f} Tm "
                       f"<{code.hex()}0020> Tj")
    return "\n".join([*out, "ET"])


# ------------------------------------------------------------------------- the file
def _used(tools, src, script) -> bytes:
    try:
        r = subprocess.run([tools.djvused, "-u", "-e", script, str(src)], capture_output=True,
                           timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise DjvuImportError(f"djvused failed: {e}") from None
    if r.returncode:
        raise DjvuImportError(f"djvused {script} failed (exit {r.returncode}): "
                              f"{r.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return r.stdout


def import_djvu(src, out, text=True, ddjvu=None, jobs=None, force=False, progress=None) -> dict:
    """Write ``out``, the PDF of the DjVu ``src``. Returns {"pages", "colour": pages stored
    as JPEG, "no_text": pages without text, "words", "dpi": {dpi: pages}, "bookmarks": how
    many the DjVu has (not copied), "size_before", "size_after"}."""
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise DjvuImportError(f"no such file: {src}")
    with open(src, "rb") as f:
        if f.read(8) != b"AT&TFORM":
            raise DjvuImportError(f"{src} is not a DjVu")
    if same_file(src, out):
        raise DjvuImportError("the output must be a different file from the source")
    if out.exists() and not force:
        raise DjvuImportError(f"{out} already exists (pass --force to replace it)")
    jobs = max(1, jobs or min(MAX_JOBS, (os.cpu_count() or 2) - 1))
    try:
        tools = djvu.prepare(ddjvu)
        count = tools.page_count(src)
    except djvu.DjvuError as e:
        raise DjvuImportError(str(e)) from None
    infos = page_infos(_used(tools, src, "dump").decode("utf-8", "replace"), count)
    sizes = [(int(w), int(h), int(r or 0)) for w, h, r in re.findall(
        rb"width=(\d+) height=(\d+)(?: rotation=(\d))?", _used(tools, src, "size"))]
    texts = read_text(_used(tools, src, "print-txt")) if text else [[]] * count
    if len(sizes) != count or len(texts) != count:
        raise DjvuImportError(f"djvused describes {len(sizes)} pages and the text of "
                              f"{len(texts)}, but the DjVu has {count}")
    res = {"pages": count, "colour": [], "no_text": [], "words": 0, "dpi": {},
           "bookmarks": _used(tools, src, "print-outline").count(b'"#'),
           "size_before": src.stat().st_size}
    with pymupdf.open() as doc:
        font, stored = text_font(doc) if text else None, []
        todo = ((tools.ddjvu, str(src), n + 1, infos[n].plain) for n in range(count))
        for n, (kind, w, h, ch, data, parms) in enumerate(_map(jobs, convert_page, todo)):
            dpi, (w0, h0, rotation) = infos[n].dpi, sizes[n]
            if (w, h) != ((h0, w0) if rotation % 2 else (w0, h0)):
                raise DjvuImportError(f"p. {n + 1}: ddjvu drew {w} x {h} pixels of a page of "
                                      f"{w0} x {h0}")
            page = doc.new_page(width=w * 72 / dpi, height=h * 72 / dpi)
            x = image_xobject(doc, w, h, ch, 1 if kind == "1-bit" else 8, data,
                              "/CCITTFaxDecode" if parms else "/DCTDecode", parms)
            lines = [[turned(p, rotation, w0, h0) for p in ln] for ln in texts[n]]
            draw = f"q {w * 72 / dpi:.4f} 0 0 {h * 72 / dpi:.4f} 0 0 cm /Im0 Do Q"
            fonts = ""
            if lines:
                draw += "\n" + text_content(lines, dpi)
                fonts = f"/Font<</F0 {font} 0 R>>"
            doc.xref_set_key(page.xref, "Contents", f"{_object(doc, '<<>>', draw.encode())} 0 R")
            doc.xref_set_key(page.xref, "Resources", f"<</XObject<</Im0 {x} 0 R>>{fonts}>>")
            stored.append(hashlib.sha256(data).digest())
            res["words"] += sum(map(len, lines))
            res["dpi"][dpi] = res["dpi"].get(dpi, 0) + 1
            if kind == "colour":
                res["colour"].append(n + 1)
            if not lines:
                res["no_text"].append(n + 1)
            if progress:
                progress(n + 1, count)

        def check(tmp):
            with pymupdf.open(tmp) as new:
                for p in new:
                    ims = p.get_images()
                    if len(ims) != 1 or hashlib.sha256(
                            new.xref_stream_raw(ims[0][0])).digest() != stored[p.number]:
                        raise DjvuImportError(f"the new file failed its check on "
                                              f"p. {p.number + 1}; nothing written")

        out.parent.mkdir(parents=True, exist_ok=True)
        ocr.save(doc, out, merge=False, check=check)
    res["size_after"] = out.stat().st_size
    return res
