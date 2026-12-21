"""A pair of spur gears: how deep the teeth reach into each other, and how far a wheel can slide along its pin.

The tips are measured on the model. Both are judged as drawn, with the play of the bores added the worst way round.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import build123d as bd

from . import geom
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, design_limit, measured
from .holes import DIAMETER_TOL, POSITION_TOL
from .package import Hole, Package, Step
from .rough import MODEL_SLACK
from .stackups import fastened

TIP_ANGLE = 50.0        # degrees to each side of the line between the axes in which the tips are looked for
TIP_TOL = 0.05          # mm: how far the tips may be from what the description says
HEIGHTS = 5             # cuts across the wheels, spread over the height both have
RING = 0.02             # mm: half of how thick such a cut is
FLOAT_STEP = 0.25       # mm between the positions looked at along the axis
FLOAT_TOL = 0.005       # mm: a stop is found to this resolution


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
    held: bool                      # it cannot slide: said to sit tight on something that is itself held
    tip: float = 0.0
    root: float = 0.0
    thick: float = 0.0


def at_action(pkg: Package, gear: dict) -> Step:
    """The action after which both wheels are on their axes: there the pair is looked at."""
    return pkg.first_with([gear[k]["part"] for k in "ab"], [gear[k]["axis_hole"] for k in "ab" if "axis_hole" in gear[k]])


def check_gear(sess, gear: dict, step: Step) -> list[Item]:
    pkg, made = sess.pkg, {}
    there = pkg.installed_at_end()          # what stops a wheel often comes after it, a lid say
    holes = [gear[k]["axis_hole"] for k in "ab" if "axis_hole" in gear[k]]
    pins = [s for s in pkg.steps if s.action == "insert" and set(s.raw["through"]) & set(holes)]
    pair = list(dict.fromkeys(gear[k]["part"] for k in "ab"))
    basis = ["gears", "limits", *(f"steps.{s.id}" for s in pkg.steps if s.action in ("state", "place", "join") and s.id != step.id), *(f"holes.{h}" for h in holes), *(f"steps.{s.id}" for s in pins), *(f"standard_parts.{pkg.parts[s.part].spec}.diameter" for s in pins)]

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
    for key, title, deps, fn in (("mesh", "齿轮咬得够不够深", [*pair, *basis], _mesh_item), ("float", "齿轮沿轴能窜多少", [*there, *basis], _float_item)):
        iid = f"gear.{gear['id']}.{key}"
        out.append(guarded(iid, step.id, title, deps, lambda: said(fn)(iid, title, deps)))
    return out


def _line(pkg: Package, w: dict) -> tuple[bd.Vector, bd.Vector]:
    """Where the axis of a wheel is said to be: a point and the way it runs."""
    if "axis" in w:
        return bd.Vector(*w["axis"]["point"]), bd.Vector(*w["axis"]["dir"]).normalized()
    h = pkg.holes[w["axis_hole"]]
    return bd.Vector(*h.start), (bd.Vector(*h.end) - bd.Vector(*h.start)).normalized()


def _wheels(pkg: Package, gear: dict, pins: list[Step]) -> tuple[Wheel, Wheel, bd.Plane]:
    if rough := [pkg.parts[gear[k]["part"]].label for k in "ab" if pkg.parts[gear[k]["part"]].model != "exact"]:
        raise Open(f"{'、'.join(rough)} 的模型不准，齿量不出来")
    p, d = _line(pkg, gear["a"])
    if d.cross(_line(pkg, gear["b"])[1]).length > 1e-3:
        raise Open("两根轴不平行，本版只会查平行轴的直齿轮")
    plane = bd.Plane(origin=p, z_dir=d)
    a, b = (_wheel(pkg, plane, gear[k], pins) for k in "ab")
    if math.hypot(b.x - a.x, b.y - a.y) < 1e-3:
        raise Open("两个齿轮在同一根轴上，说明写错了")
    (la, ha), (lb, hb) = ((s.min.Z, s.max.Z) for s in (a.shape.bounding_box(), b.shape.bounding_box()))
    low, high = max(la, lb), min(ha, hb)
    if high - low < 0.01:
        raise Open("两个齿轮高低错开，没有同时在的一段")
    m, cuts = gear["module"], []
    for k in range(HEIGHTS):
        z = low + (high - low) * (k + 0.5) / HEIGHTS
        cuts.append([_teeth(w, o, m, z) for w, o in ((a, b), (b, a))])
    good = [c for c in cuts if c[0].right and c[1].right]
    if not good:
        w, seen = next(((w, c[i]) for i, w in enumerate((a, b)) for c in cuts if not any(x[i].right for x in cuts)), (None, None))
        raise Open("两个齿轮有齿的地方高低错开，没有同时有齿的一段" if w is None else
                   f"{pkg.parts[w.part].label} 朝对方那一侧" + (f"量到的齿距是 {seen.pitch:.1f} 度，按说明 {w.teeth} 个齿该是 {360 / w.teeth:.1f} 度，对不上" if seen.pitch else "量不出齿"))
    for i, w in enumerate((a, b)):
        w.tip, w.root, w.thick = min(c[i].tip for c in good), max(c[i].root for c in good), max(c[i].thick for c in good)
        want = m * (w.teeth / 2 + gear["addendum_coef"])
        if abs(w.tip - want) > TIP_TOL:
            raise Open(f"{pkg.parts[w.part].label} 的齿顶半径按说明是 {want:.2f}，模型上朝对方那一侧量到 {w.tip:.2f}，对不上")
    return a, b, plane


@dataclass
class Cut:
    """What a cut across a wheel shows on the side of the other wheel."""
    tip: float = 0.0
    root: float = 0.0
    thick: float = 0.0              # of a tooth, along the circle where the teeth roll on each other
    pitch: float | None = None      # degrees from tooth to tooth
    right: bool = False             # as many teeth as the description says


def _teeth(w: Wheel, other: Wheel, module: float, z: float) -> Cut:
    """Teeth are what the pitch circle goes through."""
    way, r = math.atan2(other.y - w.y, other.x - w.x), module * w.teeth / 2

    def turn(x: float, y: float) -> float:
        return (math.atan2(y - w.y, x - w.x) - way + math.pi) % (2 * math.pi) - math.pi
    ring = geom.cylinder_z(r + RING, z - RING, z + RING, w.x, w.y) - geom.cylinder_z(r - RING, z - 1, z + 1, w.x, w.y)
    side = math.radians(TIP_ANGLE)
    found = sorted((turn(c.X, c.Y), p.volume / (2 * RING) ** 2) for p in geom.common_pieces(w.shape, ring) for c in [p.center()])
    found = [x for x in found if abs(x[0]) <= side]
    gaps = [q[0] - p[0] for p, q in zip(found, found[1:])]
    slab = geom.cylinder_z(geom.reach_from_axis(w.shape) + math.hypot(w.x, w.y) + 1, z - RING, z + RING)
    far = [math.hypot(v.X - w.x, v.Y - w.y) for p in geom.common_pieces(w.shape, slab) for v in p.vertices() if abs(turn(v.X, v.Y)) <= side]
    near = [x for x in far if x > r / 2]
    if len(found) < 2 or not near:
        return Cut()
    want = 2 * math.pi / w.teeth
    return Cut(max(near), min(near), max(t for _, t in found), math.degrees(sum(gaps) / len(gaps)), all(abs(g - want) < 0.1 * want for g in gaps) and len(found) >= math.floor(2 * side / want))


def _wheel(pkg: Package, plane: bd.Plane, raw: dict, pins: list[Step]) -> Wheel:
    part, shape = pkg.parts[raw["part"]], geom.to_local(plane, pkg.parts[raw["part"]].shape)
    q = plane.to_local_coords(_line(pkg, raw)[0])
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
    play, held = 0.0, True
    if hole:
        if not pins or not (mine := [s for s in pins if hole.id in s.raw["through"]]):
            raise Open(f"没有哪一步往 {hole.label} 里装轴，晃多少算不出")
        spec = pkg.parts[mine[0].part].spec
        d = pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")
        if d is None or not d.trusted or not hole.diameter.trusted:
            raise Open(f"{hole.label} 里那根轴或者孔的直径没写，或是估的又没写误差范围，晃多少算不出")
        turns = hole.fit in ("slip", "loose")
        play = max(0.0, (max(at.diameter, hole.diameter.hi) - d.lo) / 2) if turns else 0.0
        seats = [pkg.holes[h] for h in mine[0].raw["through"] if h != hole.id]
        if not seats:
            raise Open(f"{hole.label} 里那根轴，说明里没写它还穿过哪个件，晃多少算不出")
        if not any(h.fit not in ("slip", "loose") for h in seats):      # the axle moves in what carries it, too
            if not all(h.diameter.trusted for h in seats):
                raise Open(f"{seats[0].label} 的直径是估的又没写误差范围，晃多少算不出")
            play += max(max(0.0, (h.diameter.hi - d.lo) / 2) for h in seats)
            held = False
    return Wheel(part.name, raw["teeth"], shape, at.x, at.y, play, hole, held)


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


def _mesh_item(sess, gear: dict, step: Step, wheels, there: list[str], iid: str, title: str, deps: list[str]) -> Item:
    pkg = sess.pkg
    a, b, plane = wheels
    m, names = gear["module"], f"{pkg.parts[a.part].label} 和 {pkg.parts[b.part].label}"
    apart, play = math.hypot(b.x - a.x, b.y - a.y), a.play + b.play
    depth = a.tip + b.tip - apart
    slack = math.pi * m - a.thick - b.thick + 2 * (apart - m * (a.teeth + b.teeth) / 2) * math.tan(math.radians(gear["pressure_angle"]))
    if (jam := min(apart - a.tip - b.root, apart - b.tip - a.root)) < 0 or slack < 0 or geom.common_pieces(a.shape, b.shape):
        return unchecked(iid, step.id, title, f"{names} 靠得太近：" + (f"齿尖顶进对方齿根 {-jam:.2f} mm" if jam < 0 else f"齿比齿槽宽 {-slack:.2f} mm" if slack < 0 else "按画的已经重叠") + "，咬得多深算不准", deps)
    ratio, worst = (contact_ratio(m, gear["pressure_angle"], (a.teeth, b.teeth), (a.tip, b.tip), apart + p) for p in (0.0, play))
    need, need_ratio = pkg.rules["gear_min_depth_coef"] * m, pkg.rules["gear_min_contact_ratio"]
    details = {"depth_mm": round(depth, 3), "worst_depth_mm": round(depth - play, 3), "needed_mm": round(need, 3), "axes_apart_mm": round(apart, 3), "play_mm": round(play, 3),
               "tip_radius_mm": [round(a.tip, 3), round(b.tip, 3)], "backlash_mm": round(slack, 3), "contact_ratio": round(ratio, 3), "worst_contact_ratio": round(worst, 3), "needed_contact_ratio": need_ratio}
    shaky = f"，轴孔晃开时 {depth - play:.2f}" if play > 0.005 else ""
    say = f"{names} 的齿咬进去 {depth:.2f} mm{shaky}（{(depth - play) / m:.2f} 个模数），重合度最差 {worst:.2f}"
    short, few = depth - play < need - 0.01, worst < need_ratio - 0.005
    if not short and not few:
        return Item(iid, step.id, title, PASS, say, details, deps)

    def proof() -> Evidence:
        mid = plane.from_local_coords(bd.Vector((a.x + b.x) / 2, (a.y + b.y) / 2, b.shape.bounding_box().center().Z))
        return Evidence([a.part, b.part], [w.hole.id for w in (a, b) if w.hole],
                        [measured("depth", "齿咬进去", depth), measured("worst_depth", "轴孔晃开时咬进去", depth - play), measured("axes_apart", "两根轴的距离", apart), measured("play", "两个轴孔一共能晃开", play),
                         measured("contact_ratio", "轴孔晃开时的重合度", worst, "对齿", "computed")],
                        [computed_limit("depth_needed", "齿至少咬进去", ">=", need, f"模数 {m:g} 乘 gear_min_depth_coef", "gears", of="worst_depth"),
                         design_limit(pkg, "gear_min_depth_coef", ">=", None), design_limit(pkg, "gear_min_contact_ratio", ">=", "contact_ratio")],
                        [anchor(mid, f"齿只咬进去 {depth:.2f} mm", b.part, "worst_depth")])
    why = [f"至少要咬 {need:.2f} mm"] * short + [f"重合度至少要 {need_ratio:g}"] * few
    margin = {"value": round(depth - play, 3), "limit": need, "short_by": round(need - depth + play, 3), "unit": "mm"} if short else {
        "value": round(worst, 3), "limit": need_ratio, "short_by": round(need_ratio - worst, 3), "unit": "对齿"}
    return failed(iid, step.id, title, "mesh_shallow", f"{say}；{'，'.join(why)}", details, deps,
                  [advice("closer_axes", "把两根轴挪近，或者把齿顶做高", reprint=True)], evidence=proof, margin=margin)


def _travel(teeth: geom.Body, others: dict[str, geom.Body], way: int, reach: float) -> tuple[float, str | None]:
    """How far the teeth go along the axis before something stops them, and what."""
    best, by = reach, None
    for n, o in others.items():
        def meet(t):
            return bool(geom.common_pieces(o, teeth.shifted(0, 0, way * t)))
        t = 0.0
        while t < best:
            far = min(best, t + FLOAT_STEP)
            if meet(far):
                while far - t > FLOAT_TOL:
                    mid = (t + far) / 2
                    t, far = (t, mid) if meet(mid) else (mid, far)
                best, by = t, n
                break
            t = far
    return best, by


def _float_item(sess, gear: dict, step: Step, wheels, there: list[str], iid: str, title: str, deps: list[str]) -> Item:
    pkg = sess.pkg
    a, b, plane = wheels
    limit = pkg.rules["axial_float_max"]
    turning = [w for w in (a, b) if w.hole and (w.hole.fit in ("slip", "loose") or not w.held)]
    if not turning:
        return unchecked(iid, step.id, title, "说明里没有哪个齿轮是套在销上转的（axis_hole 指向一个滑配合的孔），窜多少没查", deps)
    reach, rows, adrift = max(3.0, limit + 1.0), [], []
    bodies = {n: geom.body(pkg.parts[n].shape) for n in there}
    for w in turning:
        box = w.shape.bounding_box()
        teeth = geom.body(bd.Compound(geom.common_pieces(w.shape, geom.cylinder_z(w.tip + 0.01, box.min.Z - 1, box.max.Z + 1, w.x, w.y))))
        others = {n: geom.body(geom.to_local(plane, pkg.parts[n].shape)) for n in there if n != w.part}
        already = [n for n, o in others.items() if geom.common_pieces(o, teeth)]
        free = {n: o for n, o in others.items() if n not in already}
        solid, sketch = ({n: o for n, o in free.items() if (pkg.parts[n].model == "schematic") == s} for s in (False, True))
        ways, by, least = [], [], 0.0
        for way in (1, -1):
            far, stop = _travel(teeth, solid, way, reach)
            maybe, n = _travel(teeth, sketch, way, min(reach, far) + MODEL_SLACK)         # a sketch may be so much nearer than it is drawn
            if n and maybe < far:
                far, stop = maybe, n
            ways.append(round(far, 3))
            by.append(stop)
            least += min(far, max(0.0, maybe - MODEL_SLACK)) if n else far
        axle = next(s.part for s in pkg.steps if s.action == "insert" and w.hole.id in s.raw["through"])
        with_it = fastened(pkg, {axle, *(pkg.holes[h].part for s in pkg.steps if s.part == axle and s.action == "insert" for h in s.raw["through"] if h != w.hole.id)}, bodies)
        adrift += [n for n in by if n and n not in with_it]
        rows.append({"part": w.part, "float_mm": round(sum(ways), 3), "least_mm": round(least, 3), "ways_mm": ways, "stopped_by": by, "overlaps_as_drawn": already})
    worst = max(rows, key=lambda r: r["float_mm"])
    free_end = None in worst["stopped_by"]
    details = {"float_mm": worst["float_mm"], "at_least": free_end, "limit_mm": limit, "wheels": rows}
    label = pkg.parts[worst["part"]].label
    say = f"{label} 有齿的那一段沿轴能窜 {worst['float_mm']:.2f} mm{'以上' if free_end else ''}（两头各 {worst['ways_mm'][0]:.2f}、{worst['ways_mm'][1]:.2f}）"
    # behind a hull there is only more room
    if worst["least_mm"] > limit + 0.01 and not worst["overlaps_as_drawn"] and not adrift:
        w = next(x for x in turning if x.part == worst["part"])

        def proof() -> Evidence:
            at = plane.from_local_coords(bd.Vector(w.x, w.y, w.shape.bounding_box().center().Z))
            return Evidence([w.part], [w.hole.id], [measured("float", "沿轴一共能窜", worst["float_mm"], at_least=free_end), *(measured(f"float_{k}", f"往{zh}能走", v) for k, zh, v in zip(("ahead", "back"), ("一头", "另一头"), worst["ways_mm"]))],
                            [design_limit(pkg, "axial_float_max", "<=", "float")], [anchor(at, f"沿轴能窜 {worst['float_mm']:.2f} mm", w.part, "float")])
        return failed(iid, step.id, title, "floats", f"{say}，最多 {limit:g} mm，齿会错开、翘起来", details, deps, [advice("spacer", "在空的那一头垫一片垫圈，或者把挡着的面做近", reprint=True)],
                      ["按别的件都不动算，只看有齿的那一段"], proof, {"value": worst["float_mm"], "limit": limit, "short_by": round(worst["float_mm"] - limit, 3), "unit": "mm"})
    vague = [n for r in rows for n in (*r["stopped_by"], *r["overlaps_as_drawn"]) if n and (n in r["overlaps_as_drawn"] or pkg.parts[n].model != "exact")]
    if adrift or vague or worst["float_mm"] > limit + 0.01:
        why = ([f"挡着它的 {'、'.join(dict.fromkeys(pkg.parts[n].label for n in adrift))} 没写怎么和它的轴固定在一起"] if adrift else []) + (
            [f"{'、'.join(dict.fromkeys(pkg.parts[n].label for n in vague))} 模型不准或按画的已经重叠，要对实物"] if vague else []) or ["旁边有示意模型，实物可能更近"]
        return Item(iid, step.id, title, UNCHECKED, f"未查：{say}，可{'；'.join(why)}", details, deps)
    return Item(iid, step.id, title, PASS, f"{say}，不超过 {limit:g} mm（按别的件都不动算）", details, deps)
