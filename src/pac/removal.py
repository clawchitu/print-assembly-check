"""Pushing the pin back out: room for the tool, its reach, and a way out for the pin."""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import build123d as bd

from . import geom, motion
from .context import ENGAGE_MIN, StepContext
from .core import PASS, UNCHECKED, Item, Unproved, _bad_parts, advice, failed, unchecked
from .evidence import Evidence, anchor, computed_limit, dim_limit, dimension, engine_limit, measured, middle, span
from .head import HANDLE
from .locating import _hole_range, _untrusted
from .package import Dim, Package, Step
from .rough import MODEL_SLACK, add_evidence, doubt, holes_in, surely

PUSH_DEPTH = 1.0        # mm, estimated: how deep the end of the pin has to be solid for a tool to push on it
HAND_ROOM = 10.0        # mm, estimated, around the tool: material this close decides how far the tool must reach in
EXIT_MORE = 0.5         # mm, estimated: how much further than the end of the last bore the pin is pushed
START_OUT = 1.0         # mm, estimated: how far outside everything around it the tool starts
PUSH_CORE = 0.2         # share of the tool's radius, estimated: this much of the end of the pin is looked at
PUSH_SOLID = 0.9        # share, estimated: how much of that has to be solid for a tool to push on it


def _removal_item(pkg: Package, ctx: StepContext, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    sid = step.id
    tool_key = step.raw.get("removal_tool")
    bad = _bad_parts(pkg, [step.part] + ctx.installed)
    if bad:
        return unchecked(iid, sid, title, "；".join(bad), deps)
    if ctx.pin_problems:
        return unchecked(iid, sid, title, "销的模型和说明对不上", deps)
    if ctx.not_reached:
        return unchecked(iid, sid, title, f"销到位后没插进 {'、'.join(h.label for h in ctx.not_reached)}", deps)
    melted = [h.label for h in ctx.through if h.fit == "heat_set"]
    if melted:
        return unchecked(iid, sid, title, f"铜螺母熔在 {'、'.join(melted)} 里，本来就不打算拆", deps)
    threads = [h.label for h in ctx.through if h.fit in ("self_tap", "thread")]
    if threads:
        return unchecked(iid, sid, title, f"螺丝咬在 {'、'.join(threads)} 里，要拧出来，不能顶；拧出来的路没查", deps)
    tool_d = pkg.spec_dim(pkg.tools, tool_key, "diameter", f"tools.{tool_key}")
    reach = pkg.spec_dim(pkg.tools, tool_key, "reach", f"tools.{tool_key}")
    written = pkg.spec_dim(pkg.tools, tool_key, "handle_diameter", f"tools.{tool_key}")
    handle = written if written and written.trusted else None
    if tool_d is None or reach is None:
        return unchecked(iid, sid, title, "没写用什么工具顶销，它多粗、能伸多长", deps, [f"steps.{sid}.removal_tool", "tools"])
    if not tool_d.trusted or not reach.trusted:
        return unchecked(iid, sid, title, "工具尺寸是估的又没写误差范围，要复测", deps)
    if pkg.tools[tool_key].get("straight") is False:
        return unchecked(iid, sid, title, f"{pkg.tools[tool_key].get('label', tool_key)} 不是直的，伸进孔里顶销转不转得开没查", deps)
    why = holes_in(pkg, ctx.through) or _untrusted(tool_d, ctx.through)
    if why:
        return unchecked(iid, sid, title, why, deps)
    tool_label = pkg.tools[tool_key].get("label", tool_key)
    names = ctx.installed
    pb = ctx.pin_box
    r_tool = tool_d.hi / 2
    r_hand = max(r_tool + HAND_ROOM, handle.hi / 2 if handle else 0.0)
    hole_parts = {h.part for h in ctx.through} | {u["part"] for u, _ in ctx.unlisted if not u.get("maybe")}
    # the tool follows the pin through every bore, so it has to be thinner than the narrowest
    room = [(h.label, _hole_range(h, ctx.matches[h.id])) for h in ctx.through if ctx.matches[h.id].found and not ctx.matches[h.id].gap]
    if any(hi - tool_d.lo <= 0 for _, (_, hi) in room):
        thick = "、".join(n for n, (_, hi) in room if hi - tool_d.lo <= 0)
        return failed(iid, sid, title, "tool_too_thick", f"顶不出来：{tool_label} 比 {thick} 的孔粗，伸不进去", {"tool": tool_label}, deps,
                      # a wider hole would no longer hold the pin
                      [advice("thinner_tool", f"换细一点的工具，要细过 {min(lo for _, (lo, _) in room):.2f} mm", reprint=False)],
                      evidence=lambda: _narrow(ctx, tool_d, tool_key, tool_label))
    if any(lo - tool_d.hi <= 0 for _, (lo, _) in room):
        close = "、".join(n for n, (lo, _) in room if lo - tool_d.hi <= 0)
        return unchecked(iid, sid, title, f"{tool_label} 和 {close} 的孔差不多粗，按误差范围不一定伸得进去，要量", deps)

    # what the pin runs in: the declared spans, the bores as modelled, and any other bore on the way
    all_bores = {n: ctx.known_bores(n) for n in names}
    spans = [tuple(sorted(ctx.hole_local(h)[1])) for h in ctx.through]
    spans += [(m.z0, m.z1) for m in ctx.matches.values() if m.found]

    top = max(s.z1 for s in ctx.segments)

    def stroke(direction: int, obst: list[str], drawn: bool = False) -> float:
        """How far the pin has to go until it is in no bore any more. `drawn`: the bores of models that are not exact too."""
        need = (max(z for s in spans for z in s) - pb.min.Z if direction > 0 else pb.max.Z - min(z for s in spans for z in s)) + EXIT_MORE
        # a point or a rounded end belongs to the cylinder next to it
        pin = [(pb.min.Z if s is ctx.segments[0] else s.z0, max(pb.max.Z, s.z1) if s.z1 >= top else s.z1, s.hi) for s in ctx.segments]
        todo = [(b, s) for n in obst if drawn or pkg.parts[n].model == "exact" for b in all_bores[n] for s in pin if b[2] / 2 <= s[2] / 2 + 0.5]
        moved = True
        while moved:            # out of one bore, a thicker part of the pin may have come into another
            moved = False
            for (z0, z1, _), (low, high, _) in todo:
                if min(high + direction * need, z1) - max(low + direction * need, z0) > ENGAGE_MIN:
                    need = (z1 - low if direction > 0 else high - z0) + EXIT_MORE
                    moved = True
        return need

    @lru_cache(maxsize=None)
    def around_tool(n: str, sure: bool = False) -> tuple[float, float] | None:
        """Heights a part takes up where the tool and the hand holding it have to be. One that is not drawn as it is may
        be there; `sure`: only if it is with its surface that much further in."""
        far, model = 1e4, pkg.parts[n].model
        more = 0.0 if model == "exact" else -MODEL_SLACK if sure else MODEL_SLACK if model == "schematic" else 0.0
        _, box = geom.common_volume(ctx.local(n), geom.cylinder_z(r_hand + more, -far, far))
        return (box.min.Z, box.max.Z) if box else None

    def perhaps(direction: int, obst: list[str], need: float) -> str:
        """Why what makes the way in too long does not shut the tool out for sure: it is further out than all of the tool, or
        beside a handle that is thin enough for it. Nothing, if the tool would vanish in there with its handle."""
        whole = reach.hi + HANDLE

        def deep(n: str, radius: float) -> float:
            z = (pb.min.Z - whole, pb.min.Z) if direction > 0 else (pb.max.Z, pb.max.Z + whole)
            more = MODEL_SLACK if pkg.parts[n].model == "schematic" else 0.0
            _, box = geom.common_volume(ctx.local(n), geom.cylinder_z(radius + more, *z))
            return 0.0 if box is None else pb.min.Z - box.min.Z if direction > 0 else box.max.Z - pb.max.Z
        hand = {n: deep(n, r_hand) for n in obst}
        if max(hand.values(), default=0.0) > whole - START_OUT - need:
            return ""
        rod = max((deep(n, handle.lo / 2) for n in obst), default=0.0) if handle else max(hand.values(), default=0.0)
        out = {n: pb.min.Z - e[0] if direction > 0 else e[1] - pb.max.Z for n in obst if (e := around_tool(n))}
        beyond = [n for n, v in out.items() if v > whole]
        if rod + need + START_OUT > reach.lo or beyond and walled_in(direction, obst):
            return ""
        beside = [n for n, v in hand.items() if v + need + START_OUT > reach.lo]
        return "；".join(f"{'、'.join(pkg.parts[n].label for n in x[:3])} {why}" for x, why in ((beside, "旁边手柄按尺寸放得下，松不松、手指够不够地方说不准"), (beyond, "比整把工具还远，能不能从侧面拿进来没查")) if x)

    def walled_in(direction: int, obst: list[str]) -> bool:
        """Whether no hand gets to that end of the pin on any way: closed all around, with openings too small for it. What is
        around the axis from that end on, the gap around the pin or a hole on the other side, is no way in either."""
        turn = bd.Location((0, 0, 0), (180, 0, 0)) if direction > 0 else bd.Location()
        end = -pb.min.Z if direction > 0 else pb.max.Z
        solids = [s.moved(turn) for shape in (ctx.pin, *(ctx.local(n) for n in obst if pkg.parts[n].model == "exact")) for s in shape.solids()]
        low = min(s.bounding_box().min.Z for s in solids) - 1
        return motion.shut_in([*solids, geom.cylinder_z(r_hand, low - 1, end - 0.01)], end + reach.lo, low, 0.0, lambda _: 2 * r_hand, r_hand)

    def attempt(direction: int, removed: list[str]) -> dict:
        obst = [n for n in names if n not in removed]
        # the tool comes in from outside everything that is still installed around it
        ext = [e for e in map(around_tool, obst) if e]
        world_lo = min([pb.min.Z] + [e[0] for e in ext]) - START_OUT
        world_hi = max([pb.max.Z] + [e[1] for e in ext]) + START_OUT
        if direction > 0:   # pin leaves upwards (against insertion), tool pushes from below
            need = stroke(direction, obst)
            corridor = geom.cylinder_z(r_tool, world_lo, pb.min.Z + need)
            tool_len = pb.min.Z + need - world_lo
            side = "从另一头往入口那头顶（销原路退出）"
        else:               # pin continues downwards, tool pushes from above
            need = stroke(direction, obst)
            corridor = geom.cylinder_z(r_tool, pb.max.Z - need, world_hi)
            tool_len = world_hi - (pb.max.Z - need)
            side = "从入口那头往里顶（销从另一头穿出去）"
        out = {"from": "far_end" if direction > 0 else "entry", "side": side, "stroke_mm": round(need, 3), "tool_way_in_mm": round(tool_len - need - START_OUT, 3), "tool_length_needed_mm": round(tool_len, 2), "blocked_by": [], "doubts": []}
        c0, c1 = (world_lo, pb.min.Z + need) if direction > 0 else (pb.max.Z - need, world_hi)
        tool_by = ctx.rough(obst, [(r_tool, c0, c1)], "工具走的路")
        pin_by = ctx.rough(obst, ctx.swept(*((0.0, need) if direction > 0 else (need, 0.0))), "销退出的路", ctx.pin_solid(direction))
        if stroke(direction, obst, drawn=True) > need + 0.01:
            out["doubts"].append("路上还有孔画在不准确的模型里，销要顶多远才出得来说不准")
        rough.extend(tool_by + pin_by)
        soft = [{r["part"] for r in rows if r["verdict"] != "blocks"} for rows in (tool_by, pin_by)]
        for n in obst:
            if n in soft[0]:
                continue
            boxes = [s.bounding_box() for s in geom.common_pieces(ctx.local(n), corridor)]
            if not boxes:
                continue
            gaps = [(pb.min.Z - b.max.Z) if direction > 0 else (b.min.Z - pb.max.Z) for b in boxes]
            deep = [(b.min.Z - pb.min.Z) if direction > 0 else (pb.max.Z - b.max.Z) for b in boxes]
            if all(d > 0 for d in deep):        # beyond the end of the pin: only met once the tool follows the pin in
                out["blocked_by"].append({"part": n, "what": "工具跟不进去", "tool_can_follow_mm": round(min(deep), 3)})
            else:
                gap = min(max(g, 0.0) for g, d in zip(gaps, deep) if d <= 0)
                out["blocked_by"].append({"part": n, "what": "工具进不去", "distance_from_pin_end_mm": round(gap, 3)})
        try:
            ex = ctx.sweep(ctx.pin, [n for n in obst if n not in soft[1]], float(direction), need)
        except Unproved as exc:         # what stops the tool, or the other way out, still counts
            ex = None
            out["doubts"].append(f"销退出的路，{exc}")
        if ex:
            t, who, *_ = ex
            out["blocked_by"].append({"part": who, "what": "销退出的路被挡", "pin_can_move_mm": round(t, 3),
                                      "contact_world": [round(v, 3) + 0.0 for v in ctx.contact(who, direction * t)]})
        # what makes the way in so long: the parts that reach furthest out on the tool's side
        edge = world_lo + START_OUT if direction > 0 else world_hi - START_OUT
        out_by = {n: direction * (edge - (e[0] if direction > 0 else e[1])) for n in obst if (e := around_tool(n))}         # 0 or less: how far each stays behind
        outmost = [n for n, v in out_by.items() if v > -1e-6]
        ends = [0.0 - abs(pb.min.Z - edge if direction > 0 else edge - pb.max.Z)]           # the end of the pin counts too
        sure_by = {n: direction * (edge - (e[0] if direction > 0 else e[1])) for n in obst if (e := around_tool(n, True))}
        at_least = max(ends + [v - (0 if pkg.parts[n].model == "exact" else MODEL_SLACK) for n, v in sure_by.items()])
        at_most = max(ends + [v + (MODEL_SLACK if pkg.parts[n].model == "schematic" else 0) for n, v in out_by.items()])
        if tool_len + at_least <= reach.lo < tool_len + at_most:
            out["doubts"].append(f"工具够不够长只差 {MODEL_SLACK:g} mm 以内，最外面的件不是准确的模型，要对实物")
        elif tool_len > reach.lo and (why := perhaps(direction, obst, need)):
            out["doubts"].append(why)
        elif tool_len > reach.lo:
            out["far_parts"] = outmost
            out["tool_too_short"] = f"工具要伸 {tool_len:.1f} mm，{tool_label} 最短只有 {reach.lo:g} mm"
        out["ok"] = not out["blocked_by"] and "tool_too_short" not in out
        if out["ok"]:
            # out of the holes is not yet out of the assembly
            gone = (world_hi - pb.min.Z if direction > 0 else pb.max.Z - world_lo) + 1
            try:
                then = ctx.sweep(ctx.pin, obst, float(direction), gone - need, need) if gone > need else None
            except Unproved as exc:
                then = None
                out["doubts"].append(f"销出了孔以后，{exc}")
            after = ctx.rough(obst, ctx.swept(*((-need, gone) if direction > 0 else (gone, -need))), "销出了孔以后走的路", ctx.pin_solid(direction)) if gone > need else []
            out["doubts"] += [doubt(pkg, r) for r in after if r["verdict"] == "unsure" and not (then and then[1] == r["part"])]
            if then:
                out["then_blocked_by"] = {"part": then[1], "after_mm": round(then[0] - need, 3)}
                out["doubts"].append(f"顶出孔以后碰到 {pkg.parts[then[1]].label}，能不能从旁边拿出来没查")
            out["doubts"] += list(dict.fromkeys(doubt(pkg, r) for r in tool_by + pin_by if r["verdict"] == "unsure"))
            out["doubts"] += [f"路上 {ctx.snug_text(n)}" for n in ctx.snug(direction, world_hi if direction > 0 else world_lo, obst)]
            if written and not handle:
                out["doubts"].append("手柄多粗是估的，又没写误差范围")
            # the tool needs something to push on: the end of the pin has to be solid in the middle
            z0 = pb.min.Z if direction > 0 else pb.max.Z - PUSH_DEPTH
            core = geom.cylinder_z(PUSH_CORE * r_tool, z0, z0 + PUSH_DEPTH)
            if geom.common_volume(ctx.pin, core)[0] < PUSH_SOLID * core.volume:
                out["doubts"].append(f"销的这一头是空心的，{tool_label} 可能会伸进去，顶不到")
        return out

    rough: list[dict] = []
    tries = [attempt(+1, []), attempt(-1, [])]
    first_look = list(rough)
    last = [n for n in pkg.installed_at_end() if n not in names and n != step.part]
    # a long list, or one that is another for each of the four screws of a flange, is only in the details
    rest = "还有件要装" if len(last) > 3 or "#" in sid else "还要装 " + "、".join(pkg.parts[n].label for n in last)
    later = f"（后面{rest}，装完以后没查）" if last else ""
    details: dict[str, Any] = {"installed_later": last, "tool": tool_label, "tool_diameter_mm": tool_d.hi, "direct": tries} | ({"rough_models": first_look} if first_look else {})
    free = [t for t in tries if t["ok"] and not t["doubts"]]
    if any(t["ok"] for t in tries) and not free:
        return Item(iid, sid, title, UNCHECKED, "未查：说不准能不能顶出来。" + "；".join(
                    f"{t['side']}：{'，'.join(t['doubts'])}" for t in tries if t["ok"]) + later, details, deps)
    if free:
        ok = free[0]
        return Item(iid, sid, title, PASS, f"能直接顶出：{ok['side']}，用 {tool_label}{later}", details, deps)
    # try again with the blocking parts taken off
    after = []
    for d, t in zip((+1, -1), tries):
        # peel off one layer of blocking parts at a time; the part that holds the pin cannot go
        off: list[str] = []
        while not t["ok"]:
            blockers = [n for n in dict.fromkeys(b["part"] for b in t["blocked_by"]) if n not in off] or t.get("far_parts", [])
            if not blockers or hole_parts & set(blockers):
                break
            off += blockers
            t = attempt(d, off)
            t["removed_first"] = list(off)
        if off:
            after.append(t)
    details["after_removing"] = after
    blocked_txt = "；".join(
        f"{end}顶，" + "，".join(filter(None, [
            "、".join(f"{pkg.parts[b['part']].label}{_gap_txt(b)}" for b in t["blocked_by"]), t.get("tool_too_short")]))
        for end, t in zip(("从另一头", "从入口那头"), tries))
    blockers = [b["part"] for t in tries for b in t["blocked_by"]]
    blocked_txt += surely(pkg, first_look, blockers)

    def proof() -> Evidence:
        ev = _in_the_way(ctx, tries, tool_d, reach, tool_key, tool_label)
        add_evidence(ev, pkg, first_look, blockers)
        return ev
    way = _channel(ctx, tries[0], tool_label, reach)
    good = [r for r in after if r["ok"]]
    if good:
        first = min(good, key=lambda r: (len(r["doubts"]) > 0, len(r["removed_first"])))
        rem = "、".join(pkg.parts[n].label for n in first["removed_first"])
        return failed(iid, sid, title, "blocked_removable", f"不能直接顶出：{blocked_txt}", details, deps,
                      [advice("remove_first", f"先拆 {rem}，再{first['side'].partition('（')[0]}", reprint=False,
                              verified=not first["doubts"]), *way],
                      [f"拆 {rem} 之前还要拆哪些件，本轮未查", *first["doubts"], *([later.strip("（）")] if later else [])],
                      proof)
    return failed(iid, sid, title, "blocked", ("顶不出来，把能拆的挡路件都拆了也不行：" if after else "顶不出来：") + blocked_txt,
                  details, deps, way, evidence=proof)


def _narrow(ctx: StepContext, tool_d: Dim, tool_key: str, tool: str) -> Evidence:
    rows = [(h, _hole_range(h, ctx.matches[h.id])) for h in ctx.through if ctx.matches[h.id].found and not ctx.matches[h.id].gap]
    rows = [(h, lo, hi) for h, (lo, hi) in rows if hi - tool_d.lo <= 0]
    return Evidence([], [h.id for h, *_ in rows],
                    [span(f"hole_diameter.{h.id}", f"{h.label} 孔径", lo, hi, h.diameter.source if h.diameter.range else "geometry", f"holes.{h.id}")
                     for h, lo, hi in rows],
                    [dim_limit(f"tool_diameter.{h.id}", f"{tool} 最细也有", ">", tool_d.lo, tool_d, f"tools.{tool_key}.diameter", f"hole_diameter.{h.id}")
                     for h, *_ in rows],
                    [anchor(middle(h), f"{h.label}：孔比 {tool} 细", h.part, f"hole_diameter.{h.id}") for h, *_ in rows])


def _in_the_way(ctx: StepContext, tries: list[dict], tool_d: Dim, reach: Dim, tool_key: str, tool: str) -> Evidence:
    """What stops the tool or the pin, for pushing back the way it came (first) and further in."""
    pkg, pb = ctx.pkg, ctx.pin_box
    ev, too_long = Evidence(), False
    exit_why = f"销离开最后一段孔的距离，加上余量 {EXIT_MORE:g} mm（自己推的）"
    for t, end, far, side, up in ((tries[0], pb.min.Z, "", "另一头", 1), (tries[1], pb.max.Z, "_from_entry", "入口那头", -1)):
        tools = [b for b in t["blocked_by"] if "distance_from_pin_end_mm" in b]
        if tools:
            b = min(tools, key=lambda b: b["distance_from_pin_end_mm"])
            gap, who = b["distance_from_pin_end_mm"], pkg.parts[b["part"]].label
            ev.measurements.append(measured(f"tool_gap{far}", f"销的{side}到 {who}", gap))
            ev.limits.append(computed_limit(f"tool_gap{far}_needed", f"工具从外面伸到销的{side}，这么长一段都要空着", ">=", t["tool_way_in_mm"],
                                            "已装件的最外面到销端的距离", of=f"tool_gap{far}"))
            ev.limits.append(dim_limit("tool_diameter", f"{tool} 最粗", "<", tool_d.hi, tool_d, f"tools.{tool_key}.diameter"))
            ev.anchors.append(anchor(ctx.world(end), f"销的{side}到 {who} {gap:.2f} mm，工具进不去", b["part"], f"tool_gap{far}",
                                     ctx.world(end - up * gap)))
        follow = [b for b in t["blocked_by"] if "tool_can_follow_mm" in b]
        if follow:
            b = min(follow, key=lambda b: b["tool_can_follow_mm"])
            go, key = b["tool_can_follow_mm"], f"tool_follow{far}"
            ev.measurements.append(measured(key, f"工具从{side}跟着销只能走", go))
            ev.limits.append(computed_limit(f"{key}_needed", "工具要把销推这么远才算出孔", ">=", t["stroke_mm"], exit_why, of=key))
            ev.anchors.append(anchor(ctx.world(end), f"工具从{side}跟着销走 {go:.2f} mm 就碰到 {pkg.parts[b['part']].label}", b["part"], key,
                                     ctx.world(end + up * go)))
        if "tool_too_short" in t:
            too_long = True
            ev.measurements.append(measured(f"tool_length_needed{far}", f"从{side}顶，工具要伸进去（含余量 {START_OUT + EXIT_MORE:g} mm）", t["tool_length_needed_mm"], source="computed"))
            if not tools:
                ev.anchors.append(anchor(ctx.world(end), f"从这头顶，工具要伸 {t['tool_length_needed_mm']:.1f} mm，最短只有 {reach.lo:g} mm",
                                         measurement=f"tool_length_needed{far}"))
        for b in (b for b in t["blocked_by"] if "pin_can_move_mm" in b):
            key = "pin_travel_back" if up > 0 else "pin_travel"          # the pin leaves by the other end
            hit, there = bd.Vector(*b["contact_world"]), ctx.plane.z_dir * (up * b["pin_can_move_mm"])
            way, who = "入口那头" if up > 0 else "另一头", pkg.parts[b["part"]].label
            ev.measurements.append(measured(key, f"销往{way}只能走", b["pin_can_move_mm"]))
            ev.limits.append(computed_limit(f"{key}_needed", f"销往{way}要走这么远才算出孔", ">=", t["stroke_mm"], exit_why, of=key))
            ev.anchors.append(anchor(hit - there, f"销往{way}走 {b['pin_can_move_mm']:.2f} mm 就碰到 {who}", b["part"], key,
                                     hit))
        ev.parts += [b["part"] for b in t["blocked_by"]] or t.get("far_parts", [])
    if too_long:
        ev.measurements.append(dimension("tool_reach", f"{tool} 能伸", reach, f"tools.{tool_key}.reach"))
        for far in ("", "_from_entry"):
            if any(m["key"] == f"tool_length_needed{far}" for m in ev.measurements):
                ev.limits.append(dim_limit(f"tool_reach_min{far}", f"{tool} 最短能伸", "<=", reach.lo, reach, f"tools.{tool_key}.reach",
                                           f"tool_length_needed{far}"))
        ev.limits += [engine_limit("removal.HAND_ROOM"), *([engine_limit("head.HANDLE")] if any("tool_too_short" in t for t in tries) else []), engine_limit("removal.START_OUT", ">=")]      # how far out the tool starts
    if any(b for t in tries for b in t["blocked_by"] if "distance_from_pin_end_mm" not in b) or too_long:
        ev.limits.append(engine_limit("removal.EXIT_MORE", ">="))
    ev.__post_init__()
    # the tool's gap at the far end and the pin's own way on may end at the very same place: say it once
    gaps = [a for a in ev.anchors if a.get("measurement", "").startswith("tool_gap")]
    ev.anchors = [a for a in ev.anchors if not a.get("measurement", "").startswith("pin_travel") or not any(
        g.get("part") == a.get("part") and max(math.dist(g[k], a[k]) for k in ("at", "to")) < 0.05 for g in gaps if "to" in g and "to" in a)]
    return ev


def _channel(ctx: StepContext, t: dict, tool: str, reach: Dim) -> list[dict]:
    """What to change in the model so that the pin can be pushed back out the way it came in (attempt `t`)."""
    pkg = ctx.pkg
    if any(m.faults for m in ctx.matches.values()):
        return []           # a hole is not where it belongs: that has to be put right first
    tools = [b for b in t["blocked_by"] if "distance_from_pin_end_mm" in b]
    out, todo = [], []
    if tools:
        near = min(tools, key=lambda b: b["distance_from_pin_end_mm"])
        todo.append(f"在销的另一头给顶出工具留通道（现在离销端 {near['distance_from_pin_end_mm']:.2f} mm 就是 {pkg.parts[near['part']].label}）")
    todo += [f"把工具要跟着销走的路打通（现在跟进 {b['tool_can_follow_mm']:.2f} mm 就碰到 {pkg.parts[b['part']].label}）"
             for b in t["blocked_by"] if "tool_can_follow_mm" in b]
    todo += [f"给销留出退出的路（现在往回走 {b['pin_can_move_mm']:.2f} mm 就碰到 {pkg.parts[b['part']].label}）"
             for b in t["blocked_by"] if "pin_can_move_mm" in b]
    if "tool_too_short" in t:
        short = f"要伸 {t['tool_length_needed_mm']:.1f} mm，{tool} 最短只有 {reach.lo:g} mm"
        if todo:
            todo.append(f"工具也要换长一点的（{short}）")
        else:
            out, todo = [advice("longer_tool", f"换长一点的工具：{short}", reprint=False)], ["把工具要伸的路改短"]
    return out + [advice("tool_channel", "；".join(todo))]


def _gap_txt(b: dict) -> str:
    if "pin_can_move_mm" in b:
        return f" 挡住销（销只能走 {b['pin_can_move_mm']:.2f} mm）"
    if "tool_can_follow_mm" in b:
        return f" 挡住工具（工具跟着销只能走 {b['tool_can_follow_mm']:.2f} mm）"
    return f" 挡住工具（离销端 {b['distance_from_pin_end_mm']:.2f} mm）"
