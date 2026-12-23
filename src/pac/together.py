"""Several sizes that are a guess, off at the same time.

Each size moves what `stackups` says goes along with it, and what is measured from that. Two parts come nearer only by the
sizes that move one of them and not the other. Tried are the ends of those, all combinations. That nothing happens in
between takes a proof: a plane that stays between the two whatever the sizes are.
"""
from __future__ import annotations

from itertools import combinations, product

import build123d as bd

from . import geom, motion
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, design_limit, dimension, engine_limit, measured
from .package import Package, Step
from .stackups import CLOSER, _gap, _slack, grown, sides, tied
from .stackups import at_action as put_there

MOST = 4        # sizes that count for one pair of parts: twice the work for every one more
TITLE = "几个估的尺寸一起偏会不会碰"


def at_action(pkg: Package) -> Step | None:
    """The last of the actions that put a part where a guess says. None: there are not two such sizes, or nobody said how far off any may be."""
    rows = pkg.stackups
    return max((put_there(pkg, s) for s in rows), key=pkg.steps.index) if len(rows) > 1 and any(s["dim"].range for s in rows) else None


def carried(rows: list[dict], along: list[set[str]]) -> list[set[str]] | None:
    """What each size moves, with what is measured from that, and so on. None: two are measured from one another."""
    def of(i: int, chain: tuple[int, ...]) -> set[str]:
        if i in chain:
            raise RecursionError
        return along[i].union(*(of(j, (*chain, i)) for j, s in enumerate(rows) if s["relative_to"] in along[i]))
    try:
        return [of(i, ()) for i in range(len(rows))]
    except RecursionError:
        return None


def _placed(pkg: Package, bodies: dict[str, geom.Body], split: list[tuple[set[str], set[str], set[str]]], moved: list[set[str]]) -> set[str]:
    """What is known, for every size, to move with it or not to. Not known is what rides on pins of both sides, though they are
    both moved by some other size: then it rides on all of that."""
    out, ties = set(pkg.parts), [t for lot in tied(pkg, bodies) for t in lot]
    for s, (_, stay, across), goes in zip(pkg.stackups, split, moved):
        if s["dim"].range:
            # held to what it is measured from, or measured from that, or the other way round
            more = [{o["relative_to"], *o["moves"]} for o in pkg.stackups if not goes & set(o["moves"])]
            out &= goes | across | grown(stay, [*(t for t in ties if not t & across), *more])
    return out


def _between(one: bd.Shape, other: bd.Shape, boxes: tuple[geom.Corners, geom.Corners], ends: list[tuple[bd.Vector, bd.Vector]], own: list[bd.Vector], now: float, target: float) -> bool:
    """Whether a plane keeps the two apart wherever the first is shifted to: by `target`, or by what the sizes measured
    between these two leave. `ends`: how far it is shifted at the ends, and how far of that by those sizes, which run along
    `own`. Shifts add up, so the ends say it all."""
    a, b = boxes
    mixed = any((v - u).length > motion.EPS for v, u in ends)

    def clear(n: bd.Vector, room: float) -> bool:
        """`room`: how far the other one is beyond the first along n, as drawn."""
        if room - max(v.dot(n) for v, _ in ends) >= target:
            return True
        if room - max(v.dot(n) for v, _ in ends) < -CLOSER or not own:
            return False
        # Straight across the plane, the two are as near as those sizes make them, and nothing else brings them nearer.
        return not mixed or (room >= now - motion.EPS and all(w.cross(n).length < motion.EPS for w in own) and all((v - u).dot(n) <= motion.EPS for v, u in ends))
    for k in range(3):
        n = bd.Vector(*(float(k == x) for x in range(3)))
        if clear(n, b[0][k] - a[1][k]) or clear(-n, a[0][k] - b[1][k]):
            return True
    _, p, q = geom.nearest(one, other)
    if (q - p).length < CLOSER:
        return False
    plane = bd.Plane(origin=(0, 0, 0), z_dir=q - p)
    c, d = (geom.to_local(plane, s).bounding_box() for s in (one, other))
    return clear(plane.z_dir, d.min.Z - c.max.Z)


def _adrift(pkg: Package, bodies: dict[str, geom.Body], moved: list[set[str]], placed: set[str], both: set[str], reach: list[float]) -> list[set[str]]:
    """Parts nobody said how they are held, in lots that are next to one another, where a lot could meet two things that do not
    move alike. Next to one of those only, a lot goes along with it. `both`: the screws that hold two sides, not counted."""
    def near(lot: set[str], others: set[str], far: float) -> set[str]:
        return {o for o in others if any(_gap(bodies[n].box, bodies[o].box) <= pkg.rules["min_gap"] + _slack(pkg, n, o) + far for n in lot)}
    alike: dict[tuple[bool, ...], set[str]] = {}
    for n in placed - both:
        alike.setdefault(tuple(n in x for x in moved), set()).add(n)
    left, out = set(bodies) - placed, []
    while left:
        lot = edge = {left.pop()}
        while edge:
            edge = near(edge, left, sum(reach))
            left -= edge
            lot = lot | edge
        if any(near(lot, alike[p], far) and near(lot, alike[q], far) for p, q in combinations(alike, 2) if (far := sum(r for r, x, y in zip(reach, p, q) if x != y))):
            out.append(lot)
    return out


def check(sess, step: Step) -> list[Item]:
    iid, pkg = "stackup.together", sess.pkg
    deps = [*pkg.installed_at_end(), "stackups", "limits", *(f"steps.{s.id}" for s in pkg.steps if s.action in ("insert", "state"))]
    return [guarded(iid, step.id, TITLE, deps, lambda: _item(pkg, step, iid, deps))]


def _item(pkg: Package, step: Step, iid: str, deps: list[str]) -> Item:
    if bad := _bad_parts(pkg, pkg.installed_at_end()):
        return unchecked(iid, step.id, TITLE, "；".join(bad), deps)
    rows, name = pkg.stackups, {n: p.label for n, p in pkg.parts.items()}
    bodies = {n: geom.body(p.shape) for n, p in pkg.parts.items()}
    split = [sides(pkg, s, bodies) for s in rows]
    if lost := [s["label"] for s, x in zip(rows, split) if x is None]:
        return unchecked(iid, step.id, TITLE, f"{'、'.join(lost)}：分不出谁跟着动", deps)
    moved = carried(rows, [x[0] for x in split])
    if moved is None:
        return unchecked(iid, step.id, TITLE, "有尺寸互相量，分不出谁跟着谁动", deps)
    placed = _placed(pkg, bodies, split, moved)
    ways = [bd.Vector(*s["dir"]).normalized() for s in rows]
    ends = [(s["dim"].lo - s["dim"].value, s["dim"].hi - s["dim"].value) if s["dim"].range else (0.0, 0.0) for s in rows]
    reach = [max(map(abs, e)) for e in ends]
    hits, doubts, count = [], [], 0
    if unsaid := [s["label"] for s in rows if not s["dim"].range]:
        doubts.append(f"{'、'.join(unsaid)} 没写误差范围，只按画的算")
    if plugs := [s.id for s in pkg.steps if s.action == "connect"]:
        doubts.append(f"第 {'、'.join(plugs)} 步插的插头和线占的地方没算")
    adrift = _adrift(pkg, bodies, moved, placed, set().union(*(x[2] for x in split)), reach)
    for lot in sorted(map(sorted, adrift)):
        doubts.append(f"{'、'.join(name[n] for n in lot[:3])}{f' 等 {len(lot)} 个件' if len(lot) > 3 else ''} 没写固定在哪一边，没参与比")
    for m, f in combinations(sorted(set().union(*(y for x in split for y in x))), 2):
        by = [i for i in range(len(rows)) if reach[i] and (m in moved[i]) != (f in moved[i])]
        if len(by) == 1 and {m, f} <= split[by[0]][0] | split[by[0]][1] or not by or any({m, f} & split[i][2] for i in by):
            continue        # looked at with that size alone, or none counts, or it holds both sides
        asked = pkg.rules["min_gap"] + _slack(pkg, m, f)
        if _gap(bodies[m].box, bodies[f].box) > asked + sum(reach[i] for i in by):
            continue
        if not {m, f} <= placed:        # each may be moved by a size of its own
            if not any({m, f} & lot for lot in adrift):
                doubts.append(f"{name[m]} 和 {name[f]} 没写是怎么连着的，{'、'.join(rows[i]['label'] for i in by)} 偏了会不会碰说不准")
            continue
        count += 1
        pair, labels = f"{name[m]} 和 {name[f]}", "、".join(rows[i]["label"] for i in by)
        if len(by) > MOST:
            doubts.append(f"{pair} 受 {len(by)} 个估的尺寸影响，组合太多没试")
            continue
        if geom.common_pieces(bodies[f], bodies[m]):
            doubts.append(f"{pair} 按画的已经重叠，没法比")
            continue
        one, other = pkg.parts[m].shape, pkg.parts[f].shape
        now = geom.distance(one, other)
        own = [i for i in by if {m, f} & set(rows[i]["moves"]) and rows[i]["relative_to"] in (m, f)]        # how near these two are is what those say

        def shift(c: tuple[float, ...], some: list[int]) -> bd.Vector:
            return sum((ways[i] * (d if m in moved[i] else -d) for i, d in zip(by, c) if i in some), bd.Vector())
        corners = [(c, shift(c, by), shift(c, own)) for c in product(*(ends[i] for i in by))]
        if _between(one, other, (bodies[m].box, bodies[f].box), [x[1:] for x in corners], [ways[i] for i in own], now, min(now, asked) - CLOSER):
            continue
        worst = None
        for c, v, u in corners:
            pieces = geom.common_pieces(bodies[f], bodies[m].shifted(*v))
            gap = -sum(abs(p.volume) for p in pieces) if pieces else geom.distance(one.moved(bd.Location(v)), other)
            least = geom.distance(one.moved(bd.Location(u)), other) if own and not pieces else now
            if (pieces or gap < min(now, least, asked) - CLOSER) and (worst is None or gap < worst["gap"]):
                worst = {"part": m, "beside": f, "gap": gap, "now": now, "pieces": pieces, "by": v, "sizes": {rows[i]["id"]: round(rows[i]["dim"].value + d, 3) for i, d in zip(by, c)}}
        if worst is None:
            doubts.append(f"{labels} 同时偏时，{pair} 只试了两头的 {len(corners)} 种组合，都不碰，中间会不会碰还证不出；先量准其中一个")
        elif pkg.parts[m].model == pkg.parts[f].model == "exact":
            hits.append(worst)
        else:
            doubts.append(f"{_told(pkg, worst)}，模型不准，要对实物")
    hits.sort(key=lambda r: r["gap"])
    details = {"sizes": {s["id"]: list(s["dim"].range or [s["dim"].value] * 2) for s in rows}, "pairs": count, "holds_both": sorted(set().union(*(x[2] for x in split))),
               "closer": [{"part": r["part"], "beside": r["beside"], "sizes_mm": r["sizes"], "gap_mm": None if r["pieces"] else round(r["gap"], 3), "gap_as_drawn_mm": round(r["now"], 3)} for r in hits]}
    more = f"；等 {len(doubts)} 处" if len(doubts) > 3 else ""
    if hits:
        return _failed(pkg, step, iid, deps, rows, hits, details, ["；".join(doubts[:3]) + more] if doubts else [])
    if doubts:
        return Item(iid, step.id, TITLE, UNCHECKED, f"未查：{'；'.join(doubts[:3])}{more}", details, deps)
    return Item(iid, step.id, TITLE, PASS, f"{'、'.join(s['label'] for s in rows)} 一起偏：" + (f"要合起来看的 {count} 对，取范围里任何值都有一个面隔开" if count else "没有哪两件要合起来看") + "；只跟一个尺寸有关的，看那个尺寸自己那一条；放进去的路按画的算", details, deps)


def _told(pkg: Package, r: dict) -> str:
    label = {s["id"]: s["label"] for s in pkg.stackups}
    at = "、".join(f"{label[k]} 取 {v:g}" for k, v in r["sizes"].items())
    return f"{at} 时 {pkg.parts[r['part']].label} 和 {pkg.parts[r['beside']].label} " + ("会撞上" if r["pieces"] else f"只剩 {r['gap']:.2f} mm（画的是 {r['now']:.2f}）")


def _failed(pkg: Package, step: Step, iid: str, deps: list[str], rows: list[dict], hits: list[dict], details: dict, open_: list[str]) -> Item:
    limit, r = pkg.rules["min_gap"], hits[0]
    value, m, f = max(r["gap"], 0.0), pkg.parts[r["part"]], pkg.parts[r["beside"]]

    def proof() -> Evidence:
        out = Evidence([f.name], [], [dimension(f"size_{k}", s["label"], s["dim"], f"stackups.{s['id']}") for k, s in enumerate(rows) if s["id"] in r["sizes"]], [], [])
        if r["pieces"]:
            out.measurements.append(measured("overlap", f"{m.label} 和 {f.label} 重叠", -r["gap"], "mm³"))
            out.limits.append(engine_limit("geom.VOLUME_EPS", of="overlap"))
            out.anchors.append(anchor(geom.inside_point(max(r["pieces"], key=lambda s: abs(s.volume))), f"在这里撞上 {f.label}", f.name, "overlap"))
        else:
            out.measurements.append(measured("gap", f"{m.label} 和 {f.label} 之间", value))
            out.limits.append(design_limit(pkg, "min_gap", ">=", "gap"))
            _, p, q = geom.nearest(m.shape.moved(bd.Location(r["by"])), f.shape)
            out.anchors.append(anchor(p, f"离 {f.label} 只剩 {value:.2f} mm", f.name, "gap", to=q))
        return out
    others = f"；另有 {len(hits) - 1} 对也不够" if len(hits) > 1 else ""
    labels = "、".join(s["label"] for s in rows if s["id"] in r["sizes"])
    return failed(iid, step.id, TITLE, "range_too_close", f"{_told(pkg, r)}{others}。至少要留 {limit:g} mm。各尺寸当作互不相关", details, deps,
                  [advice("measure_it", f"先量准 {labels} 中的一个，再查", reprint=False), advice("more_room", "把靠得近的地方让开，两头都留够", reprint=True)],
                  ["实际会不会碰，要看这几个尺寸到底是多少", *open_], proof,
                  {"value": value, "limit": limit, "short_by": round(limit - value, 3), "unit": "mm", "estimated_dim": labels, "measure": labels})
