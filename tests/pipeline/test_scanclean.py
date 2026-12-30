# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli scan-clean on drawn scans: what is cleaned, what must stay, the checks and
the refusals. No real book pages here."""

import hashlib
import json

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PIL")
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402

from gpdf import cli  # noqa: E402
from gpdf.pipeline import images, ocr  # noqa: E402
from gpdf.pipeline.scanclean import clean  # noqa: E402
from gpdf.pipeline.scanclean.pixels import pix, skew  # noqa: E402

from . import synth  # noqa: E402

W_PX, H_PX = 1500, 2100                         # the 5 x 7 in page at 300 dpi


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def dark_edge(ink, depth=28, seed=0):
    out = ink.copy()
    d = depth + np.random.default_rng(seed).integers(-8, 9, ink.shape[0])
    out |= np.arange(ink.shape[1])[None, :] < d[:, None]
    return out


def text_layer(page, words):
    """Invisible words where the print is (as an OCR layer has them)."""
    for x0, y0, x1, y1, word in words:
        page.insert_text((x0, y1 - 2.5), word, fontname="tiro", fontsize=11, render_mode=3)


def one_bit_page(doc, lines=synth.ENGLISH, tilt=0.0, edge=False, layer=True):
    dark, words, *_ = synth.typeset(lines)
    if tilt:
        dark, _ = synth.rotate(dark, tilt)
    ink = synth.to_black(dark)
    if edge:
        ink = dark_edge(ink)
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    synth.put_image(page, synth.g4(doc, ink))
    if layer:
        text_layer(page, words)
    return page, ink


def page_ink(doc, i):
    return pix(doc, doc[i].get_images()[0][0])[..., 0] < 128


def shown_skew(page):
    p = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    g = np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, :p.width]
    return skew(g < 128)


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    """Three 1-bit pages: tilted with a dark edge, clean and straight, dark edge only."""
    path = tmp_path_factory.mktemp("clean") / "book.pdf"
    doc = pymupdf.open()
    page, _ = one_bit_page(doc, tilt=1.0, edge=True)
    doc.xref_set_key(page.xref, "Annots", "[]")            # an empty list is not a link
    one_bit_page(doc, lines=synth.spanish_lines(2))
    one_bit_page(doc, lines=synth.spanish_lines(3), edge=True)
    doc.set_toc([[1, "First", 1], [1, "Second", 2], [2, "Second, part", 3]])
    doc.set_page_labels([{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
                         {"startpage": 1, "prefix": "", "style": "D", "firstpagenum": 1}])
    doc.set_metadata({"title": "A drawn book", "author": "Nobody"})
    doc.save(path, garbage=3, deflate=True)
    return path


@pytest.fixture(scope="module")
def cleaned(book, tmp_path_factory):
    out = tmp_path_factory.mktemp("cleaned") / "out.pdf"
    before = sha(book)
    code = cli.main(["scan-clean", str(book), "-o", str(out), "--samples", str(out.parent / "s")])
    assert sha(book) == before                             # the source is never written
    return out, code, json.loads(out.with_name("out.scan-clean.json").read_text("utf-8"))


def test_pages_bookmarks_labels_metadata_and_text_are_kept(book, cleaned):
    out, code, report = cleaned
    assert code == 0, report["summary"]
    with pymupdf.open(book) as a, pymupdf.open(out) as b:
        assert len(b) == 3 and b.get_toc() == a.get_toc()
        assert b.get_page_labels() == a.get_page_labels()
        assert b.metadata["title"] == "A drawn book" and b.metadata["author"] == "Nobody"
        for pa, pb in zip(a, b):
            assert [w[4] for w in pa.get_text("words")] == [w[4] for w in pb.get_text("words")]
            assert pa.rect == pb.rect
    s = report["summary"]
    assert s["kinds"] == {"1bit": 3} and s["words_lost_ink"] == [] and s["words_checked"] > 100
    assert s["word_misfit_pt"] < 0.05 and s["removed_marks"] == []


def test_dark_edge_removed_print_identical_nothing_resampled(book, cleaned):
    out = cleaned[0]
    with pymupdf.open(book) as a, pymupdf.open(out) as b:
        for i in (0, 2):
            before, after = page_ink(a, i), page_ink(b, i)
            assert after.shape == before.shape == (H_PX, W_PX)
            assert before[:, :15].all() and not after[:, :60].any()
            assert np.array_equal(after[:, 60:], before[:, 60:])
            assert ocr.source_dpi(b[i]) == 300
        raw = [d.xref_stream_raw(d[1].get_images()[0][0]) for d in (a, b)]
        assert raw[0] == raw[1]                            # the clean page's image is untouched


def test_tilted_page_is_turned_with_its_text(book, cleaned):
    out, _, report = cleaned
    rows = report["pages"]
    assert abs(abs(rows[0]["turned"]) - 1.0) < 0.1 and rows[1]["turned"] == 0 == rows[2]["turned"]
    assert report["summary"]["turned"] == [1]
    with pymupdf.open(book) as a, pymupdf.open(out) as b:
        assert abs(shown_skew(a[0])[0]) > 0.8 and abs(shown_skew(b[0])[0]) < 0.15
        wa, wb = a[0].get_text("words"), b[0].get_text("words")
        moved = max(abs(u[0] - v[0]) + abs(u[1] - v[1]) for u, v in zip(wa, wb))
        assert 1 < moved < 12                              # the words turned with the picture
        assert a[1].get_text("words") == b[1].get_text("words")


def test_samples_and_report(cleaned):
    out, _, report = cleaned
    files = report["samples"]["files"]
    assert files and all((out.parent / "s" / f).stat().st_size > 1000 for f in files)
    assert report["samples"]["pages"] == [1, 3]            # most ink removed; page 1 turned
    assert report["size_after"] > 0 and report["options"]["edge_lines"] is False
    assert [r["dpi"] for r in report["pages"]] == [300, 300, 300]


def test_word_of_the_text_layer_on_the_dark_edge_is_listed(tmp_path, capsys):
    doc = pymupdf.open()
    page, _ = one_bit_page(doc, edge=True)
    page.insert_text((0.5, 300), "Illlll", fontname="tiro", fontsize=11, render_mode=3)
    src, out = tmp_path / "junk.pdf", tmp_path / "junk-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 2
    report = json.loads(out.with_name("junk-clean.scan-clean.json").read_text("utf-8"))
    lost = report["summary"]["words_lost_ink"]
    assert [w["word"] for w in lost] == ["Illlll"] and lost[0]["page"] == 1
    assert lost[0]["lost"] > 0.9 and lost[0]["at"][0] < 0.05
    assert out.exists() and "lost ink" in capsys.readouterr().out


def test_check_only_writes_no_pdf(book, tmp_path):
    rep = tmp_path / "r.json"
    assert cli.main(["scan-clean", str(book), "--report", str(rep), "--samples",
                     str(tmp_path / "s"), "--sample-pages", "1"]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r.json", "s"]
    assert [p.name for p in (tmp_path / "s").iterdir()] == ["p0001.png"]
    assert json.loads(rep.read_text("utf-8"))["output"] is None


def test_pages_option_cleans_only_those_pages(book, tmp_path):
    out = tmp_path / "o.pdf"
    assert cli.main(["scan-clean", str(book), "-o", str(out), "--pages", "1", "--no-deskew"]) == 0
    with pymupdf.open(book) as a, pymupdf.open(out) as b:
        assert not page_ink(b, 0)[:, :60].any()
        assert np.array_equal(page_ink(b, 2), page_ink(a, 2)) and page_ink(b, 2)[:, :15].all()
        assert a[0].get_text("words") == b[0].get_text("words")        # not turned


def test_refusals(book, tmp_path, capsys):
    out = tmp_path / "o.pdf"
    out.write_bytes(b"keep me")
    assert cli.main(["scan-clean", str(book), "-o", str(book)]) == 1
    assert "different file" in capsys.readouterr().err
    assert cli.main(["scan-clean", str(book), "-o", str(out)]) == 1
    assert "--force" in capsys.readouterr().err and out.read_bytes() == b"keep me"
    assert cli.main(["scan-clean", str(tmp_path / "none.pdf"), "-o", str(out), "--force"]) == 1
    assert cli.main(["scan-clean", str(book), "--holes", "three"]) == 1
    assert "--holes" in capsys.readouterr().err
    profile = tmp_path / "p.json"
    profile.write_text('{"edge_line": true}', "utf-8")
    assert cli.main(["scan-clean", str(book), "--profile", str(profile)]) == 1
    assert "unknown keys" in capsys.readouterr().err
    assert cli.main(["scan-clean", str(book), "--pages", "9"]) == 1


def test_profile_sets_options_and_the_command_line_wins(book, tmp_path):
    profile = tmp_path / "p.json"
    profile.write_text(json.dumps({"edge_lines": True, "min_turn": 2.0, "deskew": True,
                                   "top_marks": {"odd": [1.0, 1.5], "even": [3.0, 3.5]}}), "utf-8")
    rep = tmp_path / "r.json"
    assert cli.main(["scan-clean", str(book), "--profile", str(profile), "--report", str(rep),
                     "--min-turn", "0.5"]) == 0
    report = json.loads(rep.read_text("utf-8"))
    assert report["options"]["edge_lines"] is True and report["options"]["min_turn"] == 0.5
    assert report["options"]["top_marks"]["odd"] == [1.0, 1.5]
    assert abs(abs(report["pages"][0]["turned"]) - 1.0) < 0.1          # 1.0 is over 0.5


def test_failed_check_writes_nothing(book, tmp_path, monkeypatch, capsys):
    """A cleaning step that loses text: the check stops the write."""
    real = clean.clean_page

    def lose_text(doc, page, opts):
        row = real(doc, page, opts)
        if page.number == 1:
            page.add_redact_annot(page.rect)
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        return row

    monkeypatch.setattr(clean, "clean_page", lose_text)
    out = tmp_path / "o.pdf"
    assert cli.main(["scan-clean", str(book), "-o", str(out)]) == 1
    assert "the text differs on p. 2" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- the turn
def turned(xs, ys, w, h, angle, sx, sy):
    a = np.radians(angle)
    cx, cy = w / 2, h / 2
    return (cx + (xs - cx) * np.cos(a) - (ys - cy) * np.sin(a) + sx,
            cy + (xs - cx) * np.sin(a) + (ys - cy) * np.cos(a) + sy)


def test_fit_turn_keeps_all_ink_on_the_page():
    ink = np.zeros((400, 300), np.float32)
    ink[40:360, 2:260] = 1                                 # print 2 px from the left edge
    angle, sx, sy = clean.fit_turn(ink, 2.0)
    assert angle == 2.0 and sx > 0
    ys, xs = np.nonzero(ink)
    x, y = turned(xs, ys, 300, 400, angle, sx, sy)
    assert x.min() >= -1e-6 and x.max() <= 299 + 1e-6 and y.min() >= -1e-6 and y.max() <= 399 + 1e-6
    wide = np.zeros((400, 300), np.float32)
    wide[40:360, 1:299] = 1                                # too wide to fit turned: a smaller turn
    angle, sx, sy = clean.fit_turn(wide, 2.0)
    ys, xs = np.nonzero(wide)
    x, _ = turned(xs, ys, 300, 400, angle, sx, sy)
    assert 0 <= angle < 2.0 and x.min() >= -1e-6 and x.max() <= 299 + 1e-6
    full = np.ones((400, 300), np.float32)                 # ink at every edge: no turn is clean
    assert clean.fit_turn(full, 2.0) == (0.0, 0.0, 0.0)


def test_net_turn_never_leaves_a_page_more_crooked():
    assert clean.net_turn(1.2, 0.0, 1.2, 0.25) == 1.2          # the plain case: the whole skew
    assert clean.net_turn(0.0, 1.5, 0.0, 0.25) == -1.5         # straight print, placed crooked
    assert clean.net_turn(1.5, 1.5, 1.5, 0.25) == 0.0          # skew and placing cancel: shown straight
    # the print can only take a quarter of its 2 degrees: 1.5 would be left where 1.0 stands now
    assert clean.net_turn(2.0, 1.0, 0.5, 0.25) == 0.0
    assert clean.net_turn(2.0, 0.0, 1.0, 0.25) == 1.0          # half the turn is still an improvement
    assert clean.net_turn(0.8, 0.0, 0.2, 0.25) == 0.0          # what is left to turn is too small
    assert clean.net_turn(2.0, 0.0, 0.0, 0.25) == 0.0


def test_specks_do_not_get_a_tightly_stored_page_rewritten(tmp_path, monkeypatch):
    doc = pymupdf.open()
    dark, *_ = synth.typeset(synth.ENGLISH)
    ink = synth.to_black(dark)
    ink[30:33, 700:703] = True                             # one speck in the top margin
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    synth.put_image(page, synth.g4(doc, ink))
    src, out = tmp_path / "s.pdf", tmp_path / "s-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    with pymupdf.open(out) as b:
        assert not page_ink(b, 0)[30:33, 700:703].any()    # G4 in, G4 out: the speck goes
    # the same page stored more tightly than G4 would store it (as JBIG2 does)
    monkeypatch.setattr(clean, "g4_bytes", lambda white: (b"x" * 10**6, "<</K -1>>"))
    out2 = tmp_path / "s-kept.pdf"
    assert cli.main(["scan-clean", str(src), "-o", str(out2)]) == 0
    report = json.loads(out2.with_name("s-kept.scan-clean.json").read_text("utf-8"))
    assert "only specks" in report["pages"][0]["not_rewritten"]
    assert report["summary"]["not_rewritten"] == [1] and report["summary"]["changed"] == []
    with pymupdf.open(src) as a, pymupdf.open(out2) as b:
        assert a.xref_stream_raw(a[0].get_images()[0][0]) == b.xref_stream_raw(b[0].get_images()[0][0])


def test_cropped_rotated_page_turns_about_its_image(tmp_path):
    dark, *_ = synth.typeset(synth.ENGLISH)
    tilted, _ = synth.rotate(dark, -1.2)
    doc = pymupdf.open()
    page = synth.rotated_page(doc, synth.OCR_W, synth.OCR_H, 90)
    synth.place(page, synth.g4(doc, np.rot90(synth.to_black(tilted), 1)),     # stored sideways
                pymupdf.Matrix(synth.OCR_W, 0, 0, synth.OCR_H, 0, 0), k=1)
    src, out = tmp_path / "r.pdf", tmp_path / "r-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    with pymupdf.open(src) as a, pymupdf.open(out) as b:
        assert abs(shown_skew(a[0])[0]) > 1.0 and abs(shown_skew(b[0])[0]) < 0.15

        def centre(ink):                                   # of the ink, in points
            ys, xs = np.nonzero(ink)
            return xs.mean() * synth.OCR_PT, ys.mean() * synth.OCR_PT

        p = b[0].get_pixmap(dpi=synth.OCR_DPI, colorspace=pymupdf.csGRAY)
        shown = np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, :p.width] < 128
        (xs, ys), (xb, yb) = centre(synth.to_black(dark)), centre(shown)
        assert abs(xs - xb) < 0.6 and abs(ys - yb) < 0.6   # where the straight page has it


def test_image_placed_at_an_angle_counts_towards_the_turn(tmp_path):
    """A scan can be placed on its page at a small angle (a spread cut in two and
    straightened that way). What the reader sees is the skew of the stored print less
    that angle; a turn by the stored skew alone leaves the page crooked."""
    dark, *_ = synth.typeset(synth.ENGLISH)
    doc = pymupdf.open()
    crooked = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)     # straight print, placed
    synth.place(crooked, synth.g4(doc, synth.to_black(dark)),         # 1.5 degrees off
                pymupdf.Matrix(synth.OCR_W, 0, 0, synth.OCR_H, 0, 0) * pymupdf.Matrix(1.5))
    synth.add_ocr_residual(doc, synth.ENGLISH, skew=1.5)              # tilted print, placed straight
    src, out = tmp_path / "a.pdf", tmp_path / "a-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    rows = json.loads(out.with_name("a-clean.scan-clean.json").read_text("utf-8"))["pages"]
    assert [r["kind"] for r in rows] == ["1bit", "1bit"]
    assert abs(abs(rows[0]["placed_at"]) - 1.5) < 0.01 and abs(rows[0]["skew"]) < 0.1
    assert abs(abs(rows[0]["turned"]) - 1.5) < 0.1
    assert abs(abs(rows[1]["skew"]) - 1.5) < 0.1 and rows[1]["turned"] == 0   # already shown straight
    with pymupdf.open(src) as a, pymupdf.open(out) as b:
        assert abs(shown_skew(a[0])[0]) > 1.3 and abs(shown_skew(b[0])[0]) < 0.15
        assert abs(shown_skew(a[1])[0]) < 0.15 and abs(shown_skew(b[1])[0]) < 0.15


def placed_book(path):
    """Two pages placed 0.7 and 1.5 degrees off: the first with its print tilted the other
    way by 1.0 (shown about 0.3 off), the second with straight print (shown 1.5 off)."""
    dark, *_ = synth.typeset(synth.ENGLISH)
    doc = pymupdf.open()
    for tilt, off in ((-1.0, 0.7), (0.0, 1.5)):
        page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
        ink = synth.to_black(synth.rotate(dark, tilt)[0] if tilt else dark)
        synth.place(page, synth.g4(doc, ink),
                    pymupdf.Matrix(synth.OCR_W, 0, 0, synth.OCR_H, 0, 0) * pymupdf.Matrix(off))
    doc.save(path)


def test_every_cleaned_page_is_measured_as_shown(tmp_path, capsys):
    src, out = tmp_path / "a.pdf", tmp_path / "a-clean.pdf"
    placed_book(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    report = json.loads(out.with_name("a-clean.scan-clean.json").read_text("utf-8"))
    assert report["summary"]["more_crooked"] == [] and report["summary"]["still_crooked"] == []
    assert all(abs(r["shown_skew"]) < 0.15 and r["shown_conf"] > 3 for r in report["pages"])
    assert "crooked" not in capsys.readouterr().out
    assert cli.main(["scan-clean", str(src), "-o", str(out), "--force", "--no-deskew"]) == 0
    report = json.loads(out.with_name("a-clean.scan-clean.json").read_text("utf-8"))
    assert report["summary"]["more_crooked"] == [] and report["summary"]["still_crooked"] == []
    assert report["summary"]["left_crooked"] == []
    assert "shown_skew" not in report["pages"][0]                    # nothing was turned


def test_a_turn_that_leaves_a_page_more_crooked_is_listed(tmp_path, monkeypatch, capsys):
    """The turn is taken from the stored print; what counts is the page as shown. With the
    placing angle left out of the turn, the first page ends further off than it was and the
    second stays as crooked as it is: the rendering of the written file shows both."""
    real = clean._turns

    def blind(page, info):
        found = real(page, info)
        return found and (found[0], 0.0)

    monkeypatch.setattr(clean, "_turns", blind)
    src, out = tmp_path / "a.pdf", tmp_path / "a-clean.pdf"
    placed_book(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 2
    summary = json.loads(out.with_name("a-clean.scan-clean.json").read_text("utf-8"))["summary"]
    (more,), (still,) = summary["more_crooked"], summary["still_crooked"]
    assert summary["left_crooked"] == [still]                       # well over the smallest turn
    assert more["page"] == 1 and abs(abs(more["before"]) - 0.3) < 0.1 and abs(abs(more["after"]) - 0.7) < 0.1
    assert still["page"] == 2 and abs(abs(still["skew"]) - 1.5) < 0.1
    with pymupdf.open(out) as b:
        assert abs(abs(shown_skew(b[0])[0]) - 0.7) < 0.1             # what the list says is so
    text = capsys.readouterr().out
    assert "more crooked" in text and "p. 1 (" in text and "still over 0.25" in text
    assert "off by 0.4 degrees or more: p. 2" in text


def test_a_page_left_just_over_the_smallest_turn_is_listed_only(tmp_path, monkeypatch):
    """The two measures (stored picture, rendered page) differ by a tenth or two of a degree,
    so a page a little over --min-turn as shown is listed without exit code 2; one that is
    0.15 degrees or more over it was missed, and gives exit code 2."""
    real = clean._turns
    monkeypatch.setattr(clean, "_turns", lambda page, info: (lambda f: f and (f[0], 0.0))(real(page, info)))
    dark, *_ = synth.typeset(synth.ENGLISH)
    for off, code, left in ((0.33, 0, 0), (0.6, 2, 1)):
        doc = pymupdf.open()
        page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
        synth.place(page, synth.g4(doc, synth.to_black(dark)),
                    pymupdf.Matrix(synth.OCR_W, 0, 0, synth.OCR_H, 0, 0) * pymupdf.Matrix(off))
        src, out = tmp_path / f"{code}.pdf", tmp_path / f"{code}-clean.pdf"
        doc.save(src)
        assert cli.main(["scan-clean", str(src), "-o", str(out)]) == code
        summary = json.loads(out.with_name(f"{code}-clean.scan-clean.json").read_text("utf-8"))["summary"]
        assert summary["more_crooked"] == [] and len(summary["still_crooked"]) == 1
        assert len(summary["left_crooked"]) == left


def test_page_with_a_link_is_cleaned_but_not_turned(tmp_path):
    doc = pymupdf.open()
    page, _ = one_bit_page(doc, tilt=1.0, edge=True)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(40, 40, 120, 60),
                      "uri": "https://example.org/"})
    src, out = tmp_path / "l.pdf", tmp_path / "l-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    report = json.loads(out.with_name("l-clean.scan-clean.json").read_text("utf-8"))
    assert report["pages"][0]["turned"] == 0 and "links" in report["pages"][0]["not_turned"]
    with pymupdf.open(out) as b:
        assert not page_ink(b, 0)[:, :60].any() and len(b[0].get_links()) == 1


def test_pages_that_are_not_plain_scans_are_left(tmp_path):
    doc = pymupdf.open()
    born = doc.new_page(width=360, height=504)
    born.insert_text((40, 60), "Born-digital text, no image", fontsize=11)
    small = doc.new_page(width=360, height=504)
    synth.put_image(small, synth.grey8(doc, np.full((80, 80), 60, np.uint8)),
                    pymupdf.Rect(40, 40, 120, 120))
    synth.add_masked_spread(doc)                            # a stencil mask over a black box
    dark, *_ = synth.typeset(synth.ENGLISH)
    angled = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    synth.place(angled, synth.g4(doc, synth.to_black(dark)),
                pymupdf.Matrix(synth.OCR_W, 0, 0, synth.OCR_H, 0, 0) * pymupdf.Matrix(5.0))
    src, out = tmp_path / "o.pdf", tmp_path / "o-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    report = json.loads(out.with_name("o-clean.scan-clean.json").read_text("utf-8"))
    assert [r["kind"] for r in report["pages"]] == ["other"] * 4
    why = [r["why"] for r in report["summary"]["left_as_is"]]
    assert why[0] == "no image" and "cover the page" in why[1] and "angle" in why[3]
    with pymupdf.open(src) as a, pymupdf.open(out) as b:
        for pa, pb in zip(a, b):
            for (xa, *_), (xb, *_) in zip(pa.get_images(), pb.get_images()):
                assert a.xref_stream_raw(xa) == b.xref_stream_raw(xb)


# ---------------------------------------------------------------- 8-bit pages
LETTER = (1275, 1650)                            # 8.5 x 11 in at 150 dpi
RINGS = [round(1650 * v / 11) for v in (1.25, 5.5, 9.75)]


def letter_scan(shadow=False):
    """(RGB array, words): a 150 dpi page on white paper with a dark strip at the left
    scan edge, three ring-binder holes, a light tint that runs to the right edge and a
    bold word near the left edge away from the holes."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_textbox(pymupdf.Rect(80, 72, 500, 720), "\n".join(synth.ENGLISH * 3),
                        fontname="tiro", fontsize=11)
    page.insert_text((40, 300), "Bold", fontname="hebo", fontsize=20)
    words = [w[:5] for w in page.get_text("words")]
    p = page.get_pixmap(dpi=150, colorspace=pymupdf.csRGB)
    a = np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, :p.width * 3]
    a = a.reshape(p.height, p.width, 3).copy()
    a[400:700, 1100:] = np.minimum(a[400:700, 1100:], 225)          # a printed tint
    yy, xx = np.mgrid[0:LETTER[1], 0:LETTER[0]]
    for y in RINGS:
        a[np.hypot(yy - y, xx - 55) <= 23] = 70                     # holes, 0.31 in across
    if shadow:
        fade = np.clip(170 + 85 * np.arange(60) / 60, 0, 255).astype(np.uint8)
        a[:, :60] = np.minimum(a[:, :60], fade[None, :, None])      # a gutter shadow
    a[:, :9] = 50                                                   # the scan's edge strip
    return a, words


def jpeg_book(tmp_path, shadow=False, quality=60):
    a, words = letter_scan(shadow)
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    synth.put_image(page, synth.jpeg_rgb(doc, a, quality=quality))
    for x0, y0, x1, y1, word in words:
        page.insert_text((x0, y1 - 2.5), word, fontname="tiro", fontsize=11, render_mode=3)
    src = tmp_path / "letter.pdf"
    doc.save(src)
    return src, a


def stored(path):
    with pymupdf.open(path) as doc:
        x = doc[0].get_images()[0][0]
        return pix(doc, x), doc.xref_get_key(x, "Filter")[1], len(doc.xref_stream_raw(x))


def holes_dark(a):
    return [bool((a[y - 10:y + 10, 45:65] < 120).all()) for y in RINGS]


def test_jpeg_page_default_takes_only_the_scan_edge(tmp_path):
    src, drawn = jpeg_book(tmp_path)
    out = tmp_path / "c.pdf"
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    before, _, size_before = stored(src)
    after, filt, size_after = stored(out)
    assert filt == "/DCTDecode" and after.shape == before.shape
    assert before[:, :8].mean() < 80 and after[:, :8].mean() > 245      # the edge strip went
    assert holes_dark(after) == [True, True, True]                      # holes: not asked for
    assert abs(float(after[420:680, 1150:1260].mean()) - 225) < 4       # the tint stays
    assert np.abs(after[:, 200:1000].astype(int) - before[:, 200:1000]).mean() < 1.5
    assert 0.8 < size_after / size_before < 1.2                         # its own JPEG tables
    report = json.loads(out.with_name("c.scan-clean.json").read_text("utf-8"))
    row = report["pages"][0]
    assert row["kind"] == "colour" and row["dpi"] == 150 and row["holes"] == []
    assert row["untouched_mean_err"] < 1.5 and report["summary"]["words_lost_ink"] == []


def test_holes_go_when_asked_and_the_bold_word_stays(tmp_path):
    src, _ = jpeg_book(tmp_path)
    out = tmp_path / "c.pdf"
    assert cli.main(["scan-clean", str(src), "-o", str(out), "--holes", "3ring"]) == 0
    before, after = stored(src)[0], stored(out)[0]
    assert holes_dark(before) == [True, True, True] and holes_dark(after) == [False] * 3
    word = (slice(590, 640), slice(70, 200))                            # 'Bold', 0.5 in from the edge
    assert (after[word].min(2) < 120).sum() > 0.95 * (before[word].min(2) < 120).sum()
    report = json.loads(out.with_name("c.scan-clean.json").read_text("utf-8"))
    assert len(report["pages"][0]["holes"]) == 3


def test_gutter_shadow_goes_only_on_the_binding_side(tmp_path):
    src, _ = jpeg_book(tmp_path, shadow=True)
    plain, bound = tmp_path / "plain.pdf", tmp_path / "bound.pdf"
    assert cli.main(["scan-clean", str(src), "-o", str(plain)]) == 0
    assert cli.main(["scan-clean", str(src), "-o", str(bound), "--binding", "left"]) == 0
    a, b = stored(plain)[0], stored(bound)[0]
    strip = (slice(900, 1100), slice(12, 40))                           # no hole, no word here
    assert a[strip].mean() < 235 and b[strip].mean() > 250


def gutter_scan(side):
    """(grey array, the same page without its shadow): lines that run to 0.2 in from the
    fold at ``side``, into a shadow 0.7 in deep that starts as dark as mid grey."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for k in range(48):
        page.insert_text((14, 60 + 14 * k), "The quick brown fox jumps over the lazy dog, "
                         "and the dog sleeps on", fontname="tiro", fontsize=11)
    p = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    flat = np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, :p.width]
    shade = np.ones(p.width)
    shade[:105] = .5 + .5 * np.arange(105) / 105
    grey = (flat * shade).astype(np.uint8)
    turned = {"left": 0, "right": 2}[side]              # half a turn puts the fold at the right
    return np.rot90(grey, turned).copy(), np.rot90(flat, turned).copy()


@pytest.mark.parametrize("side", ["left", "right"])
def test_keep_print_saves_the_line_ends_in_the_gutter_shadow(tmp_path, side):
    grey, flat = gutter_scan(side)
    doc = pymupdf.open()
    synth.put_image(doc.new_page(width=612, height=792), synth.grey8(doc, grey))
    src = tmp_path / "g.pdf"
    doc.save(src)
    fold = np.s_[:, :105] if side == "left" else np.s_[:, -105:]
    beyond = np.s_[200:1500, 155:1100] if side == "left" else np.s_[200:1500, 175:-155]
    print_ = flat[fold] < 100

    def cleaned(*more):
        out = tmp_path / "o.pdf"
        assert cli.main(["scan-clean", str(src), "-o", str(out), "--binding", side,
                         "--no-deskew", "--force", *more]) == 0
        return stored(out)[0][..., 0]

    wiped, kept = cleaned(), cleaned("--keep-print")
    assert (wiped[fold][print_] < 130).mean() < .7      # what the option is for
    assert (kept[fold][print_] < 130).mean() > .98
    assert np.percentile(kept[fold][flat[fold] == 255], 1) > 235        # and the shade is gone
    assert np.array_equal(kept[beyond], grey[beyond])


def test_keep_print_does_not_change_other_sides_or_coloured_marks(tmp_path):
    a, _ = letter_scan(shadow=True)
    a[900:960, 20:50] = (200, 40, 40)
    from gpdf.pipeline.scanclean import colour
    old = colour.clean_edges(a, 0, 1.0, "left")[0]
    new = colour.clean_edges(a, 0, 1.0, "left", keep_print=True)[0]
    assert np.array_equal(old[:, 150:], new[:, 150:])
    assert np.array_equal(new[905:955, 25:45], a[905:955, 25:45])


def test_odd_and_even_pages_with_their_own_binding_side(tmp_path):
    """A book split into single pages: the fold is at the left on odd pages and at the
    right on even ones, so it takes two runs."""
    doc, folds = pymupdf.open(), []
    for side in ("left", "right", "left", "right"):
        grey, flat = gutter_scan(side)
        synth.put_image(doc.new_page(width=612, height=792), synth.grey8(doc, grey))
        folds.append((np.s_[:, :105] if side == "left" else np.s_[:, -105:], flat))
    src, half, out = tmp_path / "g.pdf", tmp_path / "half.pdf", tmp_path / "o.pdf"
    doc.save(src)
    for a, b, pages, side in ((src, half, "odd", "left"), (half, out, "even", "right")):
        assert cli.main(["scan-clean", str(a), "-o", str(b), "--pages", pages, "--binding",
                         side, "--keep-print", "--no-deskew"]) == 0
    with pymupdf.open(src) as a, pymupdf.open(half) as b, pymupdf.open(out) as c:
        first, mid, last = ([pix(d, p.get_images()[0][0])[..., 0] for p in d]
                            for d in (a, b, c))
    assert [np.array_equal(x, y) for x, y in zip(first, mid)] == [False, True, False, True]
    for got, (fold, flat) in zip(last, folds):
        assert (got[fold][flat[fold] < 100] < 130).mean() > .98
        assert np.percentile(got[fold][flat[fold] == 255], 1) > 235


def test_keep_print_needs_a_binding_side(tmp_path, capsys):
    src, _ = jpeg_book(tmp_path)
    assert cli.main(["scan-clean", str(src), "-o", str(tmp_path / "o.pdf"),
                     "--keep-print"]) == 1
    assert "--binding" in capsys.readouterr().err and not (tmp_path / "o.pdf").exists()


def test_jpeg_lossless_keeps_untouched_pixels_exactly(tmp_path):
    src, _ = jpeg_book(tmp_path)
    out = tmp_path / "c.pdf"
    assert cli.main(["scan-clean", str(src), "-o", str(out), "--jpeg", "lossless"]) == 0
    before = stored(src)[0]
    after, filt, _ = stored(out)
    assert filt == "/FlateDecode" and np.array_equal(after[:, 200:1000], before[:, 200:1000])
    assert after[:, :8].mean() > 245


def test_grey_flate_page_is_cleaned_losslessly(tmp_path):
    a, _ = letter_scan()
    grey = a[..., 0].copy()
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    synth.put_image(page, synth.grey8(doc, grey))
    src, out = tmp_path / "g.pdf", tmp_path / "g-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    after, filt, _ = stored(out)
    assert after.shape == (1650, 1275, 1) and filt == "/FlateDecode"
    assert after[:, :8].mean() > 245 and np.array_equal(after[:, 200:1000, 0], grey[:, 200:1000])


def test_cover_is_left(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    cover = np.zeros((1650, 1275, 3), np.uint8)
    cover[..., 0], cover[..., 2] = 180, 40                              # a coloured cover
    cover[:, :9] = 50
    synth.put_image(page, synth.jpeg_rgb(doc, cover))
    src, out = tmp_path / "v.pdf", tmp_path / "v-clean.pdf"
    doc.save(src)
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    with pymupdf.open(src) as a, pymupdf.open(out) as b:
        assert a.xref_stream_raw(a[0].get_images()[0][0]) == b.xref_stream_raw(b[0].get_images()[0][0])
    report = json.loads(out.with_name("v-clean.scan-clean.json").read_text("utf-8"))
    assert report["summary"]["left_as_is"] == [{"page": 1, "why": "cover"}]


# ---------------------------------------------------------------- layered pages
def layered_book(tmp_path):
    """One page: a 100 dpi grey-paper background with show-through, under black drawn
    through a 300 dpi 1-bit mask that holds the print and a dark edge."""
    dark, words, *_ = synth.typeset(synth.ENGLISH)
    mask = dark_edge(synth.to_black(dark))                 # True = print (opaque)
    rng = np.random.default_rng(5)
    bg = np.clip(212 + rng.normal(0, 3, (700, 500)), 0, 255)
    bg[300:330, 100:400] -= 12                             # show-through: a faint bar
    bg[:, :12] = 90                                        # the edge, in the background too
    bg = np.repeat(bg.astype(np.uint8)[..., None], 3, 2)
    doc = pymupdf.open()
    page = doc.new_page(width=synth.OCR_W, height=synth.OCR_H)
    synth.put_image(page, images.image_xobject(doc, 500, 700, 3, 8, bg.tobytes()))
    fg = images.image_xobject(doc, W_PX, H_PX, 3, 8, bytes(W_PX * H_PX * 3))
    m = images.image_xobject(doc, W_PX, H_PX, 1, 1, np.packbits(mask, axis=1).tobytes())
    doc.xref_set_key(fg, "SMask", f"{m} 0 R")
    synth.put_image(page, fg)
    text_layer(page, words)
    src = tmp_path / "layered.pdf"
    doc.save(src)
    return src, mask, bg


def layers(path):
    with pymupdf.open(path) as doc:
        (b, *_), (f, m, *_) = sorted(doc[0].get_images(), key=lambda im: bool(im[1]))
        return pix(doc, b), pix(doc, m)[..., 0] > 127, ocr.source_dpi(doc[0])


def test_layered_page_paper_goes_white_print_stays(tmp_path):
    src, mask, bg = layered_book(tmp_path)
    out = tmp_path / "c.pdf"
    assert cli.main(["scan-clean", str(src), "-o", str(out)]) == 0
    before = layers(src)
    after_bg, after_mask, dpi = layers(out)
    assert before[2] == dpi == 300                          # no layer was made smaller
    assert after_bg.shape[:2] == (700, 500) and after_mask.shape == (H_PX, W_PX)
    assert (after_bg.min(2) == 255).mean() > 0.9            # paper is white
    assert after_bg[:, :10].min() == 255                    # the background's edge too
    assert after_bg[305:325, 150:350].mean() > before[0][305:325, 150:350].mean() + 15
    assert not after_mask[:, :60].any() and np.array_equal(after_mask[:, 60:], mask[:, 60:])
    report = json.loads(out.with_name("c.scan-clean.json").read_text("utf-8"))
    row = report["pages"][0]
    assert row["kind"] == "layered" and row["background"]["white_share"] > 0.9
    assert report["summary"]["words_lost_ink"] == [] and report["summary"]["words_checked"] > 50


def test_exit_code_and_summary_keys():
    summary = {k: [] for k in clean.LOOK}
    assert clean.exit_code({"summary": summary}) == 0
    for k in clean.LOOK:
        assert clean.exit_code({"summary": {**summary, k: [{"page": 1}]}}) == 2
    assert "more_crooked" in clean.LOOK and "left_crooked" in clean.LOOK
    assert clean.exit_code({"summary": {**summary, "still_crooked": [{"page": 1}]}}) == 0


def test_snap_dpi_and_holes():
    assert [clean.snap_dpi(d) for d in (292, 298, 300, 151, 360, 333)] == [300, 300, 300, 150, 360, 333]
    assert clean.parse_holes("3ring") == clean.HOLES["3ring"]
    assert clean.parse_holes("0.1,0.5") == (0.1, 0.5)
    with pytest.raises(clean.ScanCleanError):
        clean.Options(holes="1.5").check()
    with pytest.raises(clean.ScanCleanError):
        clean.Options(jpeg="best").check()
