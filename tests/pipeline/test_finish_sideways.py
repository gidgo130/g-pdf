# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli fix-sideways with the real Tesseract: only a page that reads better turned is
turned and re-OCR'd; the others, and every image, stay as they were."""

import hashlib
import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
import pymupdf  # noqa: E402

from gpdf import cli  # noqa: E402
from gpdf.pipeline import finish, tesseract  # noqa: E402

LANG = "eng"
try:
    TESS = tesseract.prepare(LANG)
except tesseract.TesseractError as e:
    pytest.skip(f"needs Tesseract 5 with eng: {e}", allow_module_level=True)


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


@pytest.fixture(scope="module")
def sideways_book(synth, tmp_path_factory):
    """p. 1 a scan stored a quarter-turn anticlockwise (reads upright after +90); p. 2 an
    upright scan with an invisible text layer; p. 3 vector text, no image."""
    path = tmp_path_factory.mktemp("sideways") / "book.pdf"
    doc = pymupdf.open()
    dark, *_ = synth.typeset(synth.ENGLISH)
    page = doc.new_page(width=synth.OCR_H, height=synth.OCR_W)
    synth.put_image(page, synth.g4(doc, synth.to_black(np.rot90(dark))))
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    synth.put_image(page, synth.g4(doc, synth.to_black(dark)))
    page.insert_text((40, 60), "Upright control layer words", fontsize=11, render_mode=3)
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    page.insert_text((40, 60), "Vector text page without images", fontsize=11)
    doc.save(path, deflate=True)
    return path


def test_only_the_sideways_page_is_turned(sideways_book, synth, tmp_path):
    before = sha(sideways_book)
    out = tmp_path / "out.pdf"
    res = finish.fix_sideways(sideways_book, out, "1-3", LANG, tess=TESS, jobs=2)
    assert sha(sideways_book) == before
    assert res["written"] and res["turned"] == [1]
    p1, p2, p3 = res["pages"]
    assert p1["turn"] and p1["turned"]["mean_conf"] > (p1["as_is"]["mean_conf"] or 0)
    assert not p2["turn"] and not p3["turn"]
    assert p3["as_is"]["status"] == "no_image"
    with pymupdf.open(sideways_book) as a, pymupdf.open(out) as b:
        assert [p.rotation for p in b] == [90, 0, 0]
        assert finish.decoded_images(a) == finish.decoded_images(b)
        text = b[0].get_text().lower()
        words = " ".join(synth.ENGLISH).split()
        assert sum(w.lower().strip(".,;:") in text for w in words) > 0.8 * len(words)
        assert b[1].get_text() == a[1].get_text()            # control page as it was
        assert b[2].get_text() == a[2].get_text()


def test_nothing_written_when_no_page_improves(sideways_book, tmp_path, capsys):
    out = tmp_path / "out.pdf"
    res = finish.fix_sideways(sideways_book, out, "2", LANG, tess=TESS, jobs=1)
    assert not res["written"] and res["turned"] == [] and not out.exists()
    rep = tmp_path / "r.json"
    assert cli.main(["fix-sideways", str(sideways_book), "-o", str(out), "--pages", "2",
                     "--lang", LANG, "--jobs", "1", "--report", str(rep)]) == 2
    assert "nothing written" in capsys.readouterr().out
    assert json.loads(rep.read_text("utf-8"))["pages"][0]["turn"] is False


def test_cli_fix_sideways(sideways_book, tmp_path, capsys):
    out = tmp_path / "out.pdf"
    assert cli.main(["fix-sideways", str(sideways_book), "-o", str(out), "--pages", "1",
                     "--lang", LANG, "--jobs", "1"]) == 0
    assert "turned p. 1" in capsys.readouterr().out
    assert cli.main(["fix-sideways", str(sideways_book), "-o", str(out), "--pages", "1",
                     "--lang", LANG]) == 1
    assert "already exists" in capsys.readouterr().err


def test_bad_turn_refused(sideways_book, tmp_path):
    with pytest.raises(finish.FinishError, match="--turn"):
        finish.fix_sideways(sideways_book, tmp_path / "o.pdf", "1", LANG, turn=45, tess=TESS)


def test_each_page_is_read_twice(sideways_book, tmp_path, monkeypatch):
    """As it is and turned; the turned reading is the new layer (no third read)."""
    calls = []
    real = tesseract.recognize

    def counted(*a, **k):
        calls.append(a[1])
        return real(*a, **k)
    monkeypatch.setattr(tesseract, "recognize", counted)
    out = tmp_path / "out.pdf"
    res = finish.fix_sideways(sideways_book, out, "1-2", LANG, tess=TESS, jobs=1)
    assert res["turned"] == [1] and len(calls) == 4
    with pymupdf.open(out) as b:
        assert b[0].rotation == 90 and "the" in b[0].get_text().lower()


def test_cli_tesseract_option(sideways_book, tmp_path, capsys):
    out = tmp_path / "out.pdf"
    assert cli.main(["fix-sideways", str(sideways_book), "-o", str(out), "--pages", "1",
                     "--lang", LANG, "--tesseract", str(tmp_path / "no-tesseract.exe")]) == 1
    assert "no-tesseract.exe" in capsys.readouterr().err and not out.exists()
    assert cli.main(["fix-sideways", str(sideways_book), "-o", str(out), "--pages", "1",
                     "--lang", LANG, "--jobs", "1", "--tesseract", TESS.exe]) == 0


def test_layer_states_kept(sideways_book, tmp_path):
    """A garbage=3+ save merges the layered fixture's two identical layer dicts (the ON
    panel vanishes); the untouched layered pages must render as in the source."""
    from .test_finish import assert_same_renders, layered_pdf

    src = layered_pdf(tmp_path / "layers.pdf")
    with pymupdf.open(src) as doc, pymupdf.open(sideways_book) as book:
        doc.insert_pdf(book, from_page=0, to_page=0)        # p. 4: the sideways scan
        doc.save(tmp_path / "src.pdf")
    out = tmp_path / "out.pdf"
    res = finish.fix_sideways(tmp_path / "src.pdf", out, "4", LANG, tess=TESS, jobs=1)
    assert res["turned"] == [4]
    assert_same_renders(tmp_path / "src.pdf", out, pages=range(3))
