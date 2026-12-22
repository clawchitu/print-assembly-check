"""Text that goes into reports."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path


def reason(exc: Exception, *folders: Path) -> str:
    """What went wrong, without the folders of this computer: it ends up in files that are passed on.
    `folders` are the ones known to be in play; anything else that looks like a path loses its folders."""
    text = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
    known = {str(q) for f in (*folders, Path.home()) for q in (f.absolute(), f.resolve())} - {"/"}
    for k in sorted(known, key=len, reverse=True):
        text = re.sub(re.escape(k) + r"[\\/]?", "", text)
    text = re.sub(r"(?:[A-Za-z]:)?[\\/](?:[^\\/\s'\"]+[\\/])+", "", text)
    return text.strip() or type(exc).__name__


def mm(x: float) -> str:
    """Two decimals, and never "-0.00"."""
    return f"{round(x, 2) + 0.0:.2f}"


def toward(way) -> str:
    x = [round(v, 3) + 0.0 for v in way]
    named = {(1, 0, 0): "+X", (-1, 0, 0): "-X", (0, 1, 0): "+Y", (0, -1, 0): "-Y", (0, 0, 1): "+Z", (0, 0, -1): "-Z"}
    return named.get(tuple(x), f"({', '.join(f'{v:g}' for v in x)}) 方向")


def one_line(text) -> str:
    """Text from a package on one line and without control characters, so that it can neither pass for a
    line of the report nor change what a terminal shows."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())


def canonical(data) -> bytes:
    """The one way to write this down, for a fingerprint."""
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def deeper(data, levels: int) -> bool:
    """Whether lists and objects are nested deeper than this. Nothing written here is, and too deep a file crashes a program."""
    rows = [data]
    for _ in range(levels):
        rows = [v for x in rows for v in (x.values() if isinstance(x, dict) else x) if isinstance(v, (dict, list))]
    return bool(rows)


def no_twins(pairs: list) -> dict:
    """A key written twice shows a reader one value and a program the other."""
    if len(dict(pairs)) != len(pairs):
        raise ValueError("同一个键写了两遍")
    return dict(pairs)


def tidy(x):
    """Numbers as they go into the report: the last digits differ from one machine to the next."""
    if isinstance(x, float) and math.isfinite(x):
        return round(x, 6) + 0.0        # + 0.0: no -0.0
    if isinstance(x, dict):
        return {k: tidy(v) for k, v in x.items()}
    return [tidy(v) for v in x] if isinstance(x, (list, tuple)) else x
