# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli math-page-map: the file page of a PDF that carries a printed page number.

A citation names the printed page; a PDF is addressed by file page, and the difference
changes inside one book (front matter, unnumbered plates, a chapter that starts on an
unnumbered page). This reads only the text layer's edge lines of each page (its first and
last few non-empty lines: running heads and feet), so a number inside a formula or a table
does not count, and settles each printed number by its neighbours: file page f carries
printed p when f-1, f+1 ... carry p-1, p+1 .... A page without its own number (a chapter
opener) is placed between its numbered neighbours. Nothing is guessed: a number no page edge
carries, or one that several places carry equally well, is reported as such.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

EDGE_LINES = 4
# where a folio sits on an edge line: alone ('97', '- 97 -'), first ('100 5 Some Urn Models')
# or last ('5.2 Stochastic Urn Model 97'); a number inside a line is body text
_FOLIO = (re.compile(r"^[-–—\s]*(\d{1,4})[-–—\s]*$"), re.compile(r"^(\d{1,4})\s+[^\d\s]"),
          re.compile(r"[^\d\s.,=<>+*/^(\[-]\s+(\d{1,4})$"))


class PageMapError(Exception):
    pass


def edge_numbers(text: str, edge: int = EDGE_LINES) -> set[int]:
    """The numbers in a folio position on the first and last `edge` non-empty lines of a page."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    out: set[int] = set()
    for ln in lines[:edge] + lines[-edge:]:
        for rx in _FOLIO:
            m = rx.search(ln)
            if m:
                out.add(int(m.group(1)))
    return out


def parse_printed(spec: str) -> list[int]:
    """'218,223,226-227' -> [218, 223, 226, 227]."""
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", part)
        if not m:
            raise PageMapError(f"not a page or a range of pages: {part!r}")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if b < a:
            raise PageMapError(f"range runs backwards: {part!r}")
        out += [p for p in range(a, b + 1) if p not in out]
    return out


def locate(texts: list[str], printed: list[int], edge: int = EDGE_LINES) -> list[dict]:
    """One row per printed number: file (1-based) or None, evidence, support, candidates.

    evidence: 'edge' (the page's own edge carries the number and a neighbour agrees),
    'edge_alone' (it is the only page whose edge carries it; no neighbour agrees),
    'neighbours' (no number of its own, placed between numbered neighbours),
    'ambiguous' (several places fit equally well), 'not_found'."""
    nums = [edge_numbers(t, edge) for t in texts]
    n = len(texts)

    def has(f: int, p: int) -> bool:
        return 1 <= f <= n and p in nums[f - 1]

    def support(f: int, p: int) -> int:
        return sum(has(f + d, p + d) for d in (-2, -1, 1, 2))

    rows = []
    for p in printed:
        cands = [f for f in range(1, n + 1) if has(f, p)]
        row = {"printed": p, "file": None, "evidence": "not_found", "support": 0, "candidates": cands}
        if cands:
            best = max(support(f, p) for f in cands)
            top = [f for f in cands if support(f, p) == best]
            if len(top) == 1:
                row.update(file=top[0], support=best, evidence="edge" if best else "edge_alone")
            else:
                row.update(evidence="ambiguous", candidates=top)
        else:  # an unnumbered page: the pages that carry p-1 and p+1 with support of their own
            guess = {f + 1 for f in range(1, n) if has(f, p - 1) and support(f, p - 1)}
            guess |= {f - 1 for f in range(2, n + 1) if has(f, p + 1) and support(f, p + 1)}
            guess = sorted(f for f in guess if not nums[f - 1] or support(f, p) >= 2)
            if len(guess) == 1:
                row.update(file=guess[0], support=support(guess[0], p), evidence="neighbours")
            elif guess:
                row.update(evidence="ambiguous", candidates=guess)
        if row["file"] is not None:
            row["offset"] = row["file"] - p
        rows.append(row)
    return rows


def page_texts(pdf: Path) -> list[str]:
    import pymupdf

    try:
        with pymupdf.open(pdf) as doc:
            return [page.get_text() for page in doc]
    except (RuntimeError, ValueError) as e:  # pymupdf.FileDataError is a RuntimeError
        raise PageMapError(f"cannot read {pdf}: {e}") from e


def run(pdf: Path, spec: str, edge: int = EDGE_LINES) -> dict:
    if not Path(pdf).is_file():
        raise PageMapError(f"no such file: {pdf}")
    texts = page_texts(Path(pdf))
    rows = locate(texts, parse_printed(spec), edge)
    return {"source": Path(pdf).name, "file_pages": len(texts),
            "pages_with_text": sum(1 for t in texts if t.strip()), "rows": rows}


def report(res: dict) -> str:
    out = [f"{res['source']}: {res['file_pages']} file pages, {res['pages_with_text']} with a text layer"]
    for r in res["rows"]:
        if r["file"] is not None:
            out.append(f"printed {r['printed']} -> file {r['file']} ({r['evidence']}; "
                       f"file = printed {r['offset']:+d})")
        elif r["evidence"] == "ambiguous":
            out.append(f"printed {r['printed']} -> ambiguous: file pages "
                       + ", ".join(str(f) for f in r["candidates"]))
        else:
            out.append(f"printed {r['printed']} -> not found on a page edge")
    return "\n".join(out)


def write(res: dict, path: Path) -> None:
    Path(path).write_text(json.dumps(res, indent=1) + "\n", "utf-8", newline="\n")
