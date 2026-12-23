# SPDX-License-Identifier: AGPL-3.0-or-later
"""gpdf-cli math-verdict-places: a verdict's '<page_id>: display (N)' place gets the id of the
one display tagged N on that file page; landmarks, missing and doubled tags stay unresolved."""

import json

import pytest

from gpdf import cli
from gpdf.pipeline.mathocr import verdictplaces as vp


def rec(rid, tag, kind="display"):
    return {"id": rid, "file": int(rid[1:4]), "kind": kind, "tag": tag}


RECS = [rec("p010-d01", "3.1"), rec("p010-d02", "3.2"), rec("p010-d03", None), rec("p010-d04", "3.3"),
        rec("p010-i01", None, "inline"), rec("p011-d01", "3.4"), rec("p011-d02", "3.4"), rec("p011-d03", "2'")]


@pytest.mark.parametrize("place, numbers", [
    ("display (3.1)", [("3.1", None)]),
    ("eq. (3.1)", [("3.1", None)]),
    ("(3.1)", [("3.1", None)]),
    ("(3.1), (3.2) and (3.3)", [("3.1", None), ("3.2", None), ("3.3", None)]),
    ("eqs. (3.1)-(3.3)", [("3.1", "3.3")]),
    ("displays (3.1) to (3.3); eq. (4)", [("3.1", "3.3"), ("4", None)]),
    ("para 2 and display (3.2)", [("3.2", None)]),
    ("display (3) and the sentence after it", [("3", None)]),
    ("display (32.45a)", [("32.45a", None)]),
    ("display (2′)", [("2'", None)]),
    # landmarks
    ("sentence after (3.1)", []),
    ("display after (3.1)", []),
    ("para after (3.1) and (3.2)", []),
    ("line before eq. (3.1), line 2", []),
    ("text between (3.1) and display (3.2)", []),
    ("para after (3.1); display (3.2)", [("3.2", None)]),
    # quotations, other parentheses, no number
    ("para 1 'by (3.1), (3.2) follows'", []),
    ("item (2) of the list", []),
    ("condition (i)", []),
    ("last paragraph", []),
])
def test_only_numbers_named_as_the_formula(place, numbers):
    assert vp.named_numbers(place) == numbers


def test_one_display_with_the_tag_on_that_page():
    assert vp.resolve_place(RECS, 10, "display (3.2)") == {"ids": ["p010-d02"], "unresolved": []}
    assert vp.resolve_place(RECS, 10, "(3.1)-(3.3)")["ids"] == ["p010-d01", "p010-d02", "p010-d04"]
    assert vp.resolve_place(RECS, 11, "display (2')")["ids"] == ["p011-d03"]
    assert vp.resolve_place(RECS, 10, "sentence after (3.2)") is None


def test_missing_doubled_and_odd_numbers_stay_unresolved():
    r = vp.resolve_place(RECS, 10, "displays (3.1), (3.4)")       # (3.4) is on the next page
    assert r["ids"] == ["p010-d01"] and r["unresolved"][0]["number"] == "3.4"
    r = vp.resolve_place(RECS, 11, "display (3.4)")
    assert r["ids"] == [] and "p011-d01, p011-d02" in r["unresolved"][0]["why"]
    r = vp.resolve_place(RECS, 10, "(3.1)-(4.2)")
    assert r["ids"] == [] and "plain run" in r["unresolved"][0]["why"]


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")


def test_cli_writes_a_new_file_and_leaves_the_items(tmp_path, capsys):
    folder = tmp_path / "book-addendum"
    folder.mkdir()
    write_jsonl(folder / "formulas.jsonl", RECS)
    rows = [{"rq": "rq-1", "verdict": "yes", "items": ["book-2001_f010: display (3.1)", "p010-d03"]},
            {"rq": "rq-2", "verdict": "yes", "items": ["book-2001_f010: para after (3.1)"]},
            {"rq": "rq-3", "verdict": "yes", "items": ["other-1999_f010: display (3.1)"]}]
    v = tmp_path / "verdicts.jsonl"
    write_jsonl(v, rows)
    before = v.read_bytes()
    out = tmp_path / "resolved.jsonl"
    args = ["math-verdict-places", str(v), "--folder", f"book-2001={folder}", "--out", str(out)]
    assert cli.main(args) == cli.EXIT_OK
    assert "1 formula ids for 1 places in 1 rows" in capsys.readouterr().out
    got = [json.loads(s) for s in out.read_text("utf-8").splitlines()]
    assert got[0].pop("items_resolved") == [
        {"place": "book-2001_f010: display (3.1)", "ids": ["p010-d01"], "unresolved": []}]
    assert got == rows and v.read_bytes() == before
    assert cli.main(args) == cli.EXIT_ERROR                       # never writes over a file
    assert "exists" in capsys.readouterr().err


def test_cli_exit_code_2_when_a_number_is_unresolved(tmp_path, capsys):
    write_jsonl(tmp_path / "formulas.jsonl", RECS)
    v = tmp_path / "verdicts.jsonl"
    write_jsonl(v, [{"rq": "rq-9", "items": ["b_f011: display (3.4)"]}])
    args = ["math-verdict-places", str(v), "--folder", f"b={tmp_path}", "--out", str(tmp_path / "o.jsonl")]
    assert cli.main(args) == cli.EXIT_UNREVIEWED
    assert "rq-9" in capsys.readouterr().out
    assert cli.main(args[:3] + ["no-equals-sign", "--out", str(tmp_path / "p.jsonl")]) == cli.EXIT_ERROR
