# SPDX-License-Identifier: AGPL-3.0-or-later
"""File finished PDFs into a library folder under their library names (gpdf-cli
library-copy), each copy checked against its source.

The spec is a text file, one `source|Name in the library.pdf` line per file (# lines are
comments; a relative source is relative to the spec's folder). A file is copied under a
temporary name, its SHA-256 compared with the source's, and only then given its name.
A file already there with the same bytes is left; one with other bytes is never replaced
unless asked to, and then it is first copied into a folder for replaced files and
compared (a file already kept there under the name with other bytes stops the
replacement). Nothing is ever deleted. The record lists every file with its size and
SHA-256.

gpdf-cli replace-file puts one checked file in place of files that exist (a cleaned scan
in its working folder and in the library), and keeps each replaced file in a folder first:
the old file is copied there under its own name and compared, then the new file is copied
over it and compared. A file already kept under that name with other bytes stops that
replacement; a target that already is the new file is left, so a second run changes
nothing.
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


def _copy_checked(source, target, digest) -> None:
    """Copy ``source`` to ``target`` under a temporary name; it gets its name only when its
    SHA-256 is ``digest``."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".gpdf-", suffix=".tmp")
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


def file_copies(spec, dest, replace=False, record=None, dry_run=False, keep=None) -> dict:
    """Copy the files of the spec file ``spec`` into ``dest``; return the report. With
    ``replace``, a file in ``dest`` that has the name and other bytes is replaced, after it
    was copied into the folder ``keep``."""
    spec = Path(spec)
    if replace and keep is None:
        raise FilingError("--replace needs --keep DIR, a folder for the files it replaces")
    try:
        rows = parse_spec(spec.read_text(encoding="utf-8"), spec.parent)
    except OSError as e:
        raise FilingError(f"cannot read the spec {spec}: {e}") from None
    dest = Path(dest)
    if dest.exists() and not dest.is_dir():
        raise FilingError(f"{dest} is not a folder")
    if replace:
        keep = Path(keep)
        if keep.exists() and not keep.is_dir():
            raise FilingError(f"{keep} is not a folder")
        if keep.exists() and dest.exists() and os.path.samefile(keep, dest):
            raise FilingError("the folder for the replaced files is the library folder itself")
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
            old, kept = sha256(target), keep / name
            row.update(old_bytes=target.stat().st_size, old_sha256=old, kept=str(kept))
            if kept.exists() and sha256(kept) != old:
                row["status"] = REFUSED
                continue
            row["status"] = REPLACED
            if not dry_run and not kept.exists():
                _copy_checked(target, kept, old)
        else:
            row["status"] = COPIED
        if dry_run:
            continue
        _copy_checked(source, target, digest)
    report = {"folder": str(dest), "dry_run": dry_run, "files": out,
              "counts": {s: sum(r["status"] == s for r in out)
                         for s in (COPIED, SAME, REPLACED, REFUSED, MISSING)}}
    if record:
        Path(record).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8", newline="\n")
    return report


def replace_files(new, targets, keep, sha=None, record=None, dry_run=False) -> dict:
    """Put the file ``new`` in place of each of ``targets``, keeping every replaced file in
    the folder ``keep`` under its own name first. ``sha``: the SHA-256 ``new`` must have
    (the file that was checked). Returns the report."""
    new, keep = Path(new), Path(keep)
    if not new.is_file():
        raise FilingError(f"no such file: {new}")
    digest = sha256(new)
    if sha and digest != sha.strip().lower():
        raise FilingError(f"{new} is not the file that was checked: its SHA-256 is {digest}")
    if keep.exists() and not keep.is_dir():
        raise FilingError(f"{keep} is not a folder")
    targets = [Path(t) for t in targets]
    for target in targets:
        if target.exists() and os.path.samefile(new, target):
            raise FilingError(f"{target} is the new file itself")
        if keep.exists() and target.parent.exists() and os.path.samefile(keep, target.parent):
            raise FilingError(f"the folder for the replaced files is the folder of {target}")
    out, kept_as = [], {}                   # name in the keep folder -> SHA-256 held under it
    for target in targets:
        row = {"target": str(target), "status": MISSING}
        out.append(row)
        if not target.is_file():
            continue
        old = sha256(target)
        if old == digest:
            row["status"] = SAME
            continue
        kept = keep / target.name
        row.update(old_bytes=target.stat().st_size, old_sha256=old, kept=str(kept))
        key = target.name.lower()
        if key not in kept_as and kept.exists():
            kept_as[key] = sha256(kept)
        if kept_as.setdefault(key, old) != old:
            row["status"] = REFUSED
            continue
        row["status"] = REPLACED
        if dry_run:
            continue
        if not kept.exists():
            _copy_checked(target, kept, old)
        _copy_checked(new, target, digest)
    report = {"new": str(new), "bytes": new.stat().st_size, "sha256": digest,
              "keep": str(keep), "dry_run": dry_run, "files": out,
              "counts": {s: sum(r["status"] == s for r in out)
                         for s in (REPLACED, SAME, REFUSED, MISSING)}}
    if record:
        Path(record).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8", newline="\n")
    return report


def exit_code(report) -> int:
    """0 every file is in place; 2 some were refused or their source is missing."""
    return 2 if report["counts"][REFUSED] or report["counts"][MISSING] else 0
