"""Text that goes into reports."""
from __future__ import annotations

import re
from pathlib import Path


def reason(exc: Exception, *folders: Path) -> str:
    """What went wrong, without the folders of this computer: it ends up in files that are passed on.
    `folders` are the ones known to be in play; anything else that looks like a path loses its folders."""
    text = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
    known = {str(q) for f in (*folders, Path.home()) for q in (f, f.absolute(), f.resolve())} - {".", "/"}
    for k in sorted(known, key=len, reverse=True):
        text = re.sub(re.escape(k) + r"[\\/]?", "", text)
    text = re.sub(r"(?:[A-Za-z]:)?[\\/](?:[^\\/\s'\"]+[\\/])+", "", text)
    return text.strip() or type(exc).__name__


def one_line(text) -> str:
    """Text from a package on one line and without control characters, so that it can neither pass for a
    line of the report nor change what a terminal shows."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())
