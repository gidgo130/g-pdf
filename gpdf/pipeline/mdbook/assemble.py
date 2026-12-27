# SPDX-License-Identifier: AGPL-3.0-or-later
r"""A book as Markdown from a math-export folder: one file per chapter plus the whole book.

Reads EXPORT/pages/pNNN.md (math-export's per-page Markdown + LaTeX; file page NNN of the
final PDF) with their flags, EXPORT/text.md, the final PDF's bookmarks and text layer, and a
book file (JSON: title, authors, ... and the rules below), and writes:
- YAML front matter (title, authors, edition, year, publisher, language, source_file, pdf,
  pages, printed_pages, ocr, chapter for chapter files);
- page markers `<!-- page 37 (printed p. 21) -->` (`printed p. ~21` when math-export only
  inferred the number from its neighbours);
- headings by section number: `1`/`CHAPTER 1` -> #, `2.4` -> ##, `2.4.1` -> ### (numbered
  depth); unnumbered headings keep the engine's level, never # after a chapter's first page;
- figures as `*caption* [figure: page N]`;
- text the engine left out of a page appended to it as a quoted block under
  `*[not in the conversion above, restored: page N]*`: its own banner drops (form labels)
  first, then missing text-layer blocks (extras.py has the rules);
- paragraphs math-export's invention check flagged removed before anything else (rule-confirmed,
  or sharing under 20 % of their words with Tesseract's reading, unless the PDF's text layer
  holds them; figure lines kept); with drop_cjk_cyrillic, any line with CJK or Cyrillic
  characters too (for books in other scripts);
- running heads the engine kept (the book's running_heads pattern) removed when they are a
  page's first or last line;
- with margin_labels (a list), the thumb-tab labels a book prints down the margin of every
  page removed: all of a page's lines that are exactly one label, when the page holds five
  or more of them (or every label, for a shorter list), counting the ones the engine
  dropped as repeated banners, which are not put back either;
- with line_numbers, the margin line numbers of a numbered manuscript removed: lines of
  nothing but the page's margin numbers, and a margin number read as the first word of the
  line it stands beside (both checked against the PDF's text layer);
- with drop_caps, the large first letter of a chapter opener put back where the engine left
  it out (the text layer has it as a separate large letter beside the line that follows);
- running heads/feet the engine dropped that carry content (keep_dropped, e.g. 'Example 70'
  page feet) put back at the end of their page; table and figure labels it dropped put back;
- lines that are the engine's remarks about the image ("The image is too blurry ...") removed;
- numbered headings the engine cut in two rejoined;
- the book file's hand fixes ("fixes"), each with its reason: blank_pages (the page's whole
  conversion dropped), drop (paragraphs starting with the given text), keep (flagged
  paragraphs that are book text), replace (exact text swapped on a page or every page '*'),
  no_restore (a page whose missing layer text is not restored, e.g. flowchart box text);
- with a figure map (page -> image files, in marker order), an image link after each figure
  marker.
Chapters are the bookmarks at the book's chapter_level (or matching chapter_regex); a part
opener bookmark (a higher level) within 2 pages of the next chapter is folded into that
chapter (named in `part`). Pages before the first chapter go to 00-front-matter.md. Every
change is listed in the report. No timestamps in the output, so a re-run gives the same files.
"""

from __future__ import annotations

import ast
import json
import os
import re
import unicodedata
from pathlib import Path

import pymupdf

from gpdf.pipeline.mathocr.pages import page_key
from gpdf.pipeline.mdbook.extras import banner_check, chunks_found, page_extras, squash, vocab_of

MARK = re.compile(r'^<!-- page printed="([^"]*)" file="(\d+)" -->\s*$')
FIG = re.compile(r"^\[Figure( [^\]:]+)?(?:: (.*))?\]\s*$")
REMARK = re.compile(                                # the engine's own remarks, not book text
    r"^\s*(the image is too \w+|the (provided )?(image|page|picture) "
    r"(is (blank|a graphic|a simple|too)|"
    r"contains no|does not contain|appears to be (blank|empty))|"
    r"the following table (structure )?is empty|(i am|i'm) unable to|"
    r"i cannot (read|recognize|see)|unable to recognize|no (readable )?text "
    r"(content|is visible))", re.I)
HEAD = re.compile(r"^(#{1,6})\s+(.*)$")
NUM = re.compile(r"^(?:(?:chapter|cap[ií]tulo|part|section)\s+(\d+|[IVX]+)\b"
                 r"|(\d{1,2}(?:\.\d+)*)\.?(?:\s|$)|([A-H](?:[.-]\d+)+)\s)", re.I)

FRONT_FIELDS = ("title", "authors", "edition", "year", "publisher", "language", "source_file")
RULES = {"chapter_level": int, "chapter_regex": str, "running_heads": str, "keep_dropped": str,
         "no_printed_pages": bool, "layer_clean": bool, "layer_trusted": bool,
         "layer_from_ocr": bool, "drop_cjk_cyrillic": bool, "pdf_link": str, "ocr_lang": str,
         "notes": str, "fixes": dict, "margin_labels": list, "line_numbers": bool,
         "drop_caps": bool}
MARGIN_MIN = 5              # margin labels on one page before they are taken for tabs
DROP_CAP = 2.0              # a drop cap is this many times the page's usual type size
LINE_NUMBERS = 5            # margin numbers in a column before they count as line numbers
FIXES = {"blank_pages": "pages", "no_restore": "pages", "drop": ("start",),
         "keep": ("start",), "replace": ("old", "new")}


class MdBookError(Exception):
    """The export, PDF or book file cannot be used; the message is meant for the user."""


def load_book(path) -> dict:
    """The book file: front-matter fields and rules. Unknown keys are refused (a typo would
    otherwise turn a rule off without a word)."""
    try:
        book = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise MdBookError(f"cannot read the book file {path}: {e}") from None
    return check_book(book)


def check_book(book) -> dict:
    if not isinstance(book, dict):
        raise MdBookError("the book file must hold one JSON object")
    for key in ("title", "language"):
        if not isinstance(book.get(key), str) or not book[key].strip():
            raise MdBookError(f"the book file needs '{key}'")
    for key, value in book.items():
        if key in FRONT_FIELDS:
            continue
        if key not in RULES:
            raise MdBookError(f"the book file has an unknown key '{key}'")
        if not isinstance(value, RULES[key]) or (RULES[key] is int and isinstance(value, bool)):
            raise MdBookError(f"'{key}' in the book file must be {RULES[key].__name__}")
    check_fixes(book.get("fixes", {}))
    labels = book.get("margin_labels", [])
    if not all(isinstance(x, str) and x.strip() for x in labels):
        raise MdBookError("'margin_labels' in the book file must be a list of labels")
    for key in ("chapter_regex", "running_heads", "keep_dropped"):
        if key in book:
            try:
                re.compile(book[key])
            except re.error as e:
                raise MdBookError(f"'{key}' in the book file is not a valid pattern: {e}") from None
    return book


def check_fixes(fixes) -> None:
    for kind, value in fixes.items():
        if kind not in FIXES:
            raise MdBookError(f"unknown fix '{kind}' (known: {', '.join(FIXES)})")
        if FIXES[kind] == "pages":
            if not isinstance(value, dict):
                raise MdBookError(f"fix '{kind}' must map page numbers to reasons")
            for page, why in value.items():
                if not str(page).isdigit() or not isinstance(why, str):
                    raise MdBookError(f"fix '{kind}': '{page}' is not a page number with a reason")
            continue
        if not isinstance(value, list):
            raise MdBookError(f"fix '{kind}' must be a list")
        for item in value:
            if not isinstance(item, dict):
                raise MdBookError(f"fix '{kind}': every entry is an object")
            page = item.get("page")
            if not ((isinstance(page, int) and not isinstance(page, bool) and page > 0)
                    or (page == "*" and kind != "keep")):
                raise MdBookError(f"fix '{kind}': page must be a page number"
                                  + ("" if kind == "keep" else " or '*'") + f", not {page!r}")
            for key in FIXES[kind]:
                if not isinstance(item.get(key), str) or (key != "new" and not item[key]):
                    raise MdBookError(f"fix '{kind}' on page {page} needs '{key}'")


def slugify(s, n=50):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:n].rstrip("-") or "untitled"


def yaml_str(v):
    if v is None:
        return "null"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(yaml_str(x) for x in v) + "]"
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def front(fields):
    return "---\n" + "".join(f"{k}: {yaml_str(v)}\n" for k, v in fields.items()) + "---\n\n"


def read_pages(export) -> dict:
    pages = {}
    folder = Path(export) / "pages"
    if not folder.is_dir():
        raise MdBookError(f"{export} is not a math-export folder (no pages folder)")
    for f in sorted(folder.glob("p*.md"), key=lambda f: page_key(f.stem)):
        text = f.read_text(encoding="utf-8")
        flags_f = f.with_suffix(".flags.json")
        flags = json.loads(flags_f.read_text(encoding="utf-8")) if flags_f.exists() else []
        lines = text.splitlines()
        m = MARK.match(lines[0]) if lines else None
        if not m:
            raise MdBookError(f"{f}: no page marker on the first line")
        fp = int(m.group(2))
        printed = m.group(1)
        inferred = next((fl.get("value") for fl in flags if fl.get("type") == "label_inferred"),
                        None)
        body = text.split("\n", 1)[1] if "\n" in text else ""
        pages[fp] = {"printed": printed, "inferred": inferred, "body": body.split("\n"),
                     "flags": flags}
    if not pages:
        raise MdBookError(f"{folder} holds no page files")
    return pages


ALIEN = re.compile(r"[\u0400-\u04ff\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]")   # Cyrillic, CJK


def norm(t):
    return " ".join(t.split())


def drop_paragraphs(body, starts):
    """Remove the blank-line separated paragraphs whose text starts with one of `starts`;
    returns (lines kept, paragraphs removed)."""
    keys = [norm(x)[:50] for x in starts]
    paras, cur = [], []
    for ln in body:
        if ln.strip():
            cur.append(ln)
        else:
            if cur:
                paras.append(cur)
                cur = []
            paras.append([ln])
    if cur:
        paras.append(cur)
    kept, removed = [], []
    for para in paras:
        text = norm("\n".join(para))
        if text and any(k and text.startswith(k) for k in keys):
            removed.append(text)
        else:
            kept.extend(para)
    return kept, removed


def remove_inventions(book, pages, doc):
    """A paragraph flagged only for a low Tesseract share is kept when the PDF's own text layer
    holds it: Tesseract reads nothing on a table printed sideways. The engine reads only the
    image, so hidden layer text cannot vouch for an invention. The book's fixes come next."""
    fx = book.get("fixes", {})
    for fp, pg in pages.items():
        gone = []
        reason = fx.get("blank_pages", {}).get(str(fp))
        if reason:
            gone.append({"why": "fix: " + reason, "text": norm("\n".join(pg["body"]))})
            pg["body"], pg["blank"] = [], True
        starts, weak = [], []
        for fl in pg["flags"]:
            if (fl.get("type") != "invention_suspect"
                    or str(fl.get("start", "")).startswith("[Figure")):
                continue
            rule = fl.get("rule") or []
            share = fl.get("share")
            if rule:
                starts.append(fl["start"])
            elif share is not None and float(share) < 0.2:
                weak.append(fl["start"])
        keep = [k["start"] for k in fx.get("keep", []) if k["page"] == fp]
        starts = [st for st in starts if not any(st.startswith(k[:40]) for k in keep)]
        weak = [st for st in weak if not any(st.startswith(k[:40]) for k in keep)]
        if weak:
            flat = squash(doc[fp - 1].get_text())
            for st in weak:
                paras = drop_paragraphs(pg["body"], [st])[1]
                if paras and all(chunks_found(t, flat) >= 0.6 for t in paras):
                    pg.setdefault("kept_layer", []).extend(paras)
                else:
                    starts.append(st)
        if starts:
            pg["body"], removed = drop_paragraphs(pg["body"], starts)
            gone += [{"why": "flagged invention", "text": t} for t in removed]
        for d in fx.get("drop", []):
            if d["page"] in (fp, "*"):
                pg["body"], removed = drop_paragraphs(pg["body"], [d["start"]])
                gone += [{"why": "fix: " + d.get("reason", "drop"), "text": t} for t in removed]
        for r in fx.get("replace", []):
            if r["page"] in (fp, "*"):
                new = [ln.replace(r["old"], r["new"]) for ln in pg["body"]]
                if new != pg["body"]:
                    pg.setdefault("replaced", []).append(f"{r['old']} -> {r['new']}")
                pg["body"] = new
        if book.get("drop_cjk_cyrillic"):
            body = []
            for ln in pg["body"]:
                if ALIEN.search(ln):
                    gone.append({"why": "CJK/Cyrillic line", "text": ln.strip()})
                else:
                    body.append(ln)
            pg["body"] = body
        if gone:
            pg["inventions"] = gone


def keep_dropped(book, pages):
    rx = book.get("keep_dropped")
    if not rx:
        return
    rx = re.compile(rx)
    for pg in pages.values():
        for fl in pg["flags"]:
            t = " ".join(str(fl.get("text", "")).split())
            if (fl.get("type") == "dropped" and fl.get("what") in ("running_head", "running_foot")
                    and rx.match(t)):
                pg["body"] += ["", t]
                pg.setdefault("kept", []).append(t)


LABEL = re.compile(r"^(table|figure|tabla|figura|exhibit)\s+[\dA-Z][\w.\-]*", re.I)


def keep_labels(pages):
    """Table and figure labels the engine took for running heads or feet ('TABLE 13.19' over
    a table, 'Table D2 - Occurrence (O)' under one) go back at the top or the foot
    of their page, unless the page already has them."""
    for pg in pages.values():
        starts = [squash(re.sub(r"^[\s*#\[>]+", "", ln)) for ln in pg["body"]]
        for fl in pg["flags"]:
            t = " ".join(str(fl.get("text", "")).split())
            if (fl.get("type") == "dropped" and fl.get("what") in ("running_head", "running_foot")
                    and LABEL.match(t) and not any(x.startswith(squash(t)) for x in starts)):
                if fl["what"] == "running_head":
                    pg["body"] = ["", t, ""] + pg["body"]
                else:
                    pg["body"] = pg["body"] + ["", t]
                pg.setdefault("labels", []).append(t)
                starts.append(squash(t))


def strip_running_heads(book, pages):
    rx = book.get("running_heads")
    if not rx:
        return
    rx = re.compile(rx, re.I)
    inner = re.compile(rx.pattern.lstrip("^").rstrip("$"), re.I)
    for pg in pages.values():
        body = pg["body"]
        idx = [i for i, ln in enumerate(body) if ln.strip()]
        for i in set(idx[:2] + idx[-2:]):
            if rx.match(re.sub(r"^#+\s*", "", body[i]).strip()):
                pg.setdefault("heads", []).append(body[i].strip())
                body[i] = ""
        for i in idx:                       # a head the engine merged into a figure caption
            m = re.match(r"^\[Figure(?: [^\]:]+)?: ", body[i])
            if m:
                h = inner.match(body[i][m.end():])
                if h:
                    rest = body[i][m.end() + h.end():].strip()
                    pg.setdefault("heads", []).append(h.group(0))
                    body[i] = "[Figure: " + (rest if rest.strip(" ]") else "no caption]")


def _label(line):
    """The text of a line that may be a margin label: alone, as a heading below the first
    level, quoted, or as a one-cell table row."""
    s = line.strip()
    m = re.match(r"^(?:#{2,6} |> )(.*)$", s) or re.match(r"^\| (.*) \|$", s)
    return " ".join((m.group(1) if m else s).split())


def strip_margin_labels(book, pages):
    labels = {" ".join(x.split()) for x in book.get("margin_labels", [])}
    if not labels:
        return
    need = min(MARGIN_MIN, len(labels))
    for pg in pages.values():
        body = pg["body"]
        hits = [i for i, ln in enumerate(body) if _label(ln) in labels]
        dropped = sum(fl.get("type") == "dropped" and fl.get("what") == "banner"
                      and " ".join(fl.get("text", "").split()) in labels for fl in pg["flags"])
        if not hits or len(hits) + dropped < need:   # with those the engine itself dropped
            continue
        drop = set(hits)
        for i, ln in enumerate(body):            # the rule line of a one-cell table of labels
            if ln.strip() == "|---|" and (i - 1 in drop or i + 1 in drop):
                drop.add(i)
        pg["margin_labels"] = [body[i].strip() for i in hits]
        kept = []
        for i, ln in enumerate(body):
            if i in drop or (not ln.strip() and kept and not kept[-1].strip()):
                continue                         # the label, or the blank line it leaves doubled
            kept.append(ln)
        pg["body"] = kept


def margin_numbers(page, column=None) -> tuple[dict, float | None]:
    """({number: first word of the line beside it}, the column's right edge) for a column
    of line numbers in the page margin: LINE_NUMBERS or more whole numbers at one x,
    rising by one down the page, with nearly all of the page's other words on one side of
    them. With ``column`` (the right edge the book's other pages gave), a shorter rising
    run at that x counts too: a page that is mostly a table has few numbered lines."""
    words = page.get_text("words")
    digits = [w for w in words if w[4].isdigit()]
    best = []
    for w in digits:
        if column is not None and abs(w[2] - column) > 3:
            continue
        col = sorted((v for v in digits if abs(v[2] - w[2]) <= 3), key=lambda v: v[1])
        run = [col[0]] if col else []
        for v in col[1:]:
            if int(v[4]) == int(run[-1][4]) + 1:
                run.append(v)
            elif len(run) < LINE_NUMBERS:
                run = [v]
        if len(run) > len(best):
            best = run
    if len(best) < (1 if column is not None else LINE_NUMBERS):
        return {}, None
    x0, x1 = min(v[0] for v in best), max(v[2] for v in best)
    ids = {id(v) for v in best}
    others = [v for v in words if id(v) not in ids]
    right = sum(v[0] >= x1 - 1 for v in others)
    left = sum(v[2] <= x0 + 1 for v in others)
    if max(right, left) < 0.95 * len(others):
        return {}, None
    out = {}
    for v in best:
        mid, half = (v[1] + v[3]) / 2, (v[3] - v[1]) / 2
        beside = sorted((o for o in others if abs((o[1] + o[3]) / 2 - mid) <= half),
                        key=lambda o: o[0])
        out[int(v[4])] = beside[0][4] if beside else ""
    return out, x1


def strip_line_numbers(book, pages, doc):
    if not book.get("line_numbers"):
        return
    found = {fp: margin_numbers(doc[fp - 1]) for fp in pages if fp <= doc.page_count}
    edges = sorted(x for _, x in found.values() if x is not None)
    if not edges:
        return
    column = edges[len(edges) // 2]              # the book's line-number column
    last = 0
    for fp in sorted(found):
        nums = found[fp][0]
        if not nums:                             # a page with few numbered lines: the same
            nums = margin_numbers(doc[fp - 1], column)[0]      # column, numbering going on
            if nums and min(nums) <= last:
                nums = {}
        if not nums:
            continue
        last = max(nums)
        pg = pages[fp]
        body, removed = pg["body"], []
        for i, ln in enumerate(body):
            toks = ln.split()
            if toks and all(x.isdigit() and int(x) in nums for x in toks):
                removed.append(ln.strip())       # a line of margin numbers only
                body[i] = ""
                continue
            m = re.match(r"^((?:#+ )?)(\d+) (\S+)", ln)
            if m and int(m.group(2)) in nums and nums[int(m.group(2))] == m.group(3):
                removed.append(m.group(2))       # the number read as the line's first word
                body[i] = m.group(1) + ln[m.end(2) + 1:]
        if removed:
            pg["line_numbers"] = removed


def drop_caps(page) -> list:
    """[(letter, words that follow it)]: a single capital at least DROP_CAP times the
    page's usual type size, with the line of text that starts at its right, near its top."""
    spans = [s for b in page.get_text("dict")["blocks"] if b["type"] == 0
             for ln in b["lines"] for s in ln["spans"] if s["text"].strip()]
    if not spans:
        return []
    sizes = sorted((s["size"], len(s["text"])) for s in spans)
    half, acc, usual = sum(n for _, n in sizes) / 2, 0, sizes[-1][0]
    for size, n in sizes:                        # the median size, by characters
        acc += n
        if acc >= half:
            usual = size
            break
    out = []
    for cap in spans:
        letter = cap["text"].strip()
        if len(letter) != 1 or not letter.isupper() or cap["size"] < DROP_CAP * usual:
            continue
        x0, y0, x1, y1 = cap["bbox"]
        beside = [s for s in spans if s is not cap and abs(s["bbox"][0] - x1) <= 0.3 * cap["size"]
                  and y0 - 2 <= s["bbox"][1] <= y0 + 0.5 * (y1 - y0)]
        if beside:
            first = min(beside, key=lambda s: s["bbox"][1])
            out.append((letter, " ".join(first["text"].split())))
    return out


def restore_drop_caps(book, pages, doc):
    if not book.get("drop_caps"):
        return
    for fp, pg in pages.items():
        if fp > doc.page_count:
            continue
        for letter, rest in drop_caps(doc[fp - 1]):
            start = " ".join(rest.split()[:3])
            at = [i for i, ln in enumerate(pg["body"]) if start and ln.startswith(start)]
            if len(at) == 1:                     # the engine left the capital out
                pg["body"][at[0]] = letter + pg["body"][at[0]]
                pg.setdefault("drop_caps", []).append(letter + start)


SPANS = re.compile(r"\[\{'type': '[a-z_]+', 'content': .*?\}\]")


def unspan(line):
    """The engine sometimes writes rich-text spans as a Python list
    ([{'type': 'text', 'content': 'http://...', 'styles': ['bold']}]): keep the text."""
    def one(m):
        try:
            items = ast.literal_eval(m.group(0))
            return "".join(str(it.get("content", "")) for it in items)
        except (ValueError, SyntaxError):
            return m.group(0)
    return SPANS.sub(one, line)


def marker(fp, pg):
    if pg["printed"]:
        return f"<!-- page {fp} (printed p. {pg['printed']}) -->"
    if pg["inferred"]:
        return f"<!-- page {fp} (printed p. ~{pg['inferred']}) -->"
    return f"<!-- page {fp} -->"


def heading_level(level, title, first_page):
    m = NUM.match(title)
    if m:
        depth = 1 if m.group(1) else len(re.split(r"[.-]", m.group(2) or m.group(3)))
        if depth == 1 and not first_page:
            return max(2, level)
        return min(depth, 6)
    return level if first_page or level > 1 else 2


def join_split_headings(body, joins):
    """A numbered heading the engine cut in two ('1.4 Product/Process' + '## Assumptions', or
    '1.10 Preliminary Process Flow' + 'Chart'): the next line is taken into the heading when
    it is a short unnumbered heading or a plain line of up to 3 capitalised words."""
    body = list(body)
    i = 0
    while i < len(body):
        h = HEAD.match(body[i])
        if (h and NUM.match(h.group(2).strip())
                and not re.search(r"[).?!:]$", body[i].rstrip())):
            j = i + 1
            while j < len(body) and not body[j].strip():
                j += 1
            if j < len(body):
                nxt = body[j].strip()
                h2 = HEAD.match(nxt)
                tail = None
                if (h2 and not NUM.match(h2.group(2)) and len(h2.group(2).split()) <= 4
                        and not h2.group(2).rstrip().endswith(")")):
                    tail = h2.group(2).strip()
                elif (not h2 and 1 <= len(nxt.split()) <= 3 and nxt[0].isupper()
                      and not re.search(r"[.:;,!?)\]]$", nxt) and not FIG.match(nxt)):
                    tail = nxt
                if (tail and re.search(r"[a-z]", h.group(2)) and tail.isupper()
                        and len(re.sub(r"\W", "", tail)) > 1):
                    tail = None          # 'CHAPTER OUTLINE' under a mixed-case chapter title
                if tail and not tail[0].isdigit():
                    joins.append(f"{body[i].lstrip('#').strip()} + {tail}")
                    body[i] = body[i].rstrip() + " " + tail
                    del body[i + 1:j + 1]
        i += 1
    return body


def number_chapter_heading(text, c, pages, log):
    """'# The DMAIC Process' -> '# 2 The DMAIC Process' when the bookmark reads 'Chapter 2: THE
    DMAIC PROCESS': the engine kept the number on some chapter openers and not on others. A
    title the engine dropped as a running head on the opener (seen after a part
    opener) is put back as a heading at that page."""
    title = c["title"]
    m = re.match(r"(?:chapter|cap[ií]tulo)\s+(\d+)\s*[:.\-–]?\s*(.+)", title, re.I)
    if not m:
        return text
    want = re.sub(r"\W+", " ", m.group(2)).strip().lower()
    lines = text.split("\n")
    for k, ln in enumerate(lines[:80]):
        h = HEAD.match(ln)
        got = re.sub(r"\W+", " ", h.group(2)).strip().lower() if h else ""
        core = re.sub(r"^(?:chapter |cap[ií]tulo )?\d+ ", "", got)
        if h and re.fullmatch(r"(?:chapter|cap[ií]tulo) \d+", got):
            return text                          # '# Chapter 5' heads the chapter
        if h and core == want and core != got:
            return text                          # numbered already ('Chapter 1 Plan and ...')
        if h and got == want:
            lines[k] = ln[:h.start(2)] + m.group(1) + " " + ln[h.start(2):]
            log.append(lines[k].lstrip("#").strip())
            return "\n".join(lines)
    for fp in range(c["start"], min(c["start"] + 4, c["end"] + 1)):
        for fl in pages.get(fp, {}).get("flags", []):
            t = " ".join(str(fl.get("text", "")).split())
            if (fl.get("type") == "dropped" and fl.get("what") == "running_head"
                    and re.sub(r"\W+", " ", t).strip().lower() == want):
                at = re.search(rf"^<!-- page {fp}\b.*$", text, re.M)
                if not at:
                    return text
                lvl = "##" if re.search(r"^# ", text[:at.start()], re.M) else "#"
                head = f"{lvl} {m.group(1)} {t}"
                log.append(head + " (restored)")
                return f"{text[:at.end()]}\n\n{head}\n{text[at.end():]}"
    return text


def render_page(fp, pg, first_page):
    """The page file as math-export wrote it (its spacing kept, so a paragraph that runs
    over the page break stays joined), with only the marker, headings and figures changed."""
    out = [marker(fp, pg)]
    figs = list(pg.get("figure_files") or [])        # the figure map's images, in order
    for ln in join_split_headings(pg["body"], pg.setdefault("joins", [])):
        ln = unspan(ln)
        ln = re.sub(r"<eq>(.*?)</eq>", r"\\(\1\\)", ln)   # math in table cells, as inline LaTeX
        # the engine's '\\$' (shows a backslash) -> '\$', a literal dollar
        ln = ln.replace("\\\\$", "\\$")
        if REMARK.match(ln):
            pg.setdefault("remarks", []).append(ln.strip())
            continue
        h = HEAD.match(ln)
        if h:
            lvl = heading_level(len(h.group(1)), h.group(2).strip(), first_page)
            ln = "#" * lvl + " " + h.group(2).strip()
        f = FIG.match(ln.strip())
        if f:
            num, cap = (f.group(1) or "").strip(), (f.group(2) or "").strip()
            m = re.match(r"-(\d+)\.?\s+(.*)$", cap)
            if m and num[-1:].isdigit():          # 'Figure 4.4: -2 ...' was 'Figure 4.4-2 ...'
                num, cap = f"{num}-{m.group(1)}", m.group(2)
            label = f"Figure {num}" if num else ""
            if cap and cap != "no caption":
                text = f"{label}: {cap}" if label else cap
                ln = f"*{text}* [figure: page {fp}]"
            else:
                ln = f"*{label}* [figure: page {fp}]" if label else f"[figure: page {fp}]"
            if figs:
                ln += f"\n\n![{label or 'figure'}]({figs.pop(0)})"
        out.append(ln)
    text = "\n".join(out)
    text = text if text.endswith("\n") else text + "\n"
    if pg.get("extras"):
        quoted = "\n>\n".join("> " + t for t in pg["extras"])
        text += f"\n*[not in the conversion above, restored: page {fp}]*\n\n{quoted}\n\n"
    return text


FRONT = re.compile(r"^(cover|half title|title page|copyright( page)?|p[aá]gina legal|(brief )?"
                   r"(table of )?contents( of bonus cd)?|[íi]ndice|list of (tables|figures)|"
                   r"disclaimer|"
                   r"inside front cover|figures)$", re.I)


BACK = re.compile(r"^(back cover|inside back cover)$", re.I)


PART = re.compile(r"^(part|parte)\b", re.I)


def chapters(book, toc, n_pages):
    """Chapter ranges from the bookmarks: those at chapter_level (or matching the book's
    chapter_regex at any level), plus higher-level entries that are not part openers. Part
    openers fold into the chapter that follows; front-matter furniture at the start and
    back covers at the end are not chapters; bookmarks on one page are merged."""
    lvl, rx = book.get("chapter_level", 1), book.get("chapter_regex")
    toc = [(l, " ".join(t.split()), p) for l, t, p, *_ in toc]
    cands = []
    for l, title, page in toc:
        if rx:
            ok = re.match(rx, title, re.I) or PART.match(title)
        else:
            ok = l <= lvl
        if ok and page > 1:
            cands.append({"title": title, "start": page, "part": None, "level": l})
    out, pending_part = [], None
    for c in cands:
        if PART.match(c["title"]):
            pending_part = c
            continue
        if pending_part and 0 <= c["start"] - pending_part["start"] <= 2:
            c = {**c, "start": pending_part["start"], "part": pending_part["title"]}
        elif pending_part:
            out.append(pending_part)
        pending_part = None
        out.append(c)
    if pending_part:
        out.append(pending_part)
    out = [c for c in out if not BACK.match(c["title"])]
    while out and FRONT.match(out[0]["title"]):
        out.pop(0)                    # furniture before the first chapter: front matter
    merged = []
    for c in sorted(out, key=lambda c: c["start"]):
        if (merged and FRONT.match(c["title"].split("; ")[0])
                and FRONT.match(merged[-1]["title"].split("; ")[-1])):
            merged[-1]["title"] += "; " + c["title"]      # contents, list of tables, ...: one file
            continue
        if merged and merged[-1]["start"] == c["start"]:
            if c["level"] <= merged[-1]["level"] or rx:
                merged[-1]["title"] += "; " + c["title"]
            continue
        merged.append(c)
    for a, nxt in zip(merged, merged[1:] + [None]):
        a["end"] = (nxt["start"] - 1) if nxt else n_pages
    return merged


def chapter_heading(text, title):
    """A chapter whose text has no # heading: promote the opener page's first heading when it
    is the bookmark title, else put the bookmark title after the first page marker."""
    first, _, rest = text.partition("\n")
    page1 = rest.split("<!-- page ", 1)[0]
    want = set(re.findall(r"\w+", title.lower()))
    for m in re.finditer(r"^#{2,6} (.+)$", page1, re.M):
        got = set(re.findall(r"\w+", m.group(1).lower()))
        if want and len(want & got) >= 0.6 * len(want):
            return f"{first}\n{rest[:m.start()]}# {m.group(1)}{rest[m.end():]}"
        break                                   # only the page's first heading counts
    return f"{first}\n\n# {title}\n\n{rest}"


def ocr_layer_pages(book, doc) -> set:
    """File pages whose text layer came from OCR: every page when the book says so
    (layer_from_ocr: a scanner's own OCR), else the pages carrying Tesseract's invisible
    GlyphLessFont (g-pdf's ocr command)."""
    if book.get("layer_from_ocr"):
        return set(range(1, doc.page_count + 1))
    return {i + 1 for i, page in enumerate(doc)
            if any("GlyphLess" in f[3] for f in page.get_fonts())}


def ocr_label(book, n_ocr, n) -> str:
    if book.get("layer_from_ocr"):
        return "full"
    return "none" if n_ocr == 0 else ("full" if n_ocr >= 0.9 * n else "partial")


def pdf_link(book, pdf, out_dir) -> str:
    if book.get("pdf_link"):
        return book["pdf_link"]
    try:
        return Path(os.path.relpath(Path(pdf).resolve(), Path(out_dir).resolve())).as_posix()
    except ValueError:                     # another drive (Windows)
        return Path(pdf).resolve().as_posix()


def check_out_dir(out_dir, force) -> list:
    """The Markdown files already in OUTDIR. A folder that holds anything is refused unless
    `force`; even then only the files this run writes are replaced."""
    out_dir = Path(out_dir)
    if out_dir.exists() and not out_dir.is_dir():
        raise MdBookError(f"{out_dir} is not a folder")
    if out_dir.is_dir() and any(out_dir.iterdir()) and not force:
        raise MdBookError(f"{out_dir} is not empty (use --force to replace the files this "
                          "run writes; other files are kept and listed)")
    return sorted(p.name for p in out_dir.glob("*.md")) if out_dir.is_dir() else []


def load_figures(path) -> dict:
    """A figure map: {"pages": {"12": ["figures/p0012-1.png", ...]}} (or the pages object
    alone); the files are linked as given, relative to the output folder."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise MdBookError(f"cannot read the figure map {path}: {e}") from None
    pages = data.get("pages", data) if isinstance(data, dict) else None
    if not isinstance(pages, dict) or not all(
            str(k).isdigit() and isinstance(v, list) and all(isinstance(x, str) for x in v)
            for k, v in pages.items()):
        raise MdBookError(f"{path} is not a figure map (page number -> list of image files)")
    return pages


def assemble(export, pdf, book, out_dir, name=None, seen=None, force=False,
             figures=None) -> dict:
    """Write the book's Markdown into `out_dir`; return the report. `seen` is an ImageText
    (Tesseract) for the restore step; it is needed unless the book's layer_trusted is set.
    `figures` maps a page number (as text) to its image files, linked in marker order."""
    book = check_book(book)
    export, out_dir = Path(export), Path(out_dir)
    name = name or out_dir.name
    if not Path(pdf).is_file():
        raise MdBookError(f"{pdf} not found")
    if not book.get("layer_trusted") and seen is None:
        raise MdBookError("the restore step needs Tesseract unless the book sets layer_trusted")
    pages = read_pages(export)
    text_md = export / "text.md"
    if not text_md.is_file():
        raise MdBookError(f"{text_md} not found (math-export writes it)")
    before = check_out_dir(out_dir, force)
    try:
        doc = pymupdf.open(pdf)
    except Exception as e:  # noqa: BLE001 - PyMuPDF raises several types for a bad file
        raise MdBookError(f"cannot open {pdf}: {e}") from None
    n = doc.page_count
    beyond = sorted(p for p in pages if p > n)
    if beyond:
        raise MdBookError(f"the export has pages the PDF does not ({beyond[:5]}): "
                          "is this the PDF the export was made from?")
    missing = [p for p in range(1, n + 1) if p not in pages]
    if book.get("no_printed_pages"):       # e-book without folios: the engine's labels are guesses
        for pg in pages.values():
            pg["printed"], pg["inferred"] = "", None
    remove_inventions(book, pages, doc)
    strip_line_numbers(book, pages, doc)
    strip_margin_labels(book, pages)
    restore_drop_caps(book, pages, doc)
    strip_running_heads(book, pages)
    keep_dropped(book, pages)
    keep_labels(pages)
    ocr_pages = ocr_layer_pages(book, doc)
    vocab = vocab_of(text_md.read_text(encoding="utf-8"))
    tabs = {" ".join(x.split()) for x in book.get("margin_labels", [])}
    for fp, pg in pages.items():
        if pg.get("blank"):
            pg["extras"], pg["n_banner"], pg["recall"] = [], 0, 1.0
            continue
        ctx = "\n".join("\n".join(pages[q]["body"]) for q in (fp - 1, fp + 1) if q in pages)
        hidden = []
        ban, blocks, rec = page_extras(doc[fp - 1], "\n".join(pg["body"]), pg["flags"], vocab,
                                       fp in ocr_pages, ctx, seen, hidden,
                                       book.get("layer_clean", False),
                                       book.get("layer_trusted", False))
        if hidden:
            pg["hidden"] = hidden
        if tabs:                             # tabs the engine dropped as banners stay out
            pg["margin_labels"] = pg.get("margin_labels", []) + [b for b in ban if b in tabs]
            ban = [b for b in ban if b not in tabs]
        why = book.get("fixes", {}).get("no_restore", {}).get(str(fp))
        if blocks and why:                   # figure-box text: the figure marker stands for it
            pg["not_restored"], blocks = {"why": why, "text": blocks}, []
        pg["extras"], pg["n_banner"], pg["recall"] = ban + blocks, len(ban), rec
    ocr = ocr_label(book, len(ocr_pages), n)
    base = {k: book.get(k) for k in FRONT_FIELDS}
    base["pdf"] = pdf_link(book, pdf, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    chaps = chapters(book, doc.get_toc(), n)
    files = []
    if chaps and chaps[0]["start"] > 1:
        chaps.insert(0, {"title": "Front matter", "start": 1, "end": chaps[0]["start"] - 1,
                         "part": None, "front": True})
    for p in pages:
        pages[p]["figure_files"] = list((figures or {}).get(str(p), []))
    body_all = []
    numbered = []
    written = []
    for i, c in enumerate(chaps):
        num = 0 if c.get("front") else i + (0 if chaps[0].get("front") else 1)
        fname = f"{num:02d}-{'front-matter' if c.get('front') else slugify(c['title'])}.md"
        printed = [pages[p]["printed"] for p in range(c["start"], c["end"] + 1)
                   if p in pages and pages[p]["printed"]]
        fields = {**base, "pages": f"{c['start']}-{c['end']}",
                  "printed_pages": f"{printed[0]}-{printed[-1]}" if printed else None,
                  "ocr": ocr, "chapter": c["title"]}
        if c.get("part"):
            fields["part"] = c["part"]
        text = "".join(render_page(p, pages[p], p == c["start"])
                       if p in pages else f"<!-- page {p}: not converted -->\n"
                       for p in range(c["start"], c["end"] + 1))
        if not c.get("front") and not re.search(r"^# ", text, re.M):
            text = chapter_heading(text, c["title"])
        text = number_chapter_heading(text, c, pages, numbered)
        (out_dir / fname).write_text(front(fields) + text, encoding="utf-8", newline="\n")
        written.append(fname)
        body_all.append(text)
        files.append({"file": fname, "chapter": c["title"], "pages": fields["pages"],
                      "printed_pages": fields["printed_pages"]})
    whole_text = "".join(body_all) if chaps else "".join(
        render_page(p, pages[p], p == 1) if p in pages else f"<!-- page {p}: not converted -->\n"
        for p in range(1, n + 1))
    whole = front({**base, "pages": n, "ocr": ocr}) + whole_text
    (out_dir / f"{name}.md").write_text(whole, encoding="utf-8", newline="\n")
    written.append(f"{name}.md")
    doc.close()
    def by_page(key):
        return {fp: pg[key] for fp, pg in sorted(pages.items()) if pg.get(key)}

    return {"name": name, "pages": n, "converted": len(pages), "missing": missing,
            "ocr": ocr, "chapters": files, "written": written,
            "other_files": [f for f in before if f not in written],
            "extras": {fp: {"banner": pg["n_banner"],
                            "blocks": len(pg["extras"]) - pg["n_banner"],
                            "words": sum(len(t.split()) for t in pg["extras"]),
                            "recall": round(pg["recall"], 3)}
                       for fp, pg in sorted(pages.items()) if pg["extras"]},
            "low_recall": {fp: round(pg["recall"], 3) for fp, pg in sorted(pages.items())
                           if pg["recall"] < 0.8},
            "inventions_removed": by_page("inventions"),
            "running_heads_removed": sum(len(pg.get("heads", [])) for pg in pages.values()),
            "running_heads": by_page("heads"),
            "replaced": by_page("replaced"),
            "remarks_removed": by_page("remarks"),
            "chapter_numbers_added": numbered,
            "labels_kept": by_page("labels"),
            "dropped_kept": by_page("kept"),
            "heading_joins": by_page("joins"),
            "margin_labels_removed": {fp: len(v) for fp, v in by_page("margin_labels").items()},
            "line_numbers_removed": {fp: len(v) for fp, v in by_page("line_numbers").items()},
            "drop_caps_restored": by_page("drop_caps"),
            "inventions_kept_in_layer": by_page("kept_layer"),
            "layer_text_unconfirmed": by_page("hidden"),
            "layer_text_not_restored": by_page("not_restored"),
            "figures_unlinked": by_page("figure_files"),
            "banner_unrestored": {fp: bad for fp in sorted(pages) if (bad := [
                b for b in banner_check(whole.split(f"<!-- page {fp} ")[1].split("<!-- page ")[0],
                                        pages[fp]["flags"]) if " ".join(b.split()) not in tabs])}}


def summary(r) -> str:
    """The report in a few lines, for the screen."""
    lines = [f"{r['name']}: {r['converted']}/{r['pages']} pages converted, "
             f"{len(r['chapters'])} chapter files + {r['name']}.md, ocr {r['ocr']}"]
    if r["missing"]:
        lines.append(f"  not converted: {len(r['missing'])} pages ({_short(r['missing'])})")
    words = sum(e["words"] for e in r["extras"].values())
    lines.append(f"  restored text on {len(r['extras'])} pages ({words} words); "
                 f"{len(r['layer_text_unconfirmed'])} pages have layer text not on the image")
    lines.append(f"  removed: inventions on {len(r['inventions_removed'])} pages, "
                 f"{r['running_heads_removed']} running heads, "
                 f"{sum(map(len, r['remarks_removed'].values()))} engine remarks")
    extra = [f"{sum(v.values())} margin labels on {len(v)} pages"
             for v in (r["margin_labels_removed"],) if v]
    extra += [f"{sum(v.values())} margin line numbers on {len(v)} pages"
              for v in (r["line_numbers_removed"],) if v]
    extra += [f"{sum(map(len, v.values()))} drop caps put back"
              for v in (r["drop_caps_restored"],) if v]
    if extra:
        lines.append("  also: " + "; ".join(extra))
    if r["banner_unrestored"]:
        bad = _short(sorted(r["banner_unrestored"]))
        lines.append(f"  banner text not restored on pages {bad}")
    if r["other_files"]:
        lines.append(f"  other Markdown files in the folder (not written by this run): "
                     f"{', '.join(r['other_files'])}")
    return "\n".join(lines)


def _short(nums, k=10) -> str:
    s = ", ".join(map(str, nums[:k]))
    return s + (", ..." if len(nums) > k else "")
