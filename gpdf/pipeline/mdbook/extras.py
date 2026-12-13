# SPDX-License-Identifier: AGPL-3.0-or-later
"""Text a math-export page left out, found in the PDF's text layer, for appending under a label.

1. The page's own 'banner' drops (lines repeated across pages; in manuals they are form
   labels: TEAM MEMBER/TITLE/DATE, PART NUMBER / REV, ...), restored as the engine read them.
2. Text-layer sentences missing from the page (under half their word triples on it or on the
   neighbouring pages) that are a figure/table caption or read as prose: MIN_WORDS or more
   words (3 after another missing sentence), ending a sentence, few stray symbols or numbers
   (prose on a page the engine read as one figure, a sentence or list item it skipped), and
   that Tesseract reads on the rendered page: a layer can hold covered text that is not
   printed. Diagram, chart and equation text is not added: figures stay caption + marker, and
   OCR of diagram labels is mostly noise.
Running heads and feet (the engine's own running_head/running_foot drops) and garbled blocks
are never added. On a page whose layer came from OCR, a block mostly of words found nowhere in
the book's conversion is scanner junk and is skipped.
"""

from __future__ import annotations

import collections
import html
import re
import tempfile
import unicodedata
from pathlib import Path

import pymupdf

from gpdf.pipeline import tesseract
from gpdf.pipeline.mathocr.textlayer import classify_text

WORD = re.compile(r"[^\W\d_]{3,}")
MISSING = 0.5     # a block is missing when under half its words are on the page
MIN_WORDS = 8     # a restored block needs this many words
JUNK = re.compile(r"[|\[\]{}~_=<>»«•®©]")
VOCAB = 0.85      # OCR'd layer: share of a block's tokens that are numbers or words the book uses
TOKEN = re.compile(r"^\W*([^\W_]+(?:['’-][^\W_]+)*)\W*$")


def tokens_known(text, vocab):
    """Share of whitespace tokens that are numbers or words found elsewhere in the book
    (any length, so OCR debris like 'ie po Me Ci' counts against the block)."""
    toks = text.split()
    good = 0
    for t in toks:
        if re.fullmatch(r"\W*\d[\d.,:/–-]*\W*", t):     # 4.4-1, 1,000, 3/4
            good += 1
            continue
        m = TOKEN.match(t)
        if m and (m.group(1).isdigit() or m.group(1).lower() in vocab):
            good += 1
    return good / len(toks) if toks else 0.0


def vocab_of(t):
    """Every word of a text, any length, lowercased: the book's vocabulary."""
    return set(re.findall(r"[^\W\d_]+", t.lower()))


CAPTION = re.compile(r"^(figure|fig\.|table|exhibit|chart|figura|tabla)\s+[\dIVXA-H][\w.\-]*", re.I)


def pairs(t):
    """Consecutive word pairs: a block is on the page only if its phrasing is, not just its
    common words."""
    w = WORD.findall(t.lower())
    return collections.Counter(zip(w, w[1:]))


def words(t):
    return collections.Counter(WORD.findall(t.lower()))


SENT = re.compile(r"(?<=[.?!])(?<!\b[A-Z]\.)\s+(?=[(\"“‘'A-ZÁÉÍÓÚÑ¿¡])")
ALL = re.compile(r"[^\W_]{3,}")   # 1-2 character tokens skipped: math symbols (rb, T0) differ
SEEN = 0.5        # share of a sentence's word triples Tesseract finds on the page image
WORDS_PRESENT = 0.8   # OCR'd page: a sentence with this share of its words on the page is a
                      # table read across its rows, not restored
NUMS = 0.2        # index lines and tables (mostly numbers) are not restored as prose


SPACED = re.compile(r"^[■□▪]?\s*([A-Z]{1,2}(?: [A-Z]{1,2}){2,}) ((?:\d ?(?:\. ?)?)*\d)\b")


def unspace(t):
    """Letter-spaced caption labels (a publisher's house style):
    '■F I G U R E 1 0 . 2 7' -> 'FIGURE 10.27'."""
    def fix(m):
        word = m.group(1).replace(" ", "")
        if word not in ("FIGURE", "TABLE", "EXHIBIT", "CHART", "FIGURA", "TABLA"):
            return m.group(0)
        return word + " " + m.group(2).replace(" ", "")
    return SPACED.sub(fix, t)


def norm(t, keep=""):
    """Ligatures (ﬁ) to letters, line-end hyphens rejoined: 'in- ventory' -> 'inventory'
    (keep=" " gives 'assignable- cause' -> 'assignable cause' for a real hyphen)."""
    t = unicodedata.normalize("NFKC", html.unescape(re.sub(r"</?[A-Za-z][^<>\n]*>", " ", t)))
    return re.sub(r"(\w)[-\u00ad]\s+(\w)", r"\1" + keep + r"\2", t)


def triples(t, keep=""):
    w = ALL.findall(norm(t, keep).lower())
    if len(w) < 3:
        return collections.Counter([tuple(w)]) if w else collections.Counter()
    return collections.Counter(zip(w, w[1:], w[2:]))


def squash(t):
    """Letters and digits only: glued words ('InspectionMethod') still match."""
    return re.sub(r"[\W_]+", "", norm(t).lower())


def chunks_found(t, flat):
    """Share of the sentence's 4-word runs found, spaces ignored, in the flattened page."""
    w = [x for x in re.split(r"\s+", norm(t)) if squash(x)]
    runs = [squash(" ".join(w[i:i + 4])) for i in range(0, max(1, len(w) - 3), 2)]
    runs = [r for r in runs if len(r) >= 8]
    return sum(r in flat for r in runs) / len(runs) if runs else 1.0


MATH = re.compile(r"\\\((.*?)\\\)|\$\$(.*?)\$\$", re.S)


def math_variants(md):
    """The page with its LaTeX as a text layer holds it: formulas left out (symbol fonts the
    layer lacks) or glued to their letters and digits (ARL_0 -> ARL0)."""
    def glue(m):
        x = re.sub(r"\\[A-Za-z]+", " ", m.group(1) or m.group(2) or "")
        return " " + re.sub(r"[^A-Za-z0-9]+", "", x) + " "
    def symbol(m):                       # Symbol-font layers spell beta_11 as 'b11'
        x = re.sub(r"\\([A-Za-z]+)", lambda g: SYMBOL.get(g.group(1).lower(), " "),
                   m.group(1) or m.group(2) or "")
        return " " + re.sub(r"[^A-Za-z0-9]+", "", x) + " "
    return MATH.sub(" ", md) + "\n" + MATH.sub(glue, md) + "\n" + MATH.sub(symbol, md)


SYMBOL = {"alpha": "a", "beta": "b", "chi": "c", "delta": "d", "epsilon": "e", "varepsilon": "e",
          "phi": "f", "varphi": "j", "gamma": "g", "eta": "h", "iota": "i", "kappa": "k",
          "lambda": "l", "mu": "m", "nu": "n", "pi": "p", "theta": "q", "rho": "r", "sigma": "s",
          "tau": "t", "upsilon": "u", "omega": "w", "xi": "x", "psi": "y", "zeta": "z"}


def tidy(t, vocab):
    """Line-end hyphens in restored text: 'impend- ing' -> 'impending' when the book has the
    joined word, else 'line-width'."""
    def fix(m):
        a, b = m.group(1), m.group(2)
        return a + b if vocab and (a + b).lower() in vocab else a + "-" + b
    return re.sub(r"([^\W\d_]+)- ([^\W\d_]+)", fix, t)


def share(t, have):
    best = 0.0
    for keep in ("", " "):
        tt = triples(t, keep)
        n = sum(tt.values())
        if not n:
            return 1.0
        best = max(best, sum((tt & have).values()) / n)
    return best


def prose_ok(text, vocab, ocr_layer, heads, min_words=MIN_WORDS):
    """A sentence or block that reads as book prose (or a caption), not diagram or table text."""
    w = words(text)
    n = sum(w.values())
    toks = text.split()
    caption = bool(CAPTION.match(text)) and n >= 2
    if not caption and (n < min_words or not re.search(r"[.?!:][\"”’)]?$", text)
                        or len(JUNK.findall(text)) > len(text) / 60):
        return False
    if ("|" in text and not caption) or re.search(r"\.{3,}|(?:\s\.){3,}|\.\.\s*$", text):
        return False             # table row read across, contents line with leaders
    caps = [t for t in toks if re.search(r"[^\W\d_]{2,}", t)]
    if not caption and caps and sum(t.isupper() for t in caps) > 0.5 * len(caps):
        return False             # form labels (ORGANIZATION: PART NUMBER: ...)
    if toks and sum(bool(re.fullmatch(r"\W*[\d.,–-]+\W*", t)) for t in toks) > NUMS * len(toks):
        return False
    if classify_text(text, min_chars=1)["class"] == "garbled":
        return False
    if sum((w & heads).values()) >= 0.5 * n:
        return False
    if ocr_layer and vocab is not None and tokens_known(text, vocab) < VOCAB:
        return False
    return True


def page_extras(page, md_text, flags, vocab=None, ocr_layer=False, context="", seen=None,
                rejected=None, clean=False, trusted=False):
    """(banner lines restored, text-layer passages added, page recall before either).

    A passage is a text-layer sentence (or caption) whose wording is missing from the page's
    conversion and from the neighbouring pages' (a paragraph running over a page break), and
    that Tesseract reads on the rendered page. Consecutive missing sentences of one layer block
    are restored together. Sentences found in the layer but not on the image are put in
    `rejected` (hidden text). `seen(page)` gives the word triples Tesseract reads on the
    rendered page (an ImageText); it is needed only when `trusted` is false."""
    drops = [x for x in flags if x.get("type") == "dropped"]
    heads = words(" ".join(x.get("text", "") for x in drops
                           if x.get("what") in ("running_head", "running_foot")))
    have = words(md_text)
    layer = page.get_text("blocks", sort=True)
    base = words(" ".join(b[4] for b in layer if b[6] == 0)) - heads
    nb = sum(base.values())
    recall = sum((base & have).values()) / nb if nb else 1.0
    banners = []
    for x in drops:
        if x.get("what") != "banner":
            continue
        t = " ".join(x.get("text", "").split())
        w = words(t)
        if w and sum((w & have).values()) < sum(w.values()):
            banners.append(t)
            have = have + w
    have_t = triples(md_text + "\n" + "\n".join(banners)) + triples(math_variants(md_text))
    near_t = have_t + triples(context)
    have_w = words(norm(md_text + "\n" + "\n".join(banners)))
    flat = squash(md_text + "\n" + "\n".join(banners) + "\n" + context + "\n"
                  + math_variants(md_text))
    blocks = []
    for b in layer:
        if b[6] != 0:
            continue
        text = unspace(" ".join(b[4].split()))
        if not text:
            continue
        if CAPTION.match(text):
            text = re.sub(r"\s*\|\s*", " ", text)     # OCR'd rule beside a caption number
        run = []
        for s in SENT.split(text) + [None]:
            missing = (s is not None and share(s, near_t) < MISSING
                       and chunks_found(s, flat) < MISSING
                       and prose_ok(s, vocab, ocr_layer, heads, 3 if run else MIN_WORDS))
            if missing and ocr_layer and not clean and not CAPTION.match(s):
                # scanned page: a sentence whose words are mostly on the page is a table or
                # diagram read across its columns, not lost text
                w = words(norm(s))
                got = sum(c for x, c in w.items()
                          if x in have_w or (len(x) >= 6 and squash(x) in flat))
                missing = got < WORDS_PRESENT * sum(w.values())
            if missing and not trusted and share(s, seen(page)) < SEEN:
                if rejected is not None:
                    rejected.append(s)
                missing = False
            if missing:
                run.append(s)
            elif run:
                t = " ".join(run)
                blocks.append(tidy(t, vocab))
                near_t = near_t + triples(t)
                have_w = have_w + words(norm(t))
                flat += squash(t)
                run = []
    return banners, blocks, recall


def banner_check(md_text, flags):
    """Banner drops whose words are not all in the final page text (should be none)."""
    have = words(md_text)
    return [x.get("text", "") for x in flags
            if x.get("type") == "dropped" and x.get("what") == "banner"
            and words(x.get("text", "")) - have]


TESS_LANG = {"en": "eng", "es": "spa", "de": "deu", "fr": "fra", "it": "ita", "pt": "por",
             "nl": "nld"}


def tess_lang(language: str) -> str:
    """Tesseract's language code for a book's ISO 639-1 language ('es' -> 'spa')."""
    return TESS_LANG.get(language, language)


class ImageText:
    """Tesseract's reading of a page rendered at 300 dpi in grey: what is printed, not what
    the layer holds (a ClearScan layer can carry covered, unprinted text). Each page is read
    once; ``text`` gives the plain text, calling the object its word triples."""

    def __init__(self, tess: tesseract.Tesseract, lang: str, dpi: int = 300):
        self.tess, self.lang, self.dpi = tess, lang, dpi
        self._text: dict = {}

    def text(self, page) -> str:
        key = (id(page.parent), page.number)
        if key not in self._text:
            pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csGRAY)
            with tempfile.TemporaryDirectory(prefix="gpdf-md-") as tmp:
                png = Path(tmp) / "page.png"
                pix.save(str(png))
                self._text[key] = tesseract.recognize_text(self.tess, png, self.lang, self.dpi)
        return self._text[key]

    def __call__(self, page):
        return triples(self.text(page))
