# SPDX-License-Identifier: AGPL-3.0-or-later
"""An index of the books md-assemble wrote (gpdf-cli md-index): index.md for people and
manifest.json for programs, from the front matter of the Markdown files themselves.

MD_DIR holds one folder per book, as md-assemble writes them: <slug>/<slug>.md (the
whole book) and NN-<chapter>.md files, each with YAML front matter. Every book becomes
one row of a table and one section with its note and its chapter files; paths are
relative to MD_DIR. A book's note comes from its book file (<slug>.json, the "notes"
key) when a folder of book files is given. Entries for books converted some other way
(a JSON list of ready entries) are added after them. No timestamps: a re-run on
unchanged files writes the same bytes. Every link is checked: one that leads nowhere is
listed (exit code 2). Existing files are replaced only with ``force``.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import unquote

SCHEMA = 1
INDEX, MANIFEST = "index.md", "manifest.json"
CHAPTER_FILE = re.compile(r"^\d{2,}-.+\.md$")
LINK = re.compile(r"\]\(([^)\s]+)\)")
KEYS = ("slug", "title", "authors", "edition", "year", "publisher", "language", "pages", "ocr",
        "pdf", "markdown", "chapters", "source_file", "notes")
INTRO = ("Markdown in one folder per book: the whole book plus one file per chapter, each "
         "with YAML front matter and `<!-- page N (printed p. M) -->` markers. "
         "`manifest.json` has the same data for programs.")


class MdIndexError(Exception):
    """The folder cannot be indexed; the message is meant for the user."""


def read_front(path) -> dict:
    """The front matter md-assemble wrote at the top of ``path`` ({} when there is none)."""
    text = Path(path).read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(": ")
        if not sep:
            continue
        try:
            out[key] = json.loads(value)
        except ValueError:
            out[key] = value
    return out


def _rel(md_dir, folder, target) -> str | None:
    """A path written relative to a book's folder, relative to MD_DIR."""
    if not target:
        return None
    if re.match(r"^[a-z]+://", target) or os.path.isabs(target):
        return target
    return Path(os.path.normpath(Path(folder.name) / target)).as_posix()


def book_entry(md_dir, folder, books=None) -> dict:
    whole = folder / f"{folder.name}.md"
    fm = read_front(whole)
    if not fm.get("title"):
        raise MdIndexError(f"{whole} has no front matter with a title (is it md-assemble's?)")
    chapters = []
    for f in sorted(p for p in folder.iterdir() if CHAPTER_FILE.match(p.name)):
        c = read_front(f)
        chapters.append({"file": f"{folder.name}/{f.name}", "chapter": c.get("chapter"),
                         "pages": c.get("pages"), "printed_pages": c.get("printed_pages")})
    notes = None
    if books:
        book_file = Path(books) / f"{folder.name}.json"
        if book_file.is_file():
            try:
                notes = json.loads(book_file.read_text(encoding="utf-8")).get("notes")
            except ValueError as e:
                raise MdIndexError(f"cannot read {book_file}: {e}") from None
    return {"slug": folder.name, "title": fm["title"], "authors": fm.get("authors") or [],
            "edition": fm.get("edition"), "year": fm.get("year"),
            "publisher": fm.get("publisher"), "language": fm.get("language"),
            "pages": fm.get("pages"), "ocr": fm.get("ocr"),
            "pdf": _rel(md_dir, folder, fm.get("pdf")),
            "markdown": f"{folder.name}/{whole.name}", "chapters": chapters,
            "source_file": fm.get("source_file"), "notes": notes}


def read_extra(path) -> list[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise MdIndexError(f"cannot read {path}: {e}") from None
    if not isinstance(data, list) or not all(isinstance(e, dict) and e.get("slug")
                                             and e.get("title") for e in data):
        raise MdIndexError(f"{path} must be a JSON list of entries with at least slug and title")
    out = []
    for e in data:
        unknown = sorted(set(e) - set(KEYS))
        if unknown:
            raise MdIndexError(f"{path}: entry '{e['slug']}' has unknown keys {unknown}")
        out.append({**{k: None for k in KEYS}, "authors": [], "chapters": [], **e})
    return out


def entries_of(md_dir, books=None, extra=None) -> list[dict]:
    md_dir = Path(md_dir)
    if not md_dir.is_dir():
        raise MdIndexError(f"no such folder: {md_dir}")
    folders = sorted(p for p in md_dir.iterdir() if p.is_dir() and (p / f"{p.name}.md").is_file())
    entries = [book_entry(md_dir, f, books) for f in folders]
    entries += read_extra(extra) if extra else []
    if not entries:
        raise MdIndexError(f"{md_dir} holds no book folders (<slug>/<slug>.md)")
    slugs = [e["slug"] for e in entries]
    twice = sorted({s for s in slugs if slugs.count(s) > 1})
    if twice:
        raise MdIndexError(f"more than one entry for {', '.join(twice)}")
    return entries


def _link(text, target) -> str:
    """A space or a bracket would end the link early in a Markdown reader."""
    for c in " ()":
        target = target.replace(c, f"%{ord(c):02X}")
    return f"[{text}]({target})"


def _cell(value) -> str:
    return "—" if value in (None, "", []) else str(value).replace("|", "\\|")


def index_text(entries, title="Index", intro=None) -> str:
    lines = [f"# {title}", "", (intro or INTRO).strip(), "",
             "| Slug | Title | Authors | Ed. | Year | Lang | Pages | OCR | PDF | Markdown |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for e in entries:
        md = _link(Path(e["markdown"]).name, e["markdown"]) if e["markdown"] else "—"
        pdf = _link("PDF", e["pdf"]) if e["pdf"] else "—"
        lines.append(f"| `{e['slug']}` | {_cell(e['title'])} | {_cell('; '.join(e['authors']))} | "
                     f"{_cell(e['edition'])} | {_cell(e['year'])} | {_cell(e['language'])} | "
                     f"{_cell(e['pages'])} | {_cell(e['ocr'])} | {pdf} | {md} |")
    for e in entries:
        lines += ["", f"## {e['title']} (`{e['slug']}`)", ""]
        if e["notes"]:
            lines += [e["notes"], ""]
        for c in e["chapters"]:
            pages = ""
            if c.get("pages"):
                printed = f", printed {c['printed_pages']}" if c.get("printed_pages") else ""
                pages = f" (file pages {c['pages']}{printed})"
            lines.append(f"- {_link(c.get('chapter') or Path(c['file']).stem, c['file'])}{pages}")
    return "\n".join(lines) + "\n"


def manifest_text(entries) -> str:
    return json.dumps({"schema": SCHEMA, "books": entries}, ensure_ascii=False, indent=1) + "\n"


def _missing(md_dir, targets) -> list[str]:
    out = []
    for t in targets:
        if not t or re.match(r"^[a-z]+://", t):
            continue
        path = Path(t) if os.path.isabs(t) else Path(md_dir) / t
        if not path.exists():
            out.append(t)
    return sorted(dict.fromkeys(out))


def check_links(md_dir, index, manifest) -> dict:
    """Links of an index text and paths of a manifest text that lead nowhere. A link may
    escape more than its spaces (a hand-edited index: %28, %C3%AD); it leads somewhere
    when the file exists under the name as written or under the unescaped one."""
    in_index = LINK.findall(index)
    dead = [unquote(m) for m in in_index
            if _missing(md_dir, [m.replace("%20", " ")]) and _missing(md_dir, [unquote(m)])]
    books = json.loads(manifest).get("books", [])
    in_manifest = [t for e in books for t in
                   [e.get("pdf"), e.get("markdown"), *[c.get("file") for c in e.get("chapters", [])]]]
    return {"index_links": len(in_index), "index_missing": sorted(dict.fromkeys(dead)),
            "manifest_paths": len([t for t in in_manifest if t]),
            "manifest_missing": _missing(md_dir, in_manifest)}


def write_index(md_dir, books=None, extra=None, intro=None, title="Index", force=False) -> dict:
    """Write MD_DIR/index.md and MD_DIR/manifest.json and check their links."""
    md_dir = Path(md_dir)
    entries = entries_of(md_dir, books, extra)
    there = [n for n in (INDEX, MANIFEST) if (md_dir / n).exists()]
    if there and not force:
        raise MdIndexError(f"{' and '.join(there)} already exist in {md_dir} "
                          "(pass --force to replace them)")
    index, manifest = index_text(entries, title, intro), manifest_text(entries)
    (md_dir / INDEX).write_text(index, encoding="utf-8", newline="\n")
    (md_dir / MANIFEST).write_text(manifest, encoding="utf-8", newline="\n")
    return {"books": len(entries), "chapters": sum(len(e["chapters"]) for e in entries),
            "written": [str(md_dir / INDEX), str(md_dir / MANIFEST)],
            **check_links(md_dir, index, manifest)}


def check_index(md_dir) -> dict:
    """Check the links of the index and manifest MD_DIR already holds; writes nothing."""
    md_dir = Path(md_dir)
    for n in (INDEX, MANIFEST):
        if not (md_dir / n).is_file():
            raise MdIndexError(f"{md_dir / n} not found")
    try:
        return check_links(md_dir, (md_dir / INDEX).read_text(encoding="utf-8"),
                           (md_dir / MANIFEST).read_text(encoding="utf-8"))
    except ValueError as e:
        raise MdIndexError(f"cannot read {md_dir / MANIFEST}: {e}") from None
