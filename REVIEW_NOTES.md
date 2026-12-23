# Review notes

Written with the first full draft (October 2026) and brought up to date on
2026-12-23. What was found and fixed since is in `REVIEW_REPORT.md` (the #
numbers below), with the results of the hand tests on Windows. Items are ordered
roughly by how likely they are to bite. **[V]** = needs verification on a real
machine; **[K]** = knock-on risk when changing related code.

## 1. Verify on Windows first

- **[V] Real-mouse drags**: tab tear-off/re-dock passed by hand on Windows (manual
  tests 1-7; Esc cancels since #10). The thumbnail drags failed there, were fixed
  (#13, #14) and pass with a real X11 mouse in CI (`tests/realinput`); the retest on
  Windows (`tests/MANUAL_TESTS.md` 16-18) is still open.
- **[V] OCR of a page in the window**: needs Tesseract + language data on the machine.
  Not hand-tested on Windows (28); Book Prep and gpdf-cli run the Tesseract program
  instead.
  `ocr.find_tessdata()` checks `GPDF_TESSDATA`, `TESSDATA_PREFIX`, PyMuPDF's
  discovery, then the default UB-Mannheim install folders. PyMuPDF's OCR may need
  the `tesseract` DLLs found at runtime. Real OCR test only ran with eng data.
- **[V] Read-aloud**: only tested with Qt's *mock* engine. Real Windows (SAPI/OneCore)
  behaviour of `stateChanged -> Ready` after each sentence, pause/resume, and rate
  is unverified; some engines report Ready late or twice. The advance logic is in
  `ReadAloudController._on_tts_state`. Spanish needs an installed voice; there is
  no language-matching of voice to text yet (user picks the voice).
- **[V] Thumbnails/rendering** on 125-150% scaling; scrolling a 500-page PDF.

## 2. Data-safety decisions to confirm

- **Saving rewrites the whole file** (`tobytes(garbage=1, deflate=True)` to a temp
  file, `os.replace`). Digital signatures are invalidated (we warn once on save,
  based on `get_sigflags()` at open). Forms, attachments, page labels, XMP, the
  structure tree and layers are tested to survive moves and copies (#21, #22);
  rarer features are not audited. A password-free file with owner restrictions
  keeps its encryption and restrictions (#31).
- **Memory-backed open**: the file is read fully into RAM, so there's no file lock
  (good on Windows) but huge PDFs cost RAM. A file changed by another program while
  open is noticed when saving, by its time and size (#15).
- **Atomic save on Windows**: `os.replace` fails if the target is open in another
  program with no share-delete (e.g. some viewers). The original is untouched and
  the dialog offers Save As (#19); a window whose save failed stays open (#23).
- **Undo is per-document, in memory** (256 MB cap, oldest steps dropped; the saved
  state may become unreachable by undo, then the doc stays "dirty"). Snapshots of
  edited pages are small standalone PDFs.
- **[K] Undoing a page delete relinks the same page object**, so bookmarks, links and
  named destinations to it come back (#1). Known gap: a page that inherits its size or
  rotation from its branch of the page tree can come back under the neighbouring
  branch, with that one's values.
- **Cross-document drag = copy** (source unchanged, no cross-doc undo link). The
  target's undo removes the inserted pages.
- **Restoring a page** (`_restore_page`: undo and redo of text edits, add text/image and
  OCR) puts the snapshot's content into the existing page object, so its xref and the
  links to it stay (#1). The page's transparency group (/Group), which `insert_pdf`
  drops, is not restored.

## 3. Editing limits (by design, make sure you accept them)

- **Typo fix = redact + redraw** in a base-14 font (Helvetica/Times/Courier family,
  guessed from flags/name). The original font isn't reused, so edited text looks
  slightly different. Characters outside Latin-1-ish glyph coverage (CJK, many
  symbols) are refused with a message. Spanish accents/ñ/¿ are fine (tested).
- **Span-level editing**: the edit dialog replaces one text span (PyMuPDF's unit,
  usually a word-run in one font). A longer replacement may overlap the next span;
  there's no reflow. Text drawn as vector outlines or images isn't editable (use
  OCR for scans).
- **Redaction side effects**: `apply_redactions` is called with images and line art
  left alone, but other text under the band that is redacted (the span's width at
  x-height, #16) is cleared. Nothing is painted over it, and links stay (#17).
- **Rotated pages (/Rotate != 0) are refused for editing** (not a bug: view-space vs
  page-space mapping for inserted text was left unproven). Searches *are*
  rotation-correct (`rotation_matrix`, tested).
- "Restructure existing content" (move/delete objects) is not started.

## 4. Metadata

- "Remove personal info" blanks author, creator, producer, keywords and deletes XMP
  (tested via save/reload at probe time). It does **not** touch: annotation/comment
  authors, embedded files, text on pages, page-level metadata, or document
  info of embedded sub-PDFs. The dialog says so; check the wording.
- Title/subject are kept on purpose. PyMuPDF may re-add `producer` on some saves
  (verified not at probe time; re-check after `save_as`).
- Dates are shown but not editable.

## 5. Performance / scaling

- Rendering is synchronous on the GUI thread (view + thumbnails). Thumbnails are
  rendered when first painted (LRU 400). Large scanned PDFs may stutter.
- Find searches the whole document synchronously on every keystroke; no debounce.
- `PdfDocument._recompute_sizes` is O(pages) per structure change; thumbnail drop
  nearest-item search is O(pages) when dropping onto empty space.
- Panel model does a full reset on each structure change (selection is restored
  heuristically: same page count -> same rows; after a move/dup/insert the
  operation sets its own selection). Undo/redo of a reorder leaves the *old*
  rows selected rather than the moved pages.

## 6. Code structure to know before refactoring

- `core/commands.py` reaches into `PdfDocument` privates (`_raw`, `_copy_pages`,
  `_insert_copy`, `_restore_page`, `_reorder`, `_structure_changed`, `_touch`) on purpose.
- `page_token(i) = (xref, generation)` is the cache key for views and
  thumbnails; anything that changes a page's look **must** call `_touch` /
  `_page_changed` (rotate does; metadata doesn't need to).
- `PdfView._on_structure_changed` resets `_current = -1` to force a
  `current_page_changed` emit; status bar depends on that.
- `PdfDocument` is now a `QObject` (signals). All views connect in `set_document`
  and must disconnect there; `DocumentTab.dispose()` does it. Add new listeners
  following the same pattern or they'll touch a closed document.
- Drag registries (tabs, pages) are process-local dicts keyed by token: a drag from
  another process does nothing. Entries are removed after `QDrag.exec`.
- Tests monkeypatch `QMessageBox.warning/question`; any new modal dialog in a code
  path that tests reach will hang them (the UI tests' teardown patches
  `question` to Discard for that reason).

## 7. Licensing reminders

- AGPL-3.0-or-later (PyMuPDF). PySide6 is LGPL. Tesseract (Apache-2.0) is used as
  an external install, not bundled. Don't vendor `tessdata` into the repo.
- PyAcro is credited as inspiration only; no code copied (it has no license).

## 8. Not built / ideas

Split view; password-protected files; recent files; editing page labels; drag pages to
reorder *across* tabs inside one window (needs a second visible panel); background
render threads; highlight of the sentence being read; merge dialog for several
files at once (currently: insert file at a position); remember window/splitter
layout; language auto-pick for TTS/OCR.
