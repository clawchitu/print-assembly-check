"""Is the screw too long: how far its tip could still go on before it meets something.

Along the axis, not the shortest distance: what a screw that is too long does is to run into what is ahead of it.
"""
from __future__ import annotations

import math

import build123d as bd

from . import geom
from .context import BISECT_TOL, ENGAGE_MIN, SPEC_TOL
from .core import FAIL, PASS, UNCHECKED, Item, Unproved, _bad_parts, advice, failed, unchecked
from .evidence import Evidence, anchor, computed_limit, design_limit, measured
from .package import Step
from .rough import KIND_ZH, MODEL_SLACK
from .text import mm

WALL = 0.02             # mm: how far from the wall of a hole its bottom is looked for
TIP_REACH = 1.0         # mm, estimated: looked this much further than the gap that is asked for


def overrun_item(sess, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    open_: list[str] = []
    item = _overrun_item(sess, step, iid, title, deps, open_)
    return unchecked(iid, step.id, title, "；".join(open_), deps) if open_ and item.status != FAIL else item


def _bottom(ctx, tip: bd.Shape, hole, low: float, top: float, far: float) -> bool:
    """Whether what the tip meets lies across the hole. A tip that is thicker than the hole gives way to meets its wall right away, and
    a hole that is open at the other end has nothing to stand on."""
    m = ctx.matches[hole.id]
    core = geom.common_pieces(tip, geom.cylinder_z(m.diameter / 2 - WALL, low - 1, top, m.x, m.y))
    try:
        return bool(core) and bool(ctx.sweep(bd.Compound(core), [hole.part], -1.0, far + BISECT_TOL))
    except Unproved:
        return True


def _overrun_item(sess, step: Step, iid: str, title: str, deps: list[str], open_: list[str]) -> Item:
    pkg, ctx, sid = sess.pkg, sess.ctx(step), step.id
    if bad := _bad_parts(pkg, [step.part] + ctx.installed):
        return unchecked(iid, sid, title, "；".join(bad), deps)
    if ctx.pin_problems or not ctx.segments:
        return unchecked(iid, sid, title, "螺丝的模型和说明对不上", deps)
    spec = pkg.parts[step.part].spec
    long_ = pkg.spec_dim(pkg.standard, spec, "length", f"standard_parts.{spec}")
    if long_ is None or not long_.trusted:
        return unchecked(iid, sid, title, "说明里没写螺丝多长" if long_ is None else "螺丝长度是估的又没写误差范围，要复测", deps)
    if lost := [h.label for h in ctx.through if not ctx.matches[h.id].found or ctx.matches[h.id].problems]:
        return unchecked(iid, sid, title, f"{'、'.join(lost)} 和说明对不上", deps)
    need = pkg.rules["tip_min_gap"]
    more = max(0.0, max(long_.hi, long_.value) - ctx.pin_box.size.Z)        # how much longer than drawn it may be
    # Length includes the head. With the seat fixed, a thinner head puts
    # the tip further forward even if total length is held constant.
    height = pkg.spec_dim(pkg.standard, spec, "head_height", f"standard_parts.{spec}")
    if height and height.range:
        more = max(more, long_.hi - height.lo - (ctx.seat - ctx.pin_box.min.Z))
    far = max(need, more) + TIP_REACH
    low, top = ctx.pin_box.min.Z, ctx.seat
    d = pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")
    if d:           # a shoulder is no tip: it is meant to sit on something
        top = min([top] + [s.z0 for s in ctx.segments if s.hi > max(d.hi, d.value) + SPEC_TOL])
    r = max(s.hi for s in ctx.segments if s.z0 < top) / 2 + 0.01
    tip = bd.Compound(geom.common_pieces(ctx.pin, geom.cylinder_z(r, low - 1, top)))
    last = min(ctx.through, key=lambda h: min(ctx.hole_local(h)[1]))         # the hole the tip ends in, or beyond
    hits = []
    slack = {n: MODEL_SLACK if pkg.parts[n].model == "schematic" and n != last.part else 0.0 for n in ctx.installed}     # it may be that much bigger
    wider = geom.cylinder_z(r + MODEL_SLACK, low, top)
    for n in ctx.installed:         # each on its own: what is behind a sketch counts too
        try:
            meets = ctx.sweep(wider if slack[n] else tip, [n], -1.0, max(far, need + more + slack[n]))
        except Unproved as exc:         # another part may be too near for certain
            open_.append(str(exc))
            continue
        if meets:
            hits.append((0.0 if meets[0] <= BISECT_TOL else meets[0], n))
    hits.sort()
    details: dict = {"room_mm": None, "ahead": None, "asked_mm": need, "longest_adds_mm": round(more, 3)}
    hits = [(t, n) for t, n in hits if t <= far or t - more - slack[n] < need]
    if not hits:
        return Item(iid, sid, title, PASS, f"螺丝尖再往前 {far:g} mm 以内没有东西", details | {"room_mm": round(far, 3), "at_least": True}, deps)
    details |= {"in_front": [{"part": n, "room_mm": round(t, 3), "model": pkg.parts[n].model} for t, n in hits]}
    room, who = hits[0]
    details |= {"room_mm": round(room, 3), "ahead": who}

    def proof(limit: dict) -> Evidence:
        at = ctx.world(low)
        return Evidence([who], [last.id], [measured("tip_room", f"螺丝尖沿轴往前，到 {pkg.parts[who].label}", room)], [limit],
                        [anchor(at, f"螺丝尖到 {pkg.parts[who].label} {room:.2f} mm", who, "tip_room", ctx.world(low - room))])
    others = [(t, n) for t, n in hits if n != last.part and t - more - slack[n] < need]
    if others:
        sure = [(t, n) for t, n in others if pkg.parts[n].model != "schematic" and t < need]
        if sure:
            room, who = sure[0]
            details |= {"room_mm": round(room, 3), "ahead": who}
            by = "（按包络模型量）" if pkg.parts[who].model == "envelope" else ""
            text = "已经顶到了" if room <= 0.01 else f"只有 {room:.2f} mm"
            short = math.ceil((need - room) * 10 - 1e-6) / 10
            return failed(iid, sid, title, "tip_too_close", f"螺丝太长：尖往前到 {pkg.parts[who].label} {text}{by}，至少要 {mm(need)} mm", details, deps,
                          [advice("shorter_screw", f"换短一点的螺丝，或者在头下加垫片，让尖退回来 {short:g} mm 以上；退了以后要看牙还咬多深", reprint=False)],
                          [] if not by else [f"{pkg.parts[who].label} 只有包络模型，实物可能离得远一点"],
                          evidence=lambda: proof(design_limit(pkg, "tip_min_gap", ">=", "tip_room")),
                          margin={"value": round(room, 3), "limit": need, "short_by": round(need - room, 3), "unit": "mm"})
    # the bottom of its own hole may be close, but a screw that stands on it cannot be tightened
    own = [(t, n) for t, n in hits if n == last.part]
    if own and not last.modelled and own[0][0] - more < ENGAGE_MIN:
        return Item(iid, sid, title, UNCHECKED, f"未查：{last.label} 模型里没画，说明写的孔底正好在螺丝尖那里，真的有多深要对实物", details, deps)
    if own and last.modelled and own[0][0] <= more + BISECT_TOL and not _bottom(ctx, tip, last, low, top, own[0][0] + BISECT_TOL):
        m = ctx.matches[last.id]
        return Item(iid, sid, title, UNCHECKED, f"未查：螺丝尖 Ø{2 * (r - 0.01):.2f} 碰到的是 {last.label}（Ø{m.diameter:.2f}）的孔壁，不是孔底：先看它进不进得去", details | {"meets_the_wall": True}, deps)
    if own and own[0][0] <= more + BISECT_TOL:
        t = own[0][0]
        if pkg.parts[last.part].model != "exact" and last.modelled:
            return Item(iid, sid, title, UNCHECKED, f"未查：{last.label} 所在的件不是准确的模型，螺丝会不会顶到孔底要对实物", details, deps)
        if t > BISECT_TOL:
            return Item(iid, sid, title, UNCHECKED, f"未查：离 {last.label} 的底只有 {t:.2f} mm，按总长上限和头高下限，尖可能多伸 {more:.2f} mm，可能顶到底、拧不紧，要量螺丝长度", details, deps)
        who, room = last.part, t
        return failed(iid, sid, title, "bottoms_out", f"螺丝尖顶到 {last.label} 的底了，拧不紧", details, deps,
                      [advice("shorter_screw", "换短一号的螺丝，或者在头下加垫片", reprint=False)],
                      evidence=lambda: proof(computed_limit("tip_room_needed", "螺丝尖到孔底要大于", ">", 0, "顶到底就拧不紧", of="tip_room")))
    if others:
        t, n = others[0]
        why = (f"{pkg.parts[n].label} 是{KIND_ZH['schematic']}，按模型离螺丝尖 {t:.2f} mm，要对实物" if pkg.parts[n].model == "schematic" else
               f"螺丝尖到 {pkg.parts[n].label} {t:.2f} mm，按总长上限和头高下限，尖可能多伸 {more:.2f} mm，可能不到 {need:g} mm，要量螺丝长度")
        return Item(iid, sid, title, UNCHECKED, f"未查：{why}", details, deps)
    text = f"螺丝尖离 {last.label} 的底还有 {room:.2f} mm" if who == last.part else f"螺丝尖往前到 {pkg.parts[who].label} 还有 {room:.2f} mm"
    return Item(iid, sid, title, PASS, text, details, deps)
