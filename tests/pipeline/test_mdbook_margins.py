# SPDX-License-Identifier: AGPL-3.0-or-later
"""md-assemble's rules for what a book prints in its margins: thumb-tab labels, the line
numbers of a numbered manuscript, and the drop cap of a chapter opener."""

import json

import pymupdf
import pytest

from gpdf.pipeline.mdbook import assemble as A

TABS = ["Bread", "Ovens", "Flour", "Yeast", "Salt", "Water"]
BOOK = {"title": "Margins", "language": "en", "layer_trusted": True}
LINES = {3: ["Dough rests under a cloth for an hour.", "Line two follows the first one closely.",
             "Line three starts here and runs on.", "Each loaf is weighed before it is sold.",
             "Five loaves were set aside for the school.", "The oven door stays shut.",
             "Nobody opens it before the bell.", "Then the racks come out."],
         4: ["Table of weights follows below.", "Totals are given in the last row."]}


def make(tmp_path, pages, flags=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for n in (1, 2, 3, 4):
        page = doc.new_page(width=612, height=792)
        if n <= 2:                                         # tabs down the outer margin
            for k, tab in enumerate(TABS):
                page.insert_text((540, 100 + 90 * k), tab, fontsize=8)
        if n == 1:                                         # a chapter opener with a drop cap
            page.insert_text((60, 160), "W", fontsize=44)
            end = 60 + pymupdf.get_text_length("W", fontsize=44)
            page.insert_text((end, 130), "e finished the book in autumn, after", fontsize=11)
            page.insert_text((end, 145), "a long wet summer in the valley.", fontsize=11)
            page.insert_text((60, 190), "Everyone was glad of the bread.", fontsize=11)
        if n == 2:
            page.insert_text((60, 130), "The second page talks about ovens at length.", fontsize=11)
        first = {3: 1, 4: 9}.get(n)
        for k, line in enumerate(LINES.get(n, [])):        # a numbered manuscript
            y = 100 + 28 * k
            num = str(first + k)
            page.insert_text((40 - pymupdf.get_text_length(num, fontsize=10), y), num, fontsize=10)
            page.insert_text((80, y), line, fontsize=11)
    pdf = tmp_path / "final.pdf"
    doc.save(str(pdf))
    export = tmp_path / "export"
    (export / "pages").mkdir(parents=True)
    for n, body in pages.items():
        (export / "pages" / f"p{n:03d}.md").write_text(
            f'<!-- page printed="" file="{n}" -->\n{body}', encoding="utf-8", newline="\n")
        if flags and n in flags:
            (export / "pages" / f"p{n:03d}.flags.json").write_text(json.dumps(flags[n]), "utf-8")
    (export / "text.md").write_text("\n".join(pages.values()), encoding="utf-8")
    return export, pdf


PAGES = {
    1: "# Preface\n\ne finished the book in autumn, after a long wet summer in the valley.\n\n"
       "Bread\n\n## Ovens\n\nFlour\n\nYeast\n\n| Salt |\n|---|\n\nWater\n\n"
       "Everyone was glad of the bread.\n",
    2: "Bread\n\nThe second page talks about ovens at length.\n\nOvens\n\nFlour\n",
    3: "1 2 3 4 5 6 7 8\n\nDough rests under a cloth for an hour. Line two follows the first one "
       "closely.\n\n3 Line three starts here and runs on. Each loaf is weighed before it is sold.\n"
       "\n5 loaves were set aside for the school.\n\nThe oven door stays shut.\n",
    4: "9 10\n\nTable of weights follows below. Totals are given in the last row.\n",
}
FLAGS = {2: [{"type": "dropped", "what": "banner", "text": t} for t in ("Yeast", "Salt", "Water")]}


def run(tmp_path, book, pages=PAGES, flags=FLAGS):
    export, pdf = make(tmp_path, pages, flags)
    out = tmp_path / "md" / "margins"
    report = A.assemble(export, pdf, {**BOOK, **book}, out)
    return (out / "margins.md").read_text(encoding="utf-8"), report


def page(text, n):
    return text.split(f"<!-- page {n} -->")[1].split("<!-- page ")[0]


def test_margin_labels_go_from_pages_that_hold_five(tmp_path):
    text, report = run(tmp_path, {"margin_labels": TABS})
    one, two = page(text, 1), page(text, 2)
    assert one.split() == ("# Preface e finished the book in autumn, after a long wet summer in "
                           "the valley. Everyone was glad of the bread.").split()
    assert "|---|" not in one and "\n\n\n" not in one
    # three in the text plus three the engine dropped as banners: tabs, and not put back
    assert two.split() == "The second page talks about ovens at length.".split()
    assert report["margin_labels_removed"] == {1: 6, 2: 6}
    assert report["banner_unrestored"] == {}


def test_without_the_rule_the_labels_stay_and_dropped_banners_come_back(tmp_path):
    text, report = run(tmp_path, {})
    assert "\nBread\n" in page(text, 1) and "## Ovens" in page(text, 1)
    assert "> Yeast" in page(text, 2) and report["margin_labels_removed"] == {}


def test_a_few_label_words_on_a_page_are_text(tmp_path):
    pages = {**PAGES, 2: "## Bread\n\nThe second page talks about ovens at length.\n\nFlour\n"}
    text, report = run(tmp_path, {"margin_labels": TABS}, pages, flags={})
    assert "## Bread" in page(text, 2) and "\nFlour\n" in page(text, 2)
    assert 2 not in report["margin_labels_removed"]
    # a first-level heading is a chapter title, never a tab
    pages = {**PAGES, 1: "# Bread\n\n" + "\n\n".join(TABS[1:]) + "\n\nText of the page.\n"}
    text, _ = run(tmp_path / "b", {"margin_labels": TABS}, pages, flags={})
    one = page(text, 1)
    assert one.startswith("\n# Bread\n\nText of the page.\n")
    assert all(f"\n{tab}\n" not in one for tab in TABS[1:])


def test_line_numbers_checked_against_the_text_layer(tmp_path):
    text, report = run(tmp_path, {"line_numbers": True})
    three, four = page(text, 3), page(text, 4)
    assert "1 2 3 4 5 6 7 8" not in three
    assert "\nLine three starts here and runs on." in three        # the 3 was a margin number
    assert "\n5 loaves were set aside for the school." in three   # line 5 starts 'Five': text
    assert "9 10" not in four and four.split()[0] == "Table"      # two numbers: the book's column
    assert report["line_numbers_removed"] == {3: 2, 4: 1}
    plain, report = run(tmp_path / "off", {})
    assert "1 2 3 4 5 6 7 8" in page(plain, 3) and report["line_numbers_removed"] == {}


def test_margin_numbers_need_a_column_in_the_margin(tmp_path):
    export, pdf = make(tmp_path, PAGES)
    with pymupdf.open(pdf) as doc:
        nums, edge = A.margin_numbers(doc[2])
        assert sorted(nums) == list(range(1, 9)) and nums[3] == "Line" and abs(edge - 40) < 1
        assert A.margin_numbers(doc[3]) == ({}, None)             # two numbers are no column
        assert sorted(A.margin_numbers(doc[3], edge)[0]) == [9, 10]
        assert A.margin_numbers(doc[0]) == ({}, None)
    doc = pymupdf.open()                                          # numbers inside the text
    p = doc.new_page(width=612, height=792)
    for k in range(8):
        p.insert_text((60, 100 + 20 * k), f"words before {k + 1}", fontsize=11)
        p.insert_text((300, 100 + 20 * k), "and words after the number", fontsize=11)
    assert A.margin_numbers(p) == ({}, None)


def test_drop_cap_put_back(tmp_path):
    text, report = run(tmp_path, {"drop_caps": True})
    assert "\nWe finished the book in autumn, after a long wet summer" in page(text, 1)
    assert report["drop_caps_restored"] == {1: ["We finished the"]}
    plain, report = run(tmp_path / "off", {})
    assert "\ne finished the book" in page(plain, 1) and report["drop_caps_restored"] == {}
    # the engine read the capital: nothing to add
    pages = {**PAGES, 1: PAGES[1].replace("e finished", "We finished")}
    text, report = run(tmp_path / "read", {"drop_caps": True}, pages)
    assert "WWe" not in text and report["drop_caps_restored"] == {}


def test_book_file_checks_the_new_keys():
    A.check_book({**BOOK, "margin_labels": ["A", "B"], "line_numbers": True, "drop_caps": False})
    for bad in ({"margin_labels": "Bread"}, {"margin_labels": ["Bread", 3]},
                {"margin_labels": [""]}, {"line_numbers": "yes"}, {"drop_caps": 1}):
        with pytest.raises(A.MdBookError):
            A.check_book({**BOOK, **bad})
