# SPDX-License-Identifier: AGPL-3.0-or-later
"""The page files of a math-export folder: pNNN.md, one per PDF page. The number has at
least three digits and more from page 1000 on, so names don't sort as text (p1000 would
come before p101) and a three-digit glob misses pages."""

from __future__ import annotations

import re
from pathlib import Path

PAGE_FILE = re.compile(r"p(?:\d{3}|[1-9]\d{3,})\.md", re.I)


def page_files(folder) -> list[Path]:
    """The pNNN.md files of ``folder`` in page order ([] if there is no such folder)."""
    return sorted((p for p in Path(folder).glob("p*.md") if PAGE_FILE.fullmatch(p.name)),
                  key=lambda p: int(p.stem[1:]))


def page_key(stem: str) -> str:
    """The sort key of a page's name: "p999" before "p1000"; a name that doesn't end in a
    number sorts as text."""
    return re.sub(r"\d+$", lambda m: m.group().zfill(12), stem)
