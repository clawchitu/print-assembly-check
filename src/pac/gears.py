"""A pair of spur gears: how deep the teeth reach into each other, and how far a wheel can slide along its pin.

The tips are measured on the model. Both are judged as drawn, with the play of the bores added the worst way round.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import build123d as bd

from . import geom, motion
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, design_limit, measured
from .holes import DIAMETER_TOL, POSITION_TOL
from .names import called
from .package import RULE_DEFAULTS, Hole, Package, Step, gear_depth
from .rough import MODEL_SLACK
from .stackups import CLAMPS, GRIPS, grown, tied

TIP_ANGLE = 50.0        # degrees to each side of the line between the axes in which the tips are looked for
TIP_TOL = 0.05          # mm: how far the tips may be from what the description says
HEIGHTS = 5             # cuts across the wheels, spread over the height both have
RING = 0.02             # mm: half of how thick such a cut is
DEPTH_TOL = 0.005       # modules: the depth is told to this resolution, and 1.69 is less than 1.70
NEARER = 1.5            # how far off it may be where the flanks stop the axes from coming closer, worked out from the backlash
STUB = 0.8              # modules: how far shorter teeth than these have to reach into each other nobody can say from the usual ones
STUB_SLACK = 0.005      # modules: rounding of a model
BACKLASH = 0.05         # mm: teeth drawn with less room than this between them are said to have none
UNSAID = 1.0            # mm: a hole around a pin, wider and further off its axis than this, is not its seat
BESIDE = 1.0            # mm: a pin on the same line that ends further from the wheel than this has nothing to do with it


class Open(ValueError):
    """Why nothing can be said of the pair."""


@dataclass
class Wheel:
    part: str
    teeth: int
    shape: bd.Shape                 # in the frame of the pair: z along the axes
    x: float
    y: float
    play: float                     # mm it can move to the side on its pin; 0 when it is not said to turn on one
    hole: Hole | None
    held: bool                      # its pin cannot slide or wander (or none is said to be there)
    doubt: str = ""                 # why the pin may be loose, and `may` how far it could then move to the side
    may: float = 0.0
    tip: float = 0.0
    root: float = 0.0
    thick: float = 0.0
    face: float = 0.0               # mm along the axis in which both wheels have teeth
    axle: Step | None = None        # the action that puts in the pin it is on
    seats: tuple[str, ...] = ()     # the parts that pin goes through, but for the wheel and what is tied to it
    carries: bool = False           # the pin goes along with the wheel
    beside: tuple[str, ...] = ()    # the actions whose pins and screws were looked at because they are at its axis


def at_action(pkg: Package, gear: dict) -> Step:
    """The action after which both wheels are on their axes: there the pair is looked at."""
    return pkg.first_with([gear[k]["part"] for k in "ab"], [gear[k]["axis_hole"] for k in "ab" if "axis_hole" in gear[k]])


def check_gear(sess, gear: dict, step: Step) -> list[Item]:
    pkg, made = sess.pkg, {}
    there = pkg.installed_at_end()          # what stops a wheel often comes after it, a lid say
    holes = [gear[k]["axis_hole"] for k in "ab" if "axis_hole" in gear[k]]
    pins = [s for s in pkg.steps if s.action == "insert" and set(s.raw["through"]) & set(holes)]
    pair = list(dict.fromkeys(gear[k]["part"] for k in "ab"))
    basis = ["gears", "limits", *(f"steps.{s.id}" for s in pkg.steps if s.action in ("state", "place", "join") and s.id != step.id), *(f"holes.{h}" for h in holes), *(f"steps.{s.id}" for s in pkg.steps if s.action == "insert" and s.id != step.id), *(f"holes.{h}" for h in dict.fromkeys(h for s in pkg.steps if s.action == "insert" for h in s.raw["through"]) if h not in holes), *(f"standard_parts.{pkg.parts[s.part].spec}.diameter" for s in pins)]

    def wheels() -> tuple[Wheel, Wheel, bd.Plane]:
        if "v" not in made:
            made["v"] = _wheels(pkg, gear, pins)
        return made["v"]

    def said(fn):
        def run(iid, title, deps):
            if bad := _bad_parts(pkg, [d for d in deps if d in pkg.parts]):
                return unchecked(iid, step.id, title, "；".join(bad), deps)
            try:
                return fn(sess, gear, step, wheels(), there, iid, title, deps)
            except Open as why:
                return unchecked(iid, step.id, title, str(why), deps)
        return run
    out = []
    for key, title, deps, fn in (("mesh", "齿轮咬得够不够深", [*dict.fromkeys([*pair, *there]), *basis], _mesh_item), ("float", "齿轮沿轴能窜多少", [*there, *basis], _float_item)):
        iid = f"gear.{gear['id']}.{key}"
        out.append(guarded(iid, step.id, title, deps, lambda: said(fn)(iid, title, deps)))
    return out


def axis_line(pkg: Package, w: dict) -> tuple[bd.Vector, bd.Vector]:
    """Where the axis of a wheel is said to be: a point and the way it runs."""
    if "axis" in w:
        return bd.Vector(*w["axis"]["point"]), bd.Vector(*w["axis"]["dir"]).normalized()
    h = pkg.holes[w["axis_hole"]]
    return bd.Vector(*h.start), (bd.Vector(*h.end) - bd.Vector(*h.start)).normalized()


def _wheels(pkg: Package, gear: dict, pins: list[Step]) -> tuple[Wheel, Wheel, bd.Plane]:
    if rough := [pkg.parts[gear[k]["part"]].label for k in "ab" if pkg.parts[gear[k]["part"]].model != "exact"]:
        raise Open(f"{'、'.join(rough)} 的模型不准，齿量不出来")
    p, d = axis_line(pkg, gear["a"])
    if d.cross(axis_line(pkg, gear["b"])[1]).length > 1e-3:
        raise Open("两根轴不平行，本版只会查平行轴的直齿轮")
    plane = bd.Plane(origin=p, z_dir=d)
    a, b = (_wheel(pkg, plane, gear[k], pins) for k in "ab")
    if math.hypot(b.x - a.x, b.y - a.y) < 1e-3:
        raise Open("两个齿轮在同一根轴上，说明写错了")
    (la, ha), (lb, hb) = ((s.min.Z, s.max.Z) for s in (a.shape.bounding_box(), b.shape.bounding_box()))
    low, high = max(la, lb), min(ha, hb)
    if high - low < 0.01:
        raise Open("两个齿轮高低错开，没有同时在的一段")
    m, cuts, zs = gear["module"], [], []
    for k in range(HEIGHTS):
        z = low + (high - low) * (k + 0.5) / HEIGHTS
        cuts.append([_teeth(w, o, m, z, gear.get("full_turn", False)) for w, o in ((a, b), (b, a))])
        zs.append(z)
    if gear.get("full_turn"):
        for i, w in enumerate((a, b)):
            want = m * (w.teeth / 2 + gear["addendum_coef"])
            for cut in cuts:
                c = cut[i]
                if c.pitch is not None and (not c.right or max(abs(t - want) for t in (c.tip, c.high_tip)) > TIP_TOL):
                    raise Open(f"{pkg.parts[w.part].label} 整圈的齿数、齿距或齿顶半径与说明对不上")
    good = [c for c in cuts if c[0].right and c[1].right]
    if not good:
        w, seen = next(((w, c[i]) for i, w in enumerate((a, b)) for c in cuts if not any(x[i].right for x in cuts)), (None, None))
        raise Open("两个齿轮有齿的地方高低错开，没有同时有齿的一段" if w is None else
                   f"{pkg.parts[w.part].label} 朝对方那一侧" + (f"量到的齿距是 {seen.pitch:.1f} 度，按说明 {w.teeth} 个齿该是 {360 / w.teeth:.1f} 度，对不上" if seen.pitch else "量不出齿"))
    mid = min((k for k, c in enumerate(cuts) if c in good), key=lambda k: abs(k - HEIGHTS // 2))
    ends = [_toothed(w, o, m, cuts[mid][i], zs[mid]) for i, (w, o) in enumerate(((a, b), (b, a)))]
    face = max(0.0, min(e[1] for e in ends) - max(e[0] for e in ends))
    for i, w in enumerate((a, b)):
        w.tip, w.root, w.thick, w.face = min(c[i].tip for c in good), max(c[i].root for c in good), max(c[i].thick for c in good), face
        want = m * (w.teeth / 2 + gear["addendum_coef"])
        if abs(w.tip - want) > TIP_TOL:
            raise Open(f"{pkg.parts[w.part].label} 的齿顶半径按说明是 {want:.2f}，模型上朝对方那一侧量到 {w.tip:.2f}，对不上")
    return a, b, plane


def meshing(pkg: Package, gear: dict) -> dict[str, bd.Shape]:
    """{part: the toothed piece of its wheel on the side of the other one}, where the package has it. Empty unless the models bear out
    what is said: teeth of the pitch and as far out as described, on both, that reach into each other."""
    said = [gear[k] for k in "ab"]
    if any(pkg.parts[w["part"]].model != "exact" or not pkg.parts[w["part"]].usable for w in said):
        return {}
    p, d = axis_line(pkg, said[0])
    if d.cross(axis_line(pkg, said[1])[1]).length > 1e-3:
        return {}
    plane, wheels = bd.Plane(origin=p, z_dir=d), []
    for w in said:
        q = plane.to_local_coords(axis_line(pkg, w)[0])
        wheels.append(Wheel(w["part"], w["teeth"], geom.to_local(plane, pkg.parts[w["part"]].shape), q.X, q.Y, 0.0, None, True))
    a, b = wheels
    m, tips = gear["module"], [gear["module"] * (w.teeth / 2 + gear["addendum_coef"]) for w in wheels]
    boxes = [w.shape.bounding_box() for w in wheels]
    low, high = max(x.min.Z for x in boxes), min(x.max.Z for x in boxes)
    if not 1e-3 < math.hypot(b.x - a.x, b.y - a.y) < sum(tips) or high - low < 0.01:
        return {}
    for k in sorted(range(HEIGHTS), key=lambda k: abs(k - HEIGHTS // 2)):
        z = low + (high - low) * (k + 0.5) / HEIGHTS
        cuts = [_teeth(w, o, m, z) for w, o in ((a, b), (b, a))]
        if all(c.right and abs(c.tip - tip) <= TIP_TOL for c, tip in zip(cuts, tips)):
            break
    else:
        return {}
    out = {}
    for w, o, cut, tip in zip((a, b), (b, a), cuts, tips):
        lo, hi = _toothed(w, o, m, cut, z)
        if hi - lo < 0.01:
            return {}
        way, far = math.degrees(math.atan2(o.y - w.y, o.x - w.x)), 2 * tip
        side = far * math.tan(math.radians(TIP_ANGLE))
        wedge = bd.extrude(bd.make_face(bd.Polyline((0, 0), (far, -side), (far, side), (0, 0))), hi - lo)
        piece = geom.cylinder_z(tip + TIP_TOL, lo, hi, w.x, w.y) & (bd.Pos(w.x, w.y, lo) * bd.Rot(0, 0, way) * wedge)
        out[w.part] = plane.from_local_coords(bd.Compound(piece.solids()))
    return out


@dataclass
class Cut:
    """What a cut across a wheel shows on the side of the other wheel."""
    tip: float = 0.0
    root: float = 0.0
    thick: float = 0.0              # of a tooth, along the circle where the teeth roll on each other
    pitch: float | None = None      # degrees from tooth to tooth
    right: bool = False             # as many teeth as the description says
    high_tip: float = 0.0
    at: tuple[float, ...] = ()      # the angles of the teeth, from the line to the other axis


def _turn(w: Wheel, other: Wheel, x: float, y: float) -> float:
    """The angle at the axis of `w` from the other wheel to a place."""
    return (math.atan2(y - w.y, x - w.x) - math.atan2(other.y - w.y, other.x - w.x) + math.pi) % (2 * math.pi) - math.pi


def _ring(w: Wheel, module: float, low: float, high: float) -> bd.Solid:
    r = module * w.teeth / 2
    return geom.cylinder_z(r + RING, low, high, w.x, w.y) - geom.cylinder_z(r - RING, low - 1, high + 1, w.x, w.y)


def _toothed(w: Wheel, other: Wheel, module: float, cut: Cut, z: float) -> tuple[float, float]:
    """From where to where along the axis, around `z`, the teeth next to the other wheel are there and the room beside them is
    open: a flange closes it."""
    box, r, want = w.shape.bounding_box(), module * w.teeth / 2, 2 * math.pi / w.teeth
    way = math.atan2(other.y - w.y, other.x - w.x)

    def column(angle: float) -> list[tuple[float, float]]:
        rod = geom.cylinder_z(RING, box.min.Z - 1, box.max.Z + 1, w.x + r * math.cos(way + angle), w.y + r * math.sin(way + angle))
        return [(b.min.Z, b.max.Z) for p in geom.common_pieces(w.shape, rod) for b in [p.bounding_box()]]
    near = [t for t in cut.at if abs(t) <= 0.75 * want]
    low, high = box.min.Z, box.max.Z
    for t in near:
        here = [c for c in column(t) if c[0] <= z <= c[1]]
        low, high = max([low, *(c[0] for c in here)]), min([high, *(c[1] for c in here)])
        for side in (-0.5, 0.5):
            for bottom, top in column(t + side * want):
                low, high = (max(low, top), high) if top <= z else (low, min(high, bottom)) if bottom >= z else (z, z)
    return low, high


def _teeth(w: Wheel, other: Wheel, module: float, z: float, full=False) -> Cut:
    """Teeth are what the pitch circle goes through."""
    r = module * w.teeth / 2

    def turn(x: float, y: float) -> float:
        return _turn(w, other, x, y)
    ring = _ring(w, module, z - RING, z + RING)
    side = math.pi if full else math.radians(TIP_ANGLE)
    found = sorted((turn(c.X, c.Y), p.volume / (2 * RING) ** 2) for p in geom.common_pieces(w.shape, ring) for c in [p.center()])
    found = [x for x in found if abs(x[0]) <= side]
    gaps = [q[0] - p[0] for p, q in zip(found, found[1:])]
    if full and found:
        gaps.append(2 * math.pi + found[0][0] - found[-1][0])
    slab = geom.cylinder_z(geom.reach_from_axis(w.shape) + math.hypot(w.x, w.y) + 1, z - RING, z + RING)
    want = 2 * math.pi / w.teeth
    cut = geom.common_pieces(w.shape, slab)

    def seen(vertices) -> list[tuple[float, float]]:
        return [(turn(v.X, v.Y), math.hypot(v.X - w.x, v.Y - w.y)) for v in vertices]
    spots = seen(v for p in cut for v in p.vertices())
    # the root lies on the outline and between two teeth: the rim of a hole is none, nor is the hub beside a segment
    rim = [x for x in seen(v for p in cut for f in p.faces() if abs(f.normal_at().Z) > 0.99 for v in f.outer_wire().vertices()) if x[1] > r / 2]
    ends = [t for t, _ in found] + ([found[0][0] + 2 * math.pi] if full and found else [])
    # of the gaps that face the other wheel, or with a whole turn may come to, the shallowest counts
    near = [min((x for t, x in rim if (t - lo) % (2 * math.pi) < hi - lo), default=r) for lo, hi in zip(ends, ends[1:]) if full or min(abs(lo), abs(hi)) <= 1.01 * want]
    tips = [max((x for t, x in spots if abs(math.remainder(t - at, 2 * math.pi)) < want / 2), default=0.0) for at, _ in found if full or abs(at) <= 1.01 * want]        # those that can touch the other wheel
    if len(found) < 2 or not near or not tips:
        return Cut()
    return Cut(min(tips), max(near), max(t for _, t in found), math.degrees(sum(gaps) / len(gaps)), all(abs(g - want) < 0.1 * want for g in gaps) and (len(found) == w.teeth if full else len(found) >= math.floor(2 * side / want)),
               max(tips), tuple(t for t, _ in found))


def _wheel(pkg: Package, plane: bd.Plane, raw: dict, pins: list[Step]) -> Wheel:
    part, shape = pkg.parts[raw["part"]], geom.to_local(plane, pkg.parts[raw["part"]].shape)
    q = plane.to_local_coords(axis_line(pkg, raw)[0])
    hole = pkg.holes[raw["axis_hole"]] if "axis_hole" in raw else None
    walls = [w for w in geom.bores(shape) + ([] if hole else geom.shafts(shape)) if w.parallel and w.offset_from((q.X, q.Y)) <= POSITION_TOL]
    if hole:
        z0, z1 = sorted(plane.to_local_coords(bd.Vector(*e)).Z for e in (hole.start, hole.end))
        walls = [w for w in walls if abs(w.diameter - hole.diameter.value) <= DIAMETER_TOL and min(z1, w.z1) - max(z0, w.z0) > 0]
    if not walls:
        raise Open(f"{part.label} 上找不到说明写的那根轴（没有同轴的{'孔' if hole else '圆柱面'}）")
    at = min(walls, key=lambda w: w.offset_from((q.X, q.Y)))
    if hole is None and (free := next((h for h in pkg.holes.values() if h.part == part.name and h.fit in ("slip", "loose") and _on(plane, h, at)), None)):
        raise Open(f"{part.label} 的轴那里，说明里有个间隙配合的孔（{free.id}）：套在它上面转的话要写成 axis_hole")
    play, held, doubt, may, mine, seats, carries, near = 0.0, True, "", 0.0, [], [], False, []
    if hole is None:
        near = _said_fixed(pkg, plane, part.name, shape, at)
    else:
        if not (mine := [s for s in pins if hole.id in s.raw["through"]]):
            raise Open(f"没有哪一步往 {hole.label} 里装轴，晃多少算不出")
        spec = pkg.parts[mine[0].part].spec
        d = pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")
        if d is None or not d.trusted or not hole.diameter.trusted:
            raise Open(f"{hole.label} 里那根轴或者孔的直径没写，或是估的又没写误差范围，晃多少算不出")
        turns, axle, ties = hole.fit in ("slip", "loose"), mine[0].part, tied(pkg)[1]
        play = max(0.0, (max(at.diameter, hole.diameter.hi) - d.lo) / 2) if turns else 0.0
        # what is tied to the wheel is as good as the wheel, and holds no pin for it
        own = grown({part.name}, ties if turns else [t for t in ties if axle not in t])
        carries = not turns or axle in own
        seats = [h for i in mine[0].raw["through"] if (h := pkg.holes[i]).part not in own]
        if not seats:
            raise Open(f"{hole.label} 里那根轴，说明里没写它还穿过哪个件，晃多少算不出" if all(pkg.holes[h].part == part.name for h in mine[0].raw["through"]) else
                       f"{hole.label} 里那根轴穿过的件都和 {part.label} 固定在一起，说不清是谁托着它")
        _unsaid(pkg, plane, mine[0], own, at)
        held, doubt = _pin_held(pkg, mine[0], own)
        if carries and held:
            raise Open(f"{part.label} 和它的{(name := called(pkg, mine[0]))} {pkg.parts[axle].label} 是一起的，{name}在 {seats[0].label} 里是紧的：说不清是谁托着谁。真的不转不动，就写成 axis")
        if not held:      # the axle moves in what carries it, too
            loose = [h for h in seats if h.fit in ("slip", "loose")]
            if not all(h.diameter.trusted for h in loose):
                raise Open(f"{seats[0].label} 的直径是估的又没写误差范围，晃多少算不出")
            wander = max(max(0.0, (h.diameter.hi - d.lo) / 2) for h in loose)
            play, may = (play, wander) if doubt else (play + wander, 0.0)
    return Wheel(part.name, raw["teeth"], shape, at.x, at.y, play, hole, held, doubt, may, axle=mine[0] if mine else None, seats=tuple(dict.fromkeys(h.part for h in seats)), carries=bool(mine) and carries, beside=tuple(near))


def _unsaid(pkg: Package, plane: bd.Plane, step: Step, own: set[str], at: geom.Bore) -> None:
    """A pin that also runs in the hole of a part the description does not name may be loose there, and held by nothing else."""
    pin = geom.to_local(plane, pkg.parts[step.part].shape).bounding_box()
    for n in pkg.installed_at_end():
        if n in own or n in step.brings or n in {pkg.holes[h].part for h in step.raw["through"]}:
            continue
        shape = geom.to_local(plane, pkg.parts[n].shape)
        box = shape.bounding_box()
        if box.min.X > at.x or box.max.X < at.x or box.min.Y > at.y or box.max.Y < at.y or box.min.Z >= pin.max.Z or box.max.Z <= pin.min.Z:
            continue
        if any(b.parallel and b.offset_from((at.x, at.y)) <= UNSAID and b.diameter <= pin.size.X + UNSAID and min(b.z1, pin.max.Z) - max(b.z0, pin.min.Z) > 0.1 for b in geom.bores(shape)):
            raise Open(f"{pkg.parts[step.part].label} 还插在 {pkg.parts[n].label} 的孔里，第 {step.id} 步的 through 没写，说不清是谁托着它")


def _pin_held(pkg: Package, step: Step, own: set[str]) -> tuple[bool, str]:
    """(whether a pin stays where it is, and if not, why that is not certain), `own` being the wheel and what is tied to it.
    A pin that is loose in one part and tight in another stays when those two are tied together, and goes along with the
    second (a collar, say) when they are not."""
    seats = [(pkg.holes[h].part, pkg.holes[h].fit) for h in step.raw["through"] if pkg.holes[h].part not in own]
    loose, tight = ([n for n, f in seats if (f in GRIPS) == g] for g in (False, True))
    if not tight:
        return False, ""
    away = grown({step.part}, [t - (own - {step.part}) for t in tied(pkg)[1]])
    if not (left := [n for n in loose if n not in away]):
        return True, ""
    label = {n: pkg.parts[n].label for n in (step.part, tight[0], left[0])}
    return False, f"{label[step.part]} 在 {label[left[0]]} 里是松的，在 {label[tight[0]]} 里是紧的，没写这两件怎么固定在一起，说不清它会不会动"


def _said_fixed(pkg: Package, plane: bd.Plane, name: str, shape: bd.Shape, at: geom.Bore) -> list[str]:
    """A wheel whose axis is only a line is taken not to wander. Not when something at the wheel, or in what is tied to it, lets it.
    Gives the actions this was judged by."""
    label, box, group = pkg.parts[name].label, shape.bounding_box(), grown({name}, tied(pkg)[1])

    def beside(low: float, high: float) -> bool:
        return high >= box.min.Z - BESIDE and low <= box.max.Z + BESIDE

    def of_it(h: Hole) -> bool:
        return h.part in group or beside(*sorted(plane.to_local_coords(bd.Vector(*e)).Z for e in (h.start, h.end)))

    def at_it(s: Step) -> bool:
        b = geom.to_local(plane, pkg.parts[s.part].shape).bounding_box()
        return beside(b.min.Z, b.max.Z) or any(pkg.holes[h].part in group for h in s.raw["through"])
    here = {h.id for h in pkg.holes.values() if _on(plane, h, at)}
    steps = [s for s in pkg.steps if s.action == "insert" and (s.part == name or here & set(s.raw["through"]) and at_it(s))]
    for s in steps:
        parts = {pkg.holes[h].part for h in s.raw["through"]}
        own = {name} if s.part == name else grown({name}, [t for t in tied(pkg)[1] if s.part not in t])
        inside = parts <= own and all(pkg.holes[h].fit in GRIPS for h in s.raw["through"])         # it only holds the wheel itself together
        if not inside and not _pin_held(pkg, s, own)[0]:
            raise Open(f"{label} 的轴那里，第 {s.id} 步装的 {pkg.parts[s.part].label} 在别的件里有松的地方，晃多少没算进来：套在或压在它上面的，要写成 axis_hole")
        if not inside and s.part != name and name in parts:
            _unsaid(pkg, plane, s, own, at)
        if s.part != name and name not in parts and not any(pkg.holes[h].fit in CLAMPS for h in s.raw["through"]):
            raise Open(f"{label} 的轴那里有第 {s.id} 步装的 {pkg.parts[s.part].label}，没写它在 {label} 里是松是紧：套在或压在它上面的，要写成 axis_hole")
    used = {h for s in pkg.steps if s.action == "insert" for h in s.raw["through"]}
    if free := next((h for h in sorted(here - used) if pkg.holes[h].fit in ("slip", "loose") and of_it(pkg.holes[h])), None):
        raise Open(f"{label} 的轴那里，说明里有个间隙配合的孔（{free}），没写哪一步往里装什么，晃多少算不出")
    return [s.id for s in steps]


def _on(plane: bd.Plane, h: Hole, at: geom.Bore) -> bool:
    a, b = (plane.to_local_coords(bd.Vector(*e)) for e in (h.start, h.end))
    return all(math.hypot(p.X - at.x, p.Y - at.y) <= POSITION_TOL for p in (a, b))


def contact_ratio(module: float, angle: float, teeth: tuple[int, int], tips: tuple[float, float], a: float) -> float:
    """How many pairs of involute teeth are in contact on average, `a` between the axes."""
    al = math.radians(angle)
    base = [module * z / 2 * math.cos(al) for z in teeth]
    working = math.acos(min(1.0, sum(base) / a))
    line = a * math.sin(working)            # beyond its two ends no involute is left to touch
    return (sum(min(line, math.sqrt(max(0.0, r * r - b * b))) for r, b in zip(tips, base)) - line) / (math.pi * module * math.cos(al))


def _beside(a: Wheel, b: Wheel) -> dict:
    return {"steps_at_axis": found} if (found := list(dict.fromkeys((*a.beside, *b.beside)))) else {}


def _mesh_item(sess, gear: dict, step: Step, wheels, there: list[str], iid: str, title: str, deps: list[str]) -> Item:
    pkg = sess.pkg
    a, b, plane = wheels
    m, names = gear["module"], f"{pkg.parts[a.part].label} 和 {pkg.parts[b.part].label}"
    apart, play = math.hypot(b.x - a.x, b.y - a.y), a.play + b.play
    depth = a.tip + b.tip - apart
    slack = math.pi * m - a.thick - b.thick + 2 * (apart - m * (a.teeth + b.teeth) / 2) * math.tan(math.radians(gear["pressure_angle"]))
    if (jam := min(apart - a.tip - b.root, apart - b.tip - a.root)) < 0 or slack < 0 or geom.common_pieces(a.shape, b.shape):
        return unchecked(iid, step.id, title, f"{names} 靠得太近：" + (f"齿尖顶进对方齿根 {-jam:.2f} mm" if jam < 0 else f"齿比齿槽宽 {-slack:.2f} mm" if slack < 0 else "按画的已经重叠") + "，咬得多深算不准", deps)
    may = a.may + b.may

    def ratio_at(distance: float) -> float:
        return contact_ratio(m, gear["pressure_angle"], (a.teeth, b.teeth), (a.tip, b.tip), max(distance, 1e-9))

    # As the line of action grows, the numerator has slopes +1, 0, -1:
    # the minimum on an interval is always at one of its two ends.
    # Closer than where the flanks meet they cannot come; where that is follows from the backlash, roughly.
    meet = slack / (2 * math.tan(math.radians(gear["pressure_angle"])))
    ratio = ratio_at(apart)
    worst = min(ratio_at(apart - min(play, meet / NEARER)), ratio_at(apart + play))
    close = ratio_at(apart - min(play, meet * NEARER))
    least = min(ratio_at(apart - min(play + may, meet * NEARER)), ratio_at(apart + play + may))
    given = pkg.data.get("rules") or {}
    # how long the teeth are, as said and as drawn: a length that is said too small does not lower what is asked. The two together set how deep they can reach
    drawn = [w.tip / m - w.teeth / 2 for w in (a, b)]
    long_ = max(gear["addendum_coef"], sum(drawn) / 2)
    explicit, usual = "gear_min_depth_coef" in given, round(gear_depth({"addendum_coef": long_}), 3)
    coef = given["gear_min_depth_coef"] if explicit else usual
    short_ = min(gear["addendum_coef"], *drawn)
    stub = short_ < STUB - STUB_SLACK
    need = coef * m
    need_ratio = pkg.rules["gear_min_contact_ratio"]
    details = {"depth_mm": round(depth, 3), "worst_depth_mm": round(depth - play, 3), "needed_mm": round(need, 3), "needed_is_a_guess": not explicit, "axes_apart_mm": round(apart, 3), "play_mm": round(play, 3),
               "tip_radius_mm": [round(a.tip, 3), round(b.tip, 3)], "backlash_mm": round(slack, 3), "contact_ratio": round(ratio, 3), "worst_contact_ratio": round(worst, 3), "needed_contact_ratio": need_ratio}
    shaky = f"，轴孔晃开时 {depth - play:.2f}" if play > 0.005 else ""
    say = f"{names} 的齿咬进去 {depth:.2f} mm{shaky}（{(depth - play) / m:.2f} 个模数），重合度最差 {worst:.2f}"
    say += "；量了整圈齿" if gear.get("full_turn") else "；只量了朝对方的一侧，背面的齿没查"
    if not explicit:
        say += f"；默认至少要咬 {need:.2f} mm（{coef:g} 个模数{'' if coef == RULE_DEFAULTS['gear_min_depth_coef'] else f"，齿顶高系数的 {RULE_DEFAULTS['gear_min_depth_coef']:g} 倍"}），{RULE_DEFAULTS['gear_min_depth_coef']:g} 是估的，没有实物数据" + ("；说明写的齿比模型矮，按模型上量到的齿高算" if long_ > gear["addendum_coef"] + DEPTH_TOL else "")
    elif stub:
        say += f"；齿顶高系数不到 {STUB:g}，这么矮的齿咬多深才够引擎没有依据，按说明里写的至少 {coef:g} 个模数算"
    elif coef < usual - DEPTH_TOL:
        say += f"；说明里写的至少咬 {coef:g} 个模数，比引擎默认的 {usual:g} 松"
    fine = min(0.01, DEPTH_TOL * m)           # mm; no coarser for big teeth
    short, few = depth - play < need - fine, worst < need_ratio - 0.005
    details |= {"both_toothed_mm": round(a.face, 3)} | _beside(a, b)
    if not short and not few and may and (depth - play - may < need - fine or least < need_ratio - 0.005):
        why = "；".join(w.doubt for w in (a, b) if w.doubt)
        return Item(iid, step.id, title, UNCHECKED, f"未查：{say}，可{why}：会动的话再晃开 {may:.2f}，就不够了", details | {"may_play_mm": round(may, 3)}, deps)
    if not short and not few and close < need_ratio - 0.005:
        return Item(iid, step.id, title, UNCHECKED, f"未查：{say}；轴孔往近处晃时重合度可能只有 {close:.2f}，至少要 {need_ratio:g}；齿面多半先碰上、晃不到那么近，说不准。把轴孔间隙做小，或者装上实物看", details, deps)
    if not short and not few:
        if jam < min(play + may, meet * NEARER):         # flanks that meet first only keep the axes from coming closer
            return Item(iid, step.id, title, UNCHECKED, f"未查：{say}；轴孔往近处晃时齿尖可能顶到对方齿根", details, deps)
        if not explicit and stub:
            return Item(iid, step.id, title, UNCHECKED, f"未查：{say}；齿顶高系数 {short_:.3g} 比常见的短齿 {STUB:g} 还矮，咬多深才够没有依据，要在 rules 里写 gear_min_depth_coef",
                        details | {"fields": ["rules.gear_min_depth_coef"]}, deps)
        if slack < BACKLASH:
            say += "；提醒：按画的几乎没有侧隙，打印出来可能咬死"
        still = [pkg.parts[w.part].label for w in (a, b) if not w.hole]
        return Item(iid, step.id, title, PASS, f"{say}；两边都有齿的一段宽 {a.face:.2f} mm" + (f"。{'、'.join(still)} 的轴说明里没写有松的地方，按不晃算" if still else ""), details, deps)

    def proof() -> Evidence:
        mid = plane.from_local_coords(bd.Vector((a.x + b.x) / 2, (a.y + b.y) / 2, b.shape.bounding_box().center().Z))
        return Evidence([a.part, b.part], [w.hole.id for w in (a, b) if w.hole],
                        [measured("depth", "齿咬进去", depth), measured("worst_depth", "轴孔晃开时咬进去", depth - play), measured("axes_apart", "两根轴的距离", apart), measured("play", "两个轴孔一共能晃开", play),
                         measured("contact_ratio", "轴孔晃动范围内最低重合度", worst, "对齿", "computed")],
                        [computed_limit("depth_needed", "齿至少咬进去", ">=", need, f"模数 {m:g} 乘 gear_min_depth_coef（{coef:g}）", "gears", of="worst_depth",
                                        guessed="" if explicit else f"{coef:g} "),
                         design_limit(pkg, "gear_min_depth_coef", ">=", None, usual), design_limit(pkg, "gear_min_contact_ratio", ">=", "contact_ratio")],
                        [anchor(mid, f"齿只咬进去 {depth:.2f} mm", b.part, "worst_depth")])
    why = [f"至少要咬 {need:.2f} mm" if explicit else "咬得不够深"] * short + [f"重合度至少要 {need_ratio:g}"] * few
    if depth >= need - fine and ratio >= need_ratio - 0.005:          # as drawn it would do
        how = "先减小轴孔晃动，再核对咬深和重合度"
    elif depth >= need - fine and ratio_at(apart + fine) > ratio_at(apart - fine):          # few teeth close together: the nearer, the less
        how = "把两根轴挪远一点，再核对咬深和重合度"
    else:
        how = "把两根轴挪近，或者把齿顶做高"
    margin = {"value": round(depth - play, 3), "limit": need, "short_by": round(need - depth + play, 3), "unit": "mm"} if short else {
        "value": round(worst, 3), "limit": need_ratio, "short_by": round(need_ratio - worst, 3), "unit": "对齿"}
    return failed(iid, step.id, title, "mesh_shallow", f"{say}；{'，'.join(why)}", details, deps,
                  [advice("closer_axes", how, reprint=True)], evidence=proof, margin=margin)


def _travel(pairs: list[tuple[str, str]], shapes: dict[str, motion.Part], way: int, reach: float) -> tuple[float, tuple[str, str] | None, tuple[str, ...]]:
    """(how far the first of each pair goes along the axis before one meets its second, which pair, which could not be
    shown to be clear on the way there)."""
    best, by, doubts = reach, None, []
    for again in (False, True):
        for m, n in doubts if again else pairs:
            found = motion.travel(shapes[m], shapes[n], n, 0.0, way * best)
            if found.status == FAIL:
                best, by = max(0.0, abs(found.at) - motion.RESOLUTION), (m, n)         # where it was last seen clear
            elif found.status == UNCHECKED:
                if again:
                    return best, by, (m, n)
                doubts.append((m, n))
    return best, by, ()


def _float_item(sess, gear: dict, step: Step, wheels, there: list[str], iid: str, title: str, deps: list[str]) -> Item:
    pkg = sess.pkg
    a, b, plane = wheels
    limit = pkg.rules["axial_float_max"]
    bodies = {n: geom.body(pkg.parts[n].shape) for n in there}
    start, ties = tied(pkg, bodies)
    turning, goes = [], {}
    for w in (a, b):
        if w.hole and (not w.carries or not w.held):         # else it is fast to what holds its pin
            # all that is tied to the wheel goes along, the pin too when it does
            goes[w.part] = grown({w.part, w.axle.part} if w.carries else {w.part}, ties)
            turning.append(w)
    if not turning:
        return unchecked(iid, step.id, title, "说明里没有哪个齿轮是套在销或螺丝上转的（axis_hole 指向一个滑配合的孔），窜多少没查", deps)
    reach, rows, adrift, open_, said = max(3.0, limit + 1.0), [], [], [], []
    for w in turning:
        box = w.shape.bounding_box()
        teeth = bd.Compound(geom.common_pieces(w.shape, geom.cylinder_z(w.tip + 0.01, box.min.Z - 1, box.max.Z + 1, w.x, w.y)))
        pin, along = w.axle.part, goes[w.part]
        shapes = {n: motion.Part(geom.to_local(plane, pkg.parts[n].shape)) for n in there} | {w.part: motion.Part(teeth)}
        pairs = [(m, n) for m in there if m in along for n in there if n not in along]
        already = list(dict.fromkeys(n for m, n in pairs if geom.common_pieces(shapes[n].body, shapes[m].body)))
        pairs = [p for p in pairs if p[1] not in already]
        solid, sketch = ([p for p in pairs if any(pkg.parts[n].model == "schematic" for n in p) == s] for s in (False, True))
        ways, by, met, least = [], [], [], 0.0
        for way in (1, -1):
            far, stop, doubt = _travel(solid, shapes, way, reach)
            maybe, n, unsure = _travel(sketch, shapes, way, min(reach, far) + MODEL_SLACK)         # a sketch may be so much nearer than it is drawn
            open_ += [*doubt, *unsure]
            if n and maybe < far:
                far, stop = maybe, n
            ways.append(round(far, 3))
            by.append(stop and stop[1])
            met += [x for x in stop or () if x != w.part]
            least += min(far, max(0.0, maybe - MODEL_SLACK)) if n else far
        # what stays: all that is tied to the pin, or to everything the pin is loose in
        mine = set() if w.held else grown({pin}, ties)
        firm = [t - along - mine for t in (*start, *ties)]
        bases = [n for n in ([pin] if w.held else w.seats) if n not in mine | along]
        stays = set.intersection(*(grown({n}, firm) for n in bases)) if bases else set()
        if not bases:
            said.append(f"{pkg.parts[w.part].label} 和托着它的{called(pkg, w.axle)}的件像是固定在一起，说不清谁跟着它动")
        unsure_of = [n for n in by if n and n not in stays]
        adrift += unsure_of
        rows.append({"part": w.part, "float_mm": round(sum(ways), 3), "least_mm": round(least, 3), "ways_mm": ways, "stopped_by": by, "met": met, "overlaps_as_drawn": already})
        said += [w.doubt] if w.doubt and (unsure_of or w.carries) else []
    worst = max(rows, key=lambda r: r["float_mm"])
    free_end = None in worst["stopped_by"]
    details = {"float_mm": worst["float_mm"], "at_least": free_end, "limit_mm": limit, "both_toothed_mm": round(a.face, 3), "wheels": rows} | _beside(a, b)
    apart = sum(r["float_mm"] for r in rows)         # one may go up as the other goes down
    label = pkg.parts[worst["part"]].label
    say = f"{label} 有齿的那一段沿轴能窜 {worst['float_mm']:.2f} mm{'以上' if free_end else ''}（两头各 {worst['ways_mm'][0]:.2f}、{worst['ways_mm'][1]:.2f}）" + (f"，两个齿轮加起来能错开 {apart:.2f}" if len(rows) > 1 else "")
    # behind a hull there is only more room
    if worst["least_mm"] > limit + 0.01 and not worst["overlaps_as_drawn"] and not adrift and not open_ and not said:
        w = next(x for x in turning if x.part == worst["part"])

        def proof() -> Evidence:
            at = plane.from_local_coords(bd.Vector(w.x, w.y, w.shape.bounding_box().center().Z))
            return Evidence([w.part], [w.hole.id], [measured("float", "沿轴一共能窜", worst["float_mm"], at_least=free_end), *(measured(f"float_{k}", f"往{zh}能走", v) for k, zh, v in zip(("ahead", "back"), ("一头", "另一头"), worst["ways_mm"]))],
                            [design_limit(pkg, "axial_float_max", "<=", "float")], [anchor(at, f"沿轴能窜 {worst['float_mm']:.2f} mm", w.part, "float")])
        return failed(iid, step.id, title, "floats", f"{say}，最多 {limit:g} mm，齿会错开、翘起来", details, deps, [advice("spacer", "在空的那一头垫一片垫圈，或者把挡着的面做近", reprint=True)],
                      ["按别的件都不动算，只看有齿的那一段"], proof, {"value": worst["float_mm"], "limit": limit, "short_by": round(worst["float_mm"] - limit, 3), "unit": "mm"})
    vague = [n for r in rows for n in (*r["met"], *r["overlaps_as_drawn"]) if n and (n in r["overlaps_as_drawn"] or pkg.parts[n].model != "exact")]
    gone = apart >= a.face - 0.01
    if adrift or vague or open_ or gone or said or worst["float_mm"] > limit + 0.01:
        why = said + ([f"挡着它的 {'、'.join(dict.fromkeys(pkg.parts[n].label for n in adrift))} 没写怎么和它的轴固定在一起"] if adrift else []) + (
            [f"{'、'.join(dict.fromkeys(pkg.parts[n].label for n in vague))} 模型不准或按画的已经重叠，要对实物"] if vague else []) + ([f"和 {'、'.join(dict.fromkeys(pkg.parts[n].label for n in open_))} 挨得太近，窜到哪里碰上算不准"] if open_ else []) + (
            [f"两边都有齿的一段只有 {a.face:.2f} mm 宽，窜开就对不上了"] if gone and not free_end else []) or ["旁边有示意模型，实物可能更近"]
        return Item(iid, step.id, title, UNCHECKED, f"未查：{say}，可{'；'.join(why)}", details, deps)
    return Item(iid, step.id, title, PASS, f"{say}，不超过 {limit:g} mm（按别的件都不动算）" + "".join(f"。{pkg.parts[w.part].label} 说明里写成固定的轴，按不窜算，没查" for w in (a, b) if not w.hole), details, deps)
