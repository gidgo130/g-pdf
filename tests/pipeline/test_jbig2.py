# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli jbig2: the encoder against the standard and two decoders, and the command on a
drawn book."""

import hashlib

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PIL")
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402

from gpdf import cli  # noqa: E402
from gpdf.pipeline import jbig2  # noqa: E402
from gpdf.pipeline.scanclean.pixels import pix, put_image  # noqa: E402

from . import synth  # noqa: E402


def one_image_pdf(data, h, w):
    doc = pymupdf.open()
    page = doc.new_page(width=w, height=h)
    x = doc.get_new_xref()
    put_image(doc, x, data, w, h, "/JBIG2Decode", cs="/DeviceGray", bpc=1)
    synth.put_image(page, x)
    return doc, x


def images():
    rng = np.random.default_rng(1)
    dark, *_ = synth.typeset(synth.ENGLISH)
    text = synth.to_black(dark)
    stripes = np.zeros((70, 33), bool)
    stripes[::7] = True
    frame = np.zeros((20, 41), bool)
    frame[[0, -1]] = frame[:, [0, -1]] = True
    return {"one white pixel": np.zeros((1, 1), bool), "one black pixel": np.ones((1, 1), bool),
            "blank": np.zeros((50, 31), bool), "all black": np.ones((50, 32), bool),
            "one row": rng.random((1, 77)) < .5, "one column": rng.random((77, 1)) < .5,
            "7 wide": rng.random((9, 7)) < .3, "9 wide": rng.random((9, 9)) < .7,
            "noise": rng.random((300, 203)) < .5, "specks": rng.random((600, 401)) < .003,
            "stripes": stripes, "frame": frame, "checks": np.indices((64, 65)).sum(0) % 2 == 0,
            "past one block": rng.random((jbig2.ROWS + 3, 40)) < .2,
            "equal rows at a block's edge": np.repeat(rng.random((40, 50)) < .4, 40, 0),
            "text": text}


IMAGES = images()


def test_arithmetic_coder_gives_the_sequence_of_the_standard():
    """T.88 annex H.2: 256 decisions in one context and the 30 bytes they become."""
    bits = np.unpackbits(np.frombuffer(bytes.fromhex(
        "00020051000000C00352872AAAAAAAAA82C02000FCD79EF6BF7FED904F46A3BF"), np.uint8)).tolist()
    want = "84C73BFCE1A1430402200000410DBB86F4317FFF88FF37471ADB6ADFFFAC"
    assert jbig2.arithmetic((b, 1) for b in bits).hex().upper() == want
    runs = []                                             # the same decisions, taken in runs
    for b in bits:
        if runs and runs[-1][0] == b:
            runs[-1][1] += 1
        else:
            runs.append([b, 1])
    assert jbig2.arithmetic(runs).hex().upper() == want


@pytest.mark.parametrize("name", IMAGES)
def test_mupdf_reads_back_every_pixel(name):
    ink = IMAGES[name]
    doc, x = one_image_pdf(jbig2.encode(ink), *ink.shape)
    assert np.array_equal(pix(doc, x)[..., 0] < 128, ink)


@pytest.mark.parametrize("name", ["text", "noise", "9 wide", "all black", "checks",
                                  "equal rows at a block's edge"])
def test_pdfium_reads_back_every_pixel(name, tmp_path):
    """A second, unrelated decoder: the one in Chrome and Edge."""
    pytest.importorskip("PySide6.QtPdf")
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QGuiApplication, QImage
    from PySide6.QtPdf import QPdfDocument

    app = QGuiApplication.instance() or QGuiApplication([])
    ink = IMAGES[name]
    h, w = ink.shape
    doc, _ = one_image_pdf(jbig2.encode(ink), h, w)
    doc.save(tmp_path / "one.pdf")
    q = QPdfDocument(None)
    assert q.load(str(tmp_path / "one.pdf")) == QPdfDocument.Error.None_
    im = q.render(0, QSize(w, h)).convertToFormat(QImage.Format.Format_Grayscale8)
    got = np.frombuffer(im.constBits(), np.uint8).reshape(h, im.bytesPerLine())[:, :w]
    assert np.array_equal(got < 128, ink)
    q.close()
    assert app is not None


# ---------------------------------------------------------------- the command
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    """p. 1-2 G4 scans with a text layer, p. 3 a JPEG, p. 4 a tiny image (JBIG2 would be larger),
    p. 5 a G4 image with a /Decode array, p. 6 a picture under a 1-bit mask,
    p. 7 a stencil."""
    path = tmp_path_factory.mktemp("jbig2") / "book.pdf"
    doc = pymupdf.open()
    for lines in (synth.ENGLISH, synth.spanish_lines(2)):
        dark, words, *_ = synth.typeset(lines)
        page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
        synth.put_image(page, synth.g4(doc, synth.to_black(dark)))
        for x0, y0, x1, y1, word in words:
            page.insert_text((x0, y1 - 2.5), word, fontname="tiro", fontsize=11, render_mode=3)
    page = doc.new_page(width=200, height=200)
    ramp = np.repeat(np.linspace(0, 255, 200).astype(np.uint8)[None, :, None], 200, 0)
    synth.put_image(page, synth.jpeg_rgb(doc, np.repeat(ramp, 3, 2)))
    page = doc.new_page(width=200, height=200)
    noise = np.random.default_rng(0).random((8, 8)) < .5
    x = doc.get_new_xref()
    put_image(doc, x, np.packbits(~noise, axis=1).tobytes(), 8, 8, "null", cs="/DeviceGray",
              bpc=1)
    synth.put_image(page, x)
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    x = synth.g4(doc, synth.to_black(synth.typeset(synth.spanish_lines(3))[0]))
    doc.xref_set_key(x, "Decode", "[1 0]")
    synth.put_image(page, x)
    synth.add_masked_spread(doc)
    page = doc.new_page(width=64, height=64)              # p. 7: a stencil, stored uncompressed
    x = doc.get_new_xref()
    doc.update_object(x, "<</Type/XObject/Subtype/Image/Width 64/Height 64/ImageMask true"
                         "/BitsPerComponent 1>>")
    doc.update_stream(x, bytes(range(256)) * 2, compress=False)
    synth.put_image(page, x)
    doc.set_toc([[1, "First", 1], [1, "Second", 2]])
    doc.set_page_labels([{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1}])
    doc.set_metadata({"title": "A drawn book"})
    doc.save(path, garbage=2, deflate=True)
    return path


def test_scans_become_jbig2_and_nothing_else_changes(book, tmp_path, capsys):
    out, before = tmp_path / "out.pdf", sha(book)
    assert cli.main(["jbig2", str(book), "-o", str(out), "--jobs", "2"]) == 0
    assert sha(book) == before and out.stat().st_size < book.stat().st_size
    printed = capsys.readouterr().out
    assert "2 images now JBIG2" in printed and "would get larger): p. 4" in printed
    assert "/Decode array): p. 5" in printed and "a mask): p. 6, 7" in printed
    with pymupdf.open(book) as a, pymupdf.open(out) as b:
        filters = [b.xref_get_key(p.get_images()[0][0], "Filter")[1] for p in b]
        assert filters[:3] == ["/JBIG2Decode", "/JBIG2Decode", "/DCTDecode"]
        assert "/JBIG2Decode" not in filters[3:]
        assert a.get_toc() == b.get_toc() and a.get_page_labels() == b.get_page_labels()
        for pa, pb in zip(a, b):
            assert pa.get_text("words") == pb.get_text("words")
            assert pa.get_pixmap(dpi=150).samples == pb.get_pixmap(dpi=150).samples
            for x, y in zip(pa.get_images(), pb.get_images()):
                assert a.xref_stream(x[0]) == b.xref_stream(y[0]) or np.array_equal(
                    pix(a, x[0]), pix(b, y[0]))


def test_one_wrong_pixel_and_nothing_is_written(book, tmp_path, monkeypatch, capsys):
    out = tmp_path / "out.pdf"
    out.write_bytes(b"the earlier good file")
    real = jbig2.encode

    def wrong(ink):
        ink = ink.copy()
        ink[0, 0] ^= True
        return real(ink)

    monkeypatch.setattr(jbig2, "encode", wrong)
    assert cli.main(["jbig2", str(book), "-o", str(out), "--jobs", "1", "--force"]) == 1
    assert "differs on p. 1, 2" in capsys.readouterr().err
    assert out.read_bytes() == b"the earlier good file" and len(list(tmp_path.iterdir())) == 1


def test_a_second_run_finds_nothing_to_do(book, tmp_path, capsys):
    first, second = tmp_path / "1.pdf", tmp_path / "2.pdf"
    assert cli.main(["jbig2", str(book), "-o", str(first), "--jobs", "1"]) == 0
    assert cli.main(["jbig2", str(first), "-o", str(second), "--jobs", "1"]) == 2
    assert not second.exists() and "already JBIG2): p. 1, 2" in capsys.readouterr().out


def test_refusals(book, tmp_path, capsys):
    before = sha(book)
    assert cli.main(["jbig2", str(book), "-o", str(book), "--force"]) == 1
    assert "different file" in capsys.readouterr().err and sha(book) == before
    old = tmp_path / "old.pdf"
    old.write_bytes(b"keep me")
    assert cli.main(["jbig2", str(book), "-o", str(old)]) == 1
    assert "--force" in capsys.readouterr().err and old.read_bytes() == b"keep me"
    assert cli.main(["jbig2", str(tmp_path / "none.pdf"), "-o", str(tmp_path / "x.pdf")]) == 1
    assert "no such file" in capsys.readouterr().err
