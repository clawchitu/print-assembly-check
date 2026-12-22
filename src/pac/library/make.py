"""Draws every part of table.json: `python -m pac.library.make`. The same table gives the same files, byte for byte.

A screw stands on z = 0 with the bottom of its head and points down; a pin starts at z = 0 and goes up.
"""
from __future__ import annotations

import hashlib
import io
import json
import math

import build123d as bd

from . import HERE, STEPS, _items, table

DAY = "2026-12-22T00:00:00"             # in the head of every file: the time it was drawn would make another fingerprint


def _rod(d: float, z0: float, z1: float) -> bd.Part:
    return bd.Pos(0, 0, z0) * bd.Cylinder(d / 2, z1 - z0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))


def cap_screw(length: float, diameter: float, head: float, height: float, key: float, socket: float) -> bd.Part:
    """The thread is drawn as a plain rod, as wide as the thread is said to be."""
    top = bd.Pos(0, 0, height - socket) * bd.extrude(bd.RegularPolygon(key / 2, 6, major_radius=False), socket)
    shank = _rod(diameter, -length, 0)
    shank = bd.chamfer(shank.edges().sort_by(bd.Axis.Z)[0], 0.1 * diameter)
    return _rod(head, 0, height) + shank - top


def pin(length: float, diameter: float, chamfer: float) -> bd.Part:
    """`chamfer` is how long the ends are; how steep they are is a guess, 15 degrees to the axis."""
    r = diameter / 2
    end = bd.Cone(r - chamfer * math.tan(math.radians(15)), r, chamfer, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))
    return end + _rod(diameter, chamfer, length - chamfer) + bd.Pos(0, 0, length) * bd.Rot(180, 0, 0) * end


SHAPES = {"cap_screw": cap_screw, "pin": pin}


def draw(item) -> bytes:
    said = dict(item.draw)
    shape = SHAPES[said.pop("shape")](**said)
    if len(shape.solids()) != 1:
        raise ValueError(f"{item.id}: not one solid")
    out = io.BytesIO()
    bd.export_step(shape.solid(), out, timestamp=DAY)
    return out.getvalue()


def main() -> None:
    STEPS.mkdir(exist_ok=True)
    files = {}
    for item in _items(table()):
        data = draw(item)
        item.file.write_bytes(data)
        files[item.id] = hashlib.sha256(data).hexdigest()
    for old in STEPS.glob("*.step"):
        if old.stem not in files:
            old.unlink()
    (HERE / "files.json").write_text(json.dumps(files, indent=1) + "\n", "utf-8")
    print(f"{len(files)} parts")


if __name__ == "__main__":
    main()
