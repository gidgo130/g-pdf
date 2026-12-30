# SPDX-License-Identifier: AGPL-3.0-or-later
"""Redo an OCR text layer page by page, keeping whichever text is better (gpdf-cli ocr
--replace-if-better --reference DIR).

Which of two text layers is better cannot be told from the layers alone: Tesseract's
confidence exists only for the new one, and a word list cannot see a misread number. So
the judge is an independent reading of the same page images: a folder of per-page text
(a math-export folder's pages/pNNN.md, or pNNN.md / pNNN.txt files), file page 1 = p001.

A page takes the new text only when all hold:
- its word agreement (F1) with the reference is not lower than the old text's;
- it has at least 97 % as many words;
- its share of suspect words (the survey's score) is not higher;
- and it is strictly better on the first or the last of these.
Everything else keeps the text it has, so the result is never worse by these measures.
A page whose text is visible (printed text, not an OCR layer) is never touched; a page
without a reference page keeps its text; pages without any text are read as `ocr` does.
The old layer is removed only from the pages that take the new text, and every image
stream is compared with the source before the file is written.
"""

from __future__ import annotations

import collections
import json
import os
import re
import time
from dataclasses import asdict
from pathlib import Path

import pymupdf

from gpdf.pipeline import finish, ocr, tesseract
from gpdf.pipeline.quality import score_text
from gpdf.pipeline.split import same_file

SCHEMA = 1
REPLACED, KEPT, NO_REFERENCE, VISIBLE = "replaced", "kept", "kept_no_reference", "visible_text"
MIN_WORDS = 0.97            # the new text has at least this share of the old text's words
WORD = re.compile(r"[^\W\d_]{3,}|\d{2,}")
PAGE_FILE = re.compile(r"^p0*(\d+)\.(md|txt)$", re.I)
LANG = {"eng": "en", "spa": "es", "fra": "fr", "por": "pt", "ita": "it", "deu": "de",
        "cat": "ca"}        # Tesseract language -> the survey's language code
INVISIBLE = 3               # text render mode


class ReOcrError(ocr.OcrError):
    pass


def read_reference(folder) -> dict[int, str]:
    """{1-based file page: text} of a reference folder: FOLDER/pages/pNNN.md (a
    math-export folder) or pNNN.md / pNNN.txt in the folder itself."""
    folder = Path(folder)
    where = folder / "pages" if (folder / "pages").is_dir() else folder
    if not where.is_dir():
        raise ReOcrError(f"no such reference folder: {folder}")
    texts = {}
    for f in sorted(where.iterdir()):
        m = PAGE_FILE.match(f.name)
        if m and f.is_file():
            texts[int(m.group(1))] = plain(f.read_text(encoding="utf-8", errors="replace"))
    if not texts:
        raise ReOcrError(f"{where} has no page files (pNNN.md or pNNN.txt)")
    return texts


def plain(markdown) -> str:
    """Page Markdown without tags, LaTeX commands and markup signs."""
    t = re.sub(r"<[^>]+>", " ", markdown)
    return re.sub(r"\\[a-zA-Z]+|[$#*_|{}]", " ", t)


def bag(text) -> collections.Counter:
    return collections.Counter(WORD.findall(text.lower()))


def f1(layer, ref) -> float | None:
    """Word agreement of a text layer with the reference (both bags of words); None when
    either is empty."""
    if not layer or not ref:
        return None
    tp = sum((layer & ref).values())
    if not tp:
        return 0.0
    p, r = tp / sum(layer.values()), tp / sum(ref.values())
    return round(2 * p * r / (p + r), 4)


def compare(old, new, ref, lang, page=1) -> dict:
    """The figures of the old and the new text of one page against the reference text,
    and the decision: ``take`` when the new text is at least as good on every measure
    and strictly better on agreement or on suspect words."""
    refbag = bag(ref)
    so, sn = score_text(old, lang, page).pct, score_text(new, lang, page).pct
    d = {"words_old": len(old.split()), "words_new": len(new.split()),
         "suspect_old": so, "suspect_new": sn,
         "f1_old": f1(bag(old), refbag), "f1_new": f1(bag(new), refbag)}
    fo, fn = d["f1_old"], d["f1_new"]
    ok = fo is not None and fn is not None and fn >= fo
    ok = ok and d["words_new"] >= MIN_WORDS * d["words_old"]
    if so is not None and sn is not None:
        ok = ok and sn <= so
    d["take"] = bool(ok and (fn > fo or (so or 0) > (sn or 0)))
    return d


def invisible_only(page) -> bool:
    """True when every piece of text on the page is invisible (an OCR layer)."""
    return all(span["type"] == INVISIBLE for span in page.get_texttrace())


def reocr_document(src, out, langs, reference, jobs=None, pages=None, force=False,
                   tess=None, tesseract_path=None, progress=None, merge=None) -> dict:
    """Write ``out``: ``src`` with the OCR layer redone on the pages where the new text
    is better (see the module text), and return the report. ``merge``: see ``ocr.save``."""
    t0 = time.perf_counter()
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise ReOcrError(f"no such file: {src}")
    if same_file(src, out):
        raise ReOcrError("the output must be a different file from the source")
    if out.exists() and not force:
        raise ReOcrError(f"{out} already exists (pass --force to replace it)")
    refs = read_reference(reference)
    tess = tess or tesseract.prepare(langs, tesseract_path)
    jobs = max(1, jobs or (os.cpu_count() or 2) - 1)
    lang = LANG.get(langs.split("+")[0])
    doc = finish.open_pdf(src)
    try:
        total = len(doc)
        selected = ocr.parse_pages(pages, total)
        decisions, early = {}, {}

        def skip(page):
            n = page.number + 1
            if not page.get_text("words"):
                return None                          # no text yet: read it, as `ocr` does
            if not invisible_only(page):
                early[n] = VISIBLE
            elif n not in refs:
                early[n] = NO_REFERENCE
            return early.get(n)

        def place(page, textpdf):
            n = page.number + 1
            old = page.get_text()
            if not old.strip():
                return ocr.overlay_page(page, textpdf)
            with pymupdf.open(textpdf) as t:
                new = t[0].get_text()
            d = decisions[n] = compare(old, new, refs[n], lang, n)
            if not d["take"]:
                return KEPT
            finish.strip_pages(doc, [page.number])
            ocr.overlay(doc[page.number], textpdf)
            return REPLACED

        results = ocr.ocr_pages(doc, selected, tess, langs, jobs, progress, skip=skip,
                                place=place)
        rows = []
        for r in results:
            row = asdict(r)
            had_text = r.page in early or r.page in decisions
            if r.status == ocr.OCR and not r.words and doc[r.page - 1].get_text("words"):
                row["status"], had_text = KEPT, True      # the new reading found no words
            if r.page in decisions:
                row.update(decisions[r.page])
            row["had_text"] = had_text
            rows.append(row)
        with pymupdf.open(src) as ref:
            ocr.save(doc, out, merge=merge, check=lambda tmp: finish.check_same_images(ref, tmp))
    finally:
        doc.close()
    counts = collections.Counter(r["status"] for r in rows)
    return {"schema": SCHEMA, "source": str(src), "output": str(out), "langs": langs,
            "reference": str(reference), "tesseract": tess.version, "jobs": jobs,
            "pages_total": total,
            "summary": {"counts": dict(counts),
                        "replaced": [r["page"] for r in rows if r["status"] == REPLACED],
                        "failed": [r["page"] for r in rows if r["status"] == ocr.FAILED],
                        "seconds": round(time.perf_counter() - t0, 2)},
            "pages": rows}


def save_report(report, path) -> None:
    Path(path).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n",
                          encoding="utf-8", newline="\n")
