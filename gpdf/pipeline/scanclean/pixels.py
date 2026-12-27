# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan-cleaning helpers: decoded images, connected components, skew, paper level, codecs.

Everything works on the STORED image (no resampling); only ``skew`` wants the upright view.
"""

from __future__ import annotations

import io

import numpy as np
import pymupdf
from PIL import Image, TiffImagePlugin


# ---------------------------------------------------------------- pixels
def pix(doc, xref) -> np.ndarray:
    """Decoded image as H x W x n uint8 (n = 1 or 3), alpha dropped."""
    p = pymupdf.Pixmap(doc, xref)
    if p.alpha:
        p = pymupdf.Pixmap(p, 0)
    if p.n not in (1, 3):
        p = pymupdf.Pixmap(pymupdf.csRGB, p)
    a = np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, :p.width * p.n]
    return a.reshape(p.height, p.width, p.n).copy()


def lum(a) -> np.ndarray:
    if a.shape[2] == 1:
        return a[..., 0].astype(np.float32)
    return a[..., :3].astype(np.float32) @ np.float32([.299, .587, .114])


def chroma(a) -> np.ndarray:
    if a.shape[2] == 1:
        return np.zeros(a.shape[:2], np.int16)
    return a.max(2).astype(np.int16) - a.min(2)


def down(b, f) -> np.ndarray:
    """Mean over f x f blocks (float32)."""
    if f <= 1:
        return b.astype(np.float32)
    h, w = b.shape[0] // f * f, b.shape[1] // f * f
    return b[:h, :w].reshape(h // f, f, w // f, f).mean((1, 3), dtype=np.float32)


def upright(a, turns):
    """The stored array as the reader sees it, when the page shows it turned ``turns``
    quarter turns clockwise."""
    return np.rot90(a, -turns % 4)


def grow(m, n, edge=False):
    """Dilate a boolean image n times (4-neighbours); pixels beyond the image count as
    ``edge``."""
    for _ in range(n):
        p = np.pad(m, 1, constant_values=edge)
        m = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    return m


def shrink(m, n, edge=True):
    return ~grow(~m, n, edge=not edge)


def spread(m, n):
    """Dilate a boolean image n times in place (8-neighbours, no wrap)."""
    for _ in range(n):
        m[:, 1:] |= m[:, :-1].copy()
        m[:, :-1] |= m[:, 1:].copy()
        m[1:] |= m[:-1].copy()
        m[:-1] |= m[1:].copy()
    return m


# ---------------------------------------------------------------- connected components
class Comps:
    """8-connected components of a boolean mask, run based. Arrays indexed by component:
    x0, y0, x1, y1 (exclusive), w, h, area; per run: r (row), s, e (exclusive), lab."""

    def __init__(self, mask):
        H, W = mask.shape
        self.shape = (H, W)
        m = np.zeros((H, W + 2), np.int8)
        m[:, 1:-1] = mask
        d = np.diff(m, axis=1)
        rs, cs = np.nonzero(d == 1)
        _, ce = np.nonzero(d == -1)
        self.r, self.s, self.e = rs, cs, ce
        n = len(rs)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        row_start = np.searchsorted(rs, np.arange(H + 1))
        S, E = cs.tolist(), ce.tolist()
        for y in range(1, H):
            a0, a1 = row_start[y - 1], row_start[y]
            b0, b1 = row_start[y], row_start[y + 1]
            i, j = a0, b0
            while i < a1 and j < b1:
                if S[j] <= E[i] and E[j] >= S[i]:      # overlap or diagonal touch
                    ri, rj = find(i), find(j)
                    if ri != rj:
                        parent[rj] = ri
                if E[i] < E[j]:
                    i += 1
                else:
                    j += 1
        root = np.array([find(i) for i in range(n)], np.int64) if n else np.zeros(0, np.int64)
        uniq, lab = np.unique(root, return_inverse=True)
        self.lab = lab
        k = len(uniq)
        self.n = k
        self.area = np.bincount(lab, weights=(ce - cs), minlength=k).astype(np.int64)
        self.x0 = np.full(k, W, np.int64)
        self.y0 = np.full(k, H, np.int64)
        self.x1 = np.zeros(k, np.int64)
        self.y1 = np.zeros(k, np.int64)
        if n:
            np.minimum.at(self.x0, lab, cs)
            np.maximum.at(self.x1, lab, ce)
            np.minimum.at(self.y0, lab, rs)
            np.maximum.at(self.y1, lab, rs + 1)
        self.w = self.x1 - self.x0
        self.h = self.y1 - self.y0

    def paint(self, out, sel, value=False) -> int:
        """Set the pixels of the selected components (boolean per component) in ``out``."""
        idx = np.flatnonzero(sel[self.lab])
        for i in idx.tolist():
            out[self.r[i], self.s[i]:self.e[i]] = value
        return len(idx)

    def mask(self, sel) -> np.ndarray:
        out = np.zeros(self.shape, bool)
        self.paint(out, sel, True)
        return out


# ---------------------------------------------------------------- skew
def skew(ink, lim=3.0) -> tuple[float, float]:
    """(angle, confidence). Angle in degrees, + = the lines of print need a clockwise turn
    as seen. ``ink``: float or bool array, upright view, about 100-150 dpi. The confidence
    is the sharpest row profile over the median one; (0, 0) for a page with too little
    print to tell."""
    ink = np.asarray(ink, np.float32)
    h, w = ink.shape
    m, n = int(w * .06), int(h * .04)
    a = ink[n:h - n, m:w - m]
    h, w = a.shape
    if a.sum() < h * w * .004:
        return 0., 0.
    ys, xs = np.nonzero(a > .35)
    if len(ys) < 1500:
        return 0., 0.
    if len(ys) > 80000:
        k = np.random.default_rng(0).choice(len(ys), 80000, False)
        ys, xs = ys[k], xs[k]

    def sharpness(t):
        r = ys + np.tan(np.radians(t)) * (xs - w / 2)
        c = np.bincount(np.clip(np.round(r).astype(int) + 60, 0, h + 120),
                        minlength=h + 121).astype(float)
        d = np.diff(c)
        return (d * d).sum()

    coarse = np.arange(-lim, lim + .01, .2)
    s = np.array([sharpness(t) for t in coarse])
    b = coarse[s.argmax()]
    fine = np.arange(b - .25, b + .251, .025)
    g = np.array([sharpness(t) for t in fine])
    g = np.convolve(np.pad(g, 1, "edge"), [.25, .5, .25], "valid")
    return float(fine[g.argmax()]), float(s.max() / np.median(s))


# ---------------------------------------------------------------- content box
def content_box(ink, cell=16, mn=.02, frame=.08):
    """Bounds (x0, y0, x1, y1 in px, to the pixel) of the ink that is page content; None
    for an empty page. Isolated specks do not count (a cell needs inked neighbours), and
    in the outer ``frame`` of the page a cell needs ink in three rows and three columns
    around it, so a lone band along an edge (solid or dashed) does not count either. A
    single line there (running head, page number) is then outside the box too: callers
    must not treat 'outside' alone as a reason to erase."""
    c = down(ink, cell) > mn
    p = np.pad(c, 2)
    h, w = c.shape
    win = np.stack([p[2 + a:2 + a + h, 2 + b:2 + b + w]
                    for a in range(-2, 3) for b in range(-2, 3)]).reshape(5, 5, h, w)
    nb = win[1:4].sum((0, 1))                                   # 3 rows x 5 columns
    rows = win.any(1).sum(0)                                    # rows (of 5) with ink nearby
    cols = win.any(0).sum(0)
    fy, fx = max(1, round(frame * h)), max(1, round(frame * w))
    in_frame = np.ones((h, w), bool)
    in_frame[fy:h - fy, fx:w - fx] = False
    k = c & np.where(in_frame, (rows >= 3) & (cols >= 3), nb >= 4)
    if not k.any():
        return None
    H, W = ink.shape
    big = np.zeros((H, W), bool)             # the ink inside the cells that count, to the pixel
    kk = np.repeat(np.repeat(k, cell, 0), cell, 1)
    big[:kk.shape[0], :kk.shape[1]] = kk[:H, :W]
    m = (np.asarray(ink) > 0) & big
    ys, xs = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
    return (int(xs[0]), int(ys[0]), int(xs[-1] + 1), int(ys[-1] + 1))


# ---------------------------------------------------------------- paper level
def paper_field(L, ok=None, k=16, deg=2):
    """(field, median): smooth paper brightness over the page, a low-order 2-D polynomial
    through the bright blocks, so it cannot follow a shaded cell or a picture. ``L``:
    luminance; ``ok``: pixels that may be paper."""
    H, W = L.shape
    bh, bw = H // k, W // k
    blk = L[:bh * k, :bw * k].reshape(bh, k, bw, k).transpose(0, 2, 1, 3).reshape(bh, bw, k * k)
    g = np.percentile(blk, 80, axis=2)
    if ok is not None:
        okb = ok[:bh * k, :bw * k].reshape(bh, k, bw, k).mean((1, 3)) > .7
    else:
        okb = np.ones((bh, bw), bool)
    yy, xx = np.mgrid[0:bh, 0:bw]
    X = np.stack([(xx / bw - .5) ** i * (yy / bh - .5) ** j
                  for i in range(deg + 1) for j in range(deg + 1 - i)], -1)
    med = np.median(g[okb]) if okb.any() else np.median(g)
    use = okb & (g > med - 40)
    coef = None
    for _ in range(4):
        if use.sum() < 12:
            break
        coef, *_ = np.linalg.lstsq(X[use], g[use], rcond=None)
        fit = X @ coef
        use = okb & (g > fit - 10) & (g < fit + 14)
    if coef is None:
        return np.full((H, W), med, np.float32), float(med)
    Y, Xf = np.mgrid[0:H, 0:W]
    full = np.stack([((Xf + .5) / k / bw - .5) ** i * ((Y + .5) / k / bh - .5) ** j
                     for i in range(deg + 1) for j in range(deg + 1 - i)], -1).astype(np.float32)
    return (full @ coef.astype(np.float32)).astype(np.float32), float(med)


# ---------------------------------------------------------------- codecs
def g4_bytes(white) -> tuple[bytes, str]:
    """(data, DecodeParms): CCITT G4 stream of a boolean image (True = sample 1, white in
    DeviceGray)."""
    im = Image.fromarray(np.where(white, 255, 0).astype(np.uint8)).convert("1", dither=Image.Dither.NONE)
    old = TiffImagePlugin.STRIP_SIZE
    TiffImagePlugin.STRIP_SIZE = 1 << 30
    try:
        b = io.BytesIO()
        im.save(b, "TIFF", compression="group4")
    finally:
        TiffImagePlugin.STRIP_SIZE = old
    t = Image.open(io.BytesIO(b.getvalue()))
    (off,), (cnt,) = t.tag_v2[273], t.tag_v2[279]
    blackis1 = "true" if t.tag_v2.get(262, 0) == 1 else "false"
    w, h = im.size
    return (b.getvalue()[off:off + cnt],
            f"<</K -1/Columns {w}/Rows {h}/BlackIs1 {blackis1}>>")


def jpeg_bytes(a, quality=90, qtables=None, subsampling=0) -> bytes:
    """A JPEG of ``a``: with the given quantisation tables (a scan's own, so untouched
    blocks come back almost as they were), else at ``quality``."""
    im = Image.fromarray(a.squeeze())
    b = io.BytesIO()
    if qtables is not None:
        im.save(b, "JPEG", qtables=qtables, subsampling=subsampling, optimize=True)
    else:
        im.save(b, "JPEG", quality=quality, subsampling=subsampling, optimize=True)
    return b.getvalue()


def png_flate(a) -> tuple[bytes, str]:
    """(data, DecodeParms): Flate stream with PNG predictors (the IDAT data of a PNG)."""
    im = Image.fromarray(a.squeeze())
    b = io.BytesIO()
    im.save(b, "PNG", optimize=True)
    raw = b.getvalue()
    out, i = [], 8
    while i < len(raw):
        n = int.from_bytes(raw[i:i + 4], "big")
        if raw[i + 4:i + 8] == b"IDAT":
            out.append(raw[i + 8:i + 8 + n])
        i += 12 + n
    colors = 1 if im.mode == "L" else 3
    return (b"".join(out),
            f"<</Predictor 15/Colors {colors}/BitsPerComponent 8/Columns {im.width}>>")


def jpx_bytes(a, lossless=True, db=None) -> bytes:
    im = Image.fromarray(a.squeeze())
    b = io.BytesIO()
    if lossless:
        im.save(b, "JPEG2000", irreversible=False, no_jp2=False)
    else:
        im.save(b, "JPEG2000", irreversible=True, quality_mode="dB", quality_layers=[db])
    return b.getvalue()


def put_image(doc, xref, data, w, h, filt, parms=None, cs="/DeviceRGB", bpc=8) -> None:
    """Replace image object ``xref`` in place by an already-encoded stream, in a Device
    colour space."""
    doc.update_object(xref, f"<</Type/XObject/Subtype/Image/Width {w}/Height {h}"
                            f"/BitsPerComponent {bpc}/ColorSpace{cs}>>")
    doc.update_stream(xref, data, compress=False)     # this removes /Filter: set it after
    doc.xref_set_key(xref, "Filter", filt)
    if parms:
        doc.xref_set_key(xref, "DecodeParms", parms)
