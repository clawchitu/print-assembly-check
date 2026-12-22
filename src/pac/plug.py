"""Plugging in a cable (`connect`): whether the plug and the bend of its cable have room in front of the port.

How the plug is turned around its axis is not in the description. What is blocked is blocked for any turn: the round bar
that fits inside the plug does not go. What is clear is clear for any turn: the round bar around the plug goes. Behind the
plug there is only the cable, which is thinner and has to get out to some side.
"""
from __future__ import annotations

import math

import build123d as bd

from . import geom
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, measured, span
from .package import SOURCE_ZH, Package, Step
from .rough import KIND_ZH, MODEL_SLACK

SIZES = {"width": "宽", "height": "厚", "body_length": "长", "bend_room": "线弯要的长度"}
PORT_TOL = 0.1          # mm: the port must be this close to the part it is said to be on
CABLE = 1.0             # mm, estimated: half of the thinnest cable
WAY_OUT = 30.0          # mm, estimated: a cable that runs free for so long is out
START = 0.01            # mm in front of the port: what only touches it there is not in the way


def check_connect(sess, step: Step) -> list[Item]:
    iid, title = f"{step.id}.plug", "插头插不插得进：口前面直着的空够不够"
    spec = step.raw["plug"]
    deps = [*sess.pkg.installed_before(step.id), *(f"standard_parts.{spec}.{k}" for k in SIZES)]
    return [guarded(iid, step.id, title, deps, lambda: _plug_item(sess.pkg, step, iid, title, deps))]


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


def _gets_out(shapes: dict[str, bd.Shape], lo: float, hi: float) -> bool:
    """Whether a cable can leave straight on, or to a side somewhere where it bends."""
    ways = [bd.Pos(0, 0, hi) * geom.cylinder_z(CABLE, 0, WAY_OUT)]
    ways += [bd.Pos(0, 0, (lo + hi) / 2) * bd.Rot(0, 0, 30 * k) * bd.Rot(0, 90, 0) * geom.cylinder_z(CABLE, 0, WAY_OUT) for k in range(12)]
    return any(not any(geom.common_pieces(s, w) for s in shapes.values()) for w in ways)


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
    plane = geom.axis_plane(port["point"], port["dir"])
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
    if by and inner > off and room + off < lo - 0.01:
        spare = f"（口的位置按{SOURCE_ZH[port['source']]}，再差 {off:g} mm 也不够）" if off else ""

        def proof() -> Evidence:
            guessed = "、".join(zh for k, zh in (("body_length", "插头长度"), ("bend_room", "线弯")) if dims[k].source == "estimated")
            return Evidence([by], [], [measured("room", "口前面直着的空", room), span("needed", "插头和线弯一共要", lo, hi, "computed", f"standard_parts.{spec}")],
                            [computed_limit("room_needed", "口前面直着的空，至少", ">=", lo, "插头的长加线弯，都按最短的算", f"standard_parts.{spec}", of="room", guessed=guessed)],
                            [anchor(port["point"], "口在这里", to), anchor(plane.from_local_coords(at), f"{pkg.parts[by].label} 挡在这里", by, "room")])
        return failed(iid, sid, title, "blocked", f"{label} 插不进：口前面 {room:.2f} mm 就是 {pkg.parts[by].label}，最短的插头连线弯也要 {lo:.2f} mm{spare}", details, deps,
                      [advice("make_room", "在口前面开个缺口，或者把口转到朝外的一边", reprint=True), advice("angled_plug", "换弯头的插头，再按它的尺寸查", reprint=False)],
                      ["插头和线弯是按说明里最短的算的，手上这根要多长没量"] if any(dims[k].source == "estimated" for k in ("body_length", "bend_room")) else [], proof)
    # clear for any turn, any size said, and wherever a port or part that is not drawn as it is may be
    close = {}
    for n, s in shapes.items():
        more = off + (MODEL_SLACK if pkg.parts[n].model == "schematic" else 0.0)
        got = _room({n: s}, outer + more, hi + off)
        if got[1]:
            close[n] = got[0]
    if not close and not _gets_out(shapes, dims["body_length"].hi, hi):
        return Item(iid, sid, title, UNCHECKED, f"未查：插头放得下，可周围 {WAY_OUT:g} mm 以内线朝哪边都出不去，要看实物", details, deps)
    if not close:
        return Item(iid, sid, title, PASS, f"口前面直着空 {hi:.2f} mm 以上，最长的插头连线弯也放得下", details, deps)
    n = min(close, key=close.get)
    kind = f"（{KIND_ZH[pkg.parts[n].model]}）" if pkg.parts[n].model != "exact" else ""
    return Item(iid, sid, title, UNCHECKED, f"未查：口前面 {close[n]:.2f} mm 处旁边有 {pkg.parts[n].label}{kind}，插头连线弯要 {lo:.2f}–{hi:.2f} mm，放不放得下要量手上的插头、看插头怎么转",
                details | {"beside": [{"part": k, "room_mm": round(v, 3)} for k, v in sorted(close.items(), key=lambda x: x[1])]}, deps)
