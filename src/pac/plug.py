"""Plugging in a cable (`connect`): whether the plug and the bend of its cable have room in front of the port.

Without a width direction the turn about the axis is unknown. What is blocked is blocked for any turn: the round bar
that fits inside the plug does not go. What is clear is clear for any turn: the round bar around the plug goes. Behind the
plug there is only the cable, which is thinner and has to get out to some side.
"""
from __future__ import annotations

import math

import build123d as bd
from scipy.spatial import ConvexHull

from . import geom
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, measured, span
from .package import SOURCE_ZH, Package, Step
from .rough import KIND_ZH, MODEL_SLACK

SIZES = {"width": "宽", "height": "厚", "body_length": "长", "bend_room": "线弯要的长度"}
PORT_TOL = 0.1          # mm: the port must be this close to the part it is said to be on
CABLE = 1.0             # mm, estimated: half of the thinnest cable
WAYS = 12               # directions to a side that are tried, every 30 degrees
FINGER = 16.0           # mm, estimated: a finger or a thumb beside the plug, as thick as it is wide
PINCH = 10.0            # mm, estimated: how much of the end of the plug is taken hold of
DEEP = 50.0             # mm, estimated: so far down a thumb and a finger go, from where the hand gets thick
HAND = 45.0             # mm, estimated: half of a hand
TURNS = 12              # ways to take hold of it that are tried, every 15 degrees
START = 0.01            # mm in front of the port: what only touches it there is not in the way


def check_connect(sess, step: Step) -> list[Item]:
    iid, title = f"{step.id}.plug", "插头插不插得进：口前面放不放得下，外面进不进得来"
    spec = step.raw["plug"]
    deps = [*sess.pkg.installed_before(step.id), *(f"standard_parts.{spec}.{k}" for k in (*SIZES, "insert_length"))]
    it = guarded(iid, step.id, title, deps, lambda: _plug_item(sess.pkg, step, iid, title, deps))
    if it.status != PASS:                   # where it does not go, nobody asks for the hand
        return [it]
    iid, title, deps = f"{step.id}.plug_hand", "插的时候手或工具够不够得着", deps + ([f"tools.{step.raw['tool']}"] if step.raw.get("tool") else [])
    return [it, guarded(iid, step.id, title, deps, lambda: _hand_item(sess.pkg, step, it, iid, title, deps))]


def _hand_item(pkg: Package, step: Step, plug: Item, iid: str, title: str, deps: list[str]) -> Item:
    """Whether a thumb and a finger, or the two jaws of the tool that is named, get to the end of the plug from straight behind it. It is shown for a
    hand of a size nobody has measured and for a few ways to turn it, so it can be clear, and is never said to be impossible."""
    port, key = step.raw["port"], step.raw.get("tool")
    if plug.details["entry"] != "straight":
        return unchecked(iid, step.id, title, "插头要从旁边送到口前面，手跟不跟得过去、使不使得上劲没查，要拿实物试", deps)
    side, long_, who, thick, handle = FINGER, DEEP, "手指", HAND, None
    if key:
        who = pkg.tools[key].get("label", key)
        d, reach = (pkg.spec_dim(pkg.tools, key, k, f"tools.{key}") for k in ("diameter", "reach"))
        if lost := [(k, zh) for k, zh, x in (("diameter", "多粗", d), ("reach", "能伸多长", reach)) if x is None or not x.trusted]:
            return unchecked(iid, step.id, title, f"{who} {'、'.join(zh for _, zh in lost)}没写，或者是估的又没写误差范围", deps, [f"tools.{key}.{k}" for k, _ in lost])
        if pkg.tools[key].get("straight") is False:
            return unchecked(iid, step.id, title, f"{who} 写的不是直的，弯的那一截伸不伸得进没查，要拿实物试", deps, [f"tools.{key}.straight"])
        if (handle := pkg.spec_dim(pkg.tools, key, "handle_diameter", f"tools.{key}")) and not handle.trusted:
            return unchecked(iid, step.id, title, f"{who} 的手柄多粗是估的又没写误差范围", deps, [f"tools.{key}.handle_diameter"])
        side, long_ = max(d.hi, d.value), min(reach.lo, reach.value)
        thick = max(HAND, handle.hi / 2, handle.value / 2) if handle else HAND
    there = pkg.installed_before(step.id)
    plane = geom.axis_plane(port["point"], port["dir"])
    off = plug.details["port_may_be_off_mm"]
    dims = {k: pkg.spec_dim(pkg.standard, step.raw["plug"], k, "") for k in SIZES}
    more = {n: off + (MODEL_SLACK if pkg.parts[n].model == "schematic" else 0.0) for n in there}
    shapes = {n: geom.to_local(plane, pkg.parts[n].shape) for n in there}
    if pkg.parts[step.raw["to"]].model == "exact":
        shapes[step.raw["to"]] = geom.cut_below(shapes[step.raw["to"]], PORT_TOL)
    low, r = max(START, dims["body_length"].lo - PINCH), math.hypot(dims["width"].hi, dims["height"].hi) / 2
    thick = max(thick, r + side)            # the fingers come in there too
    known = "wide" in port and (w := plane.to_local_coords(bd.Vector(*port["wide"]) + plane.origin))
    turn = math.degrees(math.atan2(w.Y, w.X) if known else math.atan2(*reversed(_sideways(plane, True)[0])))
    end, far = low + long_, max(low + long_, *(s.bounding_box().max.Z for s in shapes.values())) + 1 + max(more.values())
    near = {n: [p.bounding_box().max.Z for p in geom.common_pieces(s, geom.cylinder_z(r + side + more[n], max(START, low - more[n]), far), keep_small=True)] for n, s in shapes.items()}
    details = {"by": key or "hand", "from_mm": round(low, 3), "beside": {n: round(max(z), 3) for n, z in near.items() if z}}

    def stopped(shape_for) -> list[str]:
        made = {m: shape_for(m) for m in set(more.values())}
        return [n for n, s in shapes.items() if geom.common_pieces(s, made[more[n]], keep_small=True)]

    def jaws(k: int, m: float) -> bd.Shape:
        z0 = max(START, low - m)
        return bd.Rot(0, 0, turn + 180 * k / TURNS) * bd.Pos(0, 0, (z0 + end) / 2) * bd.Box(2 * (r + side + m), side + 2 * m, end - z0)
    behind = stopped(lambda m: geom.cylinder_z(thick + m, end - m, far))
    beside = None               # what is in the way of the fingers, held the way where the fewest parts are
    for k in range(TURNS):
        found = stopped(lambda m, k=k: jaws(k, m))
        beside = found if beside is None or len(found) < len(beside) else beside
        if not beside:
            break
    if not beside and not behind:
        grip = max(handle.hi, handle.value) if handle else 0.0
        guess = (f"；手柄按 {grip:g} mm 粗算" if grip > 2 * HAND else f"；手按 {2 * HAND:g} mm 粗算，是估的") if key else f"；手指按 {FINGER:g} mm 粗、伸进去 {DEEP - PINCH:g} mm、手按 {2 * HAND:g} mm 粗算，都是估的"
        return Item(iid, step.id, title, PASS, f"{who}能从插头正后面伸到它尾巴两侧，外面也放得下手{guess}。捏不捏得住、使多大劲没查", details, deps)

    def names(them: list[str]) -> str:
        return "、".join(pkg.parts[n].label for n in them[:3]) + (" 等" if len(them) > 3 else "")
    where = [f"插头旁边要伸{who}的地方有 {names(beside)}"] if beside else []
    where += [f"离口 {end:.0f} mm 以外要放手的地方有 {names(behind)}"] if behind else []
    return Item(iid, step.id, title, UNCHECKED, f"未查：{'；'.join(where)}，{who}够不够得着没查。" + (f"换细一点、长一点{'、手柄小一点' if handle else ''}的工具再查，或者拿实物试" if key else "用镊子、尖嘴钳的，写上用什么工具就按它查；用手的拿实物试"),
                details | {"fields": [f"tools.{key}.{k}" for k in ("diameter", "reach", *(["handle_diameter"] if handle else []))] if key else [f"steps.{step.id}.tool"]}, deps)


def _room(shapes: dict[str, bd.Shape], r: float, reach: float) -> tuple[float, str | None, bd.Vector | None]:
    """How far a round bar can stand out from the port: (mm, what is in its way there, a point of that)."""
    best = (reach, None, None)
    for n, s in shapes.items():
        for piece in geom.common_pieces(s, geom.cylinder_z(r, START, reach)):
            low = piece.bounding_box().min.Z
            if low < best[0]:
                best = (0.0 if low <= START + 1e-6 else low, n, min((v.center() for v in piece.vertices()), key=lambda p: p.Z, default=geom.inside_point(piece)))
    return best


def _blocks(shapes: dict[str, bd.Shape], r: float, body: float, reach: float) -> tuple[float, str | None, bd.Vector | None]:
    """The first that is in the way of a bar of the plug, or of the cable behind it."""
    first = _room(shapes, r, body)
    return first if first[1] or reach <= body else _room(shapes, min(r, CABLE), reach)


def _sideways(plane: bd.Plane, known: bool) -> list[tuple[float, float]]:
    """Ways to a side, all round the axis. When it is said how the plug is turned, the first is along a world axis (as near
    as can be), so that a port that looks along one is tried straight up, down and to both sides all the same."""
    if not known:
        return [(math.cos(2 * math.pi * k / WAYS), math.sin(2 * math.pi * k / WAYS)) for k in range(WAYS)]
    axis = min((bd.Vector(1, 0, 0), bd.Vector(0, 1, 0), bd.Vector(0, 0, 1)), key=lambda v: round(abs(v.dot(plane.z_dir)), 9))
    first = math.atan2(axis.dot(plane.y_dir), axis.dot(plane.x_dir))
    return [(math.cos(first + 2 * math.pi * k / WAYS), math.sin(first + 2 * math.pi * k / WAYS)) for k in range(WAYS)]


def _swept(half: tuple[float, float] | None, radius: float, way: tuple[float, float], reach: float, low: float, high: float) -> bd.Shape:
    """What the plug takes up on its way in from a side: all of the turned rectangle, or of the round bar around it."""
    if half is None:
        box = bd.Pos(reach / 2, 0, (low + high) / 2) * bd.Box(reach, 2 * radius, high - low)
        return bd.Rot(0, 0, math.degrees(math.atan2(way[1], way[0]))) * box + geom.cylinder_z(radius, low, high)
    corners = [(sx * half[0] + t * way[0], sy * half[1] + t * way[1]) for sx in (-1, 1) for sy in (-1, 1) for t in (0.0, reach)]
    outline = [corners[k] for k in ConvexHull(corners).vertices]
    return bd.Pos(0, 0, low) * bd.extrude(bd.Polygon(*outline, align=None), high - low, dir=(0, 0, 1))


def _access(shapes: dict[str, bd.Shape], more: dict[str, float], plane: bd.Plane, size: tuple[float, float], body: float, bend: float, known: bool, depth: float | None) -> tuple[str | None, bool]:
    """How the plug gets in from outside of all parts ("straight", "side" or None), and whether its cable gets out. From a
    side it comes to in front of the port, backed off by the `depth` that goes in, with all of its cable's bend behind it, and then goes in (up to
    `body + bend` is known to be clear); without that depth nobody can tell. `more`: how much nearer a part may be."""
    radius = math.hypot(*size) / 2
    bounds = [s.bounding_box() for s in shapes.values()]
    far = max(body + bend + (depth or 0), *(b.max.Z for b in bounds)) + 1 + max(more.values())
    reach = max(math.hypot(x, y) for b in bounds for x in (b.min.X, b.max.X) for y in (b.min.Y, b.max.Y)) + radius + 1 + max(more.values())

    def clear(shape_for) -> bool:
        made = {m: shape_for(m) for m in set(more.values())}
        return not any(geom.common_pieces(s, made[more[n]], keep_small=True) for n, s in shapes.items())

    def half(m: float) -> tuple[float, float] | None:
        return (size[0] / 2 + m, size[1] / 2 + m) if known else None

    def cable_to(way: tuple[float, float], m: float) -> bd.Shape:
        return bd.Plane(origin=(0, 0, body + bend / 2), z_dir=(*way, 0)).from_local_coords(geom.cylinder_z(CABLE + m, 0, reach))

    def ahead(m: float) -> bd.Shape:
        return bd.Pos(0, 0, (START + far) / 2) * bd.Box(2 * half(m)[0], 2 * half(m)[1], far - START) if known else geom.cylinder_z(radius + m, START, far)
    ways = _sideways(plane, known)
    cable = clear(lambda m: geom.cylinder_z(CABLE + m, body, far)) or any(clear(lambda m, w=w: cable_to(w, m)) for w in ways)
    if clear(ahead):
        return "straight", cable
    side = depth is not None and any(clear(lambda m, w=w: _swept(half(m), radius + m, w, reach, START, depth + body + bend + m)) for w in ways)
    return "side" if side else None, cable


def _plug_item(pkg: Package, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    sid, port, to, spec = step.id, step.raw["port"], step.raw["to"], step.raw["plug"]
    there = pkg.installed_before(sid)
    if bad := _bad_parts(pkg, there):
        return unchecked(iid, sid, title, "；".join(bad), deps)
    dims = {k: pkg.spec_dim(pkg.standard, spec, k, f"standard_parts.{spec}") for k in SIZES}
    if lost := [zh for k, zh in SIZES.items() if dims[k] is None]:
        return unchecked(iid, sid, title, f"没写插头的{'、'.join(lost)}", deps, [f"standard_parts.{spec}"])
    if guess := [zh for k, zh in SIZES.items() if not dims[k].trusted]:
        return unchecked(iid, sid, title, f"插头的{'、'.join(guess)}是估的又没写误差范围，要量", deps)
    if port["source"] == "estimated":
        return unchecked(iid, sid, title, f"{pkg.parts[to].label} 的口在哪、朝哪边是估的，要看实物", deps)
    broad, flat = sorted((dims["width"], dims["height"]), key=lambda d: (d.hi, d.lo), reverse=True)
    known = "wide" in port and broad.lo >= flat.hi           # else it is not clear which of the two is the wide side
    plane = geom.axis_plane(port["point"], port["dir"])
    if known:
        wide = bd.Vector(*port["wide"]).normalized()
        plane = bd.Plane(origin=plane.origin, x_dir=wide - plane.z_dir * wide.dot(plane.z_dir), z_dir=plane.z_dir)
    rough = pkg.parts[to].model != "exact"
    off = MODEL_SLACK if rough else 0.0           # the port itself may be this far from where it is said to be
    away = pkg.parts[to].shape.distance_to(bd.Vector(*port["point"]))
    if away > off + PORT_TOL:
        return unchecked(iid, sid, title, f"说明写的口离 {pkg.parts[to].label} 的模型 {away:.2f} mm，位置对不上", deps)
    shapes = {n: geom.to_local(plane, pkg.parts[n].shape) for n in there}
    lo, hi = (sum(getattr(dims[k], end) for k in ("body_length", "bend_room")) for end in ("lo", "hi"))
    inner = min(dims["width"].lo, dims["height"].lo) / 2
    outer = math.hypot(dims["width"].hi, dims["height"].hi) / 2
    reach = hi + off + 1.0
    exact = {n: s for n, s in shapes.items() if pkg.parts[n].model == "exact"}
    if not rough:       # the port may be written a hair inside the face it is in
        own = [p.bounding_box() for p in geom.common_pieces(shapes[to], geom.cylinder_z(min(inner, CABLE), 0, reach))]
        if any(b.min.Z <= PORT_TOL < b.max.Z for b in own):
            return unchecked(iid, sid, title, f"口前面就是 {pkg.parts[to].label} 自己，口的位置或 dir（插进去的方向）写反了", deps)
        exact[to] = shapes[to] = geom.cut_below(shapes[to], PORT_TOL)
    short = dims["body_length"].lo
    room, by, at = _blocks(exact, max(inner - off, CABLE), short, reach)
    label = pkg.standard[spec].get("label", spec)
    details = {"room_mm": round(room, 3), "at_least": by is None, "needed_mm": [round(lo, 3), round(hi, 3)], "blocked_by": by, "plug": spec, "to": to,
               "port_source": port["source"], "port_may_be_off_mm": off}
    ahead, beside = by is not None and room + off < lo - 0.01, False           # beside: only the wide side is met
    if known and not rough and short > PORT_TOL + 2 * START:
        # what a plug of this size takes up however round its corners are; the port may be PORT_TOL off
        end = short - PORT_TOL
        r, half = max(flat.lo / 2 - PORT_TOL, 0.01), (broad.lo - flat.lo) / 2
        core = geom.cylinder_z(r, START, end, half) + geom.cylinder_z(r, START, end, -half) + bd.Pos(0, 0, (START + end) / 2) * bd.Box(2 * half + 1e-6, 2 * r, end - START)
        for n, s in exact.items():
            for piece in geom.common_pieces(s, core):
                if (low := piece.bounding_box().min.Z) < room - 2 * START:
                    room, by, at, beside = 0.0 if low <= 2 * START else low, n, geom.inside_point(piece), not ahead
                    details.update(room_mm=round(room, 3), blocked_by=n, at_least=False)
    if by and inner > off and room + off < lo - 0.01:
        spare = f"（口的位置按{SOURCE_ZH[port['source']]}，再差 {off:g} mm 也不够）" if off else ""

        def proof() -> Evidence:
            guessed = "、".join(zh for k, zh in (("body_length", "插头长度"), ("bend_room", "线弯")) if dims[k].source == "estimated")
            return Evidence([by], [], [measured("room", "口前面直着的空", room), span("needed", "插头的长" if beside else "插头和线弯一共要", *((dims["body_length"].lo, dims["body_length"].hi) if beside else (lo, hi)), "computed", f"standard_parts.{spec}")],
                            [computed_limit("room_needed", "口前面直着的空，至少", ">=", short if beside else lo, "插头的长，按最短的算" if beside else "插头的长加线弯，都按最短的算", f"standard_parts.{spec}", of="room", guessed=guessed)],
                            [anchor(port["point"], "口在这里", to), anchor(plane.from_local_coords(at), f"{pkg.parts[by].label} 挡在这里", by, "room")])
        said = (f"口前面 {room:.2f} mm 处，插头长的那条边（最窄也有 {broad.lo:g} mm）碰到旁边的 {pkg.parts[by].label}" if beside else
                f"口前面 {room:.2f} mm 就是 {pkg.parts[by].label}，最短的插头连线弯也要 {lo:.2f} mm{spare}")
        ways = [advice("make_room", "把旁边挡着的开宽，或者把口转个方向", reprint=True)] if beside else [
            advice("make_room", "在口前面开个缺口，或者把口转到朝外的一边", reprint=True), advice("angled_plug", "换弯头的插头，再按它的尺寸查", reprint=False)]
        return failed(iid, sid, title, "blocked", f"{label} 插不进：{said}", details, deps, ways,
                      ["插头和线弯是按说明里最短的算的，手上这根要多长没量"] if any(dims[k].source == "estimated" for k in ("body_length", "bend_room")) else [], proof)
    # clear for any turn, any size said, and wherever a port or part that is not drawn as it is may be
    close, nearer = {}, {n: off + (MODEL_SLACK if pkg.parts[n].model == "schematic" else 0.0) for n in shapes}
    for n, s in shapes.items():
        more = nearer[n]
        if known:
            core = bd.Pos(0, 0, (START + hi + off) / 2) * bd.Box(broad.hi + 2 * more, flat.hi + 2 * more, hi + off - START)
        else:
            core = geom.cylinder_z(outer + more, START, hi + off)
        if both := geom.common_pieces(s, core, keep_small=True):
            close[n] = min(p.bounding_box().min.Z for p in both)
    if not close:
        depth = pkg.spec_dim(pkg.standard, spec, "insert_length", f"standard_parts.{spec}")          # how much of it goes into the port
        back = depth.hi if depth and depth.trusted else None
        entry, cable = _access(shapes, nearer, plane, (broad.hi, flat.hi), dims["body_length"].hi, dims["bend_room"].hi, known, back)
        details.update(entry=entry, cable_clear=cable, depth_mm=back)
        if not entry or not cable:
            why = [] if entry else [f"从外面送不到口前面：直着被挡住，从旁边送要连线弯一共空 {hi + back:.2f} mm，试过的方向都不够"] if back is not None else [
                "直着送不进来；要从旁边送，得知道插头插进口里的那一截多长，" + ("那是估的又没写误差范围" if depth else "说明里没写")]
            return Item(iid, sid, title, UNCHECKED, f"未查：插头插上以后放得下，可{'；'.join(why + ['线按试过的方向出不去'] * (not cable))}，要核对开口和装配顺序",
                        details | ({"fields": [f"standard_parts.{spec}.insert_length"]} if not entry and back is None else {}), deps)
        how = "插头能直着从外面送进来" if entry == "straight" else "插头能从旁边送到口前面再插进去"
        return Item(iid, sid, title, PASS, f"口前面直着空 {hi:.2f} mm 以上，{how}，线也有出口", details, deps)
    n = min(close, key=close.get)
    kind = f"（{KIND_ZH[pkg.parts[n].model]}）" if pkg.parts[n].model != "exact" else ""
    return Item(iid, sid, title, UNCHECKED, f"未查：口前面 {close[n]:.2f} mm 处旁边有 {pkg.parts[n].label}{kind}，插头连线弯要 {lo:.2f}–{hi:.2f} mm，放不放得下要量手上的插头{'' if known else '、看插头怎么转'}",
                details | {"beside": [{"part": k, "room_mm": round(v, 3)} for k, v in sorted(close.items(), key=lambda x: x[1])]}, deps)
