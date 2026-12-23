# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli math-verdict-places: formula ids for the places a page-image verdict names.

A review read on the page image, before the page was transcribed, can only name places:
'<page_id>: display (5.12)'. Once an export of that page exists, this looks up the display on
that file page whose \\tag is the number named, and writes its id beside the place
(`items_resolved`); the verdict's own `items` stay as they are.

Only a number named as the formula itself counts: 'display (25)', 'eq. (3)', '(7.1), (7.2)',
'(42.59)-(42.61)', 'para 2 and display (4)'. A number used as a landmark ('sentence after
(40.47)', 'display after (21.139)') names no formula and is skipped. Nothing is guessed: a
number no display on the page carries, or that two carry, is reported and left unresolved.

An id only says which record stands at the place. Whether its LaTeX reads as the page prints
it is still for a reviewer to check.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_NUM = r"\((?P<num>[A-Z]?\.?\d+(?:\.\d+)*[a-z]?['′*]{0,2})\)"
_WORD = r"(?P<word>displays?|eqs?\.|equations?|formula[es]?)"
_TOKEN = re.compile(rf"(?:{_WORD}\s*)?{_NUM}", re.I)
_JOIN = re.compile(r"\s*(?:,|/|&|,?\s*and|,?\s*or)\s*", re.I)
_RANGE = re.compile(r"\s*(?:-|–|—|\.\.+|to)\s*", re.I)
_QUOTED = re.compile(r"(?<!\w)'[^']*'(?!\w)|\"[^\"]*\"|“[^”]*”|‘[^’]*’")
_BETWEEN = re.compile(r"\bbetween\b", re.I)
_START = re.compile(r"(?:^|[,;:]|\band)\s*(?:the\s+)?$", re.I)
_PLACE = re.compile(r"^\s*(?P<stem>[A-Za-z0-9][\w.-]*?)_f(?P<file>\d+)\s*:\s*(?P<place>.+)$", re.S)


class PlaceError(Exception):
    pass


def norm_tag(tag: str | None) -> str:
    return re.sub(r"\s+", "", str(tag or "")).replace("′", "'")


def split_item(item: str) -> tuple[str, int, str] | None:
    """'book_f012: display (3)' -> ('book', 12, 'display (3)'); None for anything else."""
    m = _PLACE.match(str(item))
    return (m["stem"], int(m["file"]), m["place"].strip()) if m else None


def named_numbers(place: str) -> list[tuple[str, str | None]]:
    """The equation numbers a place names as formulas: (number, None), or (first, last) for a
    range. Numbers used as landmarks, or inside a quotation, are left out."""
    out: list[tuple[str, str | None]] = []
    for part in _QUOTED.sub(" … ", place).split(";"):
        if _BETWEEN.search(part):
            continue
        end, named = None, False      # end of the previous number, and whether it was named
        skip_to = 0
        for m in _TOKEN.finditer(part):
            if m.start() < skip_to:
                continue
            gap = part[end:m.start()] if end is not None else None
            if gap is not None and not m["word"] and _JOIN.fullmatch(gap):
                pass                  # '(1), (2)': the second is what the first was
            else:
                named = bool(_START.search(part[:m.start()]))
            end = m.end()
            last = None
            r = _RANGE.match(part, end)
            n = _TOKEN.match(part, r.end()) if r else None
            if n:
                last, end = norm_tag(n["num"]), n.end()
                skip_to = end
            if named:
                out.append((norm_tag(m["num"]), last))
    return out


def _expand(first: str, last: str) -> list[str] | None:
    """'42.59', '42.61' -> the three numbers; None when the ends are not one plain run."""
    a, b = (re.fullmatch(r"(.*?)(\d+)", x) for x in (first, last))
    if not a or not b or a[1] != b[1] or not int(a[2]) < int(b[2]) <= int(a[2]) + 50:
        return None
    return [f"{a[1]}{k}" for k in range(int(a[2]), int(b[2]) + 1)]


def resolve_place(records: list[dict], file: int, place: str) -> dict | None:
    """{'ids': [...], 'unresolved': [{'number', 'why'}]} for one place; None if it names no
    formula number."""
    numbers: list[str] = []
    bad: list[dict] = []
    for first, last in named_numbers(place):
        run = [first] if last is None else _expand(first, last)
        if run is None:
            bad.append({"number": f"{first}-{last}", "why": "not a plain run of numbers"})
        else:
            numbers += [x for x in run if x not in numbers]
    if not numbers and not bad:
        return None
    ids: list[str] = []
    for num in numbers:
        hit = [r["id"] for r in records
               if r.get("file") == file and r.get("kind") == "display" and norm_tag(r.get("tag")) == num]
        if len(hit) == 1:
            ids.append(hit[0])
        else:
            bad.append({"number": num, "why": f"tagged on {len(hit)} displays: {', '.join(hit)}" if hit
                        else "no display with this tag on the page"})
    return {"ids": ids, "unresolved": bad}


def resolve_rows(rows: list[dict], folders: dict[str, list[dict]]) -> tuple[list[dict], dict]:
    """Copies of the verdict rows, with `items_resolved` on each row that names a formula by
    number on a page of one of `folders` ({page-id stem: formulas.jsonl records})."""
    out, counts = [], {"rows": len(rows), "rows_resolved": 0, "places": 0, "ids": 0, "unresolved": 0}
    pages = {stem: {r.get("file") for r in recs} for stem, recs in folders.items()}
    for row in rows:
        got = []
        for item in row.get("items") or []:
            sp = split_item(item)
            if not sp or sp[1] not in pages.get(sp[0], ()):
                continue
            res = resolve_place(folders[sp[0]], sp[1], sp[2])
            if res:
                got.append({"place": item, **res})
        new = dict(row)
        if got:
            new["items_resolved"] = got
            counts["rows_resolved"] += any(g["ids"] for g in got)
            counts["places"] += len(got)
            counts["ids"] += sum(len(g["ids"]) for g in got)
            counts["unresolved"] += sum(len(g["unresolved"]) for g in got)
        out.append(new)
    return out, counts


def read_jsonl(path: Path) -> list[dict]:
    try:
        return [json.loads(s) for s in Path(path).read_text("utf-8").splitlines() if s.strip()]
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PlaceError(f"cannot read {path}: {e}") from e


def run(verdicts: Path, folders: list[str], out: Path) -> dict:
    """`folders` are 'STEM=DIR' strings; the result goes to the new file `out`."""
    verdicts, out = Path(verdicts), Path(out)
    if out.exists():
        raise PlaceError(f"{out} exists; choose a new file")
    recs: dict[str, list[dict]] = {}
    for spec in folders:
        stem, eq, d = spec.partition("=")
        if not (stem and eq and d):
            raise PlaceError(f"not STEM=DIR: {spec!r}")
        if stem in recs:
            raise PlaceError(f"stem given twice: {stem}")
        recs[stem] = read_jsonl(Path(d) / "formulas.jsonl")
    rows, counts = resolve_rows(read_jsonl(verdicts), recs)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8", newline="\n")
    return {"rows": rows, "counts": counts}


def report(res: dict) -> str:
    c = res["counts"]
    lines = [f"{c['rows']} verdict rows: {c['ids']} formula ids for {c['places']} places in "
             f"{c['rows_resolved']} rows; {c['unresolved']} numbers unresolved"]
    for r in res["rows"]:
        for g in r.get("items_resolved", []):
            for u in g["unresolved"]:
                lines.append(f"  {r.get('rq', '?')} {g['place']!r}: ({u['number']}) {u['why']}")
    return "\n".join(lines)
