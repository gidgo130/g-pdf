# SPDX-License-Identifier: AGPL-3.0-or-later
"""The background of a layered scan (a colour background image under a foreground drawn
through a 1-bit mask): paper to white through one tone curve.

Paper and its grain go white (white point at 93 % of the local paper level); everything
darker keeps its place in the scale. No grey is judged to be show-through and removed:
faint table rules and tints are as light as show-through, and a rule that removed one
removed the other. Show-through fades to about half. Toned areas (shaded cells, pictures)
and everything coloured are kept; covers and tinted stock are left as they are.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from gpdf.pipeline.scanclean.pixels import (Comps, chroma, down, grow, jpx_bytes, lum,
                                           paper_field, png_flate, spread)

LUMA = np.float32([.299, .587, .114])


def block_median(r, bs):
    H, W = r.shape
    bh, bw = max(1, H // bs), max(1, W // bs)
    g = np.median(r[:bh * bs, :bw * bs].reshape(bh, bs, bw, bs).transpose(0, 2, 1, 3)
                  .reshape(bh, bw, -1), axis=2)
    p = np.pad(g, 1, "edge")
    g = np.median(np.stack([p[a:a + bh, b:b + bw] for a in range(3) for b in range(3)]), axis=0)
    return np.asarray(Image.fromarray(g.astype(np.float32)).resize((W, H), Image.BILINEAR))


def whiten_background(bg, erased=None):
    """(new uint8 array or None, info) of the RGB background layer ``bg``. None for a
    cover or photo page, or tinted stock. ``erased``: pixels (at the background's size)
    where the foreground mask lost edge ink, whitened here too."""
    L = lum(bg)
    C = chroma(bg)
    H, W = L.shape
    k = max(8, round(W / 58))                       # ~16 px at 120 dpi
    F, med = paper_field(L, ok=C < 40, k=k)
    if med < 130 or (C > 40).mean() > .1:
        return None, {"skipped": "cover", "paper": round(med)}
    r = L / np.maximum(F, 30)
    ok = (r > .97) & (r < 1.03) & (C < 40)
    stock = np.median(bg[ok], 0) if ok.sum() > 100 else np.float32([med] * 3)
    if stock.max() - stock.min() > 12:
        return None, {"skipped": "tinted stock", "paper": [int(v) for v in stock]}
    colour = spread(C >= 40, 2)
    T = block_median(r, max(4, k // 2))
    # print in the background layer: on some pages the mask is thin and most of the letter
    # is here. Everything within a few pixels of a dark pixel keeps its greys (the soft
    # edge of a stroke).
    near_ink = grow(r < .72, max(2, round(W / 460)))
    w_tone = np.maximum(np.maximum(np.clip((.93 - T) / .04, 0, 1), colour), near_ink)
    # a toned area that hugs the border inside the outer band is edge shadow, not content
    band = int(.07 * min(H, W))
    cm = Comps(down(w_tone > .5, 4) > .5)
    h4, w4 = cm.shape
    b4 = max(1, band // 4)
    hug = (((cm.x0 <= 1) & (cm.x1 <= b4)) | ((cm.y0 <= 1) & (cm.y1 <= b4))
           | ((cm.x1 >= w4 - 1) & (cm.x0 >= w4 - b4)) | ((cm.y1 >= h4 - 1) & (cm.y0 >= h4 - b4)))
    shadow = np.zeros((H, W), bool)
    if hug.any():
        s4 = spread(cm.mask(hug), 1)
        shadow[:h4 * 4, :w4 * 4] = np.repeat(np.repeat(s4, 4, 0), 4, 1)
        shadow &= ~colour
        w_tone = np.where(shadow, 0, w_tone)
    lin = np.clip(r / .93, 0, 1)                    # the one tone curve
    paper_out = np.where(shadow & (r > .45), 1, lin)
    o = np.where(w_tone > .5, np.clip(r / .96, 0, 1), paper_out)
    # dark blobs that touch the border (half punch holes, scan edge)
    cm = Comps(o < .75)
    touch = (((cm.x0 <= 2) & (cm.x1 <= band)) | ((cm.y0 <= 2) & (cm.y1 <= band))
             | ((cm.x1 >= W - 2) & (cm.x0 >= W - band)) | ((cm.y1 >= H - 2) & (cm.y0 >= H - band)))
    if touch.any():
        m = spread(cm.mask(touch), max(2, k // 4))
        o = np.where(m & ~colour, 1, o)
    if erased is not None:
        o = np.where(erased & ~colour, 1, o)
    tint = stock / max(1.0, float(stock @ LUMA))
    n = bg.astype(np.float32) / tint.astype(np.float32)
    Ln = np.maximum(n @ LUMA, 1)
    out = np.clip(n * (o * 255 / Ln)[..., None], 0, 255)
    out[o >= .995] = 255
    out8 = out.round().astype(np.uint8)
    return out8, {"paper": round(med),
                  "white_share": round(float((out8.min(2) == 255).mean()), 4),
                  "tone_share": round(float((w_tone > .5).mean()), 4),
                  "edge_blobs": int(touch.sum()), "shadow_px": int(shadow.sum())}


def encode_background(a, old_len=0):
    """(codec, data, DecodeParms, components): the smaller of lossless PNG-Flate and
    lossless JPEG 2000; JPEG 2000 at 44 dB when lossless is much larger than the layer
    was. The pixel size is never changed, also for an all-white layer."""
    grey = bool((a.max(2) == a.min(2)).all())
    src = a[..., 0] if grey else a
    cand = {"flate": png_flate(src)}
    try:
        cand["jpx"] = (jpx_bytes(src, lossless=True), None)
    except Exception:  # noqa: BLE001 - a Pillow built without OpenJPEG: Flate it is
        pass
    best = min(cand, key=lambda c: len(cand[c][0]))
    if len(cand[best][0]) > max(12000, 1.3 * old_len):
        try:
            j = jpx_bytes(src, lossless=False, db=44)
        except Exception:  # noqa: BLE001
            j = None
        if j is not None and len(j) < len(cand[best][0]):
            return "jpx44", j, None, 1 if grey else 3
    return best, cand[best][0], cand[best][1], 1 if grey else 3
