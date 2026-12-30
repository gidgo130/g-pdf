# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dark scan edges on a 1-bit page: what touches the page border, and what a border left
behind in the outer margin. Print is never judged by where it is alone: every rule also
asks for a shape no letter, rule or pen stroke has.

Lengths are in pixels at 200 dpi times ``scale`` (dpi / 200). Each rule exists because a
simpler one removed real print on a scan:
- a pen note that touched the dark edge went with it when whole pieces were erased, so
  ink that starts at the border is cut at the edge's own local depth;
- a bold page number has a thick core like a piece of an edge, so a loose piece must
  also be long (4 to 1);
- a reader's underline is a long band, so a streak must be well clear of the text or run
  a quarter of the page side;
- the letters of a running head are short dashes in a row, so a dash of an edge line
  must be 3 to 1 along the side, and along the top and bottom a plain bar: letters that
  touch (as in a caption) are crossed many times by a line along them;
- the rule that closes a table at the foot of a page is a long thin line below the text:
  a line across the page stays when it is clear of the page edge and starts and ends
  inside the text's own width (``printed_rules``).
"""

from __future__ import annotations

import numpy as np

from gpdf.pipeline.scanclean.pixels import Comps, content_box, grow, shrink


def side_views(m):
    """The four rotations of m, each with one page side as its left edge (views: edits
    go through)."""
    return [np.rot90(m, k) for k in range(4)]


def med_filter(v, half):
    p = np.pad(v, half, "edge")
    return np.median(np.lib.stride_tricks.sliding_window_view(p, 2 * half + 1), axis=1)


def border_runs(sel, band_frac=.14, half=20):
    """Pixels of the edge mass in ``sel`` (bool H x W): for each side, the run of ink that
    starts at the border, cut at the local median depth (+3 px), so a letter, rule or pen
    stroke that touches the dark edge keeps its own pixels."""
    out = np.zeros_like(sel)
    for v, o in zip(side_views(sel), side_views(out)):
        h, w = v.shape
        band = max(8, int(w * band_frac))
        t = v[:, :band].copy()
        start = t[:, :3].any(1)
        t[:, :3] |= start[:, None]
        run = np.cumprod(t, axis=1, dtype=np.int8).sum(1)
        run[~start] = 0
        if not run.any():
            continue
        allow = np.minimum(run, med_filter(run.astype(np.float32), half) + 3).astype(int)
        cols = np.arange(band)[None, :]
        o[:, :band] |= (cols < allow[:, None]) & v[:, :band]
    return out


RULE_EDGE = .04             # a printed rule is at least this share of the short side from every edge


def printed_rules(cm, box, scale=1.0, sideways=False):
    """Which components (bool each) are printed rules: thin, straight lines that run the way
    the lines of print do (down the stored image on a page stored ``sideways``), at least
    ``RULE_EDGE`` from every page edge, with both ends inside the padded text box ``box``
    and at least a quarter of its width. A scan's edge line hugs the edge, runs past the
    text or runs down the page beside it."""
    H, W = cm.shape
    x0, y0, x1, y1 = box
    if sideways:
        a0, a1, length, across, lo, hi = cm.y0, cm.y1, cm.h, cm.w, y0, y1
    else:
        a0, a1, length, across, lo, hi = cm.x0, cm.x1, cm.w, cm.h, x0, x1
    edge_d = np.minimum.reduce([cm.x0, cm.y0, W - cm.x1, H - cm.y1])
    return ((edge_d >= RULE_EDGE * min(H, W)) & (a0 >= lo) & (a1 <= hi)
            & (length >= .25 * (hi - lo)) & (length >= 20 * across)
            & (cm.area <= 8 * scale * length))


def edge_clean(b, scale=1.0, top_mark=None, sideways=False):
    """(cleaned, info) of the ink ``b`` (bool). Removes only: the thick dark masses and
    border-hugging runs of ink that touch the page border (not thin strokes that merely
    reach it), long streaks, tiny border junk and dust in the outer margin, and, with
    ``top_mark`` = (lo, hi) in pixels, a copier's arc-shaped mark whose left end lies in
    that range near the top edge. A printed rule outside the text box stays
    (``printed_rules``; ``sideways``: the print runs down the stored image). A page more
    than half ink is left as it is."""
    H, W = b.shape
    info = {}
    if b.mean() > .5:
        return b, {"skipped": "dark page"}
    cm = Comps(b)
    touch = (cm.x0 <= 2) | (cm.y0 <= 2) | (cm.x1 >= W - 2) | (cm.y1 >= H - 2)
    mark = np.zeros(cm.n, bool)
    if top_mark:                            # one arc at a fixed place near the top
        lo, hi = top_mark
        at = (cm.x0 >= lo) & (cm.x0 <= hi)
        mark = (at & (cm.y0 <= 30 * scale) & (cm.h >= 24 * scale) & (cm.h <= 70 * scale)
                & (cm.w <= 45 * scale) & (cm.area < .6 * cm.w * cm.h))
    # loose pieces of a dark edge: ink with a thick core (no text stroke has one), wholly
    # inside the outer 8 % of the page
    r = max(2, round(4 * scale))
    core = np.zeros((H, W + 1), np.int32)
    np.cumsum(shrink(b, r), axis=1, out=core[:, 1:])
    has_core = np.zeros(cm.n, bool)
    np.logical_or.at(has_core, cm.lab, core[cm.r, cm.e] - core[cm.r, cm.s] > 0)
    fw, fh = int(.08 * W), int(.08 * H)
    run_in = (cm.r < fh) | (cm.r >= H - fh) | (cm.e <= fw) | (cm.s >= W - fw)
    in_frame = np.ones(cm.n, bool)
    np.logical_and.at(in_frame, cm.lab, run_in)
    long_side, short_side = np.maximum(cm.w, cm.h), np.minimum(cm.w, cm.h)
    frag = (~touch & has_core & in_frame & (long_side >= 40 * scale)
            & (long_side >= 4 * short_side))
    # a band along the edge (solid, dashed or ragged): narrow, at least five times as
    # long as wide
    band = (in_frame & (short_side <= .04 * min(H, W)) & (long_side >= 5 * short_side)
            & (long_side >= .05 * max(H, W)))
    body = b.copy()                 # for the text box: no border ink, edge pieces or specks
    cm.paint(body, touch | mark | frag | band | (cm.area <= 30 * scale * scale), False)
    tb = content_box(body, cell=max(8, int(16 * scale)))        # the text box, to the pixel
    blank = tb is None
    pad = int(12 * scale)                   # room for a line-end hyphen or full stop
    if blank:
        tb = cb = (W, H, 0, 0)
    else:
        cb = (max(0, tb[0] - pad), max(0, tb[1] - pad), min(W, tb[2] + pad),
              min(H, tb[3] + pad))
    x0, y0, x1, y1 = cb
    outside = (cm.x1 <= x0) | (cm.x0 >= x1) | (cm.y1 <= y0) | (cm.y0 >= y1)
    tol = int(4 * scale)
    off = ((cm.x1 <= tb[0] + tol) | (cm.x0 >= tb[2] - tol) | (cm.y1 <= tb[1] + tol)
           | (cm.y0 >= tb[3] - tol))
    far = np.maximum.reduce([tb[0] - cm.x1, cm.x0 - tb[2], tb[1] - cm.y1, cm.y0 - tb[3]])
    edge_d = np.minimum.reduce([cm.x0, cm.y0, W - cm.x1, H - cm.y1])
    tiny = touch & outside & (cm.area <= 150 * scale * scale) & (long_side <= 20 * scale)
    thin = touch & off & band
    # a long mark off the text that does not touch the border: an edge line when it is
    # well clear of the text or runs a quarter of the page side
    side = np.where(cm.w >= cm.h, W, H)
    streak = (~touch & off & (long_side >= .05 * max(H, W))
              & ((far >= 20 * scale) | (band & (long_side >= .25 * side))))
    dust = (~touch & outside & (cm.area <= 12 * scale * scale)
            & (edge_d <= .025 * min(H, W)))
    frag &= off
    rule = printed_rules(cm, cb, scale, sideways)
    kept = rule & (streak | thin | frag)
    streak, thin, frag = streak & ~rule, thin & ~rule, frag & ~rule
    whole = mark | tiny | thin | streak | dust | frag
    if blank:
        whole |= touch
    erase = cm.mask(whole)
    if touch.any():
        tm = cm.mask(touch)
        mm = Comps(grow(shrink(tm, r), r) & tm)                # the thick parts of the border ink
        bw, bh = int(.14 * W), int(.14 * H)
        run_in = (mm.r < bh) | (mm.r >= H - bh) | (mm.e <= bw) | (mm.s >= W - bw)
        in_band = np.ones(mm.n, bool)
        np.logical_and.at(in_band, mm.lab, run_in)
        off_text = (mm.x1 <= x0) | (mm.x0 >= x1) | (mm.y1 <= y0) | (mm.y0 >= y1)
        mass = mm.mask(in_band | off_text)
        erase |= border_runs(tm) | (grow(mass, 3) & tm)        # with their ragged rim
        info["masses"] = int((in_band | off_text).sum())
        info["masses_kept"] = int((~(in_band | off_text) & (mm.area > 400 * scale * scale)).sum())
    # loose specks beside what was removed (the dotted rim of a dark edge)
    if erase.any():
        f = 4
        h4, w4 = H // f, W // f
        e4 = erase[:h4 * f, :w4 * f].reshape(h4, f, w4, f).any((1, 3))
        near = grow(e4, max(1, round(12 * scale / f)))
        cy = np.minimum((cm.y0 + cm.y1) // 2 // f, h4 - 1)
        cx = np.minimum((cm.x0 + cm.x1) // 2 // f, w4 - 1)
        fringe = (~touch & ~whole & outside & (cm.area <= 40 * scale * scale)
                  & near[cy, cx])
        cm.paint(erase, fringe, True)
        info["fringe"] = int(fringe.sum())
    out = b & ~erase
    info.update(box=[int(v) for v in cb], touching=int(touch.sum()), top_marks=int(mark.sum()),
                streaks=int((streak | thin).sum()), dust=int((dust | tiny).sum()),
                fragments=int(frag.sum()), rules_kept=int(kept.sum()),
                removed_px=int(b.sum() - out.sum()),
                removed_in_box=int((b & ~out)[y0:y1, x0:x1].sum()) if x1 > x0 else 0)
    return out, info


def edge_lines(b, box, scale=1.0, sideways=False):
    """(mask, number of groups): what is left of a dark scan edge after ``edge_clean``,
    narrow pieces lying in one line along a page side. Each piece is clear of the padded
    text box ``box``, within 5 % of that side, at most 16 px across with a mean width of
    at most 10 px, and at least three times as long along the side as across. On the
    sides that lines of print run along (top and bottom; all four on a page stored
    ``sideways``) it is also a plain bar: at least 60 % of its ink lies on
    lines along it that cross the ink once or twice. A group spans at most 24 px across
    and is at least 3 % of the side long in all."""
    bar_sides = "LRTB" if sideways else "TB"
    H, W = b.shape
    x0, y0, x1, y1 = box
    cm = Comps(b)
    outside = (cm.x1 <= x0) | (cm.x0 >= x1) | (cm.y1 <= y0) | (cm.y0 >= y1)
    sel = np.zeros(cm.n, bool)
    groups = 0
    rule = printed_rules(cm, box, scale, sideways)
    for side in "LRTB":
        if side in "LR":
            a0, a1, length, lim, full = cm.x0, cm.x1, cm.h, .05 * W, H
            d = cm.x0 if side == "L" else W - cm.x1
        else:
            a0, a1, length, lim, full = cm.y0, cm.y1, cm.w, .05 * H, W
            d = cm.y0 if side == "T" else H - cm.y1
        cand = (outside & ~rule & (d <= lim) & ((a1 - a0) <= 16 * scale) & (cm.area >= 4)
                & (cm.area <= 10 * scale * np.maximum(length, 1)) & (length >= 3 * (a1 - a0)))
        for i in (np.flatnonzero(cand) if side in bar_sides else ()):      # plain bars only
            k = np.flatnonzero(cm.lab == i)
            crop = np.zeros((cm.h[i] + 2, cm.w[i] + 2), np.int8)
            for r, s, e in zip(cm.r[k] - cm.y0[i] + 1, cm.s[k] - cm.x0[i] + 1,
                               cm.e[k] - cm.x0[i] + 1):
                crop[r, s:e] = 1
            along = crop.T if side in "LR" else crop
            crossings = (np.diff(along, axis=1) == 1).sum(1)
            if along[crossings <= 2].sum() < .6 * along.sum():
                cand[i] = False
        order = np.flatnonzero(cand)
        order = order[np.argsort(a0[order])]
        i = 0
        while i < len(order):
            j, lo, hi = i, a0[order[i]], a1[order[i]]
            while j + 1 < len(order) and max(hi, a1[order[j + 1]]) - lo <= 24 * scale:
                j += 1
                hi = max(hi, a1[order[j]])
            g = order[i:j + 1]
            if length[g].sum() >= .03 * full:
                sel[g] = True
                groups += 1
            i = j + 1
    return cm.mask(sel), groups


def edge_clean_more(b, scale=1.0, top_mark=None, sideways=False):
    """``edge_clean``, then the same rules once more on its result (what a cut along the
    border left behind no longer touches the border, so it is judged as a piece of its
    own), then ``edge_lines``."""
    out, info = edge_clean(b, scale, top_mark, sideways)
    if info.get("skipped"):
        return out, info
    out2, info2 = edge_clean(out, scale, sideways=sideways)
    lines, groups = edge_lines(out2, info2["box"], scale, sideways)
    out3 = out2 & ~lines
    info.update(second_pass_px=int(out.sum() - out2.sum()), edge_line_px=int(lines.sum()),
                edge_line_groups=groups, removed_px=int(b.sum() - out3.sum()))
    return out3, info


def edge_residue(b, scale=1.0, sideways=False) -> int:
    """Pixels of ink still lying along the page edges of the cleaned ink ``b``: pieces at
    least 2 % of the page side long, at least three times as long as wide, wholly in the
    outer 6 % of the page and clear of the padded text box (any thickness), printed rules
    aside. A count for the report, not a rule."""
    if b.mean() > .5:
        return 0
    H, W = b.shape
    x0, y0, x1, y1 = box = edge_clean(b, scale, sideways=sideways)[1]["box"]
    cm = Comps(b)
    outside = (cm.x1 <= x0) | (cm.x0 >= x1) | (cm.y1 <= y0) | (cm.y0 >= y1)
    mx, my = .06 * W, .06 * H
    in_margin = (cm.x1 <= mx) | (cm.x0 >= W - mx) | (cm.y1 <= my) | (cm.y0 >= H - my)
    lo, sh = np.maximum(cm.w, cm.h), np.minimum(cm.w, cm.h)
    sel = outside & in_margin & (lo >= .02 * max(W, H)) & (lo >= 3 * sh)
    sel &= ~printed_rules(cm, box, scale, sideways)
    return int(cm.area[sel].sum())


MARK, LINE = "mark", "line"


def removed_pieces(before, after, scale=1.0) -> list[dict]:
    """What the cleaning took that was not part of the border: every piece of ``before``
    (bool ink) that lost more than half its ink, did not touch the page border and is
    larger than dust. ``mark``: the size of a glyph (both sides 8 px or more, under 4 to
    1); ``line``: longer than that. ``at`` is the centre as fractions of the image,
    ``from_edge`` the distance to the nearest image edge as a fraction of the shorter
    side. For a look at page numbers, pen notes, rules and ornaments that should have
    stayed: the rules judge shape and place, not meaning."""
    H, W = before.shape
    gone = before & ~after
    if not gone.any():
        return []
    cm = Comps(before)
    cs = np.zeros((H, W + 1), np.int32)
    np.cumsum(gone, axis=1, out=cs[:, 1:])
    lost = np.bincount(cm.lab, weights=cs[cm.r, cm.e] - cs[cm.r, cm.s], minlength=cm.n)
    touch = (cm.x0 <= 2) | (cm.y0 <= 2) | (cm.x1 >= W - 2) | (cm.y1 >= H - 2)
    long_side, short_side = np.maximum(cm.w, cm.h), np.minimum(cm.w, cm.h)
    glyph = (cm.w >= 8 * scale) & (cm.h >= 8 * scale) & (long_side < 4 * short_side)
    line = (long_side >= 4 * short_side) & (long_side >= 40 * scale)
    sel = ~touch & (lost > .5 * cm.area) & (cm.area >= 40 * scale * scale) & (glyph | line)
    out = []
    for k in np.flatnonzero(sel).tolist():
        d = min(cm.x0[k], cm.y0[k], W - cm.x1[k], H - cm.y1[k]) / min(H, W)
        out.append({"kind": MARK if glyph[k] else LINE,
                    "box": [int(cm.x0[k]), int(cm.y0[k]), int(cm.x1[k]), int(cm.y1[k])],
                    "at": [round(float(cm.x0[k] + cm.x1[k]) / 2 / W, 3),
                           round(float(cm.y0[k] + cm.y1[k]) / 2 / H, 3)],
                    "from_edge": round(float(d), 3)})
    return out
