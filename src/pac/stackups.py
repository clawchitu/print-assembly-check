"""A size that is a guess and decides where parts are: what happens from one end of its range to the other.

What sits on it moves along: everything that screws and tight pins tie to the part it moves. Everything tied to the part
it is measured from stays. What is tied to neither goes with one of them, and nobody said with which.
"""
from __future__ import annotations

import math

import build123d as bd

from . import geom, motion
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, design_limit, dimension, engine_limit, measured
from .package import Package, Step
from .rough import MODEL_SLACK

GRIPS = ("thread", "self_tap", "heat_set", "tight")      # a hole of these holds the pin or screw along its axis
CLAMPS = ("thread", "self_tap")                          # and one of these pulls its head onto all it goes through
PRESS = 0.02            # mm: a screw pushed this much further runs into what its head sits on
STEP = 0.2              # mm between the sizes that are tried, where parts are close
CLOSER = 0.01           # mm: less than this is no change
WORK = 400              # distances measured at most, to show that a pair gets no nearer on the way


def at_action(pkg: Package, stack: dict) -> Step:
    """The action that puts the part in place whose place is a guess."""
    return pkg.first_with(stack["moves"][:1])


def pressed(pkg: Package, step: Step, bodies: dict[str, geom.Body]) -> set[str]:
    """What the head of a screw (or a washer under it) sits on, though the screw goes through no hole of it that is in the
    description: a long slot, say."""
    way, first = bd.Vector(*step.raw["axis"]["dir"]).normalized(), bd.Vector(*pkg.holes[step.raw["through"][0]].start)
    out = set()
    for n in pkg.installed_before(step.id):
        for m in step.brings:
            at = bodies[m].shifted(*(way * PRESS))
            if at.near(bodies[n]) and not geom.common_pieces(bodies[n], bodies[m]) and any((geom.inside_point(p) - first).dot(way) < 0 for p in geom.common_pieces(bodies[n], at)):
                out.add(n)
    return out


def grown(start: set[str], ties: list[set[str]]) -> set[str]:
    out, before = set(start), None
    while out != before:
        before = set(out)
        for t in ties:
            if t & out:
                out |= t
    return out


def _tie(pkg: Package, step: Step, bodies: dict[str, geom.Body] | None) -> tuple[set[str], list[tuple[str, str]]]:
    """(what an insert ties together, what only turns or slides on it)."""
    fits = [(pkg.holes[h].part, pkg.holes[h].fit) for h in step.raw["through"]]
    clamps = any(f in CLAMPS for _, f in fits)
    held = {n for n, f in fits if clamps or f in GRIPS} | (pressed(pkg, step, bodies) if clamps and bodies else set())
    return held | set(step.brings), [(step.part, n) for n, _ in fits if n not in held]


def tied(pkg: Package, bodies: dict[str, geom.Body] | None = None) -> tuple[list[set[str]], list[set[str]]]:
    """(what was there together from the start, what screws and tight pins tie together). Without bodies only what the
    description says counts, not what a head happens to sit on."""
    return [set(s.installed) for s in pkg.steps if s.action == "state"], [_tie(pkg, s, bodies)[0] for s in pkg.steps if s.action == "insert"]


def sides(pkg: Package, stack: dict, bodies: dict[str, geom.Body]) -> tuple[set[str], set[str], set[str]] | None:
    """(what moves, what stays, the pins and screws that hold the two together). None: they are tied another way round too."""
    moves, base = set(stack["moves"]), stack["relative_to"]
    ties, rides, across = [set(s.installed) for s in pkg.steps if s.action == "state"], [], set()
    for s in pkg.steps:
        if s.action != "insert":
            continue
        held, on_it = _tie(pkg, s, bodies)
        if base in held and held & moves:
            across |= set(s.brings)
            continue
        ties.append(held)
        rides += on_it
    along, stay = grown(moves, ties), grown({base}, ties)
    if along & stay:
        return None
    # What only turns on a pin stays where the pin is. On pins of both sides, or on what is itself on both: nobody said with which.
    left = {n for pair in rides for n in pair} - along - stay - across
    while left:
        lot = grown({left.pop()}, [*ties, *({p, n} for p, n in rides if not {p, n} & (along | stay | across))])
        left -= lot
        meets = {n for pair in rides if set(pair) & lot for n in pair} - lot
        if not meets & across:
            if meets & along and not meets & stay:
                along |= lot
            elif meets & stay and not meets & along:
                stay |= lot
    return along, stay, across


def check_stackup(sess, stack: dict, step: Step) -> list[Item]:
    iid, title = f"stackup.{stack['id']}", f"估的尺寸走到两头会不会碰：{stack['label']}"
    deps = [*sess.pkg.installed_at_end(), "stackups", "limits", *(f"steps.{s.id}" for s in sess.pkg.steps if s.action in ("insert", "state"))]
    return [guarded(iid, step.id, title, deps, lambda: _stackup_item(sess.pkg, stack, step, iid, title, deps))]


def _gap(p: geom.Corners, q: geom.Corners) -> float:
    return max(max(p[0][i] - q[1][i], q[0][i] - p[1][i]) for i in range(3))


def _slack(pkg: Package, *parts: str) -> float:
    """How much nearer two parts may be than they are drawn. (A hull is never too small.)"""
    return MODEL_SLACK if any(pkg.parts[n].model == "schematic" for n in parts) else 0.0


def _untied(pkg: Package, along: set[str], stay: set[str], across: set[str], bodies: dict[str, geom.Body], near: float) -> set[str]:
    """What is tied to neither side and next to both, itself or through others like it: one of the two it could meet."""
    left, out = {n for n in pkg.parts if n not in along | stay | across}, set()
    while left:
        lot, edge = set(), {left.pop()}
        while edge:
            n = edge.pop()
            lot.add(n)
            new = {o for o in left if _gap(bodies[n].box, bodies[o].box) <= near + _slack(pkg, n, o)}
            left -= new
            edge |= new
        if all(any(_gap(bodies[n].box, bodies[m].box) <= near + _slack(pkg, n, m) for n in lot for m in side) for side in (along, stay)):
            out |= lot
    return out


def _worst(pkg: Package, m: str, f: str, bodies: dict[str, geom.Body], way: bd.Vector, end: float, enough: float) -> tuple[float, float, list[bd.Solid], str]:
    """Between the size as drawn and one end of its range: (least gap, how far moved there, what they have in common, what
    is not shown to be clear)."""
    best, t, shown = (math.inf, 0.0, []), abs(end), True
    side = math.copysign(1.0, end)
    while t > 0:            # from the end inwards; nothing comes nearer than it moves
        by = way * (side * t)
        if pieces := geom.common_pieces(bodies[f], bodies[m].shifted(*by)):
            return 0.0, side * t, pieces, ""
        gap = geom.distance(pkg.parts[m].shape.moved(bd.Location(by)), pkg.parts[f].shape)
        if gap < best[0] - 1e-6:
            best = (gap, side * t, [])
        shown &= gap >= min(STEP, t)            # else something thin may be in between
        t -= max(STEP, gap - enough)
    if shown:
        return *best, ""
    plane = geom.axis_plane((0, 0, 0), tuple(way))      # there the way runs towards -Z
    one, other = (motion.Part(geom.to_local(plane, pkg.parts[n].shape)) for n in (m, f))
    found = motion.travel(one, other, pkg.parts[f].label, 0.0, -end)
    if found.pieces:
        return 0.0, -found.at, geom.common_pieces(bodies[f], bodies[m].shifted(*(way * -found.at))) or found.pieces, ""
    return *best, found.reason


def _nearer(pkg: Package, m: str, f: str, way: bd.Vector, end: float, target: float) -> tuple[float, float, str] | None:
    """`target` is there at both ends. None: all the way too. Else (gap, how far moved, what is not shown).
    Two points that come nearer than that are, at the same height along the way, no further apart; so parts with that much
    room to the sides wherever they pass each other have it everywhere, or it was missing at an end already."""
    plane = geom.axis_plane((0, 0, 0), tuple(way))      # there the way runs towards -Z
    one, other = (motion.Part(geom.to_local(plane, pkg.parts[n].shape)) for n in (m, f))
    found = motion.travel(one, other, pkg.parts[f].label, 0.0, -end, gap=target, budget=WORK)
    if found.status == PASS:
        return None
    if found.at is not None:
        t = min(max(-found.at / end, 0.0), 1.0) * end
        for _ in range(2):          # there, and where the two points that are nearest there pass each other
            gap, p, q = geom.nearest(pkg.parts[m].shape.moved(bd.Location(way * t)), pkg.parts[f].shape)
            if gap < target:
                return gap, t, ""
            t = min(max((t + (q - p).dot(way)) / end, 0.0), 1.0) * end
    return math.inf, 0.0, f"{pkg.parts[f].label} 挪动途中会不会比画的更近，证不出"


def _stackup_item(pkg: Package, stack: dict, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    dim, limit, label = stack["dim"], pkg.rules["min_gap"], stack["label"]
    if dim.range is None:
        return unchecked(iid, step.id, title, f"{label} 是 {dim.describe()}，没写误差范围，两头会怎样算不出，要量", deps)
    if bad := _bad_parts(pkg, pkg.installed_at_end()):
        return unchecked(iid, step.id, title, "；".join(bad), deps)
    bodies = {n: geom.body(p.shape) for n, p in pkg.parts.items()}
    found = sides(pkg, stack, bodies)
    if found is None:
        return unchecked(iid, step.id, title, f"{label}：跟着动的件又从别处固定回了 {pkg.parts[stack['relative_to']].label}，分不出谁动谁不动", deps)
    along, stay, across = found
    way = bd.Vector(*stack["dir"]).normalized()
    ends = {"low": dim.lo - dim.value, "high": dim.hi - dim.value}
    far = max(abs(d) for d in ends.values())
    loose, already = _untied(pkg, along, stay, across, bodies, limit + far), []
    rows, open_ = [], []
    for m in sorted(along):
        for f in sorted(stay):
            asked = limit + _slack(pkg, m, f)
            if _gap(bodies[m].box, bodies[f].box) > asked + far:
                continue
            own = m in stack["moves"] and f == stack["relative_to"]          # how near these two are is what the size says
            if geom.common_pieces(bodies[f], bodies[m]):
                already.append((m, f))
                continue
            now = geom.distance(pkg.parts[m].shape, pkg.parts[f].shape)
            for end, d in ends.items():
                gap, moved, pieces, why = _worst(pkg, m, f, bodies, way, d, asked) if d else (now, 0.0, [], "")
                target = min(now, asked) - CLOSER
                # Of two places tried next to each other one is at most half a step away; so far nothing can have come nearer.
                if d and not own and not pieces and not why and target > 0 and target <= gap and min(now, gap) < target + STEP / 2:
                    if nearer := _nearer(pkg, m, f, way, d, target):
                        gap, moved, why = nearer
                open_ += [f"{pkg.parts[m].label} 和 {why}"] if why else []
                if pieces or gap < min(now, asked) - CLOSER and not own:
                    rows.append({"part": m, "beside": f, "end": end, "size_mm": round(dim.value + moved, 3), "gap_mm": None if pieces else round(gap, 3), "gap_as_drawn_mm": round(now, 3),
                                 "overlap_mm3": round(sum(abs(p.volume) for p in pieces), 4), "exact": pkg.parts[m].model == pkg.parts[f].model == "exact", "_at": pieces})
    rows.sort(key=lambda r: (r["gap_mm"] is not None, r["gap_mm"] or 0.0, -r["overlap_mm3"]))
    sure, vague = [r for r in rows if r["exact"]], [r for r in rows if not r["exact"]]
    hits, tight = [r for r in sure if r["gap_mm"] is None], [r for r in sure if r["gap_mm"] is not None]
    details = {"size_mm": dim.value, "range_mm": list(dim.range), "worst_gap_mm": tight[0]["gap_mm"] if tight else None, "asked_mm": limit, "moves_along": sorted(along),
               "holds_both": sorted(across), "tied_to_neither": sorted(loose), "overlap_as_drawn": [list(p) for p in already], "closer": [{k: v for k, v in r.items() if k != "_at"} for r in rows]}

    def told(r: dict) -> str:
        pair = f"{pkg.parts[r['part']].label} 和 {pkg.parts[r['beside']].label}"
        return f"{r['size_mm']:g} 时 {pair} " + ("会撞上" if r["gap_mm"] is None else f"只剩 {r['gap_mm']:.2f} mm（画的是 {r['gap_as_drawn_mm']:.2f}）")
    rest = f"{'、'.join(pkg.parts[n].label for n in sorted(loose)[:3])}{f' 等 {len(loose)} 个件' if len(loose) > 3 else ''} 没写固定在哪一边，没参与比" if loose else ""
    if sure:
        first = [x[0] for x in (hits, tight) if x]
        worst = first[0]

        def proof() -> Evidence:
            out = Evidence([r["beside"] for r in first], [], [dimension("size", label, dim, f"stackups.{stack['id']}")], [], [])
            for r in first:
                m, f = pkg.parts[r["part"]], pkg.parts[r["beside"]]
                if r["gap_mm"] is None:
                    out.measurements.append(measured("overlap", f"{r['size_mm']:g} 时 {m.label} 和 {f.label} 重叠", r["overlap_mm3"], "mm³"))
                    out.limits.append(engine_limit("geom.VOLUME_EPS", of="overlap"))
                    out.anchors.append(anchor(geom.inside_point(max(r["_at"], key=lambda s: abs(s.volume))), f"{r['size_mm']:g} 时在这里撞上 {f.label}", f.name, "overlap"))
                else:
                    out.measurements.append(measured("gap", f"{r['size_mm']:g} 时 {m.label} 和 {f.label} 之间", r["gap_mm"]))
                    out.limits.append(design_limit(pkg, "min_gap", ">=", "gap"))
                    p, q = m.shape.moved(bd.Location(way * (r["size_mm"] - dim.value))).closest_points(f.shape)
                    out.anchors.append(anchor(p, f"{r['size_mm']:g} 时离 {f.label} 只剩 {r['gap_mm']:.2f} mm", f.name, "gap", to=q))
            return out
        value = worst["gap_mm"] or 0.0
        return failed(iid, step.id, title, "range_too_close", f"{label} 可能是 {dim.lo:g}–{dim.hi:g}：" + "；".join(map(told, first)) + f"。至少要留 {limit:g} mm", details, deps,
                      [advice("measure_it", f"先把 {label} 量准，再按量到的改", reprint=False), advice("more_room", "把靠得近的地方让开，两头都留够", reprint=True)],
                      [f"实际会不会碰，要看 {label} 到底是多少"] + ([rest] if rest else []), proof,
                      {"value": value, "limit": limit, "short_by": round(limit - value, 3), "unit": "mm", "estimated_dim": label, "measure": label})
    plugs = [s.id for s in pkg.steps if s.action == "connect"]
    if vague or loose or already or plugs or open_:
        why = open_[:3] + [f"{told(r)}，模型不准，要对实物" for r in vague[:3]] + ([f"等 {len(vague)} 处"] if len(vague) > 3 else []) + ([rest] if rest else [])
        why += [f"{pkg.parts[m].label} 和 {pkg.parts[f].label} 按画的已经重叠，没法比" for m, f in already[:3]] + ([f"第 {'、'.join(plugs)} 步插的插头和线占的地方没算"] if plugs else [])
        return Item(iid, step.id, title, UNCHECKED, f"未查：{'；'.join(why)}", details, deps)
    return Item(iid, step.id, title, PASS, f"{label} 从 {dim.lo:g} 到 {dim.hi:g} 都不碰，也没有比画的更近、又不到 {limit:g} mm 的地方；别的估的尺寸、放进去的路都按画的算", details, deps)
