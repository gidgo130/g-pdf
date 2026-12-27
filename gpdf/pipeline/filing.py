# SPDX-License-Identifier: AGPL-3.0-or-later
"""File finished PDFs into a library folder under their library names (gpdf-cli
library-copy), each copy checked against its source.

The spec is a text file, one `source|Name in the library.pdf` line per file (# lines are
comments; a relative source is relative to the spec's folder). A file is copied under a
temporary name, its SHA-256 compared with the source's, and only then given its name.
A file already there with the same bytes is left; one with other bytes is never replaced
unless asked to. Nothing is ever deleted. The record lists every file with its size and
SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

COPIED, SAME, REPLACED, REFUSED, MISSING = "copied", "same", "replaced", "refused", "missing"
FORBIDDEN = '<>:"/\\|?*'


class FilingError(Exception):
    """The spec or the folder cannot be used; the message is meant for the user."""


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def parse_spec(text, base) -> list[tuple[Path, str]]:
    """[(source, name)] of a filing spec; sources resolved against ``base``."""
    rows, names = [], set()
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        source, sep, name = line.rpartition("|")
        source, name = source.strip(), name.strip()
        if not sep or not source or not name:
            raise FilingError(f"spec line {n}: expected source|name, got {line!r}")
        if any(c in FORBIDDEN for c in name) or name.endswith((".", " ")) or name in (".", ".."):
            raise FilingError(f"spec line {n}: {name!r} cannot be a file name")
        if name.lower() in names:
            raise FilingError(f"spec line {n}: the name {name!r} is used twice")
        names.add(name.lower())
        path = Path(source)
        rows.append((path if path.is_absolute() else Path(base) / path, name))
    if not rows:
        raise FilingError("the spec names no files")
    return rows


def file_copies(spec, dest, replace=False, record=None, dry_run=False) -> dict:
    """Copy the files of the spec file ``spec`` into ``dest``; return the report."""
    spec = Path(spec)
    try:
        rows = parse_spec(spec.read_text(encoding="utf-8"), spec.parent)
    except OSError as e:
        raise FilingError(f"cannot read the spec {spec}: {e}") from None
    dest = Path(dest)
    if dest.exists() and not dest.is_dir():
        raise FilingError(f"{dest} is not a folder")
    out = []
    for source, name in rows:
        target = dest / name
        row = {"source": str(source), "target": str(target), "status": MISSING}
        out.append(row)
        if not source.is_file():
            continue
        digest = sha256(source)
        row.update(bytes=source.stat().st_size, sha256=digest)
        if target.exists():
            if sha256(target) == digest:
                row["status"] = SAME
                continue
            if not replace:
                row["status"] = REFUSED
                continue
            row["status"] = REPLACED
        else:
            row["status"] = COPIED
        if dry_run:
            continue
        dest.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dest, prefix=".gpdf-", suffix=".tmp")
        os.close(fd)
        try:
            shutil.copy2(source, tmp)
            if sha256(tmp) != digest:
                raise FilingError(f"the copy of {source} does not match its source: "
                                  f"{target} was not written")
            os.replace(tmp, target)
            tmp = None
        finally:
            if tmp and os.path.exists(tmp):
                os.remove(tmp)
    report = {"folder": str(dest), "dry_run": dry_run, "files": out,
              "counts": {s: sum(r["status"] == s for r in out)
                         for s in (COPIED, SAME, REPLACED, REFUSED, MISSING)}}
    if record:
        Path(record).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8", newline="\n")
    return report


def exit_code(report) -> int:
    """0 every file is in place; 2 some were refused or their source is missing."""
    return 2 if report["counts"][REFUSED] or report["counts"][MISSING] else 0
