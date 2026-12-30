# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only check of a scanned book: printed page numbers that are missing or
there twice, and pages scanned twice.

The numbers come from the text layer, by position: a word that is only a number
in the top or bottom of the page as it is shown. One page's reading proves
little (an OCR slip, a figure's number), so the numbers of all pages are read
together, as runs in which the printed number rises by one per page. A page
that does not show the number its run expects is only listed: chapter openers
and plates often carry none. Where two runs meet, the difference tells whether
numbers are missing or pages without a number were put in.

A repeated page is found by its text (two pages that each show the number due
there are not repeats, however alike) and set aside before the runs are read;
otherwise a repeat and a missing page that follow each other
would cancel out.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

from .finish import page_ranges


EDGE = 0.12         # the part of the page height, top and bottom, that carries numbers
MIN_HITS = 3        # a run needs this many pages that show their number
CHANGE = 3          # hits a change of run costs: index entries make short runs by chance
SHOWN = 0.25        # share of its pages on which a run must show its number
NEAR = 6            # an unexpected number this close to the expected one is worth a look
WORDS = 3           # repeated pages: words per phrase,
MIN_PHRASES = 30    # phrases a page needs to be compared at all,
COMMON = 5          # phrases on more pages than this (running heads) don't count,
ALIKE = 0.7         # and the share of them two copies of a page have in common


class PageNumberError(ValueError):
    """The check could not be done."""


def edge_numbers(page, words=None) -> set[int]:
    """The numbers that stand alone at the top or bottom of the page as shown."""
    out, height = set(), page.rect.height
    for w in (page.get_text("words") if words is None else words):
        r = pymupdf.Rect(w[:4]) * page.rotation_matrix
        middle = (r.y0 + r.y1) / 2
        if height * EDGE < middle < height * (1 - EDGE):
            continue
        t = re.sub(r"^\W+|\W+$", "", w[4])
        if re.fullmatch(r"[0-9]{1,4}", t) and int(t):
            out.add(int(t))
    return out


def alike_pages(texts: list[str]) -> list[tuple[int, int]]:
    """(earlier, later) index pairs of pages with nearly the same text."""
    phrases, where = [], defaultdict(list)
    for i, t in enumerate(texts):
        w = re.findall(r"\w+", t.lower())
        phrases.append({tuple(w[k:k + WORDS]) for k in range(len(w) - WORDS + 1)})
        for p in phrases[-1]:
            where[p].append(i)
    shared, size = Counter(), Counter()
    for pages in where.values():
        if len(pages) > COMMON:
            continue
        size.update(pages)
        shared.update((a, b) for n, a in enumerate(pages) for b in pages[n + 1:])
    return sorted((a, b) for (a, b), n in shared.items()
                  if min(size[a], size[b]) >= MIN_PHRASES
                  and n >= ALIKE * max(size[a], size[b]))


def _own(numbers: list[set[int]], i: int) -> int | None:
    """The number on page i that most of the six pages around it carry on from."""
    fits = {n: sum(n + k in numbers[i + k] for k in (-3, -2, -1, 1, 2, 3)
                   if 0 <= i + k < len(numbers)) for n in numbers[i]}
    best = max(fits, key=fits.__getitem__, default=None)
    return best if best is not None and fits[best] else None


def _offsets(numbers: list[set[int]]) -> list[int | None]:
    """Per page, index minus printed number of the run it belongs to: the choice
    with the most pages that show their number, less CHANGE per change of run."""
    count = Counter(i - n for i, s in enumerate(numbers) for n in s)
    states = sorted(o for o, c in count.items() if c >= MIN_HITS)
    if not states:
        return [None] * len(numbers)
    score, back = dict.fromkeys(states, 0.0), []
    for i, s in enumerate(numbers):
        best = max(states, key=score.__getitem__)
        step, new = {}, {}
        for o in states:
            stay = score[o] >= score[best] - CHANGE
            step[o] = o if stay else best
            new[o] = (score[o] if stay else score[best] - CHANGE) + (i - o in s)
        back.append(step)
        score = new
    o, out = max(states, key=score.__getitem__), []
    for step in reversed(back):
        out.append(o)
        o = step[o]
    return out[::-1]


def check_pages(numbers: list[set[int]], texts: list[str]) -> dict:
    """The check on what was read from the pages. File pages count from 1."""
    dropped = {}                            # index of a repeated page -> the page it repeats
    for a, b in alike_pages(texts):
        if a in dropped or b in dropped:
            continue
        own_a, own_b = _own(numbers, a), _own(numbers, b)
        if own_a and own_b and own_a != own_b:
            continue                        # look-alikes: a table's pages, a pair of figures
        if own_b and not own_a:             # normally the later one is the repeat; here the
            a, b = b, a                     # earlier one is out of place
        dropped[b] = a
    keep = [i for i in range(len(numbers)) if i not in dropped]
    nums = [numbers[i] for i in keep]
    offsets = _offsets(nums)
    hits = [(k, k - o) for k, o in enumerate(offsets) if o is not None and k - o in nums[k]]
    shown = defaultdict(list)               # a real run shows its number on most pages
    for k, n in hits:
        shown[k - n].append(k)
    hits = [(k, n) for k, n in hits
            if len(shown[k - n]) >= SHOWN * (shown[k - n][-1] - shown[k - n][0] + 1)]
    printed = {keep[k]: n for k, n in hits}

    runs, missing, extra, back, restarts, last = [], [], [], [], [], None
    for k, n in hits:
        same = last and k - n == last[0] - last[1]
        if last and not same:
            (j, m), gap = last, (k - last[0]) - (n - last[1])   # file pages less numbers
            place = {"file": keep[j] + 1, "printed": m, "next_file": keep[k] + 1,
                     "next_printed": n, "count": abs(gap)}
            if n > m:
                (missing if gap < 0 else extra).append(place)
            else:                           # 1, 2, 3 again: a new part of the book
                (restarts if n <= k - last[0] else back).append(place)
        if same:
            runs[-1].update(to_file=keep[k] + 1, to_printed=n)
        else:
            runs.append({"from_file": keep[k] + 1, "from_printed": n,
                         "to_file": keep[k] + 1, "to_printed": n})
        last = k, n

    due_at = {i: i - run["from_file"] + run["from_printed"] + 1 - sum(
                  run["from_file"] <= x < i for x in dropped)
              for run in runs for i in range(run["from_file"], run["to_file"])}
    unread, other = [], []
    for k, i in enumerate(keep):
        if i in printed:
            continue
        due = due_at.get(i)
        near = [n for n in nums[k] if due is not None and abs(n - due) <= NEAR]
        if near:
            other.append({"file": i + 1, "expected": due,
                          "reads": min(near, key=lambda n: abs(n - due))})
        else:
            unread.append(i + 1)
    return {"pages": len(numbers), "with_text": sum(bool(t.strip()) for t in texts),
            "numbered": len(printed), "runs": runs, "missing": missing, "back": back,
            "restarts": restarts,
            "repeated": [{"file": x + 1, "repeats": i + 1, "printed": printed.get(i)}
                         for x, i in sorted(dropped.items())],
            "extra": extra, "other": other, "unread": unread}


def check(pdf: Path) -> dict:
    """The check on a PDF (read-only)."""
    pdf = Path(pdf)
    if not pdf.is_file():
        raise PageNumberError(f"not found: {pdf}")
    try:
        doc = pymupdf.open(pdf)
    except Exception as e:
        raise PageNumberError(f"cannot open {pdf.name}: {e}") from None
    with doc:
        if not doc.is_pdf or doc.needs_pass:
            raise PageNumberError(f"not a PDF that opens without a password: {pdf.name}")
        numbers, texts, wide = [], [], 0
        for page in doc:
            tp = page.get_textpage()
            numbers.append(edge_numbers(page, page.get_text("words", textpage=tp)))
            texts.append(page.get_text(textpage=tp))
            wide += page.rect.width > page.rect.height
    return check_pages(numbers, texts) | {"spreads": wide * 2 > len(texts)}


def problems(res: dict) -> int:
    """How many findings need a look: missing or repeated numbers, repeated pages."""
    return len(res["missing"]) + len(res["back"]) + len(res["repeated"])


def report(res: dict) -> str:
    """The result as text."""
    if not res["with_text"]:
        return "no text layer: the printed page numbers cannot be read (run ocr first)"
    out = [f"{res['pages']} pages, {res['numbered']} show the printed number expected there"]
    if res.get("spreads"):
        out.append("most pages are wider than high: split two-page spreads first (split)")
    if not res["runs"]:
        out.append("no run of printed page numbers found; only repeated pages were checked")
    for r in res["runs"]:
        out.append(f"  file p. {r['from_file']}-{r['to_file']} = printed "
                   f"{r['from_printed']}-{r['to_printed']}")
    for m in res["missing"]:
        a, b, n = m["printed"] + 1, m["next_printed"] - 1, m["count"]
        what = (f"printed p. {a}" if a == b else f"printed p. {a}-{b}" if n == b - a + 1
                else f"{n} of the printed pages {a}-{b}")
        out.append(f"missing: {what}, between file p. {m['file']} and {m['next_file']}")
    for r in res["repeated"]:
        out.append(f"twice: file p. {r['file']} has the text of file p. {r['repeats']}"
                   + (f" (printed p. {r['printed']})" if r["printed"] else ""))
    for b in res["back"]:
        out.append(f"numbers go back: file p. {b['file']} is printed p. {b['printed']}, "
                   f"file p. {b['next_file']} is printed p. {b['next_printed']}")
    for b in res["restarts"]:
        out.append(f"numbers start again after file p. {b['file']} (printed p. {b['printed']})")
    for e in res["extra"]:
        out.append(f"{e['count']} unnumbered page(s) put in between file p. {e['file']} "
                   f"(printed p. {e['printed']}) and {e['next_file']} "
                   f"(printed p. {e['next_printed']})")
    for o in res["other"]:
        out.append(f"another number, often an OCR slip: file p. {o['file']} reads "
                   f"{o['reads']}, expected {o['expected']}")
    if res["unread"]:
        out.append(f"no number read: file p. {page_ranges(res['unread'])}")
    n = problems(res)
    out.append(f"{n} place(s) to look at" if n else "nothing missing or repeated found"
               if res["runs"] else "no repeated page found")
    return "\n".join(out)
