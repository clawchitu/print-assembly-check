"""Draws every part of table.json: `python -m pac.library.make`. The same table gives the same files, byte for byte.

A screw stands on z = 0 with the bottom of its head and points down; a pin, a nut and a bearing start at z = 0 and go up.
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


def tapping(length: float, diameter: float, head: float, height: float) -> bd.Part:
    """A pan head and a pointed end, as they mostly look: none of it was measured."""
    top = _rod(head, 0, height)
    top = bd.fillet(top.edges().sort_by(bd.Axis.Z)[-1], 0.6 * height)
    top -= bd.Pos(0, 0, height) * (bd.Box(0.6 * head, 0.22 * diameter, 0.8 * height) + bd.Box(0.22 * diameter, 0.6 * head, 0.8 * height))
    point = 0.9 * diameter
    return top + _rod(diameter, point - length, 0) + bd.Pos(0, 0, -length) * bd.Cone(0.15, diameter / 2, point, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))


def insert(diameter: float, length: float, thread: float) -> bd.Part:
    """The upper end at z = 0. The knurls are left out."""
    return _rod(diameter, -length, 0) - _rod(thread, -length - 1, 1)


def nut(across: float, thick: float, bore: float) -> bd.Part:
    return bd.extrude(bd.RegularPolygon(across / 2, 6, major_radius=False), thick) - _rod(bore, -1, thick + 1)


def bearing(bore: float, outer: float, width: float, corner: float) -> bd.Part:
    """One ring from the bore to the outside, balls and shields with it."""
    ring = _rod(outer, 0, width) - _rod(bore, -1, width + 1)
    return bd.fillet(ring.edges().filter_by(bd.GeomType.CIRCLE), corner)


def _block(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> bd.Part:
    return bd.Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * bd.Box(x1 - x0, y1 - y0, z1 - z0)


def sts3215() -> bd.Part:
    """The axis of the shaft is z, 0 is the face it comes out of; the long end is at -x. The hull at its largest."""
    near, far, half = 9.9, 9.9 - 45.23, 24.85 / 2
    hull = _block(near - 15.6, near, -half, half, -29.0, 0) + _block(far, near - 15.6, -half, half, 1.5 - 33.0, 1.5)
    hull += _block(far + 1, near - 15.6 - 3, -7, 7, 1.5, 1.5 + 0.6)
    return hull + _rod(5.9, 0, 3.7) + _rod(6.0, -29.0 - 4.1, -29.0)


def sts3215_horn() -> bd.Part:
    """The outer face at z = 0, the hub down."""
    horn = _rod(19.95, -2.5, 0) + _rod(9.0, -4.5, 0) - _rod(5.9, -4.5, -2.5) - _rod(3.2, -5, 1)
    for a in range(4):
        horn -= bd.Rot(0, 0, 90 * a) * bd.Pos(7.0, 0, 0) * bd.Cylinder(1.25, 10)
    return horn


def sc09() -> bd.Part:
    """As sts3215(): z along the shaft, 0 is the top of the gear cover, the long end at -x."""
    near, far, half = 23.3 / 2 - 5.7, -23.3 / 2 - 5.7, 12.1 / 2
    hull = _block(far, near, -half, half, -25.25, 21.45 - 25.25) + _block(near - 15.1, near, -half, half, 21.45 - 25.25, 0)
    ears = _block(-5.7 - 16.25, -5.7 + 16.25, -5.5, 5.5, 16.8 - 25.25, 18.4 - 25.25)
    for x in (-5.7 - 14.25, -5.7 + 14.25):
        ears -= bd.Pos(x, 0, 0) * bd.Cylinder(1.0, 60)
    return hull + ears + _rod(3.95, 0, 3.2)


def sc09_horn() -> bd.Part:
    """The short arm with one end, towards +x; the top of the arm at z = 0. As large as it can be: nobody measured how
    much of the sleeve is above the arm and how much below, so all of it is on both sides."""
    arm = bd.Circle(3.5) + bd.Polygon((0, -3), (15.5, -3), (18, -1.5), (18, 1.5), (15.5, 3), (0, 3), align=None)
    horn = bd.Pos(0, 0, -1.49) * bd.extrude(arm, 1.49) + _rod(5.8, -4.03, 2.54)
    horn -= _rod(4.05, -5, -0.6) + _rod(2.2, -5, 3)
    for x in (7.4, 9.75, 12.1, 14.4):
        horn -= bd.Pos(x, 0, 0) * bd.Cylinder(0.5, 10)
    return horn


SHAPES = {f.__name__: f for f in (cap_screw, pin, tapping, insert, nut, bearing, sts3215, sts3215_horn, sc09, sc09_horn)}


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
