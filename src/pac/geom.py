"""Low-level geometry helpers on top of build123d / OpenCascade.

Parts of this file are adapted from OpenAI community-plugins
`plugins/physical-engineering/scripts/` (`engineering.py`, `assembly_fit.py`,
`verify_geometry.py`; Apache-2.0, commit 7df7a41). See THIRD_PARTY_NOTICES.md.
Changes are marked "Modified:" next to each adapted function.
"""
from __future__ import annotations

import hashlib
import itertools
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterator

import build123d as bd
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
from OCP.gp import gp_Cylinder, gp_Trsf, gp_Vec
from OCP.ShapeAnalysis import ShapeAnalysis_CanonicalRecognition
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Compound, TopoDS_Shape

from . import bands

# Intersections smaller than this are treated as numerical noise, not contact.
VOLUME_EPS = 1e-4  # mm^3
SKIN_TOL = 0.01     # mm: how far the triangles that stand in for a skin are from it, at most; for a small solid ...
SKIN_SHARE = 2e-4   # ... this share of its size
SKIN_RAYS = 6000    # places all over the skin that are looked at first: what is plainly wrong is soon found
FACE_RAYS = 8       # places on each face that are looked at, and ...
BESIDE = 5          # ... how much further beside a crossing each time, from how far the triangles may be off up to the size of the solid
PAIRS = 3e8         # at most so many pairs of triangles next to each other are looked at (a tangle has no end), ...
TOUCHING = 1.2e7    # ... so many of them whose boxes touch, ...
LINES = 1e9         # ... so many lines times triangles that may be in their way, ...
CROWD = 1e6         # ... and so many that touch 64 of them at a time, and places beside crossings
HALF = math.pi - 1e-3   # an arc has to go half way round to pass for a hole; less holds nothing and is most often a rounded edge
FREE_TOL = 1e-3         # mm: a free-form face this close to a cylinder or a plane is taken for one, with a doubt
RIM = 48                # places along an edge of a free-form wall, to see how far round it goes
SKINS_MEET = 1e-6   # mm: skins this close are taken to meet
SKINS_BOX = 1e-3    # mm: a box may be so much too small for what is in it; far more than the kernel's own tolerance
GAP_BIN = 0.1       # mm: resolution at which gaps in a hole wall are added up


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
    if solids and any(-math.inf < s.volume < 0 for s in solids):
        raise ValueError("a solid is inside out")
    if not solids or any(not 0 < s.volume < math.inf for s in solids):
        raise ValueError("no valid solids")
    if len(shape.faces()) > sum(len(s.faces()) for s in solids):
        # a surface has no volume, so every collision test would silently see through it
        raise ValueError("has surfaces that do not belong to a solid")
    key = digest(path)              # by content: the same file is read for many packages
    if key not in _FAULTS:
        _FAULTS[key] = next((f for x in solids if (f := misread(x) or fault_of(x))), "")
    if _FAULTS[key]:
        raise ValueError(_FAULTS[key])
    return shape


_FAULTS: dict[str, str] = {}        # fingerprint of a file -> what is wrong with its solids


class Tangled(ValueError):
    """Too many triangles lie across each other."""


def fault_of(solid: bd.Solid) -> str:
    """Why nothing that is worked out with this solid can be trusted ("" when it can). Where it runs through itself, part
    of it is inside out, and what lies in there has nothing in common with it; the kernel may call it valid all the same."""
    if not solid.is_valid:
        return "a solid is not valid"
    tol = min(SKIN_TOL, SKIN_SHARE * solid.bounding_box().diagonal)
    crossed = None
    for t in (tol, tol / 4):            # finer triangles, when those of two faces do not quite meet and nobody can count
        faces = triangles(solid, t)
        if faces is None:
            return "a face cannot be drawn"
        try:
            crossed = runs_through_itself(faces, t)
        except Tangled:
            return "a solid is too tangled to tell whether it runs through itself"
        if crossed is not None:
            break
    return "" if crossed is False else "a solid runs through itself" if crossed else "cannot tell whether a solid runs through itself"


def misread(solid: bd.Solid) -> str:
    """Where a swept rod turns a round corner, its face is a slice of a ball drawn as a surface of revolution. The kernel
    writes it as it is, but at some corners reads the rest of the ball instead: a ball of material is missing, in a solid
    that is sound otherwise. Such a rest is more than half a turn, and what the corner needs never is. With material added
    on both sides of the corner it can reach all the way round, but unlike a full turn it does not close on itself: no
    edge of it is a seam. A part that was really made with more than half a turn looks the same, so nobody can say."""
    for f in solid.faces():
        if f.geom_type != bd.GeomType.REVOLUTION:
            continue
        u0, u1, _, _ = BRepTools.UVBounds_s(f.wrapped)
        edges = [e.wrapped for w in f.wires() for e in w.edges()]
        tips = [BRep_Tool.Degenerated_s(e) for e in edges]
        if u1 - u0 > math.pi + 1e-3 and sum(tips) >= 2 and not any(BRep_Tool.IsClosed_s(e, f.wrapped) for e, t in zip(edges, tips) if not t):
            return "a round corner may have been read the wrong way round"
    return ""


def triangles(solid: bd.Shape, tol: float) -> list[np.ndarray] | None:
    """The skin, face by face, as triangles (n, 3, 3), counter-clockwise seen from outside, no further than `tol` from it."""
    for t in (tol, tol / 4):            # the second time only for the rims of a band that the kernel does not draw
        BRepMesh_IncrementalMesh(solid.wrapped, t, False, 0.5, False)
        faces = solid.faces()
        out = [_triangles(f) for f in faces]
        if all(k is not None for k in out):
            return out
        sides: dict[bd.Edge, list] = {}
        for f in faces:
            for e in f.edges():
                sides.setdefault(e, []).append(f.wrapped)
        finer = False
        for n, f in enumerate(faces):
            if out[n] is None:
                out[n], more = bands.draw(f, lambda e, f=f: [o for o in sides[e] if not o.IsSame(f.wrapped)], tol)
                if out[n] is None and not more:
                    return None
                finer |= more
        if not finer:
            return out
    return None


def _triangles(face: bd.Face) -> np.ndarray | None:
    loc = TopLoc_Location()
    t = BRep_Tool.Triangulation_s(face.wrapped, loc)
    if t is None:
        return None
    move = loc.Transformation()
    m = np.array([[move.Value(i, j) for j in range(1, 5)] for i in range(1, 4)])
    nodes = np.array([(p.X(), p.Y(), p.Z()) for p in map(t.Node, range(1, t.NbNodes() + 1))]) @ m[:, :3].T + m[:, 3]
    corners = nodes[np.array([k.Get() for k in map(t.Triangle, range(1, t.NbTriangles() + 1))]) - 1]
    return corners[:, ::-1] if face.wrapped.Orientation() == TopAbs_REVERSED else corners


def runs_through_itself(faces: list[np.ndarray], tol: float) -> bool | None:
    """Go straight through and count: into the solid is +1, out of it -1. Anything but 0 and 1 in between is a part that is
    there twice, or inside out. Such a part ends where the skin crosses itself, or it is all that a closed piece of skin has
    in it: so it is enough to look next to every crossing, and from a few places on each face. None: where the count came
    out wrong it did not end at 0 either, so there is a slit between the triangles."""
    skin = np.concatenate(faces)
    some = [f[np.linspace(0, len(f) - 1, min(FACE_RAYS, len(f))).astype(int)] for f in faces] + [skin[np.linspace(0, len(skin) - 1, min(SKIN_RAYS, len(skin))).astype(int)]]
    a, b = 0.302, 0.731                 # askew, so that no wall of a usual part is looked at along its face
    turn = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]) @ np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    middle = skin.reshape(-1, 3).mean(0)
    t = (skin - middle) @ turn.T
    up = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2]
    t, up = t[np.abs(up) > 1e-12], up[np.abs(up) > 1e-12]
    lo, hi, sign = t.min(1), t.max(1), np.sign(up)
    work = 0

    def count(at: np.ndarray) -> np.ndarray:
        """For lines through these places: 0 nothing wrong, 1 wrong, 2 wrong but it does not end at 0 either."""
        nonlocal work
        says = np.zeros(len(at), int)
        for q in clusters(at[:, :2]):       # those that are looked at together are close to each other
            p = at[q]
            k = np.nonzero(np.all((lo[:, :2] <= p[:, :2].max(0)) & (hi[:, :2] >= p[:, :2].min(0)), axis=1))[0]
            work += len(p) * len(k)
            if work > LINES:
                raise Tangled
            c, x, y = t[k], p[:, None, 0], p[:, None, 1]
            side = [(c[:, j, 0] - c[:, i, 0]) * (y - c[:, i, 1]) - (c[:, j, 1] - c[:, i, 1]) * (x - c[:, i, 0]) for i, j in ((0, 1), (1, 2), (2, 0))]
            over = np.all([s * sign[k] >= 0 for s in side], axis=0)
            z = (side[0] * c[:, 2, 2] + side[1] * c[:, 0, 2] + side[2] * c[:, 1, 2]) / up[k]
            for i, row, here in zip(q, z, over):
                n = np.nonzero(here)[0]
                n = n[np.argsort(-row[n])]                  # from above; where two skins are as close as the triangles are off, nobody knows
                times = np.cumsum(sign[k][n])
                inside = times[:-1][row[n][:-1] - row[n][1:] > 2.1 * tol]
                if len(inside) and (inside.min() < 0 or inside.max() > 1):
                    says[i] = 1 if times[-1] == 0 else 2
            if (says[q] == 1).any():
                break
        return says

    unclear = False
    for at in ((p - middle) @ turn.T for p in itertools.chain([np.concatenate(some).mean(1)], beside_crossings(skin, tol))):
        says = count(at)
        if len(slit := at[says == 2]) and not (says == 1).any():        # a hair's breadth beside it there is no slit
            again = np.array([count(slit + np.array([x, y, 0]) * tol) for x, y in ((3, 1), (-1, 3), (-3, -1), (1, -3))])
            says = np.append(says, again)
            unclear |= bool((again == 2).all(0).any())
        if (says == 1).any():
            return True
    return None if unclear else False


def clusters(at: np.ndarray, size: int = 64) -> list[np.ndarray]:
    """Which of these places are close to each other: lists of at most about `size`."""
    out = [np.arange(len(at))]
    for axis in range(at.shape[1]):
        left = at.shape[1] - axis
        out = [q for k in out for q in np.array_split(k[np.argsort(at[k, axis])], math.ceil((len(k) / size) ** (1 / left)))]
    return [k for k in out if len(k)]


def beside_crossings(skin: np.ndarray, tol: float) -> Iterator[np.ndarray]:
    """Places next to where an edge of one triangle goes through another one: on the side that both have their backs to, and
    on the side that both face. If the skin really crosses itself there, one of the two is there twice or inside out."""
    lo, hi = skin.min(1), skin.max(1)
    near = clusters(skin.mean(1))
    clo, chi = (np.array([f(v[k], axis=0) for k in near]) for f, v in ((np.min, lo), (np.max, hi)))
    normal = np.cross(skin[:, 1] - skin[:, 0], skin[:, 2] - skin[:, 0])
    size = np.linalg.norm(normal, axis=1)
    normal = normal / np.maximum(size, 1e-300)[:, None]
    far = tol * BESIDE ** np.arange(1, 1 + math.ceil(math.log(np.linalg.norm(hi.max(0) - lo.min(0)) / tol, BESIDE)))
    out, held, pairs, touching, places = [], 0, 0, 0, 0
    for i, k in enumerate(near):
        others = np.concatenate([near[j] for j in np.nonzero(np.all((clo <= chi[i]) & (chi >= clo[i]), axis=1))[0]])
        others = others[np.all((lo[others] <= chi[i]) & (hi[others] >= clo[i]), axis=1)]
        pairs += len(k) * len(others)
        if pairs > PAIRS:
            raise Tangled
        e, t = np.nonzero(np.all((lo[k][:, None] <= hi[others]) & (hi[k][:, None] >= lo[others]), axis=2))
        touching += len(e)
        if len(e) > CROWD or touching > TOUCHING:
            raise Tangled
        e, t = k[e], others[t]                  # edges of e through t; the other way round comes when it is the turn of t
        e, t = (v[(e != t) & (size[e] > 0) & (size[t] > 0)] for v in (e, t))
        for a, b in ((0, 1), (1, 2), (2, 0)):
            p, q, c, n = skin[e, a], skin[e, b], skin[t], normal[t]
            dp, dq = (np.einsum("ij,ij->i", v - c[:, 0], n) for v in (p, q))
            w = np.nonzero((dp * dq < 0) & (np.minimum(np.abs(dp), np.abs(dq)) > 1e-9))[0]
            x = p[w] + (q[w] - p[w]) * (dp[w] / (dp[w] - dq[w]))[:, None]
            c, n, slack = c[w], n[w], -1e-9 * size[t[w]]
            inside = np.all([np.einsum("ij,ij->i", np.cross(c[:, (j + 1) % 3] - c[:, j], x - c[:, j]), n) >= slack for j in range(3)], axis=0)
            places += inside.sum() * 2 * len(far)
            if places > CROWD:
                raise Tangled
            both = normal[e[w]][inside] + n[inside]
            both /= np.maximum(np.linalg.norm(both, axis=1), 1e-9)[:, None]
            out += [x[inside] + s * both for s in (*far, *-far)]
            held += len(both) * 2 * len(far)
        if held > SKIN_RAYS or held and i == len(near) - 1:      # looked at as they come: the first bad one ends it
            yield np.concatenate(out)
            out, held = [], 0


def common_volume(a: bd.Shape | Body, b: bd.Shape | Body) -> tuple[float, bd.BoundBox | None]:
    """Volume of the common solid of a and b, and its bounding box."""
    vol, box = 0.0, None
    for s in common_pieces(a, b):
        vol += abs(s.volume)
        sb = s.bounding_box()
        box = sb if box is None else box.add(sb)
    return vol, box


def closer_than(a: bd.Shape, b: bd.Shape, d: float) -> bool:
    p, q = a.bounding_box(), b.bounding_box()
    if max(max(p.min.X - q.max.X, q.min.X - p.max.X), max(p.min.Y - q.max.Y, q.min.Y - p.max.Y), max(p.min.Z - q.max.Z, q.min.Z - p.max.Z)) > d:
        return False
    return nearest(a, b)[0] <= d


def nearest(a: bd.Shape, b: bd.Shape) -> tuple[float, bd.Vector, bd.Vector]:
    """(distance, the point of a, the point of b) where two shapes are closest; 0 when they touch or overlap.

    For solids the kernel also asks of every corner whether it is inside the other one, which takes most of the time. When no
    solid can lie wholly inside another, their skins say the same; where these meet, the solids are asked after all."""
    if _all_skin(a) and _all_skin(b) and not _may_be_inside(body(a), body(b)):
        got = _skin(a).distance_to_with_closest_points(_skin(b))
        if got[0] > SKINS_MEET:
            return got
    return a.distance_to_with_closest_points(b)


def distance(a: bd.Shape, b: bd.Shape) -> float:
    return nearest(a, b)[0]


def _may_be_inside(a: Body, b: Body) -> bool:
    return any(all(q[0][i] - SKINS_BOX <= p[0][i] and p[1][i] <= q[1][i] + SKINS_BOX for i in range(3))
               for one, other in ((a, b), (b, a)) for _, p in one.solids for _, q in other.solids)


def _all_skin(shape: bd.Shape) -> bool:
    """Solids and nothing else: a centre line that somebody left in the file belongs to no skin, and is measured to all the same."""
    return TopExp_Explorer(shape.wrapped, TopAbs_SOLID).More() and not any(
        TopExp_Explorer(shape.wrapped, *k).More() for k in ((TopAbs_SHELL, TopAbs_SOLID), (TopAbs_FACE, TopAbs_SHELL), (TopAbs_EDGE, TopAbs_SHELL), (TopAbs_VERTEX, TopAbs_SHELL)))


def _skin(shape: bd.Shape) -> bd.Compound:
    """All that a shape is bounded by, without what is inside."""
    out, make = TopoDS_Compound(), BRep_Builder()
    make.MakeCompound(out)
    found = TopExp_Explorer(shape.wrapped, TopAbs_SHELL)
    while found.More():
        make.Add(out, found.Current())
        found.Next()
    return bd.Compound(out)


def features(shape: bd.Shape) -> np.ndarray:
    """Boxes (low corner, high corner) of all edges and of the curved faces: what can meet first when a shape is moved."""
    boxes = [x.bounding_box() for x in (*shape.edges(), *(f for f in shape.faces() if f.geom_type != bd.GeomType.PLANE))]
    return np.array([[*b.min, *b.max] for b in boxes]).reshape(-1, 6)


def reach_from_axis(shape: bd.Shape) -> float:
    """How far the outside of a shape is from local Z at most, corners too; a hair more, never less."""
    far = 0.0
    for e in shape.edges():
        if e.geom_type == bd.GeomType.CIRCLE:
            far = max(far, math.hypot(e.arc_center.X, e.arc_center.Y) + e.radius)
            continue
        n = 1 if e.geom_type == bd.GeomType.LINE else 32
        far = max([far, *(math.hypot(p.X, p.Y) + (0.0 if n == 1 else 0.005 * e.length / n) for p in (e.position_at(k / n) for k in range(n + 1)))])
    return far


def depth_inside(shape: bd.Shape, at: bd.Vector) -> float:
    """How far a point is from the surface of the solid it is in; 0 outside."""
    return max((min(f.distance_to(at) for f in s.faces()) for s in shape.solids() if s.is_inside(at)), default=0.0)


def inside_point(solid: bd.Solid) -> bd.Vector:
    """A point of the solid: the middle of its box, or the corner next to it when the middle is not in it."""
    c = solid.bounding_box().center()
    return c if solid.is_inside(c) else min((v.center() for v in solid.vertices()), key=lambda p: (p - c).length)


def common_pieces(a: bd.Shape | Body, b: bd.Shape | Body, *, keep_small: bool = False) -> list[bd.Solid]:
    """The solids a and b have in common. A motion proof needs even a trace of overlap:
    the maximum on the interval can be larger than the volume at a single position.

    Adapted from assembly_fit.boolean_solids / measure_pair.
    Modified: returns the common solids only (no closest points), skips the
    boolean when bounding boxes are disjoint, and intersects solid by solid: a part
    whose own solids overlap each other (common in vendor models) makes a boolean on
    the whole compound "succeed" with an empty result. Overlapping solids are counted
    twice, so the volume is an upper bound; only zero / non-zero decides a check.
    """
    a, b = body(a), body(b)
    if not a.near(b):
        return []
    out: list[bd.Solid] = []
    for x, xb in a.solids:
        for y, yb in b.solids:
            if not _overlap(xb, yb):
                continue
            op = BRepAlgoAPI_Common(x, y)
            if not op.IsDone() or op.Shape().IsNull():
                raise ValueError("incomplete boolean during collision test")
            common = bd.Compound.cast(op.Shape())
            if not common.is_valid:
                raise ValueError("invalid boolean result during collision test")
            pieces = common.solids()
            if sum(abs(s.volume) for s in pieces) > (0 if keep_small else VOLUME_EPS):
                out += pieces
    return out


Corners = tuple[tuple[float, float, float], tuple[float, float, float]]        # the lowest and the highest one of a box


def _overlap(a: Corners, b: Corners, pad: float = 1e-6) -> bool:
    return all(a[0][i] <= b[1][i] + pad and b[0][i] <= a[1][i] + pad for i in range(3))


@dataclass(frozen=True)
class Body:
    """The solids of a shape with their boxes. To find a box takes longer than most of what is done with it, so one that
    is asked about again and again, or moved along a path, keeps it."""
    solids: list[tuple[TopoDS_Shape, Corners]]
    box: Corners

    def shifted(self, x: float, y: float, z: float) -> Body:
        move = gp_Trsf()
        move.SetTranslation(gp_Vec(x, y, z))
        where = TopLoc_Location(move)

        def by(box: Corners) -> Corners:
            return tuple((c[0] + x, c[1] + y, c[2] + z) for c in box)
        return Body([(s.Moved(where), by(b)) for s, b in self.solids], by(self.box))

    def near(self, other: Body) -> bool:
        return _overlap(self.box, other.box)


class _Same:
    """A shape as a key: the same geometry at the same place, however often it was wrapped anew."""
    __slots__ = ("shape",)

    def __init__(self, shape: TopoDS_Shape):
        self.shape = shape

    def __hash__(self) -> int:
        return hash(self.shape)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Same) and self.shape.IsEqual(other.shape)


@lru_cache(maxsize=4096)
def _box(key: _Same) -> Corners:
    b = bd.Solid(key.shape).bounding_box()
    return tuple(b.min), tuple(b.max)


def body(shape: bd.Shape | Body) -> Body:
    if isinstance(shape, Body):
        return shape
    solids = [(s.wrapped, _box(_Same(s.wrapped))) for s in shape.solids()]
    lo, hi = zip(*(b for _, b in solids)) if solids else (((math.inf,) * 3,), ((-math.inf,) * 3,))
    return Body(solids, (tuple(map(min, zip(*lo))), tuple(map(max, zip(*hi)))))


def _boxes_overlap(a: bd.BoundBox, b: bd.BoundBox, pad: float = 1e-6) -> bool:
    amin, amax, bmin, bmax = tuple(a.min), tuple(a.max), tuple(b.min), tuple(b.max)
    return all(amin[i] <= bmax[i] + pad and bmin[i] <= amax[i] + pad for i in range(3))


def moved(shape: bd.Shape, matrix: np.ndarray) -> bd.Shape:
    """The shape turned and shifted by a 4 x 4 matrix."""
    t = gp_Trsf()
    t.SetValues(*(float(v) for v in np.asarray(matrix)[:3].ravel()))
    return shape.moved(bd.Location(t))


def axis_plane(point, direction) -> bd.Plane:
    """Local frame for an insertion: origin on the axis, local +Z opposite to the insertion direction
    (so the part moves towards -Z while being inserted)."""
    d = bd.Vector(*direction).normalized()
    return bd.Plane(origin=bd.Vector(*point), z_dir=-d)


def to_local(plane: bd.Plane, shape: bd.Shape) -> bd.Shape:
    return plane.to_local_coords(shape)


@dataclass
class Bore:
    """A full-circle cylindrical wall (of a hole, or of a shaft) in the local axis frame."""
    x: float
    y: float
    diameter: float
    z0: float
    z1: float
    parallel: bool

    @property
    def offset(self) -> float:
        return self.offset_from((0.0, 0.0))

    def offset_from(self, xy: tuple[float, float]) -> float:
        return math.hypot(self.x - xy[0], self.y - xy[1])


def _cylinders(part: bd.Shape, inward: bool) -> list[Bore]:
    """Full-circle cylindrical walls of a part (already in the local axis frame).

    Adapted from verify_geometry._cylinders.
    Modified: works in a caller-provided frame, keeps only the fields we need, records
    whether the axis is parallel to local Z instead of returning raw axes, can look for
    shafts as well as holes, and joins a wall that is split into several arcs (many CAD
    systems export a hole as two half cylinders).
    """
    full, arcs = [], []
    for face in part.faces():
        surface = BRepAdaptor_Surface(face.wrapped, True)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surface.Cylinder()
        ax = cyl.Axis()
        p, d = ax.Location(), ax.Direction()
        dv = bd.Vector(d.X(), d.Y(), d.Z())
        probe = face.position_at(0.5, 0.5)
        radial = probe - bd.Vector(p.X(), p.Y(), p.Z())
        radial = radial - dv * radial.dot(dv)
        if radial.length < 1e-9:
            continue
        facing = face.normal_at(0.5, 0.5).dot(radial.normalized())
        if (facing > -0.999999) if inward else (facing < 0.999999):
            continue
        span = surface.LastUParameter() - surface.FirstUParameter()
        parallel = abs(abs(dv.Z) - 1) < 1e-6
        bb = face.bounding_box()
        # where the axis is at the middle of the face (the axis' own origin can be anywhere along it)
        t = ((bb.min.Z + bb.max.Z) / 2 - p.Z()) / dv.Z if abs(dv.Z) > 1e-3 else 0.0
        b = Bore(p.X() + t * dv.X, p.Y() + t * dv.Y, 2 * cyl.Radius(), bb.min.Z, bb.max.Z, parallel)
        if abs(span - 2 * math.pi) <= 1e-5:
            full.append(b)
        elif parallel:
            arcs.append((b, math.atan2(radial.Y, radial.X), span))     # middle of the arc and its width
    return full + _join_arcs(arcs)


def _all_round(arcs: list[tuple[float, float]]) -> bool:
    """Whether arcs (middle, width) cover the full circle together. Overlapping arcs count once."""
    spans = []
    for a, w in arcs:
        lo = (a - w / 2) % (2 * math.pi)
        spans += [(lo, lo + w), (lo - 2 * math.pi, lo - 2 * math.pi + w)]
    reach = 0.0
    for lo, hi in sorted(spans):
        if lo > reach + 1e-4:
            break
        reach = max(reach, hi)
    return reach >= 2 * math.pi - 1e-4


def _covered(arcs: list[tuple[float, float]]) -> float:
    """How much of the circle arcs (middle, width) cover together. Overlapping arcs count once."""
    spans = []
    for a, w in arcs:
        lo = (a - w / 2) % (2 * math.pi)
        spans += [(lo, min(lo + w, 2 * math.pi)), (0.0, lo + w - 2 * math.pi)]
    total = reach = 0.0
    for lo, hi in sorted(spans):
        total += max(0.0, hi - max(lo, reach))
        reach = max(reach, hi)
    return total


def _join_arcs(arcs: list[tuple[Bore, float, float]]) -> list[Bore]:
    """Arcs on one cylinder that together go all the way round, over the heights where they do."""
    groups: list[list[tuple[Bore, float, float]]] = []
    for b, mid_angle, span in arcs:
        for g in groups:
            o = g[0][0]
            if math.hypot(b.x - o.x, b.y - o.y) < 1e-4 and abs(b.diameter - o.diameter) < 1e-4:
                g.append((b, mid_angle, span))
                break
        else:
            groups.append([(b, mid_angle, span)])
    out = []
    for g in groups:
        zs = sorted({round(z, 6) for b, _, _ in g for z in (b.z0, b.z1)})
        run = None
        for z0, z1 in zip(zs, zs[1:]):
            mid = (z0 + z1) / 2
            closed = _all_round([(a, w) for b, a, w in g if b.z0 < mid < b.z1])
            if closed:
                run = (run[0], z1) if run else (z0, z1)
            if run and (not closed or z1 == zs[-1]):
                o = g[0][0]
                out.append(Bore(o.x, o.y, o.diameter, run[0], run[1], True))
                run = None
    return out


def bores(part: bd.Shape) -> list[Bore]:
    """Hole walls."""
    return _cylinders(part, inward=True)


@dataclass
class OpenBore(Bore):
    """A round wall that faces inwards and is no full circle, or no cylinder in the file but as good as one."""
    degrees: float = 360.0
    free: bool = False          # some of it is a free-form face

    @property
    def why(self) -> str:
        return f"只有 {self.degrees:.0f}°" if self.degrees < 359.5 else "文件里不是圆柱面，是自由曲面"


def turned(face: bd.Face, angle: Callable[[bd.Vector], float]) -> float:
    """How much of the circle round an axis the edges of a face go over; `angle` is that of a place, seen along the axis."""
    arcs = []
    for e in face.edges():
        a = [angle(e.position_at(k / RIM)) for k in range(RIM + 1)]
        for p, q in zip(a, a[1:]):
            step = math.remainder(q - p, 2 * math.pi)
            arcs.append((p + step / 2, abs(step)))
    return _covered(arcs)


def open_bores(part: bd.Shape, reach: float) -> list[OpenBore]:
    """Hole walls along local Z that `bores` leaves out: slotted ones, and those drawn as a free-form face. Only what covers
    at least HALF of the circle, with its axis no further than `reach` from local Z."""
    groups: list[list[tuple[Bore, float, float, bool]]] = []
    for face in part.faces():
        surface = BRepAdaptor_Surface(face.wrapped, True)
        kind = surface.GetType()
        if kind in (GeomAbs_Plane, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus):
            continue
        free, bb = kind != GeomAbs_Cylinder, face.bounding_box()
        near = reach + 2 * max(bb.size.X, bb.size.Y)
        if free and (max(bb.min.X, bb.min.Y) > near or min(bb.max.X, bb.max.Y) < -near):
            continue                    # recognising takes long; an arc this far from its axis for its size is a sliver
        cyl = gp_Cylinder() if free else surface.Cylinder()
        if free and not ShapeAnalysis_CanonicalRecognition(face.wrapped).IsCylinder(FREE_TOL, cyl):
            continue
        p, d = cyl.Axis().Location(), cyl.Axis().Direction()
        if abs(abs(d.Z()) - 1) > (1e-4 if free else 1e-6):          # what was recognised is not that exact
            continue
        t = ((bb.min.Z + bb.max.Z) / 2 - p.Z()) / d.Z()
        b = Bore(p.X() + t * d.X(), p.Y() + t * d.Y(), 2 * cyl.Radius(), bb.min.Z, bb.max.Z, True)
        at, n = face.position_at(0.5, 0.5), face.normal_at(0.5, 0.5)
        x, y = at.X - b.x, at.Y - b.y
        if b.offset > reach or b.z1 - b.z0 < 1e-6 or n.X * x + n.Y * y >= 0:
            continue
        width = turned(face, lambda q: math.atan2(q.Y - b.y, q.X - b.x)) if free else surface.LastUParameter() - surface.FirstUParameter()
        tol = 2 * FREE_TOL if free else 1e-4
        for g in groups:
            o = g[0][0]
            if math.hypot(b.x - o.x, b.y - o.y) < tol and abs(b.diameter - o.diameter) < tol:
                g.append((b, math.atan2(y, x), width, free))
                break
        else:
            groups.append([(b, math.atan2(y, x), width, free)])
    out = []
    for g in groups:
        zs, run, o = sorted({round(z, 6) for b, *_ in g for z in (b.z0, b.z1)}), None, g[0][0]
        for z0, z1 in zip(zs, zs[1:]):
            here = [(a, w, free) for b, a, w, free in g if b.z0 < (z0 + z1) / 2 < b.z1]
            whole = _all_round([(a, w) for a, w, free in here if not free])         # `bores` has that
            wide = _covered([(a, w) for a, w, _ in here])
            if whole or wide < HALF:
                run = None
            elif run:
                run.z1, run.degrees, run.free = z1, min(run.degrees, math.degrees(wide)), run.free or any(f for *_, f in here)
            else:
                run = OpenBore(o.x, o.y, o.diameter, z0, z1, True, math.degrees(wide), any(f for *_, f in here))
                out.append(run)
    return out


def shafts(part: bd.Shape) -> list[Bore]:
    """Outer cylindrical walls (pin and screw shanks, heads, washers)."""
    return _cylinders(part, inward=False)


@dataclass
class Cone:
    x: float
    y: float
    r_min: float
    r_max: float
    z0: float
    z1: float
    wide_up: bool = True       # the wide end is the upper one


def cones(part: bd.Shape) -> list[Cone]:
    """Conical faces with an axis parallel to local Z (chamfers / countersinks at hole entries)."""
    out = []
    for face in part.faces():
        surface = BRepAdaptor_Surface(face.wrapped, True)
        if surface.GetType() != GeomAbs_Cone:
            continue
        ax = surface.Cone().Axis()
        d = ax.Direction()
        if abs(abs(d.Z()) - 1) > 1e-6:
            continue
        p = ax.Location()
        bb = face.bounding_box()
        rs = [(math.hypot(v.X - p.X(), v.Y - p.Y()), v.Z) for v in face.vertices()] or [(0.0, bb.min.Z)]
        # sample the face boundary for radius range (vertices alone can be on one seam)
        for e in face.edges():
            for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                q = e.position_at(t)
                rs.append((math.hypot(q.X - p.X(), q.Y - p.Y()), q.Z))
        (r0, za), (r1, zb) = min(rs), max(rs)
        out.append(Cone(p.X(), p.Y(), r0, r1, bb.min.Z, bb.max.Z, zb > za))
    return out


def wall_tangents(part: bd.Shape, others: list[bd.Shape], near: float) -> set[float]:
    """Directions (radians, 0..pi, in the XY plane) along the side walls of a part that are within
    `near` of one of the others: along flat walls, and along the axis of round ones."""
    out, boxed = set(), [(o, body(o).box) for o in others]
    for face in part.faces():
        surface = BRepAdaptor_Surface(face.wrapped, True)
        kind = surface.GetType()
        if kind == GeomAbs_Plane:
            n = surface.Plane().Axis().Direction()
            along = (-n.Y(), n.X())
        elif kind in (GeomAbs_Cylinder, GeomAbs_Cone):
            n = (surface.Cylinder() if kind == GeomAbs_Cylinder else surface.Cone()).Axis().Direction()
            along = (n.X(), n.Y())
        else:
            continue
        if math.hypot(*along) <= 1e-3:
            continue
        a = round(math.atan2(along[1], along[0]) % math.pi, 7)
        if a in out:
            continue
        b = face.bounding_box()
        mine = tuple(b.min), tuple(b.max)
        if any(_overlap(mine, box, near + 1e-3) and face.distance_to(o) <= near for o, box in boxed):       # far boxes: no need to measure
            out.add(a)
    return out


def plain_stack(part: bd.Shape, shafts_: list[Bore]) -> bool:
    """True when no face of a part on the Z axis reaches further out than the full cylinder it touches,
    e.g. a pin with chamfers. Whatever such a face would hit, that cylinder hits as well."""
    tol = 0.01
    on = [b for b in shafts_ if b.parallel and b.offset <= tol]
    for face in part.faces():
        surface = BRepAdaptor_Surface(face.wrapped, True)
        if surface.GetType() == GeomAbs_Plane and abs(abs(surface.Plane().Axis().Direction().Z()) - 1) < 1e-6:
            continue            # an end face reaches no further than the side faces around it
        bb = face.bounding_box()
        reach = max([abs(bb.min.X), abs(bb.max.X), abs(bb.min.Y), abs(bb.max.Y)] +
                    [math.hypot(v.X, v.Y) for v in face.vertices()])
        if not any(b.diameter / 2 + tol >= reach and b.z0 <= bb.max.Z + tol and b.z1 >= bb.min.Z - tol for b in on):
            return False
    return True


def cut_solids(part: bd.Shape, ring: bd.Shape) -> bd.Compound:
    """`part` without `ring`, solid by solid: overlapping solids in one part make a boolean on the whole
    unreliable. The volume that went is compared with the common volume, so a boolean that quietly
    returns nothing is an error instead of a part that is not there any more."""
    out = []
    for solid in part.solids():
        left = [s for s in (solid - ring).solids()]
        gone, want = solid.volume - sum(s.volume for s in left), common_volume(solid, ring)[0]
        if abs(gone - want) > max(1e-3, 0.02 * want, 1e-6 * solid.volume):
            raise ValueError(f"unreliable boolean: {gone:.4f} mm3 removed, {want:.4f} expected")
        out += left
    return bd.Compound(out)


def bore_fill(part: bd.Shape, radius: float, z0: float, z1: float, x: float = 0.0, y: float = 0.0) -> tuple[float, float | None]:
    """How much material of the part is in a cylinder slightly smaller than the bore (0 = it is open), and
    at what height the largest piece of it is.

    Idea from verify_geometry._through_hole_match (probe the whole span so a thin
    membrane cannot hide inside dimensional tolerance).
    Modified: one probe per axial segment, fixed 0.005 mm inset, returns the volume.
    """
    probe = bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(max(radius - 0.005, 1e-3), max(z1 - z0 - 0.01, 1e-3))
    pieces = common_pieces(part, probe)
    if not pieces:
        return 0.0, None
    return sum(abs(s.volume) for s in pieces), inside_point(max(pieces, key=lambda s: abs(s.volume))).Z


def wall_missing(part: bd.Shape, radius: float, z0: float, z1: float, x: float = 0.0, y: float = 0.0,
                 window: float = 1.0) -> tuple[float, float]:
    """How much of a bore's wall has no material behind it (slots, cut-away sides, cross holes):
    the share (0..1) over the whole length, and the share over the worst `window` mm.

    A cylindrical face can span the full circle at one height and be cut away at the others, so the
    faces alone do not say whether there is a wall. This takes a thin ring just outside the bore and
    measures what is left of it once the part is cut out. It replaces the wall-area comparison in
    verify_geometry._hole_match.

    The worst window is an upper bound: what is missing is added up in GAP_BIN steps and the window
    takes one step more than it needs, so no position of the window can be worse than the answer.
    """
    return _ring_missing(part, radius + 0.005, radius + 0.025, z0, z1, x, y, window)


def shaft_missing(part: bd.Shape, radius: float, z0: float, z1: float, x: float = 0.0, y: float = 0.0,
                  window: float = 1.0) -> tuple[float, float]:
    """The same for a shaft: how much of its skin has been cut away (flats, grooves)."""
    return _ring_missing(part, radius - 0.025, radius - 0.005, z0, z1, x, y, window)


def _ring_missing(part: bd.Shape, r0: float, r1: float, z0: float, z1: float, x: float, y: float,
                  window: float) -> tuple[float, float]:
    ring = cylinder_z(r1, z0, z1, x, y) - cylinder_z(r0, z0 - 1, z1 + 1, x, y)
    full = ring.volume
    # booleans may disagree by a sliver, but never by more than 0.1 mm of wall however long the bore is
    slack = min(0.005 * full, 0.1 * full / (z1 - z0))
    left = ring
    for s in part.solids():
        left = _cut_checked(left, s, slack)
        if left is None:
            return 0.0, 0.0
    share = left.volume / full
    bins = max(1, math.ceil((z1 - z0) / GAP_BIN))
    gone = [0.0] * bins
    for g in left.solids():
        b = g.bounding_box()
        first, last = max(0, int((b.min.Z - z0) / GAP_BIN - 1e-6)), min(bins - 1, int((b.max.Z - z0) / GAP_BIN + 1e-6))
        if first == last:
            gone[first] += g.volume
            continue
        for k in range(first, last + 1):
            slab = bd.Pos(x, y, z0 + (k + 0.5) * GAP_BIN) * bd.Box(2 * r1 + 1, 2 * r1 + 1, GAP_BIN)
            gone[k] += sum(c.volume for c in _solids(g & slab))
    if abs(sum(gone) - left.volume) > 2 * slack:
        raise ValueError("inconsistent boolean results while measuring a hole wall")
    n = math.ceil(window / GAP_BIN) + 1
    worst = max(sum(gone[k:k + n]) for k in range(bins))
    return share, min(1.0, worst / (full * min(1.0, window / (z1 - z0))))


def _solids(shape) -> list[bd.Solid]:
    return [] if shape is None else list(shape.solids())


def _cut_checked(ring: bd.Shape, tool: bd.Solid, slack: float) -> bd.Shape | None:
    """ring - tool, or None when nothing is left. The cut is checked against the separately computed
    intersection: a failed boolean that comes back empty or wrong must not read as "wall complete"."""
    if not _boxes_overlap(ring.bounding_box(), tool.bounding_box()):
        return ring
    left = _solids(ring - tool)
    rest, common = sum(s.volume for s in left), sum(s.volume for s in _solids(ring & tool))
    if abs(ring.volume - rest - common) > slack:
        raise ValueError("inconsistent boolean results while measuring a hole wall")
    return bd.Compound(left) if left else None


def left_over(shape: bd.Shape, bodies: list[Body]) -> float:
    """mm³: how much of a simple shape lies in none of these."""
    left: bd.Shape | None = shape
    box = body(shape).box
    for s, at in (x for b in bodies for x in b.solids):
        if _overlap(at, box):
            left = _cut_checked(left, bd.Solid(s), VOLUME_EPS)
            if left is None:
                return 0.0
    return sum(abs(s.volume) for s in _solids(left))


def cut_below(shape: bd.Shape, z: float) -> bd.Compound:
    """What of a shape is above a height."""
    b = shape.bounding_box()
    if b.max.Z <= z:
        return bd.Compound(children=[])
    r = max(abs(v) for v in (b.min.X, b.max.X, b.min.Y, b.max.Y)) * 2 + 1
    return bd.Compound(common_pieces(shape, cylinder_z(r, z, b.max.Z + 1)))


def cylinder_z(r: float, z0: float, z1: float, x: float = 0.0, y: float = 0.0) -> bd.Solid:
    return bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)
