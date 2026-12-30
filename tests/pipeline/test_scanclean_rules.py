# SPDX-License-Identifier: AGPL-3.0-or-later
"""The 1-bit edge rules of scan-clean on drawn pages: what goes, and the print each rule
once took on a real scan and must leave."""

import pytest

pytest.importorskip("numpy")
pytest.importorskip("PIL")
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402

from gpdf.pipeline.scanclean import onebit  # noqa: E402
from gpdf.pipeline.scanclean.pixels import Comps, content_box, skew  # noqa: E402

from . import synth  # noqa: E402

SCALE = synth.OCR_DPI / 200


@pytest.fixture(scope="module")
def page_ink():
    """A 300 dpi page of print (bool, True = ink), 1500 x 2100 px, margins of 150 px."""
    dark, *_ = synth.typeset(synth.ENGLISH)
    return synth.to_black(dark)


def lettering(text, size, bold=False):
    """The ink of one line of text at 300 dpi, cropped to its box."""
    doc = pymupdf.open()
    page = doc.new_page(width=synth.OCR_W, height=80)
    page.insert_text((10, 50), text, fontname="hebo" if bold else "tiro", fontsize=size)
    pix = page.get_pixmap(dpi=synth.OCR_DPI, colorspace=pymupdf.csGRAY)
    g = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width] < 128
    ys, xs = np.flatnonzero(g.any(1)), np.flatnonzero(g.any(0))
    return g[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]


def paste(ink, piece, x, y):
    out = ink.copy()
    out[y:y + piece.shape[0], x:x + piece.shape[1]] |= piece
    return out


def ragged_edge(ink, depth=28, seed=0):
    """A dark strip of uneven depth down the left border."""
    out = ink.copy()
    d = depth + np.random.default_rng(seed).integers(-8, 9, ink.shape[0])
    out |= np.arange(ink.shape[1])[None, :] < d[:, None]
    return out


def test_dark_edge_goes_and_the_print_stays(page_ink):
    b = ragged_edge(page_ink)
    out, info = onebit.edge_clean(b, SCALE)
    assert not out[:, :60].any()
    assert np.array_equal(out[:, 60:], page_ink[:, 60:])
    assert info["removed_in_box"] == 0
    assert onebit.removed_pieces(b, out, SCALE) == []          # all of it touched the border


def test_clean_page_is_untouched(page_ink):
    out, info = onebit.edge_clean(page_ink, SCALE)
    assert np.array_equal(out, page_ink) and info["removed_px"] == 0


def test_dark_page_is_left(page_ink):
    out, info = onebit.edge_clean(~page_ink, SCALE)
    assert info == {"skipped": "dark page"} and np.array_equal(out, ~page_ink)


def test_pen_stroke_that_touches_the_dark_edge_keeps_its_pixels(page_ink):
    stroke = np.zeros_like(page_ink)
    for x in range(0, 130):                               # a stroke from the edge into the margin
        y = 900 + x // 3
        stroke[y:y + 6, x] = True
    b = ragged_edge(page_ink) | stroke
    out, _ = onebit.edge_clean(b, SCALE)
    beyond = stroke.copy()
    beyond[:, :45] = False                                # the part clear of the edge's depth
    assert (out & beyond).sum() >= .95 * beyond.sum()
    assert not out[:880, :20].any() and not out[960:, :20].any()     # the edge itself went


def test_bold_page_number_in_the_margin_stays(page_ink):
    number = lettering("147", 26, bold=True)             # strokes as thick as an edge piece
    y = page_ink.shape[0] - 110                           # in the outer 8 % of the page
    b = ragged_edge(paste(page_ink, number, 700, y))
    out, _ = onebit.edge_clean_more(b, SCALE)
    assert np.array_equal(out[y - 5:y + number.shape[0] + 5, 650:900],
                          b[y - 5:y + number.shape[0] + 5, 650:900])


def test_underline_below_the_last_line_stays(page_ink):
    box = content_box(page_ink, cell=24)
    line = np.zeros_like(page_ink)
    line[box[3] + 6:box[3] + 10, box[0] + 40:box[0] + 700] = True
    b = ragged_edge(page_ink | line)
    out, _ = onebit.edge_clean_more(b, SCALE)
    assert (out & line).sum() == line.sum()


def full_page(ink):
    """The print of ``ink`` twice, one below the other: a page filled to 200 px from its foot."""
    rows = np.flatnonzero(ink.any(1))
    out, part = ink.copy(), ink[rows[0]:rows[-1] + 1]
    out[1900 - part.shape[0]:1900] = part
    return out


def table_foot(ink, *rules, inset=60):
    """The page with thin lines across it below the last line of print, ``rules`` being the
    distances in px below it, each ``inset`` px inside the text at both ends."""
    box = content_box(ink, cell=24)
    line = np.zeros_like(ink)
    for gap in rules:
        line[box[3] + gap:box[3] + gap + 5, box[0] + inset:box[2] - inset] = True
    return line


@pytest.mark.parametrize("rules", [(34,), (34, 46), (60, 72)])
@pytest.mark.parametrize("sideways", [False, True])
def test_table_rule_below_the_print_stays(page_ink, rules, sideways):
    """Stone and Cook (2026-12-30): the rule that closes a table at the foot of a page, single
    or double, went as a scan edge on 18 pages."""
    short = full_page(page_ink)
    line = table_foot(short, *rules)
    H = line.shape[0]
    assert H - np.flatnonzero(line.any(1)).max() > .04 * line.shape[1]
    b, want = ragged_edge(short | line), line
    if sideways:                                          # stored turned, as the viewer shows it upright
        b, want = np.rot90(b), np.rot90(line)
    for clean in (onebit.edge_clean, onebit.edge_clean_more):
        out, info = clean(b, SCALE, sideways=sideways)
        assert (out & want).sum() == want.sum()
        assert info["rules_kept"] == len(rules)
    assert onebit.removed_pieces(b, out, SCALE) == []
    assert onebit.edge_residue(out, SCALE, sideways) == 0


def test_edge_lines_that_look_like_a_rule_still_go(page_ink):
    short = full_page(page_ink)
    x0, _, x1, y1 = content_box(short, cell=24)
    H, W = short.shape
    past, close, down = (np.zeros_like(short) for _ in range(3))
    past[y1 + 60:y1 + 65, 20:W - 200] = True              # runs past the text towards the corner
    close[H - 40:H - 35, x0 + 60:x1 - 60] = True          # within 4 % of the page edge
    down[300:1600, W - 75:W - 70] = True                  # runs down the page beside the text
    for line in (past, close, down):
        out, info = onebit.edge_clean(short | line, SCALE)
        assert not (out & line).any() and info["rules_kept"] == 0
        assert np.array_equal(out, short)


def test_running_head_and_joined_caption_letters_stay(page_ink):
    head = lettering("CHAPTER SEVEN - Illustrations 142", 9)
    caption = lettering("xamm", 8, bold=True)             # the middle of a caption word whose
    caption[-2:, :] = True                                # letters run together at the feet:
    assert Comps(caption).n == 1 and caption.shape[1] >= 3 * caption.shape[0]   # like a dash
    b = paste(page_ink, head, 300, 50)                    # within 5 % of the top edge
    b = paste(b, caption, 560, page_ink.shape[0] - 85)    # within 5 % of the bottom edge
    b = ragged_edge(b)
    out, info = onebit.edge_clean_more(b, SCALE)
    assert np.array_equal(out[:, 60:], b[:, 60:])
    assert info["edge_line_px"] == 0


def test_edge_line_dashes_go_only_with_the_second_pass(page_ink):
    b = page_ink.copy()
    for y in range(120, 1900, 90):                        # dashes of a line, 20 px from the edge
        b[y:y + 60, 20:24] = True
    dashes = b & ~page_ink
    first, _ = onebit.edge_clean(b, SCALE)
    more, info = onebit.edge_clean_more(b, SCALE)
    assert (first & dashes).sum() > 0                     # the first pass leaves pieces
    assert not (more & dashes).any() and info["edge_line_groups"] >= 1
    assert np.array_equal(more[:, 60:], page_ink[:, 60:])
    assert onebit.edge_residue(first, SCALE) > 0 == onebit.edge_residue(more, SCALE)
    pieces = onebit.removed_pieces(b, more, SCALE)
    assert pieces and all(p["kind"] == onebit.LINE and p["from_edge"] < .03 for p in pieces)


def test_removed_glyph_sized_piece_is_reported_as_a_mark(page_ink):
    blob = np.zeros_like(page_ink)
    blob[40:80, 600:640] = True
    gone = page_ink | blob
    pieces = onebit.removed_pieces(gone, page_ink, SCALE)
    assert [p["kind"] for p in pieces] == [onebit.MARK]
    assert pieces[0]["box"] == [600, 40, 640, 80]


def test_copier_mark_goes_only_when_asked(page_ink):
    arc = np.zeros((60, 50), bool)
    yy, xx = np.mgrid[0:60, 0:50]
    r = np.hypot(yy - 30, xx - 60)
    arc[(r > 42) & (r < 50)] = True                       # a crescent, well under 60 % filled
    b = paste(page_ink, arc, 400, 12)
    out, info = onebit.edge_clean(b, SCALE)
    assert np.array_equal(out, b) and info["top_marks"] == 0
    out, info = onebit.edge_clean(b, SCALE, top_mark=(380, 440))
    assert info["top_marks"] == 1 and np.array_equal(out, page_ink)
    out, info = onebit.edge_clean(b, SCALE, top_mark=(900, 1000))      # the mark is elsewhere
    assert info["top_marks"] == 0


def test_components_and_skew():
    m = np.zeros((40, 60), bool)
    m[5:10, 5:20] = True
    m[10:15, 20:30] = True                                # touches the first at a corner
    m[30:35, 40:50] = True
    cm = Comps(m)
    assert cm.n == 2 and sorted(cm.area.tolist()) == [50, 125]
    assert np.array_equal(cm.mask(cm.area == 50), m & (np.arange(40)[:, None] >= 30))
    dark, *_ = synth.typeset(synth.ENGLISH)
    for deg in (-1.2, 0.0, 0.8):
        tilted, _ = synth.rotate(dark, deg)
        small = tilted.reshape(1050, 2, 750, 2).mean((1, 3))            # 150 dpi
        angle, conf = skew(small)
        assert conf > 1.35 and abs(abs(angle) - abs(deg)) < 0.1, (deg, angle, conf)
