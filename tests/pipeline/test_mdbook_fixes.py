# SPDX-License-Identifier: AGPL-3.0-or-later
"""md-assemble's hand fixes (the book file's "fixes": blank pages, paragraphs to drop or keep,
exact replacements, restore refused) and its figure map (image links after the figure
markers), on the synthetic book of test_mdbook_assemble."""

import json

import pytest

from gpdf import cli
from gpdf.pipeline.mdbook import assemble as A
from tests.pipeline.test_mdbook_assemble import BOOK, make_book


@pytest.fixture
def book(tmp_path):
    export, pdf = make_book(tmp_path)
    return export, pdf, tmp_path / "md" / "handbook"


def with_fixes(**fixes):
    return dict(BOOK, fixes=fixes)


def test_blank_page(book):
    export, pdf, out = book
    r = A.assemble(export, pdf, with_fixes(blank_pages={"6": "print-through"}), out)
    whole = (out / "handbook.md").read_text(encoding="utf-8")
    assert "<!-- page 6 (printed p. 4) -->\n" in whole and "stones held" not in whole
    assert r["inventions_removed"][6][0]["why"] == "fix: print-through"
    assert 6 not in r["extras"]                      # nothing restored on a blanked page


def test_drop_keep_and_replace(book):
    export, pdf, out = book
    r = A.assemble(export, pdf, with_fixes(
        drop=[{"page": 3, "start": "The gardeners planted", "reason": "invented"}],
        keep=[{"page": 4, "start": "Quantum lighthouses", "reason": "printed after all"}],
        replace=[{"page": "*", "old": "loaves", "new": "rolls", "reason": "misread"}]), out)
    whole = (out / "handbook.md").read_text(encoding="utf-8")
    page3 = whole.split("<!-- page 3")[1].split("<!-- page 4")[0]
    assert "\nThe gardeners" not in page3       # gone from the conversion; the layer holds it,
    assert "\n> The gardeners" in page3         # so the restore step brings it back, labelled
    assert r["inventions_removed"][3] == [{"why": "fix: invented", "text": "The gardeners planted "
                                           "seven rows of tomatoes beside the northern fence."}]
    assert "Quantum lighthouses" in whole and 4 not in r["inventions_removed"]
    assert "counted rolls" in whole and "first rolls" in whole
    assert r["replaced"][4] == ["loaves -> rolls"] and set(r["replaced"]) == {2, 4, 5}


def test_no_restore(book):
    export, pdf, out = book
    r = A.assemble(export, pdf, with_fixes(no_restore={"4": "flowchart box text"}), out)
    assert 4 not in r["extras"]
    assert r["layer_text_not_restored"][4]["why"] == "flowchart box text"
    assert "Travellers" in r["layer_text_not_restored"][4]["text"][0]


def test_fixes_are_checked():
    for fixes, msg in (({"dorp": []}, "unknown fix 'dorp'"),
                       ({"drop": [{"page": 3}]}, "needs 'start'"),
                       ({"replace": [{"page": "x", "old": "a", "new": "b"}]}, "page"),
                       ({"blank_pages": {"three": "why"}}, "page number")):
        with pytest.raises(A.MdBookError, match=msg):
            A.check_book(with_fixes(**fixes))


def test_figure_map(book, tmp_path):
    export, pdf, out = book
    A.assemble(export, pdf, dict(BOOK), out, figures={"5": ["figures/p0005-1.png"]})
    ch2 = (out / "02-chapter-2-ovens-and-loaves.md").read_text(encoding="utf-8")
    assert ("*Figure 2.1: A brick oven* [figure: page 5]\n\n![Figure 2.1](figures/p0005-1.png)"
            in ch2)
    fm = tmp_path / "figs.json"
    fm.write_text(json.dumps({"pages": {"5": ["figures/oven.jpg"]}}), encoding="utf-8")
    bf = tmp_path / "book.json"
    bf.write_text(json.dumps(BOOK), encoding="utf-8")
    assert cli.main(["md-assemble", str(export), "--pdf", str(pdf), "--book", str(bf),
                     "-o", str(tmp_path / "o2"), "--figures", str(fm)]) == cli.EXIT_OK
    assert "![Figure 2.1](figures/oven.jpg)" in (tmp_path / "o2" / "o2.md").read_text("utf-8")
    fm.write_text("[]", encoding="utf-8")
    assert cli.main(["md-assemble", str(export), "--pdf", str(pdf), "--book", str(bf),
                     "-o", str(tmp_path / "o3"), "--figures", str(fm)]) == cli.EXIT_ERROR
