"""Room for the head of a screw, and for the tool that turns it.

Around the head: how much wider it could be before it meets something. Above it: a rod as thick as the tool and as long
as the path in from outside, and the handle from where it starts. Only what is in place when the screw goes in is in the way.
"""
from __future__ import annotations

import math

import build123d as bd

from . import geom, motion
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, unchecked
from .evidence import Evidence, anchor, computed_limit, design_limit, measured
from .package import Step
from .rough import KIND_ZH, MODEL_SLACK, doubt
from .text import mm

HEAD_REACH = 4.0        # mm, estimated: looked this far around a head; more is reported as "≥"
HEAD_STEP = 0.005       # mm: the room around a head is found to this resolution
OFF_SEAT = 0.001        # mm: the face the head sits on is not beside it; anything that stands up from it is
HANDLE = 60.0           # mm, estimated: how long the handle of a screwdriver is
SIDES = 24              # directions from which it might be brought in below what is in the way
HANDLE_REACH = 10.0     # mm, estimated: half of a handle whose size nobody said


def _ready(sess, step: Step, iid: str, title: str, deps: list[str]) -> Item | None:
    ctx = sess.ctx(step)
    if bad := _bad_parts(sess.pkg, [step.part, *step.raw.get("with", [])] + ctx.installed):
        return unchecked(iid, step.id, title, "；".join(bad), deps)
    if ctx.pin_problems or not ctx.segments:
        return unchecked(iid, step.id, title, "螺丝的模型和说明对不上", deps)
    if ctx.seat >= ctx.pin_box.max.Z:
        return unchecked(iid, step.id, title, "螺丝的模型里找不到圆柱形的头（六角头，或沉头没有直边），周围的空没法量", deps)
    return None


def head_item(sess, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    pkg, ctx, sid = sess.pkg, sess.ctx(step), step.id
    if not_now := _ready(sess, step, iid, title, deps):
        return not_now
    spec = pkg.parts[step.part].spec
    wide = pkg.spec_dim(pkg.standard, spec, "head_diameter", f"standard_parts.{spec}")
    if wide is None or not wide.trusted:
        return unchecked(iid, sid, title, "说明里没写螺丝头多大" if wide is None else "螺丝头的直径是估的又没写误差范围，要量", deps)
    if any(c.wide_up and abs(c.z1 - ctx.seat) < 0.02 and c.r_max - c.r_min > 0.1 for c in geom.cones(ctx.pin)):
        return unchecked(iid, sid, title, "这是沉头螺丝，头本来就贴着锥面坐，这条界限不适用；坐不坐得平没查", deps)
    need, z0, z1 = pkg.rules["head_recess_extra"], ctx.seat + OFF_SEAT, ctx.pin_box.max.Z
    reach = max(HEAD_REACH, need / 2 + MODEL_SLACK + 1.0)
    r = max(wide.hi / 2, wide.value / 2, geom.reach_from_axis(ctx.pin))        # what is drawn wider goes in with it, a washer or a hexagon

    def meets(n: str, c: float) -> bool:
        return geom.common_volume(ctx.local(n), geom.cylinder_z(r + c, z0, z1))[0] > 0

    def room(n: str) -> float | None:
        if not meets(n, reach):
            return None
        if meets(n, 0.0):
            return 0.0
        lo, hi = 0.0, reach
        while hi - lo > HEAD_STEP:
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if meets(n, mid) else (mid, hi)
        return lo
    near = sorted((2 * c, n) for n in ctx.installed if (c := room(n)) is not None)
    details: dict = {"head_diameter_mm": round(2 * r, 3), "head_height_mm": round(z1 - ctx.seat, 3), "asked_mm": need, "room_diameter_mm": 2 * reach, "at_least": True, "beside": None}
    if not near:
        return Item(iid, sid, title, PASS, f"螺丝头周围 {reach:g} mm 以内没有东西", details, deps)
    more, who = near[0]
    details |= {"room_diameter_mm": round(more, 3), "at_least": False, "beside": who,
                "around": [{"part": n, "room_diameter_mm": round(m, 3), "model": pkg.parts[n].model} for m, n in near]}
    slack = 2 * HEAD_STEP
    sure = [(m, n) for m, n in near if pkg.parts[n].model == "exact" and m < need - slack]
    vague = [(m, n) for m, n in near if pkg.parts[n].model != "exact" and m - (2 * MODEL_SLACK if pkg.parts[n].model == "schematic" else 0) < need - slack]
    if sure:
        more, who = sure[0]
        details |= {"room_diameter_mm": round(more, 3), "beside": who}
        p = pkg.parts[who]

        def proof() -> Evidence:
            both = geom.common_pieces(ctx.local(who), geom.cylinder_z(r + more / 2 + 2 * HEAD_STEP, z0, z1))
            at = geom.inside_point(both[0]) if both else None
            return Evidence([step.part, who], [], [measured("head_room", f"{p.label} 那里的空比螺丝头大（直径）", more)],
                            [design_limit(pkg, "head_recess_extra", ">=", "head_room")],
                            [anchor(ctx.world(at.Z, at.X, at.Y) if at else ctx.world(z1), f"{p.label} 离螺丝头 {more / 2:.2f} mm", who, "head_room")])
        text = f"螺丝头 Ø{2 * r:g}，最大的头会碰到 {p.label}" if more <= 0 else f"螺丝头 Ø{2 * r:g}，{p.label} 那里只比它大 {more:.2f} mm（直径）"
        return failed(iid, sid, title, "head_room_small", f"{text}，至少要大 {mm(need)} mm", details, deps,
                      [advice("wider_recess", f"把 {p.label} 在螺丝头那里扩到 Ø{2 * r + need:g} 以上", reprint=True)] if p.kind == "printed" else
                      [advice("smaller_head", "换头小一点的螺丝", reprint=False)], evidence=proof,
                      margin={"value": round(more, 3), "limit": need, "short_by": round(need - more, 3), "unit": "mm"})
    if vague:
        more, who = vague[0]
        return Item(iid, sid, title, UNCHECKED, f"未查：{pkg.parts[who].label} 是{KIND_ZH[pkg.parts[who].model]}，按模型比螺丝头大 {more:.2f} mm（直径），要对实物", details, deps)
    return Item(iid, sid, title, PASS, f"螺丝头 Ø{2 * r:g}，周围最近的是 {pkg.parts[who].label}，比它大 {more:.2f} mm（直径）", details, deps)


def _from_the_side(ctx, rods: list[tuple[float, float, float]]) -> bool:
    """Whether these rods, upright over the head, might come there from some side: nothing that is drawn as it is shuts them all."""
    solid = [ctx.local(n) for n in ctx.installed if ctx.pkg.parts[n].model == "exact"]
    far = max((math.hypot(max(abs(b.min.X), abs(b.max.X)), max(abs(b.min.Y), abs(b.max.Y))) for b in (s.bounding_box() for s in solid)), default=0.0) + 1.0
    for k in range(SIDES):
        way = [bd.Rot(0, 0, 360 * k / SIDES) * bd.Pos(far / 2, 0, (z0 + z1) / 2) * bd.Box(far, 2 * r, z1 - z0) for r, z0, z1 in rods]
        if not any(geom.common_volume(s, w)[0] > 0 for s in solid for w in way):
            return True
    return False


def tool_item(sess, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    pkg, ctx, sid = sess.pkg, sess.ctx(step), step.id
    if not_now := _ready(sess, step, iid, title, deps):
        return not_now
    key = step.raw.get("tool")
    if key is None:
        return unchecked(iid, sid, title, "说明里没写用什么工具拧", deps)
    row = pkg.tools[key]
    name = str(row.get("label", key))
    d, reach, handle = (pkg.spec_dim(pkg.tools, key, k, f"tools.{key}") for k in ("diameter", "reach", "handle_diameter"))
    if lost := [zh for x, zh in ((d, "直径"), (reach, "能伸多长")) if x is None or not x.trusted] + (["手柄直径"] if handle and not handle.trusted else []):
        return unchecked(iid, sid, title, f"{name} 的{'、'.join(lost)}没写，或是估的又没写误差范围", deps)
    top, long_ = ctx.pin_box.max.Z, min(reach.lo, reach.value)
    fixed = {n: motion.Part(ctx.local(n)) for n in ctx.installed}
    outside_z = max([top + long_, *(p.body.box[1][2] + 1.0 for p in fixed.values())])
    rods = [(max(d.hi, d.value) / 2, top, outside_z)]
    if handle and top + long_ < outside_z:
        rods.append((max(handle.hi, handle.value) / 2, top + long_, outside_z))
    rough = {r["part"]: r for r in ctx.rough(ctx.installed, rods, f"{name} 伸进来的路")}
    details: dict = {"tool": key, "diameter_mm": round(2 * rods[0][0], 3), "reach_mm": round(long_, 3), "blocked_by": []} | ({"rough_models": list(rough.values())} if rough else {})
    details["outside_above_head_mm"] = round(outside_z - top, 3)
    hits, blocked, doubts = [], {}, []
    for n in ctx.installed:
        if n in rough and rough[n]["verdict"] != "blocks":
            continue
        boxes = []
        for kind, (r, z0, z1) in zip(("杆", "手柄"), rods):
            result = motion.rod(n, fixed[n], r, z0, z1)
            if result.reason:
                doubts.append(result.reason)
            if result.pieces:
                boxes.append(result.volume_box()[1])
                blocked.setdefault(n, []).append(kind)
        if boxes:
            hits.append((max(0.0, min(b.min.Z for b in boxes) - top), n))
    hits.sort()
    if hits:
        away, who = hits[0]
        details["blocked_segments"] = blocked
        details["blocked_by"] = [{"part": n, "above_head_mm": round(a, 3)} for a, n in hits]
        names = "、".join(pkg.parts[n].label for _, n in hits)
        whole = [(rods[0][0], top, top + long_), (rods[-1][0], top + long_, top + long_ + HANDLE)]
        if away >= long_ + HANDLE and _from_the_side(ctx, whole):       # all of it fits below what is in the way
            return Item(iid, sid, title, UNCHECKED, f"未查：{names} 挡在正上方，离螺丝头 {away:.2f} mm，{name} 整把放得进它下面，要从侧面拿进来，没查", details, deps)
        width = max(2 * r for r, _, _ in rods) if any("手柄" in kinds for kinds in blocked.values()) else 2 * rods[0][0]

        def proof() -> Evidence:
            return Evidence([n for _, n in hits], [], [measured("clear_above_head", "螺丝头往外，没有东西挡的长度", away)],
                            [computed_limit("tool_needs", f"{name} 直着进来的通道", ">=", outside_z - top, "从螺丝头查到所有已装件外", of="clear_above_head")],
                            [anchor(ctx.world(top + away), f"离螺丝头 {away:.2f} mm 就是 {pkg.parts[who].label}", who, "clear_above_head", ctx.world(top))])
        return failed(iid, sid, title, "tool_blocked", f"{name} 伸不到螺丝头上：{names} 挡着，最近的离螺丝头 {away:.2f} mm", details, deps,
                      [advice("other_tool", "换杆或手柄细一点的工具，或者先拧这颗再装挡路的件", reprint=False),
                       advice("tool_channel", f"在 {names} 上对着螺丝头开一条 Ø{width + 1:.1f} 以上的通道", reprint=True)], evidence=proof)
    if doubts:
        return unchecked(iid, sid, title, "；".join(doubts), deps)
    if unsure := [r for r in rough.values() if r["verdict"] == "unsure"]:
        return Item(iid, sid, title, UNCHECKED, "未查：" + "；".join(doubt(pkg, r) for r in unsure), details, deps)
    around = [] if handle else [n for n in ctx.installed if motion.rod(n, fixed[n], HANDLE_REACH, top + long_, outside_z).status != PASS]
    if around:
        return Item(iid, sid, title, UNCHECKED, f"未查：{name} 伸得到螺丝头，可它只伸 {long_:g} mm，再往外还有 {'、'.join(pkg.parts[n].label for n in around[:3])}，手柄多粗（handle_diameter）说明里没写", details, deps)
    if not row.get("straight"):
        return Item(iid, sid, title, UNCHECKED, f"未查：{name} 伸得到螺丝头，但说明没写它是直杆（straight），弯的扳手转不转得开没查", details, deps)
    details["clearance_lower_mm"] = 0.0
    return Item(iid, sid, title, PASS, f"{name} 从外面直着伸到螺丝头，杆长 {long_:g} mm，沿途没有东西挡，直杆转得动", details, deps)
