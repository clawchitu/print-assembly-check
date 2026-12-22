"""What of a part something else can be put on: its holes, its shafts and its flat faces. For snapping parts together.

    features(path)      -> what docs/features-format.md says (pac.features/1)

Nothing is guessed. A place that is like a hole but not all of one is listed with what is wrong with it, and what is not
listed is counted in `skipped`. A STEP file has no threads and no names of sizes in it: only the diameter that is drawn is
said. All places are in the part's own coordinates, as the file has them, and are not rounded.
"""
from __future__ import annotations

import itertools
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import build123d as bd
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepClass3d import BRepClass3d
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
from OCP.gp import gp_Cylinder, gp_Pln
from OCP.ShapeAnalysis import ShapeAnalysis_CanonicalRecognition

from . import geom
from .holes import POSITION_TOL, WALL_MISSING_MAX, WALL_SLICE, WALL_SLICE_MAX

P = tuple[float, float, float]           # a place or a direction; bd.Vector takes a hundred times as long to add
SCHEMA = "pac.features/1"
SAME_DIR = 1e-6         # two directions are one: as in geom._cylinders
SAME_LINE = 1e-4        # mm: two axes, two diameters, two planes are one: as in geom._join_arcs
HALF = math.pi - 1e-3   # an arc has to go half way round to be listed; less holds nothing and is most often a rounded edge
FREE_TOL = 1e-3         # mm: a free-form face this close to a cylinder or a plane is listed as one, with a doubt
FULL = 1e-4             # share of a wall that may be missing in the sum of the areas before it is measured
ATTACHED_MAX = 5e-4     # share of a shaft that may be inside other material: a hair more than the kernel is off
NEXT_TO = 1.1           # a shaft is looked at up to this many times its radius for what is around it
ALONG = 64              # places on an edge that are looked at where its shape has no formula

DOUBTS = {
    "part_round": "只有 {0:.0f}°，不是一整圈：可能是长圆孔的一头、开口的槽，或外形上的圆角",
    "wall_missing": "壁不完整，缺 {0:.0%}：开了槽、被切掉一边，或一头是斜的",
    "wall_slice": "壁不完整，最差的 1 mm 缺 {0:.0%}",
    "attached": "外面连着别的料，占 {0:.1%}：直着套不上去",
    "beside_another": "文件里还有别的实体挨着或套着它",
    "closed": "两头都被挡住，直着放不进去",
    "filled": "孔里有料：被封住、有薄膜，或里面画了别的实体",
    "not_measured": "壁完不完整量不出来：{0}",
    "free_form": "这个面在文件里是自由曲面，量着像{0}，差 {1:.4f} mm 以内",
}
SKIPPED = {
    "small_arc": "不到半圈的圆弧面（多半是圆角）",
    "cone": "锥面（倒角、沉头；连着孔或轴的写在它的 chamfer 里）",
    "ball_or_ring": "球面和圆环面（多半是圆角）",
    "free_form": "认不出形状的曲面",
}


@dataclass
class _Wall:
    """A face on a cylinder, or all those on one cylinder that touch, one after the other or beside each other."""
    point: P            # of the axis
    dir: P
    r: float
    inward: bool
    lo: float                   # along the axis from `point`
    hi: float
    area: float
    arcs: list[tuple[P, float]]         # from the axis to the middle, and the width
    faces: list[int]
    doubts: list[dict] = field(default_factory=list)
    ends: dict[int, dict] = field(default_factory=dict)         # -1 at `lo`, 1 at `hi`

    def at(self, t: float) -> P:
        return _go(self.point, self.dir, t)

    def height(self, p: P) -> float:
        return _dot(_sub(p, self.point), self.dir)

    def radius(self, p: P) -> float:
        return math.hypot(*_across(_sub(p, self.point), self.dir))


def features(path: Path | str) -> dict:
    """The holes, shafts and flat faces of a STEP file. ValueError: the file cannot be used, with the reason."""
    path = Path(path)
    sha = geom.digest(path)
    return {"schema": SCHEMA, "sha256": sha, "units": "mm", **find(geom.load_step(path))}


def find(shape: bd.Shape) -> dict:
    return _Part(shape).out()


class _Part:
    def __init__(self, shape: bd.Shape):
        self.shape = shape
        self.faces = list(shape.faces())
        self.boxes = [f.bounding_box() for f in self.faces]
        self.kinds = [BRepAdaptor_Surface(f.wrapped, True) for f in self.faces]
        self.beside: dict[bd.Edge, list[int]] = {}         # an edge -> the faces that meet there
        for i, f in enumerate(self.faces):
            for e in f.edges():
                self.beside.setdefault(e, []).append(i)
        self.places: dict[bd.Edge, list[P]] = {}
        self.body = geom.body(shape)
        self.box = shape.bounding_box()
        self.solid_of = {f: k for k, solid in enumerate(shape.solids()) for f in solid.faces()}
        self.several = len(self.body.solids) > 1
        # the skin of a hollow inside a solid is a shell of its own: nothing gets in there
        self.hollow = {f for solid in shape.solids() if len(solid.shells()) > 1
                       for f in set(solid.faces()) - set(bd.Shell(BRepClass3d.OuterShell_s(solid.wrapped)).faces())}
        self.skipped: Counter = Counter()
        self.walls: list[_Wall] = []
        self.planes: list[dict] = []
        for i, (face, s) in enumerate(zip(self.faces, self.kinds)):
            kind = s.GetType()
            if kind == GeomAbs_Cylinder:
                self._wall(i, s.Cylinder(), (s.FirstVParameter(), s.LastVParameter()), s.LastUParameter() - s.FirstUParameter())
            elif kind == GeomAbs_Plane:
                self._plane(i, s.Plane())
            elif kind == GeomAbs_Cone:
                self.skipped["cone"] += 1
            elif kind in (GeomAbs_Sphere, GeomAbs_Torus):
                self.skipped["ball_or_ring"] += 1
            else:
                self._free_form(i, face)

        self.walls = _joined(self.walls)

    def _along(self, e: bd.Edge) -> list[P]:
        if e not in self.places:
            n = 1 if e.geom_type == bd.GeomType.LINE else ALONG
            self.places[e] = [tuple(e.position_at(k / n)) for k in range(n + 1)]
        return self.places[e]

    # reading the faces

    def _wall(self, i: int, c: gp_Cylinder, v: tuple[float, float] | None, span: float | None, doubts: list[dict] = ()) -> None:
        face, ax = self.faces[i], c.Axis()
        point, d = _vec(ax.Location()), _vec(ax.Direction())
        if v is None or any(e.geom_type not in (bd.GeomType.LINE, bd.GeomType.CIRCLE) for e in face.edges()):
            v = self._extent(face, point, d)        # the kernel's own bounds are too wide where an edge is a free curve
        if span is None:            # of a free-form face: what its area needs
            span = min(2 * math.pi, face.area / max(c.Radius() * (v[1] - v[0]), 1e-12))
        out = _across(_sub(face.position_at(0.5, 0.5), point), d)
        inward = _dot(face.normal_at(0.5, 0.5), out) < 0
        self.walls.append(_Wall(point, d, c.Radius(), inward, *v, face.area, [(out, span)], [i], list(doubts)))

    def _extent(self, face: bd.Face, point: P, d: P) -> tuple[float, float]:
        out = []
        for sign in (-1, 1):
            best = -math.inf
            for e in face.edges():
                heights = [_dot(_sub(p, point), d) * sign for p in self._along(e)]
                k, n = max(range(len(heights)), key=heights.__getitem__), len(heights) - 1
                best = max(best, heights[k])
                if n > 1:                       # between the places that were looked at
                    lo, hi = max(k - 1, 0) / n, min(k + 1, n) / n
                    for _ in range(40):
                        a, b = lo + (hi - lo) / 3, hi - (hi - lo) / 3
                        x, y = (_dot(_sub(e.position_at(u), point), d) * sign for u in (a, b))
                        lo, hi, best = (a, hi, max(best, y)) if x < y else (lo, b, max(best, x))
            out.append(best * sign)
        return out[0], out[1]

    def _plane(self, i: int, p: gp_Pln, doubts: list[dict] = ()) -> None:
        face = self.faces[i]
        n = face.normal_at(face.center())
        axis = _vec(p.Axis().Direction())
        n = axis if _dot(axis, n) > 0 else _go((0.0, 0.0, 0.0), axis, -1)          # as exact as the file has it
        self.planes.append({"kind": "plane", "point": tuple(face.center()), "normal": n, "area": face.area, "faces": [i], "doubts": list(doubts)})

    def _free_form(self, i: int, face: bd.Face) -> None:
        for what, shape, name in (("IsCylinder", gp_Cylinder(), "圆柱面"), ("IsPlane", gp_Pln(), "平面")):
            r = ShapeAnalysis_CanonicalRecognition(face.wrapped)
            if getattr(r, what)(FREE_TOL, shape):
                doubt = [_doubt("free_form", name, max(r.GetGap(), 1e-4))]
                if what == "IsPlane":
                    self._plane(i, shape, doubt)
                else:
                    self._wall(i, shape, None, None, doubt)
                return
        self.skipped["free_form"] += 1

    # what is at the end of a wall

    def _end(self, w: _Wall, t: float, side: int) -> dict:
        """How a wall ends at height `t`, looking on along side * axis."""
        end = {"kind": "unclear", "at": w.at(t), "mouth": w.at(t), "chamfer": None}
        kinds = set()
        for i, n in self._after(w, set(w.faces), t, side):
            cone = self._round_after(w, i, t, side)
            if cone is None:
                kinds.add(self._facing(w, i, n, t))
                continue
            far, r = cone
            if (r > w.r) == w.inward:           # wider for a hole, thinner for a shaft: a chamfer, a rounded mouth, a tip
                kinds.add("open")
                if end["chamfer"] is None or 2 * r != end["chamfer"]["diameter"]:
                    end["chamfer"] = {"diameter": 2 * r, "depth": abs(far - t)}
                    end["mouth"] = w.at(far)
            elif not w.inward:
                kinds.add("shoulder")
            elif r <= FREE_TOL:
                kinds.add("bottom")
            else:
                more = {self._facing(w, j, m, far) for j, m in self._after(w, {i}, far, side)}
                kinds.add("bottom" if more == {"bottom"} else "narrows")
        kinds.discard("unclear")
        if len(kinds) == 1:
            end["kind"] = kinds.pop()
        if end["kind"] == "open" and self.several:
            end["kind"] = self._other_solid(w, end["mouth"], side)
        return end

    def _other_solid(self, w: _Wall, at: P, side: int) -> str:
        """Another solid that closes an open end shares no edge with it: is there any material right behind it?"""
        r0, r1 = self._round(w)
        full = math.pi * (r1 ** 2 - r0 ** 2) * 0.02
        try:
            there = self._material(self.body, at, _go((0.0, 0.0, 0.0), w.dir, side), r0, r1, 0.005, 0.025)
        except ValueError:
            return "unclear"
        if there < 1e-3 * full:
            return "open"
        return "shoulder" if not w.inward else "bottom" if there > 0.99 * full else "narrows"

    def _after(self, w: _Wall, faces: set[int], t: float, side: int) -> list[tuple[int, float]]:
        """The faces that these ones meet at height `t`, and how much each faces the way we look (-1..1) there."""
        out = {}
        tol = min(POSITION_TOL, (w.hi - w.lo) / 4)      # of a very thin disc one end must not count as the other
        for i in faces:
            for e in self.faces[i].edges():
                if e.geom_type == bd.GeomType.LINE and 1 - abs(_dot(e.tangent_at(0), w.dir)) < 1e-6:
                    continue                    # it goes along the wall
                here = [p for p in self._along(e) if abs(w.height(p) - t) <= tol]
                for j in self.beside[e] if here else ():
                    if j not in faces and j not in w.faces:
                        out[j] = _dot(self.faces[j].normal_at(here[0]), w.dir) * side
        return sorted(out.items())

    def _facing(self, w: _Wall, i: int, n: float, t: float) -> str:
        if abs(n) < 0.01:                       # a side wall, or a rounded edge that goes on smoothly
            if self.kinds[i].GetType() == GeomAbs_Plane:
                return "unclear"
            radii = [w.radius(p) for e in self.faces[i].edges() for p in self._along(e)]
            wider, thinner = max(radii) > w.r + SAME_LINE, min(radii) < w.r - SAME_LINE
            return "open" if (wider and not thinner if w.inward else thinner and not wider) else "unclear"
        if n > 0:
            return "open"
        if not w.inward:
            return "shoulder"
        return "bottom" if self.faces[i].distance_to(w.at(t)) <= POSITION_TOL else "narrows"

    def _round_after(self, w: _Wall, i: int, t: float, side: int) -> tuple[float, float] | None:
        """(height, radius) at the other end of a cone or a rounded edge that goes round the axis of the wall and begins at `t`."""
        s = self.kinds[i]
        of = {GeomAbs_Cone: s.Cone, GeomAbs_Torus: s.Torus, GeomAbs_Sphere: s.Sphere}.get(s.GetType())
        if of is None:
            return None
        axis = of().Position().Axis()
        if w.radius(_vec(axis.Location())) > POSITION_TOL or s.GetType() != GeomAbs_Sphere and 1 - abs(_dot(_vec(axis.Direction()), w.dir)) > SAME_DIR:
            return None
        spots = [(w.height(p) * side, w.radius(p)) for e in self.faces[i].edges() for p in self._along(e)]
        far, r = max(spots)
        if not w.inward and (widest := max(x for _, x in spots)) > w.r + SAME_LINE:
            r = widest                  # a ball on the end of a neck
        return (far * side, r) if far > t * side + 1e-6 else None

    # is it all there

    def _doubts(self, w: _Wall) -> list[dict]:
        out = list(w.doubts)
        angle = _covered(w)
        if angle < 2 * math.pi - 1e-3:
            return out + [_doubt("part_round", math.degrees(angle))]
        length = w.hi - w.lo
        frame = bd.Plane(origin=w.at(w.lo), z_dir=w.dir)
        local = None
        gone = 1 - w.area / (2 * math.pi * w.r * length)
        if abs(gone) > FULL:                # more than all of it: solids that lie in each other
            local = frame.to_local_coords(self.shape)
            try:
                share, worst = (geom.wall_missing if w.inward else geom.shaft_missing)(local, w.r, 0.0, length, window=WALL_SLICE)
            except Exception as exc:  # noqa: BLE001 - the kernel gave up on it: said, not guessed
                return out + [_doubt("not_measured", str(exc) or type(exc).__name__)]
            if share > WALL_MISSING_MAX:
                out.append(_doubt("wall_missing", share))
            elif worst > WALL_SLICE_MAX:
                out.append(_doubt("wall_slice", worst))
            if not w.inward and gone - share > ATTACHED_MAX:       # the skin is not cut away there, it is inside something
                out.append(_doubt("attached", gone - share))
        if self.several and not w.inward and self._beside_another(w):
            out.append(_doubt("beside_another"))
        if w.inward and self._something_in(w):
            try:
                if geom.bore_fill(local or frame.to_local_coords(self.shape), w.r, 0.0, length)[0]:
                    out.append(_doubt("filled"))
            except Exception as exc:  # noqa: BLE001
                out.append(_doubt("not_measured", str(exc) or type(exc).__name__))
        return out

    def _something_in(self, w: _Wall) -> bool:
        """Whether the box of any other face reaches into the hole. If none does, nothing can be in it: its own wall faces
        inwards, so the material would have to have another skin in there."""
        return self._near(w.at(w.lo), w.at(w.hi), w.r - 0.005, set(w.faces))

    def _near(self, a: P, b: P, r: float, but: set[int] = frozenset()) -> bool:
        """Whether the box of any face reaches into the box of the cylinder from a to b."""
        lo, hi = _tube_box(a, b, r)
        return any(all(x < q and y > p for x, y, p, q in zip(box.min, box.max, lo, hi)) for i, box in enumerate(self.boxes) if i not in but)

    def _way(self, w: _Wall, side: int) -> int | None:
        """What is on this side of a wall along its axis: 3 nothing up to the outside of the part, 2 something, but as much
        room before it as the wall is long, 1 less room than that, 0 it is closed right there. None: nobody knows. For a hole
        that is what is ahead of it, for a shaft what is around it: a relief under the head of a screw is thinner than the
        shank, and the head is still there."""
        end, shut = w.ends[side], ("bottom", "narrows", "shoulder")
        if end["kind"] in shut:
            return 0
        a, d = end["at"], _go((0.0, 0.0, 0.0), w.dir, side)
        far = max(_dot(_sub(corner, a), d) for corner in itertools.product(*zip(self.box.min, self.box.max))) + 1
        r0, r1 = self._round(w)

        def clear(z: float) -> bool:
            return z <= 0.01 or not self._near(a, _go(a, d, z), r1) or self._material(self.body, a, d, r0, r1, 0.005, z) <= geom.VOLUME_EPS * min(1.0, w.r) ** 3
        try:
            if not clear(min(far, w.hi - w.lo)):
                return 1
            if w.inward and w.ends[-side]["kind"] in shut:      # more than that is all there is to know
                return 2
            return 3 if clear(far) else 2
        except ValueError:
            return None

    def _beside_another(self, w: _Wall) -> bool:
        """Whether the box of a shaft reaches into the box of a solid it does not belong to. What is round a shaft always
        does that, however wide the gap; what only stands beside it may do it too, and then nobody says it is certain.
        Face by face: a shaft can go on in another solid, and each can be inside the other one."""
        for i in w.faces:
            ts = [w.height(p) for e in self.faces[i].edges() for p in self._along(e)]
            lo, hi = _tube_box(w.at(min(ts)), w.at(max(ts)), w.r)
            if any(k != self.solid_of[self.faces[i]] and all(x < q and y > p for x, y, p, q in zip(*box, lo, hi)) for k, (_, box) in enumerate(self.body.solids)):
                return True
        return False

    def _round(self, w: _Wall) -> tuple[float, float]:
        """The tube that is looked at ahead of a wall: a rod that just fits the hole, or a ring just round the shaft."""
        off = min(0.005, 0.02 * w.r)
        return (0.0, w.r - off) if w.inward else (w.r + off, w.r * NEXT_TO)

    def _material(self, what: geom.Body, at: P, d: P, r0: float, r1: float, z0: float, z1: float) -> float:
        """How much of it is in a tube (or a rod: r0 = 0) round the line from `at` along `d`, mm3."""
        tube = geom.cylinder_z(r1, z0, z1)
        if r0:
            tube = tube - geom.cylinder_z(r0, z0 - 1, z1 + 1)
        return sum(abs(s.volume) for s in geom.common_pieces(what, bd.Plane(origin=at, z_dir=d) * tube, keep_small=True))

    # put together

    def out(self) -> dict:
        listed, lines, heads = [], [], []
        walls = [w for w in self.walls if _covered(w) >= HALF]
        self.skipped["small_arc"] += sum(len(w.faces) for w in self.walls if _covered(w) < HALF)
        for w in walls:
            w.ends = {-1: self._end(w, w.lo, -1), 1: self._end(w, w.hi, 1)}
        for w in walls:
            way = {side: self._way(w, side) for side in (-1, 1)}
            start = 1 if max(w.dir, key=abs) > 0 else -1            # down, so that it is always the same one
            sure = [0.5 if way[side] is None else way[side] for side in (-1, 1)]
            if sure[0] != sure[1]:      # a hole starts where something can come in, a shaft at the other end
                start = (-1 if sure[0] > sure[1] else 1) * (1 if w.inward else -1)
            either = way[-1] == way[1] or None in way.values()
            d = _go((0.0, 0.0, 0.0), w.dir, -start)
            for n, (o, _) in enumerate(lines):
                if 1 - abs(_dot(o.dir, w.dir)) <= SAME_DIR ** 2 and o.radius(w.at((w.lo + w.hi) / 2)) <= SAME_LINE:
                    break
            else:
                n = len(lines)
                lines.append((w, []))
            doubts = self._doubts(w)
            # what goes over a shaft has to come from outside along it. A hole that opens into a room is another matter: it can
            # be the inside of a fork, and the pin comes in through the other arm or is put in before
            need = 2 if w.inward else 3
            if None not in way.values() and max(way.values()) < need or self.faces[w.faces[0]] in self.hollow:
                doubts.append(_doubt("closed"))
            f = {"id": "", "kind": "hole" if w.inward else "shaft", "certain": not doubts, "doubts": doubts, "line": f"a{n + 1}",
                 "axis": {"point": _xyz(w.ends[start]["at"]), "dir": _xyz(d)}, "either_way": either,
                 "drawn_diameter": 2 * w.r, "nominal_diameter": None, "length": w.hi - w.lo, "round_deg": min(360.0, round(math.degrees(_covered(w)), 3)),
                 "ends": [e | {"at": _xyz(e["at"]), "mouth": _xyz(e["mouth"])} for e in (w.ends[start], w.ends[-start])], "faces": sorted(w.faces)}
            listed.append(f)
            lines[n][1].append(f)
        for letter, kind in (("h", "hole"), ("s", "shaft")):
            for n, f in enumerate((f for f in listed if f["kind"] == kind), 1):
                f["id"] = f"{letter}{n}"
        planes = [{"id": f"p{n}", "kind": "plane", "certain": not p["doubts"], "doubts": p["doubts"], "point": _xyz(p["point"]),
                   "normal": _xyz(p["normal"]), "area": p["area"], "faces": p["faces"]}
                  for n, p in enumerate(sorted(self.planes, key=lambda p: -round(p["area"], 6)), 1)]
        for n, (w, on) in enumerate(lines, 1):
            heads.append({"id": f"a{n}", "point": on[0]["axis"]["point"], "dir": on[0]["axis"]["dir"], "features": [f["id"] for f in on],
                          "turned_part": self._turned(w)})
        return {"solids": len(self.shape.solids()), "faces": len(self.faces), "box": {"min": _xyz(self.box.min), "max": _xyz(self.box.max)},
                "features": sorted((f for f in listed), key=lambda f: (f["kind"], int(f["id"][1:]))) + planes, "lines": heads,
                "skipped": [{"code": k, "text": SKIPPED[k], "count": self.skipped[k]} for k in SKIPPED if self.skipped[k]]}

    def _turned(self, w: _Wall) -> bool:
        """The whole part looks the same however far it is turned about this axis."""
        for s in self.kinds:
            kind = s.GetType()
            if kind == GeomAbs_Plane:
                if 1 - abs(_dot(_vec(s.Plane().Axis().Direction()), w.dir)) > SAME_DIR ** 2:
                    return False
                continue
            if kind == GeomAbs_Sphere:
                if w.radius(_vec(s.Sphere().Location())) > SAME_LINE:
                    return False
                continue
            of = {GeomAbs_Cylinder: s.Cylinder, GeomAbs_Cone: s.Cone, GeomAbs_Torus: s.Torus}.get(kind)
            if of is None:
                return False
            ax = of().Axis()
            if 1 - abs(_dot(_vec(ax.Direction()), w.dir)) > SAME_DIR ** 2 or w.radius(_vec(ax.Location())) > SAME_LINE:
                return False
        # the faces lie right; their edges have to go round the axis too (a square end, half a pin)
        return all(e.geom_type == bd.GeomType.CIRCLE and w.radius(tuple(e.arc_center)) <= SAME_LINE and e.is_closed or self._seam(e) for e in self.beside)

    def _seam(self, e: bd.Edge) -> bool:
        return len(self.beside[e]) == 1


def _joined(walls: list[_Wall]) -> list[_Wall]:
    """Faces on one cylinder that touch each other along the axis are one wall."""
    groups: list[list[_Wall]] = []
    for w in walls:
        for g in groups:
            o = g[0]
            if (w.inward == o.inward and 2 * abs(w.r - o.r) <= SAME_LINE and 1 - abs(_dot(w.dir, o.dir)) <= SAME_DIR ** 2
                    and o.radius(w.at((w.lo + w.hi) / 2)) <= SAME_LINE):
                g.append(w)
                break
        else:
            groups.append([w])
    out = []
    for g in groups:
        o = g[0]
        run = None
        for lo, hi, w in sorted(((*sorted(map(o.height, (w.at(w.lo), w.at(w.hi)))), w) for w in g), key=lambda x: x[:2]):
            if run and lo <= run.hi + SAME_LINE:
                run.hi, run.area = max(run.hi, hi), run.area + w.area
                run.arcs, run.faces, run.doubts = run.arcs + w.arcs, run.faces + w.faces, run.doubts + w.doubts
            else:
                run = _Wall(o.point, o.dir, o.r, o.inward, lo, hi, w.area, list(w.arcs), list(w.faces), list(w.doubts))
                out.append(run)
    return sorted(out, key=lambda w: min(w.faces))


def _tube_box(a: P, b: P, r: float) -> tuple[list[float], list[float]]:
    """The box of the cylinder from a to b, less 0.005 mm at the ends (or a tenth of it): what only touches it there is not in it."""
    length = math.dist(a, b) or 1.0
    d = _go((0.0, 0.0, 0.0), _sub(b, a), 1 / length)
    inset = min(0.005, 0.1 * length)
    half = [r * math.sqrt(max(0.0, 1 - c * c)) for c in d]
    return ([min(p, q) + inset * abs(c) - h for p, q, c, h in zip(a, b, d, half)],
            [max(p, q) - inset * abs(c) + h for p, q, c, h in zip(a, b, d, half)])


def _covered(w: _Wall) -> float:
    """How much of the full circle its faces cover together, seen along the axis."""
    x = w.arcs[0][0]
    y = (w.dir[1] * x[2] - w.dir[2] * x[1], w.dir[2] * x[0] - w.dir[0] * x[2], w.dir[0] * x[1] - w.dir[1] * x[0])
    spans = []
    for m, width in w.arcs:
        lo = (math.atan2(_dot(m, y), _dot(m, x)) - width / 2) % (2 * math.pi)
        spans += [(lo, min(lo + width, 2 * math.pi)), (0.0, lo + width - 2 * math.pi)]
    total = reach = 0.0
    for lo, hi in sorted(spans):
        total += max(0.0, hi - max(lo, reach))
        reach = max(reach, hi)
    return total


def _dot(a, b) -> float:
    x, y, z = a
    p, q, r = b
    return x * p + y * q + z * r


def _sub(a, b) -> P:
    x, y, z = a
    p, q, r = b
    return x - p, y - q, z - r


def _go(p: P, d: P, t: float) -> P:
    return p[0] + d[0] * t, p[1] + d[1] * t, p[2] + d[2] * t


def _across(v: P, d: P) -> P:
    return _go(v, d, -_dot(v, d))


def _vec(p) -> P:
    return p.X(), p.Y(), p.Z()


def _xyz(v) -> list[float]:
    return [c + 0.0 for c in v]         # no -0.0


def _doubt(code: str, *values) -> dict:
    return {"code": code, "text": DOUBTS[code].format(*values)}
