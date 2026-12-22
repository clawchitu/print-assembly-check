"""Room for the head of a screw, and for the tool that turns it.

Around the head: how much wider it could be before it meets something. Above it: a rod as thick as the tool and as long
as the path in from outside, and the handle from where it starts. Only what is in place when the screw goes in is in the way.
"""
from __future__ import annotations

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
    height = pkg.spec_dim(pkg.standard, spec, "head_height", f"standard_parts.{spec}")
    tall = max(z1, ctx.seat + height.hi) if height else z1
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
    def higher() -> bool:
        """Whether something is beside a head as high as it may be, above the one that is drawn."""
        return tall > z1 + OFF_SEAT and any(geom.common_pieces(ctx.local(n), geom.cylinder_z(r + need / 2 + (MODEL_SLACK if pkg.parts[n].model == "schematic" else 0.0), z1, tall), keep_small=True)
                                            for n in ctx.installed)
    taller = "头比画的高时，旁边的空可能不够，要量头多高"
    details: dict = {"head_diameter_mm": round(2 * r, 3), "head_height_mm": round(z1 - ctx.seat, 3), "asked_mm": need, "room_diameter_mm": 2 * reach, "at_least": True, "beside": None}
    if not near:
        if higher():
            return unchecked(iid, sid, title, taller, deps)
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
    if higher():
        return unchecked(iid, sid, title, taller, deps)
    return Item(iid, sid, title, PASS, f"螺丝头 Ø{2 * r:g}，周围最近的是 {pkg.parts[who].label}，比它大 {more:.2f} mm（直径）", details, deps)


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
    spec = pkg.parts[step.part].spec
    height = pkg.spec_dim(pkg.standard, spec, "head_height", f"standard_parts.{spec}")
    wide = pkg.spec_dim(pkg.standard, spec, "head_diameter", f"standard_parts.{spec}")
    top, long_ = ctx.pin_box.max.Z, min(reach.lo, reach.value)
    low = min(top, ctx.seat + height.lo) if height else top
    high = max(top, ctx.seat + height.hi) if height else top
    head = 2 * geom.reach_from_axis(ctx.pin)
    # A socket goes around the head, down to the seat. Any other tool stops on top of it, however thick its rod is.
    socket = row.get("socket")
    start, best = (ctx.seat, ctx.seat) if socket else (low, high)
    fixed = {n: motion.Part(ctx.local(n)) for n in ctx.installed}
    outside_z = max([top + long_, *(p.body.box[1][2] + 1.0 for p in fixed.values())])
    rods = [(max(d.hi, d.value) / 2, start, outside_z)]
    if handle and start + long_ < outside_z:
        rods.append((max(handle.hi, handle.value) / 2, start + long_, outside_z))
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
        if d.lo < d.hi or best > start + motion.EPS or handle and (handle.lo < handle.hi or reach.hi > long_):
            smallest = [(d.lo / 2, best)]
            if handle:
                smallest.append((handle.lo / 2, best + reach.hi))
            least = min(head, wide.lo) / 2 if wide else head / 2         # the higher head has to be clear of them too
            if all(pkg.parts[n].model == "exact" and not any(motion.rod(n, fixed[n], r, z, outside_z).pieces for r, z in smallest)
                   and not geom.common_pieces(ctx.local(n), geom.cylinder_z(least, ctx.seat + OFF_SEAT, max(best, top)), keep_small=True) for _, n in hits):
                open_ = [zh for zh, x in (("杆径", d), ("杆长", reach), ("柄径", handle), ("头高", height), ("头径", wide)) if x and x.lo < x.hi]
                return Item(iid, sid, title, UNCHECKED, f"未查：{'、'.join(open_) or '头高（写的和画的不一样）'} 取有利的一头能避开 {names}，取另一头会挡住，要量准", details, deps)
        widest = min(handle.lo, handle.value) if handle else min(d.lo, d.value)
        # all of it fits below what is in the way: only the straight way in is shut, unless there is no other
        if away >= long_ + HANDLE and not motion.shut_in([s for n in ctx.installed if pkg.parts[n].model == "exact" for s in ctx.local(n).solids()] + ctx.pin.solids(),
                                                         top + (long_ if handle else 0.0) + 0.01, ctx.seat, 0.0, lambda _: widest, rods[-1][0]):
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
    around = [] if handle else [n for n in ctx.installed if motion.rod(n, fixed[n], HANDLE_REACH, start + long_, outside_z).status != PASS]
    if around:
        return Item(iid, sid, title, UNCHECKED, f"未查：{name} 伸得到螺丝头，可它只伸 {long_:g} mm，再往外还有 {'、'.join(pkg.parts[n].label for n in around[:3])}，没写手柄多粗", details | {"fields": [f"tools.{key}.handle_diameter"]}, deps)
    if socket is None and d.hi > (min(head, wide.lo) if wide else head):
        beside = [n for n in ctx.installed if motion.rod(n, fixed[n], rods[0][0] + (MODEL_SLACK if pkg.parts[n].model == "schematic" else 0.0), ctx.seat, start).status != PASS]
        if beside:
            return Item(iid, sid, title, UNCHECKED, f"未查：{name} 比头粗，如果是套筒，头旁边放不下（有 {'、'.join(pkg.parts[n].label for n in beside[:3])}）；没写它是不是套筒", details | {"fields": [f"tools.{key}.socket"]}, deps)
    if socket and d.lo <= (min(head, wide.lo) if wide else head):
        return Item(iid, sid, title, UNCHECKED, f"未查：{name} 写的是套筒，可外径不比螺丝头大，套不住，核对一下", details | {"fields": [f"tools.{key}.diameter"]}, deps)
    if not row.get("straight"):
        return Item(iid, sid, title, UNCHECKED, f"未查：{name} 伸得到螺丝头，但没写它是不是直杆，弯的扳手转不转得开没查", details | {"fields": [f"tools.{key}.straight"]}, deps)
    details["clearance_lower_mm"] = 0.0
    return Item(iid, sid, title, PASS, f"{name} 从外面直着伸到螺丝头，杆长 {long_:g} mm，沿途没有东西挡，直杆转得动", details, deps)
