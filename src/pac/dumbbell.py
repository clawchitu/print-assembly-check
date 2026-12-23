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

One rigid body is only the pin and the one part that it bites and that has the rest of the disc. Where one part is held by one screw it can still turn on
it, so what holds the pin in turn is not one with it. That the part turns on the pin itself does no harm: a disc round its axis stays that disc.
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
ROUND = 0.5             # mm: material so close round a hole belongs to what the hole is in
TRIES = 6               # discs on one side that are looked at in full


@dataclass
class Disc:
    at: tuple[float, float, float]      # the middle of its face that looks to the ring
    radius: float
    part: str                           # that has it; the pin is in its middle


@dataclass
class Proof:
    at: tuple[float, float, float]      # the middle of the ring
    radius: float                       # of the ring, on the inside
    discs: tuple[Disc, Disc]


@dataclass
class End:
    """Where a disc may be: in the pin itself, or in what it bites."""
    part: str
    pin: geom.Body                      # one solid
    solid: geom.Body                    # one solid: of the part, or again of the pin
    core: float                         # radius of the hole that the pin fills; 0 for the pin itself
    need: float                         # radius of the disc


def ring(solid: geom.Body, r: float, z: float, plane: bd.Plane) -> bool:
    """Whether a whole ring round the axis, THICK wide and high, lies in this one solid."""
    return _full(plane, geom.cylinder_z(r + THICK, z, z + THICK) - geom.cylinder_z(r, z - 1, z + THICK + 1), [solid])


def disc(end: End, z: float, plane: bd.Plane) -> bool:
    """Whether a whole disc, THICK high, lies in the solid and the pin together, with nothing but the solid outside of its hole."""
    whole = geom.cylinder_z(end.need, z, z + THICK)
    return _full(plane, whole, [end.pin, end.solid]) and (end.core == 0 or _full(plane, whole - geom.cylinder_z(end.core + CLEAR, z - 1, z + THICK + 1), [end.solid]))


def bar(solid: geom.Body, z0: float, z1: float, plane: bd.Plane) -> bool:
    """Whether the axis runs through material of this one solid all the way."""
    return _full(plane, geom.cylinder_z(BAR, z0, z1), [solid])


def bitten(part: geom.Body, z0: float, z1: float, r: float, plane: bd.Plane) -> geom.Body | None:
    """The solid of a part that a hole of this radius is in; None when that is not just one, for nobody says that they are tied to each other."""
    near = plane.from_local_coords(geom.cylinder_z(r + ROUND, z0, z1))
    found = [one for one in _solids(part) if geom.common_pieces(one, near)]
    return found[0] if len(found) == 1 else None


def _solids(part: geom.Body) -> list[geom.Body]:
    return [geom.Body([s], s[1]) for s in part.solids]


def _full(plane: bd.Plane, shape: bd.Shape, bodies: list[geom.Body]) -> bool:
    return geom.left_over(plane.from_local_coords(shape), bodies) <= geom.VOLUME_EPS


def prove(part: geom.Body, holes: list[tuple[float, float, float]], pin: tuple[str, bd.Shape], bites: dict[str, tuple[geom.Body, float, float]], printed: set[str],
          head: float, plane: bd.Plane) -> Proof | None:
    """`holes`: (z0, z1, the widest it may be) of the holes of the part round this pin, along the axis of `plane`. `bites`: what the pin bites, each as its
    `bitten` solid, the radius of that hole, and the radius that it has at least outside. `head`: the radius that the head of the pin has at least.
    Both are inf when nothing is said of them. The part and the pin have to be one solid each."""
    shaft = geom.body(pin[1])
    if len(shaft.solids) != 1 or len(part.solids) != 1:         # one of them may come off while another one stays
        return None
    box = geom.to_local(plane, pin[1]).bounding_box()
    lo, hi = box.min.Z, box.max.Z
    for z0, z1, wide in holes:
        if z1 - z0 < THICK:
            continue
        for r in (wide / 2 + CLEAR + w for w in WIDER):
            at = next((z for z in _spread(z0, z1 - THICK) if ring(part, r, z, plane)), None)
            if at is None:
                continue
            need = r + SURFACE_TOL + LIP
            ends = [End(name, shaft, solid, core, need + (SURFACE_TOL if name in printed else 0.0)) for name, solid, core, least in
                    ((pin[0], shaft, 0.0, head), *((n, *b) for n, b in bites.items())) if least >= need]
            below = _disc(ends, _steps(at - THICK, lo, -1), plane)
            above = _disc(ends, _steps(at + THICK, hi - THICK, 1), plane) if below else None
            if below and above and bar(shaft, below[0], above[0] + THICK, plane):
                def spot(z: float) -> tuple[float, float, float]:
                    return tuple(plane.from_local_coords(bd.Vector(0, 0, z)))
                return Proof(spot(at + THICK / 2), r, (Disc(spot(below[0] + THICK), *below[1:]), Disc(spot(above[0]), *above[1:])))
            break               # a wider ring only needs wider discs
    return None


def _disc(ends: list[End], heights: list[float], plane: bd.Plane) -> tuple[float, float, str] | None:
    """The nearest one: (height, radius, the part that has it)."""
    tries = 0
    for z in heights:
        for e in ends:
            rim = [plane.from_local_coords(bd.Vector(.99 * e.need * math.cos(a), .99 * e.need * math.sin(a), z + h)) for h in (CLEAR, THICK - CLEAR) for a in (math.tau * i / 8 for i in range(8))]
            if not all(_within(e.solid.box, p) and bd.Solid(e.solid.solids[0][0]).is_inside(p) for p in rim):
                continue
            if (tries := tries + 1) > TRIES:
                return None
            if disc(e, z, plane):
                return z, e.need, e.part
    return None


def _spread(a: float, b: float) -> list[float]:
    """The middle first: at the ends there may be a chamfer."""
    return sorted((a + (b - a) * k / (HEIGHTS - 1) for k in range(HEIGHTS)), key=lambda z: abs(z - (a + b) / 2)) if b > a else [a]


def _steps(start: float, end: float, way: int) -> list[float]:
    """From next to the ring outwards."""
    return [start + way * LOOK * k for k in range(math.floor((end - start) * way / LOOK + 1e-6) + 1)]


def _within(box: geom.Corners, p: bd.Vector) -> bool:
    return all(box[0][i] <= c <= box[1][i] for i, c in enumerate(p))
