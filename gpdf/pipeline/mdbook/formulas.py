# SPDX-License-Identifier: AGPL-3.0-or-later
"""Numbers in a book's formulas checked against the PDF page.

Word-based checks cannot see a misread formula. This one takes every number of two or more
digits inside the Markdown's math (display $$...$$ and inline \\( \\)), page by page (the
page markers md-assemble writes), and looks for it in the PDF page's text layer and, failing
that, in Tesseract's reading of the rendered page. A number found in neither is listed as a
suspect for a look at the page image. It cannot catch a wrong symbol, operator or
structure, only wrong digits.
"""

from __future__ import annotations

import re

MATH = re.compile(r"\$\$(.*?)\$\$|\\\((.*?)\\\)", re.S)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
PAGE = re.compile(r"<!-- page (\d+)[^>]*-->(.*?)(?=<!-- page \d+|\Z)", re.S)


def math_numbers(tex):
    """Numbers in a LaTeX fragment, with the engine's digit spacing ('0. 0 4 9 5') removed;
    \\tag{} equation numbers and sub/superscripts of one digit are not counted."""
    tex = re.sub(r"\\tag\s*\{[^}]*\}", " ", tex)
    tex = re.sub(r"(?<=[\d.,])\s+(?=[\d.,])", "", tex)      # 0. 0 4 9 5 -> 0.0495
    tex = re.sub(r"\\[A-Za-z]+", " ", tex)
    out = []
    for n in NUMBER.findall(tex):
        n = n.strip(".,")
        if sum(c.isdigit() for c in n) >= 2:
            out.append(n)
    return out


def page_numbers(text):
    text = re.sub(r"(?<=\d)[ \t]+(?=[.,]\d)|(?<=\d[.,])[ \t]+(?=\d)", "", text)   # same line only
    found = set()
    for n in NUMBER.findall(text):
        n = n.strip(".,")
        found.add(n)
        found.add(n.replace(",", ""))
    # a born-digital layer that sets an equation's decimal point as its own glyph writes
    # 0.8125 as '0 8125' on one line
    for a, b in re.findall(r"(?<![\d.,])(\d+)[ \t]+(\d+)(?![\d.,])", text):
        found.add(f"{a}.{b}")
    return found


def known(n, have):
    if n in have or n.replace(",", "") in have:
        return True
    parts = n.split(",")
    if len(parts) > 1 and not all(re.fullmatch(r"\d{3}(?:\.\d+)?", x) for x in parts[1:]):
        # a list, not thousands: t_{0.025,13}, (0, 1, 2)
        return all(known(x, have) for x in parts if len(re.sub(r"\D", "", x)) >= 2)
    if n in have or n.replace(",", "") in have:
        return True
    # a leading zero the book leaves out (.25 printed, 0.25 written) or the other way round
    return n.lstrip("0") in have or ("0" + n) in have


def check(md: str, doc, read_text=None) -> dict:
    """Every page of the Markdown `md` against `doc` (the PDF it was made from). `read_text`
    gives Tesseract's text of a page (an extras.ImageText's ``text``); without it, numbers
    the text layer lacks are suspects straight away."""
    total = 0
    suspects = []
    for m in PAGE.finditer(md):
        p = int(m.group(1))
        nums = [n for g in MATH.finditer(m.group(2))
                for n in math_numbers(g.group(1) or g.group(2))]
        if not nums:
            continue
        if p > doc.page_count:
            raise ValueError(f"the Markdown has page {p}; the PDF has {doc.page_count} pages")
        total += len(nums)
        have = page_numbers(doc[p - 1].get_text())
        miss = [n for n in nums if not known(n, have)]
        if miss and read_text is not None:
            have |= page_numbers(read_text(doc[p - 1]))
            miss = [n for n in miss if not known(n, have)]
        if miss:
            suspects.append({"page": p, "numbers": sorted(set(miss))})
    return {"numbers_checked": total, "suspect_numbers": sum(len(s["numbers"]) for s in suspects),
            "suspect_pages": suspects}
