# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli math-text-layer: can a PDF page's own text layer be read as it stands?

Per page, from the text layer alone (no render, no OCR): the number of characters and how
many of them are glyphs no reader can use: private-use code points (a math font without a
Unicode map), the replacement character, control characters (NUL bytes in a poor scan
layer) and letters, marks or digits of a script a Latin-script mathematics text does not
use (a font whose glyphs were mapped to unrelated code points). A page is

- `none`: fewer than `min_chars` characters that are not white space (a scan without a
  layer, or only a download footer),
- `garbled`: at least `share` of its characters are such glyphs,
- `ok`: neither.

`ok` says only that the glyphs are readable: an OCR layer that dropped the displayed
formulas, or read alpha as "a", still counts as ok. Read formulas from the page image.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from gpdf.pipeline.manuals import ManualsError, parse_pages, write_atomic

CLASSES = ("none", "garbled", "ok")
KINDS = ("private_use", "replacement", "control", "odd_script")
MIN_CHARS = 40
SHARE = 0.02
# letters of a Latin-script mathematics text: Latin, IPA, modifiers, Greek, Cyrillic (names in
# references); phonetic and Latin additions, Greek extended; letterlike symbols; Latin
# Extended-D; ligatures; mathematical alphanumerics
_LETTER_BLOCKS = ((0x0000, 0x052F), (0x1D00, 0x1FFF), (0x2000, 0x2BFF), (0xA720, 0xA7FF),
                  (0xFB00, 0xFB06), (0xFF00, 0xFF5E), (0x1D400, 0x1D7FF))


class TextLayerError(Exception):
    pass


def glyph_kind(ch: str) -> str | None:
    """The reason a character is unusable, or None."""
    o = ord(ch)
    if ch == "�":
        return "replacement"
    if 0xE000 <= o <= 0xF8FF or o >= 0xF0000:
        return "private_use"
    if (o < 0x20 and ch not in "\n\r\t\f") or 0x7F <= o < 0xA0:
        return "control"
    cat = unicodedata.category(ch)      # letters, marks and digits of another script; unassigned code points
    if (cat[0] in "LMN" or cat == "Cn") and not any(a <= o <= b for a, b in _LETTER_BLOCKS):
        return "odd_script"
    return None


def classify_text(text: str, min_chars: int = MIN_CHARS, share: float = SHARE) -> dict:
    """Counts and the class of one page's text layer."""
    chars = [c for c in text if not c.isspace()]
    counts = dict.fromkeys(KINDS, 0)
    for c in chars:
        k = glyph_kind(c)
        if k:
            counts[k] += 1
    bad = sum(counts.values())
    part = bad / len(chars) if chars else 0.0
    cls = "none" if len(chars) < min_chars else ("garbled" if part >= share else "ok")
    return {"chars": len(chars), **counts, "share": round(part, 4), "class": cls}


def check_pdf(path, pages: str | None = None, min_chars: int = MIN_CHARS,
              share: float = SHARE) -> dict:
    """Every page (or the 1-based ranges in `pages`) of a PDF."""
    import pymupdf

    path = Path(path)
    if not path.is_file():
        raise TextLayerError(f"{path} not found")
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # PyMuPDF raises its own error types for a file that is not a PDF
        raise TextLayerError(f"cannot open {path}: {e}") from e
    try:
        try:
            which = parse_pages(pages, doc.page_count)
        except ManualsError as e:
            raise TextLayerError(str(e)) from e
        if which is None:
            which = list(range(doc.page_count))
        rows = [{"page": i + 1, **classify_text(doc[i].get_text(), min_chars, share)} for i in which]
    finally:
        doc.close()
    return {"file": str(path), "pages": len(rows), "min_chars": min_chars, "share": share,
            "counts": {c: sum(1 for r in rows if r["class"] == c) for c in CLASSES}, "rows": rows}


def _ranges(nums: list[int]) -> str:
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ", ".join(out)


def write(res: dict, out) -> None:
    write_atomic(Path(out), json.dumps(res, ensure_ascii=False, indent=1) + "\n")


def report(res: dict) -> str:
    """Counts by class and the pages that are not ok, with the main reason for a garbled page."""
    lines = [f"{res['pages']} pages: " + ", ".join(f"{c} {res['counts'][c]}" for c in CLASSES)]
    for c in ("none", "garbled"):
        rows = [r for r in res["rows"] if r["class"] == c]
        if not rows:
            continue
        lines.append(f"{c}: p. {_ranges([r['page'] for r in rows])}")
        if c == "garbled":
            for k in KINDS:
                n = sum(r[k] for r in rows)
                if n:
                    lines.append(f"  {k}: {n} characters on p. {_ranges([r['page'] for r in rows if r[k]])}")
    if res["counts"]["ok"]:
        lines.append("ok means readable glyphs only: read formulas from the page image")
    return "\n".join(lines)
