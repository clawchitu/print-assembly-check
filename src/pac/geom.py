"""Low-level geometry helpers on top of build123d / OpenCascade.

Parts of this file are adapted from OpenAI community-plugins
`plugins/physical-engineering/scripts/assembly_fit.py` and `verify_geometry.py`
(Apache-2.0, commit 7df7a41). See THIRD_PARTY_NOTICES.md. Changes are marked
"Modified:" next to each adapted function.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

import build123d as bd
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder

# Intersections smaller than this are treated as numerical noise, not contact.
VOLUME_EPS = 1e-4  # mm^3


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


def common_volume(a: bd.Shape, b: bd.Shape) -> tuple[float, bd.BoundBox | None]:
    """Volume of the common solid of a and b, and its bounding box.

    Adapted from assembly_fit.boolean_solids / measure_pair.
    Modified: returns the total volume and bounds only (no closest points), skips the
    boolean when bounding boxes are disjoint, and intersects solid by solid: a part
    whose own solids overlap each other (common in vendor models) makes a boolean on
    the whole compound "succeed" with an empty result. Overlapping solids are counted
    twice, so the volume is an upper bound; only zero / non-zero decides a check.
    """
    if not _boxes_overlap(a.bounding_box(), b.bounding_box()):
        return 0.0, None
    vol, box = 0.0, None
    sb = [(s, s.bounding_box()) for s in b.solids()]
    for x in a.solids():
        xb = x.bounding_box()
        for y, yb in sb:
            if not _boxes_overlap(xb, yb):
                continue
            op = BRepAlgoAPI_Common(x.wrapped, y.wrapped)
            if not op.IsDone() or op.Shape().IsNull():
                raise ValueError("incomplete boolean during collision test")
            common = bd.Compound.cast(op.Shape())
            v = sum(abs(s.volume) for s in common.solids())
            if v > VOLUME_EPS:
                vol += v
                cb = common.bounding_box()
                box = cb if box is None else box.add(cb)
    return vol, box


def _boxes_overlap(a: bd.BoundBox, b: bd.BoundBox, pad: float = 1e-6) -> bool:
    amin, amax, bmin, bmax = tuple(a.min), tuple(a.max), tuple(b.min), tuple(b.max)
    return all(amin[i] <= bmax[i] + pad and bmin[i] <= amax[i] + pad for i in range(3))


def boxes_overlap(a: bd.BoundBox, b: bd.BoundBox) -> bool:
    return _boxes_overlap(a, b)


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
        return math.hypot(self.x, self.y)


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
        b = Bore(p.X(), p.Y(), 2 * cyl.Radius(), bb.min.Z, bb.max.Z, parallel)
        if abs(span - 2 * math.pi) <= 1e-5:
            full.append(b)
        elif parallel:
            arcs.append((b, span))
    return full + _join_arcs(arcs)


def _join_arcs(arcs: list[tuple[Bore, float]]) -> list[Bore]:
    """Arcs on one cylinder that together go all the way round, over the heights where they do."""
    groups: list[list[tuple[Bore, float]]] = []
    for b, span in arcs:
        for g in groups:
            o = g[0][0]
            if math.hypot(b.x - o.x, b.y - o.y) < 1e-4 and abs(b.diameter - o.diameter) < 1e-4:
                g.append((b, span))
                break
        else:
            groups.append([(b, span)])
    out = []
    for g in groups:
        zs = sorted({round(z, 6) for b, _ in g for z in (b.z0, b.z1)})
        run = None
        for z0, z1 in zip(zs, zs[1:]):
            mid = (z0 + z1) / 2
            closed = sum(s for b, s in g if b.z0 < mid < b.z1) >= 2 * math.pi - 1e-4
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
        rs = [math.hypot(v.X - p.X(), v.Y - p.Y()) for v in face.vertices()] or [0.0]
        # sample the face boundary for radius range (vertices alone can be on one seam)
        for e in face.edges():
            for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                q = e.position_at(t)
                rs.append(math.hypot(q.X - p.X(), q.Y - p.Y()))
        out.append(Cone(p.X(), p.Y(), min(rs), max(rs), bb.min.Z, bb.max.Z))
    return out


def open_bore(part: bd.Shape, radius: float, z0: float, z1: float, x: float = 0.0, y: float = 0.0) -> bool:
    """True when a cylinder slightly smaller than the bore holds no material of the part.

    Idea from verify_geometry._through_hole_match (probe the whole span so a thin
    membrane cannot hide inside dimensional tolerance).
    Modified: one probe per axial segment, fixed 0.005 mm inset.
    """
    probe = bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(max(radius - 0.005, 1e-3), max(z1 - z0 - 0.01, 1e-3))
    vol, _ = common_volume(part, probe)
    return vol == 0.0


def cylinder_z(r: float, z0: float, z1: float, x: float = 0.0, y: float = 0.0) -> bd.Solid:
    return bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)
