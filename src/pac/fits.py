"""Fits of every layer the pin goes through, how many are tight, and whether each entry can be found."""
from __future__ import annotations

import math

from . import geom
from .context import ENGAGE_MIN, SPEC_TOL, THREAD_OVER, THREAD_UNDER, THREAD_UNDER_SHARE, Segment, StepContext, _undeclared_text, of_one_size
from .core import FAIL, FIX_DESCRIPTION, FIX_SIZE, PASS, UNCHECKED, Item, _bad_parts, advice, failed, told, unchecked
from .evidence import Evidence, anchor, computed_limit, dimension, engine_limit, measured, middle, of_faults, rule_limit, span
from .holes import POSITION_TOL
from .locating import Session, _allowed_offset, _hole_range, _pin_diameter, _untrusted, check_hold, hold_advice, offset_limit
from .package import Dim, Step
from .rough import MODEL_SLACK, holes_in
from .text import mm

NEAR_PATH = 2.0         # mm, estimated: a part that can move and is this close to the pin's path may slide into it
MAX_TIGHT = 1           # places a pin may be pressed through at once
OFF_NOISE = 0.01        # mm: off by this much more than a mouth takes is rounding
RANK = {"clash": 0, "self_tap": 1, "thread": 1, "heat_set": 1, "tight": 2, "slip": 3, "loose": 4}     # from tightest to loosest


def _layers(sess: Session, step: Step) -> tuple[list[dict], str | None, Dim | None]:
    """Fit of every hole the pin goes through: (layers, why it cannot be worked out, pin diameter).
    Holes with a gap in the wall are left out: see `StepContext.gaps`."""
    pkg, ctx = sess.pkg, sess.ctx(step)
    pin = _pin_diameter(pkg, step)
    bad = _bad_parts(pkg, list(dict.fromkeys(h.part for h in ctx.through)))
    if bad:
        return [], "；".join(bad), pin
    if pin is None:
        return [], "没写销的直径", pin
    why = holes_in(pkg, ctx.through) or _untrusted(pin, ctx.through)
    if why:
        return [], why, pin
    # how deep the pin sits in each hole needs the pin's own model
    shank = ctx.shank(pin) if pkg.parts[step.part].usable and not ctx.pin_problems else None
    out, screw = [], any(h.fit in ("thread", "self_tap") for h in ctx.through)
    for h in ctx.through:
        m = ctx.matches[h.id]
        if m.gap:
            continue
        if not m.found:
            out.append({"hole": h.id, "label": h.label, "part": h.part, "fit": None})
            continue
        d_lo, d_hi = _hole_range(h, m)
        thick, whole = (0.0, True) if shank is None else _pin_in(ctx, m, pin)
        c_lo, c_hi = round(d_lo - pin.hi - thick, 6), round(d_hi - pin.lo - thick, 6)
        one = of_one_size(Dim(pin.value + thick, pin.source, (pin.lo + thick, pin.hi + thick)), h.diameter) if h.fit == "thread" else True
        engaged, grips, sure = (None, [], []) if shank is None else _held(ctx, m, h.fit, d_lo, d_hi, pkg.fit_rules)
        fits = [_fit_class(c, h.fit, pkg.fit_rules) for c in (c_lo, c_hi)]
        if screw and h.fit == "loose":      # a screw only has to go through: how much room there is does not matter
            fits = ["loose" if f == "slip" else f for f in fits]
        out.append({"hole": h.id, "label": h.label, "part": h.part, "diameter": round(m.diameter, 3), "diameter_max": round(d_hi, 3),
                    "hole_length_mm": round(m.z1 - m.z0, 3),
                    "length_mm": None if engaged is None else round(engaged, 3),
                    "clearance_mm": [round(c_lo, 3), round(c_hi, 3)],
                    "fit": fits[0], "fit_at_loosest": fits[1],
                    "declared_fit": h.fit, "same_size": one, "guides_mm": round(max(d_hi, h.diameter.hi) if h.fit == "thread" else d_hi, 3), "entry_chamfer_mm": round(m.entry_chamfer, 3),
                    "allowed_offset_mm": round(_allowed_offset(d_lo, pin, m.entry_chamfer), 3),
                    "offset_mm": round(m.offset, 3), "open": m.is_open,
                    "thicker_mm": round(thick, 3), "short_mm": None if shank is None else round(_shortest(sess, step, m), 3),
                    "measured": whole, "tight_parts": grips, "surely_tight_parts": sure,
                    # in a chamfer is not in the hole
                    "reached": None if engaged is None else h not in ctx.not_reached and _shortest(sess, step, m, False) >= ENGAGE_MIN, "z": [round(m.z0, 3), round(m.z1, 3)],
                    "mouth": round(m.mouth, 3)})
    return out, None, pin


def _went_in(ctx: StepContext, m) -> list[Segment]:
    """The cylinders of the pin that have been in this hole or are in it now."""
    return [s for s in ctx.segments if s.z0 < m.z1 - ENGAGE_MIN]


def _pin_in(ctx: StepContext, m, pin: Dim) -> tuple[float, bool]:
    """(how much thicker than the described diameter the pin is where it goes through this hole, is that
    all of it). A collar further back counts: it has been in the hole or is in it now. A cone or barb
    wider than that is not measured."""
    if m.z1 - ENGAGE_MIN <= ctx.pin_box.min.Z:
        return 0.0, True               # the pin never gets here
    widest = max((s.hi for s in _went_in(ctx, m)), default=pin.hi)
    # the model is drawn at the described size; what is beside the shank keeps its difference from it
    drawn = max((b.diameter for b in ctx.pin_shafts if b.offset <= POSITION_TOL and b.z0 < m.z1 - ENGAGE_MIN), default=pin.value)
    r = max(widest, drawn) / 2 + SPEC_TOL / 2
    ring = geom.cylinder_z(r + 50, ctx.pin_box.min.Z - 1, m.z1 - ENGAGE_MIN) - geom.cylinder_z(r, ctx.pin_box.min.Z - 2, m.z1)
    whole = geom.common_volume(ctx.pin, ring)[0] < 1e-4
    return max(0.0, widest - max(pin.hi, pin.value)), whole


def _held(ctx: StepContext, m, declared: str, d_lo: float, d_hi: float, rules: dict) -> tuple[float, list, list]:
    """(over what length the pin sits in this hole, the parts of the pin that may be tight in it, those
    that are tight at any size). Where nothing is tight, the thickest part that went in is what slides."""
    went = _went_in(ctx, m)
    grips = [s for s in went if _fit_class(d_lo - s.hi, declared, rules) not in ("slip", "loose")]
    sure = [s for s in went if _fit_class(d_hi - s.lo, declared, rules) not in ("slip", "loose")]
    widest = max((s.hi for s in went), default=0.0)
    sits = sum(max(0.0, min(m.z1, s.z1) - max(m.z0, s.z0)) for s in grips or [s for s in went if s.hi >= widest - 1e-6])
    return (min(sits, m.z1 - m.z0), [[round(s.z0, 3), round(s.z1, 3)] for s in grips],
            [[round(s.z0, 3), round(s.z1, 3)] for s in sure])


def _pin_length(sess: Session, step: Step) -> Dim | None:
    spec = sess.pkg.parts[step.part].spec
    return sess.pkg.spec_dim(sess.pkg.standard, spec, "length", f"standard_parts.{spec}")


def _longest_hits(sess: Session, step: Step, n: Dim | None) -> tuple[list[str], list[str]]:
    """(what the tip of the longest pin of the described range would run into, parts that cannot be looked at)"""
    ctx = sess.ctx(step)
    if n is None or not sess.pkg.parts[step.part].usable or ctx.pin_problems:
        return [], []
    more = max(n.hi, n.value) - ctx.pin_box.size.Z
    if more <= 0.01:
        return [], []
    # the first cylinder at its thickest, down to where the longest tip ends: a point or chamfer is not
    # taken off, and a collar further back does not move with the tip
    lead = ctx.segments[0]
    tip = geom.cylinder_z(lead.hi / 2, ctx.pin_box.min.Z - more, lead.z0)
    far = {r["part"] for r in ctx.rough(ctx.installed, [(lead.hi / 2, ctx.pin_box.min.Z - more, lead.z0)], "销", relieved=True) if r["verdict"] == "clear"}
    return ([sess.pkg.parts[p].label for p in ctx.installed if sess.pkg.parts[p].usable and p not in far and
             (sess.pkg.parts[p].model != "exact" or geom.common_volume(ctx.obstacle(p), tip)[0] > 0)], _bad_parts(sess.pkg, ctx.installed))


def _past_the_thread(ctx, h) -> bool:
    """The bore goes on above or below the thread, and the screw is there too."""
    m, (end, start) = ctx.matches[h.id], sorted(ctx.hole_local(h)[1])
    tip = min(b.z0 for b in ctx.pin_shafts if b.offset <= POSITION_TOL)
    return m.drawn and (max(m.z0, tip) < end - ENGAGE_MIN or m.z1 > start + ENGAGE_MIN)


def _shortest(sess: Session, step: Step, m, short: bool = True) -> float:
    """How deep the shortest pin of the described range gets into a hole its tip ends in or before."""
    ctx, n = sess.ctx(step), _pin_length(sess, step)
    tip = min(b.z0 for b in ctx.pin_shafts if b.offset <= POSITION_TOL)
    less = max(0.0, ctx.pin_box.size.Z - n.lo) if n and short else 0.0
    return m.z1 - max(tip + less, m.z0)


def _fit_class(clearance: float, declared: str, rules: dict) -> str:
    clearance = round(clearance, 6)         # 1.55 - 1.5 is a hair more than 0.05
    if declared == "self_tap" and -rules["self_tap_max_interference"] <= clearance < 0:
        return "self_tap"      # a thread-forming screw is meant to bite; any other screw or pin is not
    if declared == "heat_set" and -rules["heat_set_max_interference"] <= clearance < 0:
        return "heat_set"      # melted in, not pressed
    if declared == "thread":
        return "thread"        # drawn as a hole, how wide says nothing about how it holds
    if clearance < -rules["tight_max_interference"]:
        return "clash"
    if clearance <= rules["tight_max_clearance"]:
        return "tight"
    if clearance <= rules["slip_max_clearance"]:
        return "slip"
    return "loose"


FIT_ZH = {"tight": "紧配合", "slip": "滑配合", "loose": "松（间隙大）", "self_tap": "自攻", "thread": "螺纹", "heat_set": "热熔", "clash": "过盈太大，压不进",
          None: "没找到孔"}


def _no_pin(sess: Session, step: Step) -> str:
    why = _bad_parts(sess.pkg, [step.part]) or sess.ctx(step).pin_problems
    return f"算不出每层插进去多深（{'；'.join(why)}）"


def _too_thick(pkg: Package, pin: str, L: dict) -> str:
    """For a hole nothing goes into: by how much, and how much its fit may give way."""
    fit = L["declared_fit"] if L["declared_fit"] in ("self_tap", "heat_set") else "tight"
    return (f"{L['label']} Ø{L['diameter']:.2f} 太小，{pkg.parts[pin].label}比孔粗 {-L['clearance_mm'][1]:.2f} mm，{FIT_ZH[fit]}最多粗 {pkg.fit_rules[f'{fit}_max_interference']:.2f} mm，"
            + ("拧不进" if fit == "self_tap" else "压不进"))


def _layer_text(L: dict) -> str:
    if L["fit"] is None:
        return f"{L['label']}：没找到孔"
    size = ("插入深度未查" if L["length_mm"] is None else
            "只是路过" if L["reached"] and L["length_mm"] < 0.05 else f"插入 {L['length_mm']:.2f}")
    kind = FIT_ZH[L["fit"]] + ("" if L["fit"] == L["fit_at_loosest"] else f"到{FIT_ZH[L['fit_at_loosest']]}之间")
    return (f"{L['label']} Ø{L['diameter']:.2f} {size}：{kind}"
            f"（单边 {L['clearance_mm'][0] / 2:+.3f}～{L['clearance_mm'][1] / 2:+.3f}）")


def _fits_item(sess, step, iid, title, deps, layers, why, pin) -> Item:
    sid = step.id
    if why:
        return unchecked(iid, sid, title, why, deps)
    text = "；".join(_layer_text(L) for L in layers)
    details = {"layers": layers, "pin_diameter": pin.describe()}
    if any(L["fit"] is None for L in layers):
        return failed(iid, sid, title, "hole_missing", "有孔没找到：" + text, details, deps, evidence=lambda: _missing(sess.ctx(step), layers))
    out = [L["label"] for L in layers if L["reached"] is False]
    if out:
        return failed(iid, sid, title, "not_engaged", f"销到位后没插进 {'、'.join(out)}。" + text, details, deps,
                      evidence=lambda: no_depth(
                          sess.ctx(step), [sess.pkg.holes[L["hole"]] for L in layers if L["reached"] is False],
                          {L["hole"]: _shortest(sess, step, sess.ctx(step).matches[L["hole"]], False) for L in layers}))
    if other := [L for L in layers if L["same_size"] is False]:
        rows, details["at_odds"] = [_thread_off(sess.pkg, L, pin) for L in other], [L["hole"] for L in other]
        def said(L) -> str:
            nominal, off = sess.pkg.holes[L["hole"]].diameter.value, pin.value + L["thicker_mm"]
            return f"{L['label']} 的螺纹公称 {mm(nominal)}，螺丝{'有一段' if L['thicker_mm'] else ''} {mm(off)}，" + ("粗了拧不进" if off > nominal else "细了咬不住")
        hint = "。也可能是说明里把底孔的直径当成螺纹公称写了" if any(pin.value + L["thicker_mm"] > sess.pkg.holes[L["hole"]].diameter.value for L in other) else ""
        return failed(iid, sid, title, "size_mismatch", "螺丝和螺纹不是一个规格：" + "、".join(map(said, other)) + hint + "。" + text, details, deps, [FIX_SIZE],
                      evidence=lambda: _clearances(sess, step, other, pin, [x for _, x in rows], [m for m, _ in rows], pressed=False))
    if open_ := [L["label"] for L in layers if L["same_size"] is None]:
        return Item(iid, sid, title, UNCHECKED, f"未查：螺丝的直径 {pin.describe()} 和 {'、'.join(open_)} 的螺纹公称差一点，是不是一个规格要量。" + text, details, deps)
    # wrong only if no size in the range gives the fit that was asked for
    wrong = [L for L in layers if not RANK[L["fit"]] <= RANK[L["declared_fit"]] <= RANK[L["fit_at_loosest"]]]
    if wrong:
        details["at_odds"] = [L["hole"] for L in wrong]
        return failed(iid, sid, title, "fit_mismatch",
                      "说明和模型的配合对不上：" + "、".join(_too_thick(sess.pkg, step.part, L) if L["fit_at_loosest"] == "clash" else f"{L['label']} 说明写 {FIT_ZH[L['declared_fit']]}，模型是 {FIT_ZH[L['fit']]}"
                                                  for L in wrong) + "。" + text, details, deps, [FIX_DESCRIPTION],
                      evidence=lambda: _clearances(sess, step, wrong, pin, [x for L in wrong for x in _bounds(sess.pkg, L)]))
    odd = [L["label"] for L in layers if not L["measured"]]
    if odd:
        return Item(iid, sid, title, UNCHECKED, f"未查：销上有比圆柱还粗的锥面或凸起要过 {'、'.join(odd)}，按圆柱算不准。" + text, details, deps)
    if past := [L["label"] for L in layers if L["declared_fit"] == "thread" and _past_the_thread(sess.ctx(step), sess.pkg.holes[L["hole"]])]:
        return Item(iid, sid, title, UNCHECKED, f"未查：{'、'.join(past)} 说明写的螺纹比模型里的孔短，螺丝也经过没攻螺纹的那一段：那里拧不拧得进，要对实物。" + text, details, deps)
    length = _pin_length(sess, step)
    if length and not length.trusted:
        return Item(iid, sid, title, UNCHECKED, "未查：销长是估的又没写误差范围，要复测。" + text, details, deps)
    hits, unseen = _longest_hits(sess, step, length)
    if hits:
        return Item(iid, sid, title, UNCHECKED, f"未查：销做长了（在说明的长度范围内）会顶到 {'、'.join(hits)}，要量销长。" + text, details, deps)
    if unseen:
        return Item(iid, sid, title, UNCHECKED, f"未查：销做长了会不会顶到别的件查不了：{'；'.join(unseen)}。" + text, details, deps)
    short = [L["label"] for L in layers if L["reached"] and L["short_mm"] is not None and L["short_mm"] < ENGAGE_MIN]
    if short:
        return Item(iid, sid, title, UNCHECKED, f"未查：销做短了（在说明的长度范围内）就插不进 {'、'.join(short)}，要量销长。" + text,
                    details, deps)
    split = [L["label"] for L in layers if L["fit"] != L["fit_at_loosest"]]
    if split:
        return Item(iid, sid, title, UNCHECKED, f"未查：{'、'.join(split)} 的尺寸误差太大，松紧定不下来，要复测。" + text,
                    details, deps)
    if any(L["length_mm"] is None for L in layers):
        return Item(iid, sid, title, UNCHECKED, f"未查：{_no_pin(sess, step)}。" + text, details, deps)
    return Item(iid, sid, title, PASS, text + ("。螺距和旋向没核" if any(L["declared_fit"] == "thread" for L in layers) else ""), details, deps)


def _press_item(sess, step, iid, title, deps, layers, why, pin) -> Item:
    sid = step.id
    if why:
        return unchecked(iid, sid, title, why, deps)
    if any(L["fit"] is None for L in layers):
        return unchecked(iid, sid, title, "有孔没找到，数不清几处紧配合", deps)
    if any(L["length_mm"] is None for L in layers):
        return unchecked(iid, sid, title, _no_pin(sess, step), deps)
    ctx = sess.ctx(step)
    out = [L["label"] for L in layers if L["reached"] is False]
    if out:
        return unchecked(iid, sid, title, f"销到位后没插进 {'、'.join(out)}，数不清几处紧配合", deps)
    odd = [L["label"] for L in layers if not L["measured"]]
    if odd:
        return unchecked(iid, sid, title, f"销上有比圆柱还粗的锥面或凸起要过 {'、'.join(odd)}，数不清几处紧配合", deps)
    # a tight ring the pin only passes on its way still has to be pressed through
    maybe = [L for L in layers if L["reached"] and L["fit"] in ("tight", "clash")]
    tight = [L for L in maybe if L["fit_at_loosest"] in ("tight", "clash")]
    details = {"tight_layers": [L["hole"] for L in tight], "maybe_tight_layers": [L["hole"] for L in maybe],
               "tight_length_mm": round(sum(map(_press_mm, tight)), 3),
               "press_force": "未查：没有试片压入数据，不猜力气"}
    clash = [L for L in tight if L["fit"] == "clash" and L["fit_at_loosest"] == "clash"]
    if clash:
        details["clash"] = [L["hole"] for L in clash]
        return failed(iid, sid, title, "clash", "；".join(_too_thick(sess.pkg, step.part, L) for L in clash), details, deps, evidence=lambda: _clearances(
                          sess, step, clash, pin, [rule_limit(
                              sess.pkg, f"{L['declared_fit'] if L['declared_fit'] in ('self_tap', 'heat_set') else 'tight'}_max_interference", ">=",
                              sess.pkg.holes[L["hole"]]) for L in clash]))
    may_clash = [L["label"] for L in maybe if L["fit"] == "clash"]

    def more() -> list[str]:
        others = _bad_parts(sess.pkg, ctx.installed) or [ctx.snug_text(n) for n in ctx.snug_on_the_way]
        others = others or ([f"销还穿过说明里没写的孔（{_undeclared_text(sess.pkg, ctx)}）"] if ctx.undeclared else [])
        return ["；".join(others) + "，紧配合可能不止这些"] if others else []

    at_once = _most_at_once(tight, "surely_tight_parts")
    if len(at_once) > MAX_TIGHT:
        total = sum(map(_press_mm, at_once))
        return failed(iid, sid, title, "double_tight",
                      f"{len(at_once)} 处紧配合（" + "、".join(f"{L['label']} {_press_mm(L):.2f}" for L in at_once) +
                      f" mm，共 {total:.2f} mm），要同时压过去", details, deps,
                      _one_tight(sess, maybe),
                      ["压入力未查（没有试片数据）",
                       *([f"{'、'.join(may_clash)} 做到最小就压不进，要复测孔径"] if may_clash else []),
                       *told(more, "有没有别的紧配合")],
                      lambda: _clearances(sess, step, at_once, pin, [engine_limit("fits.MAX_TIGHT", of="tight_count"),
                                                              rule_limit(sess.pkg, "tight_max_clearance", counting=True)],
                                  [measured("tight_count", "同时要压的紧配合", len(at_once), "处", "computed")]))
    if may_clash:
        return Item(iid, sid, title, UNCHECKED, f"未查：{'、'.join(may_clash)} 做到最小就压不进，要复测孔径", details, deps)
    if rest := more():
        return Item(iid, sid, title, UNCHECKED, f"未查：{rest[0]}", details, deps)
    n = _pin_length(sess, step)
    if len(_most_at_once(maybe, "tight_parts", max(0.0, max(n.hi, n.value) - ctx.pin_box.size.Z) if n else 0.0)) > MAX_TIGHT:
        return Item(iid, sid, title, UNCHECKED, "未查：按尺寸范围，可能有 2 处以上紧配合同时压，要复测", details, deps)
    text = "没有紧配合" if not maybe else "只有 1 处紧配合" if len(maybe) == 1 else f"{len(maybe)} 处紧配合，但不会同时压"
    return Item(iid, sid, title, PASS, f"{text}；压入力未查（无试片数据）", details, deps)


def _one_tight(sess: Session, tight: list[dict]) -> list[dict]:
    """How to get down to one tight hole, counting those that are tight at different moments too: freeing
    one of three may leave two. Only printed parts are drilled or drawn again, and a thread has to bite."""
    pkg, rules = sess.pkg, sess.pkg.fit_rules
    if any(L["declared_fit"] in ("self_tap", "heat_set") for L in tight):
        return [FIX_DESCRIPTION]
    own = [L["label"] for L in tight if pkg.parts[L["part"]].kind == "printed"]
    free = len(tight) - 1
    if len(own) < free:
        return []
    which = f"{'、'.join(own)} 的孔" if len(own) == free else f"{'、'.join(own)} 里的 {free} 处孔"
    return [advice("ream_one", f"把 {which}用钻头或铰刀过一遍，扩成滑配合（直径间隙 {rules['tight_max_clearance']:g}–"
                   f"{rules['slip_max_clearance']:g} mm），只留一处紧", reprint=False),
            advice("one_tight", f"只留一处紧配合，{which}改成滑配合")]


def _missing(ctx: StepContext, layers: list[dict]) -> Evidence:
    gone = [ctx.pkg.holes[L["hole"]] for L in layers if L["fit"] is None]
    return of_faults([(f, h) for h in gone for f in ctx.matches[h.id].faults], ctx.fault_point)


def no_depth(ctx: StepContext, holes: list, wall: dict[str, float] | None = None) -> Evidence:
    """Holes the pin does not come to: how deep it is in each; in its straight wall, when that is what was judged."""
    deep = {h.id: min(ctx.depth(h), max(0.0, (wall or {}).get(h.id, math.inf))) for h in holes}
    return Evidence([], [h.id for h in holes],
                    [measured(f"depth.{h.id}", f"{h.label} 插进去", deep[h.id], ref=f"holes.{h.id}") for h in holes],
                    [engine_limit("context.ENGAGE_MIN", ">=", of=f"depth.{h.id}") | {"key": f"engage_min.{h.id}"} for h in holes],
                    [anchor(middle(h), f"{h.label}：销没有进到这里", h.part, f"depth.{h.id}") for h in holes])


def _thread_off(pkg, L: dict, pin: Dim) -> tuple[dict, dict]:
    """How far the size of a screw is from that of its thread, and how far it may be on the side on which it is."""
    h, of = pkg.holes[L["hole"]], f"thread_off.{L['hole']}"
    thick = pin.lo + L["thicker_mm"] > h.diameter.value
    off = measured(of, f"螺丝比 {L['label']} 的螺纹公称粗", (pin.lo if thick else pin.hi) + L["thicker_mm"] - h.diameter.value, ref=f"holes.{h.id}")
    if thick:
        return off, engine_limit("context.THREAD_OVER", of=of) | {"key": f"thread_over.{h.id}"}
    return off, computed_limit(f"thread_under.{h.id}", "最多比公称细（写成负数）", ">=", -THREAD_UNDER - THREAD_UNDER_SHARE * h.diameter.value, "比常见的外螺纹公差略宽，自己推的", f"holes.{h.id}", of=of)


def _bounds(pkg, L: dict) -> list[dict]:
    """The clearances the described fit of a layer stands for, as limits."""
    fit, h = L["declared_fit"], pkg.holes[L["hole"]]
    low = {"tight": "tight_max_interference", "self_tap": "self_tap_max_interference", "heat_set": "heat_set_max_interference", "slip": "tight_max_clearance", "loose": "slip_max_clearance"}
    high = {"tight": "tight_max_clearance", "slip": "slip_max_clearance"}
    out = [rule_limit(pkg, low[fit], ">=" if fit in ("tight", "self_tap", "heat_set") else ">", h)]
    if fit in ("self_tap", "heat_set"):
        out.append(computed_limit(f"{fit}_bites.{h.id}", f"{h.label} 要咬得住，间隙要小于", "<", 0, "要比孔粗才咬得住", f"holes.{h.id}",
                                  of=f"clearance.{h.id}"))
    return out + ([rule_limit(pkg, high[fit], "<=", h)] if fit in high else [])


def _clearances(sess: Session, step: Step, layers: list[dict], pin: Dim, limits: list[dict], first: list[dict] = (), pressed: bool = True) -> Evidence:
    """What the fits of these layers come from."""
    pkg = sess.pkg
    found, points, tight = list(first), [], bool(first) and pressed
    for L in layers:
        h = pkg.holes[L["hole"]]
        if L["length_mm"] is not None:
            found.append(measured(f"tight_length.{h.id}" if tight else f"length.{h.id}", f"{h.label} {'压入' if tight else '插入'}长度",
                                  _press_mm(L) if tight else L["length_mm"], ref=f"holes.{h.id}"))
        if L["thicker_mm"]:
            found.append(measured(f"pin_here.{h.id}", f"销在 {h.label} 里的那段直径", pin.value + L["thicker_mm"]))
        found.append(span(f"clearance.{h.id}", f"{h.label} 直径间隙", *L["clearance_mm"], ref=f"holes.{h.id}"))
        points.append(anchor(middle(h), f"{h.label}：紧，压入 {_press_mm(L):.2f} mm" if tight else
                             f"{h.label}：{FIT_ZH[L['fit']]}，直径间隙 {L['clearance_mm'][0]:+.3f}～{L['clearance_mm'][1]:+.3f} mm",
                             h.part, f"{'tight_length' if tight else 'clearance'}.{h.id}"))
    spec = pkg.parts[step.part].spec
    found.append(dimension("pin_diameter", "销径", pin, f"standard_parts.{spec}.diameter"))
    return Evidence([], [L["hole"] for L in layers], found, limits, points)


def _press_mm(L: dict) -> float:
    """Length pressed: what sits in the hole; when the tight part only passes, as much of it as the hole takes."""
    if L["length_mm"] >= 0.05:
        return L["length_mm"]
    return min(L["hole_length_mm"], sum(b - a for a, b in L["tight_parts"]))


def _most_at_once(layers: list[dict], key: str, longer: float = 0.0) -> list[dict]:
    """The most layers that have a tight part of the pin in them at one moment of the way in. `t` is how
    far the pin still is from home; `longer` is how much further its tip may reach than drawn."""
    spans = []
    for L in layers:
        z0, z1 = L["z"]
        spans.append([(max(0.0, z0 - b), z1 - a + longer) for a, b in L[key] if z1 - a + longer > 1e-3])
    moments = [hi - 1e-3 for s in spans for _, hi in s]     # just as a tight part comes into a hole
    sets = [[L for L, s in zip(layers, spans) if any(lo - 1e-9 <= t < hi for lo, hi in s)] for t in moments]
    return max(sets, key=len, default=[])


def _near_path(sess: Session, ctx: StepContext, sid: str) -> list[str]:
    """Parts that can move, have no hole on this pin, and are close to where it travels. A pin that sits
    in a fixed part cannot come over; a placed part on such a pin can still turn."""
    pins = {s.part for s in sess.pkg.steps if s.action == "insert"}
    loose = sess.not_fixed(sid, ("loose",)) | (sess.not_fixed(sid, ("wobbly",)) - pins)
    top = max(z for h in ctx.through for z in ctx.hole_local(h)[1]) + ctx.approach + ctx.pin_box.size.Z
    room = {m: geom.cylinder_z(ctx.pin_radius + NEAR_PATH + more, ctx.pin_box.min.Z, top) for m, more in (("exact", 0.0), ("envelope", 0.0), ("schematic", MODEL_SLACK))}
    named = {h.part for h in ctx.through}
    return [n for n in ctx.installed if n in loose and n not in named and geom.common_volume(ctx.local(n), room[sess.pkg.parts[n].model])[0] > 0]


def _sway(pin: list[Segment], tip: float, layers: list[dict], i: int, drift, apart, thin: bool = True) -> float:
    """How far off the middle of layer i the pin can be when its tip comes to its mouth (inf: nothing holds it): what it
    can move in the holes above, how far those parts can move against each other, and how far the holes are from being in
    line with this one (`apart`). Only the holes it is in at that moment count, with the part of the pin that is in them
    then, as thin or as thick as it may be; a hole in a part that can move holds the pin no better than the part itself is
    held (`drift`)."""
    L = layers[i]
    up = L["mouth"] - tip           # how far the pin still is from home
    out = math.inf
    for M in layers[:i]:
        if M["fit"] is None:
            continue
        inside = [s.lo if thin else s.hi for s in pin if min(M["z"][1], s.z1 + up) - max(M["z"][0], s.z0 + up) >= ENGAGE_MIN]
        if inside:
            moves = 0.0 if M["part"] == L["part"] else drift(M["part"]) + drift(L["part"])
            out = min(out, max(0.0, M["guides_mm"] - max(inside)) / 2 + moves + apart(M, L))
    return out


def _entry_evidence(ctx: StepContext, pin: Dim, layers: list[dict], rows: list[dict]) -> Evidence:
    """How far every layer may be off; `holes` are only those that may be missed."""
    ev = _missing(ctx, layers)
    for L, r in zip(layers, rows):
        h, m = ctx.pkg.holes[L["hole"]], ctx.matches[L["hole"]]
        note = "，没有导向" if r.get("guide") else ""
        off, key = r.get("expected_offset_mm"), f"offset.{h.id}"
        if off is not None and r["status"] != UNCHECKED:        # otherwise something beside it is not known
            ev.measurements.append(measured(key, f"{h.label} 入口会偏", off, ref=f"holes.{h.id}", at_least=bool(r.get("at_least"))))
            own = offset_limit(h, _hole_range(h, m)[0], pin, m.entry_chamfer, key)
            ev.limits.append(own if r["allowed_mm"] == L["allowed_offset_mm"] else
                             engine_limit("holes.POSITION_TOL", of=key) | {"key": f"position_tol.{h.id}"})
        if r["status"] == FAIL and m.found:
            ev.holes.append(h.id)
            ev.anchors.append(anchor(h.start, f"{h.label} 入口：看不见{note}", h.part, key))
        elif r.get("guide"):
            ev.anchors.append(anchor(h.start, f"{h.label} 入口：看不见{note}", h.part))
    if any(m["key"].startswith("offset.") for m in ev.measurements):
        ev.measurements.append(dimension("pin_diameter", "销径", pin, f"standard_parts.{ctx.pkg.parts[ctx.step.part].spec}.diameter"))
    ev.__post_init__()
    return ev


def _entry_item(sess: Session, step: Step, iid, title, deps, layers, why, pin) -> Item:
    """Entry tolerance of every layer, and whether what positions that layer keeps it within it."""
    sid = step.id
    if why:
        return unchecked(iid, sid, title, why, deps)
    pkg, ctx = sess.pkg, sess.ctx(step)
    holds = [s for s in pkg.steps if s.id in step.aligned_by]
    loose = sess.not_fixed(sid)
    rows, fails, kinds, unknown, swaying = [], [], [], [], []

    # without a usable model of the pin a plain long one stands in; that can show a risk, never rule it out
    no_model = bool(_bad_parts(pkg, [step.part]) or ctx.pin_problems)
    shape = [Segment(-1e6, 1e6, pin.lo, pin.hi)] if no_model else ctx.segments
    tip = -1e6 if no_model else ctx.pin_box.min.Z

    def hold_of(part: str) -> Step | None:
        return next((h for h in reversed(holds) if h.part == part), None)

    def drift(part: str) -> float:
        """How far a part can be off sideways; inf when that is not known."""
        if part not in loose:
            return 0.0
        play = sess.play(hold_of(part), step, rough_stops=False) if hold_of(part) else None        # only what stops it for sure
        return math.inf if not play or "error" in play or play["unbounded"] else play["max_free_mm"]

    def apart(M: dict, L: dict) -> float:
        a, b = ctx.matches[M["hole"]], ctx.matches[L["hole"]]
        return math.hypot(a.x - b.x, a.y - b.y)

    for i, L in enumerate(layers):
        # what brings this hole to the pin: the hand that starts it, a part that can move, or a fixed one
        kind = "hand" if i == 0 else "moving" if L["part"] in loose else "fixed"
        if L["fit"] is None:
            rows.append({"hole": L["hole"], "kind": kind, "status": FAIL, "why": "没找到孔"})
            fails.append(f"{L['label']} 没找到孔")
            kinds.append("hole_missing")
            continue
        allowed = L["allowed_offset_mm"]
        row = {"hole": L["hole"], "kind": kind, "allowed_mm": allowed, "guide_chamfer_mm": L["entry_chamfer_mm"]}
        if not L["open"]:
            row.update(source="孔里有料，找孔没有意义", expected_offset_mm=None, status=UNCHECKED)
            unknown.append(L["label"])
        elif i == 0:
            straight = L["offset_mm"] <= POSITION_TOL
            row.update(source="第一层：手送销对孔（看得见），不算盲装", expected_offset_mm=None,
                       status=PASS if straight else UNCHECKED)
            if not straight:
                unknown.append(L["label"])
        elif L["part"] not in loose:
            off = L["offset_mm"]
            # an interference fit gives a negative allowance; that is a pressing problem (see .press),
            # for finding the hole a fixed bore only has to be on the axis the earlier layers guide
            if L["declared_fit"] in ("tight", "self_tap", "thread", "heat_set"):
                allowed = max(allowed, POSITION_TOL)
            row.update(source="固定件上的孔，按模型里离销轴多远算", expected_offset_mm=off, allowed_mm=allowed,
                       status=PASS if off <= allowed else FAIL)
            if row["status"] == FAIL and L["allowed_offset_mm"] < 0:
                row["status"] = UNCHECKED           # whether it goes in at all is for the fits to say
                unknown.append(L["label"])
            elif row["status"] == FAIL:
                fails.append(f"{L['label']} 偏 {off:.2f} mm，容许 {mm(allowed)} mm")
                kinds.append("fixed_offset")
        else:
            if L["declared_fit"] in ("self_tap", "thread", "heat_set"):
                row["allowed_mm"] = allowed = max(allowed, POSITION_TOL)
            hold = hold_of(L["part"])
            play = sess.play(hold, step, said_stops=True) if hold else None
            if not play or "error" in play:
                row.update(source="会动的件，没有写怎么对位，或算不出它能跑多远", expected_offset_mm=None, status=UNCHECKED)
                unknown.append(L["label"])
            else:
                off = round(play["max_free_mm"] + L["offset_mm"], 3)
                verdict = check_hold(sess, hold, step)[0]           # the same verdict as the hold step itself ...
                state = verdict.status
                own = next((r for r in verdict.details.get("holes", []) if r["hole"] == L["hole"]), None)
                if state == FAIL and own and own["margin_mm"] >= 0 and not play["unbounded"]:
                    sure = sess.play(hold, step)                # ... unless another hole of the part is what fails
                    held = not sure["unbounded"] and round(own["allowed_mm"] - sure["max_free_mm"] - own["hole_offset_mm"], 3) >= 0 and not sess.over_on_word(hold, step)
                    state = PASS if held and not verdict.details.get("rough_stops") else UNCHECKED
                row.update(source=f"活动件 {pkg.parts[L['part']].label}，靠第 {hold.id} 步定位", expected_offset_mm=off,
                           status=state)
                row["at_least"] = play["unbounded"]
                if state == UNCHECKED:
                    unknown.append(L["label"])
                elif state == FAIL:
                    free = f"≥{off:.1f}" if play["unbounded"] else f"{off:.2f}"
                    fails.append(f"{L['label']} 是活动件，不扶能偏 {free} mm，只容许 {mm(allowed)} mm")
                    kinds.append("loose_part")
        # the pin is only as centred as the holes it is in by then let it be
        if row["status"] == PASS and i > 0:
            # the same pin sways and has to go in: a thin one sways more, and goes in more easily
            spare = 0.0 if allowed > L["allowed_offset_mm"] else (pin.hi - pin.lo) / 2
            sway, takes = max(((_sway(shape, tip, layers, i, drift, apart, thin), allowed + (spare if thin else 0.0)) for thin in (False, True)), key=lambda x: x[0] - x[1])
            if sway > takes + OFF_NOISE:
                row.update(status=UNCHECKED, sway_mm=round(sway, 3) if math.isfinite(sway) else None)
                swaying.append(f"{L['label']}（" + (f"能偏 {sway:.2f}，孔口只容许 {mm(takes)}" if math.isfinite(sway) else "没有东西扶着") + "）")
        if L["entry_chamfer_mm"] <= 0 and i > 0:
            row["guide"] = "孔口无导向（没有倒角或喇叭口）"
        rows.append(row)
    no_guide = [L["label"] for L, r in zip(layers, rows) if r.get("guide")]
    tail = ("；看不见的孔口没有导向：" + "、".join(no_guide)) if no_guide else ""
    details = {"layers": rows, "pin_tip_chamfer": "模型里的销倒角是示意，不算导向"}

    def more() -> list[str]:
        others = _bad_parts(pkg, [step.part] + ctx.installed) or ctx.pin_problems
        if not others:
            others = [f"{pkg.parts[n].label} 是会动的件，离销走的路不到 {NEAR_PATH:g} mm，会不会滑过来没查" for n in _near_path(sess, ctx, sid)]
            others += [ctx.snug_text(n) for n in ctx.snug_on_the_way]
        others = others or ([f"销还穿过说明里没写的孔（{_undeclared_text(pkg, ctx)}）"] if ctx.undeclared else [])
        return ["；".join(others) + "，要找的孔可能不止这些"] if others else []

    open_ = ([f"{'、'.join(unknown)} 的位置偏差算不出"] if unknown else []) + (
        [f"销在上面的孔里能晃，加上孔自己偏的、件能动的，不一定对得准 {'、'.join(swaying)}，要靠手找"] if swaying else [])
    if fails:
        kind = min(kinds, key=("hole_missing", "fixed_offset", "loose_part").index)     # the worst of them
        ways = []
        if kind == "loose_part":
            ways = hold_advice(pkg, step, [L["part"] for L, r in zip(layers, rows) if r["status"] == FAIL])
            if no_guide:
                ways.append(advice("add_lead_in", f"给 {'、'.join(no_guide)} 的孔口加倒角或喇叭口"))
        return failed(iid, sid, title, kind, "找孔风险：" + "；".join(fails) + tail, details, deps, ways,
                      ["只算了平移，销在孔里歪没查", *open_, *told(more, "有没有别的孔要找")],
                      lambda: _entry_evidence(ctx, pin, layers, rows))
    if rest := open_ or more():
        return Item(iid, sid, title, UNCHECKED, f"未查：{rest[0]}" + tail, details, deps)
    return Item(iid, sid, title, PASS, "每层的实际偏差都在入口容许量以内（只算平移，销在孔里歪没查）" + tail, details, deps)
