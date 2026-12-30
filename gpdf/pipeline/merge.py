# SPDX-License-Identifier: AGPL-3.0-or-later
"""Merge identical page resources of an open PDF: fonts, images, forms, colour spaces and
what they refer to, when their dictionaries and stored streams are the same byte for byte.

MuPDF's own merge (``save(garbage=3)`` or more) compares every object with every other: a
textbook with 100,000 objects had not finished after 55 s, against 6 s here. It also merges
objects that must stay apart though they look alike, such as two layers of the same name,
one switched on and one off. Here only objects that pages reach through /Resources are
merged, never a layer or anything of the page tree, the structure tree, the form or the
annotations. A page's own content streams stay its own, so that editing one page cannot
change another. Nothing is decoded or stored anew.
"""

from __future__ import annotations

import hashlib
import re

_REF = re.compile(r"(?<![\w.#])(\d+) 0 R\b")
_TYPE = re.compile(r"/Type\s*/(\w+)")
KEEP_APART = {"OCG", "OCMD", "Page", "Pages", "Catalog", "Annot", "StructElem",
              "StructTreeRoot", "Outlines", "ObjStm", "XRef", "Sig"}


def _outside_strings(text):
    """(is a literal string, piece) for the pieces of an object's source."""
    i = 0
    while (a := text.find("(", i)) >= 0:
        yield False, text[i:a]
        depth, k = 0, a
        while k < len(text):
            c = text[k]
            if c == "\\":
                k += 1
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if not depth:
                    break
            k += 1
        yield True, text[a:k + 1]
        i = k + 1
    yield False, text[i:]


def references(text) -> list[int]:
    """The objects an object's source refers to; text in strings does not count."""
    if "(" not in text:
        return [int(n) for n in _REF.findall(text)]
    return [int(n) for s, piece in _outside_strings(text) if not s for n in _REF.findall(piece)]


def repoint(text, canon) -> str:
    """``text`` with every reference to a key of ``canon`` replaced by its value."""
    def one(m):
        return f"{canon.get(int(m[1]), int(m[1]))} 0 R"

    if "(" not in text:
        return _REF.sub(one, text)
    return "".join(p if s else _REF.sub(one, p) for s, p in _outside_strings(text))


def _resources(doc, source, layers) -> set[int]:
    """The objects that the pages reach through their (own or inherited) /Resources."""
    todo, seen = [], set()
    for x, text in source.items():
        if (t := _TYPE.search(text)) and t[1] in ("Page", "Pages"):
            kind, value = doc.xref_get_key(x, "Resources")
            if kind != "null":
                todo += references(value)
    while todo:
        x = todo.pop()
        text = source.get(x)
        if x in seen or x in layers or text is None:
            continue
        t = _TYPE.search(text)
        if (t and t[1] in KEEP_APART) or "/Parent" in text:
            continue
        seen.add(x)
        todo += references(text)
    return seen


def merge_duplicates(doc) -> dict:
    """Point every reference at one copy of identical page resources of the open ``doc``;
    the other copies are left unused, for ``save(garbage=2)`` to drop. Returns {"objects":
    merged objects, "bytes": their stored stream bytes}."""
    source = {}
    for x in range(1, doc.xref_length()):
        try:
            text = doc.xref_object(x, compressed=True)
        except Exception:                                 # a damaged or free entry
            continue
        if text and text != "null":
            source[x] = text
    layers = set(references(doc.xref_get_key(doc.pdf_catalog(), "OCProperties")[1]))
    todo = _resources(doc, source, layers)
    stream = {x: hashlib.sha256(doc.xref_stream_raw(x)).digest() if doc.xref_is_stream(x)
              else b"" for x in todo}
    canon = {}
    now = {x: source[x] for x in sorted(todo)}
    while True:                                           # what refers to merged objects
        first, new = {}, {}                               # can be identical itself
        for x, text in now.items():
            k = first.setdefault((text, stream[x]), x)
            if k != x:
                new[x] = k
        if not new:
            break
        canon.update(new)
        now = {x: repoint(t, new) for x, t in now.items() if x not in new}
    for x in canon:                                       # a kept copy can be merged later on
        while canon[x] in canon:
            canon[x] = canon[canon[x]]
    for x, text in source.items():
        if x in canon or repoint(text, canon) == text:
            continue
        if text.startswith("<<"):
            for key in doc.xref_get_keys(x):
                kind, value = doc.xref_get_key(x, key)
                if kind in ("xref", "dict", "array") and (v := repoint(value, canon)) != value:
                    doc.xref_set_key(x, key, v)
        else:
            doc.update_object(x, repoint(text, canon))
    return {"objects": len(canon),
            "bytes": sum(len(doc.xref_stream_raw(x)) for x in canon if stream[x])}
