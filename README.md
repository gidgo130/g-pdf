# g-pdf

A lean, local PDF workstation for Windows (and anywhere Python and Qt run): the
things you actually use in Acrobat, without the bloat, accounts, or cloud.

> **Status: v0.2.** Everything below is implemented and has automated tests, on
> Windows and Linux (with real mouse drags on Linux). By hand on Windows, tabs,
> windows, opening files and viewing have passed; dragging thumbnails failed and has
> been fixed, but not tried again, and editing, saving, read-aloud, OCR and Book Prep
> are still to be tried. The results are in
> [`REVIEW_REPORT.md`](REVIEW_REPORT.md), the checklist in
> [`tests/MANUAL_TESTS.md`](tests/MANUAL_TESTS.md), and the open questions and
> risks in [`REVIEW_NOTES.md`](REVIEW_NOTES.md).

## What works

- **Tabs and windows**: open several PDFs as tabs; drag a tab out to its own
  window, drag it back (like browser tabs); drop `.pdf` files onto a window.
- **Page manipulation** (thumbnail panel on the left, or the Pages menu):
  drag thumbnails to reorder, multi-select, rotate, delete, duplicate, insert a
  blank page or another PDF, extract pages to a new file. Drag pages into
  another open window to copy them there. Drop a `.pdf` file onto the panel to
  insert it at that spot. Page labels (the printed numbering) belong to the
  positions: a moved page takes the label of its new place. Layers that are
  switched off stay off in copied and extracted pages.
- **Undo/redo** for every change (Ctrl+Z / Ctrl+Y), unsaved-changes marker (●),
  and safe saving (written to a temp file, then swapped in).
- **Read aloud**, fully offline, using the voices installed on your system.
- **Light content editing**: Edit Text (click a line to fix a typo), Add Text,
  Add Image. Currently for pages that are not rotated.
- **Find** (Ctrl+F) with highlights; **bookmarks** tree.
- **Document properties** in plain language, with a one-click "Remove personal
  info".
- **OCR** for scanned pages (needs Tesseract installed; see below).
- Zoom, fit width, go to page; high-DPI aware.

## Planned

- Split view, restructuring existing page content (move/delete elements),
  password-protected PDFs, background rendering for very large files.

## Optional: OCR on Windows

Install Tesseract from <https://github.com/UB-Mannheim/tesseract/wiki> (tick the
languages you need, e.g. Spanish). g-pdf finds it in the default install folder,
or set the `GPDF_TESSDATA` environment variable to the `tessdata` folder.

## Optional: read-aloud voices

Uses the Windows voices under Settings > Time & language > Speech. To read
Spanish, add a Spanish voice pack there.

## Install and run (Windows)

You need Python 3.10 or newer. Check with `python --version`.

```powershell
git clone https://github.com/<your-username>/g-pdf.git
cd g-pdf

# A virtual environment keeps this project's packages separate from the rest
# of your Python install.
python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python -m gpdf                    # or: python -m gpdf some.pdf other.pdf
```

If PowerShell refuses to run `Activate.ps1`, allow local scripts once with
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again.
In `cmd.exe`, use `.venv\Scripts\activate.bat` instead.

## Book prep (gpdf-cli)

The three review sheets (split, catalogue, structure) are explained control by
control in [docs/review-sheets.md](docs/review-sheets.md).

`gpdf-cli split` turns two-page spread scans into single pages. It writes a new
file and never changes the original. It needs the `prep` extra (numpy, Pillow):

```powershell
pip install -e ".[prep]"          # from a clone; or: pip install "g-pdf[prep]"
```

The extra also installs [wordfreq](https://github.com/rspeer/wordfreq) for the
survey's text-quality score. Its code is Apache-2.0 and its word lists are
CC BY-SA 4.0; together they take about 60 MB.

1. **Dry run.** Nothing is split yet:

   ```powershell
   gpdf-cli split book.pdf -o out --dry-run
   ```

   This writes `out\book_split.report.json`, `out\book_split.decisions.json`
   and the review sheet `out\book_split.review.html`, and lists the pages the
   detector is unsure about ("flagged"), with reasons. `--no-sheet` skips the
   sheet.
2. **Review** in the sheet: open `book_split.review.html` in Edge, Chrome or
   Firefox (it works offline, straight from the file). It starts at the first
   flagged page. The dashed line is the detector's guess; the red line is the
   cut. To move it:
   - click near the top or bottom edge of the page (or the close-up) to put
     that end of the cut there;
   - drag a round handle to move one end (Shift-drag moves the whole line), or
     drag the line itself to move all of it; while you hold it, the mouse wheel
     turns it 0.1° per notch about the point under the cursor;
   - **Ctrl+←/→** move it by 0.1% of the width (with Shift: 1%), **Ctrl+↑/↓**
     turn it 0.1° clockwise / counter-clockwise about its middle (with Shift:
     1°), and **V** makes it vertical.

   Press **S** to split, **K** to keep the page whole, **Enter** to accept what
   is shown, **R** to reset the cut, the arrow keys to move between pages, and
   **?** for the list of keys. Click a thumbnail
   to change a page the detector was sure about. Then click **Save decisions**
   and save `book_split.decisions.json`, preferably in the `out` folder (Firefox
   puts it in Downloads). The sheet keeps unsaved work in the browser and offers
   to restore it when reopened; **Load decisions...** reopens a saved file. The
   sheet shows the command for the next step, with a Copy button.
3. **Real run:**

   ```powershell
   gpdf-cli split book.pdf -o out --decisions out\book_split.decisions.json
   ```

   This writes `out\book_split.pdf`. Reviewed pages are applied exactly as you
   set them. Flagged pages you did not review stay whole, and the command
   exits with code 2 and lists them. `--accept-flagged` takes the detector's
   guess for those pages instead. Without `--decisions`, the detector's guesses
   are used and flagged pages stay whole.

Pages pieced together from black-and-white images, text and lines are first
drawn into one black-and-white image, which is then split.

Split pages lose their links, annotations and any text layer. The report lists
those pages, and the text pages need OCR again. Bookmarks to a split page now
point to its first half. Page labels are dropped. Existing output files are only
replaced with `--force`, except the review sheet, which holds no state and is
always rewritten. A forced dry run first copies a decisions file that holds a
review to `book_split.decisions.<date-time>.bak.json`. If the PDF changed after
the dry run, the decisions file is refused; run the dry run again or pass
`--force`.

To rebuild only the review sheet (for example after a g-pdf update) without
touching the decisions file or the report:

```powershell
gpdf-cli split book.pdf -o out --sheet-only --decisions out\book_split.decisions.json
```

The sheet then opens showing that saved review. Without `--decisions` it shows
the detector's guesses.

## Book prep: a DjVu as a PDF

```powershell
gpdf-cli djvu-import book.djvu -o book.pdf
```

`djvu-import` turns a DjVu scan into a PDF at the scan's own resolution.
Black-and-white pages become 1-bit images with exactly the DjVu's pixels. Pages
with a colour or picture layer are stored as JPEG at the same resolution, and
listed. The DjVu's hidden text is kept as invisible text at the same places, in
any script; `--no-text` leaves it out if you want to OCR the pages anew.
Bookmarks and links are not copied. The PDF is larger than the DjVu (a 733-page
book went from 27 to 74 MB); run `jbig2` on the finished file to make it smaller.

It needs [DjVuLibre](https://djvu.sourceforge.net/), a separate free program (on
Windows: `winget install DjVuLibre.DjView`). `--ddjvu PATH` or `$GPDF_DDJVU`
names its folder if it is not found.

## Book prep: OCR

`gpdf-cli ocr` adds an invisible, searchable text layer over each scanned page.
The scan image itself is not changed. It needs Tesseract 5 with the book's
languages. On Windows:

1. Download the installer from <https://github.com/UB-Mannheim/tesseract/wiki>.
2. In the installer, under **Additional language data**, tick **Spanish**.
   English is included.
3. Add `C:\Program Files\Tesseract-OCR` to `PATH`, or let gpdf-cli find it
   there. You can also use `--tesseract PATH` or the `GPDF_TESSERACT` variable.

Then:

```powershell
gpdf-cli ocr out\book_split.pdf -o out --lang spa        # eng+spa for English with Spanish quotes
```

This writes `out\book_split_ocr.pdf` and `out\book_split_ocr.report.json`, and
lists the pages with the lowest confidence. Only pages that have a scan image
and no text yet are read. Pages that already have a text layer, blank pages and
pages without an image are listed and left as they are. `--pages 40-59` limits
the run to those pages, and `--jobs N` sets how many Tesseract processes run at
once (the default is one fewer than the number of CPUs). If Tesseract fails on
a page, that page is left without text and the command exits with code 2.

The new file is packed: small objects are stored together, and identical fonts,
images and other page resources are kept once. In a PDF with layers that second
step is done only with `--merge-duplicates`; the layers are never merged.

To redo a poor OCR layer without making any page worse, give an independent
reading of the pages to judge by:

```powershell
gpdf-cli ocr book.pdf -o out --lang eng --replace-if-better --reference export
```

`export` is a math-export folder (`pages\pNNN.md`) or a folder of `pNNN.md` or
`pNNN.txt` files, where `p001` is file page 1. A page that has an OCR layer is
read again and takes the new text only if its word agreement with the
reference is not lower, it has at least 97 % as many words, its share of
suspect words is not higher, and it is strictly better on the first or the
last of these. Every other page keeps its text. A page without a reference
page keeps its text too, and printed (visible) text is never touched. The
report lists the figures for every page.

## Book prep: cleaning a scan

`gpdf-cli scan-clean` removes the dark edges of a scanned book, whitens the
paper of layered scans and straightens skewed pages, into a new file:

```powershell
gpdf-cli scan-clean book.pdf --pages 9,20,35 --samples samples      # try three pages: pictures only
gpdf-cli scan-clean book.pdf -o clean.pdf --samples samples         # the whole book
```

Nothing is resampled. Images are edited where they are stored, and a skewed
page is straightened by turning its whole content, so the text layer turns
with the picture. Pages, bookmarks, page labels, metadata and text are compared
with the source, and nothing is written if they differ.

The rules judge shape and place, not meaning, so every run reports what may
have been print:

- words of the text layer that lost ink under them;
- every removed piece that did not touch the page border: pieces the size of a
  letter, and lines away from the page edge (an ornament or a rule down the
  outer margin, clear of the text, looks like a scan edge; a thin rule across the
  page that starts and ends within the text's width, as under a table, stays);
- ink still lying along an edge, per page.

Any of the first two gives exit code 2. `--samples DIR` writes before and after
pictures of the pages most worth a look and sheets of the removed pieces. Without
`-o` only the report and the pictures are written, so try a few pages first.

The turn is worked out from the stored picture, so the result is measured
separately: every cleaned page of the written file is rendered and its skew
read as a reader sees it. A page that stands more crooked than before its turn
is listed and gives exit code 2. A page still over `--min-turn` that was not
held back for a stated reason is listed too; it gives exit code 2 only when it
is 0.15 degrees or more over it, because the two measures differ by a tenth or
two of a degree on a page near the limit.

What is cleaned depends on how a page is stored:

- **1-bit pages:** dark edges, streaks and dust in the margin. `--edge-lines`
  runs the rules a second time and removes what is left of an edge line.
- **One 8-bit image on white paper:** the scan's own dark edge strip. The
  gutter shadow goes only with `--binding left` (or `top`, `right`, `bottom`,
  `auto`). Where lines run into the shadow, add `--keep-print`: the shade is
  divided out instead of wiped, so the line ends stay. Neither suits a picture
  that reaches into the gutter; leave such pages out with `--pages`. In a book
  split into single pages the bound side changes from page to page, so clean
  the left-hand and right-hand pages in two runs, the second on the output of
  the first; in PowerShell, `--pages ((1..392 | ? { $_ % 2 }) -join ',')` gives
  the odd pages of 392 (`-not ($_ % 2)` the even ones). Punch holes go only with
  `--holes 3ring` or their places along the edge. A changed JPEG is stored again
  with its own tables, at about the same size; `--jpeg lossless` keeps untouched
  pixels exactly and is several times larger. Grey paper is not whitened on
  these pages.
- **Background under a masked foreground** (Internet Archive scans): the paper
  goes white through one tone curve. Show-through fades to about half; it is
  not removed, because faint table rules are as light as show-through.

Covers, dark pages and pages stored any other way are left as they are and
listed. A page with links is cleaned but not turned. `--min-turn` sets the
smallest skew that is straightened (default 0.25 degrees; about 0.4 suits
150 dpi colour pages, which viewers draw slightly softer when turned).
`--profile FILE` reads the options from a JSON file, including `top_marks` for
a copier's mark at a fixed place near the top edge.

## Book prep: storing 1-bit scans smaller

```powershell
gpdf-cli jbig2 book.pdf -o small.pdf
```

`jbig2` stores black-and-white (1-bit) scans as lossless JBIG2 instead of CCITT
G4 or Flate. Two books went from 74.5 to 38.9 MB and from 47.9 to 36.4 MB, in a
few minutes each. Every pixel stays the same: letters are never swapped for
look-alikes, as some JBIG2 programs do. An image is replaced only when it gets
smaller; masks and unusual images are left as they are and listed. Before the
new file is put in place, every image, a rendering of every page, the text,
bookmarks, page labels, links and metadata are compared with the source. If no
image gets smaller, nothing is written (exit code 2). The encoder is part of
g-pdf and needs only the `prep` extra. Run it last: `scan-clean` stores the
pages it changes as G4.

## Book prep: missing and repeated pages

```powershell
gpdf-cli page-numbers book.pdf
```

`page-numbers` reads the printed page numbers from the text layer (run `ocr`
first on a scan without one) and lists which file pages carry which printed
pages, numbers that are missing, numbers that go back, and pages that are in the
file twice, found by their text. It exits with code 2 when something is missing
or repeated. A missing number can be a blank page that was left out of the scan.
Pages without a readable number are only listed: chapter openers and plates
often carry none. The same goes for pages before the first number and after the
last. Roman numerals are not read, and a repeated page without text
is not found. `--out FILE` also writes the findings as JSON. The PDF is never
changed.

## Book prep: finishing a PDF

Five commands finish a searchable PDF. Each writes new files and never changes
the source:

```powershell
gpdf-cli strip-text book.pdf -o stripped.pdf --pages 6-8,44   # drop a poor OCR layer, then run ocr again
gpdf-cli fix-sideways book.pdf -o upright.pdf --pages 32,162-164 --lang eng
gpdf-cli toc-bookmarks book.pdf --spec toc.txt -o marked.pdf --report toc.json
gpdf-cli set-metadata marked.pdf -o final.pdf --title "Title" --author "A. Smith; B. Jones"
gpdf-cli split-chapters final.pdf --spec chapters.txt -o chapters
```

- **`strip-text`** removes the text layer of the pages you choose. `with-text`
  means every page that has text. Images, vector art and links are kept, and
  every image is compared byte for byte. A page that draws no image is never
  stripped, because its text is the printed text.
- **`fix-sideways`** reads each page with Tesseract as it is and turned
  (`--turn 90`, `180` or `270`). It turns a page (lossless `/Rotate`) and gives
  it a new OCR layer only if the turned reading scores higher; that reading
  becomes the layer, so each page is read twice. Nothing is written when no
  page improves (exit code 2). `--tesseract PATH` names the executable.
- **`toc-bookmarks`** builds bookmarks from a spec typed from the printed
  contents. Each line is `level|page|title`, where `page` is a printed page
  number or `fN` for file page N. Printed page numbers are found in the pages'
  own running heads and feet. Where a book's feet carry other numbers, add a
  line `#offset FROM-TO:N`. Every entry is checked against its page. A weak
  match is reported with the best page nearby, never moved (exit code 2). An
  entry that can't be placed stops the write. Without `-o` it only checks.
  For a file without a printed contents, `--from-headings EXPORT --write-spec
  draft.txt` writes a draft spec from the headings of a math-export folder,
  with levels from section numbers and type sizes. It is a draft: against the
  bookmarks of fourteen books (1,352 entries, none made from these headings) it
  found 82 % on the right page and the right level for 61 % of those, and it
  lists every sub-heading. Delete the lines you don't want, correct the levels,
  then pass it as `--spec`.
- **`set-metadata`** sets the document information (title, author, subject,
  keywords, creator, producer). `--clear-dates` removes the creation and
  modification dates. The pages are not touched.
- **`split-chapters`** writes one PDF per line of a spec, `name.pdf|from-to`
  (file pages, e.g. `ch01.pdf|25-66`). Each file keeps its pages as they are,
  text layer and optional-content layers included (hidden layers stay hidden),
  and gets the bookmarks and the page labels of those pages. Its document
  information is only a title, its first bookmark (set the rest with `set-metadata`). A tagged PDF's
  structure tree is dropped (kept, a 33-page part of a textbook came out at
  110 MB); text extracted from a part then shows the hyphens the page draws,
  where the source's tags gave soft hyphens. A form's fields show but can't be
  filled in, because the form definition is not copied; the command says so.
  Every page's text, images and rendering are checked against the source before
  the file is put in place, so a failed run leaves an earlier file as it was. Pages in no range, and in more
  than one, are listed. Without `-o` it only checks, showing the first lines
  of each range's first page.
  `--from-bookmarks` (in place of `--spec`) starts a file at each top-level
  bookmark (`--level 2` also at the next level down), named `NN-title.pdf`.
  `--write-spec FILE` saves those ranges as a spec: edit it (merge the front
  matter, drop the covers) and run again with `--spec`.

## Book prep from the window

The **Book Prep** menu runs split and OCR on the current tab's file, without a
terminal. It needs the same `prep` extra, and Tesseract for OCR. It works on the
file on disk, so a tab with unsaved changes is saved first (or nothing runs).
The outputs go in a folder next to the file, `<name>_prep\`, with the same file
names `gpdf-cli` writes. A file that is already inside a `*_prep` folder writes
beside itself. Existing outputs are replaced only after you confirm. Each step
shows its progress and can be cancelled.

- **Split Spreads…** runs the dry run and opens the split review sheet in your
  browser (see [docs/review-sheets.md](docs/review-sheets.md#split-review-sheet)).
  Review the flagged pages and press **Save decisions**. Save the file in the
  prep folder, or leave it in Downloads. Back in g-pdf, a panel shows the
  decisions file it found: the prep folder's, or the newest
  `<name>_split.decisions*.json` in Downloads (browsers name repeats
  `... (1).json`). It also shows when the file was saved and how many flagged
  pages it reviews. Use **Choose another…** for a different file, then
  **Apply split**. If flagged pages were left unreviewed, g-pdf offers to split
  them by the detector's guess. If the PDF changed since the dry run, it says so
  and offers to run the dry run again. `<name>_split.pdf` opens in a new tab.
- **OCR Document…** asks for the languages (one or more, from the languages
  your Tesseract has installed). It writes `<name>_ocr.pdf` and
  `<name>_ocr.report.json`, then opens the result with the OCR check panel.
- **Check OCR…** opens the panel for a file whose `<name>_ocr.report.json` is
  next to it or in its prep folder. The panel lists the pages by mean
  confidence, lowest first (failed pages above them), with the word count and
  the share of low-confidence words. Click a row to go to that page. **Show OCR
  text** draws the invisible text layer over the scan as boxes with their text.
  Nothing is saved; it only changes what is drawn. The pane below shows the
  page's extracted text, so misreads stand out.

## Book prep: survey

`gpdf-cli survey` is a read-only look at a whole corpus. It never changes
anything under the folders it reads, and it applies nothing:

```powershell
gpdf-cli survey "C:\fuentes" "C:\lecturas" --catalogue out\catalogue --derived out
```

It walks each folder for `*.pdf` and `*.txt` and writes three things into
`out\catalogue`:

- `catalogue.json`, with one entry per file. Each entry holds page facts,
  scan or born-digital, the language, a text-quality score, duplicates and a
  suggested action.
- `catalogue.review.html`, the review sheet.
- `cache\`, word shingles used to find duplicates.

A file is identified by its contents, so later runs keep your decisions when
a file moves, and flag them for re-confirming when a file changes.

- **Text quality** is the share of suspect lowercase words: unknown to the
  word lists, mixed case like `opouyIy`, or a digit in a word like `Jap6n`
  or `e1`. Each page is graded good (< 3%), fair, or poor (>= 8%). Checked
  against ground truth, suspect % is roughly half the word error rate; it
  does not see real-word substitutions, dropped accents or letter-spaced
  words. Two rates are shown apart: unknown capitalised and short foreign
  words (names, or Tesseract reading an ornament), and words missing an
  accent (`tambien`).
- **Working files.** With `--derived`, a source's `<name>_split_ocr.pdf`
  (or `_rebuilt.pdf`, `_ocr.pdf`, `_split.pdf`) is measured instead of the
  source. The source's own layer is kept for comparison.
- **Duplicates.** Files that share most of their text are the same work.
  One is kept: a PDF before a `.txt`, then the more complete one, then the
  cleaner text, then the one with more bookmarks.
- **Suggestions.** Each file gets `keep_text`, `ocr_missing` (pages),
  `rebuild_layer`, `exclude` (duplicate, other language) or `review`, with
  its reasons. For a scan with a weak text layer, Tesseract re-reads up to 8
  pages as a trial, and `rebuild_layer` is suggested only if that is clearly
  better (by suspect % plus the capitalised/foreign rate, on both sides; the
  audit found this does not favour re-OCR). Pages with ink but no text are
  tried too: text or picture.
  `--no-trial` skips the trial.

Open the sheet in a browser (its controls are explained in
[docs/review-sheets.md](docs/review-sheets.md)). Check each file, change the
action or add a title, author, year, page offset or notes, and press
**Confirm** (or **Confirm all shown**). Then press **Save decisions** and keep
`catalogue.decisions.json` in the catalogue folder. The survey reads that
file but never writes it. A re-run only hashes unchanged files; use
`--remeasure` to measure everything again, and `--sheet-only` to rewrite
just the sheet. The command exits with code 2 if a file could not be read or
a trial page failed.

### Applying the decisions

```powershell
gpdf-cli apply --catalogue out\catalogue --derived out --dry-run
gpdf-cli apply --catalogue out\catalogue --derived out
```

`apply` acts only on confirmed decisions, and only after checking that each
file is still the one the survey measured. For `rebuild_layer` (and
`ocr_missing`) it writes `out\<name>_rebuilt.pdf` and a report. Tesseract
reads each page as the OCR step does. Only once it has read a page is the
old invisible text removed and the new text laid over the untouched scan.
A page with visible text, a page whose text cannot be removed and a page
Tesseract failed on keep their old layer. Links, notes and bookmarks stay.
`keep_text` and `exclude` write nothing.

`--dry-run` prints the plan. `--only TEXT` limits it to files whose path
contains TEXT. An existing output needs `--force`. Two files with the same
name (`a\libro.pdf`, `b\Libro.pdf`) would share one output, so both are refused,
even with `--force`: rename one and survey again, or exclude one. Sources, `catalogue.json`
and the decisions file are never changed. Each output is recorded in
`applied.json` in the catalogue folder. The next survey (with `--derived`)
measures the `_rebuilt.pdf` and shows the decision as **applied**. Exit
code 2 means a file was refused or a page failed.

### Exporting the text

```powershell
gpdf-cli export --catalogue out\catalogue --out out\text --dry-run
gpdf-cli export --catalogue out\catalogue --out out\text
```

`export` writes clean, citable text for every confirmed (or applied) entry
that is not excluded. It reads the applied output if there is one, else the
working file, else the source, and checks each file's hash first. Pending,
re-confirm, missing and changed files are refused (exit code 2). For each
entry it writes, in `out\text`:

- `<name>.jsonl`: one record per heading, paragraph, verse, quote or note,
  in reading order, with its PDF pages and printed page labels (or, for a
  `.txt`, its line numbers), its language and flags such as `low_quality`.
- `<name>.pages.jsonl`: per page, the label, the page kind (body, contents,
  index, blank, front), the running head that was removed, and every removed
  line with its reason.
- `<name>.apparatus.jsonl`: the contents and index pages, kept out of the text.
- `<name>.txt`: a readable version with `[p. 74 · pdf 74]` at each page.

`export.json` records the inputs, their hashes and the counts.

Line breaks, headings, page numbers, running heads, footnotes and
letter-spaced words are decided from where the characters sit on the page.
Word lists are used only where the layout cannot decide (hyphens, OCR's "."
for a hyphen, letter-spacing without measurable gaps). Tick **No dictionary
fixes** for an entry in the review sheet to turn the word lists off for it,
for a poet's invented words. `--only TEXT` and `--pages 74-75` (with
`--only`) are for quick checks; an existing output needs `--force`. As in
`apply`, files that would share an output name are refused.

### Structure and handoff

`structure` divides each exported entry into parts, sections (an essay, a
text, a chapter) and subsections. Each one gets a title, its own author (the
critic of an anthology essay, the manifesto's author), a role (front,
editorial, primary, criticism, notes, bibliography, index, back, other), its
pages, and a confidence with the evidence behind it. You check this in a
review sheet. `handoff` then writes the files your search app reads, one per
working file, named by that file's sha256 (the format is in
[docs/handoff-format.md](docs/handoff-format.md)). The text folder, the
working files and the catalogue folder are only read.

Both commands open the working files: `structure` reads each PDF's
bookmarks, page count and metadata, and `handoff` hashes each file again.
If you renamed or moved a working file after the export, both look for it
by its sha256 in the catalogue's root folders and its old folder, among
files of the size the catalogue recorded. They use the file they find and
report it as `moved: <old> -> <new>`, without renaming or recording
anything. The catalogue is `private\book-prep\catalogue` unless you pass
`--catalogue DIR`. A working file that is not found, or whose bytes changed
since the export, gets a warning and exit code 2. `structure` then detects
without its bookmarks, so decisions that depend on them may not match.
`handoff` skips the entry.

1. Detect, and write the review sheet:

   ```powershell
   gpdf-cli structure --text private\book-prep\text --out private\book-prep\structure
   ```

   Then open `private\book-prep\structure\structure.review.html` in a
   browser. It works offline, straight from the file. Every control, and how
   a book is divided into units and sections, is explained in
   [docs/review-sheets.md](docs/review-sheets.md).
2. Review. Entries with low-confidence sections come first; click a row to
   open it. In the section tree you can:
   - edit a title, author or role in place;
   - use **Move…** to move where a section starts (pick from the units around
     it);
   - use **Merge** to merge a section into the one before it;
   - use **Split…** to start a new section at a unit, with its title, author
     and role.

   Check the authors and roles. For example, mark Carpentier's "Prólogo a El
   reino de este mundo" in the Caribe anthology as primary if you want it
   counted as a period text, and split Ariel's sections V and VI. **Role of
   every section** sets one role for a whole entry. Fill in each entry's
   metadata (title, author or editor, year, publisher) and click **Confirm
   metadata**. Tick **Structure reviewed** for an entry that needs no
   changes. Click **Save decisions** and move the downloaded
   `structure.decisions.json` into `private\book-prep\structure`. The sheet
   keeps unsaved work in the browser and offers to restore it when you
   reopen it.
3. Run step 1's command again. It applies your decisions and reports how many
   were applied and how many are stale. The sheet should show your changes,
   with no stale decisions. A decision is **stale** when the text of the unit
   it names has changed since you made it (the export was redone); it is not
   applied, and the sheet marks it. Remove it and decide again. An
   **unmatched** decision names a section that no longer exists. `--decisions
   FILE` reads another decisions file; the tool never writes one.
4. Write the handoff files:

   ```powershell
   gpdf-cli handoff --structure private\book-prep\structure --to private\book-prep\handoff
   ```

   For every exported entry that is not excluded in the catalogue, this writes
   `<sha256>.gpdf.jsonl` and `handoff.json`, the index. Each file holds the
   entry's metadata, its sections and every paragraph, verse, quote and note
   in reading order. An entry is skipped (exit code 2) when its export changed
   since `structure` ran (run step 3 again) or its working file changed since
   the export (export it again). Nothing in the folder is deleted. Files whose
   working file has changed are listed as no longer current; remove them
   yourself.
5. Back up:
   `gpdf-cli backup --to "$env:OneDriveCommercial\g-pdf-backups"`. The backup
   now includes `structure.decisions.json`.

### Backing up your review work

Your review decisions can't be regenerated: the split `*_split.decisions.json`
files, `catalogue\catalogue.decisions.json`, `structure\structure.decisions.json`
and any `*.bak.json` backups of them. Everything else (PDFs, exports, caches, `catalogue.json`) the pipeline
writes again. `backup` copies only the decision files to a dated folder,
`g-pdf-backup-YYYYmmdd-HHMMSS`, keeping their paths. It adds `manifest.json`
(sizes, sha256 hashes) and checks every copy against its source. It never
changes the source or earlier backups. `--source` defaults to
`private\book-prep`.

If the decision files and their hashes are the same as in the newest backup's
`manifest.json`, `backup` makes no new folder and prints `unchanged since
<folder>`. A missing or unreadable earlier manifest counts as changed.
`--always` makes a new dated folder anyway.

**Automatic backup.** When the `GPDF_BACKUP_DIR` environment variable is set,
every command that reads your decisions (`split --decisions` or
`--sheet-only`, `survey`, `apply`, `export`, `structure`, `handoff`) first
backs up `private\book-prep` there. Because unchanged decisions are skipped,
this costs nothing between review sessions. It prints one line:
`backup: unchanged since …` or `backup: N files -> <folder>`. If the
backup fails (folder unreachable, a copy that doesn't match), you get a
warning and the command runs anyway. Without the variable, the command prints
a one-line tip. Set `GPDF_NO_AUTO_BACKUP=1` to turn the automatic backup off.

Setting it up (once):

1. In PowerShell, find your OneDrive folder: `echo $env:OneDriveCommercial`
   (a work or school account). If that prints nothing, use `$env:OneDrive` in place of
   `$env:OneDriveCommercial` below.
2. Set the variable for your user:
   `[Environment]::SetEnvironmentVariable("GPDF_BACKUP_DIR", "$env:OneDriveCommercial\g-pdf-backups", "User")`
3. Close and reopen VS Code (and any PowerShell window) so it sees the
   variable. Check with `echo $env:GPDF_BACKUP_DIR`.
4. From then on, every survey/split/apply/export/structure/handoff run backs
   up your decisions first whenever they changed. Check the new dated folder
   appears in OneDrive (File Explorer: the cloud icon turns green).

A manual `gpdf-cli backup --to "$env:GPDF_BACKUP_DIR"` still works anytime
(add `--always` for a fresh folder even when nothing changed). Expect 4 files
(3 split decisions + catalogue decisions), 5 once you have saved the structure
review, plus any `.bak.json`.

To restore, copy the files from the dated folder back to the same relative
paths under `private\book-prep`.

## Machine shop manuals workflow

A separate workflow from the book pipeline, for the equipment manuals of a machine
shop. `manual-pages` writes every page of each manual as text with its PDF page and
printed label; extracts (Markdown files, written by hand or by an agent) quote those
pages with a page tag on every block, plus one manifest and one findings file per
batch; `manual-check` proves each quote, number and table row against the pages.
The page records, `manuals.json` and the check reports live in
`private\machine-shop\` (`pages`, `check`), never committed; the extracts go to a
folder of your choice, which `manual-check` only reads. Details:
[docs/manual-pages.md](docs/manual-pages.md) and
[docs/manual-check.md](docs/manual-check.md).

## Machine shop manuals (manual-pages)

`manual-pages` is for a different corpus: born-digital equipment manuals (Haas,
Bridgeport, JET, Grizzly, Wilton, Miller ...) whose text a training manual quotes
and must cite down to the page. It writes every page of each manual as faithful
text in reading order, stamped with its PDF page and its printed page label, with
headings, numbered steps, bullets, warning boxes, spec lists (dot leaders),
tables and figures kept as blocks of their own and the figures cropped to PNG.
Nothing is paraphrased or corrected: no word lists, no dictionary. It never
touches the book pipeline (`survey`, `apply`, `export`, `structure`, `handoff`)
or its folders.

```powershell
gpdf-cli manual-pages --config private\machine-shop\manuals.json --out private\machine-shop\pages
gpdf-cli manual-pages --config ... --out ... --only grizzly-g0602 --pages 30-35 --dpi 150
gpdf-cli manual-pages --config ... --out ... --dry-run
```

`manuals.json` names the source folder (only read), one entry per manual (slug,
file, maker, model, doctype, doc number, revision, date, control, the shop
machines it serves, an optional PDF page range, notes) and the files left out
with the reason. `--pages` redoes only those pages and keeps the manual's other
records. Outputs (each written to a temporary file, then renamed):

- `<slug>.pages.jsonl`: a `file` record (the entry, the PDF's sha256, page
  count), then one record per page with its label and blocks;
- `<slug>.md`: the same for people, `## pdf 30 · p. 28` per page;
- `figures/<slug>_pdf030_f1.png`: the figure crops;
- `manual-pages.json`: per manual counts (pages, labels found/inferred/none,
  figures and MB, tables, specs, warnings, steps, dropped glyphs, seconds) and
  the excluded list.

The page record fields and block kinds are in
[docs/manual-pages.md](docs/manual-pages.md).

### Checking extracts (manual-check)

`manual-check` checks page-cited extracts of these manuals (Markdown files with a
header block and a page tag such as `[p. 32 / pdf 33]` on every block) against the
page records and the PDF's own text: verbatim quotes on the cited page, numbers in
summaries, table rows against the page's table (merged cells included), printed
labels in the tags, figure files, file names, size and the manifest.

```powershell
gpdf-cli manual-check --extracts "<extracts folder>" --pages private\machine-shop\pages `
    --config private\machine-shop\manuals.json --report private\machine-shop\check [FILE ...]
```

It writes `check.json` and `check.md` to `--report` (never into the extracts
folder) and exits with 1 when a file fails. The conventions are in
[docs/manual-check.md](docs/manual-check.md).

## Math books and papers (math-export)

`gpdf-cli math-export` turns a PDF of a mathematical book or paper (or a page
range) into per-page Markdown + LaTeX in the distribution-atlas page format,
with a review queue of the formulas worth a second look and numeric identity
checks on the formulas that parse; `math-apply-review` applies the checked
decisions and `math-score` measures any output against a reference. The engine
is MinerU, installed separately and run as an external program (never bundled:
its licence terms differ from g-pdf's). The identity checks need the
`mathcheck` extra (`pip install -e ".[mathcheck]"`: sympy, mpmath, antlr4).
Everything is in [docs/math-export.md](docs/math-export.md).

```powershell
gpdf-cli math-export book.pdf --out out --pages 63-81 --mineru C:\path\venv-mineru
gpdf-cli math-apply-review --export out\book --decisions review_decisions.jsonl
gpdf-cli math-invention-check out\book [--source book.pdf] [--ocr-lang eng+spa] [--dry-run]
gpdf-cli math-score --ref ref_pages --cand out\book --out scores
gpdf-cli math-text-layer book.pdf [--pages 63-81]          # none / garbled / ok per page
gpdf-cli math-page-map book.pdf --printed 218,226-227      # file page of a printed page
gpdf-cli math-watch --log run.log --watch out\book\cache -- CMD ...   # stop a long step that stalls
```

The review and the checks after it (see [docs/math-review.md](docs/math-review.md) and
docs/math-export.md):

```powershell
gpdf-cli math-review-pack --export out\book --out review --inline-sample 40 --seed 1   # batches to review
gpdf-cli math-review-followup review                       # where the sample calls for more review
gpdf-cli math-provenance --export out\book --reviewer NAME # how each formula was checked
gpdf-cli math-check-pages out\book                         # delimiters, braces, row breaks, flags
gpdf-cli math-crosscheck --spec spec.json --out check --scipy-python C:\path\python.exe   # against SciPy
gpdf-cli math-verdict-places verdicts.jsonl --folder STEM=out\book --out resolved.jsonl   # ids for "display (N)"
```

Running `math-export` again reuses the engine's cached output. It is refused when it would
replace pages you have reviewed or edited; `--force` replaces them.

math-export also checks the assembled pages for engine inventions (text the page
does not hold, such as CJK passages or image descriptions) against the PDF's text
layer or Tesseract, and flags them as `invention_suspect` without changing the page;
`--no-invention-check` skips this and `--ocr-lang L` (default `eng`) sets
Tesseract's language. `math-invention-check` runs the same check on final pages after
review (`--dry-run`: a JSON report, no flags). A flag decision on a page's grouped
inline item names its spans, `"spans": [{"latex_primary": "...", "occurrence": n}]`
(`occurrence` when the span repeats on the page), so each flag is tied to its span;
`math-decide KEY flag --span LATEX [--occurrence N]` writes it.

### The book as Markdown (md-assemble)

`gpdf-cli md-assemble` turns a finished math-export folder into the book's Markdown:
one file per chapter (from the final PDF's bookmarks) plus the whole book, each with
YAML front matter and `<!-- page 37 (printed p. 21) -->` markers. Paragraphs the
invention check flagged, running heads and the engine's remarks about the image
are removed; text the engine left out is put back from the PDF's text layer under
`*[not in the conversion above, restored: page N]*`, but only when Tesseract also
reads it on the rendered page (a text layer can hold covered, unprinted text).
`md-check-formulas` then looks up every number in the formulas on its page.

```powershell
gpdf-cli md-assemble out\book --pdf book.pdf --book book.json -o md\book [--figures figs.json] [--report report.json]
gpdf-cli md-check-formulas md\book\book.md --pdf book.pdf [--ocr-lang eng] [--report suspects.json]
```

The book file gives the front matter and the book's rules; only `title` and
`language` are required:

```json
{"title": "A Handbook of Bread", "authors": ["A. Baker"], "edition": "2nd",
 "year": 2001, "publisher": "Crumb Press", "language": "en", "source_file": "bread.pdf",
 "chapter_level": 1,
 "running_heads": "^(A Handbook of Bread|Chapter \\d+ / .+)$",
 "fixes": {"drop": [{"page": 16, "start": "Theorem 1.2", "reason": "invented by the engine"}]}}
```

Other rules: `chapter_regex` (chapters by bookmark title instead of level),
`keep_dropped` (dropped running feet that are content, such as `^Example \d+$`),
`no_printed_pages`, `layer_trusted` (no Tesseract confirmation), `layer_clean`,
`layer_from_ocr` (the whole text layer came from a scanner's OCR), `drop_cjk_cyrillic`,
`pdf_link` and `ocr_lang`. Three rules for what a book prints in its margins:
`margin_labels` (a list of the thumb-tab labels printed down every page: on a page
that holds five or more of them, all go), `line_numbers` (the margin line numbers
of a numbered manuscript, checked against the PDF's text layer) and `drop_caps`
(the large first letter of a chapter opener, put back where the engine left it
out). Hand fixes, each with its reason: `blank_pages`, `drop`,
`keep`, `replace` (page `"*"` for every page) and `no_restore`. The output folder must
be empty; `--force` replaces only the files the run writes and lists any others.
Every change is in the report. Exit code 2 means pages the PDF has are missing from
the export, other Markdown files were found in the folder, or (md-check-formulas)
some numbers were not found on their page.

### An index of the books (md-index) and filing the PDFs (library-copy, replace-file)

```powershell
gpdf-cli md-index md --books books [--extra other.json] [--intro intro.md] [--title "My books"]
gpdf-cli md-index md --check
gpdf-cli library-copy library.txt --to "D:\Library\Quality" [--record record.json] [--dry-run]
gpdf-cli library-copy library.txt --to "D:\Library\Quality" --replace --keep replaced
gpdf-cli replace-file clean.pdf ocr\book.pdf "D:\Library\Quality\Author - Book.pdf" --keep replaced
```

`md-index` writes `md\index.md` (a table of the books, then each book's note and
chapter files) and `md\manifest.json` (the same for programs) from the front
matter of the files md-assemble wrote. `--books` is a folder of book files, whose
`notes` become each book's note; `--extra` adds ready entries for books converted
some other way. Every link is checked, and one that leads nowhere gives exit
code 2. `--check` only checks the index and manifest that are there. Existing
files are replaced only with `--force`.

`library-copy` copies files into a folder under their library names. The spec
has one `source|Name in the library.pdf` line per file. Each copy gets its name
only when its SHA-256 equals the source's. A file already there with the same
bytes is left, and one with other bytes is not replaced without `--replace`.
`--replace` needs `--keep DIR`: the file it replaces is first copied into that
folder under its name and compared, and a file already kept there under the
name with other bytes stops the replacement (exit code 2). Nothing is deleted.

`replace-file` puts a new version of a file in every place the old one lies,
and keeps the old one. Each replaced file is first copied into the `--keep`
folder under its own name and compared; then the new file is copied over it and
compared. `--sha256` refuses a new file that is not the one you checked, and
`--record` writes sizes and SHA-256 values to a JSON file. A target that already
is the new file is left, so a second run changes nothing. A target that is not
found, or whose name the `--keep` folder already holds with other bytes, is
left as it is (exit code 2).

## Keyboard shortcuts

| Action | Shortcut |
| --- | --- |
| Open / New window | Ctrl+O / Ctrl+N |
| Close tab / Close window | Ctrl+W / Ctrl+Shift+W |
| Next / previous tab | Ctrl+Tab / Ctrl+Shift+Tab |
| Zoom in / out | Ctrl+`+` (or Ctrl+`=`) / Ctrl+`-` |
| Fit width / actual size | Ctrl+0 / Ctrl+1 |
| Go to page | Ctrl+G |
| Save / Save as | Ctrl+S / Ctrl+Shift+S |
| Undo / Redo | Ctrl+Z / Ctrl+Y |
| Find | Ctrl+F |
| Rotate left / right | Ctrl+[ / Ctrl+] |
| Delete / duplicate pages | Ctrl+Del / Ctrl+D |
| Select all pages | Ctrl+Shift+A |
| Read aloud panel | Ctrl+Shift+R |
| Toggle sidebar | F4 |
| Scroll | Mouse wheel, arrow keys, PgUp/PgDn, Home/End |

## Development

```powershell
pip install -e ".[dev]"
pytest
```

Tests run without a display. Real mouse drags can't be simulated headlessly, so
the tab drag-out gesture has a manual checklist in
[`tests/MANUAL_TESTS.md`](tests/MANUAL_TESTS.md).

Layout: `gpdf/core` is Qt-light PDF logic, `gpdf/ui` is the interface. The UI
never talks to PyMuPDF directly; everything goes through `gpdf/core/document.py`.

## License

g-pdf is licensed under the **GNU Affero General Public License v3.0 or later**
(see [`LICENSE`](LICENSE)). It builds on [PyMuPDF](https://github.com/pymupdf/PyMuPDF),
which is AGPL-licensed, so this project is too. If you distribute a modified
version, you must make its source available under the same license.

## Credits

- Inspired by [PyAcro](https://github.com/samjanjua6/PyAcro) by samjanjua6, a
  PySide6 + PyMuPDF PDF workstation. g-pdf is an independent implementation with
  a different scope and architecture; no PyAcro code was copied.
- [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (Artifex Software) does the PDF
  parsing and rendering.
- [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) provides the
  interface.
