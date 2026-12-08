# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli math-page-map on synthetic books: the printed page number is read from the page
edges only and settled by the neighbouring pages; an offset that changes inside the book, a
chapter opener without a number, a number in a running head or in the body, an image-only
file; the CLI prints one line per page and exits 2 when a page was not placed."""

import json

import pymupdf

from gpdf import cli
from gpdf.pipeline.mathocr import pagemap


def book(n=40, first=1, shift_at=None, no_folio=(), head="5 Some Urn Models"):
    """n page texts: folio alternately in the head (with a running title) and alone at the
    foot; from file page shift_at on, one unnumbered plate has pushed the files by one."""
    out = []
    for f in range(1, n + 1):
        if shift_at and f == shift_at:
            out.append("(plate)\nFigure 3.1 (page 7 of the original, 12 curves)\n")
            continue
        p = first + f - 1 - (1 if shift_at and f > shift_at else 0)
        body = f"The density (5.12) holds for x = 1, 2, 3 and n = {p + 3} in all\nmiddle line\nmore text\nand more\nlast body line"
        if f in no_folio:
            out.append(f"Chapter\nGeneralized Logarithmic Series Distribution\n{body}\n")
        elif f % 2:
            out.append(f"{head}\n{p}\n{body}\n")
        else:
            out.append(f"{body}\n{p}\n")
    return out


def by_printed(rows):
    return {r["printed"]: r for r in rows}


def test_constant_offset_from_the_edges_not_the_body():
    texts = [""] * 14 + book(40, first=1)          # 14 pages of front matter without text
    r = by_printed(pagemap.locate(texts, [7, 20, 21]))
    assert [r[p]["file"] for p in (7, 20, 21)] == [21, 34, 35]
    assert all(r[p]["evidence"] == "edge" and r[p]["offset"] == 14 for p in (7, 20, 21))
    # the running head's chapter number 5 is on every other page edge: only the page whose
    # neighbours carry 4 and 6 is printed page 5
    assert by_printed(pagemap.locate(texts, [5]))[5]["file"] == 19


def test_offset_change_and_a_chapter_opener_without_a_number():
    texts = book(60, first=200, shift_at=20, no_folio=(31,))
    r = by_printed(pagemap.locate(texts, [210, 225, 229, 230]))
    assert (r[210]["file"], r[210]["offset"]) == (11, -199)
    assert (r[225]["file"], r[225]["offset"]) == (27, -198)      # after the unnumbered plate
    assert (r[229]["file"], r[229]["evidence"]) == (31, "neighbours")
    assert (r[230]["file"], r[230]["evidence"]) == (32, "edge")


def test_not_found_and_ambiguous_are_reported_not_guessed():
    texts = book(20, first=1)
    r = by_printed(pagemap.locate(texts, [300]))
    assert r[300]["file"] is None and r[300]["evidence"] == "not_found"
    twice = book(10, first=1) + book(10, first=1)                  # two papers bound together
    r = by_printed(pagemap.locate(twice, [4]))
    assert r[4]["file"] is None and r[4]["evidence"] == "ambiguous" and r[4]["candidates"] == [4, 14]


def test_parse_printed_ranges():
    assert pagemap.parse_printed("218, 223,226-227,223") == [218, 223, 226, 227]
    for bad in ("12-", "a", "9-3"):
        try:
            pagemap.parse_printed(bad)
        except pagemap.PageMapError:
            continue
        raise AssertionError(bad)


def make_pdf(path, texts):
    doc = pymupdf.open()
    for t in texts:
        page = doc.new_page()
        lines = t.splitlines()
        for i, ln in enumerate(lines):
            page.insert_text((72, 60 + 14 * i), ln, fontsize=10)
    doc.save(path)
    doc.close()


def test_cli_lines_json_and_exit_codes(tmp_path, capsys):
    pdf = tmp_path / "book.pdf"
    make_pdf(pdf, [""] * 3 + book(12, first=101))
    out = tmp_path / "map.json"
    assert cli.main(["math-page-map", str(pdf), "--printed", "104-105", "--out", str(out)]) == 0
    screen = capsys.readouterr().out
    assert "printed 104 -> file 7 (edge; file = printed -97)" in screen
    assert "15 file pages, 12 with a text layer" in screen
    assert [r["file"] for r in json.loads(out.read_text("utf-8"))["rows"]] == [7, 8]
    assert cli.main(["math-page-map", str(pdf), "--printed", "104,999"]) == 2
    assert "printed 999 -> not found" in capsys.readouterr().out
    assert cli.main(["math-page-map", str(tmp_path / "missing.pdf"), "--printed", "1"]) == 1
    assert cli.main(["math-page-map", str(pdf), "--printed", "x"]) == 1


def test_image_only_file_finds_nothing(tmp_path, capsys):
    pdf = tmp_path / "scan.pdf"
    make_pdf(pdf, [""] * 5)
    assert cli.main(["math-page-map", str(pdf), "--printed", "2"]) == 2
    assert "0 with a text layer" in capsys.readouterr().out
