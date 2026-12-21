"""Pushing the pin back out: room for the tool, its reach, and a way out for the pin."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from . import geom
from .context import StepContext
from .core import FAIL, PASS, Item, _bad_parts, unchecked
from .package import Package, Step

HAND_ROOM = 10.0        # mm around the tool: material this close decides how far the tool must reach in


def _removal_item(pkg: Package, ctx: StepContext, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    sid = step.id
    tool_key = step.raw.get("removal_tool")
    bad = _bad_parts(pkg, [step.part] + ctx.installed)
    if bad:
        return unchecked(iid, sid, title, "；".join(bad), deps)
    if ctx.pin_problems:
        return unchecked(iid, sid, title, "销的模型和说明对不上", deps)
    tool_d = pkg.spec_dim(pkg.tools, tool_key, "diameter", f"tools.{tool_key}")
    reach = pkg.spec_dim(pkg.tools, tool_key, "reach", f"tools.{tool_key}")
    if tool_d is None or reach is None:
        return unchecked(iid, sid, title, "说明里没写顶销用什么工具（tools 的直径、长度）", deps)
    if not tool_d.trusted or not reach.trusted:
        return unchecked(iid, sid, title, "工具尺寸是估的又没写误差范围，要复测", deps)
    tool_label = pkg.tools[tool_key].get("label", tool_key)
    names = ctx.installed
    pb = ctx.pin_box
    hole_z = [z for h in ctx.through for z in ctx.hole_local(h)[1]]
    r_tool = tool_d.hi / 2
    hole_parts = {h.part for h in ctx.through}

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
            need = max(hole_z) - pb.min.Z + 0.5
            corridor = geom.cylinder_z(r_tool, world_lo, pb.min.Z + need)
            tool_len = pb.min.Z + need - world_lo
            side = "从下面往上顶（销从入口那头退出）"
        else:               # pin continues downwards, tool pushes from above
            need = pb.max.Z - min(hole_z) + 0.5
            corridor = geom.cylinder_z(r_tool, pb.max.Z - need, world_hi)
            tool_len = world_hi - (pb.max.Z - need)
            side = "从上面往下顶（销从另一头穿出去）"
        out = {"side": side, "stroke_mm": round(need, 3), "tool_length_needed_mm": round(tool_len, 2), "blocked_by": []}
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
            out["tool_too_short"] = f"工具要伸 {tool_len:.1f} mm，{tool_label} 最短只有 {reach.lo:g} mm"
        out["ok"] = not out["blocked_by"] and "tool_too_short" not in out
        return out

    tries = [attempt(+1, []), attempt(-1, [])]
    last = [n for n in pkg.installed_at_end() if n not in names and n != step.part]
    later = "（后面还要装 " + "、".join(pkg.parts[n].label for n in last) + "，装完以后没查）" if last else ""
    details: dict[str, Any] = {"installed_later": last, "tool": tool_label, "tool_diameter_mm": tool_d.hi, "direct": tries}
    if any(t["ok"] for t in tries):
        ok = next(t for t in tries if t["ok"])
        return Item(iid, sid, title, PASS, f"能直接顶出：{ok['side']}，用 {tool_label}{later}", details, deps)
    # try again with the blocking parts taken off
    after = []
    for d, t in zip((+1, -1), tries):
        # peel off one layer of blocking parts at a time; the part that holds the pin cannot go
        off: list[str] = []
        while not t["ok"]:
            blockers = [n for n in dict.fromkeys(b["part"] for b in t["blocked_by"]) if n not in off]
            if not blockers or hole_parts & set(blockers):
                break
            off += blockers
            t = attempt(d, off)
            t["removed_first"] = list(off)
        if off:
            after.append(t)
    details["after_removing"] = after
    blocked_txt = "；".join(
        f"{t['side']}：" + "、".join(f"{pkg.parts[b['part']].label}{_gap_txt(b)}" for b in t["blocked_by"]) +
        (f"；{t['tool_too_short']}" if t.get("tool_too_short") else "")
        for t in tries)
    good = [r for r in after if r["ok"]]
    if good:
        first = min(good, key=lambda r: len(r["removed_first"]))
        rem = "、".join(pkg.parts[n].label for n in first["removed_first"])
        return Item(iid, sid, title, FAIL,
                    f"不能直接顶出（{blocked_txt}）。先拆 {rem} 以后能{first['side']}；"
                    f"拆 {rem} 之前还要拆哪些件本轮未查", details, deps)
    return Item(iid, sid, title, FAIL, f"顶不出来，把能拆的挡路件都拆了也不行（{blocked_txt}）", details, deps)


def _gap_txt(b: dict) -> str:
    if "pin_can_move_mm" in b:
        return f" 挡住销（销只能走 {b['pin_can_move_mm']:.2f} mm）"
    return f" 挡住工具（离销端 {b['distance_from_pin_end_mm']:.2f} mm）"
