# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli math-text-layer on synthetic text and PDFs: a page without a layer is `none`; a
layer of private-use glyphs, replacement characters, NUL bytes or letters of an unrelated
script is `garbled`; Latin, Greek, ligatures and mathematical alphanumerics are `ok`."""

import json

import pymupdf

from gpdf import cli
from gpdf.pipeline.mathocr import textlayer

PROSE = ("The density of the standard Laplace law is f(x) = (1/2) exp(-|x|) for every real x, "
         "and its characteristic function is 1/(1 + t^2). ")


def make_pdf(path, pages):
    """One page per entry; None is a page without text."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(50, 50, 550, 750), text, fontsize=10)
    doc.save(path)
    doc.close()
    return path


def test_plain_latin_greek_and_math_letters_are_ok():
    text = PROSE + "α β γ Γ(ν) ∑ ∫ ≤ ℓ ℝ ﬁnite 𝑥 𝛼 Колмогоров é ü ñ"
    res = textlayer.classify_text(text)
    assert res["class"] == "ok" and res["share"] == 0.0
    assert all(res[k] == 0 for k in textlayer.KINDS)


def test_empty_and_footer_only_pages_are_none():
    assert textlayer.classify_text("")["class"] == "none"
    assert textlayer.classify_text("   \n\t ")["chars"] == 0
    assert textlayer.classify_text("Downloaded from jstor.org")["class"] == "none"
    assert textlayer.classify_text("Downloaded from jstor.org", min_chars=10)["class"] == "ok"


def test_private_use_glyphs_make_a_page_garbled():
    res = textlayer.classify_text(PROSE + "" * 2)
    assert res["class"] == "garbled" and res["private_use"] == 8


def test_replacement_and_control_characters_count():
    res = textlayer.classify_text(PROSE + "�" * 3 + "\x00" * 4 + "\x81")
    assert (res["replacement"], res["control"]) == (3, 5) and res["class"] == "garbled"
    assert textlayer.classify_text(PROSE + "a\tb\nc\r\n")["control"] == 0     # white space is not a control glyph


def test_letters_of_an_unrelated_script_count():
    res = textlayer.classify_text(PROSE + "ሺ૚૞ሻ࢒࢙࢔࢏")
    assert res["odd_script"] >= 6 and res["class"] == "garbled"


def test_a_few_bad_glyphs_stay_under_the_share():
    res = textlayer.classify_text(PROSE * 3 + "")
    assert res["private_use"] == 1 and res["class"] == "ok"
    assert textlayer.classify_text(PROSE * 3 + "", share=0.001)["class"] == "garbled"


def test_check_pdf_classes_pages_and_selects_ranges(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", [PROSE * 2, None, PROSE * 2])
    res = textlayer.check_pdf(pdf)
    assert [r["class"] for r in res["rows"]] == ["ok", "none", "ok"]
    assert res["counts"] == {"none": 1, "garbled": 0, "ok": 2}
    only = textlayer.check_pdf(pdf, pages="2-3")
    assert [r["page"] for r in only["rows"]] == [2, 3]


def test_report_names_pages_and_reasons():
    rows = [{"page": 1, **textlayer.classify_text(PROSE)},
            {"page": 2, **textlayer.classify_text("")},
            {"page": 3, **textlayer.classify_text(PROSE + "" * 9)},
            {"page": 4, **textlayer.classify_text(PROSE + "" * 9)}]
    res = {"pages": 4, "rows": rows,
           "counts": {c: sum(1 for r in rows if r["class"] == c) for c in textlayer.CLASSES}}
    text = textlayer.report(res)
    assert "none: p. 2" in text and "garbled: p. 3-4" in text
    assert "private_use: 18 characters on p. 3-4" in text


def test_cli_exit_codes_screen_and_json(tmp_path, capsys):
    pdf = make_pdf(tmp_path / "a.pdf", [PROSE * 2, None])
    out = tmp_path / "layer.json"
    assert cli.main(["math-text-layer", str(pdf), "--out", str(out)]) == 2
    screen = capsys.readouterr().out
    assert "2 pages: none 1, garbled 0, ok 1" in screen and "none: p. 2" in screen
    assert json.loads(out.read_text("utf-8"))["rows"][1]["class"] == "none"
    assert cli.main(["math-text-layer", str(pdf), "--pages", "1"]) == 0
    assert cli.main(["math-text-layer", str(tmp_path / "missing.pdf")]) == 1
    assert cli.main(["math-text-layer", str(pdf), "--pages", "x"]) == 1
