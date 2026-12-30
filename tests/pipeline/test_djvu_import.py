# SPDX-License-Identifier: AGPL-3.0-or-later
"""djvu-import: a DjVu's pixels, resolution and hidden text in a PDF. DjVuLibre is played
by stand-ins; the last tests run the real tools where they are installed."""
import subprocess
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from PIL import Image

from gpdf import cli
from gpdf.pipeline import djvuimport
from gpdf.pipeline.mathocr import djvu
from gpdf.pipeline.scanclean.pixels import pix

from .fake_exe import make_exe

# p. 1 black and white, p. 2 with a picture, p. 3 with a colour layer that is all black,
# p. 4 black and white without text
DUMP = """  FORM:DJVM [605]
    DIRM [44]         Document directory (bundled, 6 files 4 pages)
    FORM:DJVI [9899] {dict.djbz} [I]
      Djbz [9887]       JB2 shared dictionary
    FORM:DJVU [47] {a.djvu} [P1]
      INFO [10]         DjVu 401x600, v24, 200 dpi, gamma=2.2
      INCL [9]          Indirection chunk --> {dict.djbz}
      Sjbz [17]         JB2 bilevel data
      TXTz [469]        Hidden text (text, etc.)
    FORM:THUM [708] {x.thumb} [T]
      TH44 [696]        Thumbnail icon for page 1
    FORM:DJVU [429] {c.djvu} [P2]
      INFO [10]         DjVu 200x300, v24, 100 dpi, gamma=2.2
      Sjbz [17]         JB2 bilevel data
      BG44 [261]        IW4 data #1, 74 slices, v1.2 (color), 100x150
    FORM:DJVU [429] {d.djvu} [P3]
      INFO [10]         DjVu 200x300, v24, 100 dpi, gamma=2.2
      Sjbz [17]         JB2 bilevel data
      FGbz [12]         JB2 colors data, v0, 1 colors
    FORM:DJVU [47] {e.djvu} [P4]
      INFO [10]         DjVu 200x300, v24, 100 dpi, gamma=2.2
      Sjbz [17]         JB2 bilevel data
"""
SIZE = "width=401 height=600\nwidth=200 height=300\nwidth=200 height=300\nwidth=200 height=300\n"
TEXT = r"""(page 0 0 401 600
 (line 40 500 300 530
  (word 40 500 120 530 "Größe")
  (word 140 500 220 530 "λόγος")
  (word 240 500 300 530 "a\"b\\c\303\251"))
 (line 40 400 60 420
  (word 40 400 60 420 "7")))
(page 0 0 200 300
 (line 20 100 180 130 "слово 漢字"))
(page 0 0 200 300
 (word 20 200 60 220
  (char 20 200 40 220 "o")
  (char 40 200 60 220 "k")))
(page 0 0 0 0 "")
"""
FAKE_DJVUSED = r'''
import os, sys
from pathlib import Path
script = sys.argv[sys.argv.index("-e") + 1]
folder = Path(os.environ["FAKE_DJVU"])
sys.stdout.buffer.write((folder / (script + ".out")).read_bytes())
'''
FAKE_DDJVU = r'''
import os, sys
from pathlib import Path
opt = {a.split("=")[0]: a.split("=", 1)[1] for a in sys.argv[1:] if "=" in a}
assert opt["-subsample"] == "1" and sys.argv[-1] == "-"
name = "p" + opt["-page"] + "." + opt["-format"]
data = (Path(os.environ["FAKE_DJVU"]) / name).read_bytes()
if sys.platform == "win32":
    import msvcrt
    msvcrt.setmode(1, os.O_BINARY)
sys.stdout.buffer.write(data)
'''


def ink(w, h, seed):
    """Noise beside a solid block: every pixel counts, also in the odd last columns."""
    a = np.random.default_rng(seed).random((h, w)) < .3
    a[h // 4:h // 2, w // 4:w // 2] = True
    return a


def pbm(a) -> bytes:
    return b"P4\n%d %d\n" % (a.shape[1], a.shape[0]) + np.packbits(a, axis=1).tobytes()


def ppm(a) -> bytes:
    return b"P6\n%d %d\n255\n" % (a.shape[1], a.shape[0]) + a.astype(np.uint8).tobytes()


@pytest.fixture
def book(tmp_path, monkeypatch):
    """(a DjVu of four pages behind stand-in tools, its black pixels per page)."""
    folder = tmp_path / "tools"
    folder.mkdir()
    make_exe(folder, "ddjvu", FAKE_DDJVU)
    make_exe(folder, "djvused", FAKE_DJVUSED)
    monkeypatch.setenv(djvu.ENV_VAR, str(folder))
    monkeypatch.setenv("FAKE_DJVU", str(folder))
    pages = {1: ink(401, 600, 1), 3: ink(200, 300, 3), 4: ink(200, 300, 4)}
    (folder / "p1.pbm").write_bytes(pbm(pages[1]))
    y, x = np.mgrid[0:300, 0:200]
    (folder / "p2.ppm").write_bytes(ppm(np.stack([x, y // 2, 200 - x], -1)))
    (folder / "p3.ppm").write_bytes(ppm(np.where(pages[3], 0, 255)[..., None].repeat(3, 2)))
    (folder / "p4.pbm").write_bytes(pbm(pages[4]))
    for name, text in {"n": "4\n", "dump": DUMP, "size": SIZE, "print-txt": TEXT,
                       "print-outline": ""}.items():
        (folder / f"{name}.out").write_bytes(text.encode())
    src = tmp_path / "book.djvu"
    src.write_bytes(b"AT&TFORM\0\0\0\0DJVM")
    return src, pages


def run(src, out, *more):
    return cli.main(["djvu-import", str(src), "-o", str(out), "--jobs", "1", *more])


def test_pixels_resolution_and_colour_pages(book, tmp_path, capsys):
    src, pages = book
    out = tmp_path / "o.pdf"
    assert run(src, out) == 0
    printed = capsys.readouterr().out
    assert "stored as JPEG: p. 2\n" in printed and "none on p. 4" in printed
    assert "100 dpi on 3 page(s), 200 dpi on 1 page(s)" in printed
    with pymupdf.open(out) as doc:
        assert [(round(p.rect.width, 2), p.rect.height) for p in doc] == [
            (144.36, 216), (144, 216), (144, 216), (144, 216)]
        for n, a in pages.items():
            image = doc[n - 1].get_images()[0]
            assert image[4] == 1 and image[8] == "CCITTFaxDecode"
            assert np.array_equal(pix(doc, image[0])[..., 0] < 128, a), n
        colour = doc[1].get_images()[0]
        assert colour[2:4] == (200, 300) and colour[8] == "DCTDecode"
        got = pix(doc, colour[0]).astype(int)
        assert np.abs(got[50, 100] - [100, 25, 100]).max() < 12
        # and the page shows the image the right way up
        shown = doc[0].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
        assert shown.pixel(150, 200)[0] < 60


def test_text_of_any_script_at_its_place(book, tmp_path):
    src, _ = book
    out = tmp_path / "o.pdf"
    assert run(src, out) == 0
    with pymupdf.open(out) as doc:
        words = {w[4]: w[:4] for w in doc[0].get_text("words")}
        assert set(words) == {"Größe", "λόγος", 'a"b\\cé', "7"}
        x0, y0, x1, y1 = words["λόγος"]                 # box 140-220, 500-530 of 600, 200 dpi
        assert x0 == pytest.approx(140 * .36, abs=.5) and x1 == pytest.approx(220 * .36, abs=.5)
        middle = (600 - 515) * .36
        assert y0 < middle < y1 and y1 - y0 < 1.5 * 30 * .36
        assert doc[1].get_text().split() == ["слово", "漢字"]
        assert doc[2].get_text().split() == ["ok"] and not doc[3].get_text().strip()
        assert doc[0].get_fonts()[0][3] == "GlyphLessFont"
        page = doc[0].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)    # nothing is drawn
    plain = tmp_path / "plain.pdf"
    assert run(src, plain, "--no-text") == 0
    with pymupdf.open(plain) as doc:
        assert not any(p.get_text().strip() for p in doc) and not doc[0].get_fonts()
        assert doc[0].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY).samples == page.samples


def test_pdfium_reads_every_character(book, tmp_path):
    """Edge and Chrome; a lone character is the one that got lost."""
    pytest.importorskip("PySide6.QtPdf")
    from PySide6.QtPdf import QPdfDocument
    src, _ = book
    out = tmp_path / "o.pdf"
    assert run(src, out) == 0
    q = QPdfDocument(None)
    assert q.load(str(out)) == QPdfDocument.Error.None_
    assert q.getAllText(0).text().split() == ["Größe", "λόγος", 'a"b\\cé', "7"]
    q.close()


@pytest.mark.parametrize("rotation, box", [(0, (10, 20, 40, 30)), (1, (570, 10, 580, 40)),
                                           (2, (360, 570, 390, 580)), (3, (20, 360, 30, 390))])
def test_boxes_on_a_turned_page(rotation, box):
    assert djvuimport.turned((10, 20, 40, 30, "w"), rotation, 400, 600) == (*box, "w")


def test_text_without_word_boxes_stays_in_lines():
    pages = djvuimport.read_text(b'(page 0 0 100 90 "one two\\nthree\\012 four")')
    assert pages == [[[(0, 60, 100, 90, "one two")], [(0, 30, 100, 60, "three")],
                      [(0, 0, 100, 30, "four")]]]


def test_refusals_write_nothing(book, tmp_path, capsys, monkeypatch):
    src, _ = book
    out = tmp_path / "o.pdf"
    out.write_bytes(b"mine")
    assert run(src, out) == 1 and "already exists" in capsys.readouterr().err
    assert run(src, src, "--force") == 1 and "different file" in capsys.readouterr().err
    no = tmp_path / "no.djvu"
    no.write_bytes(b"%PDF-1.7")
    assert run(no, out, "--force") == 1 and "not a DjVu" in capsys.readouterr().err
    tools = tmp_path / "tools"
    (tools / "p4.pbm").write_bytes(pbm(ink(199, 300, 4)))              # not the page's size
    assert run(src, out, "--force") == 1 and "p. 4" in capsys.readouterr().err
    (tools / "p4.pbm").unlink()                                        # ddjvu fails
    assert run(src, out, "--force") == 1 and "p. 4: ddjvu failed" in capsys.readouterr().err
    monkeypatch.setenv(djvu.ENV_VAR, str(tmp_path / "nowhere"))
    assert run(src, out, "--force") == 1 and "DjVuLibre is needed" in capsys.readouterr().err
    assert out.read_bytes() == b"mine"


def test_bookmarks_are_named_as_not_copied(book, tmp_path, capsys):
    src, _ = book
    (tmp_path / "tools" / "print-outline.out").write_bytes(
        b'(bookmarks\n ("One" "#1" )\n ("Two" "#3" ("Sub" "#4" ) ) )')
    assert run(src, tmp_path / "o.pdf") == 0
    assert "not copied: the DjVu's 3 bookmark(s)" in capsys.readouterr().out


# ------------------------------------------------------------------ the real DjVuLibre
@pytest.fixture
def real(monkeypatch):
    monkeypatch.delenv(djvu.ENV_VAR, raising=False)
    try:
        folder = Path(djvu.prepare().ddjvu).parent
    except djvu.DjvuError:
        pytest.skip("DjVuLibre is not installed")

    def tool(name, *args):
        exe = djvu._exe(folder, name)
        if not exe:
            pytest.skip(f"DjVuLibre's {name} is not installed")
        subprocess.run([str(exe), *map(str, args)], check=True, capture_output=True)
    return tool


@pytest.mark.parametrize("rotation", [0, 1, 2, 3])
def test_real_djvu(real, tmp_path, rotation):
    """cjb2 stores the black pixels, c44 a picture; ddjvu gives them back, and the word
    lies on its ink however the page is turned."""
    a = np.zeros((900, 601), bool)
    a[60:100, 50:200] = True
    a[300:700:7, 40:560:5] = True
    (tmp_path / "a.pbm").write_bytes(pbm(a))
    Image.new("RGB", (300, 450), (200, 60, 60)).save(tmp_path / "c.ppm")
    real("cjb2", "-dpi", 300, tmp_path / "a.pbm", tmp_path / "a.djvu")
    real("c44", "-dpi", 100, tmp_path / "c.ppm", tmp_path / "c.djvu")
    src, script, text = tmp_path / "b.djvu", tmp_path / "s.txt", tmp_path / "t.txt"
    real("djvm", "-c", src, tmp_path / "a.djvu", tmp_path / "c.djvu")
    text.write_text('(page 0 0 601 900 (line 50 800 200 840 (word 50 800 200 840 "Ελλάς")))',
                    encoding="utf-8")
    script.write_text(f"select 1; set-txt '{text.as_posix()}'; set-rotation {rotation}\nsave\n")
    real("djvused", src, "-f", script)
    out = tmp_path / "o.pdf"
    res = djvuimport.import_djvu(src, out, jobs=1)
    assert res["dpi"] == {300: 1, 100: 1} and res["colour"] == [2] and res["words"] == 1
    with pymupdf.open(out) as doc:
        got = pix(doc, doc[0].get_images()[0][0])[..., 0] < 128
        assert np.array_equal(got, np.rot90(a, rotation))
        (word,) = doc[0].get_text("words")
        assert word[4] == "Ελλάς"
        x0, y0, x1, y1 = (int(v * 300 / 72) for v in word[:4])
        # the ink of the word, and nothing else, is under the middle of its box
        assert got[(y0 + y1) // 2 - 3:(y0 + y1) // 2 + 3, x0 + 4:x1 - 4].all()
        assert np.abs(pix(doc, doc[1].get_images()[0][0]).astype(int)[200, 100]
                      - [200, 60, 60]).max() < 12
