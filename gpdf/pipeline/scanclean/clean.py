# SPDX-License-Identifier: AGPL-3.0-or-later
"""Clean a scanned book into a NEW file: dark edges, punch holes, grey paper, skew.

Nothing is resampled. Image streams are replaced in the same objects, so pages,
bookmarks, page labels, metadata and the text layer stay; the deskew is a rotation
wrapped around the page's whole content, so the text layer turns with the picture.

Page kinds (anything else is left as it is and listed):
- 1-bit: one 1-bit image. Dark edges, streaks and dust in the margin go.
- colour: one 8-bit image (JPEG or Flate) whose paper is already white. Only a band
  along each side is touched: the scan's edge strip, and on request the gutter shadow
  and punch holes. A JPEG is re-encoded with its own quantisation tables (same size;
  untouched blocks come back almost as they were), or losslessly on request.
- layered: a background image under a foreground drawn through a 1-bit mask. The
  background's paper goes white through one tone curve; the mask loses its dark edges.

Every run checks itself and writes nothing when a check fails: the page count, page
boxes, rotation, bookmarks, page labels, metadata, links and text are compared with the
source, each 1-bit image is decoded again and compared with what was meant, and the text
layer's words must sit where the turn puts them. The ink under every word of the text
layer is compared before and after, and every piece of ink that was removed without
touching the page border is listed: a word that lost ink, a removed piece the size of a
glyph, or a removed line away from the page edge gives exit code 2, since on a new scan a
rule can take print for an edge (a printed rule or an ornament in the outer margin, clear
of the text, looks like one). Rules that fit one scanner or one binding (a copier mark,
punch-hole places, the binding side) are off unless asked for.
"""

from __future__ import annotations

import io
import json
import math
import re
import shutil
import tempfile
import zlib
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, JpegImagePlugin

from gpdf.pipeline import ocr
from gpdf.pipeline.ocr import OcrError, parse_pages
from gpdf.pipeline.scanclean import colour, layered, onebit
from gpdf.pipeline.scanclean.pixels import (down, g4_bytes, jpeg_bytes, lum, pix, png_flate,
                                           put_image, skew, spread, upright)
from gpdf.pipeline.split import same_file

SCHEMA = 1
MIN_COVER = 0.85            # a scan image covers this share of the page
MAX_PLACED = 3.0            # degrees: an image may be placed this far off a quarter turn
#                             (a spread cut in two is often straightened that way)
STANDARD_DPI = (72, 75, 96, 100, 120, 150, 200, 240, 300, 360, 400, 600)
DPI_SNAP = 0.03             # a measured resolution this close to a standard one is that one
SKEW_CONF = 1.35            # a skew is trusted from this confidence
MAX_TURN = 2.95             # degrees: a larger skew is not a scan skew
INK_LEVEL = 140             # luminance below this is ink on an 8-bit page
WORD = re.compile(r"[^\W_]{2,}")
LOST = 0.15                 # a word that lost this share of its ink is listed
MIN_INK = 20                # px: a word with less ink under it is not judged
MISFIT_PT = 1.0             # a word of the text layer further than this from its turned place
SAMPLE_DPI = 100
SAMPLES = 24                # at most this many sample pages when none are named
LINE_EDGE = 0.03            # a removed line further than this from the page edge is listed
SPECKS = 1e-4               # removed ink under this share of the page's pixels is specks
SHOWN_DPI = 120             # a written page is rendered at this resolution to measure its skew
MORE_CROOKED = 0.1          # degrees: a turned page this much further off than before is listed
LEFT_CROOKED = 0.15         # degrees over the smallest turn: such a page was missed, not left
TILES = (12, 9)             # crops per sheet of removed pieces
HOLES = {"3ring": (1.25 / 11, 5.5 / 11, 9.75 / 11)}      # US letter, holes 4.25 in apart
BINDINGS = ("left", "top", "right", "bottom", "auto")
JPEG_SAME, LOSSLESS = "same", "lossless"


class ScanCleanError(OcrError):
    """A refusal or failure with a message meant for the user."""


@dataclass
class Options:
    dpi: int | None = None          # the scan's resolution; None: measured per page
    deskew: bool = True
    min_turn: float = 0.25          # degrees; a smaller skew is left (a turned image is
    #                                 resampled by the viewer, which softens it slightly)
    edge_lines: bool = False        # 1-bit pages: a second pass and the edge-line rule
    binding: str | None = None      # colour pages: the bound side, or "auto"
    keep_print: bool = False        # colour pages: divide the gutter shadow out, don't wipe
    holes: tuple = ()               # colour pages: hole places along a long side (fractions)
    top_marks: dict = field(default_factory=dict)   # 1-bit pages: {"odd": [lo, hi],
    #                                 "even": [lo, hi]} inches from the left edge
    jpeg: str = JPEG_SAME           # same | lossless | q<quality>

    def check(self) -> "Options":
        if self.dpi is not None and not 30 <= self.dpi <= 2400:
            raise ScanCleanError(f"--dpi {self.dpi} is outside 30-2400")
        if not 0 <= self.min_turn < MAX_TURN:
            raise ScanCleanError(f"--min-turn must be from 0 to under {MAX_TURN}")
        if self.binding not in (None, *BINDINGS):
            raise ScanCleanError(f"binding must be one of {', '.join(BINDINGS)}")
        if self.keep_print and not self.binding:
            raise ScanCleanError("--keep-print needs --binding: the side with the shadow")
        if isinstance(self.holes, str):
            self.holes = parse_holes(self.holes)
        self.holes = tuple(float(v) for v in self.holes)
        if any(not 0 < v < 1 for v in self.holes):
            raise ScanCleanError("hole places are fractions of the edge, between 0 and 1")
        for k, v in self.top_marks.items():
            if k not in ("odd", "even") or len(v) != 2 or not 0 <= v[0] < v[1]:
                raise ScanCleanError('top_marks is {"odd": [from, to], "even": [from, to]} '
                                     "in inches from the left edge")
        if self.jpeg not in (JPEG_SAME, LOSSLESS) and not re.fullmatch(r"q\d{2,3}", self.jpeg):
            raise ScanCleanError("--jpeg is same, lossless or q<quality>, e.g. q90")
        return self


def parse_holes(spec) -> tuple:
    if spec in HOLES:
        return HOLES[spec]
    try:
        return tuple(float(v) for v in str(spec).split(","))
    except ValueError:
        raise ScanCleanError(f"bad --holes {spec!r} (use 3ring, or fractions of the edge "
                             "such as 0.11,0.5,0.89)") from None


def load_profile(path) -> dict:
    """The options a profile file (JSON) sets: any of Options' fields."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ScanCleanError(f"cannot read the profile {path}: {e}") from None
    known = set(Options.__dataclass_fields__)
    if not isinstance(data, dict) or set(data) - known:
        bad = sorted(set(data) - known) if isinstance(data, dict) else "not an object"
        raise ScanCleanError(f"profile {path}: unknown keys {bad} (known: {sorted(known)})")
    return data


def snap_dpi(d) -> int:
    """A measured resolution, as the standard one it is close to (a spread cut in two
    gives halves a few pixels apart)."""
    best = min(STANDARD_DPI, key=lambda s: abs(s - d))
    return best if abs(best - d) <= DPI_SNAP * best else int(d)


# ---------------------------------------------------------------- what a page is
@dataclass
class Scan:
    kind: str                       # 1bit | colour | layered | other
    note: str = ""                  # why a page is 'other'
    xref: int = 0                   # the image (layered: the foreground)
    mask: int = 0                   # layered: the foreground's mask
    background: int = 0             # layered
    turns: int = 0                  # quarter turns clockwise from stored to displayed
    placed: float = 0.0             # degrees clockwise the image is placed beyond that
    info: dict | None = None        # get_image_info entry of ``xref``
    codec: str = ""                 # colour: jpeg | flate


def _key(doc, xref, key) -> str:
    kind, value = doc.xref_get_key(xref, key)
    return "" if kind == "null" else value


def _turns(page, info) -> tuple[int, float] | None:
    """(quarter turns clockwise the page shows the stored image at, degrees clockwise it is
    placed beyond them); None when it is mirrored, sheared or further off than MAX_PLACED."""
    M = pymupdf.Matrix(info["transform"]) * page.rotation_matrix
    o = pymupdf.Point(0, 0) * M
    ex, ey = pymupdf.Point(1, 0) * M - o, pymupdf.Point(0, 1) * M - o
    if abs(ex) == 0 or abs(ey) == 0:
        return None
    angle = math.degrees(math.atan2(ex.y, ex.x))          # clockwise, y runs down
    k = round(angle / 90) % 4
    placed = (angle - 90 * round(angle / 90))
    across = math.degrees(math.atan2(ey.y, ey.x)) - angle  # 90 for an unmirrored, unsheared image
    if abs((across - 90 + 180) % 360 - 180) > 0.1 or abs(placed) > MAX_PLACED:
        return None
    return k, placed


def examine(doc, page) -> Scan:
    """Which kind of scan page this is, with the images to work on."""
    ims = page.get_images(full=True)
    infos = page.get_image_info(xrefs=True)
    if not ims:
        return Scan("other", "no image")
    if len(infos) != len(ims):
        return Scan("other", "an image is drawn more than once or inline")
    by_xref = {i["xref"]: i for i in infos}

    def placed(x):
        info = by_xref.get(x)
        if info is None:
            return None, "image not found on the page"
        if pymupdf.Rect(info["bbox"]).get_area() < MIN_COVER * abs(page.rect.get_area()):
            return None, "the image does not cover the page"
        t = _turns(page, info)
        if t is None:
            return None, "the image is placed at an angle or mirrored"
        return (info, *t), ""

    def plain(x):
        return not (_key(doc, x, "ImageMask") == "true" or _key(doc, x, "Mask"))

    if len(ims) == 1:
        x, smask, _, _, bpc, cs = ims[0][:6]
        got, why = placed(x)
        if not got:
            return Scan("other", why)
        if smask or not plain(x):
            return Scan("other", "a masked image")
        if bpc == 1 and cs == "DeviceGray":
            return Scan("1bit", xref=x, info=got[0], turns=got[1], placed=got[2])
        names = re.findall(r"/(\w+)", _key(doc, x, "Filter"))
        if bpc == 8 and cs in ("DeviceGray", "DeviceRGB") and not _key(doc, x, "Decode"):
            if names in (["DCTDecode"], ["FlateDecode", "DCTDecode"]):
                return Scan("colour", xref=x, info=got[0], turns=got[1], placed=got[2],
                            codec="jpeg")
            if names in ([], ["FlateDecode"]):
                return Scan("colour", xref=x, info=got[0], turns=got[1], placed=got[2],
                            codec="flate")
        return Scan("other", f"one {bpc}-bit {cs} image ({'+'.join(names) or 'raw'}): "
                             "not a kind this cleans")
    if len(ims) == 2 and sum(bool(im[1]) for im in ims) == 1:
        fg, bg = sorted(ims, key=lambda im: not im[1])
        got, why = placed(fg[0])
        gb, whyb = placed(bg[0])
        if not got or not gb:
            return Scan("other", why or whyb)
        if got[1] != gb[1] or abs(got[2] - gb[2]) > 0.01:
            return Scan("other", "the two layers are turned differently")
        mask_bpc = _key(doc, fg[1], "BitsPerComponent")
        if mask_bpc != "1" or bg[4] != 8 or bg[5] not in ("DeviceGray", "DeviceRGB"):
            return Scan("other", "layers of a kind this does not clean")
        return Scan("layered", xref=fg[0], mask=fg[1], background=bg[0], info=got[0],
                    turns=got[1], placed=got[2])
    return Scan("other", f"{len(ims)} images")


# ---------------------------------------------------------------- the words' ink
def words_lost_ink(page, info, before, after) -> tuple[int, list[dict]]:
    """(words judged, those that lost ink). The text layer is a map of where the print is:
    for every word of it with two letters or digits, the ink under its box in the stored
    image ``before`` is compared with ``after`` (both bool, same shape)."""
    words = [w for w in page.get_text("words") if WORD.search(w[4])]
    if not words or before.mean() > .5:
        return 0, []
    H, W = before.shape
    to_unit = ~pymupdf.Matrix(info["transform"])
    gone = before & ~after
    rows, n = [], 0
    box = pymupdf.Rect(info["bbox"])
    for w in words:
        r = pymupdf.Rect(w[:4])
        q = r.quad * to_unit
        xs = [p.x * W for p in (q.ul, q.ur, q.ll, q.lr)]
        ys = [p.y * H for p in (q.ul, q.ur, q.ll, q.lr)]
        x0, x1 = int(max(0, min(xs))), int(min(W, max(xs)))
        y0, y1 = int(max(0, min(ys))), int(min(H, max(ys)))
        if x1 <= x0 or y1 <= y0:
            continue
        n += 1
        total = int(before[y0:y1, x0:x1].sum())
        if total < MIN_INK:
            continue
        lost = int(gone[y0:y1, x0:x1].sum())
        if lost > LOST * total:
            rows.append({"page": page.number + 1, "word": w[4], "lost": round(lost / total, 2),
                         "ink_px": total,
                         "at": [round(((r.x0 + r.x1) / 2 - box.x0) / box.width, 3),
                                round(((r.y0 + r.y1) / 2 - box.y0) / box.height, 3)]})
    return n, rows


# ---------------------------------------------------------------- the turn
def fit_turn(ink_up, angle):
    """(turn, shift right, shift down): keep the print on the page. The turn is clockwise
    in degrees, the shift in pixels of ``ink_up``, after which no ink leaves the page.
    The shift is used first; when the ink is too wide or too tall to fit turned, the turn
    is reduced (to 0 if need be)."""
    h, w = ink_up.shape
    ys, xs = np.nonzero(ink_up > .35)
    if not len(ys):
        return angle, 0., 0.
    cx, cy = w / 2, h / 2
    was_x = max(-xs.min(), xs.max() - (w - 1)) >= 0     # ink at the edge before the turn
    was_y = max(-ys.min(), ys.max() - (h - 1)) >= 0
    for f in (1, .75, .5, .25, 0):
        a = np.radians(angle * f)
        co, si = np.cos(a), np.sin(a)
        xr = cx + (xs - cx) * co - (ys - cy) * si
        yr = cy + (xs - cx) * si + (ys - cy) * co
        lo_x, hi_x, lo_y, hi_y = -xr.min(), xr.max() - (w - 1), -yr.min(), yr.max() - (h - 1)
        if (lo_x + hi_x > 0 and not was_x) or (lo_y + hi_y > 0 and not was_y):
            continue                                    # does not fit even shifted
        if (lo_x + hi_x > 0) or (lo_y + hi_y > 0):      # at the edge before: no clean turn
            continue
        sx = lo_x if lo_x > 0 else (-hi_x if hi_x > 0 else 0.)
        sy = lo_y if lo_y > 0 else (-hi_y if hi_y > 0 else 0.)
        return angle * f, float(sx), float(sy)
    return 0., 0., 0.


def wrap_turn(doc, page, centre, angle_cw, shift=(0., 0.)) -> None:
    """Turn the whole page content clockwise (as seen) by ``angle_cw`` degrees about
    ``centre`` (a point of the unrotated page, as PyMuPDF gives it), then move it by
    ``shift`` (points right, points down, as seen)."""
    if not page.is_wrapped:
        page.wrap_contents()
    th = np.radians(-angle_cw)
    co, si = float(np.cos(th)), float(np.sin(th))
    cb, mb = page.cropbox, page.mediabox
    cx, cy = centre.x + cb.x0, mb.y1 - cb.y0 - centre.y           # in PDF space
    sx, sy = shift
    tx, ty = {0: (sx, -sy), 90: (sy, sx), 180: (-sx, sy), 270: (-sy, -sx)}[page.rotation % 360]
    pre = (f"q {co:.7f} {si:.7f} {-si:.7f} {co:.7f} {cx - co * cx + si * cy + tx:.4f} "
           f"{cy - si * cx - co * cy + ty:.4f} cm\n")
    a, b = doc.get_new_xref(), doc.get_new_xref()
    doc.update_object(a, "<<>>")
    doc.update_stream(a, pre.encode())
    doc.update_object(b, "<<>>")
    doc.update_stream(b, b"\nQ\n")
    old = page.get_contents()
    doc.xref_set_key(page.xref, "Contents",
                     "[" + " ".join(f"{x} 0 R" for x in [a, *old, b]) + "]")


def net_turn(angle, placed, fit, min_turn) -> float:
    """The turn to give a page whose stored print is skewed by ``angle``, is placed
    ``placed`` degrees off and can be turned to ``fit`` of its skew without ink leaving the
    page: ``fit - placed``, unless that leaves the page as crooked as it is (after the turn
    the print stands ``angle - fit`` off; now it stands ``angle - placed`` off) or is
    smaller than ``min_turn``."""
    use = fit - placed
    if abs(angle - fit) >= abs(angle - placed) or abs(use) < min_turn:
        return 0.
    return use


def turn_page(doc, page, scan, ink_up, opts, row) -> None:
    """Measure the skew of ``ink_up`` (the stored print, upright, about 120 dpi) and turn
    the page. An image placed at a small angle is already shown turned by it: the page
    needs the skew of the stored print less that angle, after which the stored print
    stands turned by its own skew on the page."""
    angle, conf = skew(ink_up)
    row.update(skew=round(angle, 3), skew_conf=round(conf, 2))
    if scan.placed:
        row["placed_at"] = round(scan.placed, 3)
    need = angle - scan.placed
    use = need if conf >= SKEW_CONF and opts.min_turn <= abs(need) < MAX_TURN else 0.
    if use and (page.get_links() or page.first_annot or page.first_widget):
        row["not_turned"] = "the page has links or notes, which would stay behind"
        use = 0.
    if use and (page.mediabox.x0 or page.mediabox.y0):
        row["not_turned"] = "an unusual page box"
        use = 0.
    if use:
        fit, sx, sy = fit_turn(ink_up, angle)
        shown = pymupdf.Rect(scan.info["bbox"]) * page.rotation_matrix
        k = shown.width / ink_up.shape[1]              # points per pixel of the upright view
        if fit != angle:
            row["turn_wanted"] = round(use, 3)
        if sx or sy:
            row["shift_pt"] = [round(sx * k, 2), round(sy * k, 2)]
        use = net_turn(angle, scan.placed, fit, opts.min_turn)
        if use:
            box = pymupdf.Rect(scan.info["bbox"])
            wrap_turn(doc, page, (box.tl + box.br) / 2, use, (sx * k, sy * k))
        else:
            row["not_turned"] = "the print would leave the page"
    row["turned"] = round(use, 3)


# ---------------------------------------------------------------- one page
def _stream_bytes(doc, page) -> int:
    seen, n = set(), 0
    for im in page.get_images(full=True):
        for x in (im[0], im[1]):
            if x and x not in seen:
                seen.add(x)
                n += len(doc.xref_stream_raw(x))
    return n


def _put_1bit(doc, xref, ink, white_is_ink=False, what="image", encoded=None) -> None:
    """Write the 1-bit image ``xref`` as CCITT G4 and read it back."""
    data, parms = encoded or g4_bytes(ink if white_is_ink else ~ink)
    put_image(doc, xref, data, ink.shape[1], ink.shape[0], "/CCITTFaxDecode", parms,
              "/DeviceGray", 1)
    back = pix(doc, xref)[..., 0]
    if not np.array_equal((back > 127) if white_is_ink else (back < 128), ink):
        raise ScanCleanError(f"the rewritten {what} does not decode to what was meant")


def _clean_1bit(doc, page, scan, dpi, opts, row):
    scale = dpi / 200
    b = pix(doc, scan.xref)[..., 0] < 128
    mark = opts.top_marks.get("odd" if page.number % 2 == 0 else "even")
    mark = (round(mark[0] * dpi), round(mark[1] * dpi)) if mark else None
    sideways = scan.turns % 2 == 1
    clean = onebit.edge_clean_more if opts.edge_lines else onebit.edge_clean
    out, info = clean(b, scale, mark, sideways)
    row.update(info)
    if not np.array_equal(out, b):
        encoded = g4_bytes(~out)
        gone = int(b.sum() - out.sum())
        if gone < SPECKS * b.size and len(encoded[0]) > len(doc.xref_stream_raw(scan.xref)):
            # a few specks, and the image is stored more tightly than G4 would store it
            row["not_rewritten"] = f"only specks ({gone} px), and the page would get larger"
            out = b
        else:
            _put_1bit(doc, scan.xref, out, encoded=encoded)
    if "skipped" not in info:
        row["edge_residue_px"] = onebit.edge_residue(out, scale, sideways)
        row["removed_pieces"] = onebit.removed_pieces(b, out, scale)
    return b, out, out


def _jpeg(doc, xref) -> bytes:
    raw = doc.xref_stream_raw(xref)
    return zlib.decompress(raw) if "FlateDecode" in _key(doc, xref, "Filter") else raw


def _clean_colour(doc, page, scan, dpi, opts, row):
    x = scan.xref
    src = None
    if scan.codec == "jpeg":
        src = Image.open(io.BytesIO(_jpeg(doc, x)))
        if src.mode not in ("L", "RGB"):
            row.update(kind="other", note=f"a {src.mode} JPEG: left as it is")
            return None
        a = np.asarray(src)
        a = a[..., None] if a.ndim == 2 else a
    else:
        a = pix(doc, x)
    binding = opts.binding
    if binding == "auto":            # ring-bound sheets: left when upright, top when landscape
        h, w = upright(a, scan.turns).shape[:2]
        binding = "left" if h >= w else "top"
    new, info = colour.clean_edges(a, scan.turns, dpi / 150, binding, opts.holes,
                                   keep_print=opts.keep_print)
    row.update(info)
    if new is not None:
        h, w, n = a.shape
        if src is not None and opts.jpeg != LOSSLESS:
            if opts.jpeg == JPEG_SAME:
                data = jpeg_bytes(new, qtables=src.quantization,
                                  subsampling=JpegImagePlugin.get_sampling(src))
            else:
                data = jpeg_bytes(new, quality=int(opts.jpeg[1:]))
            doc.update_stream(x, data, compress=False)      # the object's other keys stay
            doc.xref_set_key(x, "Filter", "/DCTDecode")
            doc.xref_set_key(x, "DecodeParms", "null")
            row["codec"] = "jpeg, its own tables" if opts.jpeg == JPEG_SAME else opts.jpeg
        else:
            data, parms = png_flate(new)
            put_image(doc, x, data, w, h, "/FlateDecode", parms,
                      "/DeviceGray" if n == 1 else "/DeviceRGB")
            row["codec"] = "flate"
        back = pix(doc, x)
        if back.shape != a.shape:
            raise ScanCleanError(f"p. {page.number + 1}: the rewritten image changed shape")
        keep = ~(new != a).any(2)
        d = np.abs(back.astype(int) - a.astype(int)).max(2)
        row["untouched_mean_err"] = round(float(d[keep].mean()), 3)
        row["untouched_p999_err"] = int(np.percentile(d[keep], 99.9))
    else:
        new = a
    before, after = lum(a) < INK_LEVEL, lum(new) < INK_LEVEL
    return before, after, after.astype(np.float32)


def _clean_layered(doc, page, scan, dpi, opts, row):
    alpha = pix(doc, scan.mask)[..., 0] > 127
    out, info = onebit.edge_clean(alpha, dpi / 200, sideways=scan.turns % 2 == 1)
    row["mask"] = info
    bg = pix(doc, scan.background)
    if bg.shape[2] == 1:
        bg = np.repeat(bg, 3, 2)
    f = max(1, round(alpha.shape[1] / bg.shape[1]))
    erased = None
    if not np.array_equal(out, alpha):
        d = down(alpha & ~out, f) > 0
        erased = np.zeros(bg.shape[:2], bool)
        erased[:d.shape[0], :d.shape[1]] = d[:bg.shape[0], :bg.shape[1]]
        spread(erased, 2)
    new, binfo = layered.whiten_background(bg, erased)
    row["background"] = binfo
    if new is None:
        row["skipped"] = binfo["skipped"]
        return alpha, alpha, alpha
    if not np.array_equal(out, alpha):
        _put_1bit(doc, scan.mask, out, white_is_ink=True, what="mask")
    old_len = len(doc.xref_stream_raw(scan.background))
    codec, data, parms, n = layered.encode_background(new, old_len)
    put_image(doc, scan.background, data, new.shape[1], new.shape[0],
              "/FlateDecode" if codec == "flate" else "/JPXDecode", parms,
              "/DeviceGray" if n == 1 else "/DeviceRGB")
    binfo["codec"] = codec
    row["removed_pieces"] = onebit.removed_pieces(alpha, out, dpi / 200)
    return alpha, out, out


CLEANERS = {"1bit": _clean_1bit, "colour": _clean_colour, "layered": _clean_layered}


def clean_page(doc, page, opts) -> dict:
    """Clean one page of the open ``doc`` in place; its row of the report."""
    scan = examine(doc, page)
    row = {"page": page.number + 1, "kind": scan.kind, "rotation": page.rotation,
           "bytes_before": _stream_bytes(doc, page)}
    if scan.kind == "other":
        row["note"] = scan.note
        row["bytes_after"] = row["bytes_before"]
        return row
    dpi = opts.dpi or snap_dpi(ocr.source_dpi(page))
    row["dpi"] = dpi
    got = CLEANERS[scan.kind](doc, page, scan, dpi, opts, row)
    if got is not None:
        before, after, ink = got
        row["words"], row["words_lost_ink"] = words_lost_ink(page, scan.info, before, after)
        if opts.deskew and "skipped" not in row:
            ink_up = down(upright(ink, scan.turns), max(1, round(dpi / 120)))
            turn_page(doc, page, scan, ink_up, opts, row)
    row["bytes_after"] = _stream_bytes(doc, page)
    return row


# ---------------------------------------------------------------- checks on the written file
def _toc(doc):
    return [(lvl, title, page, d.get("to"), d.get("page"))
            for lvl, title, page, d in doc.get_toc(simple=False)]


def _misfit(before, after, box) -> float:
    """The largest distance (points) between a word of the text layer and where one turn
    and shift of the whole page puts it."""
    if len(before) != len(after) or not before:
        return 0.0
    cx, cy = box.width / 2, box.height / 2
    P = [(((w[0] + w[2]) / 2 - cx, (w[1] + w[3]) / 2 - cy),
          ((v[0] + v[2]) / 2 - cx, (v[1] + v[3]) / 2 - cy)) for w, v in zip(before, after)]
    mx, my = sum(p[0][0] for p in P) / len(P), sum(p[0][1] for p in P) / len(P)
    mu, mv = sum(p[1][0] for p in P) / len(P), sum(p[1][1] for p in P) / len(P)
    P = [((x - mx, y - my), (u - mu, v - mv)) for (x, y), (u, v) in P]
    num = sum(x * v - y * u for (x, y), (u, v) in P)
    den = sum(x * u + y * v for (x, y), (u, v) in P)
    th = math.atan2(num, den)
    c, s = math.cos(th), math.sin(th)
    return max(math.hypot(c * x - s * y - u, s * x + c * y - v) for (x, y), (u, v) in P)


def compare(src, new) -> dict:
    """What the cleaned file ``new`` must share with ``src`` (both open). Raises
    ScanCleanError with every difference; returns the word-position misfit and the marks
    of the old text layer that the turn moved off the page."""
    bad = []
    if len(new) != len(src):
        raise ScanCleanError(f"the cleaned file has {len(new)} pages, the source {len(src)}")
    if _toc(src) != _toc(new):
        bad.append("bookmarks differ")
    if src.get_page_labels() != new.get_page_labels():
        bad.append("page labels differ")
    meta = [k for k, v in (src.metadata or {}).items()
            if k != "format" and (new.metadata or {}).get(k) != v]
    if meta:
        bad.append(f"metadata differs ({', '.join(meta)})")
    worst, off_page, text_pages = 0.0, [], []
    for i in range(len(src)):
        pb, pa = src[i], new[i]
        if pb.rect != pa.rect or pb.rotation != pa.rotation or pb.mediabox != pa.mediabox:
            bad.append(f"p. {i + 1}: page box or rotation changed")
        if len(pb.get_links()) != len(pa.get_links()):
            bad.append(f"p. {i + 1}: links changed")
        if len(pb.get_images()) != len(pa.get_images()):
            bad.append(f"p. {i + 1}: image count changed")
        wb, wa = pb.get_text("words"), pa.get_text("words")
        if [w[4] for w in wb] != [w[4] for w in wa]:
            # a mark of the old layer read from the page edge can leave the page with the turn
            lost = Counter(w[4] for w in wb) - Counter(w[4] for w in wa)
            gained = Counter(w[4] for w in wa) - Counter(w[4] for w in wb)
            if gained or any(len(k) > 2 or (k.isalnum() and len(k) > 1) for k in lost):
                text_pages.append(i + 1)
            else:
                off_page.append({"page": i + 1, "marks": sorted(lost.elements())})
        worst = max(worst, _misfit(wb, wa, pb.mediabox))
    if text_pages:
        bad.append(f"the text differs on p. {_short(text_pages)}")
    if worst > MISFIT_PT:
        bad.append(f"words of the text layer are up to {worst:.1f} pt from where the turn "
                   "puts them")
    if bad:
        raise ScanCleanError("the cleaned file failed its check, nothing written: "
                             + "; ".join(bad))
    return {"word_misfit_pt": round(worst, 2), "marks_off_page": off_page}


def shown_skews(new, rows, min_turn) -> dict:
    """The skew of every cleaned page as a reader sees it, measured on a rendering of the
    written file ``new`` (the turn is taken from the stored print; an image placed at an
    angle, a rotated page or a mistake in the turn only shows here). Each row gets
    ``shown_skew`` and ``shown_conf``. Returns the turned pages that stand further off
    than before their turn (the skew before is the skew after plus the turn), the other
    pages still more than ``min_turn`` off for no reason the row gives, and those of them
    that are ``LEFT_CROOKED`` or more over it: the measure on the stored picture and the one
    on the rendering differ by a tenth or two of a degree, so a page just over ``min_turn``
    here was under it there, but one well over it should have been turned."""
    more, still = [], []
    limit = round(min_turn + LEFT_CROOKED, 3)
    for r in rows:
        if r["kind"] == "other" or r.get("skipped"):
            continue
        p = new[r["page"] - 1].get_pixmap(dpi=SHOWN_DPI, colorspace=pymupdf.csGRAY, alpha=False)
        grey = np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, :p.width]
        angle, conf = skew(grey < 128)
        angle = round(angle, 3)                        # the steps of the measure, as reported
        r.update(shown_skew=angle, shown_conf=round(conf, 2))
        if conf < SKEW_CONF:
            continue
        before = round(angle + r.get("turned", 0.), 3)
        if r.get("turned") and abs(angle) - abs(before) > MORE_CROOKED:
            more.append({"page": r["page"], "before": before, "after": angle})
        elif abs(angle) > min_turn and not r.get("not_turned"):
            still.append({"page": r["page"], "skew": angle})
    return {"more_crooked": more, "still_crooked": still,
            "left_crooked": [r for r in still if abs(r["skew"]) >= limit]}


def _short(nums, k=12) -> str:
    return ", ".join(map(str, nums[:k])) + (f" and {len(nums) - k} more" if len(nums) > k else "")


# ---------------------------------------------------------------- samples
def _render(page):
    p = page.get_pixmap(dpi=SAMPLE_DPI, colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombuffer("RGB", (p.width, p.height), p.samples, "raw", "RGB", p.stride, 1)


def write_samples(src, new, pages, folder) -> list[str]:
    """Before | after pictures of the 1-based ``pages`` (both documents open), as
    pNNNN.png in ``folder``."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for n in pages:
        a, b = _render(src[n - 1]), _render(new[n - 1])
        sheet = Image.new("RGB", (a.width + b.width + 12, max(a.height, b.height)), (90, 90, 90))
        sheet.paste(a, (0, 0))
        sheet.paste(b, (a.width + 12, 0))
        name = f"p{n:04d}.png"
        sheet.save(folder / name, optimize=True)
        names.append(name)
    return names


def worth_a_look(piece) -> bool:
    """A removed piece that may be print: glyph-sized, or a line away from the page edge."""
    return piece["kind"] == onebit.MARK or piece["from_edge"] > LINE_EDGE


def write_pieces(src, new, rows, folder) -> list[str]:
    """Sheets (removed-pieces-N.png in ``folder``) of every removed piece worth a look:
    the cleaned page around it in black, what was removed in red, with its page number
    and place. ``src`` and ``new`` are the open documents."""
    from PIL import ImageDraw

    tiles = []
    for r in rows:
        pieces = [p for p in r.get("removed_pieces", []) if worth_a_look(p)]
        if not pieces:
            continue
        i = r["page"] - 1
        sb, sa = examine(src, src[i]), examine(new, new[i])
        xb, xa = (sb.mask or sb.xref), (sa.mask or sa.xref)
        if not xb or not xa:
            continue
        B, A = pix(src, xb)[..., 0], pix(new, xa)[..., 0]
        B, A = ((B > 127), (A > 127)) if sb.mask else ((B < 128), (A < 128))
        if B.shape != A.shape:
            continue
        H, W = B.shape
        for p in pieces:
            x0, y0, x1, y1 = p["box"]
            x0, y0, x1, y1 = max(0, x0 - 40), max(0, y0 - 20), min(W, x1 + 40), min(H, y1 + 20)
            im = np.full((y1 - y0, x1 - x0, 3), 255, np.uint8)
            im[A[y0:y1, x0:x1]] = 0
            im[(B & ~A)[y0:y1, x0:x1]] = (255, 0, 0)
            tile = Image.fromarray(im)
            tile.thumbnail((150, 90))
            tiles.append((f"p{r['page']} {p['at'][0]:.2f},{p['at'][1]:.2f}", tile))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    cols, per = TILES[0], TILES[0] * TILES[1]
    names = []
    for s in range(0, len(tiles), per):
        sheet = Image.new("RGB", (cols * 156, TILES[1] * 112), (200, 210, 235))
        draw = ImageDraw.Draw(sheet)
        for j, (label, tile) in enumerate(tiles[s:s + per]):
            x, y = (j % cols) * 156 + 3, (j // cols) * 112 + 16
            sheet.paste(tile, (x, y))
            draw.text((x, y - 14), label, fill=(0, 0, 160))
        names.append(f"removed-pieces-{s // per + 1}.png")
        sheet.save(folder / names[-1], optimize=True)
    return names


def pick_samples(rows) -> list[int]:
    """Pages to show when none are named: every page with a word that lost ink, then the
    pages that lost the most ink and a turned page, SAMPLES at most."""
    def removed(r):
        return (r.get("removed_px", 0) + r.get("changed_px", 0)
                + r.get("mask", {}).get("removed_px", 0))

    lost = [r["page"] for r in rows if r.get("words_lost_ink")]
    most = [r["page"] for r in sorted(rows, key=removed, reverse=True)[:3] if removed(r)]
    turned = [r["page"] for r in rows if r.get("turned")][:1]
    return sorted(dict.fromkeys(lost + most + turned))[:SAMPLES]


# ---------------------------------------------------------------- the document
def summarise(rows) -> dict:
    kinds = Counter(r["kind"] for r in rows)
    lost = [w for r in rows for w in r.get("words_lost_ink", [])]
    return {
        "kinds": dict(kinds),
        "left_as_is": [{"page": r["page"], "why": r.get("note") or r.get("skipped")}
                       for r in rows if r["kind"] == "other" or r.get("skipped")],
        "changed": [r["page"] for r in rows if r["bytes_after"] != r["bytes_before"]
                    or r.get("turned")],
        "turned": [r["page"] for r in rows if r.get("turned")],
        "not_turned": [{"page": r["page"], "why": r["not_turned"]}
                       for r in rows if r.get("not_turned")],
        "not_rewritten": [r["page"] for r in rows if r.get("not_rewritten")],
        "words_checked": sum(r.get("words", 0) for r in rows),
        "words_lost_ink": lost,
        "removed_marks": [{"page": r["page"], **p} for r in rows
                          for p in r.get("removed_pieces", []) if p["kind"] == onebit.MARK],
        "removed_lines_off_edge": [{"page": r["page"], **p} for r in rows
                                   for p in r.get("removed_pieces", [])
                                   if p["kind"] == onebit.LINE and worth_a_look(p)],
        "wiped_marks": [{"page": r["page"], "marks": r["wiped_marks"]}
                        for r in rows if r.get("wiped_marks")],
        "edge_residue": [{"page": r["page"], "px": r["edge_residue_px"]}
                         for r in rows if r.get("edge_residue_px")],
        "bytes_before": sum(r["bytes_before"] for r in rows),
        "bytes_after": sum(r["bytes_after"] for r in rows),
    }


def clean_document(src, out=None, opts=None, pages=None, force=False, samples=None,
                   sample_pages=None, progress=None) -> dict:
    """Clean ``src`` into ``out`` (never the source) and return the report. Without
    ``out`` nothing but the report and the samples is written. ``pages``: a 1-based range
    to clean (the others are copied as they are); ``samples``: a folder for before/after
    pictures of ``sample_pages`` (a range; by default the pages most worth a look)."""
    src = Path(src)
    opts = (opts or Options()).check()
    if not src.is_file():
        raise ScanCleanError(f"no such file: {src}")
    if out is not None:
        out = Path(out)
        if same_file(src, out):
            raise ScanCleanError("the output must be a different file from the source")
        if out.exists() and not force:
            raise ScanCleanError(f"{out} already exists (pass --force to replace it)")
    try:
        doc = pymupdf.open(src)
    except Exception as e:
        raise ScanCleanError(f"cannot open {src}: {e}") from None
    tmpdir = tempfile.mkdtemp(prefix="gpdf-clean-")
    try:
        if not doc.is_pdf or doc.needs_pass:
            raise ScanCleanError(f"{src} is not a PDF" if not doc.is_pdf
                                 else f"{src} is password-protected")
        selected = parse_pages(pages, len(doc))
        shown = parse_pages(sample_pages, len(doc)) if sample_pages else None
        rows = []
        for k, i in enumerate(selected):
            rows.append(clean_page(doc, doc[i], opts))
            if progress:
                progress(k + 1, len(selected))
        report = {"schema": SCHEMA, "source": str(src), "output": str(out) if out else None,
                  "options": asdict(opts), "pages_total": len(doc), "summary": summarise(rows),
                  "pages": rows}

        def check(tmp):
            with pymupdf.open(src) as ref, pymupdf.open(tmp) as new:
                report["summary"].update(compare(ref, new))
                report["summary"].update(shown_skews(new, rows, opts.min_turn) if opts.deskew
                                         else {"more_crooked": [], "still_crooked": [],
                                               "left_crooked": []})
                if samples:
                    which = [n + 1 for n in shown] if shown is not None else pick_samples(rows)
                    report["samples"] = {"folder": str(samples), "pages": which,
                                         "files": write_samples(ref, new, which, samples),
                                         "pieces": write_pieces(ref, new, rows, samples)}

        target = out or Path(tmpdir) / "cleaned.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        ocr.save(doc, target, check=check)
        if out:
            report["size_before"], report["size_after"] = src.stat().st_size, out.stat().st_size
    finally:
        doc.close()
        shutil.rmtree(tmpdir, ignore_errors=True)
    return report


PRINT = ("words_lost_ink", "removed_marks", "removed_lines_off_edge", "wiped_marks")
LOOK = (*PRINT, "more_crooked", "left_crooked")


def exit_code(report) -> int:
    """0 ok; 2 written, but something that may be print was removed (words of the text
    layer lost ink, or a glyph-sized piece or a line away from the edge went), a turn left
    a page more crooked than it was, or a page is still well over the smallest turn."""
    return 2 if any(report["summary"][k] for k in LOOK) else 0
