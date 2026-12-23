"""One straight translation in local Z. Coordinates here are offsets from the drawn position.

On each line parallel to Z a solid occupies intervals. Overlap can start only when two ends
coincide. Ends lie on non-side faces (including their rims). Thus two transverse flats give
one event, even when a pin slides in a bore of exactly its size. Other pairs give intervals:
a distance d measured halfway bounds their distance throughout by d minus half the travel.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property
from typing import Callable

import build123d as bd
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.TopAbs import TopAbs_FORWARD, TopAbs_REVERSED

from . import geom
from .core import FAIL, PASS, UNCHECKED, Unproved

EPS = 1e-7               # mm, numerical coincidence at the modelling kernel's resolution
ANGLE = 1e-12            # direction cosine, allowance for a change of frame
RESOLUTION = 0.005       # mm, estimated: below this leave unresolved intervals open
BUDGET = 3000            # estimated work per pair; exhaustion never establishes clearance


@dataclass
class Result:
    status: str
    part: str
    lower: float | None = None
    at: float | None = None
    pieces: list[bd.Solid] | None = None
    reason: str = ""

    def volume_box(self):
        box = None
        for s in self.pieces:
            b = s.bounding_box()
            box = b if box is None else box.add(b)
        return sum(abs(s.volume) for s in self.pieces), box


def outside(moving, fixed, asked=0.0):
    """Remaining travel where even the lowest point clears the highest obstacle."""
    top = max((b.box[1][2] for b in fixed), default=-math.inf)
    return max(asked, top - min(b.box[0][2] for b in moving) + 1.0)


def _apart(a, b):
    return max(max(a[0][i] - b[1][i], b[0][i] - a[1][i]) for i in (0, 1))


def _distance(a, b) -> float:
    try:
        return geom.distance(a, b) if isinstance(b, bd.Shape) and not isinstance(b, bd.Face) else a.distance_to(b)
    except Exception:       # noqa: BLE001  the kernel gave up on these two: nothing is shown
        return -math.inf


def _exit_bound(a, b, sign, low, high):
    """Signed offsets decrease along the path. Bound the last possible exit
    using closed face boxes, including rims, corners and the final position."""
    pad = RESOLUTION + EPS
    lo, hi = b[0][2] - a[1][2], b[1][2] - a[0][2]
    if _apart(a, b) > pad or hi < low - pad or lo > high + pad:
        return math.inf
    return (lo if sign == 1 else -hi) - pad


def _cone_normal_z(face):
    surface = BRepAdaptor_Surface(face.wrapped, True)
    cone = surface.Cone()
    d = cone.Axis().Direction()
    sine = math.sin(cone.SemiAngle())
    orientation = face.wrapped.Orientation()
    # On the positive nappe the radial component points out, the axial one
    # is -sin(angle). A reversed face (e.g. a hole) reverses both.
    if (not cone.Direct() or math.hypot(d.X(), d.Y()) > ANGLE or abs(sine) <= 2 * ANGLE
            or orientation not in (TopAbs_FORWARD, TopAbs_REVERSED)
            or min(cone.RefRadius() + v * sine for v in (surface.FirstVParameter(), surface.LastVParameter())) <= EPS):
        return 0.
    return -sine * d.Z() * (1 if orientation == TopAbs_FORWARD else -1)


class Part:
    def __init__(self, shape, body=None):
        self.shape = shape
        self.body = body or geom.body(shape)

    @cached_property
    def ends(self):
        faces = []
        for f in self.shape.faces():
            flat, normal_z = False, 0.0
            if f.geom_type == bd.GeomType.PLANE:
                n = f.normal_at()
                if abs(n.Z) <= ANGLE:
                    continue
                flat = math.hypot(n.X, n.Y) <= ANGLE
                normal_z = n.Z
            elif f.geom_type == bd.GeomType.CYLINDER:
                axis = f.axis_of_rotation.direction
                if math.hypot(axis.X, axis.Y) <= ANGLE:
                    continue
            box = f.bounding_box()
            # Zero means either orientation must be considered.
            if f.geom_type == bd.GeomType.CONE:
                normal_z = _cone_normal_z(f)
            faces.append((f, (tuple(box.min), tuple(box.max)), flat, normal_z))
        if not faces:
            raise ValueError("没有找到封闭实体的端面")
        return faces

    @cached_property
    def ball_z(self):
        if len(self.ends) == 1 and len(self.body.solids) == 1:
            face = self.ends[0][0]
            if face.geom_type == bd.GeomType.SPHERE and len(self.shape.faces()) == 1:
                sphere = BRepAdaptor_Surface(face.wrapped, True).Sphere()
                if math.isclose(face.area, 4 * math.pi * sphere.Radius() ** 2, rel_tol=1e-12):
                    return sphere.Location().Z()
        return None


def from_the_side(moving, fixed, sides, gap=None):
    """A straight line on which the whole lot gets to where it is drawn, square to local Z: (angle, parts turned so that it
    runs along Z, how far out it starts), or None: none was found, which does not say that there is none."""
    for k in range(sides):
        angle = 2 * math.pi * k / sides
        plane = geom.axis_plane((0, 0, 0), (math.cos(angle), math.sin(angle), 0))
        parts = {n: Part(geom.to_local(plane, s)) for n, s in {**fixed, **moving}.items()}
        length = outside([parts[m].body for m in moving], (parts[f].body for f in fixed))
        if all(travel(parts[m], parts[f], f, length, 0.0, gap(m, f) if gap else 0.0).status == PASS for m in moving for f in fixed):
            return angle, parts, length
    return None


def _across(face: bd.Face) -> float:
    """No two places of this flat face are further apart: how wide a circle around it is, or its box."""
    b = face.bounding_box()
    mid, reach = b.center(), 0.0
    for e in face.edges():
        if e.geom_type == bd.GeomType.CIRCLE:
            reach = max(reach, (e.arc_center - mid).length + e.radius)
        elif e.geom_type == bd.GeomType.LINE:
            reach = max(reach, *((v.center() - mid).length for v in e.vertices()))
        else:
            reach = math.inf
    return min(2 * reach, b.diagonal)


def shut_in(solids: list[bd.Solid], at: float, floor: float, plug: float, wide: Callable[[float], float], bar: float) -> bool:
    """Whether nothing as wide as `wide` (round, on the axis; what ends up below a lid at that height) can have come, on any way at all, to the place on the axis at
    height `at` from outside: the air around that place ends at walls, at the floor (whose hole, up to `plug` from the axis, is
    not a way in), and further up at a lid whose openings are all smaller. When a disk goes through an opening, a whole diameter
    of it lies in the opening at some moment. `bar`: how thick the rod is that the lid stops."""
    if not solids:
        return False
    boxes = [s.bounding_box() for s in solids]
    far = 2.0 + max(math.hypot(max(abs(b.min.X), abs(b.max.X)), max(abs(b.min.Y), abs(b.max.Y))) for b in boxes)
    stops = [geom.cylinder_z(bar, at, max(b.max.Z for b in boxes) + 1)] if max(b.max.Z for b in boxes) > at else []
    lids = sorted({round((b.min.Z + b.max.Z) / 2, 6) for r in stops for s in solids for p in geom.common_pieces(s, r) for b in [p.bounding_box()]})
    bottom = floor - 0.01
    for lid in lids[:3]:
        air = [geom.cylinder_z(far, bottom, lid) - geom.cylinder_z(plug, bottom - 1, floor)]
        for s in solids:
            air = [p for a in air for p in (a - s).solids()]
        here = [a for a in air if a.is_inside(bd.Vector(0, 0, at))]
        if len(here) != 1:
            continue
        b = here[0].bounding_box()
        if max(abs(v) for v in (b.min.X, b.min.Y, b.max.X, b.max.Y)) > far - 1.5 or b.min.Z < bottom + 0.005:
            continue
        if all(_across(f) < wide(lid) - EPS for f in here[0].faces() if f.bounding_box().min.Z > lid - 1e-6):
            return True
    return False


def rod(name, fixed, radius, bottom, outside_z):
    """An axial rod entering from outside occupies exactly this longer cylinder."""
    if not fixed.body.solids:
        return Result(UNCHECKED, name, reason=f"{name} 缺少封闭实体")
    if bottom >= outside_z or bottom >= fixed.body.box[1][2]:
        return Result(PASS, name, 0.0)
    both = geom.common_pieces(fixed.body, geom.cylinder_z(radius, bottom, outside_z), keep_small=True)
    if both and sum(abs(s.volume) for s in both) <= geom.VOLUME_EPS:
        return Result(UNCHECKED, name, reason=f"{name} 和工具只有数值精度内的交叠")
    if both:
        return Result(FAIL, name, at=max(s.bounding_box().max.Z for s in both) - bottom, pieces=both)
    return Result(PASS, name, 0.0)


def _inside_opening(curve, box, flat, z, lo, hi, gap):
    """At any height at which this face can meet the flat, a disk contains it.
    A chamfer can therefore clear an equal bore even as the two rims coincide.
    The bound for a rounded head uses just the part that gets as far as the flat."""
    if curve.geom_type not in (bd.GeomType.CONE, bd.GeomType.TORUS):
        return False
    surface = BRepAdaptor_Surface(curve.wrapped, True)
    cone = curve.geom_type == bd.GeomType.CONE
    shape = surface.Cone() if cone else surface.Torus()
    axis = shape.Axis()
    if math.hypot(axis.Direction().X(), axis.Direction().Y()) > ANGLE:
        return False
    p = axis.Location()
    lo, hi = max(lo, box[0][2]), min(hi, box[1][2])
    if cone:
        tip = shape.Apex().Z()
        radius = max(abs(lo - tip), abs(hi - tip)) * abs(math.tan(shape.SemiAngle()))
    else:
        dz = max(0., lo - p.Z(), p.Z() - hi)
        radius = shape.MajorRadius() + math.sqrt(max(0., shape.MinorRadius() ** 2 - dz ** 2))
    return _distance(flat, bd.Vector(p.X(), p.Y(), z)) >= radius + gap - EPS


def _separated(me, fixed, gap, t):
    """Try a separating plane parallel to travel. The nearest pair only suggests
    a direction. The extrema of the entire solids in that direction are the proof."""
    try:
        _, p, q = geom.nearest(me.shape.moved(bd.Pos(0, 0, t)), fixed.shape)
    except Exception:       # noqa: BLE001  the kernel gave up on these two: nothing is shown
        return False
    normal = bd.Vector(q.X - p.X, q.Y - p.Y, 0)
    if normal.length <= EPS:
        return False
    plane = bd.Plane(origin=(0, 0, 0), z_dir=normal)
    a = geom.to_local(plane, me.shape).bounding_box()
    b = geom.to_local(plane, fixed.shape).bounding_box()
    return b.min.Z - a.max.Z >= gap - EPS


def travel(me: Part, fixed: Part, name: str, start: float, end: float, gap=0.0, probe_step=None, budget: int | None = None) -> Result:
    """`budget`: less work than BUDGET.
    For a positive gap certify room to the sides. A shortfall needs a separate
    horizontal witness. This certificate starts outside, including for a side entry."""
    a, b = me.body.box, fixed.body.box
    low, high = sorted((start, end))
    if not me.body.solids or not fixed.body.solids:
        return Result(UNCHECKED, name, reason="缺少封闭实体")
    apart = _apart(a, b)
    if a[0][2] + low >= b[1][2] - EPS or a[1][2] + high <= b[0][2] + EPS or apart >= gap - EPS:
        return Result(PASS, name, max(gap, apart))
    if gap and a[0][2] + start < b[1][2] - EPS and not _distance(me.shape.moved(bd.Pos(0, 0, start)), fixed.shape) >= gap - EPS:
        return Result(UNCHECKED, name, reason="转向处不能证明侧隙充足")
    down = start >= end

    uncertain = None

    def hit(t):
        nonlocal uncertain
        try:
            both = geom.common_pieces(fixed.body, me.body.shifted(0, 0, t), keep_small=True)
            if both and sum(abs(s.volume) for s in both) <= geom.VOLUME_EPS:
                uncertain = uncertain or Result(UNCHECKED, name, at=t, reason=f"{name} 在 {t:.5f} mm 有微小交叠，低于体积判定精度")
                return None
        except Exception as exc:
            uncertain = Result(UNCHECKED, name, at=t, reason=f"{name} 在 {t:.5f} mm 求交失败，{exc}")
            return None
        return Result(FAIL, name, at=t, pieces=both) if both else None

    if not gap and (initial := hit(start)):
        return initial
    # Every lateral displacement shorter than gap must also get in from outside.
    # At first contact the two ends then have the same height and are < gap apart.
    events = {start, end}
    curves = []
    left = budget or BUDGET
    # On a vertical line, when travelling down, overlap ends only as the
    # moving upper end crosses the fixed lower end. Reverse both signs going
    # up. Keep even an exit exactly at the destination: the final pose could
    # then be clear after an earlier hit. Unknown normals count both ways.
    sign = 1 if down else -1
    last_exit = math.inf
    for x, xb, flat_x, nx in me.ends:
        for y, yb, flat_y, ny in fixed.ends:
            lo, hi = yb[0][2] - xb[1][2], yb[1][2] - xb[0][2]
            if not gap and sign * nx >= -ANGLE and sign * ny <= ANGLE:
                last_exit = min(last_exit, _exit_bound(xb, yb, sign, low, high))
            if _apart(xb, yb) >= gap - EPS:
                continue
            if hi <= low + EPS or lo >= high - EPS:
                continue
            if flat_x and flat_y:
                t = (lo + hi) / 2
                if gap:
                    left -= 1
                    if left < 0:
                        return Result(UNCHECKED, name, at=t, reason=f"{name} 在 {t:.4f} mm 用完量距次数")
                    if not _distance(x.moved(bd.Pos(0, 0, t)), y) >= gap - EPS:
                        return Result(UNCHECKED, name, at=t, reason=f"端面齐平处 {t:.4f} mm 的侧隙未证实")
                else:
                    events.add(t)
            elif flat_x and _inside_opening(y, yb, x, xb[0][2], xb[0][2] + low, xb[1][2] + high, gap):
                continue
            elif flat_y and _inside_opening(x, xb, y, yb[0][2], yb[0][2] - high, yb[1][2] - low, gap):
                continue
            else:
                curves.append((x, y, max(lo, low), min(hi, high)))

    if curves and gap and _separated(me, fixed, gap, (b[0][2] + b[1][2] - a[0][2] - a[1][2]) / 2):
        return Result(PASS, name, gap)

    # If an overlap in the tail could never end, a clean final pose rules
    # it out throughout that tail. A tiny intersection is not a clean pose.
    # A lateral shift changes the final pose, so this cannot certify a gap.
    final = None if gap else hit(end)
    clean_end = not gap and final is None and uncertain is None
    if clean_end and me.ball_z is not None and left > 0:
        # For a complete ball approaching a seat wholly ahead of its final
        # centre, every fixed point is closest to the centre at the end.
        z = me.ball_z + end
        if (down and b[1][2] <= z) or (not down and b[0][2] >= z):
            return Result(PASS, name, 0.)

    def examine(u, v, pairs, prefix_clear):
        nonlocal left
        mid = (u + v) / 2
        width = abs(u - v)
        why = f"{name} 在 {u:.4f}–{v:.4f} mm 这一段"
        if left <= 0:
            return Result(UNCHECKED, name, at=mid, reason=why + "用完查验次数")
        if prefix_clear and clean_end and uncertain is None and sign * u < last_exit:
            return None
        pending = []
        for x, y, lo, hi in pairs:
            l, h = max(min(u, v), lo), min(max(u, v), hi)
            if h <= l:
                continue
            left -= 1
            if left < 0:
                return Result(UNCHECKED, name, at=mid, reason=why + "用完量距次数")
            d = _distance(x.moved(bd.Pos(0, 0, (l + h) / 2)), y)
            if not d > gap + (h - l) / 2 + EPS:
                pending.append((x, y, lo, hi))
        if not pending:
            return None
        if width <= RESOLUTION:
            if not gap and (found := hit(mid)):
                return found
            return Result(UNCHECKED, name, at=mid, reason=why + "曲面或斜面太近，不能证明全段留空")
        first = examine(u, mid, pending, prefix_clear)
        if first and (first.status == FAIL or gap or left <= 0):
            return first
        second = examine(mid, v, pending, prefix_clear and first is None)
        return second if second and second.status == FAIL else first or second

    ordered = sorted(events, reverse=down)
    doubt = None
    for u, v in zip(ordered, ordered[1:]):
        # No two flat ends exchange order inside (u,v). Test in the open interval,
        # never right at coincident rims. Curved ends still need the distance proof.
        mid = (u + v) / 2
        found = None if gap else hit(mid)
        if found:
            v = mid
        elif uncertain and (peak := hit(v)):
            found = peak
        check = examine(u, v, curves, doubt is None and found is None and uncertain is None)
        if check and check.status == FAIL:
            return check
        if not found and check and not gap and BUDGET:
            # Even when the distance proof ran out, try the nearby ends for a
            # positive witness. Missing them cannot turn an open interval green.
            times = {t for _, _, l, h in curves for t in (l, h, (h + l) / 2) if min(u, v) < t < max(u, v)}
            if probe_step:
                steps = min(BUDGET, math.ceil(abs(v - u) / probe_step))
                times.update(u + (v - u) * k / steps for k in range(1, steps + 1))
            for t in sorted(times, reverse=down)[:BUDGET]:
                if found := hit(t):
                    v = t
                    break
        if found:
            while abs(u - v) > RESOLUTION:
                mid = (u + v) / 2
                if earlier := hit(mid):
                    v, found = mid, earlier
                else:
                    u = mid
            return found
        doubt = doubt or check
        left -= 1
        if left <= 0 and v != end:
            return final or Result(UNCHECKED, name, at=v, reason=f"{name} 从 {v:.4f} 到 {end:.4f} mm 用完查验次数")
    return final or uncertain or doubt or Result(PASS, name, gap)
