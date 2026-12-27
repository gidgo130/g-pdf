# SPDX-License-Identifier: AGPL-3.0-or-later
"""A draft bookmark spec from a book's headings (gpdf-cli toc-bookmarks --from-headings),
for a file without a printed contents page to type the spec from.

The headings are the heading lines of a math-export folder's pages (pages/pNNN.md, file
page NNN). A level comes from the section number ("2.4.1" is level 3; "Chapter 3" level
1), else from the type the PDF's text layer shows for that line: larger sizes first (in
steps of more than a tenth), then capitals, centring and bold. Captions, headings that
repeat on four or more pages (running heads) and lines without a word are left out.

It is a draft to edit, not bookmarks: against the bookmarks of fourteen books (1,352
entries, none of them made from these headings) it found 82 % on the right page, and
the right level for 61 % of those; it also lists every sub-heading (about two and a
half lines for each bookmark), where bookmarks usually stop higher up. Delete
the lines you do not want, correct the levels, then run toc-bookmarks --spec on it,
which checks every entry against its page.
"""

from __future__ import annotations

import collections
import re
from pathlib import Path

from gpdf.pipeline.finish import FinishError, open_pdf
from gpdf.pipeline.mathocr.pages import page_key

HEADING = re.compile(r"^#{1,6}\s+(.*)$")
CAPTION = re.compile(r"^(figure|fig\.|table|exhibit|chart|figura|tabla|equation|eq\.)\s+"
                     r"[\dIVXA-H][\w.\-]*", re.I)
NUMBER = re.compile(r"^(\d{1,2}(?:\.\d+)*)\.?(?:\s|$)")
CHAPTER = re.compile(r"^(chapter|cap[ií]tulo|part|parte|appendix|ap[eé]ndice)\s+(\d+|[IVXA-Z]+)\b",
                     re.I)
REPEATS = 4                 # a heading on this many pages is a running head
MAX_TITLE = 150
SIZE_STEP = 0.9             # a size under this share of the next larger one is a new step


def squash(s) -> str:
    return re.sub(r"[\W_]+", "", s.lower())


def _lines(page) -> list[dict]:
    out = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for ln in b["lines"]:
            spans = [s for s in ln["spans"] if s["text"].strip()]
            if not spans:
                continue
            n = sum(len(s["text"]) for s in spans)
            out.append({"text": squash("".join(s["text"] for s in spans)),
                        "size": sum(s["size"] * len(s["text"]) for s in spans) / n,
                        "bold": all("bold" in s["font"].lower() or "black" in s["font"].lower()
                                    or s["flags"] & 16 for s in spans),
                        "bbox": ln["bbox"]})
    return out


def type_of(lines, width, title):
    """(size, bold, centred) of the text-layer line that starts the heading, or None."""
    sq = squash(title)
    if len(sq) < 3:
        return None
    for ln in lines:
        t = ln["text"]
        if t and (sq.startswith(t) or t.startswith(sq)) and len(t) >= min(len(sq), 6):
            x0, _, x1, _ = ln["bbox"]
            return ln["size"], ln["bold"], abs((x0 + x1) / 2 - width / 2) < .03 * width and x0 > .15 * width
    return None


def read_headings(export) -> list[dict]:
    folder = Path(export) / "pages"
    if not folder.is_dir():
        raise FinishError(f"{export} is not a math-export folder (no pages folder)")
    heads = []
    for f in sorted(folder.glob("p*.md"), key=lambda f: page_key(f.stem)):
        digits = re.sub(r"\D", "", f.stem)
        if not digits:
            continue
        for ln in f.read_text(encoding="utf-8").splitlines():
            m = HEADING.match(ln)
            if not m:
                continue
            title = " ".join(m.group(1).replace("|", "/").split())
            if (CAPTION.match(title) or not re.search(r"[^\W\d_]{2,}", title)
                    or len(title) > MAX_TITLE):
                continue
            heads.append({"page": int(digits), "title": title})
    return heads


def heading_entries(doc, heads) -> list[dict]:
    """The headings with a level each (1-3; never more than one below the entry before)."""
    key = collections.Counter(re.sub(r"\d+", "", squash(h["title"])) for h in heads)
    heads = [dict(h) for h in heads
             if key[re.sub(r"\d+", "", squash(h["title"]))] < REPEATS and h["page"] <= len(doc)]
    lines = {}
    for h in heads:
        page = doc[h["page"] - 1]
        if h["page"] not in lines:
            lines[h["page"]] = _lines(page)
        h["type"] = type_of(lines[h["page"]], page.rect.width, h["title"])
    sizes = sorted({round(h["type"][0], 1) for h in heads if h["type"]}, reverse=True)
    step, k = {}, 0
    for i, s in enumerate(sizes):
        if i and s < SIZE_STEP * sizes[i - 1]:
            k += 1
        step[s] = k

    def rank_key(h):
        size, bold, centred = h["type"]
        return (step[round(size, 1)], h["title"].upper() != h["title"], not centred, not bold)

    rank = {r: i for i, r in enumerate(sorted({rank_key(h) for h in heads if h["type"]}))}
    prev = 1
    for h in heads:
        m = NUMBER.match(h["title"])
        if m:
            h["level"] = m.group(1).count(".") + 1
        elif CHAPTER.match(h["title"]):
            h["level"] = 1
        elif h["type"]:
            h["level"] = rank[rank_key(h)] + 1
        else:
            h["level"] = prev                    # not found in the text layer: as the one before
        prev = h["level"]
    top = min((h["level"] for h in heads), default=1)
    prev = 0
    for h in heads:
        h["level"] = min(3, h["level"] - top + 1, prev + 1)
        prev = h["level"]
    return [{"level": h["level"], "page": h["page"], "title": h["title"]} for h in heads]


def heading_spec(src, export, write_spec=None) -> dict:
    """The draft spec of ``src`` from the headings of the math-export folder ``export``;
    written to ``write_spec`` if given."""
    heads = read_headings(export)
    doc = open_pdf(src)
    try:
        beyond = sorted({h["page"] for h in heads if h["page"] > len(doc)})
        entries = heading_entries(doc, heads)
    finally:
        doc.close()
    if not entries:
        raise FinishError(f"{export} holds no headings to make a spec from")
    text = ("# draft from the headings of the export: delete the lines you do not want and\n"
            "# correct the levels, then run toc-bookmarks --spec on this file\n"
            + "".join(f"{e['level']}|f{e['page']}|{e['title']}\n" for e in entries))
    if write_spec:
        Path(write_spec).write_text(text, encoding="utf-8", newline="\n")
    return {"entries": entries, "text": text, "pages_beyond_the_pdf": beyond,
            "levels": dict(collections.Counter(e["level"] for e in entries))}
