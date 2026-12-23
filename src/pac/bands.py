"""A cone or cylinder that goes all the way round, as triangles, where the kernel draws none: at some countersinks it gives up.

The kernel has drawn the faces beside it, so its two rims are there already, point by point. Between two circles about one axis nothing is
left open: the surface is ruled, and a triangle with its corners on both rims is off by no more than the bulge of the arc it spans. Whatever is
not just that (a notch in the rim, a tip, half a turn) is not drawn here either.
"""
from __future__ import annotations

import math

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
from OCP.TopLoc import TopLoc_Location

SAME = 1e-4             # mm: how far a point of a rim may be from where the surface has it


def _drawn(edge, face) -> np.ndarray | None:
    """The points along an edge as the face beside it was drawn with."""
    loc = TopLoc_Location()
    t = BRep_Tool.Triangulation_s(face, loc)
    line = BRep_Tool.PolygonOnTriangulation_s(edge, t, loc) if t is not None else None
    if line is None:
        return None
    move = loc.Transformation()
    at = [t.Node(line.Node(i)).Transformed(move) for i in range(1, line.NbNodes() + 1)]
    return np.array([(p.X(), p.Y(), p.Z()) for p in at])


def _rim(points: np.ndarray) -> np.ndarray | None:
    """(angle, radius, height) once round, by angle."""
    p = points[np.argsort(points[:, 0])]
    gap = np.diff(p[:, 0], append=p[0, 0] + 2 * math.pi) * p[:, 1]
    p = p[gap > SAME]                                       # the ends of an arc are there twice
    return p if len(p) > 2 else None


def draw(face, beside, tol: float) -> tuple[np.ndarray | None, bool]:
    """(the triangles, counter-clockwise seen from outside, no further than `tol` (and SAME) from the face; whether finer rims would help when there are none).
    `beside(edge)`: the other faces at an edge."""
    s = BRepAdaptor_Surface(face.wrapped, True)
    kind = s.GetType()
    if kind not in (GeomAbs_Cone, GeomAbs_Cylinder) or abs(s.LastUParameter() - s.FirstUParameter() - 2 * math.pi) > 1e-6 or len(face.wires()) != 1:
        return None, False
    it = s.Cone() if kind == GeomAbs_Cone else s.Cylinder()
    frame, slope = it.Position(), math.tan(it.SemiAngle()) if kind == GeomAbs_Cone else 0.0
    r0 = it.RefRadius() if kind == GeomAbs_Cone else it.Radius()
    middle, x, y, z = (np.array([v.X(), v.Y(), v.Z()]) for v in (frame.Location(), frame.XDirection(), frame.YDirection(), frame.Direction()))
    rims: list[tuple[float, float, list[np.ndarray]]] = []         # height, how long its edges are, their points
    edges = [e for w in face.wires() for e in w.edges()]
    for e in edges:
        if BRep_Tool.Degenerated_s(e.wrapped):
            return None, False
        if BRep_Tool.IsClosed_s(e.wrapped, face.wrapped):       # the seam: has no other side
            continue
        p = next((p for f in beside(e) if (p := _drawn(e.wrapped, f)) is not None), None)
        if p is None:
            return None, False
        d = p - middle
        h = d @ z
        q = np.stack([np.arctan2(d @ y, d @ x) % (2 * math.pi), np.hypot(d @ x, d @ y), h], axis=1)
        if np.ptp(h) > SAME or np.abs(q[:, 1] - np.abs(r0 + h * slope)).max() > SAME:
            return None, False
        k = next((k for k, r in enumerate(rims) if abs(r[0] - h[0]) <= SAME), None)
        if k is None:
            rims.append((float(h[0]), e.length, [q]))
        else:
            rims[k] = (rims[k][0], rims[k][1] + e.length, [*rims[k][2], q])
    if len(rims) != 2 or any((r0 + h * slope) * (r0 + rims[0][0] * slope) <= 0 or abs(long - 2 * math.pi * abs(r0 + h * slope)) > SAME for h, long, _ in rims):
        return None, False                                  # not twice once round, or on both sides of the tip
    a, b = (_rim(np.concatenate(p)) for _, _, p in rims)
    if a is None or b is None:
        return None, False
    # go round both at once, always on with the one that is behind
    b = np.roll(b, -int(np.argmin(np.abs((b[:, 0] - a[0, 0] + math.pi) % (2 * math.pi) - math.pi))), axis=0)
    a, b = (np.concatenate([r, r[:1]]) for r in (a, b))
    a[-1, 0] += 2 * math.pi
    b[:, 0] = a[0, 0] + ((b[0, 0] - a[0, 0] + math.pi) % (2 * math.pi) - math.pi) + np.append((b[:-1, 0] - b[0, 0]) % (2 * math.pi), 2 * math.pi)
    i, j, out = 0, 0, []
    while i < len(a) - 1 or j < len(b) - 1:
        if j == len(b) - 1 or i < len(a) - 1 and a[i + 1, 0] <= b[j + 1, 0]:
            out.append((a[i], a[i + 1], b[j]))
            i += 1
        else:
            out.append((a[i], b[j + 1], b[j]))
            j += 1
    t = np.array(out)
    wide = np.ptp(t[:, :, 0], axis=1).max()
    if wide >= math.pi or (t[:, :, 1].max() + SAME) * (1 - math.cos(wide / 2)) > tol:
        return None, True
    skin = middle + (t[:, :, 1] * np.cos(t[:, :, 0]))[..., None] * x + (t[:, :, 1] * np.sin(t[:, :, 0]))[..., None] * y + t[:, :, 2][..., None] * z
    n, out_of = np.cross(skin[0, 1] - skin[0, 0], skin[0, 2] - skin[0, 0]), face.normal_at(tuple(skin[0].mean(0)))
    return (skin if n @ np.array([*out_of]) > 0 else skin[:, ::-1]), False
