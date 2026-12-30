# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finishing steps for a book PDF (gpdf-cli strip-text, set-metadata, toc-bookmarks,
split-chapters, fix-sideways).

Every step writes new files, never the source: through ``ocr.save`` (a temporary file in
the output's folder, reopened and checked, then renamed). Steps that must not touch the
page images compare every image stream of every page byte for byte before and after, and
write nothing if one changed. (An uncompressed stream is Flate-compressed on save: lossless, but
its raw bytes then differ from the source's.)
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import unicodedata
from pathlib import Path

import pymupdf
from pymupdf import mupdf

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


def _annots_array(doc, page) -> str | None:
    """The page's /Annots as an array literal (an indirect array read through), or None."""
    kind, val = doc.xref_get_key(page.xref, "Annots")
    if kind == "xref":
        val = doc.xref_object(int(val.split()[0]), compressed=True)
        kind = "array" if val.startswith("[") else kind
    return val if kind == "array" else None


def strip_page_text(doc, index) -> None:
    """Remove every text object of page ``index``; images, vector art and annotations
    (links included: the same objects) are kept. Redacted in the unrotated frame,
    past the page edges (OCR words can sit just outside them)."""
    page = doc[index]
    annots = _annots_array(doc, page)      # the redaction drops links from it: set it back
    rot = page.rotation
    page.set_rotation(0)
    m = page.mediabox
    page.add_redact_annot(pymupdf.Rect(m.x0 - 2000, m.y0 - 2000, m.x1 + 2000, m.y1 + 2000))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    page.set_rotation(rot)
    if annots is not None:
        doc.xref_set_key(page.xref, "Annots", annots)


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
    redo a poor OCR layer). Only pages that draw an image are stripped: on a page without
    one the text is the printed text, so it is skipped and listed. Returns {"pages":
    [1-based, stripped], "skipped_no_image": [1-based], "output": str}."""
    src, out = Path(src), Path(out)
    check_output(src, out, force)
    doc = open_pdf(src)
    try:
        indices = select_pages(doc, pages)
        if not indices:
            raise FinishError("no page to strip (no page has text)" if pages == WITH_TEXT
                              else "no page selected")
        no_image = [i for i in indices if not doc[i].get_images()]
        indices = [i for i in indices if i not in no_image]
        if not indices:
            raise FinishError(f"no page to strip: p. {', '.join(str(i + 1) for i in no_image)} "
                              "draw no image, so their text is the printed text")
        strip_pages(doc, indices)
        save(doc, out)
    finally:
        doc.close()
    return {"pages": [i + 1 for i in indices], "skipped_no_image": [i + 1 for i in no_image],
            "output": str(out)}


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
    """Save ``doc`` to ``out``, its images checked against the source file ``src`` first: a
    failed check writes nothing, and an ``out`` from an earlier run stays."""
    with pymupdf.open(src) as ref:
        save(doc, out, check=lambda tmp: check_same_images(ref, tmp))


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


# --- toc-bookmarks ---------------------------------------------------------------------

NEAR = 3                    # pages either side searched for a better match of a weak entry


def _toc_words(s) -> list[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z]{4,}", s)


def title_share(title, text) -> float:
    """Share of the title's words (4+ letters) found in ``text``; 1.0 for a title without any."""
    tw, pw = _toc_words(title), set(_toc_words(text))
    return round(sum(w in pw for w in tw) / len(tw), 2) if tw else 1.0


def parse_toc_spec(text) -> tuple[list[dict], list[tuple[int, int, int]]]:
    """(entries, offsets) of a bookmark spec: one `level|page|title` line per entry, page a
    printed arabic number or `fN` for file page N; `#offset FROM-TO:N` lines say printed
    pages FROM..TO sit at file page printed+N (TO may be empty: to the end); other lines
    starting with # are comments."""
    entries, offsets = [], []
    for n, ln in enumerate(text.splitlines(), 1):
        if not ln.strip():
            continue
        try:
            if ln.startswith("#offset"):
                rng, k = ln.split()[1].split(":")
                a, b = rng.split("-")
                offsets.append((int(a), int(b) if b else 10**9, int(k)))
                continue
            if ln.startswith("#"):
                continue
            lvl, page, title = ln.split("|", 2)
            page, title = page.strip(), title.strip()
            if not title or not (page[1:] if page.startswith("f") else page).isdigit():
                raise ValueError
            entries.append({"line": n, "level": int(lvl), "page": page, "title": title})
        except ValueError:
            raise FinishError(f"spec line {n}: expected level|page|title (page 12 or f5) "
                              f"or #offset FROM-TO:N, got {ln!r}") from None
    if not entries:
        raise FinishError("the spec has no entries")
    prev = 0
    for e in entries:
        if not 1 <= e["level"] <= prev + 1:
            raise FinishError(f"spec line {e['line']}: level {e['level']} after level {prev} "
                              "(the first entry is level 1; a level goes down one at a time)")
        prev = e["level"]
    return entries, offsets


def place_toc(texts, entries, offsets, min_match=0.6) -> list[dict]:
    """Each entry with its file page (1-based or None), the evidence, and the share of its
    title's words on that page; a weak entry also gets the best page within NEAR. Printed
    numbers are placed by the declared offsets when there are any, else by the page
    numbers in the pages' running heads and feet (mathocr.pagemap.locate)."""
    from gpdf.pipeline.mathocr.pagemap import locate

    n = len(texts)
    printed = sorted({int(e["page"]) for e in entries if not e["page"].startswith("f")})
    if offsets:
        placed = {}
        for p in printed:
            k = next((k for a, b, k in offsets if a <= p <= b), None)
            f = p + k if k is not None and 1 <= p + k <= n else None
            placed[p] = {"file": f, "evidence": "declared offset" if f else "not_found"}
    else:
        placed = {r["printed"]: r for r in locate(texts, printed)}
    out = []
    for e in entries:
        e = dict(e)
        if e["page"].startswith("f"):
            f = int(e["page"][1:])
            e["file"], e["evidence"] = (f, "file page") if 1 <= f <= n else (None, "not_found")
        else:
            r = placed[int(e["page"])]
            e["file"], e["evidence"] = r["file"], r["evidence"]
        if e["file"] is not None:
            e["match"] = title_share(e["title"], texts[e["file"] - 1])
            if e["match"] < min_match:
                near = range(max(1, e["file"] - NEAR), min(n, e["file"] + NEAR) + 1)
                best = max(near, key=lambda f: title_share(e["title"], texts[f - 1]))
                e["best_near"] = {"file": best, "match": title_share(e["title"], texts[best - 1])}
        out.append(e)
    return out


def toc_bookmarks(src, spec, out=None, min_match=0.6, force=False) -> dict:
    """Place and check the bookmarks of ``spec`` (a file, see parse_toc_spec) on ``src``;
    with ``out``, write ``src`` with exactly these bookmarks (the old ones replaced). An
    entry that cannot be placed stops the write; a weak one is written where the spec
    says and reported, never moved."""
    src = Path(src)
    try:
        text = Path(spec).read_text(encoding="utf-8")
    except OSError as e:
        raise FinishError(f"cannot read the spec: {e}") from None
    entries, offsets = parse_toc_spec(text)
    if out is not None:
        check_output(src, out, force)
    doc = open_pdf(src)
    try:
        placed = place_toc([p.get_text() for p in doc], entries, offsets, min_match)
        unplaced = [e for e in placed if e["file"] is None]
        weak = [e for e in placed if "best_near" in e]
        res = {"entries": placed, "unplaced": unplaced, "weak": weak, "written": False,
               "offsets": sorted({e["file"] - int(e["page"]) for e in placed
                                  if e["file"] and not e["page"].startswith("f")})}
        if out is not None and not unplaced:
            doc.set_toc([[e["level"], e["title"], e["file"]] for e in placed])
            save_checked(doc, src, out)
            res["written"], res["output"] = True, str(out)
    finally:
        doc.close()
    return res


# --- fix-sideways ----------------------------------------------------------------------

TURNS = (90, 180, 270)


def _trial(data, indices, turn, tess, langs, jobs, layers=None):
    """Tesseract's reading of ``indices`` of a copy of the file, text stripped, turned by
    ``turn`` degrees (0 = as it is): {index: PageOcr}. With ``layers`` (a dict), each page's
    text-only PDF from Tesseract is kept there by index, to lay on the real page later."""
    from gpdf.pipeline import ocr

    def keep(page, textpdf):
        layers[page.number] = Path(textpdf).read_bytes()
        return ocr.overlay_page(page, textpdf)

    with pymupdf.open("pdf", data) as doc:
        strip_pages(doc, indices)
        for i in indices:
            doc[i].set_rotation((doc[i].rotation + turn) % 360)
        return dict(zip(indices, ocr.ocr_pages(doc, indices, tess, langs, jobs,
                                               place=ocr.overlay_page if layers is None
                                               else keep)))


def fix_sideways(src, out, pages, langs, turn=90, tess=None, jobs=None, force=False,
                 tesseract_exe=None) -> dict:
    """Turn sideways scanned pages upright (/Rotate + ``turn``, lossless) and give them a new
    OCR layer. Each page of ``pages`` is read by Tesseract as it is and turned, both without
    its old text; only a page whose turned reading has the higher mean confidence is turned
    in ``out`` (its old text layer replaced). The rest are left exactly as they were. Nothing
    is written when no page improves. Scanned pages only: a page without an image is not
    read, so it is never turned. Each page is read twice: the turned reading becomes the new
    layer (the trial copy and ``out`` get the same strip and turn, so the page is the same)."""
    from gpdf.pipeline import ocr, tesseract

    if turn not in TURNS:
        raise FinishError(f"--turn must be one of {', '.join(map(str, TURNS))}")
    src, out = Path(src), Path(out)
    check_output(src, out, force)
    doc = open_pdf(src)
    try:
        indices = parse_pages(pages, len(doc))
        tess = tess or tesseract.prepare(langs, tesseract_exe)
        jobs = max(1, jobs or (os.cpu_count() or 2) - 1)
        data = src.read_bytes()
        before = _trial(data, indices, 0, tess, langs, jobs)
        layers = {}
        after = _trial(data, indices, turn, tess, langs, jobs, layers)
        rows, better = [], []
        for i in indices:
            b, a = before[i], after[i]
            up = (a.status == ocr.OCR and a.mean_conf is not None
                  and (b.mean_conf is None or a.mean_conf > b.mean_conf))
            rows.append({"page": i + 1, "as_is": {"status": b.status, "mean_conf": b.mean_conf},
                         "turned": {"status": a.status, "mean_conf": a.mean_conf},
                         "turn": up})
            if up:
                better.append(i)
        res = {"turn": turn, "pages": rows, "turned": [i + 1 for i in better],
               "written": False}
        if better:
            strip_pages(doc, better)
            for i in better:
                doc[i].set_rotation((doc[i].rotation + turn) % 360)
            with tempfile.TemporaryDirectory(prefix="gpdf-sideways-") as tmp:
                for i in better:
                    layer = Path(tmp) / f"p{i + 1}.pdf"
                    layer.write_bytes(layers[i])
                    ocr.overlay(doc[i], layer)
            save_checked(doc, src, out)
            res["written"], res["output"] = True, str(out)
    finally:
        doc.close()
    return res


# --- split-chapters --------------------------------------------------------------------

def page_ranges(nums) -> str:
    """1-based page numbers as compact ranges: [1, 2, 3, 7] -> "1-3, 7"."""
    nums, out = sorted(nums), []
    for n in nums:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def parse_split_spec(text, count) -> list[dict]:
    """The parts of a split spec: one `name.pdf|from-to` line per output file (1-based
    file pages, or one page); lines starting with # are comments."""
    parts, seen = [], set()
    for n, ln in enumerate(text.splitlines(), 1):
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        try:
            name, rng = (s.strip() for s in ln.split("|"))
            a, _, b = rng.partition("-")
            a, b = int(a), int(b or a)
        except ValueError:
            raise FinishError(f"spec line {n}: expected name.pdf|from-to (e.g. "
                              f"ch01.pdf|25-66), got {ln!r}") from None
        if (Path(name).name != name or name.startswith(".")
                or not name.lower().endswith(".pdf")):
            raise FinishError(f"spec line {n}: {name!r} is not a plain .pdf file name")
        if name.lower() in seen:
            raise FinishError(f"spec line {n}: {name} is named twice")
        if not 1 <= a <= b <= count:
            raise FinishError(f"spec line {n}: pages {a}-{b} are outside 1-{count}")
        seen.add(name.lower())
        parts.append({"line": n, "name": name, "from": a, "to": b})
    if not parts:
        raise FinishError("the spec has no parts")
    return parts


def part_toc(toc, a, b) -> list[list]:
    """The bookmarks ([level, title, page], 1-based) on pages a..b, for a file of just
    those pages: each page moved to page - a + 1, each level one more than the number of
    its ancestors that are kept (a bookmark whose parent is outside moves up)."""
    out, stack = [], []                     # stack: kept? for each open ancestor
    for lvl, title, page, *_ in toc:
        del stack[lvl - 1:]
        keep = a <= page <= b
        if keep:
            out.append([sum(stack) + 1, title, page - a + 1])
        stack.append(keep)
    return out


_DRAWN_TEXT = pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_IGNORE_ACTUALTEXT


def _page_check(doc, i):
    """Page ``i``'s text as drawn (ActualText ignored: a tagged book's structure tree
    turns a drawn "-" into a soft hyphen, and parts drop that tree), the sha256 of each
    decoded image it draws and of its 72 dpi render (which shows a layer turned on or off)."""
    page = doc[i]
    return (page.get_text(flags=_DRAWN_TEXT),
            [hashlib.sha256(doc.xref_stream(x) or b"").hexdigest()
             for x, *_ in page.get_images(full=True)],
            hashlib.sha256(page.get_pixmap(dpi=72).samples).hexdigest())


def part_labels(rules, a, b) -> list[tuple[int, str, int]]:
    """The page label rules ([first page, its source], 0-based) for a file of just the pages
    a..b: [(first page there, source, how far its numbering has run by then)]."""
    out = []
    for start, rule in sorted(rules):
        if start <= a:
            out = [(0, rule, a - start)]
        elif start <= b:
            out.append((start - a, rule, 0))
    return out if not out or out[0][0] == 0 else [(0, "<<>>", 0), *out]


def _write_labels(part, labels) -> None:
    nums = []
    for start, rule, run in labels:
        x = part.get_new_xref()
        part.update_object(x, rule)
        if run and part.xref_get_key(x, "S")[0] != "null":
            first = part.xref_get_key(x, "St")
            part.xref_set_key(x, "St", str((int(first[1]) if first[0] == "int" else 1) + run))
        nums.append(f"{start} {x} 0 R")
    if nums:
        part.xref_set_key(part.pdf_catalog(), "PageLabels", f"<</Nums[{' '.join(nums)}]>>")


def _slug(title) -> str:
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > 50:                                     # cut at a word boundary
        cut = s[:51].rsplit("-", 1)[0]
        s = cut if len(cut) <= 50 else s[:50]
    return s or "part"


def bookmark_parts(toc, count, level=1) -> list[dict]:
    """Parts from the bookmarks: each one at ``level`` or above (1 = top) starts a part,
    which runs to the page before the next start (the last to the end). Several on one
    page start one part, named after the first. Names: NN-title.pdf, in page order."""
    starts = {}
    for lvl, title, page, *_ in toc:
        if lvl <= level and 1 <= page <= count:
            starts.setdefault(page, title)
    if not starts:
        raise FinishError(f"no bookmark at level {level} or above points at a page")
    pages = sorted(starts)
    width = max(2, len(str(len(pages))))
    return [{"line": None, "name": f"{k + 1:0{width}d}-{_slug(starts[a])}.pdf", "from": a,
             "to": pages[k + 1] - 1 if k + 1 < len(pages) else count}
            for k, a in enumerate(pages)]


def split_chapters(src, spec=None, out_dir=None, force=False, level=None,
                   write_spec=None) -> dict:
    """One PDF in ``out_dir`` per part of ``spec`` (a file, see parse_split_spec) or, with
    ``level``, of the bookmarks (bookmark_parts): the pages as they are (layers kept,
    structure tree and form definition dropped), the bookmarks (part_toc) and page labels in
    the range, no XMP and no document info but the title: the part's first bookmark. Every
    page's drawn text, decoded images and render are checked against the source before the
    file is put in place; one that fails is not written.
    Without ``out_dir``, check only: nothing is written but ``write_spec``, the parts
    as a spec file to edit and pass back as ``spec``."""
    src = Path(src)
    if (spec is None) == (level is None):
        raise FinishError("give either a spec or a bookmark level")
    if write_spec is not None and Path(write_spec).exists() and not force:
        raise FinishError(f"{write_spec} already exists (pass --force to replace it)")
    text = None
    if spec is not None:
        try:
            text = Path(spec).read_text(encoding="utf-8")
        except OSError as e:
            raise FinishError(f"cannot read the spec: {e}") from None
    doc = open_pdf(src)
    try:
        parts = (parse_split_spec(text, len(doc)) if text is not None
                 else bookmark_parts(doc.get_toc(simple=True), len(doc), level or 1))
        if write_spec is not None:
            how = f"the bookmarks (level {level})" if spec is None else Path(spec).name
            Path(write_spec).write_text(
                f"# {src.name}: parts from {how}; edit, then split-chapters --spec\n"
                + "".join(f"{p['name']}|{p['from']}-{p['to']}\n" for p in parts),
                encoding="utf-8")
        if out_dir is not None:
            for p in parts:
                check_output(src, Path(out_dir) / p["name"], force)
        toc = doc.get_toc(simple=True)
        form = bool(doc.is_form_pdf)
        for p in parts:
            p["pages"] = p["to"] - p["from"] + 1
            p["bookmarks"] = part_toc(toc, p["from"], p["to"])
            lines = [s.strip() for s in doc[p["from"] - 1].get_text().splitlines()]
            p["start"] = " / ".join(s for s in lines if s)[:70]
        if out_dir is not None:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            for p in parts:
                _write_part(doc, p, Path(out_dir) / p["name"])
        hits = [0] * len(doc)
        for p in parts:
            for i in range(p["from"] - 1, p["to"]):
                hits[i] += 1
    finally:
        doc.close()
    return {"parts": parts, "total_pages": sum(p["pages"] for p in parts),
            "left_out": [i + 1 for i, h in enumerate(hits) if not h],
            "overlap": [i + 1 for i, h in enumerate(hits) if h > 1],
            "written": out_dir is not None, "form_dropped": form}


def _write_part(doc, p, out) -> None:
    """Rearrange a fresh copy of the source down to the part's pages (``doc`` stays whole
    for the check). Unlike insert_pdf this keeps the layers' /OCProperties (default-OFF
    layers stay hidden); the structure tree is dropped (kept, a 33-page part of a tagged
    textbook was 110 MB), and so is the form definition. The source's document info and XMP
    describe the whole book, so a part gets none of them: its title is its first bookmark,
    the rest is left empty. Nothing is merged: see ocr.save."""
    a = p["from"] - 1
    labels = part_labels(doc._get_page_labels(), a, p["to"] - 1)

    def check(tmp):
        with pymupdf.open(tmp) as new:
            for k in range(len(new)):
                if _page_check(new, k) != _page_check(doc, a + k):
                    raise FinishError(f"{out.name}: page {k + 1} (source p. {a + k + 1}) differs "
                                      "from the source in text, images or rendering; it was "
                                      "not written")

    with pymupdf.open(doc.name) as part:
        mupdf.pdf_rearrange_pages2(pymupdf._as_pdf_document(part), list(range(a, p["to"])),
                                   mupdf.PDF_CLEAN_STRUCTURE_DROP)
        part._reset_page_refs()
        part.set_toc(p["bookmarks"])
        _write_labels(part, labels)
        part.set_metadata({})                   # a partial dict would keep the other fields
        if p["bookmarks"]:
            part.set_metadata({"title": p["bookmarks"][0][1]})
        part.del_xml_metadata()
        save(part, out, merge=False, check=check)
    p["output"], p["size"] = str(out), out.stat().st_size
