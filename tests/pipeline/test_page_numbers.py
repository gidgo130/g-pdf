# SPDX-License-Identifier: AGPL-3.0-or-later
"""page-numbers: missing and repeated printed page numbers of a scanned book."""
import json
import random
import sys

import pymupdf
import pytest

from gpdf import cli
from gpdf.pipeline import pagenumbers

WORDS = ("gear shaft load stress bearing torque speed weld bolt spring steel plate notch "
         "crack strain shear moment beam column joint lever pinion clutch brake belt").split()


def body(seed, n=90):
    rnd = random.Random(seed)
    return [rnd.choice(WORDS) + rnd.choice("abcdefgh") for _ in range(n)]


def add_page(doc, number=None, seed=None, words=None, rotation=0, foot=False):
    """A page with its printed number in the head (left or right) or the foot."""
    page = doc.new_page(width=400, height=600)
    if rotation:                            # the number stays at the top as shown
        page.set_rotation(rotation)
    words = body(seed if seed is not None else number) if words is None else words
    for k in range(0, len(words), 6):
        page.insert_text(pymupdf.Point(50, 110 + 24 * (k // 6)) * page.derotation_matrix,
                         " ".join(words[k:k + 6]), fontsize=9, rotate=rotation)
    if number is not None:
        at = pymupdf.Point(330 if number % 2 else 50, 580 if foot else 40)
        page.insert_text(at * page.derotation_matrix, str(number), fontsize=9, rotate=rotation)
    return page


def book(tmp_path, numbers, **kw):
    """A PDF with one page per entry: a printed number, or None for a plate."""
    doc = pymupdf.open()
    for i, n in enumerate(numbers):
        add_page(doc, n, seed=n if n is not None else 10_000 + i, **kw)
    path = tmp_path / "book.pdf"
    doc.save(path)
    return path


def places(res, key):
    return [(p["printed"], p["next_printed"], p["count"]) for p in res[key]]


@pytest.mark.parametrize("foot", [False, True])
def test_complete_book_with_plates_and_openers(tmp_path, foot):
    """Pages without a number are listed, never reported as missing."""
    numbers = [None] * 5 + [*range(1, 12), None, 13, 14, None, None, *range(15, 40)]
    res = pagenumbers.check(book(tmp_path, numbers, foot=foot))
    assert pagenumbers.problems(res) == 0
    assert places(res, "extra") == [(14, 15, 2)]        # the two plates
    assert res["unread"] == [1, 2, 3, 4, 5, 17, 20, 21]
    assert res["numbered"] == 38


def test_repeat_and_gap_that_cancel_out(tmp_path):
    """p. 22 is missing and p. 19 is there again in its place: no page is out of step."""
    numbers = [n if n != 22 else 19 for n in range(1, 41)]
    res = pagenumbers.check(book(tmp_path, numbers))
    assert res["repeated"] == [{"file": 22, "repeats": 19, "printed": 19}]
    assert places(res, "missing") == [(21, 23, 1)]
    assert pagenumbers.problems(res) == 2


def test_page_twice_then_a_gap(tmp_path):
    numbers = [*range(1, 29), 28, 29, *range(31, 50)]
    res = pagenumbers.check(book(tmp_path, numbers))
    assert res["repeated"] == [{"file": 29, "repeats": 28, "printed": 28}]
    assert places(res, "missing") == [(29, 31, 1)]


def test_two_pages_twice_and_nothing_missing(tmp_path):
    numbers = [*range(1, 26), 24, 25, *range(26, 50)]
    res = pagenumbers.check(book(tmp_path, numbers))
    assert [(r["file"], r["repeats"]) for r in res["repeated"]] == [(26, 24), (27, 25)]
    assert not res["missing"] and not res["back"]


def test_a_copy_before_its_place(tmp_path):
    """The out-of-place copy is the repeat, also when it comes first."""
    numbers = [n if n != 10 else 14 for n in range(1, 31)]
    res = pagenumbers.check(book(tmp_path, numbers))
    assert res["repeated"] == [{"file": 10, "repeats": 14, "printed": 14}]
    assert places(res, "missing") == [(9, 11, 1)]


def test_repeat_whose_text_was_read_differently(tmp_path):
    """Two scans of a page do not give the same OCR text word for word."""
    doc = pymupdf.open()
    for n in range(1, 31):
        add_page(doc, n)
        if n == 12:
            words = body(12)
            words[20], words[60] = "x1y", "l0ad"
            add_page(doc, 12, words=words)
    doc.save(tmp_path / "b.pdf")
    res = pagenumbers.check(tmp_path / "b.pdf")
    assert [(r["file"], r["repeats"]) for r in res["repeated"]] == [(13, 12)]


def test_look_alike_pages_with_their_own_numbers_are_not_repeats(tmp_path):
    """A table that goes on: the same words on two pages, each with the right number."""
    doc = pymupdf.open()
    for n in range(1, 31):
        add_page(doc, n, seed=12 if n in (13, 15) else n)
    doc.save(tmp_path / "b.pdf")
    assert pagenumbers.problems(pagenumbers.check(tmp_path / "b.pdf")) == 0


def test_gap_beside_an_unnumbered_page(tmp_path):
    """Two numbers for one page without a number: one is missing, which one is open."""
    path = book(tmp_path, [*range(1, 21), None, *range(23, 45)])
    res = pagenumbers.check(path)
    assert places(res, "missing") == [(20, 23, 1)]
    assert "missing: 1 of the printed pages 21-22, between file p. 20 and 22" \
        in pagenumbers.report(res)


def test_numbers_that_go_back_and_numbers_that_start_again(tmp_path):
    res = pagenumbers.check(book(tmp_path, [*range(1, 21), *range(15, 40)]))
    # pp. 15-20 are there twice with the same text here, so they are repeats
    assert len(res["repeated"]) == 6 and not res["back"]
    doc = pymupdf.open()
    for i, n in enumerate([*range(1, 21), *range(15, 40)]):
        add_page(doc, n, seed=i)
    doc.save(tmp_path / "other.pdf")
    res = pagenumbers.check(tmp_path / "other.pdf")
    assert places(res, "back") == [(20, 15, 6)] and pagenumbers.problems(res) == 1
    doc = pymupdf.open()
    for i, n in enumerate([*range(1, 21), None, *range(1, 20)]):
        add_page(doc, n, seed=i)
    doc.save(tmp_path / "parts.pdf")
    res = pagenumbers.check(tmp_path / "parts.pdf")
    assert len(res["restarts"]) == 1 and pagenumbers.problems(res) == 0


def test_misread_number_is_a_note_not_a_gap(tmp_path):
    numbers = [n if n != 26 else 20 for n in range(1, 41)]
    doc = pymupdf.open()
    for i, n in enumerate(numbers):
        add_page(doc, n, seed=i)
    doc.save(tmp_path / "b.pdf")
    res = pagenumbers.check(tmp_path / "b.pdf")
    assert res["other"] == [{"file": 26, "expected": 26, "reads": 20}]
    assert pagenumbers.problems(res) == 0


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_rotated_pages_are_read_as_shown(tmp_path, rotation):
    doc = pymupdf.open()
    for n in range(1, 25):
        add_page(doc, n, rotation=rotation if n in (7, 8, 9) else 0)
    assert all(n in pagenumbers.edge_numbers(doc[n - 1]) for n in (7, 8, 9))


def test_number_in_the_text_is_no_page_number(tmp_path):
    doc = pymupdf.open()
    page = add_page(doc, 5)
    page.insert_text((60, 300), "1200", fontsize=9)
    page.insert_text((200, 40), "3-14 A7 2.5", fontsize=9)
    assert pagenumbers.edge_numbers(page) == {5}


def test_command(tmp_path, capsys):
    good = book(tmp_path, range(1, 30))
    before = good.read_bytes()
    assert cli.main(["page-numbers", str(good)]) == 0
    assert "file p. 1-29 = printed 1-29" in capsys.readouterr().out
    assert good.read_bytes() == before
    bad = book(tmp_path, [*range(1, 15), *range(16, 40)])
    out = tmp_path / "r.json"
    assert cli.main(["page-numbers", str(bad), "--out", str(out)]) == 2
    assert "missing: printed p. 15, between file p. 14 and 15" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8"))["missing"][0]["count"] == 1
    assert cli.main(["page-numbers", str(bad), "--out", str(bad)]) == 1
    assert cli.main(["page-numbers", str(tmp_path / "no.pdf")]) == 1
    assert cli.main(["page-numbers", str(out)]) == 1


def test_without_the_prep_extra_it_says_what_to_install(tmp_path, capsys, monkeypatch):
    for name in [m for m in sys.modules if m.startswith("gpdf.pipeline.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.delattr("gpdf.pipeline.pagenumbers")
    monkeypatch.setitem(sys.modules, "numpy", None)
    assert cli.main(["page-numbers", str(tmp_path / "b.pdf")]) == 1
    assert "g-pdf[prep]" in capsys.readouterr().err


def test_no_text_layer_and_no_numbers_say_so(tmp_path, capsys):
    doc = pymupdf.open()
    doc.new_page()
    doc.save(tmp_path / "scan.pdf")
    assert cli.main(["page-numbers", str(tmp_path / "scan.pdf")]) == 1
    assert "no text layer" in capsys.readouterr().out
    assert cli.main(["page-numbers", str(book(tmp_path, [None] * 12))]) == 0
    assert "no run of printed page numbers found" in capsys.readouterr().out
