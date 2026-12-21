"""Low-level geometry helpers on top of build123d / OpenCascade.

Parts of this file are adapted from OpenAI community-plugins
`plugins/physical-engineering/scripts/assembly_fit.py` and `verify_geometry.py`
(Apache-2.0, commit 7df7a41). See THIRD_PARTY_NOTICES.md. Changes are marked
"Modified:" next to each adapted function.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

import build123d as bd


def digest(path: Path) -> str:
    """SHA-256 of a file. Adapted from physical-engineering engineering.digest (unchanged logic)."""
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def load_step(path: Path) -> bd.Shape:
    shape = bd.import_step(str(path))
    solids = shape.solids()
    if not solids or any(not 0 < s.volume < math.inf for s in solids):
        raise ValueError(f"{Path(path).name}: no valid solids")
    if len(shape.faces()) > sum(len(s.faces()) for s in solids):
        # a surface has no volume, so every collision test would silently see through it
        raise ValueError(f"{Path(path).name}: has surfaces that do not belong to a solid")
    return shape
