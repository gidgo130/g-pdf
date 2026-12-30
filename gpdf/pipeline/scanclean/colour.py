# SPDX-License-Identifier: AGPL-3.0-or-later
"""The edges of an 8-bit scan whose paper is already white: the scan's own dark edge
strip, the gutter shadow on the binding side and ring-binder punch holes. Only a band
along each side (1 inch) is looked at; the rest of the page is never touched, and
neither is anything coloured.

Lengths are in pixels at 150 dpi times ``scale`` (dpi / 150). Why the rules are narrow:
- a light printed tint that runs to the scan edge looks like a shadow, so away from the
  binding only the dark strip of the scan's own edge counts, and grey deeper than a
  thin edge shadow stays;
- a bold word near the edge has the area and fill of a punch hole, so holes are looked
  for only at the given places along the edge and must keep a hole's height there.
"""

from __future__ import annotations

import warnings

import numpy as np

from gpdf.pipeline.scanclean.pixels import Comps, chroma, lum, spread, upright

SIDES = ("left", "top", "right", "bottom")       # side k of the upright page is at the
#                                                  left of np.rot90(upright, k)
DARKEST = 45                                     # paper darker than this is not lifted further
HOLE_REACH = 45                                  # px at 150 dpi (0.3 in) either side of a hole's place


def paper_level(L, scale=1.0):
    """The paper's brightness at every pixel of ``L`` (H x W): the 85th percentile of
    each column over short stretches, its median over seven stretches (so a line of
    bold print or a picture does not count as shade), and straight lines between."""
    h, step = L.shape[0], max(1, int(32 * scale))
    tops = range(0, max(1, h - step), step)
    v = np.array([np.percentile(L[y:y + 2 * step], 85, axis=0) for y in tops])
    v = np.median([v[np.clip(np.arange(len(v)) + k, 0, len(v) - 1)] for k in range(-3, 4)],
                  axis=0)
    at = np.clip((np.arange(h) - step) / step, 0, len(v) - 1)
    i = np.minimum(at.astype(int), max(0, len(v) - 2))
    t = (at - i)[:, None]
    return v[i] * (1 - t) + v[np.minimum(i + 1, len(v) - 1)] * t


def clean_edges(a, turns, scale=1.0, binding=None, holes=(), keep_print=False):
    """(new array or None when untouched, info) of the stored H x W x n image ``a`` shown
    turned ``turns`` quarter turns clockwise. ``binding``: the bound side as seen (one of
    SIDES), where the gutter shadow is removed; None for no such side. ``keep_print``:
    print runs into that shadow, so its shade is divided out instead of wiped. ``holes``: the
    places of punch holes along a long side, as fractions of its length from its top (or
    left) end; they are looked for on both long sides."""
    u = upright(a, turns).copy()
    if (chroma(u) > 60).mean() > .5:
        return None, {"skipped": "cover"}
    info = {"holes": [], "shadow": {}}
    D = int(150 * scale)
    long_side = max(u.shape[:2])
    for k in range(4):
        v = np.rot90(u, k)                                # view; side k at the left
        name = SIDES[k]
        is_binding = name == binding
        h, w = v.shape[:2]
        band = v[:, :D]                                   # view into u
        L = lum(band)
        grey = chroma(band) < 40
        # 1. punch holes: round dark grey blobs close to the edge, at the given places
        cm = Comps((L < 150) & grey)
        cx = (cm.x0 + cm.x1) / 2
        cyv = (cm.y0 + cm.y1) / 2
        fill = cm.area / np.maximum(1, cm.w * cm.h)
        at_ring = np.zeros(cm.n, bool)
        if h >= .9 * long_side:
            for pos in holes:
                at_ring |= np.abs(cyv - pos * h) <= HOLE_REACH * scale
        # a hole is about 0.31 in across; part of it can be hidden, but along the edge it
        # keeps its height, which no line of print has
        hole = (at_ring & (cm.area >= 250 * scale * scale) & (cm.area <= 2800 * scale * scale)
                & (cm.w >= 10 * scale) & (cm.w <= 58 * scale) & (cm.h >= 36 * scale)
                & (cm.h <= 58 * scale) & (fill >= .34) & (cx <= 112 * scale))
        pad = int(7 * scale)
        for i in np.flatnonzero(hole):
            ys, ye = max(0, cm.y0[i] - pad), min(h, cm.y1[i] + pad)
            xs, xe = max(0, cm.x0[i] - pad), min(D, cm.x1[i] + pad)
            reg = band[ys:ye, xs:xe]
            reg[grey[ys:ye, xs:xe]] = 255
            info["holes"].append([name, int(cm.x0[i]), int(cm.y0[i]), int(cm.w[i]),
                                  int(cm.h[i]), int(cm.area[i])])
        # 2. edge shadow: its depth along the edge, from the paper level by depth in
        #    segments. Inside it every grey pixel goes white, except dark marks that
        #    stand clear of the edge (text, rules, bullets) and anything coloured.
        L = lum(band)
        grey = chroma(band) < 40
        seg = int(96 * scale)
        nseg = max(1, h // seg)
        depth_s = np.zeros(nseg)
        for sgi in range(nseg):
            sl = slice(sgi * seg, (sgi + 1) * seg if sgi < nseg - 1 else h)
            g = grey[sl]
            Lg = np.where(g, L[sl], np.nan)
            with warnings.catch_warnings():               # a column with no grey pixel
                warnings.simplefilter("ignore", RuntimeWarning)
                f = np.nanpercentile(Lg, 85, axis=0)
            f = np.where(np.isnan(f) | (g.mean(0) < .6), 255, f)
            # the gutter shadow fades from dark to paper; at the other sides only the
            # dark strip of the scan's own edge counts
            shaded = f < (251 if is_binding else 200)
            d, gap, started = 0, 0, False
            for x in range(D):
                if shaded[x]:
                    if not started and x > 40 * scale:
                        break
                    started, d, gap = True, x + 1, 0
                else:
                    gap += 1
                    if started and gap > 6 * scale:
                        break
                    if not started and x > 40 * scale:
                        break
            # away from the binding there is no gutter: grey deeper than a thin edge
            # shadow is print (a figure that runs to the edge of the scan) and stays
            if not is_binding and d > 45 * scale:
                info.setdefault("tint_kept", []).append(name)
                d = 0
            depth_s[sgi] = d + (8 if is_binding else 2) * scale if d else 0
        #    With keep_print the binding side is divided by the paper's brightness
        #    instead: paper goes white and print keeps its contrast, however close to
        #    the fold it stands.
        divided = keep_print and is_binding
        if divided and depth_s.any():
            level = paper_level(L, scale)
            x = np.arange(D)[None, :]
            m = (x < depth_s.max() + 8 * scale) & grey
            lift = 255 / (.95 * np.maximum(level, DARKEST))
            # a shade that goes on past the band ends softly there, not in a step
            lift = 1 + (lift - 1) * np.clip((D - x) / (30 * scale), 0, 1)
            band[m] = np.clip(band * lift[..., None], 0, 255)[m].astype(band.dtype)
            m &= lum(band) > 243
            band[m] = 255
            info["shadow"][name] = int(depth_s.max())
        elif depth_s.any():
            dm = np.maximum.reduce([depth_s, np.r_[depth_s[1:], 0], np.r_[0, depth_s[:-1]]])
            depth_row = np.minimum(D, np.repeat(dm, seg)[:h] if nseg * seg >= h else
                                   np.r_[np.repeat(dm, seg), np.full(h - nseg * seg, dm[-1])]
                                   ).astype(int)
            # text: dark marks at least 0.45 in from the edge that sit in a row with two
            # or more others
            wide = v[:, :2 * D]
            cm = Comps((lum(wide) < 150) & (chroma(wide) < 40))
            cand = np.flatnonzero((cm.x0 >= 68 * scale) & (cm.area >= 6) & (cm.h <= 60 * scale))
            keep = np.zeros(cm.n, bool)
            if len(cand):
                cy = (cm.y0[cand] + cm.y1[cand]) / 2
                cxm = (cm.x0[cand] + cm.x1[cand]) / 2
                hh = np.maximum(cm.h[cand], 10)
                near = ((np.abs(cy[:, None] - cy[None, :])
                         <= 1.2 * np.maximum(hh[:, None], hh[None, :]))
                        & (np.abs(cxm[:, None] - cxm[None, :]) <= 60 * scale))
                keep[cand] = near.sum(1) - 1 >= 2
            prot = spread(cm.mask(keep)[:, :D], 2)
            wipe = (np.arange(D)[None, :] < depth_row[:, None]) & grey & ~prot
            band[wipe] = 255
            info["shadow"][name] = int(depth_row.max())
            inz = cm.x0 < depth_row[np.minimum(h - 1, cm.y0)]
            info["kept_in_shadow"] = info.get("kept_in_shadow", 0) + int((keep & inz).sum())
            info["wiped_marks"] = info.get("wiped_marks", 0) + int(
                (~keep & inz & (cm.x0 >= 68 * scale) & (cm.area >= 6)).sum())
        # 3. dark lines and smears that touch the border, and (binding side) grey marks
        #    wholly within 0.4 in of it: nothing printed sits that close to the paper edge
        L = lum(band)
        cm = Comps((L < 205) & (chroma(band) < 40))
        if divided:                                       # only the line of the cut itself:
            #                                               taller, or thinner, than a letter
            touch = (cm.x1 <= 60 * scale) & (
                (cm.h >= 40 * scale) & (cm.h >= 4 * cm.w)
                | (cm.h >= 18 * scale) & (cm.w <= max(1, 1.5 * scale)))
        elif is_binding:
            touch = ((cm.x0 <= 2) & (cm.x1 <= .5 * D)) | (cm.x1 <= 60 * scale)
        else:                                             # only the scan's own edge line
            touch = (cm.x0 <= 2) & (cm.x1 <= 30 * scale)
        if touch.any():
            m = cm.mask(touch)
            for _ in range(2):                            # right, down and up
                m[:, 1:] |= m[:, :-1].copy()
                m[1:] |= m[:-1].copy()
                m[:-1] |= m[1:].copy()
            band[m & (chroma(band) < 40)] = 255
            info["edge_comps"] = info.get("edge_comps", 0) + int(touch.sum())
    new = upright(u, -turns)
    if np.array_equal(new, a):
        return None, info
    info["changed_px"] = int((new != a).any(2).sum())
    return np.ascontiguousarray(new), info
