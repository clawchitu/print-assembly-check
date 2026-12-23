"""Putting a part, or a whole sub-assembly, where it goes: whether it is clear of the others there, and on the way.

The way is what the description says: straight along `path.dir`, with the last `approach_mm` specified. In the frame used here it runs
towards local -Z. Everything is as it is drawn: a part that could be turned out of the way is not.
"""
from __future__ import annotations

import itertools
import math
from functools import cached_property
from typing import Iterator

import build123d as bd
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface

from . import geom, motion, shallow
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, design_limit, engine_limit, measured
from .gears import meshing
from .holes import POSITION_TOL
from .package import Package, Step
from .rough import KIND_ZH, MODEL_SLACK
from .text import toward

ROUTE_STEP = 0.5        # mm between extra witnesses inside a rough model
CONTACT_TOL = 0.01      # mm: first contact is located to this resolution
SIDE_DIRS = 24          # directions tried around the way
SIDE_FINE = 0.25        # mm: stop halving a lateral trial displacement below this
SIDE_TOL = 0.005        # mm: room to the side is found to this resolution
SEATED = 0.01           # mm: two flat faces no further apart than this touch
SEAT_TILT = 1e-5        # two such faces are parallel, and one runs along the way
SEATED_AREA = 1.0       # mm2, estimated: less than this is an edge or a corner, not a face to rest on
SEAT_SKIN = 1e-3        # mm: a face that is turned a hair from the way is still flat to this
FIT_DEPTH = 0.5         # mm, estimated: a round part has to be this deep in a round hole, once it is home, to be a fit of the two
MOSTLY = 0.75           # share, estimated: a round wall with this much of it there still holds from all sides
SIDES_MAX = 8           # flat sides of a part that are used to tell what is near it
FITS_MAX = 3            # a part with more of them than this is looked at as if it had none: every one doubles the work
SEATS_APART = 135       # degrees, estimated: two such faces that look this far apart or more have the part between them, like a wedge
SEAT_CUT = 1e-5         # mm: how far above the face the cut is when it is about whether the part gets past at all
AXES = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
OTHER_WAYS = 24         # directions tried when the written one is shut
LOCATED_REACH = 2.0     # mm: looked this far for what a part is said to be located by


def _label(pkg: Package, name: str) -> str:
    p = pkg.parts[name]
    return p.label + (f"（{KIND_ZH[p.model]}）" if p.model != "exact" else "")


class Route:
    """What moves in a `place` or `join`, what stands there, and how they meet."""

    def __init__(self, pkg: Package, step: Step, dir_=None):
        """`dir_`: another direction than the one that is written."""
        self.pkg, self.step = pkg, step
        self.moving = pkg.carried(step)
        self.fixed = [n for n in pkg.installed_before(step.id) if n not in self.moving]
        self.way = step.raw.get("path")
        if dir_ is not None:
            self.way = self.way | {"dir": list(dir_)}
        self.length = float(self.way["approach_mm"]) if self.way else 0.0
        self.plane = geom.axis_plane((0, 0, 0), self.way["dir"]) if self.way else bd.Plane.XY
        self.doubts = []
        self.side = None
        self.access = None
        self.what = pkg.parts[step.part].label if step.part else f"{step.raw['sub']} 这一摊"

    @cached_property
    def shapes(self) -> dict[str, bd.Shape]:
        return {n: geom.to_local(self.plane, self.pkg.parts[n].shape) for n in (*self.moving, *self.fixed)}

    @cached_property
    def bodies(self) -> dict[str, geom.Body]:
        return {n: geom.body(s) for n, s in self.shapes.items()}

    @cached_property
    def parts(self):
        return {n: motion.Part(s, self.bodies[n]) for n, s in self.shapes.items()}

    @cached_property
    def outside(self):
        return motion.outside([self.bodies[m] for m in self.moving], (self.bodies[f] for f in self.fixed), self.length)

    @cached_property
    def _features(self) -> dict[str, np.ndarray]:
        return {}

    def level(self, m: str, f: str, reach: float) -> list[float]:
        """Witnesses only. Include the centres of curved features as well as the rims."""
        for n in (m, f):
            if n not in self._features:
                self._features[n] = geom.features(self.shapes[n])
        a, b = self._features[m], self._features[f]
        near = np.all([(a[:, None, i] <= b[None, :, i + 3] + reach) & (b[None, :, i] <= a[:, None, i + 3] + reach) for i in (0, 1)], axis=0)
        i, j = np.nonzero(near)
        at = np.unique(np.concatenate([b[j, q] - a[i, p] for p in (2, 5) for q in (2, 5)] +
                                      [(b[j, 2] + b[j, 5] - a[i, 2] - a[i, 5]) / 2]))
        at = np.unique(np.r_[0., at[(at > 0) & (at < self.length)], self.length])
        return [float(t) for t in (*at, *((at[1:] + at[:-1]) / 2))]

    def rough(self, *names: str) -> list[str]:
        return [n for n in names if self.pkg.parts[n].model != "exact"]

    def pieces(self, m: str, f: str, t: float) -> list[bd.Solid]:
        """What a moving part has in common with one that stands there, `t` before it is home."""
        return geom.common_pieces(self.bodies[f], self.bodies[m].shifted(0, 0, t))

    def pairs(self, t: float = 0.0) -> Iterator[tuple[str, str]]:
        for m in self.moving:
            at = self.bodies[m].shifted(0, 0, t)
            yield from ((m, f) for f in self.fixed if at.near(self.bodies[f]))

    def certain(self, m: str, f: str, pieces: list[bd.Solid], t: float) -> bool:
        """They meet in reality too: exact models, or deep enough inside those that are not."""
        for s in pieces if self.rough(m, f) else []:
            p = geom.inside_point(s)
            if all(geom.depth_inside(self.shapes[n], p if n == f else p - bd.Vector(0, 0, t)) > MODEL_SLACK for n in self.rough(m, f)):
                return True
        return bool(pieces) and not self.rough(m, f)

    def close(self, m: str, f: str) -> bool:
        """Nothing in common where they are drawn, but one is a sketch, and may be bigger."""
        return any(self.pkg.parts[n].model == "schematic" for n in (m, f)) and geom.closer_than(self.shapes[m], self.shapes[f], MODEL_SLACK)

    def label(self, name: str) -> str:
        return _label(self.pkg, name)

    @cached_property
    def at_home(self) -> tuple[list[tuple[str, str, list[bd.Solid]]], list[tuple[str, str, list[bd.Solid]]]]:
        """(pairs that surely overlap once it is home, pairs of which nobody can tell)."""
        sure, open_ = [], []
        for m in self.moving:
            for f in self.fixed:
                both = self.pieces(m, f, 0.0) if self.bodies[m].near(self.bodies[f]) else []
                if self.certain(m, f, both, 0.0):
                    sure.append((m, f, both))
                elif both or self.close(m, f):
                    open_.append((m, f, both))
        return sure, open_

    def world(self, p: bd.Vector) -> bd.Vector:
        return self.plane.from_local_coords(p)

    @cached_property
    def contacts(self) -> tuple[tuple | None, tuple | None]:
        """On the way: (the first contact as it is drawn, the first that is certain), each (still to go, moving, standing,
        what they have in common)."""
        asked = self.length
        inside = any(self.pieces(m, f, asked) for m, f in self.pairs(asked))
        if inside:
            self.length = self.outside
        drawn = sure = None
        for m in self.moving:
            for f in self.fixed:
                result = self._travel(m, f, self.length, 0.0)
                if result.status == UNCHECKED:
                    self.doubts.append(f"{self.label(m)} 和 {self.label(f)}：{result.reason}")
                if result.status != FAIL:
                    continue
                hit = result.at, m, f, result.pieces
                if drawn is None or hit[0] > drawn[0]:
                    drawn = hit
                if not self.certain(m, f, hit[3], hit[0]):
                    # A shallow hit in a rough model is inconclusive. Only a deeper witness can settle it.
                    for k in range(1, math.ceil(hit[0] / ROUTE_STEP) + 1):
                        t = max(0., hit[0] - k * ROUTE_STEP)
                        if self.certain(m, f, self.pieces(m, f, t), t):
                            hit = self._first(m, f, t, t + ROUTE_STEP, True)
                            break
                    else:
                        continue
                if sure is None or hit[0] > sure[0]:
                    sure = hit
        if not drawn and self.outside > asked:
            for m in self.moving:
                for f in self.fixed:
                    result = self._travel(m, f, self.outside, asked)
                    if result.status != PASS:
                        self.access = m, result
                        break
                if self.access:
                    break
            if self.access:
                self.side = self._side_entry()
            else:
                self.length = self.outside
        return drawn, sure

    def _travel(self, m: str, f: str, start: float, end: float) -> motion.Result:
        """As `motion.travel`. When that cannot tell and the part slides along a face of the other one, what lies under that face
        is left out: the part is on the other side of it all the way, so it cannot be what is in the way."""
        result = motion.travel(self.parts[m], self.parts[f], self.pkg.parts[f].label, start, end)
        if result.status == UNCHECKED and (over := self.over(m, f, SEAT_CUT)) != f:
            again = motion.travel(self.parts[m], self.parts[over], self.pkg.parts[f].label, start, end) if over else motion.Result(PASS, f, 0.0)
            return again if again.status == PASS else result
        return result

    @cached_property
    def seats(self) -> dict[tuple[str, str], list[tuple[bd.Vector, float]]]:
        """The flat faces a part rests on once it is home and slides along on the way there: (moving, standing) -> [(which way
        the face of the moving part looks, how far out it is)]. All of the part is on its own side of it. Nothing when they
        shut it in from opposite sides, by one part or by several: that is a tight fit, not a rest."""
        out: dict = {}
        for m in self.moving if self.way else []:
            if self.rough(m):
                continue
            for u, far in _outer_faces(self.shapes[m]):
                skin = self.bodies[m].shifted(*(u * 2 * SEATED))
                for f in self.fixed:
                    if self.rough(f) or not skin.near(self.bodies[f]) or not any(
                            (q + u).length <= SEAT_TILT and abs(p.dot(u) - far) <= SEATED for p, q in self._flats(f)):
                        continue
                    under = [s for s in geom.common_pieces(self.bodies[f], skin) if _out(s, -u) <= SEATED - far]
                    if sum(abs(s.volume) for s in under) >= SEATED_AREA * SEATED:
                        out.setdefault((m, f), []).append((u, far))
        angles = sorted(math.atan2(u.Y, u.X) for rows in out.values() for u, _ in rows)
        gaps = [b - a for a, b in zip(angles, [*angles[1:], angles[0] + 2 * math.pi])] if angles else []
        opposite = any(math.pi - abs(abs(a - b) - math.pi) >= math.radians(SEATS_APART) - SEAT_TILT for a in angles for b in angles)
        return out if gaps and max(gaps) > math.pi + 1e-3 and not opposite else {}

    def _flats(self, f: str) -> list[tuple[bd.Vector, bd.Vector]]:
        return [(face.center(), face.normal_at()) for face in self.shapes[f].faces() if face.geom_type == bd.GeomType.PLANE]

    def over(self, m: str, f: str, skin: float = SEAT_SKIN) -> str | None:
        """What of a standing part lies above the faces the moving one slides along, by a name of its own in `shapes`, `bodies`
        and `parts`; the part itself when there is no such face, None when nothing does."""
        if not (rows := self.seats.get((m, f))):
            return f
        size = 4 * max(math.dist(*b.box) + max(abs(v) for c in b.box for v in c) for b in (self.bodies[m], self.bodies[f]))
        return self._less(f, f"{f} over {m} {skin}", [_half(u, far - skin, size) for u, far in rows])

    def _less(self, f: str, name: str, cuts: list[bd.Shape]) -> str | None:
        if name not in self.shapes:
            shape = self.shapes[f]
            try:
                for c in cuts:
                    shape = geom.cut_solids(shape, c) if shape.solids() else shape
            except ValueError:          # nothing is left out then
                return f
            self.shapes[name] = shape
            self.bodies[name] = geom.body(shape)
            self.parts[name] = motion.Part(shape, self.bodies[name])
        return name if self.bodies[name].solids else None

    def without_teeth(self, m: str, f: str, name: str) -> list[tuple[str, str]] | None:
        """Which pairs of what is left of the two are to be looked at instead of (m, name), when they are a pair of gears by the
        description and by their models: how deep the teeth reach into each other is what `gears` is about. The toothed piece of
        one wheel is left out, then that of the other: so all is seen but the one against the other. None: they are no such pair."""
        for g in self.pkg.gears:
            if {g["a"]["part"], g["b"]["part"]} != {m, f} or not (cut := {n: geom.to_local(self.plane, s) for n, s in self._meshing(g).items()}):
                continue
            pairs = (m, self._less(name, f"{name} less teeth of {m}", [cut[f]])), (self._less(m, f"{m} less teeth of {f}", [cut[m]]), name)
            return [p for p in pairs if all(p)]
        return None

    def _meshing(self, gear: dict) -> dict[str, bd.Shape]:
        if gear["id"] not in self._pairs_of_gears:
            self._pairs_of_gears[gear["id"]] = meshing(self.pkg, gear)
        return self._pairs_of_gears[gear["id"]]

    @cached_property
    def _pairs_of_gears(self) -> dict[str, dict[str, bd.Shape]]:
        return {}

    def apart_from_fits(self, m: str, f: str, names: tuple[str, str]) -> tuple[list[tuple[str, str]], list[float]]:
        """A round place of one part that ends up in a round hole of the other, on one axis along the way, and no looser than what
        `fit_rules.slip_max_clearance` says of a sliding fit (0.4 mm on the diameter unless the package says otherwise, estimated; the same
        limit by which the fits of pins are judged), and no tighter on any side than `tight_max_clearance` leaves: how much room is there is a matter of fits. Which pairs of what is left of the two are to be
        looked at instead of `names`, what is left of them already, and the room of the fits. For every fit either the wall of its hole is left out or what
        is on its axis, each way once: so all is seen of both but that wall against what is in the hole."""
        fits, rules = {}, self.pkg.fit_rules
        for inner, outer in ((m, f), (f, m)) if not self.rough(m, f) else ():
            shafts = _round_walls(self.shapes[inner], False)
            for h in _round_walls(self.shapes[outer], True) if shafts else []:
                for s in shafts:
                    wide, off = h.diameter - s.diameter, math.dist((h.x, h.y), (s.x, s.y))
                    if (wide <= rules["slip_max_clearance"] + 1e-6 and 2 * (wide / 2 - off) > rules["tight_max_clearance"] + 1e-6 and off <= POSITION_TOL and
                            min(h.z1, s.z1) - max(h.z0, s.z0) >= FIT_DEPTH):
                        fits.setdefault((inner, *(round(v, 4) for v in (h.diameter, s.diameter, h.x, h.y))), []).append((outer, h, s))
        if not 0 < len(fits) <= FITS_MAX:
            return [names], []
        more, options = self.pkg.rules["passage_min"], []
        for (inner, *_), rows in fits.items():
            walls, (lo, hi) = [], self.bodies[inner].box
            for outer, h, s in rows:
                a, b = h.z0 - more, h.z1 + more         # with the chamfer it begins with
                walls.append(geom.cylinder_z(h.diameter / 2 + more, a, b, h.x, h.y) - geom.cylinder_z(h.diameter / 2 - SEAT_SKIN, a - 1, b + 1, h.x, h.y))
            options.append(((outer, walls), (inner, [geom.cylinder_z(s.diameter / 2 + SEAT_SKIN, lo[2] - 1, hi[2] + 1, s.x, s.y)])))
        out = []
        for k, chosen in enumerate(itertools.product(*options)):
            pair = [self._less(n, f"{n} without its fits, {k}, {m} {f}", cuts) if (cuts := [c for w, cs in chosen if w == p for c in cs]) else n for p, n in zip((m, f), names)]
            if all(pair):
                out.append(tuple(pair))
        return out, [(h.diameter - s.diameter) / 2 - math.dist((h.x, h.y), (s.x, s.y)) for rows in fits.values() for _, h, s in rows]

    def clear_from_outside(self, first: list[tuple[str, str]] = ()) -> bool:
        """Shown to be clear all the way in, with nothing left open. `first`: pairs to begin with."""
        self.length = self.outside
        pairs = dict.fromkeys((*first, *((m, f) for m in self.moving for f in self.fixed)))
        return (all(self._travel(m, f, self.outside, 0.0).status == PASS for m, f in pairs)
                and not self.sketches())

    def too_shallow(self, pairs: list[tuple[str, str]], home: bool) -> tuple[str, dict] | None:
        """(why, details) when these overlaps are no deeper than printed faces may be off. `home`: only where it ends up."""
        def clear(x: float, y: float, z: float) -> bool:
            for m in self.moving:
                at = self.bodies[m].shifted(x, y, z)
                near = [f for f in self.fixed if not home or at.near(self.bodies[f])]
                part = None if home else motion.Part(bd.Pos(x, y, z) * self.shapes[m])
                if any(geom.common_pieces(self.bodies[f], at) if home else motion.travel(part, self.parts[f], f, self.length, 0.0).status != PASS for f in near):
                    return False
            return True
        most = shallow.limit(self.pkg, pairs)
        got = shallow.depth(most, clear)
        return (shallow.text(self.pkg, pairs, got, most, self.plane), shallow.details(pairs, got, most, self.plane)) if got else None

    def other_way(self, pair: tuple[str, str]) -> tuple[float, float, float] | None:
        """Another straight way that is clear, the nearest to the one that is written: along the axes and across the part's
        own flat faces. `pair`: who met on the written one."""
        said = bd.Vector(*self.way["dir"]).normalized()
        faces = [f for m in self.moving for f in self.pkg.parts[m].shape.faces() if f.geom_type == bd.GeomType.PLANE]
        found: list[bd.Vector] = []
        for v in (*(bd.Vector(*a) for a in AXES), *(f.normal_at() * k for f in sorted(faces, key=lambda f: -f.area) for k in (1, -1))):
            if len(found) < OTHER_WAYS and all(v.dot(o) < 1 - 1e-6 for o in (said, *found)):
                found.append(v)
        for v in sorted(found, key=lambda v: -v.dot(said)):
            way = tuple(round(x, 12) + 0.0 for x in v)          # fewer digits, and a snug slot at an angle is shut
            try:
                if Route(self.pkg, self.step, way).clear_from_outside([pair]):
                    return way
            except motion.Unproved:
                continue
        return None

    def _side_entry(self):
        """The whole lot must get to the specified start along the same line."""
        return motion.from_the_side({m: bd.Pos(0, 0, self.length) * self.shapes[m] for m in self.moving}, {f: self.shapes[f] for f in self.fixed},
                                    SIDE_DIRS, lambda m, f: MODEL_SLACK if self.schematic(m, f) else 0.0)

    def schematic(self, m, f):
        return "schematic" in (self.pkg.parts[m].model, self.pkg.parts[f].model)

    def room_proof(self, m, f, reach):
        if self.side:
            _, parts, length = self.side
            result = motion.travel(parts[m], parts[f], f, length, 0.0, reach)
            if result.status != PASS:
                return result
        return motion.travel(self.parts[m], self.parts[f], f, self.length, 0.0, reach)

    def _room_within(self, m: str, f: str, reach: float) -> bool:
        """Whether there is `reach` of room, shown without what lies further out than that from the flat sides of the moving part: a wall
        that runs along the way at one distance is near all the way, and there is no end to looking at it place by place."""
        if self.side:
            return False
        sides = _outer_faces(self.shapes[m])[:SIDES_MAX]
        size = 4 * max(math.dist(*b.box) + max(abs(v) for c in b.box for v in c) for b in (self.bodies[m], self.bodies[f]))
        near = self._less(f, f"{f} within {reach} of {m}", [_half(u, far + reach + SIDE_TOL / 2, size) for u, far in sides]) if sides else f
        return near is None or near != f and motion.travel(self.parts[m], self.parts[near], f, self.length, 0.0, reach).status == PASS

    def _first(self, m: str, f: str, hi: float, lo: float, sure: bool) -> tuple:
        """`hi`: they meet with this much to go; `lo`: they did not yet, or it is where the way starts."""
        def meet(t):
            both = self.pieces(m, f, t)
            return both if both and (not sure or self.certain(m, f, both, t)) else []
        if lo == hi or meet(lo):
            return lo, m, f, meet(lo)
        while lo - hi > CONTACT_TOL:
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if meet(mid) else (mid, hi)
        return hi, m, f, meet(hi)

    def _side(self, m: str, f: str, t: float, d: float, angle: float) -> list[bd.Solid]:
        return geom.common_pieces(self.bodies[f], self.bodies[m].shifted(d * math.cos(angle), d * math.sin(angle), t))

    def room(self, m: str, f: str, reach: float, heights: list[float]) -> tuple[float, float, float] | None:
        """(least room to the side, where, at which angle) between two parts at some places on the way; None: more than
        `reach`. They must not meet at any of them."""
        best, (lo, hi), (a, b), known = None, self.bodies[m].box, self.bodies[f].box, []
        checked = None
        for t in heights:
            if best and best[0] != checked:         # as much room at another place: what was asked of it was answered
                checked = best[0]
                if best[0] <= SIDE_TOL or self.room_proof(m, f, best[0] - SIDE_TOL).status == PASS or self._room_within(m, f, best[0] - SIDE_TOL):
                    break
            far = best[0] if best else reach
            if not (lo[2] + t < b[2] and a[2] < hi[2] + t and all(lo[i] - far < b[i] and a[i] < hi[i] + far for i in (0, 1))):
                continue
            if any(d - abs(t - u) >= far for u, d in known):       # it cannot have come nearer than it moved
                continue
            d, p, q = geom.nearest(self.shapes[m].moved(bd.Location((0, 0, t))), self.shapes[f])
            known.append((t, d))
            if d >= far:                    # there is at least as much room to the side as there is at all
                continue
            way = q - p
            if d > SIDE_TOL and abs(way.Z) <= motion.EPS and self._side(m, f, t, min(far, d + 2 * SIDE_TOL), math.atan2(way.Y, way.X)):
                best = (d, t, math.atan2(way.Y, way.X))
                continue
            for k in range(SIDE_DIRS):      # nearest above or below: look around
                angle, c = 2 * math.pi * k / SIDE_DIRS, best[0] if best else reach
                while c > max(d, SIDE_TOL) and not self._side(m, f, t, c, angle):
                    c = c / 2 if c > SIDE_FINE else 0.0
                if c <= max(d, SIDE_TOL):
                    continue
                near = d
                while c - near > SIDE_TOL:
                    mid = (near + c) / 2
                    near, c = (near, mid) if self._side(m, f, t, mid, angle) else (mid, c)
                best = (c, t, angle)
        return best

    def sketches(self) -> list[tuple[str, str, list]]:
        """Pairs that do not meet on the way as they are drawn, but one is a sketch, and a bigger one might be in the way:
        too close at its side, or anywhere once home. To end up against what it is located by is what is meant."""
        by = self.step.raw.get("located_by", [])
        return [(m, f, []) for m in self.moving for f in self.fixed if self.schematic(m, f)
                and (f not in by and self.close(m, f) or self.room_proof(m, f, MODEL_SLACK).status != PASS)]

    def rides_on(self, m: str, f: str, t: float, reach: float) -> bool:
        """A pocket around the head of a screw, or a bore around a pin: that one part stops it on two opposite sides."""
        if not any(s.action == "insert" and (f in s.brings or m in s.brings) for s in self.pkg.steps):
            return False
        meets = [any(self._side(m, f, t, reach / c, 2 * math.pi * k / SIDE_DIRS) for c in (1, 2, 4)) for k in range(SIDE_DIRS)]
        return any(meets[k] and meets[k + SIDE_DIRS // 2] for k in range(SIDE_DIRS // 2))


def check_put(sess, step: Step) -> list[Item]:
    r = Route(sess.pkg, step)
    deps, sid = [*r.moving, *r.fixed], step.id
    out = []
    for key, title, fn in (("final_clear", "放到位后和已装件不重叠", _home_item), ("path", "放得进去吗：从外面放到位的路线", _path_item),
                           ("passage", "放进去的路上，旁边留的空够不够", _passage_item)):
        iid = f"{sid}.{key}"
        if key == "path" and not r.way:
            out.append(unchecked(iid, sid, title, "只看了放到位以后重不重叠，没查放进去的路线" + ("；写了靠哪件定位，没写从哪边进，用不上" if step.raw.get("located_by") else ""), deps, [f"steps.{sid}.path"]))
        elif key != "passage" or r.way:
            out.append(guarded(iid, sid, title, deps, lambda: fn(r, iid, title, deps) if not (bad := _bad_parts(r.pkg, deps)) else unchecked(iid, sid, title, "；".join(bad), deps)))
    return out


def _round_walls(shape: bd.Shape, inward: bool) -> list[geom.Bore]:
    """The cylinders along local Z that go most of the way round, holes or what is round outside. A slot may run into them:
    unlike in `geom.bores` they only have to hold what is in them from all sides."""
    walls: dict = {}
    for face in shape.faces():
        if face.geom_type != bd.GeomType.CYLINDER:
            continue
        surface = BRepAdaptor_Surface(face.wrapped, True).Cylinder()
        at, way = surface.Axis().Location(), surface.Axis().Direction()
        if math.hypot(way.X(), way.Y()) > SEAT_TILT:
            continue
        p, n, box = face.position_at(0.5, 0.5), face.normal_at(0.5, 0.5), face.bounding_box()
        if (n.X * (p.X - at.X()) + n.Y * (p.Y - at.Y()) < 0) == inward:
            walls.setdefault(tuple(round(v, 3) for v in (at.X(), at.Y(), surface.Radius())), []).append((at.X(), at.Y(), surface.Radius(), box.min.Z, box.max.Z, face.area))
    out = []
    for rows in walls.values():
        (x, y, r, *_), lo, hi = rows[0], min(w[3] for w in rows), max(w[4] for w in rows)
        if sum(w[5] for w in rows) >= MOSTLY * 2 * math.pi * r * (hi - lo):
            out.append(geom.Bore(x, y, 2 * r, lo, hi, True))
    return out


def _half(u: bd.Vector, far: float, size: float) -> bd.Shape:
    """All that lies further out than `far` along `u`, as far as `size` goes."""
    return bd.Plane(origin=u * far, z_dir=u).location * bd.Box(size, size, size, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN))


def _out(shape: bd.Shape, u: bd.Vector) -> float:
    """How far a shape reaches along the unit vector `u`."""
    return geom.to_local(bd.Plane(origin=(0, 0, 0), z_dir=u), shape).bounding_box().max.Z


def _outer_faces(shape: bd.Shape) -> list[tuple[bd.Vector, float]]:
    """The flat faces that run along local Z and have the whole part behind them: (which way they look, how far out)."""
    out = []
    for face in shape.faces():
        if face.geom_type != bd.GeomType.PLANE or abs((n := face.normal_at()).Z) > SEAT_TILT or any((n - u).length <= SEAT_TILT for u, _ in out):
            continue
        u = bd.Vector(n.X, n.Y, 0).normalized()
        if (far := _out(shape, u)) <= face.center().dot(u) + SEAT_SKIN:
            out.append((u, far))
    return out


def _doubts(r: Route, pairs) -> str:
    return "；".join(f"{r.label(m)} 和 {r.label(f)} " + ("按模型重叠" if both else f"离得不到 {MODEL_SLACK:g} mm") for m, f, both in pairs) + "，模型不准，要对实物"


def _home_item(r: Route, iid: str, title: str, deps: list[str]) -> Item:
    pkg, sid = r.pkg, r.step.id
    sure, open_ = r.at_home
    joint = r.step.action == "join"
    if sure:
        hits = [{"part": f, "volume_mm3": round(sum(abs(s.volume) for s in both), 4)} | ({"of": m} if joint else {}) for m, f, both in sure]
        if near := r.too_shallow([(m, f) for m, f, _ in sure], True):
            return Item(iid, sid, title, UNCHECKED, f"未查：{near[0]}", {"overlaps": hits, "shallow": [near[1]]}, deps)
        names = "、".join((f"{pkg.parts[h['of']].label} 和 " if joint else "") + pkg.parts[h["part"]].label for h in hits)
        keys = [f"overlap.{h['part']}" + (f".{h['of']}" if joint else "") for h in hits]
        return failed(iid, sid, title, "overlap", f"到位后和 {names} 重叠" if not joint else f"到位后重叠：{names}", {"overlaps": hits}, deps, evidence=lambda: Evidence(
            [h["part"] for h in hits], [],
            [measured(k, f"和 {pkg.parts[h['part']].label} 重叠", h["volume_mm3"], "mm³") for h, k in zip(hits, keys)],
            [engine_limit("geom.VOLUME_EPS", of=k) | {"key": "volume_eps" + k.removeprefix("overlap")} for k in keys],
            [anchor(r.world(geom.inside_point(max(both, key=lambda s: abs(s.volume)))), f"和 {pkg.parts[f].label} 重叠 {volume(h['volume_mm3'])} mm³", f, k)
             for (_, f, both), h, k in zip(sure, hits, keys)]))
    if open_:
        return Item(iid, sid, title, UNCHECKED, f"未查：{_doubts(r, open_)}。别的件都不重叠", {"rough_models": [{"part": f, "of": m} for m, f, _ in open_]}, deps)
    return Item(iid, sid, title, PASS, f"{r.what} 放到位后不和已装件重叠", {}, deps)


def volume(v: float) -> str:
    return f"{v:.2f}" if v >= 0.01 else f"{v:.2g}"


def stuck(pkg: Package, hit: dict) -> str:
    """In words, from `details`: who is in whose way, and how far from home."""
    m, f = (_label(pkg, hit[k]) for k in ("of", "part"))
    return f"离到位还差 {hit['remaining_mm']:.2f} mm 时 {m} 被 {f} 挡住"


def _path_item(r: Route, iid: str, title: str, deps: list[str], trial: bool = False) -> Item:
    """`trial`: only whether it gets in is asked. When it does not, no time is spent on how nearly, or on another way."""
    pkg, sid, asked = r.pkg, r.step.id, float(r.way["approach_mm"])
    first, sure = r.contacts
    details = {"resolution_mm": motion.RESOLUTION, "travel_mm": round(r.length, 3), "approach_mm": asked, "outside_mm": round(r.outside, 3)}

    def row(hit):
        t, m, f, both = hit
        return {"part": f, "of": m, "remaining_mm": round(t, 3), "volume_mm3": round(sum(abs(s.volume) for s in both), 5)}
    if first:
        details["first_contact"] = row(first)
    if sure:
        t, m, f, both = sure
        details["blocked_by"] = row(sure)
        hits = [] if trial else [(a, b) for a in r.moving for b in r.fixed if motion.travel(r.parts[a], r.parts[b], b, r.length, 0.0).status == FAIL]
        if near := r.too_shallow(hits, False) if hits else None:
            return Item(iid, sid, title, UNCHECKED, f"未查：{near[0]}", details | {"shallow": [near[1]]}, deps)
        before = f"还差 {first[0]:.2f} mm 时先碰到 {r.label(first[2])}，" if first is not sure and first[0] - t > CONTACT_TOL else ""
        start = f"（说明写从 {asked:g} mm 外开始，那里已经在别的件里，改从 {r.length:.0f} mm 外查起）" if r.length > asked else ""
        def proof() -> Evidence:
            return Evidence([f], [], [measured("remaining", "离到位还差", t), measured("overlap", f"碰到 {pkg.parts[f].label} 时重叠", row(sure)["volume_mm3"], "mm³")],
                            [computed_limit("remaining_allowed", "离到位还差", "<=", 0, "按说明要一路放到位", of="remaining"), engine_limit("geom.VOLUME_EPS", of="overlap")],
                            [anchor(r.world(geom.inside_point(max(both, key=lambda s: abs(s.volume)))), f"{pkg.parts[m].label} 在这里碰到 {pkg.parts[f].label}", f, "remaining")])
        if way := None if trial or any(r.at_home) else r.other_way((m, f)):
            details |= {"clear_dir": list(way), "fields": [f"steps.{sid}.path.dir"]}
            return failed(iid, sid, title, "direction_blocked", f"{r.what} 按说明写的方向（往 {toward(r.way['dir'])}）放不进：{stuck(pkg, details['blocked_by'])}；"
                          f"往 {toward(way)} 直着放，一路和到位后都不碰（按模型算过）", details, deps,
                          [advice("change_direction", f"零件不用改：把说明里的放入方向改成往 {toward(way)}", reprint=False, verified=True)], evidence=proof)
        return failed(iid, sid, title, "blocked", f"{r.what} 放不进去：{before}{stuck(pkg, details['blocked_by'])}{start}", details, deps,
                      [advice("other_way", "换个方向放，或者先装它再装挡路的件", reprint=False)], ["只按画的姿态试：能转开、能掰开的件没有转开再试"],
                      proof)
    if r.doubts:
        return Item(iid, sid, title, UNCHECKED, "未查：" + "；".join(r.doubts), details, deps)
    if r.access and not r.side:
        m, result = r.access
        details["beyond"] = {"out_mm": result.at, "part": result.part, "of": m}
        why = result.reason or f"{r.label(m)} 被 {r.label(result.part)} 挡住"
        return Item(iid, sid, title, UNCHECKED, f"未查：{why}，没找到能直着进来的路，试了 {SIDE_DIRS} 个侧向，从外面怎么到起点没查清", details, deps)
    vague = r.sketches()
    if first or vague:
        why = f"离到位还差 {first[0]:.2f} mm 时 {r.label(first[1])} 碰到 {r.label(first[2])}，模型不准，要对实物" if first else _doubts(r, vague)
        return Item(iid, sid, title, UNCHECKED, f"未查：{why}。别的件都不碰", details, deps)
    details["clearance_lower_mm"] = 0.0
    if r.side:
        angle, _, length = r.side
        details["side_dir"] = list(r.world(bd.Vector(math.cos(angle), math.sin(angle), 0)) - r.world(bd.Vector(0, 0, 0)))
        details["side_travel_mm"] = round(length, 3)
        return Item(iid, sid, title, PASS, f"从侧面进，再从 {asked:g} mm 外直着放到位，沿途都不碰", details, deps)
    return Item(iid, sid, title, PASS, f"按画的姿态，从 {r.length:g} mm 外直着放到位，沿途都不碰（说明写 {asked:g} mm）", details, deps)


def _passage_item(r: Route, iid: str, title: str, deps: list[str]) -> Item:
    pkg, sid, limit = r.pkg, r.step.id, r.pkg.rules["passage_min"]
    if r.contacts[1] or r.at_home[0]:
        return unchecked(iid, sid, title, "按画的放不进去，量旁边的空没有意义", deps)
    by = r.step.raw.get("located_by", [])
    shape_of = {}
    if r.access and not r.side:
        return unchecked(iid, sid, title, "到起点的路没查清，不能确认整段侧隙", deps)
    located, rows, open_, rests, teeth, fits = [], [], [], [], [], []
    for f in r.fixed:
        for m in r.moving:
            if f in by:
                continue
            bound = r.room_proof(m, f, limit)
            if bound.status == PASS:
                continue
            pairs = [(m, f)]
            if not r.side:              # what it ends up resting on, and the teeth it works with, are not beside the way
                if (of := r.over(m, f)) != f:
                    rests.append((m, f))
                    pairs = [(m, of)] if of else []
                if of and (apart := r.without_teeth(m, f, of)) is not None:
                    pairs = apart
                    teeth.append((m, f))
                if pairs != [(m, f)]:
                    pairs = [p for p in pairs if r.room_proof(*p, limit).status != PASS]
                split = [r.apart_from_fits(m, f, p) for p in pairs]
                if split and split[0][1]:
                    fits.append({"part": f, "of": m, "gap_mm": round(min(split[0][1]), 3)})
                    pairs = [p for ps, _ in split for p in ps]
                bounds = [(p, b) for p in pairs if (b := r.room_proof(*p, limit)).status != PASS]
                if not bounds:
                    continue
                pairs, bound = [p for p, _ in bounds], bounds[0][1]
            meets = r.rough(m, f) and motion.travel(r.parts[m], r.parts[f], f, r.length, 0.).status == FAIL
            found = [] if meets else [(g, p) for p in pairs if (g := r.room(*p, limit, r.level(*p, limit)))]
            got, pair = min(found, key=lambda x: x[0][0]) if found else (None, pairs[0])
            if not meets and (not got or got[0] >= limit - motion.EPS):
                open_.append(f"{r.label(m)} 和 {r.label(f)}：{bound.reason}")
            else:
                row = {"part": f, "of": m, "gap_mm": round(got[0], 3) if got else 0.0, "remaining_mm": round(got[1], 3) if got else None, "direction": got[2] if got else None}
                shape_of[f, m] = pair
                rows.append(row | {"kind": "rough" if r.rough(m, f) else "around_a_fastener" if r.rides_on(m, f, got[1], limit) else "gap"})
    for f in by:
        got = [(g[0], m) for m in r.moving if not r.pieces(m, f, 0.0) and (g := r.room(m, f, LOCATED_REACH, [0.0]))]
        stop = any(r.pieces(m, f, -0.02) for m in r.moving)
        located.append({"part": f, "gap_mm": round(min(got)[0], 3) if got else None, "stops_along_the_way": stop, "model": pkg.parts[f].model})
    rows.sort(key=lambda x: x["gap_mm"])
    tight, vague, around = ([x for x in rows if x["kind"] == k] for k in ("gap", "rough", "around_a_fastener"))
    details = {"gap_mm": tight[0]["gap_mm"] if tight else limit, "at_least": not tight, "asked_mm": limit,
               "rests_on": [{"part": f, "of": m} for m, f in rests], "teeth_of": [{"part": f, "of": m} for m, f in teeth], "fits_in": fits,
               "beside": [{k: v for k, v in x.items() if k != "direction"} for x in rows], "located_by": located}
    said = [f"{r.label(x['part'])} 是定位的件，" + (f"缝 {x['gap_mm']:.2f}，不判大小" if x["gap_mm"] is not None else "顶在放入的方向上" if x["stops_along_the_way"] else "可是没挡着它，这条声明没起作用") for x in located]
    said += [f"罩在 {pkg.parts[x['part']].label} 上，周围 {x['gap_mm']:.2f}，没有适用的界限，不判" for x in around]
    said += [f"贴着 {'、'.join(dict.fromkeys(r.label(f) for _, f in rests))} 滑到位，贴着的那一面不算"] * bool(rests)
    said += [f"和 {r.label(f)} 是一对齿轮，齿和齿的空归齿轮那几条" for _, f in teeth]
    said += [f"和 {r.label(x['part'])} 是一轴一孔、同轴套着，一边 {x['gap_mm']:.2f}，那是配合的松紧，这里不判" for x in fits]
    tail = "。" + "；".join(said) if said else ""
    if tight:
        x = tight[0]
        gap, m, f, t, angle = x["gap_mm"], x["of"], x["part"], x["remaining_mm"], x["direction"]

        def proof() -> Evidence:
            both = r._side(*shape_of[f, m], t, gap + 4 * SIDE_TOL, angle)
            at = geom.inside_point(max(both, key=lambda s: abs(s.volume))) if both else bd.Vector(*r.bodies[m].box[0])
            return Evidence([f], [], [measured("side_gap", f"{pkg.parts[m].label} 和 {pkg.parts[f].label} 之间，一边的空", gap)],
                            [design_limit(pkg, "passage_min", ">=", "side_gap")], [anchor(r.world(at), f"这一边只空 {gap:.2f} mm", f, "side_gap")])
        details["direction"] = [round(v, 4) + 0.0 for v in (r.world(bd.Vector(math.cos(angle), math.sin(angle), 0)) - r.world(bd.Vector(0, 0, 0)))]
        return failed(iid, sid, title, "passage_small", f"{pkg.parts[m].label} 经过 {pkg.parts[f].label} 时一边只空 {gap:.2f} mm，至少要 {limit:g} mm{tail}", details, deps,
                      [advice("wider_opening", f"把这里每边放到 {limit:g} mm 以上", reprint=True),
                       advice("say_located", f"这里要是有意留小、靠它定位的，写明靠 {pkg.parts[f].label} 定位；是两个齿轮的齿咬在一起的，写明它们是一对", reprint=False)], evidence=proof,
                      margin={"value": gap, "limit": limit, "short_by": round(limit - gap, 3), "unit": "mm"})
    if open_:
        details.update(gap_mm=None, at_least=False)
        return Item(iid, sid, title, UNCHECKED, "未查：" + "；".join(open_) + tail, details, deps)
    if vague:
        return Item(iid, sid, title, UNCHECKED, "未查：" + "；".join(f"{r.label(x['of'])} 经过 {r.label(x['part'])} 时按模型一边空 {x['gap_mm']:.2f} mm" for x in vague) + f"，要对实物{tail}", details, deps)
    return Item(iid, sid, title, PASS, f"路上{'其余各边' if rests or teeth or fits else '每边'}都空 {limit:g} mm 以上{tail}", details, deps)
