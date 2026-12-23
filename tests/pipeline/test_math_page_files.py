# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exports past page 999: the commands that read a math-export folder find p1000.md and up,
in page order (p1000 after p999, not before p101)."""

import json

import pymupdf
import pytest

from gpdf.pipeline.mathocr import check, invention, pack, provenance, review, score
from gpdf.pipeline.mathocr.pages import page_files, page_key
from gpdf.pipeline.mdbook import assemble

PAGES = range(995, 1006)
STEMS = [f"p{n}" for n in PAGES]
WORDS = "The careful miller weighs seven sacks of barley before the river reaches page"


def body(n):
    head = "\n# 7 Seventh Chapter\n" if n == 1002 else ""
    return (f'<!-- page printed="{n - 10}" file="{n}" -->\n{head}\n{WORDS} {n}.\n\n'
            f"$$\nx_{{{n}}} = 1\n$$\n")


@pytest.fixture
def export(tmp_path):
    root = tmp_path / "book"
    (root / "pages").mkdir(parents=True)
    for n in PAGES:
        (root / "pages" / f"p{n}.md").write_text(body(n), "utf-8")
        (root / "pages" / f"p{n}.flags.json").write_text("[]", "utf-8")
    (root / "pages" / "p1000.notes.md").write_text("not a page", "utf-8")
    (root / "review.jsonl").write_text("", "utf-8")
    return root


def test_page_files_are_listed_by_number(export, tmp_path):
    assert [p.stem for p in page_files(export / "pages")] == STEMS
    assert page_files(tmp_path / "nothing here") == []
    assert sorted(["p1000", "p101", "src#p012", "p999", "src#"], key=page_key) == [
        "p101", "p999", "p1000", "src#", "src#p012"]


def test_review_rebuilds_the_whole_text(export):
    review.rebuild_text(export)
    text = (export / "text.md").read_text("utf-8")
    assert text == "\n".join(body(n) for n in PAGES)


def test_check_reads_every_page(export):
    (export / "pages" / "p1003.md").write_text(body(1003) + "\n$$\n\\frac{1}{2\n$$\n", "utf-8")
    (export / "pages" / "p999.flags.json").write_text("{", "utf-8")
    (export / "pages" / "p1000.flags.json").write_text("{", "utf-8")
    res = check.check_pages(export)
    assert res["pages"] == len(PAGES)
    assert "p1003" in {x["page"] for x in res["problems"]}
    assert "(p999, p1000)" in check.report(res)


def test_a_folder_of_only_late_pages_is_found(export):
    for n in range(995, 1000):
        (export / "pages" / f"p{n}.md").unlink()
    assert check.check_pages(export)["pages"] == 6
    assert list(score.read_pages(export)[0]) == STEMS[5:]


def test_chapters_carry_past_page_999(export):
    heads = pack.chapters(export / "pages")
    assert list(heads) == list(PAGES)
    assert heads[1001] == "" and heads[1005] == "# 7 Seventh Chapter"


def test_provenance_covers_every_page(export):
    provenance.write(export)
    recs = [json.loads(s) for s in (export / "formulas.jsonl").read_text("utf-8").splitlines()]
    assert [r["file"] for r in recs] == list(PAGES)


def test_score_reads_every_page_and_joins_over_page_1000(export):
    (export / "pages" / "p1000.md").write_text(
        '<!-- page printed="990" file="1000" -->\n\n$$\n+ y = 2\n$$\n', "utf-8")
    (export / "pages" / "p1000.flags.json").write_text(
        json.dumps([{"type": "page_anomaly", "what": "split_display"}]), "utf-8")
    mds, flags, _ = score.read_pages(export)
    assert list(mds) == STEMS
    units = score.load_units(mds, flags)
    assert [i["page"] for i in units["p1000"]["items"]] == ["p999+p1000"]


def test_invention_check_reads_every_page(export, tmp_path):
    src = tmp_path / "book.pdf"
    with pymupdf.open() as doc:
        for n in range(1, 1006):
            page = doc.new_page()
            if n >= 995:
                page.insert_textbox((50, 50, 500, 400), (f"{WORDS} {n}. ") * 4)
        doc.save(src)
    late = export / "pages" / "p1004.md"
    late.write_text(body(1004) + "\nThe quick brown fox jumps over the lazy dog here.\n", "utf-8")
    res = invention.check_export(export, src, dry_run=True)
    assert res["summary"]["pages"] == len(PAGES)
    assert "1004" in json.dumps(res)


def test_the_book_is_read_in_page_order(export):
    (export / "pages" / "p1000.notes.md").unlink()
    assert list(assemble.read_pages(export)) == list(PAGES)
