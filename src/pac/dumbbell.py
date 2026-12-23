"""A ring round a bar with a disc at both ends does not come off, however it is turned: the proof that a part stays on its screw or pin.

A flat circle K of radius r is solid in one part. In what is one rigid body with the pin there is a straight bar, and round each of its ends a flat disc
of a radius b > r with that end in its middle. The bar goes through the area of K. Then it always does. For that to change, on some way
of moving that goes through no material,
- the bar would have to pass K itself, and both are solid; or
- an end c of the bar would have to come into the area of K. That area and the disc round c then meet in a line through c (or lie in one plane).
  Of the chord of K through c on this line one end is no further from c than r, so it lies in the disc: K and the disc are in each other; or
- the bar would have to lie down in the plane of K. As it leads through the area, it meets K, or both its ends are in the area: see above.
Nothing is asked of how round the hole is, of its play, or of angles, and it says nothing about how far the part can move.

So three things are looked at, each by cutting the real solids out of a simple shape and seeing that nothing is left of it: `ring`, `disc`, `bar`.
How they are found does not matter; what is not found is left for a person.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import build123d as bd

from . import geom
from .shallow import SURFACE_TOL

THICK = 0.8             # mm: a ring or a disc that is thinner, or a ring that is narrower, may give way
LIP = 0.2               # mm: so much wider than the ring the discs still are with every size at its worst
BAR = 0.1               # mm: radius of the bar that is looked for in the material
LOOK = 0.2              # mm between the heights at which a disc is looked for
WIDER = (0.0, 0.1, 0.25, 0.5)           # mm: how much further out than the hole says the ring is looked for (it may be chamfered, or drawn beside the pin)
HEIGHTS = 5             # places along the hole at which it is looked for
CLEAR = 0.02            # mm: a wall is not cut along itself
TRIES = 6               # discs on one side that are looked at in full


@dataclass
class Disc:
    at: tuple[float, float, float]      # the middle of its face that looks to the ring
    radius: float
    parts: list[str]


@dataclass
class Proof:
    at: tuple[float, float, float]      # the middle of the ring
    radius: float                       # of the ring, on the inside
    discs: tuple[Disc, Disc]


def ring(solid: geom.Body, r: float, z: float, plane: bd.Plane) -> bool:
    """Whether a whole ring round the axis, THICK wide and high, lies in this one solid."""
    return _full(plane, geom.cylinder_z(r + THICK, z, z + THICK) - geom.cylinder_z(r, z - 1, z + THICK + 1), [solid])


def disc(bodies: list[geom.Body], b: float, z: float, plane: bd.Plane) -> bool:
    """Whether a whole disc, THICK high, lies in these together."""
    return _full(plane, geom.cylinder_z(b, z, z + THICK), bodies)


def bar(bodies: list[geom.Body], z0: float, z1: float, plane: bd.Plane) -> bool:
    """Whether the axis runs through material of these all the way."""
    return _full(plane, geom.cylinder_z(BAR, z0, z1), bodies)


def _full(plane: bd.Plane, shape: bd.Shape, bodies: list[geom.Body]) -> bool:
    return geom.left_over(plane.from_local_coords(shape), bodies) <= geom.VOLUME_EPS


def prove(part: geom.Body, holes: list[tuple[float, float, float]], rigid: dict[str, geom.Body], printed: set[str], pin: str, shrink: float, plane: bd.Plane) -> Proof | None:
    """`holes`: (z0, z1, the widest it may be) of the holes of the part round this pin, along the axis of `plane`. `rigid`: what is one with the pin, itself among them;
    `shrink`: how much smaller its head may be than it is drawn (radius)."""
    ends = [plane.to_local_coords(bd.Vector(x, y, z)).Z for (x, y, z) in _corners(rigid[pin].box)]
    lo, hi = min(ends), max(ends)
    for z0, z1, wide in holes:
        if z1 - z0 < THICK:
            continue
        for r in (wide / 2 + CLEAR + w for w in WIDER):
            at = next((z for z in _spread(z0, z1 - THICK) if any(ring(geom.Body([s], s[1]), r, z, plane) for s in part.solids)), None)
            if at is None:
                continue
            b = r + SURFACE_TOL + LIP + shrink
            below = _disc(rigid, printed, b, _steps(at - THICK, lo, -1), plane)
            above = _disc(rigid, printed, b, _steps(at + THICK, hi - THICK, 1), plane) if below else None
            if below and above and bar(list(rigid.values()), below[0], above[0] + THICK, plane):
                def spot(z: float) -> tuple[float, float, float]:
                    return tuple(plane.from_local_coords(bd.Vector(0, 0, z)))
                return Proof(spot(at + THICK / 2), r, (Disc(spot(below[0] + THICK), *below[1:]), Disc(spot(above[0]), *above[1:])))
            break               # a wider ring only needs wider discs
    return None


def _disc(rigid: dict[str, geom.Body], printed: set[str], b: float, heights: list[float], plane: bd.Plane) -> tuple[float, float, list[str]] | None:
    """The nearest one: (height, radius, the parts it lies in)."""
    solids = {n: [bd.Solid(s) for s, _ in body.solids] for n, body in rigid.items()}
    tries = 0
    for z in heights:
        rim = [plane.from_local_coords(bd.Vector(k * b * math.cos(a), k * b * math.sin(a), z + THICK / 2)) for k in (0.99, 0.0) for a in (math.tau * i / 8 for i in range(8 if k else 1))]
        if not all(any(_within(rigid[n].box, p) and s.is_inside(p) for n in rigid for s in solids[n]) for p in rim):
            continue
        if (tries := tries + 1) > TRIES:
            return None
        where = plane.from_local_coords(geom.cylinder_z(b, z, z + THICK))
        parts = [n for n in rigid if geom.common_pieces(where, rigid[n])]
        wide = b + (SURFACE_TOL if printed & set(parts) else 0.0)
        if disc(list(rigid.values()), wide, z, plane):
            return z, wide, parts
    return None


def _spread(a: float, b: float) -> list[float]:
    """The middle first: at the ends there may be a chamfer."""
    return sorted((a + (b - a) * k / (HEIGHTS - 1) for k in range(HEIGHTS)), key=lambda z: abs(z - (a + b) / 2)) if b > a else [a]


def _steps(start: float, end: float, way: int) -> list[float]:
    """From next to the ring outwards."""
    return [start + way * LOOK * k for k in range(math.floor((end - start) * way / LOOK + 1e-6) + 1)]


def _within(box: geom.Corners, p: bd.Vector) -> bool:
    return all(box[0][i] <= c <= box[1][i] for i, c in enumerate(p))


def _corners(box: geom.Corners) -> list[tuple[float, float, float]]:
    return [(x, y, z) for x in (box[0][0], box[1][0]) for y in (box[0][1], box[1][1]) for z in (box[0][2], box[1][2])]
