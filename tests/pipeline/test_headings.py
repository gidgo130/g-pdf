# SPDX-License-Identifier: AGPL-3.0-or-later
"""toc-bookmarks --from-headings: a draft spec from a math-export folder's headings."""

import pymupdf
import pytest

from gpdf import cli
from gpdf.pipeline import finish, headings

# (page, text, size, bold font, x): what the PDF shows
TYPE = [
    (1, "A Short Paper", 20, True, 200), (1, "ABSTRACT", 14, True, 60),
    (1, "Body text of the abstract runs here for a while.", 11, False, 60),
    (2, "INTRODUCTION", 14, True, 60), (2, "Background of the Study", 12, True, 60),
    (2, "More body text follows the heading.", 11, False, 60),
    (3, "2 Methods", 14, True, 60), (3, "2.1 Participants", 12, True, 60),
    (3, "2.1.1 Recruitment", 11, True, 60), (3, "Running Title", 9, False, 60),
    (4, "RESULTS", 14, True, 60), (4, "Running Title", 9, False, 60),
    (5, "Running Title", 9, False, 60), (6, "Running Title", 9, False, 60),
]
PAGES = {
    1: "# A Short Paper\n\n## ABSTRACT\n\nBody text of the abstract runs here for a while.\n",
    2: "## INTRODUCTION\n\n## Background of the Study\n\nMore body text follows the heading.\n\n"
       "## Table 1\n\n## 12\n",
    3: "## Running Title\n\n## 2 Methods\n\n## 2.1 Participants\n\n## 2.1.1 Recruitment\n",
    4: "## Running Title\n\n## RESULTS\n\n## Not In The Layer\n\n## Figure 3: a | b\n",
    5: "## Running Title\n", 6: "## Running Title\n",
}


@pytest.fixture
def paper(tmp_path):
    doc = pymupdf.open()
    for n in range(1, 7):
        page = doc.new_page(width=612, height=792)
        y = 80
        for p, text, size, bold, x in TYPE:
            if p == n:
                page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")
                y += 2.2 * size
    pdf = tmp_path / "paper.pdf"
    doc.save(str(pdf))
    export = tmp_path / "export"
    (export / "pages").mkdir(parents=True)
    for n, body in PAGES.items():
        (export / "pages" / f"p{n:03d}.md").write_text(
            f'<!-- page printed="" file="{n}" -->\n{body}', encoding="utf-8", newline="\n")
    return pdf, export


def test_headings_with_pages_and_levels(paper):
    pdf, export = paper
    res = headings.heading_spec(pdf, export)
    got = [(e["level"], e["page"], e["title"]) for e in res["entries"]]
    assert got == [
        (1, 1, "A Short Paper"),             # the largest type
        (2, 1, "ABSTRACT"),                  # the next size down, in capitals
        (2, 2, "INTRODUCTION"),
        (3, 2, "Background of the Study"),   # smaller, mixed case
        (1, 3, "2 Methods"),                 # a section number sets the level
        (2, 3, "2.1 Participants"),
        (3, 3, "2.1.1 Recruitment"),
        (2, 4, "RESULTS"),
        (2, 4, "Not In The Layer"),          # not found on the page: as the one before
    ]
    titles = [t for _, _, t in got]
    assert "Running Title" not in titles     # on four pages: a running head
    assert "Table 1" not in titles and "12" not in titles and not any("Figure" in t for t in titles)


def test_the_draft_goes_through_toc_bookmarks(paper, tmp_path, capsys):
    pdf, export = paper
    spec = tmp_path / "draft.txt"
    assert cli.main(["toc-bookmarks", str(pdf), "--from-headings", str(export),
                     "--write-spec", str(spec)]) == 0
    out = capsys.readouterr().out
    assert "9 headings" in out and "draft" in out
    lines = spec.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("#") and "1|f1|A Short Paper" in lines and "3|f3|2.1.1 Recruitment" in lines
    entries, _ = finish.parse_toc_spec(spec.read_text(encoding="utf-8"))
    assert len(entries) == 9
    # the heading the page does not hold is caught by the placement check (weak: exit 2)
    marked = tmp_path / "marked.pdf"
    assert cli.main(["toc-bookmarks", str(pdf), "--spec", str(spec), "-o", str(marked)]) == 2
    assert "WEAK" in capsys.readouterr().out
    with pymupdf.open(marked) as doc:
        assert [t for _, t, _ in doc.get_toc()][:2] == ["A Short Paper", "ABSTRACT"]


def test_refusals(paper, tmp_path, capsys):
    pdf, export = paper
    assert cli.main(["toc-bookmarks", str(pdf), "--from-headings", str(tmp_path / "none"),
                     "--write-spec", str(tmp_path / "d.txt")]) == 1
    assert "math-export folder" in capsys.readouterr().err
    with pytest.raises(SystemExit):          # one source of entries, not both
        cli.main(["toc-bookmarks", str(pdf), "--from-headings", str(export), "--spec", "x.txt"])
    assert cli.main(["toc-bookmarks", str(pdf), "--from-headings", str(export),
                     "-o", str(tmp_path / "x.pdf")]) == 1          # a draft is not bookmarks
    assert "draft spec" in capsys.readouterr().err and not (tmp_path / "x.pdf").exists()
    taken = tmp_path / "taken.txt"
    taken.write_text("mine", "utf-8")
    assert cli.main(["toc-bookmarks", str(pdf), "--from-headings", str(export),
                     "--write-spec", str(taken)]) == 1
    assert taken.read_text("utf-8") == "mine"
    assert cli.main(["toc-bookmarks", str(pdf), "--spec", str(taken), "--write-spec",
                     str(tmp_path / "w.txt")]) == 1
    capsys.readouterr()
    empty = tmp_path / "empty"
    (empty / "pages").mkdir(parents=True)
    (empty / "pages" / "p001.md").write_text("no headings here\n", "utf-8")
    assert cli.main(["toc-bookmarks", str(pdf), "--from-headings", str(empty)]) == 1
    assert "no headings" in capsys.readouterr().err
