# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copying pages between PDFs without losing their layers (optional content groups).

A layer is an object that page content, form XObjects and annotations refer to; whether it
shows is said once per file, in the catalog's /OCProperties. ``Document.insert_pdf`` copies
the layer objects but not that entry, and a layer no /OCProperties lists is always visible:
hidden content turned up after an undo, a duplicate, an extract or a split.

``insert_pages`` is ``insert_pdf`` plus the missing half. Each copied layer either becomes
one the target already has (``same``: the pages come from this very document), or joins the
target's list with the state it has in the source. A file without layers takes the plain
``insert_pdf`` path.

No Qt here: gpdf.core and gpdf.pipeline both use it. It relies on PyMuPDF's ``Graftmaps``
and ``mupdf`` bindings; re-check if the PyMuPDF pin changes (tests/test_layers.py).
"""

from __future__ import annotations

import pymupdf
from pymupdf import mupdf

KEY = "OCProperties"


def _get(obj, key: str):
    """``obj[key]`` with references followed; test ``.m_internal`` for "is there"."""
    return mupdf.pdf_resolve_indirect(mupdf.pdf_dict_gets(obj, key))


def _items(arr) -> list:
    return [mupdf.pdf_array_get(arr, i) for i in range(mupdf.pdf_array_len(arr))]


def _nums(arr) -> list[int]:
    return [mupdf.pdf_to_num(o) for o in _items(arr)]


def _names(obj, default: str) -> set[str]:
    """A name or an array of names as a set."""
    if mupdf.pdf_is_name(obj):
        return {mupdf.pdf_to_name(obj)}
    return {mupdf.pdf_to_name(o) for o in _items(obj)} or {default}


def _catalog(raw: pymupdf.Document):
    return _get(mupdf.pdf_trailer(pymupdf._as_pdf_document(raw)), "Root")


def _properties(raw: pymupdf.Document):
    return _get(_catalog(raw), KEY)


def has_layers(raw: pymupdf.Document) -> bool:
    return raw.xref_get_key(raw.pdf_catalog(), KEY)[0] != "null"


def get_properties(raw: pymupdf.Document) -> mupdf.PdfObj:
    """The catalog's /OCProperties entry, for ``set_properties``. ``insert_pages`` never
    changes that object, it puts a new one in its place, so this is enough to undo it."""
    return mupdf.pdf_dict_gets(_catalog(raw), KEY)


def set_properties(raw: pymupdf.Document, value: mupdf.PdfObj) -> None:
    if value.m_internal:
        mupdf.pdf_dict_puts(_catalog(raw), KEY, value)
    else:
        mupdf.pdf_dict_dels(_catalog(raw), KEY)
    # MuPDF reads the states once, at the first render, and pdf_read_ocg returns that
    # copy; free it (the binding leaves the pointer) so the next render reads them again.
    pdf = pymupdf._as_pdf_document(raw).m_internal
    mupdf.ll_pdf_drop_ocg(pdf)
    pdf.ocg = None


def insert_pages(dst: pymupdf.Document, src: pymupdf.Document,
                 same: dict[int, int] | None = None, **kwargs) -> dict[int, int]:
    """``dst.insert_pdf(src, **kwargs)`` with the layers kept. ``same`` maps layers of
    ``src`` to the layers of ``dst`` they are (by xref). Returns that map for every layer
    the copied pages use."""
    if not has_layers(src):
        dst.insert_pdf(src, **kwargs)
        return {}
    pdf = pymupdf._as_pdf_document(dst)
    first_new = dst.xref_length()
    dst.insert_pdf(src, final=0, **kwargs)          # final=0: keep the graft map
    graft = dst.Graftmaps[src._graft_id]
    try:
        end = dst.xref_length()
        copies = {}                                 # layer in src -> its copy in dst
        for ocg in _items(_get(_properties(src), "OCGs")):
            # an object already copied is only looked up; one no page uses is made now
            n = mupdf.pdf_to_num(mupdf.pdf_graft_mapped_object(graft, ocg))
            if first_new <= n < end:
                copies[mupdf.pdf_to_num(ocg)] = n
        same = {s: same[s] for s in copies if s in (same or {})}
        if same:
            _repoint(pdf, range(first_new, end), {copies[s]: d for s, d in same.items()})
        new = {s: d for s, d in copies.items() if s not in same}
        if new:
            _add(dst, src, new, graft)
        return {**new, **same}
    finally:
        dst.Graftmaps[src._graft_id] = None


def _repoint(pdf, xrefs, to: dict[int, int]) -> None:
    """Make the objects ``xrefs`` refer to ``to[n]`` where they refer to ``n``."""
    def new_ref(val):
        return mupdf.pdf_new_indirect(pdf, to[mupdf.pdf_to_num(val)], 0)

    def walk(obj):
        if mupdf.pdf_is_dict(obj):
            for i in range(mupdf.pdf_dict_len(obj)):
                val = mupdf.pdf_dict_get_val(obj, i)
                if not mupdf.pdf_is_indirect(val):
                    walk(val)
                elif mupdf.pdf_to_num(val) in to:
                    mupdf.pdf_dict_put(obj, mupdf.pdf_dict_get_key(obj, i), new_ref(val))
        elif mupdf.pdf_is_array(obj):
            for i, val in enumerate(_items(obj)):
                if not mupdf.pdf_is_indirect(val):
                    walk(val)
                elif mupdf.pdf_to_num(val) in to:
                    mupdf.pdf_array_put(obj, i, new_ref(val))

    for x in xrefs:
        walk(mupdf.pdf_resolve_indirect(mupdf.pdf_new_indirect(pdf, x, 0)))


def _add(dst, src, new: dict[int, int], graft) -> None:
    """List the copied layers ``new`` in ``dst``'s /OCProperties, each with the state,
    lock, group and place in the panel it has in ``src``'s default configuration. A layer
    hidden there is hidden here. Two files' layers are never merged, even if the names are
    the same. Alternate configurations (/Configs) are not copied."""
    pdf = pymupdf._as_pdf_document(dst)
    s_config, old = _get(_properties(src), "D"), _properties(dst)

    # new dicts and arrays throughout: undo puts the old ones back (get_properties)
    def dict_of(obj):
        return mupdf.pdf_copy_dict(obj) if mupdf.pdf_is_dict(obj) else mupdf.pdf_new_dict(pdf, 4)

    def array_of(values, old=None):
        arr = (mupdf.pdf_copy_array(old) if old is not None and mupdf.pdf_is_array(old)
               else mupdf.pdf_new_array(pdf, len(values)))
        for v in values:
            mupdf.pdf_array_push(arr, v)
        return arr

    def extend(holder, key, values):
        if values:
            mupdf.pdf_dict_puts(holder, key, array_of(values, _get(holder, key)))

    def ref(n):
        return mupdf.pdf_new_indirect(pdf, n, 0)

    def mapped(arr):
        return [ref(new[n]) for n in _nums(arr) if n in new]

    def copy_keys(from_, to, *keys):
        for key in keys:
            value = _get(from_, key)
            if value.m_internal:
                mupdf.pdf_dict_puts(to, key, mupdf.pdf_graft_mapped_object(graft, value))

    props, config = dict_of(old), dict_of(_get(old, "D"))
    had_layers = mupdf.pdf_array_len(_get(old, "OCGs")) > 0
    if not had_layers:
        copy_keys(s_config, config, "Intent", "ListMode")

    # state: /BaseState, then /ON, then /OFF, as MuPDF reads them
    base_on = mupdf.pdf_to_name(_get(s_config, "BaseState")) != "OFF"
    listed_on, listed_off = (set(_nums(_get(s_config, k))) for k in ("ON", "OFF"))
    s_intent = _names(_get(s_config, "Intent"), "View")
    d_intent = _names(_get(config, "Intent"), "View")
    on, off = [], []
    for s, d in new.items():
        own = _names(_get(ref(d), "Intent"), "View")
        # MuPDF hides a layer whose intent the configuration doesn't name
        counts = "All" in s_intent or bool(own & s_intent)
        shown = counts and s not in listed_off and (base_on or s in listed_on)
        (on if shown else off).append(ref(d))
        if counts and not ("All" in d_intent or own & d_intent):
            mupdf.pdf_dict_puts(ref(d), "Intent", mupdf.pdf_new_name(min(d_intent)))
    extend(props, "OCGs", [ref(d) for d in new.values()])
    extend(config, "ON", on)
    extend(config, "OFF", off)
    extend(config, "Locked", mapped(_get(s_config, "Locked")))

    # radio buttons: at most one of a group shows
    groups = [mapped(g) for g in _items(_get(s_config, "RBGroups"))]
    extend(config, "RBGroups", [array_of(g) for g in groups if len(g) > 1])

    rules = []                                      # states set by viewing, printing, exporting
    for rule in _items(_get(s_config, "AS")):
        members = mapped(_get(rule, "OCGs"))
        if members:
            out = mupdf.pdf_new_dict(pdf, 3)
            copy_keys(rule, out, "Event", "Category")
            extend(out, "OCGs", members)
            rules.append(out)
    extend(config, "AS", rules)

    # without /Order a viewer lists every layer: don't start one that has only the new ones
    if not had_layers or _get(config, "Order").m_internal:
        extend(config, "Order", _order(pdf, _get(s_config, "Order"), new, graft))

    mupdf.pdf_dict_puts(props, "D", config)
    set_properties(dst, mupdf.pdf_add_object(pdf, props))


def _order(pdf, order, new, graft, depth=0) -> list:
    """The entries of an /Order array that name a layer in ``new``: layers, and nested
    arrays (the children of the layer before them, or a group headed by a label)."""
    out, parent_kept = [], False
    if depth > 20:                                  # an array that holds itself
        return out
    for item in _items(order):
        n, value = mupdf.pdf_to_num(item), mupdf.pdf_resolve_indirect(item)
        if not mupdf.pdf_is_array(value):
            parent_kept = n in new
            if parent_kept:
                out.append(mupdf.pdf_new_indirect(pdf, new[n], 0))
            continue
        kids = _order(pdf, value, new, graft, depth + 1)
        label = mupdf.pdf_array_get(value, 0)
        labelled = mupdf.pdf_is_string(label)
        if not kids:
            continue
        if not labelled and not parent_kept:        # their parent layer stayed behind
            out.extend(kids)
            continue
        arr = mupdf.pdf_new_array(pdf, len(kids) + 1)
        if labelled:
            mupdf.pdf_array_push(arr, mupdf.pdf_graft_mapped_object(graft, label))
        for k in kids:
            mupdf.pdf_array_push(arr, k)
        out.append(arr)
    return out
