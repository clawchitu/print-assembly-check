"""Text that goes into reports."""
from __future__ import annotations

import re


def reason(exc: Exception) -> str:
    """What went wrong, without the folders of this computer: it ends up in files that are passed on."""
    text = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
    return re.sub(r"(?:[A-Za-z]:)?[\\/](?:[^\\/\s'\"]+[\\/])+", "", text) or type(exc).__name__


def one_line(text) -> str:
    """Text from a package on one line, so that it cannot pass for a line of the report."""
    return " ".join(str(text).split())
