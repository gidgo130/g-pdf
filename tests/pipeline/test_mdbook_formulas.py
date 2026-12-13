# SPDX-License-Identifier: AGPL-3.0-or-later
"""md-check-formulas on a synthetic book: numbers in the Markdown's math are looked up on
their PDF page (text layer, then Tesseract's reading); a misread number is a suspect; equation
tags, one-digit sub/superscripts and the engine's digit spacing are not; the command line."""

import json

import pymupdf
import pytest

from gpdf import cli
from gpdf.pipeline import tesseract
from gpdf.pipeline.mdbook import formulas

MD = """---
title: "Book"
---

<!-- page 1 (printed p. 1) -->
The mean is $$\\bar{x} = 0. 2 5 \\cdot 12.5 \\tag{1.1}$$ and \\(x_1 + 40\\).

<!-- page 2 (printed p. 2) -->
Then \\(n = 37\\) and $$s^2 = 1,250$$.

<!-- page 3: not converted -->
"""


def pdf_with(tmp_path, *pages):
    doc = pymupdf.open()
    for text in pages:
        pg = doc.new_page(width=612, height=792)
        pg.insert_textbox(pymupdf.Rect(60, 60, 552, 700), text, fontsize=11)
    path = tmp_path / "book.pdf"
    doc.save(str(path))
    return path


def test_numbers_found_on_their_page(tmp_path):
    pdf = pdf_with(tmp_path, "mean 0.25 times 12.5 plus 40", "n = 37 and s2 = 1250", "")
    with pymupdf.open(pdf) as doc:
        r = formulas.check(MD, doc)
    assert r == {"numbers_checked": 5, "suspect_numbers": 0, "suspect_pages": []}


def test_misread_number_is_a_suspect_unless_tesseract_reads_it(tmp_path):
    pdf = pdf_with(tmp_path, "mean 0.25 times 12.5 plus 40", "n = 31 and s2 = 1250", "")
    with pymupdf.open(pdf) as doc:
        r = formulas.check(MD, doc)
        assert r["suspect_pages"] == [{"page": 2, "numbers": ["37"]}]
        assert formulas.check(MD, doc, lambda page: "n = 37")["suspect_numbers"] == 0


def test_markdown_beyond_the_pdf(tmp_path):
    pdf = pdf_with(tmp_path, "mean 0.25 times 12.5 plus 40")
    with pymupdf.open(pdf) as doc, pytest.raises(ValueError, match="PDF has 1 pages"):
        formulas.check(MD, doc)


def test_command_line(tmp_path, monkeypatch, capsys):
    pdf = pdf_with(tmp_path, "mean 0.25 times 12.5 plus 40", "n = 31 and s2 = 1250", "")
    md = tmp_path / "book.md"
    md.write_text(MD, encoding="utf-8")
    rep = tmp_path / "suspects.json"
    assert cli.main(["md-check-formulas", str(md), "--pdf", str(pdf), "--no-ocr",
                     "--report", str(rep)]) == cli.EXIT_UNREVIEWED
    assert "p. 2: 37" in capsys.readouterr().out
    assert json.loads(rep.read_text(encoding="utf-8"))["suspect_numbers"] == 1

    def missing(langs, explicit=None):
        raise tesseract.TesseractError("Tesseract not found")
    monkeypatch.setattr(tesseract, "prepare", missing)
    assert cli.main(["md-check-formulas", str(md), "--pdf", str(pdf)]) == cli.EXIT_ERROR
    assert "Tesseract not found" in capsys.readouterr().err
