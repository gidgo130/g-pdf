# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli ocr --replace-if-better: a page takes new OCR text only when an independent
reading says it is better; everything else keeps its text."""

import hashlib
import json

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("wordfreq")
import pymupdf  # noqa: E402

from gpdf import cli  # noqa: E402
from gpdf.pipeline import reocr, tesseract  # noqa: E402

from . import synth  # noqa: E402

GOOD = " ".join(synth.ENGLISH)
GARBLED = GOOD.replace("e", "c").replace("a", "o").replace("t", "l")


def test_compare_takes_only_a_strictly_better_text():
    d = reocr.compare(GARBLED, GOOD, GOOD, "en")
    assert d["take"] and d["f1_new"] == 1.0 and d["f1_old"] < 0.6
    assert d["suspect_new"] < d["suspect_old"]
    assert not reocr.compare(GOOD, GOOD, GOOD, "en")["take"]            # equal: keep
    assert not reocr.compare(GOOD, GARBLED, GOOD, "en")["take"]         # worse: keep
    half = " ".join(GOOD.split()[: len(GOOD.split()) // 2])
    assert not reocr.compare(GARBLED, half, half, "en")["take"]         # too few words
    assert not reocr.compare(GARBLED, GOOD, "", "en")["take"]           # nothing to judge by


def test_reference_folder_forms(tmp_path):
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "p007.md").write_text("# Title\n\nSome <b>bold</b> $x^2$ \\alpha text", "utf-8")
    (tmp_path / "pages" / "notes.md").write_text("not a page", "utf-8")
    refs = reocr.read_reference(tmp_path)
    assert list(refs) == [7] and "<b>" not in refs[7] and "alpha" not in refs[7]
    flat = tmp_path / "flat"
    flat.mkdir()
    (flat / "p12.txt").write_text("twelve", "utf-8")
    assert reocr.read_reference(flat) == {12: "twelve"}
    with pytest.raises(reocr.ReOcrError):
        reocr.read_reference(tmp_path / "pages" / "none")
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(reocr.ReOcrError):
        reocr.read_reference(empty)


try:
    TESS = tesseract.prepare("eng")
except tesseract.TesseractError:
    TESS = None
needs_tesseract = pytest.mark.skipif(TESS is None, reason="needs Tesseract 5 with eng")


def layer(page, words, garble=False):
    for x0, y0, x1, y1, word in words:
        if garble:
            word = word.replace("e", "c").replace("a", "o").replace("t", "l")
        page.insert_text((x0, y1 - 2.5), word, fontname="tiro", fontsize=11, render_mode=3)


def scan(doc, lines=synth.ENGLISH):
    dark, words, *_ = synth.typeset(lines)
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    synth.put_image(page, synth.g4(doc, synth.to_black(dark)))
    return page, words


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """Five scan pages: garbled layer, good layer, no layer, visible text, garbled layer
    without a reference page. Returns (source, output, report)."""
    root = tmp_path_factory.mktemp("reocr")
    doc = pymupdf.open()
    page, words = scan(doc)
    layer(page, words, garble=True)
    page, words = scan(doc)
    layer(page, words)
    scan(doc)
    page, _ = scan(doc)
    page.insert_text((36, 30), "Printed words over the scan", fontname="tiro", fontsize=9)
    page, words = scan(doc)
    layer(page, words, garble=True)
    doc.set_toc([[1, "Start", 1]])
    src = root / "book.pdf"
    doc.save(src, garbage=3, deflate=True)
    ref = root / "export" / "pages"
    ref.mkdir(parents=True)
    for n in (1, 2, 3, 4):
        (ref / f"p{n:03d}.md").write_text("\n\n".join(synth.ENGLISH), "utf-8")
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    code = cli.main(["ocr", str(src), "-o", str(root / "out"), "--lang", "eng",
                     "--replace-if-better", "--reference", str(root / "export"), "--jobs", "2"])
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    report = json.loads((root / "out" / "book_ocr.report.json").read_text("utf-8"))
    return src, root / "out" / "book_ocr.pdf", report, code


@needs_tesseract
def test_statuses(run):
    _, _, report, code = run
    assert code == 0
    assert [r["status"] for r in report["pages"]] == [
        "replaced", "kept", "ocr", "visible_text", "kept_no_reference"]
    assert report["summary"]["replaced"] == [1]
    first, second = report["pages"][:2]
    assert first["take"] and first["f1_new"] > 0.95 > first["f1_old"]
    assert not second["take"] and second["f1_old"] > 0.95


@needs_tesseract
def test_replaced_page_has_the_new_text_once_and_kept_pages_their_own(run):
    src, out, _, _ = run
    truth = [w for line in synth.ENGLISH for w in line.split()]
    with pymupdf.open(src) as a, pymupdf.open(out) as b:
        assert len(b) == 5 and b.get_toc() == a.get_toc()
        new = [w[4] for w in b[0].get_text("words")]
        assert abs(len(new) - len(truth)) <= 3                     # one layer, not two
        assert sum(w in set(truth) for w in new) > 0.95 * len(truth)
        assert "Thc" not in new and "The" in new
        for i in (1, 3, 4):
            assert a[i].get_text("words") == b[i].get_text("words")
        assert len(b[2].get_text("words")) > 0.95 * len(truth)     # had none: read as ocr does
        for pa, pb in zip(a, b):                                    # every scan untouched
            xa, xb = pa.get_images()[0][0], pb.get_images()[0][0]
            assert a.xref_stream_raw(xa) == b.xref_stream_raw(xb)
        assert all(s["type"] == 3 for s in b[0].get_texttrace())


def test_replace_needs_a_reference(tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main(["ocr", str(tmp_path / "x.pdf"), "-o", str(tmp_path), "--lang", "eng",
                  "--replace-if-better"])
    assert "--reference" in capsys.readouterr().err
