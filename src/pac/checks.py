"""The checks of an insert step."""
from __future__ import annotations

import math
from typing import Any

import build123d as bd

from . import geom, motion, shallow, sleeves
from .context import StepContext, _undeclared_text
from .core import FAIL, FIX_DESCRIPTION, PASS, UNCHECKED, Item, _bad_parts, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, engine_limit, measured, of_faults
from .head import head_item, tool_item
from .fits import _entry_item, _fits_item, _layers, _press_item, no_depth
from .locating import Session
from .package import Hole, Package, Step
from .overrun import overrun_item
from .removal import _removal_item
from .sizes import compare, unseen_text
from .washers import WHATEVER_HEAD, WONT_FIT, washer_faults, washers_open
from .rough import MODEL_SLACK, add_evidence, doubt, holes_in, surely
from .route import SIDE_DIRS


def check_insert(sess: Session, step: Step) -> list[Item]:
    pkg, sid = sess.pkg, step.id
    ctx = sess.ctx(step)
    spec = pkg.parts[step.part].spec
    dims = [f"standard_parts.{spec}.diameter"]
    hole_parts = list(dict.fromkeys(h.part for h in ctx.through))
    everything = [step.part, *step.raw.get("with", [])] + ctx.installed
    fit_deps = [step.part] + hole_parts + dims
    tool = [f"tools.{step.raw.get('removal_tool')}"]
    layers: dict[str, Any] = {}

    def but_for_gaps(item: Item) -> Item:
        """An item that was worked out as if the holes with a gap in the wall were fine: what is wrong stays wrong, nothing is passed."""
        if not ctx.gaps:
            return item
        if item.status == FAIL:
            item.unknowns.append(ctx.gaps)
            return item
        return Item(item.id, item.step, item.title, UNCHECKED, f"未查：{ctx.gaps}。除了这个：{item.summary.removeprefix('未查：')}",
                    {k: v for k, v in item.details.items() if k != "reason"}, item.depends_on)

    def with_layers(fn):
        def run(iid, title, deps):
            if not layers:
                layers["v"] = _layers(sess, step)
            rows, why, pin = layers["v"]
            if not why and not rows:
                return unchecked(iid, sid, title, ctx.gaps, deps)
            item = fn(sess, step, iid, title, deps, rows, why, pin)
            return item if why else but_for_gaps(item)
        return run

    def path(iid, title, deps):
        try:
            item = _path_item(pkg, ctx, iid, title, deps)
            if item.status == PASS and any(h.fit in ("thread", "self_tap") for h in ctx.through):
                wide = pkg.spec_dim(pkg.standard, spec, "head_diameter", f"standard_parts.{spec}")
                height = pkg.spec_dim(pkg.standard, spec, "head_height", f"standard_parts.{spec}")
                if (wide and wide.range) or (height and height.range):
                    r = max(geom.reach_from_axis(ctx.pin), wide.hi / 2 if wide else 0.)
                    for n in ctx.installed:
                        wall = motion.Part(ctx.local(n))
                        pad = MODEL_SLACK if pkg.parts[n].model == "schematic" else 0.
                        if motion.rod(n, wall, r + pad, ctx.seat, min(wall.body.box[1][2] + 1, ctx.seat + item.details["travel_mm"])).status != PASS:
                            return unchecked(iid, sid, title, f"头取最大时，经过 {pkg.parts[n].label} 过不过得去证不出，要量头多大", deps)
            return item
        except motion.Unproved as exc:
            return unchecked(iid, sid, title, f"沿销轴从起点平移，{exc}", deps)

    items = []
    for key, title, deps, fn in (
        ("pin", "销的模型和说明对得上", [step.part, *step.raw.get("with", [])] + dims, lambda *a: _pin_item(pkg, ctx, step, *a)),
        ("holes", "孔和说明对得上（逐段）", list(dict.fromkeys(hole_parts + everything)),
         lambda *a: _holes_item(pkg, ctx, hole_parts, *a)),
        ("path", "整段直插：沿销轴一路压到底", everything, path),
        ("fits", "每层配合（按设计值）", list(dict.fromkeys(fit_deps + everything)), with_layers(_fits_item)),
        ("press", "压不压得动：一根销几处紧配合", list(dict.fromkeys(fit_deps + everything)), with_layers(_press_item)),
        ("entry", "找孔：每层入口容许偏多少、实际会偏多少（含导向）", list(dict.fromkeys(hole_parts + dims + everything)), with_layers(_entry_item)),
        ("removal", "反向顶出：刚装完这一步时能不能把销顶出来", everything + tool,
         lambda *a: but_for_gaps(_removal_item(pkg, ctx, step, *a))),
    ):
        iid = f"{sid}.{key}"
        items.append(guarded(iid, sid, title, deps, lambda: fn(iid, title, deps)))
    if any(h.fit in ("thread", "self_tap") for h in ctx.through):
        iid, title = f"{sid}.overrun", "螺丝会不会太长：尖前面还有多远"
        items.append(guarded(iid, sid, title, everything + dims, lambda: overrun_item(sess, step, iid, title, everything + dims)))
        head = (f"{sid}.head", "螺丝头周围放不放得下")
        item = guarded(head[0], sid, head[1], everything + dims, lambda: head_item(sess, step, *head, everything + dims))
        first = ctx.through[0]
        if item.status == PASS and not step.raw.get("with") and first.fit in ("slip", "loose") and first.diameter.hi >= min(item.details["head_diameter_mm"], pkg.spec_dim(pkg.standard, spec, "head_diameter", f"standard_parts.{spec}").lo):
            item.summary += f"；提醒：{first.label} 的孔可能比头还大，未判断头能否压住盖板"
        items.append(item)
    if step.raw.get("tool") or any(h.fit in ("thread", "self_tap") for h in ctx.through):
        turn, turned = (f"{sid}.tool", "工具够不够得着螺丝头"), everything + [f"tools.{step.raw.get('tool')}"]
        items.append(guarded(turn[0], sid, turn[1], turned, lambda: tool_item(sess, step, *turn, turned)))
    items.append(unchecked(f"{sid}.sight", sid, "视线：装的时候看不看得见下面的孔", "视线本轮不做（第二轮做）", []))
    items.append(unchecked(f"{sid}.print_fit", sid, "打印出来以后的松紧",
                           "没有同机同料的试片数据，只报了设计值", fit_deps))
    return items


def _pin_item(pkg: Package, ctx: StepContext, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    bad = _bad_parts(pkg, [step.part])
    if bad:
        return unchecked(iid, step.id, title, "；".join(bad), deps)
    if ctx.pin_problems and not ctx.pin_mismatch:
        return unchecked(iid, step.id, title, "；".join(ctx.pin_problems), deps)
    if ctx.pin_problems:
        return failed(iid, step.id, title, "pin_mismatch", "；".join(ctx.pin_problems), {"problems": ctx.pin_problems}, deps, [FIX_DESCRIPTION],
                      evidence=lambda: of_faults([(f, None) for f in ctx.pin_faults], pkg.parts[step.part].shape.bounding_box().center(), step.part))
    spec = pkg.parts[step.part].spec
    if under := step.raw.get("with"):
        if bad := _bad_parts(pkg, under):
            return unchecked(iid, step.id, title, "；".join(bad), deps)
        d = pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")
        if d is None:
            return unchecked(iid, step.id, title, "说明里没写螺丝的直径，垫片套不套得进看不出来", deps)
        if faults := washer_faults(ctx, d):
            own = compare(pkg, step, step.part).faults          # with a head that is off, too wide a washer may still be right
            wont = any(f.key in (WHATEVER_HEAD if own else WONT_FIT) for f in faults)
            who = step.part if own else under[0]
            about, texts = {"screw_off": True} if own else {"only": list(under)}, [f.text for f in (*own, *faults)]
            return failed(iid, step.id, title, "washer_misfit" if wont else "pin_mismatch", "；".join(texts), {"problems": texts} | about, deps, [FIX_DESCRIPTION],
                          evidence=lambda: of_faults([(f, None) for f in (*own, *faults)], pkg.parts[who].shape.bounding_box().center(), who))
    sized = {n: compare(pkg, step, n) for n in (step.part, *(under or []))}
    if wrong := [(n, f) for n, s in sized.items() for f in s.faults]:
        texts, who = [f.text for _, f in wrong], wrong[0][0]
        return failed(iid, step.id, title, "pin_mismatch", "；".join(texts), {"problems": texts} | ({} if step.part in (at := [n for n, _ in wrong]) else {"only": at}), deps, [FIX_DESCRIPTION],
                      evidence=lambda: of_faults([(f, None) for _, f in wrong], pkg.parts[who].shape.bounding_box().center(), who))
    guess = [zh for k, zh in (("diameter", "直径"), ("length", "长度"))
             if (d := pkg.spec_dim(pkg.standard, spec, k, f"standard_parts.{spec}")) and not d.trusted]
    if guess:
        return unchecked(iid, step.id, title, f"销的{'、'.join(guess)}是估的又没写误差范围，要复测", deps)
    lost = [zh for k, zh in (("diameter", "直径"), ("length", "长度"))
            if pkg.spec_dim(pkg.standard, spec, k, f"standard_parts.{spec}") is None]
    if lost:
        return unchecked(iid, step.id, title, f"没写销的{'、'.join(lost)}", deps, [f"standard_parts.{spec}"])
    if hidden := (washers_open(ctx) if under else []) + [unseen_text(pkg, n, s) for n, s in sized.items() if s.unseen or s.guessed]:
        return unchecked(iid, step.id, title, "；".join(hidden), deps)
    more = [n for n, s in sized.items() if s.agree]
    return Item(iid, step.id, title, PASS, "模型里的销在说明写的轴线上，直径和长度也一致" + (f"；{'、'.join(pkg.parts[n].label for n in more)} 的头、垫片尺寸也一致" if more else ""), {}, deps)


def _holes_item(pkg: Package, ctx: StepContext, hole_parts: list[str], iid: str, title: str, deps: list[str]) -> Item:
    sid = ctx.step.id
    bad = _bad_parts(pkg, hole_parts)
    if bad:
        return unchecked(iid, sid, title, "；".join(bad), deps)
    rows = []
    for h in ctx.through:
        m = ctx.matches[h.id]
        rows.append({"hole": h.id, "label": h.label, "found": m.found, "diameter": None if m.diameter is None else round(m.diameter, 3),
                     "z": [None if z is None else round(z, 3) for z in (m.z0, m.z1)], "offset_mm": None if m.offset is None else round(m.offset, 3),
                     "open": m.is_open, "entry_chamfer_mm": round(m.entry_chamfer, 3), "problems": m.problems})
    if vague := holes_in(pkg, ctx.through):
        return Item(iid, sid, title, UNCHECKED, f"未查：{vague}", {"holes": rows}, deps)
    probs = [f"{h.label}（{h.id}）{'；'.join(f.text for f in m.faults)}" for h in ctx.through if (m := ctx.matches[h.id]).faults]
    if probs:
        return failed(iid, sid, title, "hole_mismatch", "；".join(probs), {"holes": rows, "at_odds": [r["hole"] for r in rows if r["problems"]]}, deps, [FIX_DESCRIPTION],
                      evidence=lambda: of_faults([(f, h) for h in ctx.through for f in ctx.matches[h.id].faults], ctx.fault_point))
    if ctx.gaps:
        return Item(iid, sid, title, UNCHECKED, f"未查：{ctx.gaps}", {"holes": rows}, deps)
    said = [h for h in ctx.through if not ctx.matches[h.id].drawn]
    if said:
        return Item(iid, sid, title, UNCHECKED, f"未查：{'、'.join(h.label for h in said)} 模型里没画，位置和深度按说明，没有东西可对", {"holes": rows}, deps)
    others = _bad_parts(pkg, ctx.installed + [ctx.moving])
    unseen = _bad_parts(pkg, ctx.installed)
    if unseen:     # a bore nobody listed could be in the unusable part
        return Item(iid, sid, title, UNCHECKED, f"未查：写了的 {len(rows)} 段孔都对，但有没有漏写的孔查不了："
                    f"{'；'.join(unseen)}", {"holes": rows}, deps)
    if others:
        return Item(iid, sid, title, PASS, f"{len(rows)} 段孔都在销轴上找到了，孔径和位置和说明一致"
                    f"（有没有漏写的孔没查：{'；'.join(others)}）", {"holes": rows}, deps)
    if ctx.undeclared:
        return Item(iid, sid, title, UNCHECKED, f"未查：销还穿过说明里没写的孔：{_undeclared_text(pkg, ctx)}。"
                    "写上它在那里多紧才算得全", {"holes": rows, "undeclared": ctx.undeclared, "fields": [f"steps.{sid}.through"]}, deps)
    hidden = ctx.hidden
    return Item(iid, sid, title, PASS, f"{len(rows)} 段孔都在销轴上找到了，孔径和位置和说明一致" + (f"；{sleeves.text(pkg, hidden)}" if hidden else "")
                + "".join(f"；{pkg.parts[n].label} 更宽的那段 Ø{d:.2f}，螺丝杆在里面够松，不用写" + ("；螺丝头坐在里面，头周围见「螺丝头周围放不放得下」" if headed else "") for n, d, headed in ctx.wider),
                {"holes": rows} | ({"hidden": hidden} if hidden else {}), deps)


def _hole_at(ctx: StepContext, z: float, part: str) -> Hole | None:
    """The declared hole at height `z`. Where two layers touch, the one of `part` (what was hit) comes first."""
    near = []
    for h in ctx.through:
        lo, hi = sorted(ctx.hole_local(h)[1])
        off = max(lo - z, z - hi, 0.0)
        if off <= 0.05:
            near.append((h.part != part, off, h.id, h))
    return min(near, key=lambda x: x[:3])[3] if near else None


def _layer_at(ctx: StepContext, z: float, part: str) -> str:
    h = _hole_at(ctx, z, part)
    return f"{h.label}（{h.id}）" if h else "不在任何一层孔里（途中）"


def _clear(ctx: StepContext, part: str, S: float) -> bool:
    try:
        return ctx.sweep(bd.Pos(0, 0, S) * ctx.pin, [part], -1.0, S) is None
    except motion.Unproved:         # stays unsure: another part may still be found to be in the way for certain
        return False


def _tops(ctx: StepContext) -> list[float]:
    return [max(max(ctx.hole_local(h)[1]), m.mouth if (m := ctx.matches.get(h.id)) and m.found else -math.inf) for h in ctx.through]


def blocked_by_these(pkg: Package, step: Step, item: Item, names: list[str], open_: list[Hole]) -> Item | None:
    """The way of the pin alone as if only these parts were there, with all the room it wants in the holes `open_`: the
    failure, when something stops it even so."""
    ctx = StepContext(pkg, step)
    ctx.installed = [n for n in ctx.installed if n in names]
    for h in open_:
        if h.part in names:
            ctx.make_room(h)
    try:
        got = _down(pkg, ctx, item.id, item.title, item.depends_on, _tops(ctx), [], item.details["travel_mm"])
    except motion.Unproved:
        return None
    return got if got.status == FAIL else None


def _path_item(pkg: Package, ctx: StepContext, iid: str, title: str, deps: list[str]) -> Item:
    bad = _bad_parts(pkg, deps)
    if bad:
        return unchecked(iid, ctx.step.id, title, "；".join(bad), deps)
    if ctx.pin_problems:
        return unchecked(iid, ctx.step.id, title, "销的模型和说明对不上，拿它试插没有意义", deps)
    if ctx.not_reached:
        return failed(iid, ctx.step.id, title, "not_reached", "按模型里装好的位置，销没有进到 " +
                      "、".join(f"{h.label}（{h.id}）" for h in ctx.not_reached) + "：销的位置或孔的位置写错了，或者销太短",
                      {"not_reached": [h.id for h in ctx.not_reached]}, deps, evidence=lambda: no_depth(ctx, ctx.not_reached))
    # from the mouth in the model: one that is declared too low must not hide what is in the way above it
    tops = _tops(ctx)
    pin_bottom = ctx.pin_box.min.Z
    under = ctx.step.raw.get("with", [])
    start = max(tops) + ctx.approach - pin_bottom
    out = motion.outside([geom.body(ctx.pin), *(geom.body(ctx.local(n)) for n in under)], (geom.body(ctx.local(n)) for n in ctx.installed), start)

    def down(S: float) -> Item:
        return _down(pkg, ctx, iid, title, deps, tops, under, S)
    try:
        whole = down(out)
    except motion.Unproved as exc:
        whole = unchecked(iid, ctx.step.id, title, str(exc), deps)
    if whole.status == PASS or out <= start:
        return whole
    asked = down(start)
    if asked.status != PASS:
        return asked
    # from where it is said to start it is clear; what is in the way further out leaves the sides
    side = motion.from_the_side(
        {n: bd.Pos(0, 0, start) * s for n, s in (("", ctx.pin), *((n, ctx.local(n)) for n in under))}, {n: ctx.local(n) for n in ctx.installed}, SIDE_DIRS,
        lambda m, f: MODEL_SLACK if "schematic" in [pkg.parts[n].model for n in (m, f) if n] else 0.0)
    if side:
        turn = bd.Vector(math.cos(side[0]), math.sin(side[0]), 0)
        asked.details |= {"side_dir": [round(v, 6) + 0.0 for v in ctx.plane.from_local_coords(turn) - ctx.plane.from_local_coords(bd.Vector(0, 0, 0))], "side_travel_mm": round(side[2], 3)}
        asked.summary = f"从侧面拿进来，再{asked.summary}"
        return asked
    if whole.status == FAIL:
        round_ = ctx.segments if geom.plain_stack(ctx.pin, ctx.pin_shafts) else []
        hole = max(h.diameter.hi for h in ctx.through) / 2 + 0.05
        if motion.shut_in([s for n in ctx.installed if pkg.parts[n].model == "exact" for s in ctx.local(n).solids()], pin_bottom + start, max(tops), hole,
                          lambda lid: max((s.lo for s in round_ if s.z1 <= lid), default=0.0), ctx.pin_radius):
            return whole
    return Item(iid, ctx.step.id, title, UNCHECKED, f"未查：从入口上方 {ctx.approach:g} mm 压到底不碰，可再往外直着进不来（{whole.summary}），试了 {SIDE_DIRS} 个侧向也没找到能进来的路", asked.details, deps)


def _too_shallow(pkg: Package, ctx: StepContext, name: str, shape: bd.Shape, fixed: list[str], S: float, holed: list[str] = ()) -> tuple[str, dict] | None:
    """(why, details) when what stops this part on its way is no deeper than printed faces may be off. `holed`: what the pin goes
    through. It has to stay clear of that too when it gives way, unless it is stopped there anyhow, which is told apart from this."""
    def met(x: float, y: float, z: float, by: list[str]) -> bool:
        return ctx.sweep(bd.Pos(x, y, S + z) * shape, by, -1.0, S) is not None

    def clear(*by: float) -> bool:
        try:
            return not met(*by, walls)
        except motion.Unproved:
            return False
    try:
        pairs = [(name, f) for f in fixed if met(0, 0, 0, [f])]
        walls = [*fixed, *(() if met(0, 0, 0, holed) else holed)]
    except motion.Unproved:
        return None
    most = shallow.limit(pkg, pairs)
    got = shallow.depth(most, clear)
    return (shallow.text(pkg, pairs, got, most, ctx.plane), shallow.details(pairs, got, most, ctx.plane)) if got else None


def _down(pkg: Package, ctx: StepContext, iid: str, title: str, deps: list[str], tops: list[float], under: list[str], S: float) -> Item:
    """From S (pin well above the entry) down to 0 (final position)."""
    pin_bottom = ctx.pin_box.min.Z
    rough = ctx.rough(ctx.installed, ctx.swept(0.0, S), "销走的路", ctx.pin_solid(-1), relieved=True)
    for r in rough:         # a rod is more than the pin where that is hollow or not round; the real part is no more than its hull
        if r["verdict"] == "unsure" and r["model"] == "envelope" and _clear(ctx, r["part"], S):
            r["verdict"] = "clear"
    for n in under:
        b = ctx.local(n).bounding_box()
        rough += ctx.rough(ctx.installed, [(geom.reach_from_axis(ctx.local(n)), b.min.Z, b.max.Z + S)], f"{pkg.parts[n].label}走的路", False, relieved=True)
    sure = {r["part"] for r in rough if r["verdict"] == "blocks"}
    firm = [n for n in ctx.installed if pkg.parts[n].model == "exact" or n in sure]
    res = unproved = None
    try:
        res = ctx.sweep(bd.Pos(0, 0, S) * ctx.pin, firm, -1.0, S)
    except motion.Unproved as exc:      # a washer may still be stopped for certain
        unproved = exc
    final = ctx.hit(ctx.pin, firm)
    details = {"resolution_mm": motion.RESOLUTION, "travel_mm": round(S, 3), "approach_mm": ctx.approach, "sample_step_mm": ctx.sweep_step,
               "final_position_clear": final is None, "passed_through": [h.id for h in ctx.passed]} | ({"rough_models": rough} if rough else {})
    passed = ("；装好以后销不在 " + "、".join(f"{h.label}（{h.id}）" for h in ctx.passed) + " 里，只是路过") if ctx.passed else ""
    # what is only touched a little is kept for the end: something else may be in the way for certain
    holed, near = {h.part for h in ctx.through}, []
    if res is not None and res[1] not in holed and (note := _too_shallow(pkg, ctx, ctx.step.part, ctx.pin, [n for n in firm if n not in holed], S, [n for n in firm if n in holed])):
        near, res = [note], None
        try:
            res = ctx.sweep(bd.Pos(0, 0, S) * ctx.pin, [n for n in firm if n in holed], -1.0, S)
        except motion.Unproved as exc:
            unproved = exc
    for n in under if res is None else []:
        thick = ctx.local(n).bounding_box().size.Z
        if meets := ctx.sweep(bd.Pos(0, 0, S) * ctx.local(n), firm, -1.0, S, step=min(ctx.sweep_step, max(0.05, thick / 2))):
            t, who, vol, _ = meets
            if note := _too_shallow(pkg, ctx, n, ctx.local(n), firm, S):
                near.append(note)
                continue
            return failed(iid, ctx.step.id, title, "blocked", f"{pkg.parts[n].label} 放不到位：还差 {S - t:.2f} mm 时碰到 {pkg.parts[who].label}",
                          details | {"first_contact": {"part": who, "of": n, "remaining_mm": round(S - t, 3), "volume_mm3": round(vol, 5)}}, deps,
                          evidence=lambda: Evidence([who], [], [measured("remaining", "离装到位还差", S - t)],
                                                    [computed_limit("remaining_needed", "离装到位", "<=", 0, "要压到底", of="remaining")],
                                                    [anchor(pkg.parts[n].shape.bounding_box().center(), f"{pkg.parts[n].label} 碰到 {pkg.parts[who].label}", who, "remaining")]))
    if unproved:
        raise unproved
    if near and res is None:
        return Item(iid, ctx.step.id, title, UNCHECKED, "未查：" + "。".join(t for t, _ in near), details | {"shallow": [d for _, d in near]}, deps)
    if res is None and any(r["verdict"] == "unsure" for r in rough):
        return Item(iid, ctx.step.id, title, UNCHECKED, "未查：" + "；".join(doubt(pkg, r) for r in rough if r["verdict"] == "unsure") + "。别的件都不碰", details, deps)
    if res is None:
        details["clearance_lower_mm"] = 0.0
        return Item(iid, title=title, step=ctx.step.id, status=PASS,
                    summary=f"按模型尺寸，从入口上方 {S + pin_bottom - max(tops):g} mm 一路压到底（说明写 {ctx.approach:g} mm），沿途和到位后都不碰（说明写了紧配合、自攻的孔壁除外）{passed}",
                    details=details, depends_on=deps)
    t, who, vol, box = res
    s_left = S - t                       # distance still to go when it first touches
    tip_z = pin_bottom + s_left          # local height; the axis point can be anywhere on the axis
    deep = max(tops) - tip_z             # below the first hole's mouth
    where = _layer_at(ctx, tip_z, who)
    inner = _hole_at(ctx, (box.min.Z + box.max.Z) / 2, who)
    touch = _layer_at(ctx, (box.min.Z + box.max.Z) / 2, who)
    tip_w = ctx.plane.from_local_coords(bd.Vector(0, 0, tip_z))
    details.update(first_contact={"part": who, "hole": inner.id if inner else None, "remaining_mm": round(s_left, 3), "tip_depth_mm": round(deep, 3),
                                  "tip_world": [round(tip_w.X, 3), round(tip_w.Y, 3), round(tip_w.Z, 3)],
                                  "layer": where, "contact_layer": touch,
                                  "contact_depth_mm": [round(max(tops) - box.max.Z, 3), round(max(tops) - box.min.Z, 3)],
                                  "volume_mm3": round(vol, 5)})
    tail = "（到位的地方本身不碰，是半路被挡）" if final is None else "（到位后也重叠）"
    depth = f"入口下 {deep:.2f} mm" if deep >= 0 else f"入口上方 {-deep:.2f} mm"
    at = "" if touch == where else f"（碰在{touch}）" if inner else "（不是碰在孔里）"
    out = failed(iid, ctx.step.id, title, "blocked",
                  f"直插受阻：销尖到{depth}（{where}，坐标 {tip_w.X:.2f}, {tip_w.Y:.2f}, {tip_w.Z:.2f}）时碰到 "
                  f"{pkg.parts[who].label}{at}，离装到位还差 {s_left:.2f} mm{tail}{surely(pkg, rough, [who])}", details, deps, evidence=lambda: Evidence(
                      [who], [inner.id] if inner and inner.part == who else [],
                      [measured("remaining", "离装到位还差", s_left), measured("overlap", f"碰到 {pkg.parts[who].label} 时重叠", vol, "mm³")],
                      [computed_limit("remaining_allowed", "离装到位还差", "<=", 0, "按说明要一路装到位", of="remaining"),
                       engine_limit("geom.VOLUME_EPS", of="overlap")],
                      [anchor(ctx.contact(who, s_left), f"在这里碰到 {pkg.parts[who].label}，离装到位还差 {s_left:.2f} mm", who, "remaining")]))
    add_evidence(out.evidence, pkg, rough, [who])
    return out
