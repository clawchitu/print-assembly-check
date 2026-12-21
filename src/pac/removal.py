"""Pushing the pin back out: room for the tool, its reach, and a way out for the pin."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from . import geom
from .context import ENGAGE_MIN, StepContext
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, unchecked
from .locating import _hole_range, _untrusted
from .package import Package, Step

PUSH_DEPTH = 1.0        # mm, estimated: how deep the end of the pin has to be solid for a tool to push on it
HAND_ROOM = 10.0        # mm, estimated, around the tool: material this close decides how far the tool must reach in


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
    threads = [h.label for h in ctx.through if h.fit == "self_tap"]
    if threads:
        return unchecked(iid, sid, title, f"螺丝咬在 {'、'.join(threads)} 里，要拧出来，不能顶；拧出来的路没查", deps)
    tool_d = pkg.spec_dim(pkg.tools, tool_key, "diameter", f"tools.{tool_key}")
    reach = pkg.spec_dim(pkg.tools, tool_key, "reach", f"tools.{tool_key}")
    if tool_d is None or reach is None:
        return unchecked(iid, sid, title, "说明里没写顶销用什么工具（tools 的直径、长度）", deps)
    if not tool_d.trusted or not reach.trusted:
        return unchecked(iid, sid, title, "工具尺寸是估的又没写误差范围，要复测", deps)
    why = _untrusted(tool_d, ctx.through)
    if why:
        return unchecked(iid, sid, title, why, deps)
    tool_label = pkg.tools[tool_key].get("label", tool_key)
    names = ctx.installed
    pb = ctx.pin_box
    r_tool = tool_d.hi / 2
    hole_parts = {h.part for h in ctx.through} | {u["part"] for u in ctx.undeclared}
    # the tool follows the pin through every bore, so it has to be thinner than the narrowest
    room = [(h.label, _hole_range(h, ctx.matches[h.id])) for h in ctx.through if ctx.matches[h.id].found]
    if any(hi - tool_d.lo <= 0 for _, (_, hi) in room):
        thick = "、".join(n for n, (_, hi) in room if hi - tool_d.lo <= 0)
        return failed(iid, sid, title, "tool_too_thick", f"顶不出来：{tool_label} 比 {thick} 的孔粗，伸不进去", {"tool": tool_label}, deps,
                      # a wider hole would no longer hold the pin
                      [advice("thinner_tool", f"换细一点的工具，要细过 {min(lo for _, (lo, _) in room):.2f} mm", reprint=False)])
    if any(lo - tool_d.hi <= 0 for _, (lo, _) in room):
        close = "、".join(n for n, (lo, _) in room if lo - tool_d.hi <= 0)
        return unchecked(iid, sid, title, f"{tool_label} 和 {close} 的孔差不多粗，按误差范围不一定伸得进去，要量", deps)

    # what the pin runs in: the declared spans, the bores as modelled, and any other bore on the way
    all_bores = {n: ctx.known_bores(n) for n in names}
    spans = [tuple(sorted(ctx.hole_local(h)[1])) for h in ctx.through]
    spans += [(m.z0, m.z1) for m in ctx.matches.values() if m.found]

    top = max(s.z1 for s in ctx.segments)

    def stroke(direction: int, obst: list[str]) -> float:
        """How far the pin has to go until it is in no bore any more."""
        need = (max(z for s in spans for z in s) - pb.min.Z if direction > 0 else pb.max.Z - min(z for s in spans for z in s)) + 0.5
        # a point or a rounded end belongs to the cylinder next to it
        pin = [(pb.min.Z if s is ctx.segments[0] else s.z0, max(pb.max.Z, s.z1) if s.z1 >= top else s.z1, s.hi) for s in ctx.segments]
        todo = [(b, s) for n in obst for b in all_bores[n] for s in pin if b[2] / 2 <= s[2] / 2 + 0.5]
        moved = True
        while moved:            # out of one bore, a thicker part of the pin may have come into another
            moved = False
            for (z0, z1, _), (low, high, _) in todo:
                if min(high + direction * need, z1) - max(low + direction * need, z0) > ENGAGE_MIN:
                    need = (z1 - low if direction > 0 else high - z0) + 0.5
                    moved = True
        return need

    @lru_cache(maxsize=None)
    def around_tool(n: str) -> tuple[float, float] | None:
        """Heights a part takes up where the tool and the hand holding it have to be."""
        far = 1e4
        _, box = geom.common_volume(ctx.local(n), geom.cylinder_z(r_tool + HAND_ROOM, -far, far))
        return (box.min.Z, box.max.Z) if box else None

    def attempt(direction: int, removed: list[str]) -> dict:
        obst = [n for n in names if n not in removed]
        # the tool comes in from outside everything that is still installed around it
        ext = [e for e in map(around_tool, obst) if e]
        world_lo = min([pb.min.Z] + [e[0] for e in ext]) - 1
        world_hi = max([pb.max.Z] + [e[1] for e in ext]) + 1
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
        out = {"side": side, "stroke_mm": round(need, 3), "tool_length_needed_mm": round(tool_len, 2), "blocked_by": [], "doubts": []}
        for n in obst:
            vol, box = geom.common_volume(ctx.local(n), corridor)
            if vol > 0:
                gap = (pb.min.Z - box.max.Z) if direction > 0 else (box.min.Z - pb.max.Z)
                out["blocked_by"].append({"part": n, "what": "工具进不去", "distance_from_pin_end_mm": round(max(gap, 0.0), 3)})
        ex = ctx.sweep(ctx.pin, obst, float(direction), need)
        if ex:
            t, who, vol, box = ex
            out["blocked_by"].append({"part": who, "what": "销退出的路被挡", "pin_can_move_mm": round(t, 3)})
        if tool_len > reach.lo:
            # what makes the way in so long: the parts that reach furthest out on the tool's side
            edge = world_lo + 1 if direction > 0 else world_hi - 1
            out["far_parts"] = [n for n in obst if (e := around_tool(n)) and abs((e[0] if direction > 0 else e[1]) - edge) < 1e-6]
            out["tool_too_short"] = f"工具要伸 {tool_len:.1f} mm，{tool_label} 最短只有 {reach.lo:g} mm"
        out["ok"] = not out["blocked_by"] and "tool_too_short" not in out
        if out["ok"]:
            # out of the holes is not yet out of the assembly
            gone = (world_hi - pb.min.Z if direction > 0 else pb.max.Z - world_lo) + 1
            then = ctx.sweep(ctx.pin, obst, float(direction), gone - need, need) if gone > need else None
            if then:
                out["then_blocked_by"] = {"part": then[1], "after_mm": round(then[0] - need, 3)}
                out["doubts"].append(f"顶出孔以后碰到 {pkg.parts[then[1]].label}，能不能从旁边拿出来没查")
            out["doubts"] += [f"路上 {pkg.parts[n].label} 有贴着销的地方，不是说明里的圆孔" for n in ctx.snug(direction, world_hi if direction > 0 else world_lo, obst)]
            # the tool needs something to push on: the end of the pin has to be solid in the middle
            z0 = pb.min.Z if direction > 0 else pb.max.Z - PUSH_DEPTH
            core = geom.cylinder_z(0.2 * r_tool, z0, z0 + PUSH_DEPTH)
            if geom.common_volume(ctx.pin, core)[0] < 0.9 * core.volume:
                out["doubts"].append(f"销的这一头是空心的，{tool_label} 可能会伸进去，顶不到")
        return out

    tries = [attempt(+1, []), attempt(-1, [])]
    last = [n for n in pkg.installed_at_end() if n not in names and n != step.part]
    later = "（后面还要装 " + "、".join(pkg.parts[n].label for n in last) + "，装完以后没查）" if last else ""
    details: dict[str, Any] = {"installed_later": last, "tool": tool_label, "tool_diameter_mm": tool_d.hi, "direct": tries}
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
    way = _channel(pkg, tries[0], hole_parts)
    good = [r for r in after if r["ok"]]
    if good:
        first = min(good, key=lambda r: (len(r["doubts"]) > 0, len(r["removed_first"])))
        rem = "、".join(pkg.parts[n].label for n in first["removed_first"])
        return failed(iid, sid, title, "blocked_removable", f"不能直接顶出：{blocked_txt}", details, deps,
                      [advice("remove_first", f"先拆 {rem}，再{first['side'].partition('（')[0]}", reprint=False,
                              verified=not first["doubts"]), *way],
                      [f"拆 {rem} 之前还要拆哪些件，本轮未查", *first["doubts"], *([later.strip("（）")] if later else [])])
    return failed(iid, sid, title, "blocked", ("顶不出来，把能拆的挡路件都拆了也不行：" if after else "顶不出来：") + blocked_txt,
                  details, deps, way)


def _channel(pkg: Package, t: dict, hole_parts: set[str]) -> list[dict]:
    """What to change in the model so that the pin can be pushed back out the way it came in (attempt `t`)."""
    tools = [b for b in t["blocked_by"] if "distance_from_pin_end_mm" in b]
    if any(b["part"] in hole_parts and b["distance_from_pin_end_mm"] == 0 for b in tools):
        return []           # the pin's own hole is in the way: it is the hole that is wrong
    todo = []
    if tools:
        near = min(tools, key=lambda b: b["distance_from_pin_end_mm"])
        todo.append(f"在销的另一头给顶出工具留通道（现在离销端 {near['distance_from_pin_end_mm']:.2f} mm 就是 {pkg.parts[near['part']].label}）")
    todo += [f"给销留出退出的路（现在往回走 {b['pin_can_move_mm']:.2f} mm 就碰到 {pkg.parts[b['part']].label}）"
             for b in t["blocked_by"] if "pin_can_move_mm" in b]
    if "tool_too_short" in t:
        todo.append(f"把工具要伸的路改短，或换长一点的工具（现在{t['tool_too_short']}）")
    return [advice("tool_channel", "；".join(todo))]


def _gap_txt(b: dict) -> str:
    if "pin_can_move_mm" in b:
        return f" 挡住销（销只能走 {b['pin_can_move_mm']:.2f} mm）"
    return f" 挡住工具（离销端 {b['distance_from_pin_end_mm']:.2f} mm）"
