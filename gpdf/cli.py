# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli: book prep from the command line. No Qt (it must not import gpdf.core/gpdf.ui).

    gpdf-cli split book.pdf -o OUTDIR --dry-run     # detect; write report, decisions file
                                                    # and the review sheet (.review.html)
    gpdf-cli split book.pdf -o OUTDIR --decisions OUTDIR/book_split.decisions.json
    gpdf-cli split book.pdf -o OUTDIR --sheet-only [--decisions FILE]
                                                    # rewrite only the review sheet
    gpdf-cli ocr book.pdf -o OUTDIR --lang spa      # invisible text over the scans
    gpdf-cli ocr book.pdf -o OUTDIR --lang eng --replace-if-better --reference EXPORT
                                                    # redo the OCR layer only on the pages
                                                    # where the new text is better
    gpdf-cli survey ROOT [ROOT ...] --catalogue DIR [--derived DIR]
                                                    # read-only catalogue + suggestions
    gpdf-cli survey --sheet-only --catalogue DIR    # rewrite only its review sheet
    gpdf-cli apply --catalogue DIR --derived OUTDIR [--dry-run]
                                                    # apply the confirmed decisions
    gpdf-cli export --catalogue DIR --out OUTDIR [--dry-run]
                                                    # clean, citable text per entry
    gpdf-cli structure --text DIR --out OUTDIR [--decisions FILE] [--catalogue DIR]
                                                    # parts, sections, authors and roles
                                                    # of every exported entry
    gpdf-cli handoff --structure DIR [--to OUTDIR]  # gpdf-handoff/1 files for the search
                                                    # app, named by the working file's sha256
    gpdf-cli backup --to DIR [--source PATH] [--always]
                                                    # copy the review decisions to DIR
                                                    # (nothing if unchanged since the last)
    gpdf-cli manual-pages --config FILE --out OUTDIR [--only SLUG ...] [--pages RANGE]
                                                    # page-stamped text of the machine shop
                                                    # manuals (separate from the book pipeline)
    gpdf-cli manual-pages --config FILE --out OUTDIR --coverage REPORT [--only SLUG ...]
                                                    # PDF words the page records lack
    gpdf-cli manual-check --extracts DIR --pages DIR --config FILE --report DIR [FILE ...]
                                                    # quotes, numbers, table rows and page
                                                    # tags of the extracts against the pages
    gpdf-cli math-export BOOK.pdf --out DIR [--pages RANGE] [--mineru PATH]
                                                    # per-page Markdown + LaTeX (atlas format),
                                                    # review queue, identity checks (MinerU,
                                                    # installed separately; see docs/math-export.md)
    gpdf-cli math-apply-review --export DIR --decisions FILE [--dry-run]
                                                    # apply the checked review decisions to
                                                    # the page files; rebuild text.md
    gpdf-cli math-review-pack --export DIR --out DIR [--inline-sample N --seed S]
    gpdf-cli math-decide --batch DIR KEY accept|replace|flag [...]   # one review decision,
                                                    # LaTeX read raw from a file or stdin
    gpdf-cli math-score --ref DIR_or_text.md --cand DIR_or_text.md --out DIR [--pages RANGE]
    gpdf-cli math-check-pages DIR [--out FILE.json]       # delimiters, row breaks, braces, flags
    gpdf-cli math-page-map FILE.pdf --printed 218,226-227 [--out FILE.json]
                                                    # the file page that carries a printed page
    gpdf-cli math-text-layer FILE.pdf [--pages RANGE] [--out FILE.json]
                                                    # per page: no text layer, garbled glyphs, or ok
    gpdf-cli math-verdict-places verdicts.jsonl --folder STEM=DIR [...] --out FILE.jsonl
                                                    # formula ids for "<page_id>: display (N)"
    gpdf-cli math-invention-check EXPORT [--source FILE] [--ocr-lang L] [--dry-run]
                                                    # flag paragraphs the page does not hold
    gpdf-cli math-crosscheck --spec FILE --out DIR [--scipy-python PATH] [--formulas FILE]
                                                    # transcribed formulas against SciPy
                                                    # through the book's parametrisation
    gpdf-cli strip-text IN -o OUT --pages RANGE|all|with-text
                                                    # remove the text layer of those pages
                                                    # (images byte-identical), for re-OCR
    gpdf-cli set-metadata IN -o OUT [--title T] [--author A] [--subject S] [--keywords K]
                        [--clear-dates]             # document info; pages untouched
    gpdf-cli toc-bookmarks IN --spec FILE [-o OUT] [--report FILE]
                                                    # bookmarks from a printed contents,
                                                    # each checked against its page
    gpdf-cli toc-bookmarks IN --from-headings EXPORT [--write-spec FILE]
                                                    # no printed contents: a draft spec
                                                    # from a math-export folder's headings
    gpdf-cli split-chapters IN --spec FILE|--from-bookmarks [--level N] [--write-spec FILE]
                        [-o OUTDIR]                 # one PDF per page range (name.pdf|25-66)
                                                    # or per bookmark, with its bookmarks;
                                                    # text layer kept
    gpdf-cli fix-sideways IN -o OUT --pages RANGE --lang L [--turn 90|180|270] [--tesseract PATH]
                                                    # turn sideways scans upright where
                                                    # Tesseract reads them better; new OCR
    gpdf-cli scan-clean IN [-o OUT] [--pages RANGE] [--edge-lines] [--no-deskew]
                        [--binding SIDE [--keep-print]] [--holes 3ring|F,F,F]
                        [--profile FILE] [--samples DIR [--sample-pages RANGE]] [--report FILE]
                                                    # dark edges, punch holes, grey paper and
                                                    # skew of a scan, nothing resampled; pages,
                                                    # bookmarks and text kept and checked
    gpdf-cli djvu-import IN.djvu -o OUT.pdf [--no-text] [--ddjvu PATH] [--jobs N]
                                                    # a DjVu as a PDF: its own pixels,
                                                    # resolution and hidden text
    gpdf-cli jbig2 IN -o OUT [--jobs N]              # 1-bit scans as lossless JBIG2, every
                                                    # pixel and page compared
    gpdf-cli page-numbers FILE.pdf [--out FILE]     # printed page numbers missing or there
                                                    # twice, pages in the file twice
    gpdf-cli math-watch --log FILE [--watch PATH ...] [--stall S] [--eta-log FILE --every S]
                        [--wait-engines MIN] -- CMD ...
                                                    # run a long step, stop it when its log
                                                    # and cache stop growing (exit code 3)
                                                    # score a transcription against a reference
                                                    # (score.json, REPORT.md; numbers on screen)
    gpdf-cli md-assemble EXPORT --pdf FINAL.pdf --book BOOK.json -o OUTDIR [--report FILE]
                                                    # the book as Markdown: chapter files +
                                                    # whole book, inventions removed, left-out
                                                    # text restored from the text layer
    gpdf-cli md-check-formulas BOOK.md --pdf FINAL.pdf [--ocr-lang L] [--report FILE]
                                                    # numbers in the formulas not on the page
    gpdf-cli md-index MD_DIR [--books DIR] [--extra FILE] [--intro FILE] [--title T] [--check]
                                                    # index.md + manifest.json of the books
                                                    # md-assemble wrote; every link checked
    gpdf-cli library-copy SPEC --to DIR [--replace --keep DIR] [--record FILE] [--dry-run]
    gpdf-cli replace-file NEW TARGET... --keep DIR [--sha256 HEX] [--record FILE] [--dry-run]
                                                    # file PDFs under their library names
                                                    # (source|name lines), each copy checked

Exit codes: 0 ok; 2 finished, but flagged pages were left whole because they were not
reviewed (or spreads could not be split), OCR failed on some pages, the survey could
not read a file or run a trial page, apply or export refused a file, structure could
not read a working file (not found, or changed since the export), handoff skipped an
entry, toc-bookmarks placed an entry only weakly, fix-sideways found no page to turn,
scan-clean removed something that may be print (words that lost ink, glyph-sized pieces)
or left a page more crooked than it was or well over the smallest turn,
jbig2 made no image smaller, page-numbers found something missing or repeated,
md-assemble found pages the export lacks or other Markdown files in its folder,
md-check-formulas found numbers not on their page, md-index found a link that leads
nowhere, library-copy left a file out (its source is missing, or a different file has
its name), or replace-file left a target as it was (not found, or another file is already
kept under its name); 1 error (for backup, library-copy and replace-file, also a copy that
does not match its source; for toc-bookmarks, an entry it could not place).

With GPDF_BACKUP_DIR set, the commands that read your decisions (split --decisions or
--sheet-only, survey, apply, export, structure, handoff) first back up private/book-prep
there, if it changed; GPDF_NO_AUTO_BACKUP=1 turns that off.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

from gpdf import __version__
from gpdf.pipeline import PREP_HINT

EXIT_OK, EXIT_ERROR, EXIT_UNREVIEWED = 0, 1, 2


class _Parser(argparse.ArgumentParser):
    def error(self, message):              # usage errors are errors (1), not "unreviewed" (2)
        self.print_usage(sys.stderr)
        self.exit(EXIT_ERROR, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="gpdf-cli", description="g-pdf book prep (writes new files; never "
                                             "changes the source).")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")
    s = sub.add_parser("split", help="split two-page spread scans into single pages",
                       description="Split two-page spread scans into single pages, writing "
                                   "OUTDIR/<name>_split.pdf. Pages the detector is unsure "
                                   "about are left whole unless reviewed.")
    s.add_argument("input", metavar="IN", type=Path, help="the scanned PDF")
    s.add_argument("-o", "--outdir", metavar="OUTDIR", type=Path, required=True,
                   help="folder for the output files (created if missing)")
    s.add_argument("--dry-run", action="store_true",
                   help="detect only: write <name>_split.report.json, "
                        "<name>_split.decisions.json and the review sheet "
                        "<name>_split.review.html (open it in a browser)")
    s.add_argument("--no-sheet", action="store_true",
                   help="dry run: don't write the review sheet")
    s.add_argument("--sheet-only", action="store_true",
                   help="detect and write only the review sheet <name>_split.review.html, "
                        "never the report or decisions file; with --decisions the sheet "
                        "opens showing that file's review")
    s.add_argument("--decisions", metavar="FILE", type=Path,
                   help="apply a reviewed decisions file")
    s.add_argument("--accept-flagged", action="store_true",
                   help="split unreviewed flagged pages by the detector's guess")
    s.add_argument("--force", action="store_true",
                   help="replace existing output files; accept a decisions file made for "
                        "an older version of the source")
    s.add_argument("--report", metavar="FILE", type=Path,
                   help="where to write the JSON report (dry run default: "
                        "OUTDIR/<name>_split.report.json)")
    o = sub.add_parser("ocr", help="add an invisible OCR text layer to scanned pages",
                       description="Write OUTDIR/<name>_ocr.pdf: every page with a scan image "
                                   "and no text gets an invisible Tesseract text layer over "
                                   "the untouched image. Pages that already have text are "
                                   "left as they are. With --replace-if-better and "
                                   "--reference, a page that has an OCR layer is read again "
                                   "and takes the new text only if an independent reading "
                                   "of the page says it is better: its word agreement with "
                                   "the reference is not lower, it has at least 97 % as "
                                   "many words, its share of suspect words is not higher, "
                                   "and it is strictly better on the first or the last. "
                                   "Every other page keeps its text; printed (visible) text "
                                   "is never touched.")
    o.add_argument("input", metavar="IN", type=Path, help="the scanned PDF")
    o.add_argument("-o", "--outdir", metavar="OUTDIR", type=Path, required=True,
                   help="folder for the output files (created if missing)")
    o.add_argument("--lang", metavar="LANGS", required=True,
                   help="Tesseract languages, e.g. spa or eng+spa")
    o.add_argument("--jobs", metavar="N", type=int,
                   help="Tesseract processes in parallel (default: CPU count - 1)")
    o.add_argument("--pages", metavar="RANGE",
                   help="only these pages (1-based), e.g. 40-59 or 1,3,7-; odd, even or "
                        "1-155:odd for every other page")
    o.add_argument("--replace-if-better", action="store_true",
                   help="also read the pages that have an OCR layer, and replace it where "
                        "the new text is better (needs --reference)")
    o.add_argument("--reference", metavar="DIR", type=Path,
                   help="an independent reading of the pages to judge by: a math-export "
                        "folder (pages/pNNN.md) or a folder of pNNN.md / pNNN.txt files, "
                        "p001 = file page 1; a page without one keeps its text")
    o.add_argument("--merge-duplicates", action="store_true",
                   help="keep one copy of identical fonts, images and other page resources "
                        "also in a file with layers (in a file without layers this is "
                        "always done); the layers themselves are never merged")
    o.add_argument("--force", action="store_true", help="replace existing output files")
    o.add_argument("--report", metavar="FILE", type=Path,
                   help="where to write the JSON report (default: "
                        "OUTDIR/<name>_ocr.report.json)")
    o.add_argument("--tesseract", metavar="PATH",
                   help="the tesseract executable (default: $GPDF_TESSERACT, PATH, then "
                        r"C:\Program Files\Tesseract-OCR)")
    v = sub.add_parser("survey", help="read-only survey: catalogue, text quality, suggestions",
                       description="Walk the ROOT folders for *.pdf and *.txt and write "
                                   "DIR/catalogue.json with each file's facts, text-quality "
                                   "score, duplicates and a suggested action, plus the review "
                                   "sheet DIR/catalogue.review.html. Nothing under a ROOT or "
                                   "--derived folder is changed; nothing is applied.")
    v.add_argument("roots", metavar="ROOT", nargs="*", type=Path,
                   help="folders to walk (recursively)")
    v.add_argument("--sheet-only", action="store_true",
                   help="rewrite only the review sheet from DIR/catalogue.json and the "
                        "decisions file (no ROOT)")
    v.add_argument("--catalogue", metavar="DIR", type=Path, required=True,
                   help="catalogue folder (created if missing; keep "
                        "catalogue.decisions.json here)")
    v.add_argument("--derived", metavar="DIR", type=Path, action="append", default=[],
                   help="folder with working files (<name>_split_ocr.pdf, <name>_rebuilt.pdf, "
                        "<name>_ocr.pdf, <name>_split.pdf); may be repeated")
    v.add_argument("--no-trial", action="store_true",
                   help="don't run the Tesseract rebuild trial")
    v.add_argument("--remeasure", action="store_true",
                   help="measure every file again, even if unchanged")
    v.add_argument("--jobs", metavar="N", type=int,
                   help="Tesseract processes in parallel for the trial (default: CPU count - 1)")
    v.add_argument("--tesseract", metavar="PATH",
                   help="the tesseract executable (default: $GPDF_TESSERACT, PATH, then "
                        r"C:\Program Files\Tesseract-OCR)")
    a = sub.add_parser("apply", help="apply the confirmed catalogue decisions (new files)",
                       description="Act on the confirmed decisions in DIR/"
                                   "catalogue.decisions.json: rebuild_layer and ocr_missing "
                                   "write OUTDIR/<name>_rebuilt.pdf (Tesseract's text in "
                                   "place of the old layer, the scan untouched); keep_text "
                                   "and exclude write nothing. Sources, catalogue.json and "
                                   "the decisions file are never changed; each output is "
                                   "recorded in DIR/applied.json.")
    a.add_argument("--catalogue", metavar="DIR", type=Path, required=True,
                   help="catalogue folder (catalogue.json and catalogue.decisions.json)")
    a.add_argument("--derived", metavar="OUTDIR", type=Path, required=True,
                   help="folder for the output files (created if missing)")
    a.add_argument("--dry-run", action="store_true",
                   help="print what would be done per file; write nothing")
    a.add_argument("--only", metavar="TEXT", nargs="+", default=[],
                   help="only files whose id starts with TEXT or whose path contains it")
    a.add_argument("--jobs", metavar="N", type=int,
                   help="Tesseract processes in parallel (default: CPU count - 1)")
    a.add_argument("--force", action="store_true", help="replace existing output files")
    a.add_argument("--tesseract", metavar="PATH",
                   help="the tesseract executable (default: $GPDF_TESSERACT, PATH, then "
                        r"C:\Program Files\Tesseract-OCR)")
    x = sub.add_parser("export", help="export clean, citable text of the confirmed entries",
                       description="Write clean text for every confirmed catalogue entry that "
                                   "is not excluded: OUTDIR/<name>.jsonl (one record per "
                                   "heading, paragraph, verse, quote or note, with its PDF "
                                   "pages and printed page labels), <name>.pages.jsonl, "
                                   "<name>.apparatus.jsonl (contents and index pages), "
                                   "<name>.txt, and OUTDIR/export.json. Sources, working "
                                   "files and the catalogue folder are only read.")
    x.add_argument("--catalogue", metavar="DIR", type=Path, required=True,
                   help="catalogue folder (catalogue.json, catalogue.decisions.json, "
                        "applied.json)")
    x.add_argument("--out", metavar="OUTDIR", type=Path, required=True,
                   help="folder for the output files (created if missing)")
    x.add_argument("--dry-run", action="store_true",
                   help="print which file each entry would be read from; write nothing")
    x.add_argument("--only", metavar="TEXT", nargs="+", default=[],
                   help="only files whose id starts with TEXT or whose path contains it")
    x.add_argument("--pages", metavar="RANGE",
                   help="only these PDF pages (1-based), e.g. 74-75,766; needs --only")
    x.add_argument("--jobs", metavar="N", type=int,
                   help="files exported in parallel (default: CPU count - 1)")
    x.add_argument("--force", action="store_true", help="replace existing output files")
    t = sub.add_parser("structure", help="find each entry's parts, sections, authors and roles",
                       description="For every entry in DIR/export.json: where each part, "
                                   "section and text starts and ends, who wrote it and what "
                                   "role it plays (front, editorial, primary, criticism, "
                                   "notes, bibliography, index, back, other), from the "
                                   "contents pages, the verified bookmarks, the running heads "
                                   "and the headings. Writes OUTDIR/<name>.sections.json and "
                                   "OUTDIR/structure.json. The text folder and the working "
                                   "files are only read (each PDF for its bookmarks, page "
                                   "count and metadata; one gone from its recorded path is "
                                   "looked for by its hash under the catalogue's roots and "
                                   "its old folder). A working file not found is reported "
                                   "(exit 2).")
    t.add_argument("--text", metavar="DIR", type=Path, required=True,
                   help="the export folder (export.json, <name>.jsonl, .pages.jsonl, "
                        ".apparatus.jsonl)")
    t.add_argument("--out", metavar="OUTDIR", type=Path, required=True,
                   help="folder for the sections files (created if missing)")
    t.add_argument("--only", metavar="TEXT", nargs="+", default=[],
                   help="only entries whose id starts with TEXT or whose name contains it")
    t.add_argument("--decisions", metavar="FILE", type=Path,
                   help="your review decisions to apply over the detection (default: "
                        "OUTDIR/structure.decisions.json if it exists; never written)")
    t.add_argument("--catalogue", metavar="DIR", type=Path,
                   help="catalogue folder whose roots are searched for a moved working file "
                        "(default: private/book-prep/catalogue if it exists)")
    hf = sub.add_parser("handoff", help="write the files the search app reads (gpdf-handoff/1)",
                        description="For every exported entry that is not excluded, write "
                                    "OUTDIR/<sha256 of the working file>.gpdf.jsonl (the "
                                    "entry, its sections and every unit in reading order; "
                                    "see docs/handoff-format.md) and OUTDIR/handoff.json. "
                                    "Entries whose export or working file changed are "
                                    "skipped. Nothing in OUTDIR is deleted: files no longer "
                                    "current are listed for you to remove. The structure, "
                                    "text and catalogue folders and the working files are "
                                    "only read.")
    hf.add_argument("--structure", metavar="DIR", type=Path, required=True,
                    help="the structure folder (structure.json, <name>.sections.json)")
    hf.add_argument("--to", metavar="OUTDIR", type=Path,
                    default=Path("private/book-prep/handoff"),
                    help="folder for the handoff files (default: private/book-prep/handoff; "
                         "created if missing)")
    hf.add_argument("--text", metavar="DIR", type=Path,
                    help="the export folder (default: the one structure.json names)")
    hf.add_argument("--catalogue", metavar="DIR", type=Path,
                    help="catalogue folder whose decisions say what is excluded (default: "
                         "private/book-prep/catalogue if it exists)")
    b = sub.add_parser("backup", help="copy your review decisions to a dated backup folder",
                       description="Copy the files only you can make (*.decisions.json and "
                                   "their *.bak.json backups) from the source tree to "
                                   "DIR/g-pdf-backup-YYYYmmdd-HHMMSS/, keeping their paths, "
                                   "with manifest.json. Each copy is checked against its "
                                   "source. Nothing in the source or in earlier backups is "
                                   "changed. If the files match the newest backup's "
                                   "manifest, no new folder is made.")
    b.add_argument("--to", metavar="DIR", type=Path, required=True,
                   help="backup folder, outside the source (created if missing)")
    b.add_argument("--source", metavar="PATH", type=Path, default=Path("private/book-prep"),
                   help="folder holding the decisions (default: private/book-prep)")
    b.add_argument("--always", action="store_true",
                   help="make a new dated folder even if nothing changed")
    mp = sub.add_parser("manual-pages", help="page-stamped text of born-digital equipment manuals",
                        description="For every manual in the config (slug, file, maker, model, "
                                    "doc number ...): every page as text in reading order, "
                                    "stamped with its PDF page and printed page label, with "
                                    "headings, steps, warnings, spec lists, tables and figures "
                                    "as blocks. Writes OUTDIR/<slug>.pages.jsonl, <slug>.md, "
                                    "figures/ and manual-pages.json. The source folder is only "
                                    "read. Separate from the book pipeline.")
    mp.add_argument("--config", metavar="FILE", type=Path, required=True,
                    help="manuals.json: source folder, the manuals, the excluded files")
    mp.add_argument("--out", metavar="OUTDIR", type=Path, required=True,
                    help="folder for the output files (created if missing)")
    mp.add_argument("--only", metavar="SLUG", nargs="+", default=[],
                    help="only these manuals")
    mp.add_argument("--pages", metavar="RANGE",
                    help="only these PDF pages (1-based), e.g. 30-35,40; needs --only with one "
                         "slug. The records of the manual's other pages are kept")
    mp.add_argument("--dpi", type=int, default=150, help="figure crops (default 150)")
    mp.add_argument("--dry-run", action="store_true",
                    help="print which files would be processed; write nothing")
    mp.add_argument("--coverage", metavar="REPORT", type=Path,
                    help="process nothing: compare the records in OUTDIR with each PDF's own "
                         "words and write the pages that lack some to REPORT (Markdown)")
    mc = sub.add_parser("manual-check", help="check page-cited extracts against the manual pages",
                        description="Checks every extract (.md) in --extracts, or the FILEs given: "
                                    "file name, header block, page tags against the printed "
                                    "labels, verbatim quotes, numbers in summaries, table rows, "
                                    "figure files, size, the manifest. Quotes are matched against "
                                    "the manual-pages records and the source PDF's own text. "
                                    "Writes check.json and check.md to --report; exit code 1 "
                                    "when a file fails. See docs/manual-check.md.")
    mc.add_argument("--extracts", metavar="DIR", type=Path, required=True,
                    help="the extracts folder (with figures/ inside); only read")
    mc.add_argument("--pages", metavar="DIR", type=Path, required=True,
                    help="the manual-pages output folder (<slug>.pages.jsonl)")
    mc.add_argument("--config", metavar="FILE", type=Path, required=True,
                    help="manuals.json: the source folder and the manuals")
    mc.add_argument("--report", metavar="DIR", type=Path, required=True,
                    help="folder for check.json and check.md (not inside --extracts)")
    mc.add_argument("files", metavar="FILE", nargs="*",
                    help="only these extracts (names in --extracts, or paths)")
    me = sub.add_parser("math-export", help="a math book or paper as per-page Markdown + LaTeX",
                        description="Run MinerU (installed separately, both tiers) over BOOK.pdf "
                                    "or a page range of it and write OUTDIR/<stem>/: "
                                    "pages/pNNN.md + pNNN.flags.json in the atlas page format, "
                                    "text.md, review.jsonl (the formulas worth a second look, "
                                    "with crops), meta.json and run.json. Raw engine output is "
                                    "cached per page under OUTDIR/<stem>/cache, so a stopped "
                                    "run resumes. The identity checks need the mathcheck "
                                    "extra and are skipped without it.")
    me.add_argument("input", metavar="BOOK", type=Path,
                    help="the PDF, or a DjVu (its pages rendered by DjVuLibre's ddjvu)")
    me.add_argument("--out", metavar="OUTDIR", type=Path, required=True,
                    help="folder for the output (created if missing)")
    me.add_argument("--pages", metavar="RANGE",
                    help="only these file pages (1-based), e.g. 63-81,123-139")
    me.add_argument("--mineru", metavar="PATH",
                    help="the mineru-kit executable or its venv folder (default: $GPDF_MINERU, "
                         "then PATH)")
    me.add_argument("--mineru-home", metavar="DIR",
                    help="MinerU's model folder's parent (default: $MINERU_HOME or ~/.mineru)")
    me.add_argument("--marker", metavar="PATH",
                    help="Marker as a third opinion on the math pages: the marker executable "
                         "or its venv folder (default: $GPDF_MARKER; off when neither is set)")
    me.add_argument("--llama-server", metavar="PATH",
                    help="llama.cpp's llama-server for Marker (default: $GPDF_LLAMA_SERVER, "
                         "then PATH)")
    me.add_argument("--marker-gguf", metavar="DIR",
                    help="folder with the Surya GGUF files (default: $GPDF_MARKER_GGUF, then "
                         "the Hugging Face cache)")
    me.add_argument("--no-marker", dest="use_marker", action="store_false", default=None,
                    help="no Marker run even when $GPDF_MARKER is set")
    me.add_argument("--allow-unpinned", action="store_true",
                    help="run even when an engine version or its model files differ from "
                         "the pins (recorded in meta.json)")
    me.add_argument("--engine-retries", type=int, default=0, metavar="N",
                    help="start a MinerU tier again on its missing pages when it stopped after "
                         "writing some (a transient failure such as GPU memory), up to N times "
                         "(default 0)")
    me.add_argument("--dpi", type=int, default=300, help="page render for the engine (default 300)")
    me.add_argument("--crop-dpi", type=int, default=300, help="review crops (default 300)")
    me.add_argument("--ocr-mode", choices=("ocr", "txt"), default="ocr",
                    help="what MinerU reads: the page render (ocr, default) or the PDF's own "
                         "text layer (txt, for born-digital PDFs); cached apart")
    me.add_argument("--check-identities", dest="identities", action="store_true", default=None,
                    help="require the identity checks (error without the mathcheck extra)")
    me.add_argument("--identity-letters", metavar="L=KIND,...",
                    help="the book's own letters for the identity checks, e.g. S=quantile,Q=quantile or "
                         "G=cdf (kinds: density, cdf, survival, hazard, quantile, mgf, cf, pgf, skip)")
    me.add_argument("--no-check-identities", dest="identities", action="store_false",
                    help="skip the identity checks")
    me.add_argument("--inline", choices=("per-page", "per-span"), default="per-page",
                    help="inline-math flags as one item per page (default) or per span")
    me.add_argument("--marker-rule", choices=("any", "value", "small"), default="value",
                    help="when Marker's reading of a display flags it: any normalized "
                         "difference, a value-changing one (default), or a value-changing "
                         "one of 1-3 tokens")
    me.add_argument("--inline-with", choices=("basic", "marker", "either", "both"),
                    default="either",
                    help="inline spans are flagged when they differ from the basic tier, from "
                         "Marker, from either (default; the basic tier alone on pages Marker "
                         "did not read), or from both")
    me.add_argument("--style-page-consistency", action="store_true",
                    help="also flag a symbol that is both bold and not on one page (off by "
                         "default: bold X and X_1 is normal multivariate notation)")
    me.add_argument("--no-invention-check", dest="invention_check", action="store_false",
                    help="skip the engine-invention check (paragraphs the page does not hold, "
                         "flagged against the text layer or Tesseract)")
    me.add_argument("--ocr-lang", default="eng", metavar="L",
                    help="Tesseract language(s) of the invention check, e.g. eng, spa or eng+spa "
                         "(default eng)")
    me.add_argument("--force", action="store_true",
                    help="replace pages that carry review decisions (math-apply-review) or were "
                         "edited since the export; without it the run is refused before the "
                         "engine starts")
    me.add_argument("--allow-sleep", action="store_true",
                    help="let Windows sleep during the run (by default math-export keeps the "
                         "PC awake while it runs; elsewhere it never interferes)")
    me.add_argument("--keep-banners", action="store_true",
                    help="keep paragraphs repeated on run-opener pages (by default dropped as "
                         "banners); for a compilation of many short documents whose openers "
                         "repeat real sentences")
    me.add_argument("--cache", metavar="DIR", type=Path,
                    help="engine output cache (default OUTDIR/<stem>/cache)")
    me.add_argument("--ddjvu", metavar="PATH",
                    help="DjVuLibre's ddjvu (or its folder, with djvused) for a DjVu BOOK "
                         "(default: $GPDF_DDJVU, PATH, then the Windows install folder); "
                         "pages render at --dpi")
    me.add_argument("--tesseract", metavar="PATH",
                    help="Tesseract for page numbers the engine and the PDF text lack "
                         "(default: $GPDF_TESSERACT, PATH, then the Windows install folder)")
    ma = sub.add_parser("math-apply-review", help="apply the checked math review decisions",
                        description="Apply review_decisions.jsonl (one {id, action: accept | "
                                    "replace | flag, latex?, flag_type?, note?} per line) to "
                                    "the page files of a math-export folder, record each "
                                    "decision as a `reviewed` flag and rebuild text.md. "
                                    "Running it again changes nothing. A decision whose id or "
                                    "latex_primary no longer matches the page is refused and "
                                    "listed (exit code 2); pages without a decision are never "
                                    "touched.")
    ma.add_argument("--export", metavar="DIR", type=Path, required=True,
                    help="the math-export folder (OUTDIR/<stem>, with pages/ and review.jsonl)")
    ma.add_argument("--decisions", metavar="FILE", type=Path, required=True,
                    help="review_decisions.jsonl")
    ma.add_argument("--dry-run", action="store_true",
                    help="report what would be applied or refused; write nothing")
    mr = sub.add_parser("math-review-pack", help="the math review queue as self-contained batches",
                        description="Write the review queue of a math-export folder as batches "
                                    "of --batch-size items: each batchNN/ has BRIEF.md (from "
                                    "docs/math-review.md), items.jsonl (every engine's reading, "
                                    "crop paths, page context) and decisions.template.jsonl. "
                                    "The display kinds by default; --inline-sample N adds N "
                                    "random flagged inline spans per chapter (default 40). Keep --out in the "
                                    "run's private folder: the batches hold the book's formulas.")
    mr.add_argument("--export", metavar="DIR", type=Path, required=True,
                    help="the math-export folder (OUTDIR/<stem>, with pages/ and review.jsonl)")
    mr.add_argument("--out", metavar="DIR", type=Path, required=True,
                    help="folder for the batches (created if missing)")
    mr.add_argument("--kinds", default=",".join(("disagree", "marker", "style", "identity", "stack",
                                                  "tag", "missing_display", "syntax")),
                    help="comma-separated item kinds (default: the display kinds; add 'inline' "
                         "for every inline item)")
    mr.add_argument("--batch-size", type=int, default=50, help="items per batch (default 50)")
    mr.add_argument("--pages", metavar="RANGE", help="only these file pages (1-based)")
    mr.add_argument("--inline-sample", type=int, default=40, metavar="N",
                    help="N random flagged inline spans per chapter, each its own item (default "
                         "40, all when a chapter has fewer; 0: none)")
    mr.add_argument("--seed", type=int, default=0, help="the inline sample's seed (default 0)")
    mr.add_argument("--identity-failed", action="store_true",
                    help="only the displays whose numeric identity check failed, whatever their "
                         "kind (a full assembly's failures; no inline sample)")
    mr.add_argument("--skip-reviewed", type=Path, action="append", default=[], metavar="DIR",
                    help="with --identity-failed: leave out displays that a pack under DIR "
                         "already gave with a failed check (repeatable)")
    mr.add_argument("--inline-pool", action="store_true",
                    help="draw the N spans from all the packed pages as one pool, not per chapter "
                         "(chapters of a few pages each); the follow-up then judges the pool")
    md = sub.add_parser("math-decide", help="write one math review decision (LaTeX read raw)",
                        description="Write one decision for one item of a math-review-pack "
                                    "batch to <review dir>/decisions/<batch>.jsonl. The LaTeX of "
                                    "a replace is read raw from --latex-file or stdin (no JSON "
                                    "escaping), and is refused when it loses a row break, an "
                                    "&, an environment or a \\left/\\right pair. KEY 'status' "
                                    "lists the items still without a decision.")
    md.add_argument("--batch", metavar="DIR", type=Path, required=True,
                    help="the batch folder (with items.jsonl)")
    md.add_argument("key", metavar="KEY", help="the item's key from items.jsonl, or 'status'")
    md.add_argument("action", nargs="?", choices=("accept", "replace", "flag"))
    md.add_argument("--latex-file", metavar="FILE", type=Path,
                    help="the replace LaTeX, as plain text (default: read stdin)")
    md.add_argument("--reason", help="why (required for a replace)")
    md.add_argument("--note", help="a flag's note (required for a flag)")
    md.add_argument("--flag-type", help="formula_uncertain, possible_source_typo, copy_corrupt "
                                        "or illegible")
    md.add_argument("--subtype", help="a possible_source_typo's math_error or notation")
    md.add_argument("--tag", help="the printed equation number, when it was misread")
    md.add_argument("--occurrence", type=int, action="append",
                    help="which occurrence on the page (inline); for a flag naming several "
                         "spans, one per --span in the same order")
    md.add_argument("--span", action="append",
                    help="a page inline item: the latex_primary of the span to replace, or of "
                         "a span to flag (repeat for several)")
    md.add_argument("--span-file", type=Path, metavar="FILE", action="append",
                    help="the same, read raw from a file (for LaTeX with backslashes); "
                         "counted after the --span values")
    md.add_argument("--page-text", help="missing_display: the exact page text it replaces")
    md.add_argument("--after", help="missing_display: the exact page text it follows")
    md.add_argument("--run-text", help="inline_missing: the exact page text of the run")
    md.add_argument("--withdraw", nargs="?", const="all", metavar="WHAT",
                    choices=("all", "accept", "replace", "flag"),
                    help="remove KEY's decision instead of writing one: all of them (default), "
                         "or only its accept, replace or flag")
    md.add_argument("--structure-change", action="store_true",
                    help="the page really prints the structure differently (needs --reason)")
    mf = sub.add_parser("math-review-followup",
                        help="which chapters' inline items need a full review",
                        description="From a packed review with an inline sample and its "
                                    "decisions/: per chapter, the spans sampled and the value "
                                    "errors found (an inline replace that changes more than "
                                    "style). All of a chapter's inline items are reviewed when "
                                    "the sample finds 2 value errors, or 1 when fewer than 20 "
                                    "spans were sampled; pack them with --kinds inline --pages "
                                    "<the chapter's pages>.")
    mf.add_argument("review_dir", metavar="REVIEW_DIR", type=Path,
                    help="the math-review-pack --out folder (pack.json, batchNN/, decisions/)")
    mf.add_argument("--out", metavar="FILE", type=Path, help="also write the result as JSON")
    mv = sub.add_parser("math-provenance", help="formulas.jsonl and the method block of an export",
                        description="Write formulas.jsonl (one line per display and inline span "
                                    "of the final pages: id, printed and file page, kind, tag, "
                                    "status engines_agree / reviewed_accept / replaced / flagged / "
                                    "identity_checked / unreviewed, reviewer, flags; no formulas) "
                                    "and a 'method' block in meta.json (engines, OCR mode, input, "
                                    "dpi, reviewer model, coverage).")
    mv.add_argument("--export", metavar="DIR", type=Path, required=True,
                    help="the (reviewed) math-export folder")
    mv.add_argument("--out", metavar="DIR", type=Path,
                    help="folder for formulas.jsonl (default: the export folder)")
    mv.add_argument("--meta", metavar="FILE", type=Path,
                    help="meta.json to add the method block to (default: OUT/meta.json)")
    mv.add_argument("--reviewer", metavar="MODEL", help="the reviewer model (e.g. sonnet)")
    mv.add_argument("--flag-latex", action="store_true",
                    help="each flag entry also quotes the formula as the final page has it "
                         "(the flag's LaTeX when part of the display, else the display; an "
                         "inline flag's span). Off by default: formulas.jsonl stays formula-free")
    mv.add_argument("--prose-only", action="store_true",
                    help="prose-only mode: no review; every display and inline span is marked "
                         "unreviewed (note prose_only) and the method block says so. Refused for an "
                         "export whose pages carry review decisions or flags")
    mv.add_argument("--review-dir", metavar="DIR", type=Path, action="append", default=[],
                    help="a math-review-pack folder (repeatable): an inline accept that names no "
                         "spans counts for the spans sampled on its page")
    ms = sub.add_parser("math-score", help="score a math transcription against a reference",
                        description="Compare the candidate's pages with the reference's (pNNN.md "
                                    "folders, math-export folders or text.md files): display "
                                    "formulas after normalization (exact match, token edit "
                                    "distance, tags, missed and extra, near-misses split into "
                                    "value-changing and cosmetic), inline spans, prose character "
                                    "error rate, page labels; with a review.jsonl beside the "
                                    "candidate, the share of its wrong formulas some flag covers. "
                                    "Writes OUTDIR/score.json and OUTDIR/REPORT.md (formulas are "
                                    "quoted only there); the screen gets numbers.")
    ms.add_argument("--ref", metavar="DIR_or_text.md", type=Path, required=True,
                    help="the reference transcription")
    ms.add_argument("--cand", metavar="DIR_or_text.md", type=Path, required=True,
                    help="the candidate transcription")
    ms.add_argument("--out", metavar="OUTDIR", type=Path, required=True,
                    help="folder for score.json and REPORT.md (created if missing)")
    ms.add_argument("--pages", metavar="RANGE",
                    help="only these file pages (1-based), e.g. 63-81,123-139")
    mk = sub.add_parser("math-check-pages", help="structural checks on a folder of math pages",
                        description="Check every pNNN.md / pNNN.flags.json of DIR (a reference "
                                    "or math-export output): balanced display and inline math "
                                    "delimiters, row breaks in multi-line environments (a single "
                                    "backslash at a line end where a double one was meant), "
                                    "braces, begin/end and left/right pairs, flags files that "
                                    "parse. Counts and pages on screen (exit code 2 when there "
                                    "are problems); the formulas only in --out.")
    mk.add_argument("folder", metavar="DIR", type=Path,
                    help="the pages folder, a math-export folder with pages/, or a text.md")
    mk.add_argument("--out", metavar="FILE", type=Path,
                    help="write every problem, with its formula, to this JSON file")
    mm = sub.add_parser("math-page-map", help="the file page that carries a printed page number",
                        description="For each printed page number, find the file page of a PDF "
                                    "whose running head or foot carries it (text layer, first "
                                    "and last lines of each page only), settled by the "
                                    "neighbouring pages; a page without a number of its own (a "
                                    "chapter opener) is placed between its neighbours. One line "
                                    "per page on screen; exit code 2 when a page was not placed "
                                    "(not found, or several places fit).")
    mm.add_argument("source", metavar="FILE.pdf", type=Path, help="the PDF (needs a text layer)")
    mm.add_argument("--printed", required=True, metavar="PAGES",
                    help="printed page numbers, e.g. 218,223,226-227")
    mm.add_argument("--edge-lines", type=int, default=4, metavar="N",
                    help="how many first and last lines of a page count as its edge (default 4)")
    mm.add_argument("--out", metavar="FILE", type=Path, help="write the rows to this JSON file")
    mt = sub.add_parser("math-text-layer", help="which pages of a PDF have a readable text layer",
                        description="Class every page of a PDF from its own text layer (no render, "
                                    "no OCR): none (a scan without a layer, or only a footer line), "
                                    "garbled (private-use glyphs, replacement or control characters, "
                                    "letters of an unrelated script) or ok. ok means readable "
                                    "glyphs only: an OCR layer that dropped the formulas still "
                                    "counts as ok. Counts and pages on screen (exit code 2 when a "
                                    "page is none or garbled); every page's numbers in --out.")
    mt.add_argument("pdf", metavar="FILE.pdf", type=Path, help="the PDF")
    mt.add_argument("--pages", metavar="RANGE",
                    help="only these file pages (1-based), e.g. 63-81,123-139")
    mt.add_argument("--min-chars", type=int, default=40, metavar="N",
                    help="a page with fewer characters (white space not counted) is none "
                         "(default 40)")
    mt.add_argument("--share", type=float, default=0.02, metavar="X",
                    help="a page is garbled when at least this share of its characters are "
                         "unusable glyphs (default 0.02)")
    mt.add_argument("--out", metavar="FILE", type=Path,
                    help="write every page's counts and class to this JSON file")
    vp = sub.add_parser("math-verdict-places", help="formula ids for the places verdicts name",
                        description="For verdict rows whose items name a place on a page "
                                    "('<page_id>: display (5.12)', written before the page was "
                                    "transcribed), look up the one display tagged with that "
                                    "number on that file page and write its id into the row's "
                                    "new items_resolved field, in a new file. Numbers used as "
                                    "landmarks ('sentence after (5.12)') are skipped. Exit code "
                                    "2 when a named number is on no display of the page, or on "
                                    "several.")
    vp.add_argument("verdicts", metavar="verdicts.jsonl", type=Path, help="the verdict rows")
    vp.add_argument("--folder", action="append", required=True, metavar="STEM=DIR",
                    help="page ids STEM_fNNN are pages of this folder (it holds "
                         "formulas.jsonl); repeatable")
    vp.add_argument("--out", required=True, metavar="FILE", type=Path,
                    help="the new verdicts file (must not exist)")
    mi = sub.add_parser("math-invention-check", help="flag engine-invented paragraphs",
                        description="Compare every paragraph of an export's pages with the page's "
                                    "text layer (when usable) or Tesseract on a 300 dpi render, "
                                    "and flag paragraphs the page does not hold (engine "
                                    "inventions: CJK text, stock phrases, image descriptions, "
                                    "made-up prose) as invention_suspect in pNNN.flags.json. "
                                    "Page text is never changed; a re-run replaces only these "
                                    "flags. Writes a JSON report (default "
                                    "EXPORT/invention_check.json).")
    mi.add_argument("export", metavar="EXPORT", type=Path, help="the math-export folder")
    mi.add_argument("--source", type=Path, metavar="FILE",
                    help="the source copy (PDF or DjVu; default: meta.json's source path)")
    mi.add_argument("--tesseract", metavar="PATH", help="the Tesseract executable")
    mi.add_argument("--ocr-lang", default="eng", metavar="L",
                    help="Tesseract language(s), e.g. eng, spa or eng+spa (default eng)")
    mi.add_argument("--threshold-layer", type=float, default=0.6, metavar="X",
                    help="flag a scored paragraph whose share in the text layer is below X "
                         "(default 0.6)")
    mi.add_argument("--threshold-tess", type=float, default=0.6, metavar="X",
                    help="the same against Tesseract (default 0.6)")
    mi.add_argument("--usable", type=float, default=0.75, metavar="X",
                    help="the text layer is used when the median share of the page's scored "
                         "paragraphs in it is at least X (default 0.75)")
    mi.add_argument("--ddjvu", metavar="PATH", help="DjVuLibre folder (a DjVu source)")
    mi.add_argument("--report", type=Path, metavar="FILE",
                    help="the JSON report (default EXPORT/invention_check.json)")
    mi.add_argument("--dry-run", action="store_true",
                    help="write the report only, no flags")
    mx = sub.add_parser("math-crosscheck", help="transcribed formulas against SciPy",
                        description="Evaluate the formulas a spec names (or harvests by their "
                                    "left-hand sides) at three parameter points through the "
                                    "book's own parametrisation table, and compare them with "
                                    "SciPy run by an external Python (--scipy-python or "
                                    "$GPDF_SCIPY_PYTHON; SciPy is not a g-pdf dependency). "
                                    "crosscheck.json and REPORT.md (formulas) in --out; counts "
                                    "on screen. See docs/math-export.md.")
    mx.add_argument("--spec", type=Path, required=True, metavar="FILE",
                    help="the cross-check spec (JSON; keep it in the run's private folder)")
    mx.add_argument("--out", type=Path, required=True, metavar="DIR",
                    help="folder for crosscheck.json and REPORT.md")
    mx.add_argument("--scipy-python", metavar="PATH", help="a Python with SciPy")
    mx.add_argument("--only", action="append", metavar="ID", help="only this entry (repeatable)")
    mx.add_argument("--formulas", type=Path, metavar="FILE",
                    help="give the formulas that passed status crosschecked in this "
                         "formulas.jsonl (a copy is kept as FILE.before-crosscheck)")
    mx.add_argument("--meta", type=Path, metavar="FILE",
                    help="with --formulas: update this meta.json's formulas_by_status")
    mw = sub.add_parser("math-watch", help="run a long step; stop it when it stops growing",
                        description="Run CMD (after --) with its output in --log, write a "
                                    "heartbeat file, and stop it with its child processes when "
                                    "the log and the --watch paths (cache folders, the step's "
                                    "own heartbeat) have not grown for --stall seconds. Exit "
                                    "code 0 done, 3 stalled, otherwise the step's own code.")
    mw.add_argument("--stall", type=float, default=600.0, metavar="SECONDS",
                    help="seconds without growth before the step is stopped (default 600; "
                         "300 for checks)")
    mw.add_argument("--watch", type=Path, action="append", default=[], metavar="PATH",
                    help="a file or folder whose growth counts as progress (repeatable)")
    mw.add_argument("--log", type=Path, required=True, metavar="FILE",
                    help="the step's stdout and stderr")
    mw.add_argument("--heartbeat", type=Path, metavar="FILE",
                    help="JSON written every poll: pid, idle seconds, status, reason")
    mw.add_argument("--step", default="", help="the step's name in the heartbeat")
    mw.add_argument("--poll", type=float, default=15.0, metavar="SECONDS",
                    help=argparse.SUPPRESS)
    mw.add_argument("--eta-log", type=Path, metavar="FILE",
                    help="append a stamped line of timing and counts (pages done of total, last "
                         "heartbeat age, a rate from awake time) every --every seconds, a note "
                         "'sleep/pause Xm' when the clock jumps, and a last line when the step ends")
    mw.add_argument("--every", type=float, default=600.0, metavar="SECONDS",
                    help="seconds between ETA lines (default 600)")
    mw.add_argument("--stop-file", type=Path, metavar="FILE",
                    help="when this file exists the ETA lines stop (the step goes on)")
    mw.add_argument("--min-free-gb", type=float, metavar="GB",
                    help="start the step only when this much physical memory is free (shared "
                         "machines); otherwise exit code 4 and nothing is started")
    mw.add_argument("--wait-free", type=float, default=0.0, metavar="MINUTES",
                    help="with --min-free-gb: wait up to this long for the memory (default 0)")
    mw.add_argument("--wait-engines", type=float, metavar="MINUTES",
                    help="before starting, wait up to MINUTES while another OCR engine "
                         "(math-export, MinerU, Marker/Surya) runs on this machine; if one still "
                         "runs, start nothing and exit 3 (one GPU engine at a time)")
    mw.add_argument("cmd", nargs=argparse.REMAINDER, metavar="-- CMD ...")
    st = sub.add_parser("strip-text", help="remove the text layer of chosen pages (new file)",
                        description="Write OUT: IN without the text of the chosen pages, so "
                                    "`gpdf-cli ocr` can redo a poor OCR layer. Images, vector "
                                    "art and links are kept; every image stream is compared "
                                    "byte for byte and nothing is written if one changed. A "
                                    "page that draws no image is never stripped (its text is "
                                    "the printed text): it is listed and left as it is.")
    st.add_argument("input", metavar="IN", type=Path, help="the PDF")
    st.add_argument("-o", "--out", metavar="OUT", type=Path, required=True,
                    help="the new PDF (never the source)")
    st.add_argument("--pages", metavar="RANGE", required=True,
                    help="1-based pages, e.g. 6-8,44; 'all'; or 'with-text' (every page "
                         "that has text)")
    st.add_argument("--force", action="store_true", help="replace an existing OUT")
    sm = sub.add_parser("set-metadata", help="set title, author and other document info (new file)",
                        description="Write OUT: IN with the document-info fields given; the "
                                    "others are kept. Lossless: the pages are not touched and "
                                    "every image is checked after the save. XMP metadata is left "
                                    "as it is (a note says when the file has some).")
    sm.add_argument("input", metavar="IN", type=Path, help="the PDF")
    sm.add_argument("-o", "--out", metavar="OUT", type=Path, required=True,
                    help="the new PDF (never the source)")
    for name in ("title", "author", "subject", "keywords", "creator", "producer"):
        sm.add_argument(f"--{name}", metavar="TEXT",
                        help="several authors: one string, e.g. 'A. Smith; B. Jones'"
                        if name == "author" else None)
    sm.add_argument("--clear-dates", action="store_true",
                    help="remove the creation and modification dates")
    sm.add_argument("--force", action="store_true", help="replace an existing OUT")
    tb = sub.add_parser("toc-bookmarks", help="bookmarks from a printed table of contents",
                        description="Place every entry of a bookmark spec on its file page and "
                                    "check it: the share of the title's words (4+ letters) found "
                                    "on that page. Spec lines: level|page|title, page a printed "
                                    "arabic number or fN for file page N; '#offset FROM-TO:N' "
                                    "says printed pages FROM..TO sit at file page printed+N (TO "
                                    "may be empty); other # lines are comments. Without "
                                    "#offset lines, printed numbers are found in the pages' own "
                                    "running heads and feet. With -o, write IN with exactly "
                                    "these bookmarks. A weak entry is written where the spec "
                                    "says and reported with the best page nearby, never moved "
                                    "(exit code 2); an entry that cannot be placed stops the "
                                    "write (exit code 1).")
    tb.add_argument("input", metavar="IN", type=Path, help="the PDF")
    src = tb.add_mutually_exclusive_group(required=True)
    src.add_argument("--spec", metavar="FILE", type=Path,
                     help="the bookmark spec (UTF-8 text)")
    src.add_argument("--from-headings", metavar="EXPORT", type=Path,
                     help="for a file without a printed contents: write a draft spec from "
                          "the headings of a math-export folder (levels from section "
                          "numbers and type sizes) and stop. A draft: it lists every "
                          "sub-heading, misses about one bookmark-worthy heading in six "
                          "and gets about four levels in ten wrong; edit it, then pass it "
                          "as --spec")
    tb.add_argument("--write-spec", metavar="FILE", type=Path,
                    help="with --from-headings: where the draft spec goes (default: printed)")
    tb.add_argument("-o", "--out", metavar="OUT", type=Path,
                    help="the new PDF (never the source); without it, check only")
    tb.add_argument("--report", metavar="FILE", type=Path,
                    help="write every entry's page, evidence and match to this JSON file")
    tb.add_argument("--min-match", type=float, default=0.6, metavar="X",
                    help="an entry is weak below this share of its title's words (default 0.6)")
    tb.add_argument("--force", action="store_true", help="replace an existing OUT")
    sc = sub.add_parser("split-chapters", help="one PDF per chapter, from a list of page ranges",
                        description="Write one PDF into OUTDIR per spec line `name.pdf|from-to` "
                                    "(1-based file pages, e.g. ch01.pdf|25-66; # lines are "
                                    "comments), or, with --from-bookmarks, per top-level "
                                    "bookmark (--write-spec saves those ranges as a spec to "
                                    "edit, e.g. to merge the front matter). Each file gets its pages as they are (text "
                                    "layer and optional-content layers kept, lossless save; "
                                    "the tagged-PDF structure tree is dropped), the bookmarks "
                                    "on those pages moved to their new page numbers, and as "
                                    "document info only a title, the first of those "
                                    "bookmarks (set the rest with set-metadata). Every page's "
                                    "text, images and rendering are checked against the "
                                    "source. Pages in no range, and pages in more than one, "
                                    "are listed. Without -o, check only: each range's page "
                                    "count and the first lines of its first page.")
    sc.add_argument("input", metavar="IN", type=Path, help="the PDF")
    how = sc.add_mutually_exclusive_group(required=True)
    how.add_argument("--spec", metavar="FILE", type=Path, help="the page ranges (UTF-8 text)")
    how.add_argument("--from-bookmarks", action="store_true",
                     help="one file per top-level bookmark, to the page before the next "
                          "(pages before the first are left out); names NN-title.pdf")
    sc.add_argument("--level", type=int, metavar="N",
                    help="with --from-bookmarks: also split at bookmarks down to level N "
                         "(default 1, the top level)")
    sc.add_argument("--write-spec", metavar="FILE", type=Path,
                    help="also write the ranges as a spec to edit and pass back with --spec")
    sc.add_argument("-o", "--out", metavar="OUTDIR", type=Path,
                    help="the folder for the new PDFs (made if missing); without it, check only")
    sc.add_argument("--force", action="store_true", help="replace existing files in OUTDIR")
    fs = sub.add_parser("fix-sideways", help="turn sideways scanned pages upright and re-OCR them",
                        description="For each chosen page, Tesseract reads the page as it is and "
                                    "turned by --turn degrees, both without the old text layer. "
                                    "Only a page whose turned reading has the higher mean "
                                    "confidence is turned in OUT (/Rotate, lossless; images "
                                    "untouched) and gets a new OCR layer; the rest are left as "
                                    "they were. Nothing is written when no page improves (exit "
                                    "code 2). Scanned pages only: a page without an image is "
                                    "never turned.")
    fs.add_argument("input", metavar="IN", type=Path, help="the PDF")
    fs.add_argument("-o", "--out", metavar="OUT", type=Path, required=True,
                    help="the new PDF (never the source)")
    fs.add_argument("--pages", metavar="RANGE", required=True,
                    help="the sideways pages (1-based), e.g. 32,162-164")
    fs.add_argument("--lang", metavar="LANGS", required=True,
                    help="Tesseract languages, e.g. eng or spa+eng")
    fs.add_argument("--turn", type=int, default=90, choices=(90, 180, 270),
                    help="degrees clockwise (default 90)")
    fs.add_argument("--jobs", metavar="N", type=int,
                    help="Tesseract processes in parallel (default: CPU count - 1)")
    fs.add_argument("--report", metavar="FILE", type=Path,
                    help="write each page's confidences and the decision to this JSON file")
    fs.add_argument("--tesseract", metavar="PATH",
                    help="the tesseract executable (default: $GPDF_TESSERACT, PATH, then "
                         r"C:\Program Files\Tesseract-OCR)")
    fs.add_argument("--force", action="store_true", help="replace an existing OUT")
    cl = sub.add_parser("scan-clean", help="clean a scanned book: dark edges, holes, paper, skew",
                        description="Write OUT: IN with the dark scan edges removed, the paper "
                                    "of layered scans whitened and skewed pages straightened. "
                                    "Nothing is resampled: images are edited where they are "
                                    "stored, and a skewed page is straightened by a turn of "
                                    "its whole content, so the text layer turns with the "
                                    "picture. Pages, bookmarks, page labels, metadata and text "
                                    "are compared with IN, and nothing is written if they "
                                    "differ. The ink under every word of the text layer is "
                                    "compared before and after, and every removed piece that "
                                    "did not touch the page border is listed. Words that "
                                    "lost ink, removed glyph-sized pieces and removed lines "
                                    "away from the edge give exit code 2: look at them, a "
                                    "rule may have taken print for an edge (a printed rule "
                                    "or ornament in the outer margin, clear of the text, "
                                    "looks like one). Every cleaned page of the written "
                                    "file is then rendered and its skew measured as a reader "
                                    "sees it: a page left more crooked than before its turn "
                                    "also gives exit code 2, and pages still over --min-turn "
                                    "are listed (exit code 2 when one is 0.15 degrees or "
                                    "more over it). Without -o, only the "
                                    "report and the samples are written: try a few pages "
                                    "with --pages and --samples before a whole book. Page "
                                    "kinds: 1-bit (edges, streaks, dust), one 8-bit image on "
                                    "white paper (a band along each side: the scan's edge "
                                    "strip; gutter shadow and punch holes only on request), "
                                    "background + masked foreground (paper to white). Other "
                                    "pages, covers and dark pages are left as they are and "
                                    "listed.")
    cl.add_argument("input", metavar="IN", type=Path, help="the scanned PDF")
    cl.add_argument("-o", "--out", metavar="OUT", type=Path,
                    help="the new PDF (never the source); without it, check only")
    cl.add_argument("--pages", metavar="RANGE",
                    help="clean only these pages (1-based, e.g. 9,20-35; odd, even or "
                         "1-155:odd for every other page); the others are copied as they "
                         "are")
    cl.add_argument("--edge-lines", action="store_true", default=None,
                    help="1-bit pages: run the edge rules a second time and remove what is "
                         "left of an edge line (narrow dashes in one line along a page side, "
                         "clear of the text)")
    cl.add_argument("--no-deskew", action="store_true", help="do not straighten pages")
    cl.add_argument("--min-turn", type=float, metavar="DEG",
                    help="leave a skew smaller than this (default 0.25; a turned image is "
                         "drawn slightly softer, so use about 0.4 for 150 dpi colour pages)")
    cl.add_argument("--dpi", type=int, metavar="N",
                    help="the scan's resolution (default: measured on each page)")
    cl.add_argument("--binding", choices=("left", "top", "right", "bottom", "auto"),
                    help="8-bit pages: the bound side as seen, where the gutter shadow is "
                         "removed (auto: left on upright pages, top on landscape ones); "
                         "default: no side, only the scan's own edge strip goes")
    cl.add_argument("--keep-print", action="store_true", default=None,
                    help="with --binding, for a book whose lines run into the gutter shadow: "
                         "divide the shade out instead of wiping it, so the line ends stay "
                         "(it bleaches a picture that reaches into the gutter; leave such "
                         "pages out with --pages)")
    cl.add_argument("--holes", metavar="PLACES",
                    help="8-bit pages: remove punch holes at these places along the long "
                         "sides: 3ring (US letter), or fractions of the side's length such "
                         "as 0.11,0.5,0.89; default: none")
    cl.add_argument("--jpeg", metavar="HOW",
                    help="how a changed JPEG page is stored: same (default: its own "
                         "quantisation tables, same size), lossless (several times larger) "
                         "or q<quality>, e.g. q90")
    cl.add_argument("--profile", type=Path, metavar="FILE",
                    help="a JSON file with any of these options (dpi, deskew, min_turn, "
                         "edge_lines, binding, keep_print, holes, jpeg) and top_marks: a copier's "
                         'arc-shaped mark near the top edge, {"odd": [from, to], "even": '
                         "[from, to]} in inches from the left edge, by odd and even page "
                         "of the file; options on the command line win")
    cl.add_argument("--samples", type=Path, metavar="DIR",
                    help="write before | after pictures (pNNNN.png) of the sample pages here")
    cl.add_argument("--sample-pages", metavar="RANGE",
                    help="the pages to picture (default: every page with a word that lost "
                         "ink, the three pages that lost the most ink and a turned page)")
    cl.add_argument("--report", type=Path, metavar="FILE",
                    help="the report (JSON, a row per page; default: next to OUT, "
                         "<name>.scan-clean.json)")
    cl.add_argument("--force", action="store_true", help="replace an existing OUT")
    dv = sub.add_parser("djvu-import", help="a DjVu scan as a PDF, with its pixels and text",
                        description="Write OUT: the DjVu IN as a PDF at the scan's own "
                                    "resolution. Black-and-white pages become 1-bit images, "
                                    "every pixel compared; pages with a colour or picture "
                                    "layer become JPEGs and are listed. The DjVu's hidden "
                                    "text goes in as invisible text at the same places. "
                                    "Bookmarks and links are not copied. Needs DjVuLibre "
                                    "(ddjvu and djvused), an external program.")
    dv.add_argument("input", metavar="IN.djvu", type=Path, help="the DjVu")
    dv.add_argument("-o", "--out", metavar="OUT.pdf", type=Path, required=True,
                    help="the new PDF")
    dv.add_argument("--no-text", action="store_true",
                    help="leave the DjVu's hidden text out (to OCR the pages anew)")
    dv.add_argument("--ddjvu", metavar="PATH",
                    help="DjVuLibre's ddjvu, or its folder (default: $GPDF_DDJVU, PATH, then "
                         "the Windows install folder)")
    dv.add_argument("--jobs", metavar="N", type=int,
                    help="processes in parallel (default: CPU count - 1, at most 16)")
    dv.add_argument("--force", action="store_true", help="replace an existing OUT")
    jb = sub.add_parser("jbig2", help="store 1-bit scans as lossless JBIG2 (smaller file)",
                        description="Write OUT: IN with its 1-bit scans stored as lossless "
                                    "JBIG2, about half the size of CCITT G4 on clean 600 dpi "
                                    "print. An image is replaced only when it gets smaller; "
                                    "masks and unusual images are left as they are and "
                                    "listed. Every image, a rendering of every page, the "
                                    "text, bookmarks, page labels, links and metadata are "
                                    "compared with IN, and nothing is written if anything "
                                    "differs. Exit code 2: no image got smaller, nothing "
                                    "written.")
    jb.add_argument("input", metavar="IN", type=Path, help="the scanned PDF")
    jb.add_argument("-o", "--out", metavar="OUT", type=Path, required=True,
                    help="the new PDF (never the source)")
    jb.add_argument("--jobs", metavar="N", type=int,
                    help="processes in parallel (default: CPU count - 1, at most 16)")
    jb.add_argument("--force", action="store_true", help="replace an existing OUT")
    pn = sub.add_parser("page-numbers", help="missing or repeated printed page numbers of a scan",
                        description="Read the printed page numbers from the text layer (top "
                                    "and bottom of each page) and report numbers that are "
                                    "missing, numbers that go back, and pages that are in the "
                                    "file twice, found by their text. Pages without a readable "
                                    "number are only listed: chapter openers and plates often "
                                    "carry none. Reads only. Exit code 2: something is missing "
                                    "or repeated.")
    pn.add_argument("pdf", metavar="FILE.pdf", type=Path, help="the PDF (needs a text layer)")
    pn.add_argument("--out", metavar="FILE", type=Path,
                    help="also write the findings to this JSON file")
    ma = sub.add_parser("md-assemble", help="a book as Markdown files from a math-export folder",
                        description="Turn a math-export folder into the book's Markdown: one "
                                    "file per chapter (from the PDF's bookmarks) plus the whole "
                                    "book, with flagged engine inventions and running heads "
                                    "removed and text the engine left out restored from the "
                                    "PDF's text layer (when Tesseract also reads it on the "
                                    "page). The book file (JSON) gives the front-matter fields "
                                    "and the book's rules (among them margin_labels, "
                                    "line_numbers and drop_caps, for thumb tabs, a numbered "
                                    "manuscript and chapter openers). Writes into an empty "
                                    "folder; every change is listed in the report.")
    ma.add_argument("export", metavar="EXPORT", type=Path, help="the math-export folder")
    ma.add_argument("--pdf", required=True, type=Path, metavar="FILE",
                    help="the final PDF the export was made from (bookmarks, text layer)")
    ma.add_argument("--book", required=True, type=Path, metavar="FILE",
                    help="the book file (JSON): title, authors, ... and the book's rules")
    ma.add_argument("-o", "--out", required=True, type=Path, metavar="OUTDIR",
                    help="the folder for the Markdown files (must be empty, unless --force)")
    ma.add_argument("--name", metavar="NAME",
                    help="the whole book's file name, NAME.md (default: the folder's name)")
    ma.add_argument("--report", type=Path, metavar="FILE",
                    help="write the full report (every change, per page) to this JSON file")
    ma.add_argument("--figures", type=Path, metavar="FILE",
                    help="a figure map (JSON, page number -> image files in marker order): "
                         "an image link goes after each figure marker")
    ma.add_argument("--tesseract", metavar="PATH",
                    help="the tesseract executable (default: $GPDF_TESSERACT, PATH, then "
                         r"C:\Program Files\Tesseract-OCR)")
    ma.add_argument("--force", action="store_true",
                    help="write into a folder that is not empty: replace the files this run "
                         "writes, keep (and list) the others")
    mn = sub.add_parser("md-check-formulas", help="numbers in a book's formulas against the PDF",
                        description="Check every number of two or more digits inside the math "
                                    "of a book's Markdown (the whole-book file md-assemble "
                                    "writes) against the PDF page's text layer, then Tesseract's "
                                    "reading of the page. Numbers found in neither are listed "
                                    "for a look at the page image. Reads only; writes the "
                                    "report if asked.")
    mn.add_argument("markdown", metavar="BOOK.md", type=Path,
                    help="the book's Markdown with md-assemble's page markers")
    mn.add_argument("--pdf", required=True, type=Path, metavar="FILE",
                    help="the PDF the Markdown was made from")
    mn.add_argument("--ocr-lang", default="eng", metavar="L",
                    help="Tesseract language(s), e.g. eng or spa (default eng)")
    mn.add_argument("--tesseract", metavar="PATH",
                    help="the tesseract executable (default: $GPDF_TESSERACT, PATH, then "
                         r"C:\Program Files\Tesseract-OCR)")
    mn.add_argument("--no-ocr", action="store_true",
                    help="text layer only: a number the layer lacks is a suspect")
    mn.add_argument("--report", type=Path, metavar="FILE",
                    help="write the suspects (page, numbers) to this JSON file")
    mi = sub.add_parser("md-index", help="index.md and manifest.json of a folder of books",
                        description="Write MD_DIR/index.md (a table of the books, then each "
                                    "book's note and chapter files) and MD_DIR/manifest.json "
                                    "(the same for programs) from the front matter of the "
                                    "Markdown files md-assemble wrote: one folder per book, "
                                    "<slug>/<slug>.md plus NN-<chapter>.md files. Paths are "
                                    "relative to MD_DIR; no timestamps, so a re-run on "
                                    "unchanged files writes the same bytes. Every link is "
                                    "checked; one that leads nowhere is listed (exit code 2).")
    mi.add_argument("md_dir", metavar="MD_DIR", type=Path, help="the folder of book folders")
    mi.add_argument("--books", type=Path, metavar="DIR",
                    help="a folder of book files (<slug>.json, as md-assemble's --book): "
                         "each book's note is its \"notes\"")
    mi.add_argument("--extra", type=Path, metavar="FILE",
                    help="a JSON list of ready entries for books converted some other way "
                         "(slug and title; optionally authors, edition, year, publisher, "
                         "language, pages, ocr, pdf, markdown, chapters, source_file, notes), "
                         "added after the folders' books")
    mi.add_argument("--intro", type=Path, metavar="FILE",
                    help="Markdown text to put under the title instead of the standard line")
    mi.add_argument("--title", default="Index", metavar="TEXT", help="the index's heading")
    mi.add_argument("--check", action="store_true",
                    help="write nothing: check the links of the index.md and manifest.json "
                         "that are there")
    mi.add_argument("--force", action="store_true",
                    help="replace an existing index.md and manifest.json")
    lc = sub.add_parser("library-copy", help="copy files into a library folder under their names",
                        description="Copy the files of a spec into DIR under their library "
                                    "names. Spec lines: source|Name in the library.pdf (# "
                                    "lines are comments; a relative source is relative to the "
                                    "spec's folder). Each file is copied under a temporary "
                                    "name and gets its name only when its SHA-256 equals the "
                                    "source's. A file already there with the same bytes is "
                                    "left; one with other bytes is not replaced without "
                                    "--replace (exit code 2). --replace needs --keep DIR: the "
                                    "replaced file is first copied there under its name and "
                                    "compared, and a file already kept there under that name "
                                    "with other bytes stops the replacement (exit code 2). "
                                    "Nothing is deleted.")
    lc.add_argument("spec", metavar="SPEC", type=Path, help="the list of files (UTF-8 text)")
    lc.add_argument("--to", dest="dest", metavar="DIR", type=Path, required=True,
                    help="the library folder (made if missing)")
    lc.add_argument("--replace", action="store_true",
                    help="replace a file in DIR that has the name but other bytes (needs --keep)")
    lc.add_argument("--keep", metavar="DIR", type=Path,
                    help="with --replace: folder for the replaced files (made if missing)")
    lc.add_argument("--record", type=Path, metavar="FILE",
                    help="write every file's source, target, size, SHA-256 and status to "
                         "this JSON file")
    lc.add_argument("--dry-run", action="store_true", help="say what would happen; copy nothing")

    rf = sub.add_parser("replace-file", help="put a checked file in place of others, keeping them",
                        description="Put NEW in place of each TARGET (files that exist, for "
                                    "example a cleaned scan in its working folder and in the "
                                    "library). Each replaced file is first copied into DIR "
                                    "under its own name and compared; then NEW is copied "
                                    "over it under a temporary name and gets the name only "
                                    "when its SHA-256 equals NEW's. A TARGET that already is "
                                    "NEW is left, so a second run changes nothing. A TARGET "
                                    "that is not found, or whose name DIR already keeps with "
                                    "other bytes, is left as it is (exit code 2). Nothing is "
                                    "deleted.")
    rf.add_argument("new", metavar="NEW", type=Path, help="the new file")
    rf.add_argument("targets", metavar="TARGET", type=Path, nargs="+",
                    help="a file to replace with NEW")
    rf.add_argument("--keep", metavar="DIR", type=Path, required=True,
                    help="folder for the replaced files (made if missing)")
    rf.add_argument("--sha256", metavar="HEX",
                    help="refuse unless NEW has this SHA-256 (the file that was checked)")
    rf.add_argument("--record", type=Path, metavar="FILE",
                    help="write NEW's size and SHA-256 and, per target, the replaced file's "
                         "size, SHA-256 and kept copy to this JSON file")
    rf.add_argument("--dry-run", action="store_true", help="say what would happen; copy nothing")
    return p


def _md_index_main(args) -> int:
    from gpdf.pipeline.mdbook import index

    try:
        if args.check:
            r = index.check_index(args.md_dir)
            print(f"checked {args.md_dir}: {r['index_links']} links in index.md, "
                  f"{r['manifest_paths']} paths in manifest.json")
        else:
            intro = args.intro.read_text(encoding="utf-8") if args.intro else None
            r = index.write_index(args.md_dir, args.books, args.extra, intro, args.title,
                                  force=args.force)
            print(f"wrote {r['written'][0]} and {r['written'][1]}: {r['books']} books, "
                  f"{r['chapters']} chapter files, {r['index_links']} links")
    except (index.MdIndexError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    missing = sorted(set(r["index_missing"]) | set(r["manifest_missing"]))
    for target in missing:
        print(f"  leads nowhere: {target}")
    if missing:
        print(f"{len(missing)} links lead nowhere")
        return EXIT_UNREVIEWED
    print("every link leads to a file")
    return EXIT_OK


def _library_copy_main(args) -> int:
    from gpdf.pipeline import filing

    try:
        r = filing.file_copies(args.spec, args.dest, args.replace, args.record, args.dry_run,
                               keep=args.keep)
    except (filing.FilingError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    would = "would " if args.dry_run else ""
    label = {filing.COPIED: f"{would}copy", filing.SAME: "already there",
             filing.REPLACED: f"{would}replace", filing.MISSING: "source not found",
             filing.REFUSED: "NOT replaced: a different file has this name (--replace)"}
    for row in r["files"]:
        what = label[row["status"]]
        if row["status"] == filing.REFUSED and "kept" in row:
            what = f"NOT replaced: {args.keep} already keeps a different file under this name"
        print(f"  {what}: {Path(row['target']).name}"
              + (f"  ({row['bytes']:,} bytes)" if "bytes" in row else f"  <- {row['source']}")
              + (f"; the old file ({row['old_bytes']:,} bytes) {would}kept as {row['kept']}"
                 if row["status"] == filing.REPLACED else ""))
    c = r["counts"]
    done = "would be copied" if args.dry_run else "copied"
    print(f"{r['folder']}: {c[filing.COPIED]} {done}, {c[filing.SAME]} already there, "
          f"{c[filing.REPLACED]} replaced, {c[filing.REFUSED]} not replaced, "
          f"{c[filing.MISSING]} not found"
          + ("" if args.dry_run else "; every copy matches its source"))
    return filing.exit_code(r)


def _replace_file_main(args) -> int:
    from gpdf.pipeline import filing

    try:
        r = filing.replace_files(args.new, args.targets, args.keep, args.sha256, args.record,
                                 args.dry_run)
    except (filing.FilingError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    would = "would be " if args.dry_run else ""
    for row in r["files"]:
        if row["status"] == filing.REPLACED:
            print(f"  {would}replaced: {row['target']}  (the old file, {row['old_bytes']:,} "
                  f"bytes, {would}kept as {row['kept']})")
        elif row["status"] == filing.SAME:
            print(f"  already the new file: {row['target']}")
        elif row["status"] == filing.REFUSED:
            print(f"  NOT replaced: {row['target']}  ({row['kept']} is a different file)")
        else:
            print(f"  not found: {row['target']}")
    c = r["counts"]
    print(f"{args.new} ({r['bytes']:,} bytes, SHA-256 {r['sha256'][:12]}...): "
          f"{c[filing.REPLACED]} {would}replaced, {c[filing.SAME]} already the new file, "
          f"{c[filing.REFUSED]} not replaced, {c[filing.MISSING]} not found"
          + ("" if args.dry_run or not c[filing.REPLACED] else
             "; every copy matches its source"))
    return filing.exit_code(r)


def _math_crosscheck_main(args) -> int:
    from gpdf.pipeline.mathocr import crosscheck

    try:
        res = crosscheck.run(args.spec, args.out, args.scipy_python, args.only)
        print(crosscheck.report(res))
        if args.formulas:
            backup = args.formulas.with_name(args.formulas.name + ".before-crosscheck")
            if not backup.exists():
                shutil.copy2(args.formulas, backup)
            c = crosscheck.mark_formulas(args.formulas, res["results"], args.meta)
            print(f"formulas.jsonl: {c['crosschecked']} crosschecked ({c['never_reviewed']} of "
                  f"them never reviewed); copy before in {backup.name}")
    except (crosscheck.CrosscheckError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_UNREVIEWED if res["counts"]["failed"] else EXIT_OK


def _math_watch_main(args, parser) -> int:
    from gpdf.pipeline.mathocr import watch

    cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not cmd:
        parser.error("math-watch needs the command after --")
    if args.wait_engines is not None:
        from gpdf.pipeline.mathocr import busy

        left = busy.wait_until_free(args.wait_engines, poll=min(20.0, max(args.poll, 0.1)),
                                    exclude={os.getpid(), os.getppid()})
        if left:
            print(f"{args.step or 'step'}: not started: another engine still runs after "
                  f"{args.wait_engines:g} min (pid {', '.join(str(p) for p, _ in left[:5])})")
            return watch.EXIT_STALLED
    low = None
    if args.min_free_gb is not None:
        from gpdf.pipeline.mathocr import memguard

        guard = memguard.wait_for_free(args.min_free_gb, args.wait_free * 60)
        if not guard.ok:
            print(f"{args.step or 'step'}: not started, {guard.reason} "
                  f"(needs {args.min_free_gb:g} GB)")
            return memguard.EXIT_NO_MEMORY
        low = memguard.LowWater()
        low.sample()
    r = watch.run_watched(cmd, args.watch, args.log, args.heartbeat, stall=args.stall,
                          poll=args.poll, step=args.step, eta_log=args.eta_log,
                          eta_every=args.every, stop_file=args.stop_file,
                          on_poll=low.sample if low else None)
    print(f"{args.step or 'step'}: {r.status} after {r.seconds:.0f} s"
          + (f" ({r.reason})" if r.reason else "")
          + (f"; lowest free memory {low.lowest:.1f} GB" if low and low.lowest is not None else ""))
    if r.status == "stalled":
        return watch.EXIT_STALLED
    return r.returncode or 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    _auto_backup(args)
    if args.command == "ocr":
        return _ocr_main(args, parser)
    if args.command == "survey":
        return _survey_main(args, parser)
    if args.command == "apply":
        return _apply_main(args, parser)
    if args.command == "export":
        return _export_main(args, parser)
    if args.command == "backup":
        return _backup_main(args)
    if args.command == "structure":
        return _structure_main(args)
    if args.command == "handoff":
        return _handoff_main(args)
    if args.command == "manual-pages":
        return _manual_pages_main(args, parser)
    if args.command == "manual-check":
        return _manual_check_main(args)
    if args.command == "math-export":
        return _math_export_main(args, parser)
    if args.command == "math-apply-review":
        return _math_apply_review_main(args)
    if args.command == "math-review-pack":
        return _math_review_pack_main(args)
    if args.command == "math-provenance":
        return _math_provenance_main(args)
    if args.command == "math-review-followup":
        return _math_review_followup_main(args)
    if args.command == "math-decide":
        return _math_decide_main(args)
    if args.command == "math-score":
        return _math_score_main(args)
    if args.command == "math-check-pages":
        return _math_check_pages_main(args)
    if args.command == "math-page-map":
        return _math_page_map_main(args)
    if args.command == "math-text-layer":
        return _math_text_layer_main(args)
    if args.command == "math-verdict-places":
        return _math_verdict_places_main(args)
    if args.command == "math-invention-check":
        return _math_invention_check_main(args)
    if args.command == "math-watch":
        return _math_watch_main(args, parser)
    if args.command == "math-crosscheck":
        return _math_crosscheck_main(args)
    if args.command in FINISH_COMMANDS:
        return _finish_main(args)
    if args.command == "scan-clean":
        return _scan_clean_main(args)
    if args.command == "djvu-import":
        return _djvu_import_main(args)
    if args.command == "jbig2":
        return _jbig2_main(args)
    if args.command == "page-numbers":
        return _page_numbers_main(args)
    if args.command == "md-assemble":
        return _md_assemble_main(args)
    if args.command == "md-check-formulas":
        return _md_check_formulas_main(args)
    if args.command == "md-index":
        return _md_index_main(args)
    if args.command == "library-copy":
        return _library_copy_main(args)
    if args.command == "replace-file":
        return _replace_file_main(args)
    if args.sheet_only:
        for flag, on in (("--dry-run", args.dry_run), ("--no-sheet", args.no_sheet),
                         ("--report", args.report), ("--accept-flagged", args.accept_flagged)):
            if on:
                parser.error(f"--sheet-only cannot be used with {flag}")
    try:
        from gpdf.pipeline import split
        from gpdf.pipeline.report import DecisionsError
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        return _split(args, split)
    except (split.SplitError, DecisionsError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
        print(f"gpdf-cli: unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
    return EXIT_ERROR


FINISH_COMMANDS = ("strip-text", "set-metadata", "toc-bookmarks", "split-chapters",
                   "fix-sideways")


def _finish_main(args) -> int:
    try:
        from gpdf.pipeline import finish, ocr, tesseract
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        if args.command == "strip-text":
            res = finish.strip_text(args.input, args.out, args.pages, force=args.force)
            print(f"wrote {res['output']}: text removed from {len(res['pages'])} page(s): "
                  f"p. {_pages(res['pages'])}")
            if res["skipped_no_image"]:
                print(f"kept the text of p. {_pages(res['skipped_no_image'])}: no image on "
                      "the page, so the text is what is printed")
            return EXIT_OK
        if args.command == "set-metadata":
            fields = {k: getattr(args, k) for k in finish.META_FIELDS}
            res = finish.set_metadata(args.input, args.out, fields, args.clear_dates,
                                      force=args.force)
            print(f"wrote {res['output']}: set {', '.join(res['changed'])}")
            if res["xmp"]:
                print("note: the file also has XMP metadata, which was not changed; some "
                      "readers show that instead")
            return EXIT_OK
        if args.command == "toc-bookmarks":
            return _toc_bookmarks(args, finish)
        if args.command == "split-chapters":
            return _split_chapters(args, finish)
        if args.command == "fix-sideways":
            return _fix_sideways(args, finish)
    except (ocr.OcrError, tesseract.TesseractError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
        print(f"gpdf-cli: unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
    return EXIT_ERROR


def _fix_sideways(args, finish) -> int:
    if args.jobs is not None and args.jobs < 1:
        raise finish.FinishError("--jobs must be at least 1")
    res = finish.fix_sideways(args.input, args.out, args.pages, args.lang, args.turn,
                              jobs=args.jobs, force=args.force,
                              tesseract_exe=args.tesseract)

    def conf(r):
        return f"{r['mean_conf']:.0f}" if r["mean_conf"] is not None else r["status"]

    for r in res["pages"]:
        print(f"  p. {r['page']:>4}  as is {conf(r['as_is']):>8}  turned {conf(r['turned']):>8}"
              f"  -> {'turned' if r['turn'] else 'left as it was'}")
    if args.report:
        import json

        args.report.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    if not res["written"]:
        print("no page reads better turned: nothing written")
        return EXIT_UNREVIEWED
    print(f"wrote {res['output']}: turned p. {_pages(res['turned'])}")
    return EXIT_OK


def _toc_bookmarks(args, finish) -> int:
    if args.from_headings:
        return _heading_spec(args, finish)
    if args.write_spec:
        raise finish.FinishError("--write-spec goes with --from-headings")
    res = finish.toc_bookmarks(args.input, args.spec, args.out, args.min_match,
                               force=args.force)
    for e in res["unplaced"]:
        print(f"NOT PLACED  p. {e['page']:>5}  {e['title']}  (spec line {e['line']})")
    for e in res["weak"]:
        b = e["best_near"]
        print(f"WEAK  p. {e['page']:>5} -> file {e['file']:>4}  match {e['match']:.2f}  "
              f"best near: file {b['file']} ({b['match']:.2f})  {e['title']}")
    if args.report:
        import json

        args.report.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    print(f"{len(res['entries'])} entries: {len(res['unplaced'])} not placed, "
          f"{len(res['weak'])} weak; file - printed page offsets: {res['offsets'] or 'none'}")
    if res["written"]:
        print(f"wrote {res['output']}")
    elif args.out is None:
        print("check only (no -o): nothing written")
    else:
        print("nothing written: fix the entries that could not be placed")
    if res["unplaced"]:
        return EXIT_ERROR
    return EXIT_UNREVIEWED if res["weak"] else EXIT_OK


def _heading_spec(args, finish) -> int:
    from gpdf.pipeline import headings

    if args.out or args.report:
        raise finish.FinishError("--from-headings only writes a draft spec: edit it, then "
                                 "run toc-bookmarks --spec with -o")
    if args.write_spec and args.write_spec.exists() and not args.force:
        raise finish.FinishError(f"{args.write_spec} already exists (pass --force to "
                                 "replace it)")
    res = headings.heading_spec(args.input, args.from_headings, args.write_spec)
    if not args.write_spec:
        print(res["text"], end="")
    levels = ", ".join(f"{n} at level {lvl}" for lvl, n in sorted(res["levels"].items()))
    print(f"{len(res['entries'])} headings ({levels})"
          + (f": draft spec written to {args.write_spec}" if args.write_spec else ""))
    if res["pages_beyond_the_pdf"]:
        print(f"note: the export has pages the PDF does not ({_pages(res['pages_beyond_the_pdf'][:5])}): "
              "is this the PDF the export was made from?")
    print("a draft: delete the headings you do not want as bookmarks, correct the levels, "
          "then run toc-bookmarks --spec on it (it checks every entry against its page)")
    return EXIT_OK


def _split_chapters(args, finish) -> int:
    if args.level is not None and (not args.from_bookmarks or args.level < 1):
        raise finish.FinishError("--level N (1 or more) goes with --from-bookmarks")
    level = (args.level or 1) if args.from_bookmarks else None
    res = finish.split_chapters(args.input, args.spec, args.out, force=args.force,
                                level=level, write_spec=args.write_spec)
    width = max(len(p["name"]) for p in res["parts"])
    for p in res["parts"]:
        size = p.get("size")
        size = ("" if size is None else f"{size / 1e6:7.2f} MB" if size >= 1e6
                else f"{size / 1e3:7.0f} KB")
        print(f"{p['name']:<{width}}  p. {p['from']:>4}-{p['to']:<4} {p['pages']:>4} pages"
              f"{size}  {len(p['bookmarks'])} bookmark(s)  | {p['start']}")
    print(f"{res['total_pages']} pages in {len(res['parts'])} files; left out: "
          f"{finish.page_ranges(res['left_out']) or 'none'}"
          + (f"; in more than one file: {finish.page_ranges(res['overlap'])}"
             if res["overlap"] else ""))
    if res["form_dropped"]:
        print("the source is a form: the fields show in the parts but can't be filled in (the "
              "form definition is not copied)")
    if args.write_spec:
        print(f"wrote the spec {args.write_spec}")
    print(f"wrote {args.out}" if res["written"] else "check only (no -o): no PDF written")
    return EXIT_OK


def _ocr_main(args, parser) -> int:
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.replace_if_better and not args.reference:
        parser.error("--replace-if-better needs --reference DIR: which of two text layers "
                     "is better cannot be told without an independent reading of the pages")
    if args.reference and not args.replace_if_better:
        parser.error("--reference is used with --replace-if-better")
    try:
        from gpdf.pipeline import ocr, tesseract
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        return _ocr(args, ocr, tesseract)
    except (ocr.OcrError, tesseract.TesseractError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
        print(f"gpdf-cli: unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
    return EXIT_ERROR


def _ocr(args, ocr, tesseract) -> int:
    from gpdf.pipeline.split import same_file

    src = args.input
    if not src.is_file():
        raise ocr.OcrError(f"no such file: {src}")
    out = args.outdir / ocr.output_name(src)
    report_path = args.report or args.outdir / f"{src.stem}_ocr.report.json"
    for path in (out, report_path):
        if same_file(src, path):
            raise ocr.OcrError(f"{path} is the source file")
    if out.exists() and not args.force:                   # before the slow part
        raise ocr.OcrError(f"{out} already exists (pass --force to replace it)")
    tess = tesseract.prepare(args.lang, args.tesseract)
    args.outdir.mkdir(parents=True, exist_ok=True)
    if args.replace_if_better:
        return _reocr(args, src, out, report_path, tess)
    report = ocr.ocr_document(src, out, args.lang, jobs=args.jobs, pages=args.pages,
                              force=args.force, tess=tess, progress=_progress("ocr"),
                              merge=args.merge_duplicates or None)
    report.save(report_path)
    _print_ocr(report, ocr, out, report_path)
    return report.exit_code


def _reocr(args, src, out, report_path, tess) -> int:
    try:
        from gpdf.pipeline import reocr
    except ModuleNotFoundError as e:
        if e.name == "wordfreq":
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    report = reocr.reocr_document(src, out, args.lang, args.reference, jobs=args.jobs,
                                  pages=args.pages, force=args.force, tess=tess,
                                  progress=_progress("ocr"),
                                  merge=args.merge_duplicates or None)
    reocr.save_report(report, report_path)
    rows = report["pages"]

    def pages(status):
        return [r["page"] for r in rows if r["status"] == status]

    print(f"wrote {out}: {len(rows)} of {report['pages_total']} pages checked "
          f"({report['summary']['seconds']:.1f} s); reference {report['reference']}")
    for status, label in ((reocr.REPLACED, "new text (better than the old layer)"),
                          (reocr.KEPT, "kept their text (the new reading is not better)"),
                          (reocr.NO_REFERENCE, "kept their text (no reference page)"),
                          (reocr.VISIBLE, "have printed text: left as they are"),
                          ("ocr", "had no text: OCR'd"), ("blank", "blank"),
                          ("no_image", "no image"), ("failed", "failed")):
        if pages(status):
            print(f"  {len(pages(status)):>4} {label}: p. {_pages(pages(status)[:30])}"
                  + (" ..." if len(pages(status)) > 30 else ""))
    for r in rows:
        if r["status"] == reocr.REPLACED:
            print(f"    p. {r['page']:>4}  agreement {r['f1_old']:.3f} -> {r['f1_new']:.3f}, "
                  f"suspect words {r['suspect_old']} -> {r['suspect_new']} %, "
                  f"words {r['words_old']} -> {r['words_new']}")
    print(f"  report: {report_path}")
    return EXIT_UNREVIEWED if report["summary"]["failed"] else EXIT_OK


def _print_ocr(report, ocr, out, report_path):
    print(f"wrote {out}: {len(report.pages)} of {report.pages_total} pages checked "
          f"({report.size_ratio:.2f}x the source size, {report.seconds:.1f} s)")
    print(f"  tesseract {report.tesseract}, tessdata {report.tessdata}, --lang {report.langs}, "
          f"{report.jobs} jobs")
    labels = {ocr.OCR: "OCR'd", ocr.HAS_TEXT: "has text layer", ocr.BLANK: "blank",
              ocr.NO_IMAGE: "no image", ocr.FAILED: "failed"}
    for status in ocr.STATUSES:
        pages = report.by_status(status)
        line = f"  {labels[status]:<15}{len(pages):>5}"
        if status == ocr.OCR and report.mean_conf is not None:
            line += f"   mean confidence {report.mean_conf:.1f}"
        elif status != ocr.OCR and pages:
            line += f"   p. {_pages([p.page for p in pages][:20])}" + (
                " ..." if len(pages) > 20 else "")
        print(line)
    if report.lowest:
        print("  lowest confidence: " + ", ".join(f"p. {p.page} ({p.mean_conf:.0f})"
                                                  for p in report.lowest))
    for p in report.by_status(ocr.FAILED):
        print(f"  p. {p.page} failed: {p.error.splitlines()[-1] if p.error else ''}")
    print(f"report:    {report_path}")


def _survey_main(args, parser) -> int:
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.sheet_only:
        for flag, on in (("ROOT", args.roots), ("--derived", args.derived),
                         ("--no-trial", args.no_trial), ("--remeasure", args.remeasure),
                         ("--jobs", args.jobs), ("--tesseract", args.tesseract)):
            if on:
                parser.error(f"--sheet-only cannot be used with {flag}")
    elif not args.roots:
        parser.error("give at least one ROOT folder")
    try:
        from gpdf.pipeline import catalogue, survey
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL", "wordfreq"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    if args.sheet_only:
        return _survey_sheet_only(args, catalogue)
    try:
        res = survey.run(args.roots, args.catalogue, args.derived, trial=not args.no_trial,
                         remeasure=args.remeasure, jobs=args.jobs,
                         tesseract_path=args.tesseract, progress=_file_progress("measuring"))
    except (survey.SurveyError, catalogue.CatalogueError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
        print(f"gpdf-cli: unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERROR
    _print_survey(res, survey, catalogue)
    return res.exit_code


def _apply_main(args, parser) -> int:
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be at least 1")
    try:
        from gpdf.pipeline import apply, catalogue, ocr, tesseract
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL", "wordfreq"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        items = apply.plan(args.catalogue, args.derived, args.only, args.force)
        tess = {} if args.dry_run else apply.prepare_tesseract(items, args.tesseract)
    except (apply.ApplyError, catalogue.CatalogueError, tesseract.TesseractError,
            OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    t0 = time.perf_counter()
    written, failed, errors = [], 0, 0
    jobs = max(1, args.jobs or (os.cpu_count() or 2) - 1)
    for it in items:
        if not it.writes:
            continue
        out = args.derived / apply.output_name(it.source)
        if args.dry_run:
            print(f"would {it.action:<14} {_short(it.rel, 60)}: pages {_spec(it.pages)}, "
                  f"--lang {it.langs} -> {out}")
            continue
        try:
            args.derived.mkdir(parents=True, exist_ok=True)
            report = apply.apply_file(it, out, tess[it.langs], jobs,
                                      progress=_progress(Path(it.source).name[:30]))
            report.save(args.derived / apply.report_name(it.source))
            apply.record(args.catalogue, it, out, report)
        except (apply.ApplyError, ocr.OcrError, OSError) as e:
            print(f"error   {_short(it.rel, 60)}: {e}", file=sys.stderr)
            errors += 1
            continue
        except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
            print(f"error   {_short(it.rel, 60)}: {type(e).__name__}: {e}", file=sys.stderr)
            errors += 1
            continue
        written.append(report)
        failed += bool(report.by_status(apply.FAILED))
        _print_applied(it, report, apply)
    refused = [it for it in items if it.refused]
    for it in refused:
        print(f"refused {_short(it.rel, 60)}: {it.refused}")
    nothing = {}
    for it in items:
        if it.note:
            key = f"{it.action} ({it.note})" if it.action in apply.WRITES else it.action
            nothing[key] = nothing.get(key, 0) + 1
    if nothing:
        print("nothing to write: " + ", ".join(f"{k} {n}" for k, n in nothing.items()))
    if args.dry_run:
        print(f"dry run: {sum(it.writes for it in items)} file(s) would be written, "
              f"{len(refused)} refused; nothing written")
    else:
        pages = {}
        for r in written:
            for p in r.pages:
                pages[p.status] = pages.get(p.status, 0) + 1
        print(f"wrote {len(written)} file(s), {len(refused)} refused, {errors} error(s); "
              "pages: " + (", ".join(f"{s} {pages[s]}" for s in apply.STATUSES if s in pages)
                           or "none") + f" ({time.perf_counter() - t0:.1f} s)")
        if written:
            print(f"recorded in {args.catalogue / apply.APPLIED}")
    if errors:
        return EXIT_ERROR
    return EXIT_UNREVIEWED if refused or failed else EXIT_OK


def _export_main(args, parser) -> int:
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.pages and not args.only:
        parser.error("--pages needs --only (it is for quick checks of one file)")
    try:
        from gpdf.pipeline import catalogue, export
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL", "wordfreq"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        items = export.plan(args.catalogue, args.out, args.only, args.pages, args.force)
    except (export.ExportError, catalogue.CatalogueError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    t0 = time.perf_counter()
    todo = [it for it in items if it.writes]
    done, errors = [], 0
    if args.dry_run:
        for it in todo:
            print(f"would export {_short(it.rel, 60)} from the {it.input_from} "
                  f"{Path(it.input).name}" + (f", pages {args.pages}" if it.pages else "")
                  + (" [no dictionary fixes]" if it.nodict else ""))
    elif todo:
        args.out.mkdir(parents=True, exist_ok=True)
        jobs = max(1, min(args.jobs or (os.cpu_count() or 2) - 1, len(todo)))
        for it, result in _run_exports(export, todo, args.out, jobs):
            if isinstance(result, Exception):
                print(f"error    {_short(it.rel, 60)}: {type(result).__name__}: {result}",
                      file=sys.stderr)
                errors += 1
                continue
            done.append((it, result))
            _print_exported(it, result)
        if done:
            log = export.write_log(args.out, done, {"pages": args.pages, "force": args.force})
            print(f"recorded in {log}")
    for it in items:
        if it.excluded:
            print(f"excluded {_short(it.rel, 60)}")
    refused = [it for it in items if it.refused]
    for it in refused:
        print(f"refused  {_short(it.rel, 60)}: {it.refused}")
    flagged = [it for it in todo if it.nodict]
    if flagged:
        print("no dictionary fixes: " + ", ".join(_short(it.rel, 40) for it in flagged))
    excluded = sum(it.excluded for it in items)
    if args.dry_run:
        print(f"dry run: {len(todo)} file(s) would be exported, {excluded} excluded, "
              f"{len(refused)} refused; nothing written")
    else:
        print(f"exported {len(done)} file(s), {excluded} excluded, {len(refused)} refused, "
              f"{errors} error(s) ({time.perf_counter() - t0:.1f} s)")
    if errors:
        return EXIT_ERROR
    return EXIT_UNREVIEWED if refused else EXIT_OK


def _backup_main(args) -> int:
    from gpdf.pipeline import backup

    try:
        res = backup.run(args.source, args.to, always=args.always)
    except (backup.BackupError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    if res.unchanged:
        print(f"unchanged since {res.dest.name}: no new backup (pass --always to make one)")
        return EXIT_OK
    print(f"copied {len(res.files)} file(s), {res.total / 1e3:.1f} KB:")
    for f in res.files:
        print(f"  {f['path']}")
    print(f"to:        {res.dest}")
    print(f"manifest:  {res.dest / backup.MANIFEST}")
    for rel in res.differs:
        print(f"gpdf-cli: error: the copy of {rel} differs from its source", file=sys.stderr)
    if res.differs:
        return EXIT_ERROR
    print("checked:   every copy matches its source (sha256)")
    print(f"restore:   copy the files back to the same relative paths under {args.source}")
    return EXIT_OK


READS_DECISIONS = ("survey", "apply", "export", "structure", "handoff")
BACKUP_TIP = ("tip: set GPDF_BACKUP_DIR to back up your review decisions automatically "
              "(README: Backing up your review work)")


def _auto_backup(args):
    """Before a command that reads the owner's decisions: back up private/book-prep to
    $GPDF_BACKUP_DIR (nothing if unchanged). One line on stderr; never stops the command.
    GPDF_NO_AUTO_BACKUP=1 turns it off."""
    reads = args.command in READS_DECISIONS or (
        args.command == "split" and (args.decisions or args.sheet_only))
    if not reads or os.environ.get("GPDF_NO_AUTO_BACKUP") == "1":
        return
    from gpdf.pipeline import backup

    if not backup.DEFAULT_SOURCE.is_dir():
        return
    to = os.environ.get("GPDF_BACKUP_DIR")
    if not to:
        print(BACKUP_TIP, file=sys.stderr)
        return
    try:
        res = backup.run(backup.DEFAULT_SOURCE, Path(to))
    except Exception as e:  # noqa: BLE001 - the backup must never block the pipeline
        print(f"gpdf-cli: warning: automatic backup failed ({e}); continuing without it",
              file=sys.stderr)
        return
    if res.differs:
        print(f"gpdf-cli: warning: automatic backup failed (the copy of {res.differs[0]} "
              f"differs from its source, in {res.dest}); continuing without it",
              file=sys.stderr)
    elif res.unchanged:
        print(f"backup: unchanged since {res.dest.name}", file=sys.stderr)
    else:
        print(f"backup: {len(res.files)} files -> {res.dest}", file=sys.stderr)


def _structure_main(args) -> int:
    from gpdf.pipeline import sections

    try:
        res = sections.run(args.text, args.out, args.only, args.decisions, args.catalogue)
    except (sections.StructureError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(sections.report(res))
    return EXIT_ERROR if res.errors else EXIT_UNREVIEWED if res.unread else EXIT_OK


def _handoff_main(args) -> int:
    from gpdf.pipeline import handoff

    try:
        res = handoff.run(args.structure, args.to, args.text, args.catalogue)
    except (handoff.HandoffError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(handoff.report(res))
    return EXIT_UNREVIEWED if res.skipped else EXIT_OK


def _manual_pages_main(args, parser) -> int:
    from gpdf.pipeline import manuals

    if args.dpi < 36:
        parser.error("--dpi must be at least 36")
    if args.coverage:
        try:
            results, problems = manuals.coverage(args.config, args.out, args.only)
            manuals.write_atomic(args.coverage, manuals.coverage_md(results, problems))
        except (manuals.ManualsError, OSError, ValueError) as e:
            print(f"gpdf-cli: error: {e}", file=sys.stderr)
            return EXIT_ERROR
        for r in results:
            print(f"  {r['slug']:<28} pages {r['pages']:>4}  listed {len(r['reported']):>3}  "
                  f"missing words {r['missing']}")
        for p in problems:
            print(f"problem  {p}")
        print(f"coverage report in {args.coverage}")
        return EXIT_ERROR if problems else EXIT_OK
    try:
        res = manuals.run(args.config, args.out, args.only, args.pages, args.dpi, args.dry_run)
    except (manuals.ManualsError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(manuals.report(res))
    return EXIT_ERROR if res.errors else EXIT_OK


def _manual_check_main(args) -> int:
    from gpdf.pipeline import manual_check

    try:
        res = manual_check.run(args.extracts, args.pages, args.config, args.report, args.files)
    except (manual_check.CheckError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(manual_check.report(res))
    return EXIT_ERROR if res.failed else EXIT_OK


def _math_export_main(args, parser) -> int:
    from gpdf.pipeline.mathocr import engine, run

    if args.dpi < 72 or args.crop_dpi < 72:
        parser.error("--dpi and --crop-dpi must be at least 72")
    opts = run.Options(args.input, args.out, args.pages, args.mineru, args.mineru_home, args.dpi,
                       args.allow_unpinned, args.identities, args.tesseract, args.cache,
                       args.inline == "per-page", args.crop_dpi, marker=args.marker,
                       llama_server=args.llama_server, marker_gguf=args.marker_gguf,
                       use_marker=args.use_marker, marker_rule=args.marker_rule,
                       inline_with=args.inline_with, style_page=args.style_page_consistency,
                       keep_awake=not args.allow_sleep, ocr_mode=args.ocr_mode,
                       ddjvu=args.ddjvu, invention_check=args.invention_check,
                       ocr_lang=args.ocr_lang, keep_banners=args.keep_banners,
                       engine_retries=max(0, args.engine_retries), force=args.force)
    if args.identity_letters:
        from gpdf.pipeline.mathocr import identities
        try:
            opts.identity_letters = identities.parse_letters(args.identity_letters)
        except ValueError as e:
            parser.error(str(e))
    try:
        summary = run.run(opts, progress=print)
    except (run.MathExportError, engine.EngineError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(run.report(summary))
    return EXIT_OK


def _math_apply_review_main(args) -> int:
    from gpdf.pipeline.mathocr import review

    try:
        rep = review.apply(args.export, args.decisions, args.dry_run)
    except (review.ReviewError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(review.report(rep))
    return EXIT_UNREVIEWED if rep.refused else EXIT_OK


def _math_review_pack_main(args) -> int:
    from gpdf.pipeline.mathocr import pack

    try:
        summary = pack.pack(args.export, args.out, tuple(k.strip() for k in args.kinds.split(",")
                                                         if k.strip()),
                            args.batch_size, args.pages, args.inline_sample, args.seed,
                            inline_pool=args.inline_pool,
                            identity_failed=args.identity_failed,
                            skip_reviewed=args.skip_reviewed)
    except (pack.PackError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(pack.report(summary))
    print(f"batches, pack.json and render.py in {args.out}")
    return EXIT_OK


def _math_provenance_main(args) -> int:
    from gpdf.pipeline.mathocr import provenance

    try:
        res = provenance.write(args.export, args.out, args.reviewer, args.meta,
                               args.review_dir, flag_latex=args.flag_latex,
                               prose_only=args.prose_only)
    except (provenance.ProvenanceError, OSError, ValueError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(provenance.report(res))
    return EXIT_OK


def _math_decide_main(args) -> int:
    from gpdf.pipeline.mathocr import decide

    try:
        if args.key == "status":
            st = decide.status(args.batch)
            print(f"{st['decided']} of {st['total']} items decided"
                  + (f"; still to decide: {' '.join(st['missing'])}" if st["missing"] else ""))
            return EXIT_OK
        if args.withdraw:
            if args.action is not None:
                print("gpdf-cli: error: --withdraw takes no action (accept, replace, flag); "
                      "use --withdraw accept|replace|flag", file=sys.stderr)
                return EXIT_ERROR
            wspan = args.span[0] if args.span else None
            if args.span_file and wspan is None:
                sf = args.span_file[0]
                wspan = (sf if sf.is_absolute() or sf.exists() else args.batch / sf).read_text("utf-8-sig").strip()
            gone = decide.withdraw(args.batch, args.key, args.withdraw, wspan,
                                   (args.occurrence or [None])[0])
            print(f"{args.key}: {', '.join(x['action'] for x in gone)} withdrawn"
                  + (" (one span)" if wspan is not None else ""))
            return EXIT_OK
        if args.action is None:
            raise decide.DecideError("give the action: accept, replace or flag")
        latex = None
        if args.action == "replace":
            lf = args.latex_file
            if lf is not None and not lf.is_absolute() and not lf.exists():
                lf = args.batch / lf                # work\KEY.tex: relative to the batch
            latex = lf.read_text("utf-8-sig") if lf is not None else sys.stdin.read()
        span = list(args.span or [])
        for sf in args.span_file or []:
            if not sf.is_absolute() and not sf.exists():
                sf = args.batch / sf
            span.append(sf.read_text("utf-8-sig").strip())
        d = decide.decide(args.batch, args.key, args.action, latex=latex, reason=args.reason,
                          span=span,
                          note=args.note, flag_type=args.flag_type, subtype=args.subtype,
                          tag=args.tag, page_text=args.page_text, after=args.after,
                          run_text=args.run_text, occurrence=args.occurrence,
                          structure_change=args.structure_change)
    except decide.DecideError as e:
        print(f"gpdf-cli: refused: {e}", file=sys.stderr)
        return EXIT_UNREVIEWED
    except OSError as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(f"{d['key']}: {d['action']} written")
    for a in d.get("ambiguous_spans", []):
        print(f"ambiguous_span: {a['key']}: span {a['latex']!r} occurs {a['count']} times in the "
              f"item, {a['page_count'] or '?'} in the page: not decided; give its --occurrence")
    return EXIT_OK


def _math_review_followup_main(args) -> int:
    from gpdf.pipeline.mathocr import pack

    try:
        res = pack.followup(args.review_dir)
        if args.out:
            import json
            args.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", "utf-8")
    except (OSError, KeyError, ValueError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(pack.followup_report(res))
    return EXIT_OK


def _math_check_pages_main(args) -> int:
    from gpdf.pipeline.mathocr import check

    try:
        res = check.check_pages(args.folder)
        if args.out:
            check.write(res, args.out)
    except (check.CheckError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(check.report(res))
    return EXIT_UNREVIEWED if res["problems"] else EXIT_OK


def _math_page_map_main(args) -> int:
    from gpdf.pipeline.mathocr import pagemap

    try:
        res = pagemap.run(args.source, args.printed, args.edge_lines)
        if args.out:
            pagemap.write(res, args.out)
    except (pagemap.PageMapError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(pagemap.report(res))
    return EXIT_UNREVIEWED if any(r["file"] is None for r in res["rows"]) else EXIT_OK


def _math_text_layer_main(args) -> int:
    from gpdf.pipeline.mathocr import textlayer

    try:
        res = textlayer.check_pdf(args.pdf, args.pages, args.min_chars, args.share)
        if args.out:
            textlayer.write(res, args.out)
    except (textlayer.TextLayerError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(textlayer.report(res))
    return EXIT_OK if res["counts"]["ok"] == res["pages"] else EXIT_UNREVIEWED


def _math_verdict_places_main(args) -> int:
    from gpdf.pipeline.mathocr import verdictplaces

    try:
        res = verdictplaces.run(args.verdicts, args.folder, args.out)
    except (verdictplaces.PlaceError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(verdictplaces.report(res))
    return EXIT_UNREVIEWED if res["counts"]["unresolved"] else EXIT_OK


def _math_invention_check_main(args) -> int:
    from gpdf.pipeline.mathocr import invention

    try:
        res = invention.check_export(
            args.export, args.source, args.tesseract, args.ocr_lang,
            invention.Thresholds(args.threshold_layer, args.threshold_tess, args.usable),
            dry_run=args.dry_run, report_path=args.report, ddjvu=args.ddjvu)
    except (invention.InventionError, OSError, ValueError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    for n in res["notices"]:
        print(f"note: {n}")
    print(invention.report(res["summary"]))
    print(("dry run: no flags written; " if args.dry_run else "") + f"report in {res['report']}")
    return EXIT_OK


def _page_numbers_main(args) -> int:
    import json

    try:
        from gpdf.pipeline import pagenumbers
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        if args.out and args.out.resolve() == args.pdf.resolve():
            raise pagenumbers.PageNumberError("--out is the PDF itself")
        res = pagenumbers.check(args.pdf)
        if args.out:
            args.out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    except (pagenumbers.PageNumberError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(pagenumbers.report(res))
    if not res["with_text"]:
        return EXIT_ERROR
    return EXIT_UNREVIEWED if pagenumbers.problems(res) else EXIT_OK


def _djvu_import_main(args) -> int:
    try:
        from gpdf.pipeline import djvuimport
        from gpdf.pipeline.finish import page_ranges
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        res = djvuimport.import_djvu(args.input, args.out, text=not args.no_text,
                                     ddjvu=args.ddjvu, jobs=args.jobs, force=args.force,
                                     progress=_progress("djvu-import"))
    except (djvuimport.ocr.OcrError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
        print(f"gpdf-cli: unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(f"wrote {args.out}: {res['pages']} pages, {res['size_before']:,} -> "
          f"{res['size_after']:,} bytes")
    print("  resolution: " + ", ".join(f"{d} dpi on {n} page(s)"
                                       for d, n in sorted(res["dpi"].items())))
    print(f"  {res['pages'] - len(res['colour'])} page(s) as 1-bit images, every pixel as in "
          "the DjVu")
    if res["colour"]:
        print(f"  with a colour or picture layer, stored as JPEG: p. {page_ranges(res['colour'])}")
    if not args.no_text:
        print(f"  {res['words']:,} words of text"
              + (f"; none on p. {page_ranges(res['no_text'])}" if res["no_text"] else ""))
    if res["bookmarks"]:
        print(f"  not copied: the DjVu's {res['bookmarks']} bookmark(s)")
    return EXIT_OK


def _jbig2_main(args) -> int:
    try:
        from gpdf.pipeline import jbig2
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        res = jbig2.store_as_jbig2(args.input, args.out, jobs=args.jobs, force=args.force,
                                   progress=_progress("jbig2"))
    except (jbig2.OcrError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
        print(f"gpdf-cli: unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERROR
    if res["written"]:
        print(f"wrote {args.out}: {res['size_before']:,} -> {res['size_after']:,} bytes")
        print(f"  {res['images']} images now JBIG2 ({res['bytes_before']:,} -> "
              f"{res['bytes_after']:,} bytes); every image and page as in the source")
    else:
        print("no 1-bit image got smaller; nothing written")
    for why, pages in res["left"].items():
        print(f"  left as they are ({why}): p. {_pages(pages[:20])}"
              + (" ..." if len(pages) > 20 else ""))
    return 0 if res["written"] else 2


def _scan_clean_main(args) -> int:
    try:
        from gpdf.pipeline.scanclean import clean
    except ModuleNotFoundError as e:
        if e.name in ("numpy", "PIL"):
            print(f"gpdf-cli: {PREP_HINT}", file=sys.stderr)
            return EXIT_ERROR
        raise
    try:
        return _scan_clean(args, clean)
    except (clean.OcrError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - one line for the user, not a traceback
        print(f"gpdf-cli: unexpected error: {type(e).__name__}: {e}", file=sys.stderr)
    return EXIT_ERROR


def _scan_clean(args, clean) -> int:
    import json

    given = clean.load_profile(args.profile) if args.profile else {}
    for name in ("edge_lines", "min_turn", "dpi", "binding", "keep_print", "holes", "jpeg"):
        if getattr(args, name) is not None:
            given[name] = getattr(args, name)
    if args.no_deskew:
        given["deskew"] = False
    opts = clean.Options(**given).check()
    report = clean.clean_document(args.input, args.out, opts, pages=args.pages,
                                  force=args.force, samples=args.samples,
                                  sample_pages=args.sample_pages,
                                  progress=_progress("scan-clean"))
    path = args.report or (args.out.with_name(f"{args.out.stem}.scan-clean.json")
                           if args.out else None)
    if path:
        path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8", newline="\n")
    s = report["summary"]
    kinds = ", ".join(f"{n} {k}" for k, n in sorted(s["kinds"].items()))
    if args.out:
        print(f"wrote {args.out}: {len(report['pages'])} of {report['pages_total']} pages "
              f"read ({kinds}); {report['size_before']:,} -> {report['size_after']:,} bytes")
    else:
        print(f"checked {args.input}: {len(report['pages'])} of {report['pages_total']} "
              f"pages read ({kinds}); nothing written (no -o)")
    print(f"  changed {len(s['changed'])} pages, straightened {len(s['turned'])}; pages, "
          f"bookmarks, labels, metadata and text as in the source; words sit within "
          f"{s['word_misfit_pt']:.2f} pt of their turned place")
    if s["left_as_is"]:
        print(f"  left as they are: p. {_pages([r['page'] for r in s['left_as_is']][:20])}"
              + (" ..." if len(s["left_as_is"]) > 20 else "") + " (reasons in the report)")
    if s["not_turned"]:
        print(f"  skewed but not turned: p. {_pages([r['page'] for r in s['not_turned']][:20])}")
    if s["not_rewritten"]:
        print(f"  only specks, image left as stored (rewriting would enlarge it): "
              f"{len(s['not_rewritten'])} pages")
    if s["more_crooked"]:
        print("  more crooked after the turn than before, as the written page shows: "
              + ", ".join(f"p. {r['page']} ({abs(r['before']):.2f} -> {abs(r['after']):.2f} "
                          "degrees)" for r in s["more_crooked"][:20])
              + (" ..." if len(s["more_crooked"]) > 20 else "")
              + "; look at these pages before using the file")
    if s["still_crooked"]:
        print(f"  still over {opts.min_turn:g} degrees off as shown: "
              f"p. {_pages([r['page'] for r in s['still_crooked']][:20])}"
              + (" ..." if len(s["still_crooked"]) > 20 else ""))
    if s["left_crooked"]:
        print(f"    of these, off by {opts.min_turn + clean.LEFT_CROOKED:g} degrees or more: "
              f"p. {_pages([r['page'] for r in s['left_crooked']][:20])}"
              + (" ..." if len(s["left_crooked"]) > 20 else "")
              + "; look at these pages before using the file")
    if s["marks_off_page"]:
        print("  marks of the text layer at the page edge that the turn moved off the page: "
              f"p. {_pages([r['page'] for r in s['marks_off_page']])}")
    if s["edge_residue"]:
        print(f"  ink still lying along an edge on {len(s['edge_residue'])} pages "
              f"({sum(r['px'] for r in s['edge_residue']):,} px): "
              f"p. {_pages([r['page'] for r in s['edge_residue']][:20])}"
              + (" ..." if len(s["edge_residue"]) > 20 else ""))
    if report.get("samples"):
        print(f"  samples: {len(report['samples']['files'])} pictures in "
              f"{report['samples']['folder']}")
    if path:
        print(f"  report: {path}")
    lost = s["words_lost_ink"]
    print(f"  {s['words_checked']:,} words of the text layer checked; {len(lost)} lost ink")
    for w in lost[:30]:
        print(f"    p. {w['page']:>4}  {w['word']!r}  lost {w['lost']:.0%} of {w['ink_px']} px"
              f"  at {w['at'][0]:.2f}, {w['at'][1]:.2f} of the page")
    if len(lost) > 30:
        print(f"    ... and {len(lost) - 30} more in the report")
    marks, lines, wiped = s["removed_marks"], s["removed_lines_off_edge"], s["wiped_marks"]
    if marks or lines:
        print(f"  removed without touching the page border: {len(marks)} glyph-sized "
              f"pieces (p. {_pages(sorted({m['page'] for m in marks})[:20])}), {len(lines)} "
              f"lines away from the edge (p. {_pages(sorted({m['page'] for m in lines})[:20])})")
    if wiped:
        print(f"  dark marks wiped inside an edge shadow: p. {_pages([w['page'] for w in wiped][:20])}")
    if any(s[k] for k in clean.PRINT):
        print("  look at these before using the file: a rule may have taken print for an "
              "edge (junk the old OCR read from a dark edge is listed too)"
              + ("; the removed pieces are pictured in the samples folder"
                 if report.get("samples", {}).get("pieces") else
                 "; --samples DIR pictures the removed pieces"))
    return clean.exit_code(report)


def _md_assemble_main(args) -> int:
    import json

    from gpdf.pipeline import tesseract
    from gpdf.pipeline.mdbook import assemble, extras

    try:
        book = assemble.load_book(args.book)
        seen = None
        if not book.get("layer_trusted"):
            lang = book.get("ocr_lang") or extras.tess_lang(book["language"])
            seen = extras.ImageText(tesseract.prepare(lang, args.tesseract), lang)
        figures = assemble.load_figures(args.figures) if args.figures else None
        res = assemble.assemble(args.export, args.pdf, book, args.out, args.name, seen,
                                args.force, figures)
        if args.report:
            args.report.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n",
                                   encoding="utf-8")
    except (assemble.MdBookError, tesseract.TesseractError, OSError, ValueError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(assemble.summary(res))
    print(f"written to {args.out}" + (f"; report in {args.report}" if args.report else ""))
    return EXIT_UNREVIEWED if res["missing"] or res["other_files"] else EXIT_OK


def _md_check_formulas_main(args) -> int:
    import json

    import pymupdf

    from gpdf.pipeline import tesseract
    from gpdf.pipeline.mdbook import extras, formulas

    try:
        md = args.markdown.read_text(encoding="utf-8")
        if not args.pdf.is_file():
            raise OSError(f"{args.pdf} not found")
        read_text = None
        if not args.no_ocr:
            read_text = extras.ImageText(tesseract.prepare(args.ocr_lang, args.tesseract),
                                         args.ocr_lang).text
        with pymupdf.open(args.pdf) as doc:
            res = formulas.check(md, doc, read_text)
        if args.report:
            args.report.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n",
                                   encoding="utf-8")
    except (tesseract.TesseractError, OSError, ValueError, RuntimeError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(f"{res['numbers_checked']} numbers in formulas, {res['suspect_numbers']} not on the "
          f"page ({len(res['suspect_pages'])} pages)")
    for s in res["suspect_pages"]:
        print(f"  p. {s['page']}: {', '.join(s['numbers'])}")
    return EXIT_UNREVIEWED if res["suspect_numbers"] else EXIT_OK


def _math_score_main(args) -> int:
    from gpdf.pipeline.mathocr import score

    try:
        summary, recall = score.run(args.ref, args.cand, args.out, args.pages)
    except (score.ScoreError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(score.terminal(summary, recall))
    print(f"score.json and REPORT.md in {args.out}")
    return EXIT_OK


def _run_exports(export, todo, out, jobs):
    """(item, counts or the exception) per item, in parallel processes with jobs > 1."""
    work = [(it, export.job_for(it, out)) for it in todo]
    if jobs == 1:
        for it, job in work:
            try:
                yield it, export.run_job(job)
            except Exception as e:  # noqa: BLE001 - reported per file, the rest go on
                yield it, e
        return
    from concurrent.futures import ProcessPoolExecutor, as_completed

    with ProcessPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(export.run_job, job): it for it, job in work}
        for fut in as_completed(futures):
            try:
                yield futures[fut], fut.result()
            except Exception as e:  # noqa: BLE001 - reported per file, the rest go on
                yield futures[fut], e


def _print_exported(it, c):
    units = c.get("units", {})
    kinds = ", ".join(f"{k} {units[k]}" for k in ("heading", "prose", "verse", "quote", "note")
                      if units.get(k))
    labels = c.get("labels", {})
    print(f"exported {_short(it.rel, 60)}: {c.get('pages') or 'txt'} pages; {kinds}; labels "
          f"found {labels.get('found', 0)}, inferred {labels.get('inferred', 0)}; "
          f"{c.get('seconds', 0):.1f} s")
    print(f"  from the {it.input_from} {it.input}")


def _spec(pages) -> str:
    if pages in (None, "all"):
        return "all"
    if isinstance(pages, list):
        return _pages(pages[:12]) + (" ..." if len(pages) > 12 else "")
    return str(pages)


def _print_applied(it, report, apply):
    before, after = report.medians()
    counts = ", ".join(f"{s} {len(report.by_status(s))}" for s in apply.STATUSES
                       if report.by_status(s))
    change = "n/a" if before is None else f"{before:.1f}% -> {after:.1f}%"
    print(f"{it.action:<14} {_short(it.rel, 60)}: {len(report.pages)} pages ({counts}); "
          f"median suspect {change}; {report.size_ratio:.2f}x size; {report.seconds:.1f} s")
    for p in report.by_status(apply.FAILED):
        print(f"  p. {p.page} failed: {p.error.splitlines()[-1] if p.error else ''}")
    print(f"  -> {report.output}")


def _survey_sheet_only(args, catalogue) -> int:
    folder = args.catalogue
    try:
        if not (folder / catalogue.CATALOGUE).is_file():
            raise catalogue.CatalogueError(f"no {catalogue.CATALOGUE} in {folder}: run the "
                                           "survey first")
        cat = catalogue.load(folder)
        decisions = catalogue.load_decisions(folder)
        t0 = time.perf_counter()
        path, size = catalogue.write_sheet(cat, decisions, folder)
    except (catalogue.CatalogueError, OSError) as e:
        print(f"gpdf-cli: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    shown = len(decisions["files"])
    print(f"sheet:     {path} ({size / 1e6:.1f} MB, {len(cat['files'])} files, "
          f"{time.perf_counter() - t0:.1f} s)")
    print(f"showing:   {shown} decision(s) from {folder / catalogue.DECISIONS}"
          if (folder / catalogue.DECISIONS).exists() else "showing:   no decisions file yet")
    return EXIT_OK


def _short(text, n):
    return text if len(text) <= n else text[: n // 2 - 1] + "..." + text[-(n - n // 2 - 2):]


def _suggestion_text(s) -> str:
    if not s:
        return ""
    a = s["action"]
    if a == "ocr_missing" and s.get("pages"):
        return f"{a} p. {_pages(s['pages'][:6])}" + (" ..." if len(s["pages"]) > 6 else "")
    return f"{a} ({s['reason']})" if s.get("reason") else a


def _print_survey(res, survey, catalogue):
    files = res.catalogue["files"]
    roots = [r["path"] for r in res.catalogue["roots"]]
    shown = list(res.scanned) + sorted(
        (k for k, e in files.items() if e["status"] == catalogue.MISSING
         and any(catalogue.under(e["path"], r) for r in roots) and k not in res.scanned),
        key=lambda k: files[k]["rel"].lower())
    head = (f"{'file':<52} {'pages':>5} {'lang':<4} {'median/wtd %':>13} {'poor':>4}  "
            f"{'suggestion':<28} decision")
    print(head)
    print("-" * len(head))
    working = False
    for k in shown:
        e = files[k]
        m = e.get("measured") or {}
        name = e["rel"] + ("  +" if e.get("working_file") else "")
        working |= bool(e.get("working_file"))
        if e["status"] == catalogue.MISSING:
            print(f"{_short(name, 52):<52} {'':>5} {'':<4} {'':>13} {'':>4}  {'missing':<28}")
            continue
        s = m.get("score") or {}
        pages = m.get("pages")
        pages = "txt" if m.get("kind") == "txt" else "?" if pages is None else str(pages)
        med = "n/a" if s.get("median") is None else f"{s['median']:.1f}"
        wtd = "n/a" if s.get("weighted") is None else f"{s['weighted']:.1f}"
        lang = (m.get("language") or {}).get("lang") or "?"
        status, _, _ = catalogue.decision_status(e, res.decisions, files)
        print(f"{_short(name, 52):<52} {pages:>5} {lang:<4} {med + ' / ' + wtd:>13} "
              f"{s.get('poor', 0):>4}  {_short(_suggestion_text(e.get('suggestion')), 28):<28} "
              f"{status}")
    if working:
        print("+ measured on its working file (--derived)")
    counts = {}
    for k in res.scanned:
        a = (files[k].get("suggestion") or {}).get("action", "?")
        counts[a] = counts.get(a, 0) + 1
    print("suggestions: " + ", ".join(f"{a} {n}" for a, n in sorted(counts.items())))
    c = res.counts
    print(f"files: {len(res.scanned)} ({res.measured} measured, {res.reused} reused; "
          f"{c.get('new', 0)} new, {c.get('moved', 0)} moved, {c.get('changed', 0)} changed, "
          f"{c.get('missing', 0)} newly missing); hashed {res.hashed_bytes / 1e6:.0f} MB")
    reused = f"; earlier trials kept for {res.trial_reused} file(s)" if res.trial_reused else ""
    if res.trial_note:
        print(f"trial: {res.trial_note}{reused}")
    else:
        print(f"trial: {res.trial_pages} pages ({res.trial_failed} failed){reused}")
    if res.trial_pages:
        print(f"  note: {survey.TRIAL_NOTE}")
    for e in res.unreadable:
        why = e.get("error") or "; ".join(e["measured"]["errors"])
        print(f"  could not read {e['rel']}: {why}")
    for w in res.warnings:
        print(f"  warning: {w}")
    print(f"time:      {res.seconds:.1f} s")
    for path in res.written:
        if path.name == catalogue.SHEET:
            print(f"sheet:     {path} ({res.sheet_bytes / 1e6:.1f} MB): open it in a browser")
        else:
            print(f"wrote:     {path}")
    dec = res.folder / catalogue.DECISIONS
    if dec.exists():
        print(f"decisions: {dec} (read; the survey never writes it)")
    else:
        print(f"decisions: none yet; Save decisions from the sheet into {res.folder}")


def _file_progress(label):
    if not sys.stderr.isatty():
        return None

    def show(done, total, name):
        end = "\n" if done == total else ""
        print(f"\r  {label} {done}/{total} {_short(name, 50):<50}", end=end, file=sys.stderr,
              flush=True)

    return show


def _progress(label):
    if not sys.stderr.isatty():
        return None

    def show(done, total):
        end = "\n" if done == total else ""
        print(f"\r  {label} {done}/{total}", end=end, file=sys.stderr, flush=True)

    return show


def _pages(nums) -> str:
    return ", ".join(str(n) for n in nums) if nums else "none"


def _split(args, split) -> int:
    src = args.input
    if not src.is_file():
        print(f"gpdf-cli: error: no such file: {src}", file=sys.stderr)
        return EXIT_ERROR
    args.outdir.mkdir(parents=True, exist_ok=True)
    stem = src.stem
    out = args.outdir / f"{stem}_split.pdf"
    if args.dry_run:
        return _dry_run(args, split, src, stem)
    if args.sheet_only:
        return _sheet_only(args, split, src, stem)
    report = split.split_document(src, out, decisions=args.decisions,
                                  accept_flagged=args.accept_flagged, force=args.force,
                                  progress=_progress("detecting"),
                                  split_progress=_progress("splitting"))
    if args.report:
        _check_writable(split, src, args.report, force=True)
        report.save(args.report)
    _print_run(report, src, out)
    return report.exit_code


def _check_writable(split, src, path, force):
    if split.same_file(src, path):
        raise split.SplitError(f"{path} is the source file")
    if path.exists() and not force:
        raise split.SplitError(f"{path} already exists (it may hold your review); "
                               "pass --force to replace it")


def _dry_run(args, split, src, stem) -> int:
    report_path = args.report or args.outdir / f"{stem}_split.report.json"
    dec_path = args.outdir / f"{stem}_split.decisions.json"
    _check_writable(split, src, dec_path, args.force)
    _check_writable(split, src, report_path, force=True)
    decisions, report = split.dry_run(src, progress=_progress("detecting"))
    if dec_path.exists():                                 # only with --force
        backup = _backup_review(dec_path, decisions)
        if backup:
            print(f"backup:    {backup} (the decisions file held a review)")
    decisions.save(dec_path)
    report.save(report_path)
    spreads = report.spreads
    print(f"{src.name}: {report.pages_in} pages, {len(spreads)} spreads, "
          f"{report.pages_in - len(spreads)} singles, {len(report.flagged)} flagged "
          f"({report.seconds:.1f} s)")
    if report.flagged:
        print("flagged pages (left whole unless reviewed):")
        for p in report.flagged:
            kind = f"spread, cut {sum(p.cut) / 2:.3f}" if p.cut else "single"
            print(f"  p. {p.page:>4}  {p.confidence:.2f}  {kind}: {'; '.join(p.reasons)}")
    print(f"report:    {report_path}")
    print(f"decisions: {dec_path}")
    if args.no_sheet:
        print("review: set \"action\" (split/keep), optionally \"cut\", and \"reviewed\": true; "
              "then run again with --decisions")
        return EXIT_OK
    _write_sheet(args, split, src, stem, decisions)
    print("review: open the sheet in a browser, review the flagged pages and Save decisions; "
          "then run again with --decisions")
    return EXIT_OK


def _backup_review(path, fresh):
    """Copy the decisions file at ``path`` to <name>.<YYYYmmdd-HHMMSS>.bak.json if it holds a
    review: any action, cut or reviewed flag differs from ``fresh`` (or it does not load).
    Returns the copy's path, or None."""
    from gpdf.pipeline.report import Decisions, DecisionsError

    try:
        old = Decisions.load(path)
        same = len(old.pages) == len(fresh.pages) and all(
            (a.action, a.cut, a.reviewed) == (b.action, b.cut, b.reviewed)
            for a, b in zip(old.pages, fresh.pages))
    except DecisionsError:
        same = False
    if same:
        return None
    base, when = path.name.removesuffix(".json"), time.strftime("%Y%m%d-%H%M%S")
    backup, k = path.with_name(f"{base}.{when}.bak.json"), 2
    while backup.exists():
        backup, k = path.with_name(f"{base}.{when}-{k}.bak.json"), k + 1
    shutil.copy2(path, backup)
    return backup


def _sheet_only(args, split, src, stem) -> int:
    """Detect and write only the review sheet. With --decisions it shows that file's
    actions, cuts and reviewed flags (checked as for a real run); the detector's verdicts
    stay fresh, so "changed" still compares against the detector."""
    from gpdf.pipeline.report import Decisions

    saved = Decisions.load(args.decisions) if args.decisions else None
    decisions, report = split.dry_run(src, progress=_progress("detecting"))
    if saved:
        saved = split.load_decisions(saved, src, len(decisions.pages), args.force)
        decisions = split.with_review(decisions, saved)
    print(f"{src.name}: {report.pages_in} pages, {len(report.flagged)} flagged "
          f"({report.seconds:.1f} s)")
    if saved:
        reviewed = sum(d.reviewed for d in decisions.pages if d.detected.flagged)
        print(f"showing:   {args.decisions} ({reviewed} / {len(report.flagged)} flagged "
              "reviewed; the file is not changed)")
    _write_sheet(args, split, src, stem, decisions)
    return EXIT_OK


def _write_sheet(args, split, src, stem, decisions):
    sheet = args.outdir / f"{stem}_split.review.html"
    _check_writable(split, src, sheet, force=True)        # holds no state: always replaced
    import pymupdf

    from gpdf.pipeline import review

    t0 = time.perf_counter()
    with pymupdf.open(src) as doc:
        size = review.write_review_sheet(doc, decisions, sheet, stem, _progress("sheet"))
    print(f"sheet:     {sheet} ({size / 1e6:.1f} MB, {time.perf_counter() - t0:.1f} s)")


def _print_run(report, src, out):
    ratio = os.path.getsize(out) / max(1, os.path.getsize(src))
    print(f"wrote {out}: {report.pages_in} -> {report.pages_out} pages "
          f"({ratio:.2f}x the source size, {report.seconds:.1f} s)")
    print(f"  split {len(report.spreads)} spreads; "
          f"{report.pages_in - len(report.spreads)} pages kept whole")
    if report.unreviewed:
        print(f"  flagged, not reviewed, left whole: p. {_pages([p.page for p in report.unreviewed])}")
    for p in report.unsplittable:
        print(f"  could not split p. {p.page}: {p.left_whole}")
    if report.needs_ocr:
        print(f"  text layer dropped, needs OCR: {len(report.needs_ocr)} page(s): "
              f"p. {_pages(report.needs_ocr)}")
    links = sum(p.links_dropped for p in report.pages)
    annots = sum(p.annots_dropped for p in report.pages)
    if links or annots:
        print(f"  dropped from split pages: {links} link(s), {annots} annotation(s)")
    if report.page_labels_dropped:
        print("  page labels dropped")
    if report.exit_code == EXIT_UNREVIEWED:
        print("  some pages were left whole: review them (see --dry-run) and run again")


if __name__ == "__main__":
    sys.exit(main())
