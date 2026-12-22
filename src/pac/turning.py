"""Whether what turns stays clear of everything else, all the way and not just every few degrees.

At one moment two links are d apart. Until the joints between them have turned any point of one by d against the other they
cannot meet: with r the distance of that point from the axis, a turn by the angle a moves it by r * a at most. So one look
proves a whole stretch of time; what it does not prove is halved. The looks are taken on triangles, which are off the real
faces by no more than a known bit that is taken off every distance. A hit is only called one when the real solids have a
volume in common.

Faces that a turn takes into themselves (round the axis, or square to it) are told by their shape, never by a name: how near
the two sides come to each other there does not depend on the angle.
"""
from __future__ import annotations

import copy
import math
import time
from dataclasses import dataclass, field
from typing import Iterable

import build123d as bd
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location

from . import geom
from .joints import Linkage, turn

MESH = 0.01             # mm: how far the triangles are asked to be from the face they stand for, at most ...
TOL = 0.015             # ... and are taken to be: the kernel goes over it by a little (0.0107 is the most seen on the parts of a whole robot)
CUTS = 8                # times a triangle or an edge is cut before it is given up
NEAR = 1e-4             # mm: two faces drawn at the same place are not further apart than this
FINE = 0.005            # mm: a stretch in which nothing moves further than this is not halved again
SHARP = 0.05            # mm: the search for the narrowest place stops looking where it could be narrower by no more than this
LEAF = 12.0             # mm: large triangles are cut until a ball of this radius holds them
FEW = 100_000           # pairs looked at at once
MANY = 300_000         # pairs in a stretch ...
COARSE = 0.5            # ... in which something may move further than this many mm: it is halved before all of them are looked at
TIRED = 40              # stretches in a row that stay open before the rest is only tried here and there
TRY = 0.5               # degrees between those tries
SEAT = 0.3              # mm, estimated: a pin that is thinner than the hole around it by more (in radius) is not held by it
ROUGH_NEAR = 1.0        # mm: a part that is only sketched may be this much larger (rough.MODEL_SLACK)


class Late(Exception):
    """The time is up."""


# ---------------------------------------------------------------- triangles

def _split(tri: np.ndarray, face: np.ndarray, most: float) -> tuple[np.ndarray, np.ndarray]:
    """Cut the longest edge of a large triangle in two, again and again."""
    done, faces = [], []
    while len(tri):
        edges = np.linalg.norm(tri[:, [1, 2, 0]] - tri, axis=2)
        long = edges.max(1) > 2 * most
        done.append(tri[~long])
        faces.append(face[~long])
        tri, face, k = tri[long], face[long], edges[long].argmax(1)
        i = np.arange(len(tri))
        a, b, c = tri[i, k], tri[i, (k + 1) % 3], tri[i, (k + 2) % 3]
        m = (a + b) / 2
        tri, face = np.concatenate([np.stack([a, m, c], 1), np.stack([m, b, c], 1)]), np.concatenate([face, face])
    return np.concatenate(done), np.concatenate(faces)


@dataclass
class Skin:
    """The faces of some parts of one link as triangles, in the frame they are drawn in, and over those of each face a tree of
    balls: a ball holds the two below it, and one with nothing below it is a triangle."""
    parts: list[str]
    faces: list[bd.Face]
    owner: np.ndarray           # of a face: which part ...
    solid: np.ndarray           # ... and which solid, counted over all parts
    tri: np.ndarray
    face: np.ndarray            # of a triangle
    mid: np.ndarray = field(init=False)         # of the balls; the first are those of the triangles, in their order
    rad: np.ndarray = field(init=False)
    below: np.ndarray = field(init=False)       # (balls, 2), -1 for none
    top: np.ndarray = field(init=False)         # of a face: the ball that holds all of it
    levels: list[slice] = field(init=False)     # the balls that hold others, the smaller ones first

    def __post_init__(self):
        n = len(self.tri)
        mid = (self.tri.min(1) + self.tri.max(1)) / 2
        mids, rads, below = [mid], [np.linalg.norm(self.tri - mid[:, None], axis=2).max(1)], [np.full((n, 2), -1)]
        self.top = np.zeros(len(self.faces), int)
        self.levels = []
        order = np.lexsort((*_curve(self.tri.mean(1)).T, self.face))         # next to each other in this row is close to each other
        level, of = order, self.face[order]
        while len(level):
            # two that follow each other and are of one face go under one ball; what is left over alone goes up as it is
            first = np.concatenate([[0], np.nonzero(np.diff(of))[0] + 1])
            place = np.arange(len(of)) - np.repeat(first, np.diff([*first, len(of)]))
            alone = np.bincount(of, minlength=len(self.faces))[of] == 1
            self.top[of[alone]] = level[alone]
            left = np.nonzero((place % 2 == 0) & ~alone & (np.append(of[1:], -1) == of))[0]
            odd = np.nonzero((place % 2 == 0) & ~alone & (np.append(of[1:], -1) != of))[0]
            if not len(left):
                break
            m, r = np.concatenate(mids), np.concatenate(rads)
            i, j = level[left], level[left + 1]
            gap = np.linalg.norm(m[j] - m[i], axis=1)
            big = np.maximum((gap + r[i] + r[j]) / 2, np.maximum(r[i], r[j]))
            with np.errstate(divide="ignore", invalid="ignore"):
                c = m[i] + np.where(gap > 0, (big - r[i]) / gap, 0.0)[:, None] * (m[j] - m[i])
            c = np.where((r[i] >= gap + r[j])[:, None], m[i], np.where((r[j] >= gap + r[i])[:, None], m[j], c))
            new = len(m) + np.arange(len(left))
            self.levels.append(slice(len(m), len(m) + len(left)))
            mids.append(c)
            rads.append(big * (1 + 1e-12))
            below.append(np.stack([i, j], 1))
            spot = np.concatenate([left, odd])
            level, of = np.concatenate([new, level[odd]])[np.argsort(spot)], np.concatenate([of[left], of[odd]])[np.argsort(spot)]
        self.mid, self.rad, self.below = np.concatenate(mids), np.concatenate(rads), np.concatenate(below)


def _curve(p: np.ndarray) -> np.ndarray:
    """A number for each place, such that close places mostly have close numbers (the bits of x, y and z in turns)."""
    q = ((p - p.min(0)) / max(np.ptp(p, axis=0).max(), 1e-9) * 1023).astype(np.int64)
    out = np.zeros(len(p), np.int64)
    for bit in range(10):
        for k in range(3):
            out |= (q[:, k] >> bit & 1) << (3 * bit + k)
    return out[:, None]


PLAIN = {bd.GeomType.PLANE, bd.GeomType.CYLINDER, bd.GeomType.CONE, bd.GeomType.SPHERE, bd.GeomType.TORUS}       # the kernel keeps to MESH on these
INSIDE = np.array([(i, k, 4 - i - k) for i in range(5) for k in range(5 - i) if max(i, k, 4 - i - k) < 4]) / 4.0          # places in a triangle at which its face is looked at


def _off(points: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """How far the points (m, k, 3) are from the triangles (m, 3, 3)."""
    zero = np.zeros_like(points)
    return np.sqrt(np.minimum.reduce([_onto(points, tri), *(_segments(points, zero, np.broadcast_to(tri[:, None, i], points.shape), np.broadcast_to((tri[:, (i + 1) % 3] - tri[:, i])[:, None], points.shape)) for i in range(3))]))


def _closer(face: bd.Face, tri: np.ndarray) -> np.ndarray:
    """The triangles of a face, and more of them where the kernel left more room than MESH between them and the face: it does
    on ovals, sweeps and free forms. Every one stands for the piece of the face between its corners, so it does not matter
    that a cut one no longer fits its neighbour."""
    out = [tri]
    where = TopLoc_Location()
    mesh = BRep_Tool.Triangulation_s(face.wrapped, where)
    if face.geom_type not in PLAIN:
        surface = BRep_Tool.Surface_s(face.wrapped)
        spot = lambda uv: np.array([(q.X(), q.Y(), q.Z()) for q in (surface.Value(float(u), float(v)) for u, v in uv.reshape(-1, 2))]).reshape(*uv.shape[:-1], 3)      # noqa: E731
        nodes = np.array([(q.X(), q.Y()) for q in map(mesh.UVNode, range(1, mesh.NbNodes() + 1))])
        uv = nodes[np.array([k.Get() for k in map(mesh.Triangle, range(1, mesh.NbTriangles() + 1))]) - 1]
        out, corners = [], spot(uv)
        for _ in range(CUTS):
            far = _off(spot(np.einsum("ki,nid->nkd", INSIDE, uv)), corners).max(1) > MESH
            out.append(corners[~far])
            if not far.any():
                break
            a, b, c = uv[far].swapaxes(0, 1)
            d, e, f = (a + b) / 2, (b + c) / 2, (c + a) / 2
            uv = np.concatenate([np.stack(t, 1) for t in ((a, d, f), (d, b, e), (f, e, c), (d, e, f))])
            corners = spot(uv)
        else:
            raise ValueError("有一个面太弯，三角网格画不准")
    for e in face.edges():          # and what lies between a curved edge and the straight pieces the kernel makes of it
        if e.geom_type in (bd.GeomType.LINE, bd.GeomType.CIRCLE) or BRep_Tool.Degenerated_s(e.wrapped):
            continue
        line = BRep_Tool.PolygonOnTriangulation_s(e.wrapped, mesh, where)
        if line is None or not line.HasParameters():
            raise ValueError("有一条边画不出来")
        curve, t = BRepAdaptor_Curve(e.wrapped), np.array([line.Parameter(k) for k in range(1, line.NbNodes() + 1)])
        at = lambda x: np.array([(q.X(), q.Y(), q.Z()) for q in (curve.Value(float(v)) for v in x.ravel())]).reshape(*x.shape, 3)       # noqa: E731, B023
        for _ in range(CUTS):
            mids = at(t[:-1, None] + (t[1:] - t[:-1])[:, None] * np.array([0.25, 0.5, 0.75]))
            ends = at(t)
            chord = np.stack([ends[:-1], ends[1:], ends[1:]], 1)
            far = _off(mids, chord).max(1) > MESH / 2
            if not far.any():
                break
            k = np.nonzero(far)[0]
            m = (t[k] + t[k + 1]) / 2
            out.append(np.stack([ends[k], at(m), ends[k + 1]], 1))
            t = np.insert(t, k + 1, m)
        else:
            raise ValueError("有一条边太弯，画不准")
    return np.concatenate(out)


def draw(shape: bd.Shape) -> list[tuple[int, bd.Face, np.ndarray]]:
    """Every face with its triangles, and in which solid it is. ValueError when they cannot be made to fit."""
    out = []
    for k, s in enumerate(shape.solids()):
        drawn = geom.triangles(s, MESH)
        if drawn is None:
            raise ValueError("有一个面画不出三角形")
        out += [(k, f, _closer(f, t)) for f, t in zip(s.faces(), drawn)]
    return out


def skin(shapes: dict[str, bd.Shape], drawn: dict[str, list] | None = None) -> Skin:
    """`drawn`: what `draw` made of each, when that is there already."""
    faces, owner, solid, tri, of, first = [], [], [], [], [], 0
    for n, (name, shape) in enumerate(shapes.items()):
        rows = drawn[name] if drawn else draw(shape)
        for k, f, t in rows:
            tri.append(t)
            of.append(np.full(len(t), len(faces)))
            faces.append(f)
            owner.append(n)
            solid.append(first + k)
        first += rows[-1][0] + 1
    t, f = _split(np.concatenate(tri), np.concatenate(of), LEAF)
    return Skin(list(shapes), faces, np.array(owner), np.array(solid), t, f)


def apply(m: np.ndarray, p: np.ndarray) -> np.ndarray:
    return p @ m[:3, :3].T + m[:3, 3]


def _dot(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.einsum("...i,...i->...", a, b)


def _cross(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    (x, y, z), (u, v, w) = np.moveaxis(a, -1, 0), np.moveaxis(b, -1, 0)
    return np.stack([y * w - z * v, z * u - x * w, x * v - y * u], -1)


def _segments(p, d, q, e) -> np.ndarray:
    """Between p + s d and q + t e, s and t in 0..1: the distance squared (after Ericson, Real-Time Collision Detection, 5.1.9)."""
    r = p - q
    a, b, c, g, f = _dot(d, d), _dot(d, e), _dot(d, r), _dot(e, e), _dot(e, r)
    den = a * g - b * b
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(den > 1e-12 * a * g, np.clip((b * f - c * g) / den, 0, 1), 0.0)
        t = np.where(g > 0, np.clip((b * s + f) / g, 0, 1), 0.0)
        s = np.where(a > 0, np.clip((b * t - c) / a, 0, 1), 0.0)
    w = r + s[..., None] * d - t[..., None] * e
    return _dot(w, w)


def _onto(p: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """From the points p (m, k, 3) straight down to the triangles (m, 3, 3): the distance squared, inf beside them."""
    a, u, v = tri[:, None, 0], tri[:, None, 1] - tri[:, None, 0], tri[:, None, 2] - tri[:, None, 0]
    n = _cross(u, v)
    nn = _dot(n, n)
    w = p - a
    with np.errstate(divide="ignore", invalid="ignore"):
        x, y, h = _dot(_cross(w, v), n) / nn, _dot(_cross(u, w), n) / nn, _dot(w, n) ** 2 / nn
    return np.where((nn > 0) & (x >= 0) & (y >= 0) & (x + y <= 1), h, np.inf)


def _pierce(p: np.ndarray, q: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Whether the segments p-q (m, k, 3) go through the triangles."""
    a, u, v = tri[:, None, 0], tri[:, None, 1] - tri[:, None, 0], tri[:, None, 2] - tri[:, None, 0]
    n = _cross(u, v)
    hp, hq = _dot(p - a, n), _dot(q - a, n)
    out = np.zeros(hp.shape, bool)
    k, e = np.nonzero((hp * hq <= 0) & (hp != hq))
    if len(k):
        x, y = hp[k, e], hq[k, e]
        w = p[k, e] + (x / (x - y))[:, None] * (q[k, e] - p[k, e]) - tri[k, 0]
        n, u, v = n[k, 0], u[k, 0], v[k, 0]
        nn = _dot(n, n)
        with np.errstate(divide="ignore", invalid="ignore"):
            x, y = _dot(_cross(w, v), n) / nn, _dot(_cross(u, w), n) / nn
        out[k, e] = (x >= 0) & (y >= 0) & (x + y <= 1)
    return out


def apart(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """How far the triangles a[k] and b[k] are from each other; 0 when they cross."""
    ea, eb = a[:, [1, 2, 0]] - a, b[:, [1, 2, 0]] - b
    best = np.minimum(_onto(a, b).min(1), _onto(b, a).min(1))
    for i in range(3):
        for j in range(3):
            best = np.minimum(best, _segments(a[:, i], ea[:, i], b[:, j], eb[:, j]))
    crossing = _pierce(a, a[:, [1, 2, 0]], b).any(1) | _pierce(b, b[:, [1, 2, 0]], a).any(1)
    return np.where(crossing, 0.0, np.sqrt(best))


# ---------------------------------------------------------------- what turns against what

@dataclass
class Between:
    """How two links move against each other."""
    a: str | None
    b: str | None
    of_a: list[str]                 # the joints from the last link both hang on out to a ...
    of_b: list[str]                 # ... and to b
    way: np.ndarray | None = None   # all these axes run this way
    point: np.ndarray | None = None # and all they do together is a turn around this line, where it is as drawn ...
    rate: dict[str, float] | None = None        # ... by the sum of these times the angles of the joints


def between(arm: Linkage, a: str | None, b: str | None) -> Between:
    ca, cb = arm.chain(a), arm.chain(b)
    while ca and cb and ca[0] == cb[0]:
        ca, cb = ca[1:], cb[1:]
    out = Between(a, b, ca, cb)
    on = [arm.joints[j] for j in (*ca, *cb)]
    way = np.array(on[0].dir)
    if any(np.linalg.norm(np.cross(way, j.dir)) > 1e-9 for j in on):
        return out
    out.way = way
    sign = {j.id: float(np.sign(way @ np.array(j.dir))) * (-1 if j.id in ca else 1) for j in on}
    if len(on) == 1:
        out.point, out.rate = np.array(on[0].point), sign
        return out
    lead = {j.follows[0] if j.follows else j.id for j in on}
    ratio = {j.id: j.follows[1] if j.follows else 1.0 for j in on}
    total = sum(sign[j] * ratio[j] for j in ratio)
    if len(lead) > 1 or abs(total) < 1e-9 or any(r != round(r) for r in ratio.values()):
        return out
    # Every entry of the matrix between the two is a sum of sines and cosines of up to `most` times the leading angle: when
    # it leaves the line where it is at 2 * most + 1 angles, it does at all of them.
    most = int(sum(abs(r) for r in ratio.values()))

    def rel(angle: float) -> np.ndarray:
        m = np.eye(4)
        for j in ca:
            m = m @ turn(arm.joints[j].point, arm.joints[j].dir, ratio[j] * angle)
        k = np.eye(4)
        for j in cb:
            k = k @ turn(arm.joints[j].point, arm.joints[j].dir, ratio[j] * angle)
        return np.linalg.inv(m) @ k
    m = rel(77.0 / most)
    point = np.linalg.lstsq(np.eye(3) - m[:3, :3], m[:3, 3], rcond=None)[0]
    if all(np.abs(apply(rel(360.0 * k / (2 * most + 1)), np.array([point, point + 100 * way])) - [point, point + 100 * way]).max() < 1e-6 for k in range(2 * most + 1)):
        out.point, out.rate = point, sign
    return out


def pinned(a: Skin, b: Skin) -> list[tuple[str, str, np.ndarray]]:
    """Where a round pin of one side sits in a round hole of the other as drawn: (part of a, part of b, two points of the axis)."""
    def rounds(s: Skin):
        out = []
        for k, f in enumerate(s.faces):
            if f.geom_type != bd.GeomType.CYLINDER:
                continue
            c = BRepAdaptor_Surface(f.wrapped, True).Cylinder()
            p, d = c.Axis().Location(), c.Axis().Direction()
            p, d = np.array([p.X(), p.Y(), p.Z()]), np.array([d.X(), d.Y(), d.Z()])
            z = (s.tri[s.face == k] @ d)
            hole = (f.wrapped.Orientation() == TopAbs_REVERSED) == bool(c.Direct())
            out.append((s.parts[s.owner[k]], p, d, c.Radius(), hole, z.min(), z.max()))
        return out
    found = {}
    for n, p, d, r, hole, lo, hi in rounds(a):
        for m, q, e, t, other, low, high in rounds(b):
            if hole == other or np.linalg.norm(np.cross(d, e)) > 1e-4 or np.linalg.norm(np.cross(q - p, d)) > SEAT or not 0 <= (r - t if hole else t - r) <= SEAT:
                continue
            low, high = sorted((low * (d @ e) , high * (d @ e)))        # both measured along d: the axes are the same line
            if min(hi, high) - max(lo, low) > SEAT:
                at = p + d * (max(lo, low) - p @ d)
                found[n, m] = np.array([at, at + d * (min(hi, high) - max(lo, low))])
    return [(n, m, line) for (n, m), line in found.items()]


@dataclass
class Rest:
    """Which pairs of faces the angle makes no difference to."""
    turned: np.ndarray          # (faces of a, faces of b): one of the two goes all the way round the axis, so they are always as far apart as they are drawn
    beside: np.ndarray          # they can touch but never go through each other: along the axis, or in how far they are from it, one ends where the other begins


def _radius(face: bd.Face, way: np.ndarray, point: np.ndarray | None) -> float | None:
    """Of a cylinder round the axis."""
    if point is None or face.geom_type != bd.GeomType.CYLINDER:
        return None
    c = BRepAdaptor_Surface(face.wrapped, True).Cylinder()
    return c.Radius() if _on_axis(c.Axis(), way, point) else None


def _on_axis(axis, way: np.ndarray, point: np.ndarray) -> bool:
    p, d = axis.Location(), axis.Direction()
    return np.linalg.norm(np.cross([p.X(), p.Y(), p.Z()] - point, way)) < NEAR and _along([d.X(), d.Y(), d.Z()], way)


def _along(d, way: np.ndarray) -> bool:
    return np.linalg.norm(np.cross(d, way)) < 1e-6


def _whole(face: bd.Face, way: np.ndarray, point: np.ndarray) -> bool:
    """Whether every turn round the axis takes the face into itself: its surface is round about the axis or square to it, and all it
    ends at are full circles round the axis."""
    s, g = BRepAdaptor_Surface(face.wrapped, True), face.geom_type
    if g == bd.GeomType.PLANE:
        ok = np.linalg.norm(np.cross([*face.normal_at()], way)) * max(1.0, face.bounding_box().diagonal) < NEAR
    elif g == bd.GeomType.SPHERE:
        c = s.Sphere().Location()
        ok = np.linalg.norm(np.cross([c.X(), c.Y(), c.Z()] - point, way)) < NEAR
    elif g in (bd.GeomType.CYLINDER, bd.GeomType.CONE, bd.GeomType.TORUS):
        ok = _on_axis({bd.GeomType.CYLINDER: s.Cylinder, bd.GeomType.CONE: s.Cone, bd.GeomType.TORUS: s.Torus}[g]().Axis(), way, point)
    else:
        return False
    for e in face.edges() if ok else ():
        if BRep_Tool.Degenerated_s(e.wrapped) or BRep_Tool.IsClosed_s(e.wrapped, face.wrapped):
            continue            # a tip, or the seam where a face that goes all the way round meets itself
        if e.geom_type != bd.GeomType.CIRCLE or abs(e.length - 2 * math.pi * e.radius) > 1e-6 or not _along([*e.normal()], way) or \
                np.linalg.norm(np.cross(np.array([*e.arc_center]) - point, way)) > NEAR:
            return False
    return ok


def _profile(s: Skin, way: np.ndarray, point: np.ndarray | None) -> np.ndarray:
    """(triangles, 4): from where to where along the axis, and from how near to how far around it, of the piece of the face a
    triangle stands for: rather too much than too little. A turn changes none of them."""
    z = s.tri @ way
    near, far = np.zeros(len(z)), np.full(len(z), np.inf)
    if point is not None:
        u = np.cross(way, [1, 0, 0] if abs(way[0]) < 0.9 else [0, 1, 0])
        u /= np.linalg.norm(u)
        flat = np.stack([(s.tri - point) @ u, (s.tri - point) @ np.cross(way, u), np.zeros(z.shape)], -1)
        zero = np.zeros((len(flat), 3))
        d = np.minimum.reduce([_segments(flat[:, i], flat[:, (i + 1) % 3] - flat[:, i], zero, zero) for i in range(3)])
        near = np.where(np.isfinite(_onto(zero[:, None], flat)[:, 0]), 0.0, np.sqrt(d))
        far = np.linalg.norm(flat, axis=2).max(1)
    out = np.stack([z.min(1), z.max(1), near, far], 1)
    for k, f in enumerate(s.faces):
        level, round_ = _ends_right(f, way, point)
        of = s.face == k
        if not level:
            out[of, :2] += -TOL, TOL
        r = _radius(f, way, point)
        if r is not None:
            out[of, 2:] = r
        elif not round_:
            out[of, 2:] += -TOL, TOL
    return out


def _ends_right(f: bd.Face, way: np.ndarray, point: np.ndarray | None) -> tuple[bool, bool]:
    """Whether the triangles have it right where the face ends along the axis, and how near and far it is from it."""
    plane = f.geom_type == bd.GeomType.PLANE
    if plane and _along([*f.normal_at()], way):
        level = True
    elif plane or f.geom_type in (bd.GeomType.CYLINDER, bd.GeomType.CONE) and not _leans(f, way):       # its ends are at its edges
        level = all(e.geom_type == bd.GeomType.LINE or BRep_Tool.Degenerated_s(e.wrapped) or e.geom_type == bd.GeomType.CIRCLE and _along([*e.normal()], way) for e in f.edges())
    else:
        level = False
    return level, plane and all(e.geom_type == bd.GeomType.LINE for e in f.edges())


def _reach(s: Skin, profile: np.ndarray) -> np.ndarray:
    """(faces, 4): the same of every face."""
    out = np.array([[np.inf, -np.inf, np.inf, -np.inf]] * len(s.faces))
    for k, f in enumerate((np.minimum, np.maximum, np.minimum, np.maximum)):
        f.at(out[:, k], s.face, profile[:, k])
    return out


def _never_cross(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Of two profiles: one ends where the other begins, or before."""
    return np.logical_or.reduce([(x[..., k + 1] <= y[..., k] + NEAR) | (y[..., k + 1] <= x[..., k] + NEAR) for k in (0, 2)])


def rest(rel: Between, a: Skin, b: Skin, profiles: tuple[np.ndarray, np.ndarray] | None) -> Rest:
    out = Rest(*(np.zeros((len(a.faces), len(b.faces)), bool) for _ in range(2)))
    if rel.way is None:
        return out
    out.beside = _never_cross(_reach(a, profiles[0])[:, None], _reach(b, profiles[1])[None])
    if rel.point is not None:
        whole = [np.array([_whole(f, rel.way, rel.point) for f in s.faces]) for s in (a, b)]
        out.turned = whole[0][:, None] | whole[1][None]
    return out


def _leans(face: bd.Face, way: np.ndarray) -> bool:
    s = BRepAdaptor_Surface(face.wrapped, True)
    d = (s.Cylinder() if face.geom_type == bd.GeomType.CYLINDER else s.Cone()).Axis().Direction()
    return np.linalg.norm(np.cross([d.X(), d.Y(), d.Z()], way)) > 1e-6


# ---------------------------------------------------------------- a stretch of time

@dataclass
class Stretch:
    """The joints go from one pose to another, each at a speed of its own that does not change."""
    row: int
    start: float                    # seconds
    end: float
    angles: dict[str, float]        # of every joint at the start ...
    to: dict[str, float]            # ... and at the end

    def at(self, t: float) -> dict[str, float]:
        k = (t - self.start) / (self.end - self.start) if self.end > self.start else 0.0
        return {j: v + (self.to[j] - v) * k for j, v in self.angles.items()}


@dataclass
class Found:
    """Where two parts are closest, or first meet."""
    parts: tuple[str, str]
    row: int
    time: float
    angles: dict[str, float]
    apart: float                            # mm; 0 when they meet
    point: tuple[float, float, float] | None = None     # where the arm stands then
    clear: dict[str, float] | None = None   # of a hit: the last angles up to which it is shown that nothing touches ...
    clear_time: float | None = None         # ... and when that is


def _boxes(s: Skin, profile: np.ndarray) -> np.ndarray:
    """The profile of every ball."""
    out = np.zeros((len(s.mid), 4))
    out[:len(profile)] = profile
    for k in s.levels:
        x, y = out[s.below[k, 0]], out[s.below[k, 1]]
        out[k, ::2], out[k, 1::2] = np.minimum(x[:, ::2], y[:, ::2]), np.maximum(x[:, 1::2], y[:, 1::2])
    return out


class Pair:
    """Two sets of parts on two links."""

    def __init__(self, arm: Linkage, rel: Between, a: dict[str, bd.Shape], b: dict[str, bd.Shape], skins: tuple[Skin, Skin], gap: float,
                 ignore: Iterable[tuple[str, str]] = ()):
        """`gap`: how near they may come. `ignore`: pairs of parts, one of a and one of b, that are never looked at here."""
        self.arm, self.rel, self.shapes, self.gap = arm, rel, {**a, **b}, gap
        self.a, self.b = skins
        self.profiles = None if rel.way is None else tuple(_profile(s, rel.way, rel.point) for s in skins)
        self.boxes = None if rel.way is None else tuple(_boxes(s, p) for s, p in zip(skins, self.profiles))
        self.ignored = list(ignore)
        self.rest = rest(rel, *skins, self.profiles)
        self.may_hit, self.may_near = ~(self.rest.turned | self.rest.beside), ~self.rest.turned
        for x, y in self.ignored:
            of = self._of(x, y)
            self.may_hit &= ~of
            self.may_near &= ~of
        self.strict = False             # what is drawn near is no excuse, unless no turn can bring them nearer
        self.over: list[tuple[str, str]] = []           # parts that overlap as drawn: how they are drawn says nothing about how near they may be
        self.drawn = None

    def _of(self, x: str, y: str) -> np.ndarray:
        """The pairs of faces of these two parts."""
        return np.outer(self.a.owner == self.a.parts.index(x), self.b.owner == self.b.parts.index(y))

    def as_drawn(self, over: list[tuple[str, str]]) -> Pair:
        """Remember how near everything is drawn, but for the parts that overlap there."""
        self.over = over
        for x, y in over:                   # neither may be said to be clear because it is drawn clear
            of = self._of(x, y)
            self.may_hit |= of & ~self.rest.beside
            self.may_near |= of
        self.drawn = self._drawn() if self.gap else None
        return self

    def without(self, names: Iterable[tuple[str, str]]) -> Pair:
        """The same, but these pairs of parts are not looked at."""
        out = copy.copy(self)
        out.may_hit, out.may_near = self.may_hit.copy(), self.may_near.copy()
        for x, y in names:
            of = ~self._of(x, y)
            out.may_hit &= of
            out.may_near &= of
        return out

    def _drawn(self) -> np.ndarray:
        """(parts of a, parts of b): how near they are drawn, inf when further than the gap, or when they overlap there."""
        out = np.full((len(self.a.parts), len(self.b.parts)), np.inf)
        found = self._look(self.arm.angles({}), dict.fromkeys(self.arm.joints, 0.0), self.gap, self.tops(np.ones_like(self.may_hit)))
        if found is not None:
            (i, j), d, _ = found
            np.minimum.at(out, (self.a.owner[self.a.face[i]], self.b.owner[self.b.face[j]]), d)
        for x, y in self.over:
            out[self.a.parts.index(x), self.b.parts.index(y)] = np.inf
        return out

    def _between_profiles(self, i, j) -> np.ndarray:
        """Balls i of a and j of b are at least this far apart, whatever the angle."""
        x, y = self.boxes[0][i], self.boxes[1][j]
        dz, dr = (np.maximum(np.maximum(x[:, m] - y[:, m + 1], y[:, m] - x[:, m + 1]), 0.0) for m in (0, 2))
        return np.hypot(dz, dr)

    def _may_hit(self, i, j) -> np.ndarray:
        """Whether these triangles can go through each other at some angle."""
        out = self.may_hit[self.a.face[i], self.b.face[j]]
        return out & ~_never_cross(self.boxes[0][i], self.boxes[1][j]) if self.boxes else out

    def _news(self, i, j) -> np.ndarray:
        """Below which distance these triangles are nearer than their parts are drawn: a small gap that the assembly has anyway is
        no news. -inf where they cannot get there at any angle."""
        if self.drawn is None:
            return np.full(len(i), np.inf)
        out = self.drawn[self.a.owner[self.a.face[i]], self.b.owner[self.b.face[j]]] - SHARP
        steady = self._between_profiles(i, j) >= out if self.boxes else np.zeros(len(out), bool)
        return np.where(steady, -np.inf, np.inf if self.strict else out)

    # -- how far everything moves within half a stretch

    def _shift(self, half: dict[str, float], place, which: str, mid: np.ndarray, rad: np.ndarray) -> np.ndarray:
        """No point of the balls of link `which` (centres where they are now) goes further than this."""
        if self.rel.rate is not None:
            if which == "a":
                return np.zeros(len(mid))
            m = place[self.rel.b]
            p, d = apply(m, self.rel.point[None])[0], m[:3, :3] @ self.rel.way
            return abs(sum(self.rel.rate[j] * half[j] for j in self.rel.rate)) * (np.sqrt(np.maximum(_dot(mid - p, mid - p) - ((mid - p) @ d) ** 2, 0.0)) + rad)
        out = np.zeros(len(mid))
        for j in reversed(self.rel.of_a if which == "a" else self.rel.of_b):        # the outermost first: what it does widens the reach of the next
            m, joint = place[j], self.arm.joints[j]
            p, d = apply(m, np.array([joint.point]))[0], m[:3, :3] @ np.array(joint.dir)
            out = out + abs(half[j]) * (np.sqrt(np.maximum(_dot(mid - p, mid - p) - ((mid - p) @ d) ** 2, 0.0)) + rad + out)
        return out

    def _look(self, angles, half, limit: float, pairs):
        """The pairs of triangles that may come within `limit` in this stretch: (pairs, distance now, how much nearer they can get).
        None: there are none. Without distances: too many to measure while so much can still happen, look at a shorter stretch.
        `pairs`: the balls that were left over from a longer one."""
        place = self.arm.place(angles)
        ma, mb = place[self.rel.a], place[self.rel.b]
        need = limit + 2 * TOL
        i, j = pairs
        gi, gj = [], []
        while len(i):
            keep_i, keep_j, most = [], [], 0.0
            for k in range(0, len(i), FEW):
                p, q = i[k:k + FEW], j[k:k + FEW]
                if self.boxes:              # whatever the angle, they are at least this far apart
                    may = self._between_profiles(p, q) <= need if limit else ~_never_cross(self.boxes[0][p], self.boxes[1][q])
                    p, q = p[may], q[may]
                ca, cb, ra, rb = apply(ma, self.a.mid[p]), apply(mb, self.b.mid[q]), self.a.rad[p], self.b.rad[q]
                shift = self._shift(half, place, "a", ca, ra) + self._shift(half, place, "b", cb, rb)
                near = ((ca - cb) ** 2).sum(-1) <= (ra + rb + shift + need) ** 2
                keep_i.append(p[near])
                keep_j.append(q[near])
                most = max(most, shift[near].max(initial=0.0))
            i, j = np.concatenate(keep_i), np.concatenate(keep_j)
            if len(i) + sum(map(len, gi)) > MANY and most > COARSE:
                return (np.concatenate([i, *gi]), np.concatenate([j, *gj])), None, None
            ends = (self.a.below[i, 0] < 0) & (self.b.below[j, 0] < 0)
            gi.append(i[ends])
            gj.append(j[ends])
            i, j = i[~ends], j[~ends]
            one = (self.b.below[j, 0] < 0) | (self.a.below[i, 0] >= 0) & (self.a.rad[i] >= self.b.rad[j])       # the larger ball is opened
            i, j = (np.concatenate([self.a.below[i[one]].ravel(), np.repeat(i[~one], 2)]), np.concatenate([np.repeat(j[one], 2), self.b.below[j[~one]].ravel()]))
        i, j = np.concatenate(gi or [i]), np.concatenate(gj or [j])
        if not len(i):
            return None
        d, shift = [], []
        for k in range(0, len(i), FEW):
            p, q = i[k:k + FEW], j[k:k + FEW]
            d.append(apart(apply(ma, self.a.tri[p]), apply(mb, self.b.tri[q])))
            shift.append(self._shift(half, place, "a", apply(ma, self.a.mid[p]), self.a.rad[p]) + self._shift(half, place, "b", apply(mb, self.b.mid[q]), self.b.rad[q]))
        d, shift = np.concatenate(d), np.concatenate(shift)
        k = d <= shift + need
        return ((i[k], j[k]), d[k], shift[k]) if k.any() else None

    def tops(self, look: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Where to begin: the balls of all pairs of faces that are to be looked at."""
        f, g = np.nonzero(look)
        return self.a.top[f], self.b.top[g]

    def names(self, i, j) -> tuple[str, str]:
        """Whose the triangles i and j are."""
        while self.a.below[i, 0] >= 0:
            i = self.a.below[i, 0]
        while self.b.below[j, 0] >= 0:
            j = self.b.below[j, 0]
        return self.a.parts[self.a.owner[self.a.face[i]]], self.b.parts[self.b.owner[self.b.face[j]]]

    # -- the real solids

    def touching(self, angles) -> list[tuple[str, str]]:
        """Parts whose skins are as close as they can be told apart, all faces taken."""
        found = self._look(angles, dict.fromkeys(self.arm.joints, 0.0), NEAR, self.tops(np.ones_like(self.may_hit)))
        return [] if found is None else sorted({(self.a.parts[x], self.b.parts[y]) for x, y in set(zip(self.a.owner[self.a.face[found[0][0]]].tolist(), self.b.owner[self.b.face[found[0][1]]].tolist()))})

    def boxed(self, angles) -> list[tuple[str, str]]:
        """Parts one of which may be inside the other, where their skins do not meet."""
        place = self.arm.place(angles)

        def boxes(k: Skin, m: np.ndarray):
            t, of = apply(m, k.tri), k.solid[k.face]
            lo, hi = np.full((of.max() + 1, 3), np.inf), np.full((of.max() + 1, 3), -np.inf)
            np.minimum.at(lo, of, t.min(1))
            np.maximum.at(hi, of, t.max(1))
            return lo, hi, [k.parts[k.owner[np.argmax(k.solid == n)]] for n in range(len(lo))]
        (la, ha, na), (lb, hb, nb) = boxes(self.a, place[self.rel.a]), boxes(self.b, place[self.rel.b])
        holds = lambda l, h, m, g: ((l[:, None] <= m[None] + 2 * TOL) & (g[None] <= h[:, None] + 2 * TOL)).all(-1)            # noqa: E731, E741
        i, j = np.nonzero(holds(la, ha, lb, hb) | holds(lb, hb, la, ha).T)
        return sorted({(na[x], nb[y]) for x, y in zip(i, j)})

    def common(self, angles, names: tuple[str, str]) -> bd.Vector | None:
        """A point of what the two solids have in common then."""
        m = _Moved(self, self.arm.place(angles))
        both = geom.common_pieces(m[names[0]], m[names[1]])
        return geom.inside_point(max(both, key=lambda s: abs(s.volume))) if both else None

    def distance(self, angles, faces: Iterable[tuple[int, int]], where: bool = False):
        """How far those pairs of faces really are from each other; `where`: and the point of a."""
        place, best = self.arm.place(angles), (math.inf, None)
        for f, g in faces:
            d, p, _ = geom.nearest(geom.moved(self.a.faces[f], place[self.rel.a]), geom.moved(self.b.faces[g], place[self.rel.b]))
            if d < best[0]:
                best = d, p
        return best if where else best[0]


class _Moved(dict):
    def __init__(self, pair: Pair, place):
        super().__init__()
        self.pair, self.place = pair, place

    def __missing__(self, name):
        link = self.pair.rel.a if name in self.pair.a.parts else self.pair.rel.b
        self[name] = geom.moved(self.pair.shapes[name], self.place[link])
        return self[name]


@dataclass
class Seen:
    """What came of one pair in one stretch."""
    hit: Found | None = None
    near: Found | None = None                       # the narrowest place, when it is less than was asked for
    open: list[tuple[float, float, tuple[str, str]]] = field(default_factory=list)       # from when to when nobody can say, and of which parts


class _Walk:
    """Through a stretch from its start to its end."""

    def __init__(self, pair: Pair, s: Stretch, until: float, limit: float):
        self.pair, self.s, self.until, self.limit, self.best = pair, s, until, limit, limit
        self.out = Seen()
        self.span = s.end - s.start
        self.length = {j: math.radians(s.to[j] - v) for j, v in s.angles.items()}
        self.speed = max((abs(s.to[j] - s.angles[j]) for j in (*pair.rel.of_a, *pair.rel.of_b)), default=0.0) / self.span if self.span else 0.0      # degrees a second
        self.tired, self.clear, self.sure = 0, s.start, True          # `clear`: up to here it is shown that nothing touches
        self.tried: set = set()

    def go(self) -> Seen:
        self.walk(self.s.start, self.s.end, self.pair.tops(self.pair.may_near if self.limit else self.pair.may_hit))
        if self.out.open and not self.out.hit:
            self.look_closer()
        if self.out.near and not self.out.hit:
            self.settle()
        return self.out

    def walk(self, lo: float, hi: float, pairs) -> bool:
        """True when they met, and the rest does not matter."""
        if time.monotonic() > self.until:
            raise Late
        pair, mid = self.pair, (lo + hi) / 2
        part = (hi - lo) / 2 / self.span if self.span else 0.0
        found = pair._look(self.s.at(mid), {j: v * part for j, v in self.length.items()}, self.best, pairs)
        if found is None:
            return self.cleared(hi)
        pairs, d, shift = found
        if d is not None:
            (i, j), least = pairs, d - shift - 2 * TOL
            hits = pair._may_hit(i, j) & (least <= 0)
            if self.limit:
                news = pair._news(i, j)
                noted = d < news
                k = np.where(noted, d, np.inf).argmin()
                if noted[k] and d[k] < self.best:
                    self.best = float(d[k])
                    self.out.near = Found(pair.names(i[k], j[k]), self.s.row, mid, self.s.at(mid), self.best)
                hits |= least <= np.minimum(self.best - SHARP, news)
            if not hits.any():
                return self.cleared(hi)
            pairs, d, shift = (i[hits], j[hits]), d[hits], shift[hits]
            if shift.max() <= FINE:
                return self.leaf(lo, hi, pairs, d, shift)
            k = pair._may_hit(*pairs) & (d - shift - 2 * TOL <= 0)
            if self.tired >= TIRED and k.any():         # only what may meet is given up; of what is merely near the narrowest place is still wanted
                for names in sorted({pair.names(i, j) for i, j in zip(pairs[0][k], pairs[1][k])}):
                    self.give_up(lo, hi, names)
                return False
        return self.walk(lo, mid, pairs) or self.walk(mid, hi, pairs)

    def cleared(self, hi: float) -> bool:
        if self.sure:
            self.clear = hi
        return False

    def give_up(self, lo: float, hi: float, names) -> None:
        self.sure = False
        self.out.open.append((lo, hi, names))

    def leaf(self, lo: float, hi: float, pairs, d, shift) -> bool:
        """The stretch is as short as it gets, and the triangles, which are off by a little, leave it open: ask the real faces."""
        pair, mid, sure = self.pair, (lo + hi) / 2, True
        hits = pair._may_hit(*pairs) & (d - shift - 2 * TOL <= 0)
        doubt: dict[tuple[str, str], set] = {}
        for i, j in zip(pairs[0][hits], pairs[1][hits]):
            doubt.setdefault(pair.names(i, j), set()).add((int(pair.a.face[i]), int(pair.b.face[j])))
        for names, faces in doubt.items():
            if self.met(mid, names):
                return True
            if pair.distance(self.s.at(mid), faces) <= shift.max() + 1e-6:
                self.give_up(lo, hi, names)
                sure = False
        self.tired = 0 if sure else self.tired + 1
        return self.cleared(hi) if sure else False

    def met(self, t: float, names) -> bool:
        at = self.pair.common(self.s.at(t), names)
        if at is not None:
            self.out.hit = Found(names, self.s.row, t, self.s.at(t), 0.0, tuple(at), self.s.at(self.clear), self.clear)
        return at is not None

    def look_closer(self) -> None:
        """Some of the way could not be shown to be clear: try whether they really meet there. To find nothing proves nothing."""
        first = None
        for names in dict.fromkeys(n for _, _, n in self.out.open):
            lo, hi = min(a for a, _, n in self.out.open if n == names), max(b for _, b, n in self.out.open if n == names)
            n = max(2, math.ceil((hi - lo) * self.speed / TRY))
            last = lo
            for t in (lo + (hi - lo) * k / n for k in range(n + 1)):
                if time.monotonic() > self.until:
                    return
                if self.pair.common(self.s.at(t), names) is None:
                    last = t
                    continue
                while (t - last) * self.speed > 0.02:
                    mid = (t + last) / 2
                    t, last = (mid, last) if self.pair.common(self.s.at(mid), names) is not None else (t, mid)
                if first is None or t < first[0]:
                    first = t, names
                break
        if first:
            self.met(*first)

    def settle(self) -> None:
        """The narrowest place is known to within SHARP: from there downhill to the bottom, and measured on the real faces."""
        near, pair = self.out.near, self.pair
        still = dict.fromkeys(self.length, 0.0)
        tops = pair.tops(pair.may_near)

        def at(t: float):
            found = pair._look(self.s.at(t), still, near.apart, tops)
            if found is None or found[1] is None:
                return None
            (i, j), d, _ = found
            d = np.where(d < pair._news(i, j), d, np.inf)
            k = d.argmin()
            return (float(d[k]), pair.names(i[k], j[k]), (int(pair.a.face[i[k]]), int(pair.b.face[j[k]])), t) if d[k] < math.inf else None
        best = at(near.time)
        step = 1.0 / self.speed if self.speed else 0.0
        while step * self.speed > 0.02 and best and time.monotonic() < self.until:
            for t in (best[3] - step, best[3] + step):
                if self.s.start <= t <= self.s.end and (there := at(t)) and there[0] < best[0] - 1e-6:
                    best = there
                    break
            else:
                step /= 2
        if best:
            d, names, faces, t = best
            real, point = pair.distance(self.s.at(t), {faces}, True)
            self.out.near = Found(names, self.s.row, t, self.s.at(t), real, tuple(point))


def follow(pair: Pair, s: Stretch, until: float, limit: float) -> Seen:
    """Go through a stretch. `limit`: whatever comes nearer than this is wanted, not nearer than 0 only whether they meet.
    Raises Late after `until` (time.monotonic)."""
    return _Walk(pair, s, until, limit).go()
