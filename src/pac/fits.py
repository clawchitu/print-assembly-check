"""Fits of every layer the pin goes through, how many are tight, and whether each entry can be found."""
from __future__ import annotations

import math

from . import geom
from .context import ENGAGE_MIN, SPEC_TOL, Segment, StepContext, _undeclared_text
from .core import FAIL, FIX_DESCRIPTION, PASS, UNCHECKED, Item, _bad_parts, advice, failed, unchecked
from .holes import POSITION_TOL
from .locating import Session, _allowed_offset, _hole_range, _pin_diameter, _untrusted, check_hold, hold_advice
from .package import Dim, Step

NEAR_PATH = 2.0         # mm, estimated: a part that can move and is this close to the pin's path may slide into it
RANK = {"clash": 0, "self_tap": 1, "tight": 2, "slip": 3, "loose": 4}     # from tightest to loosest


def _layers(sess: Session, step: Step) -> tuple[list[dict], str | None, Dim | None]:
    """Fit of every hole the pin goes through: (layers, why it cannot be worked out, pin diameter)."""
    pkg, ctx = sess.pkg, sess.ctx(step)
    pin = _pin_diameter(pkg, step)
    bad = _bad_parts(pkg, list(dict.fromkeys(h.part for h in ctx.through)))
    if bad:
        return [], "；".join(bad), pin
    if pin is None:
        return [], "缺销的直径（standard_parts）", pin
    why = _untrusted(pin, ctx.through)
    if why:
        return [], why, pin
    # how deep the pin sits in each hole needs the pin's own model
    shank = ctx.shank(pin) if pkg.parts[step.part].usable and not ctx.pin_problems else None
    out = []
    for h in ctx.through:
        m = ctx.matches[h.id]
        if not m.found:
            out.append({"hole": h.id, "label": h.label, "part": h.part, "fit": None})
            continue
        d_lo, d_hi = _hole_range(h, m)
        thick, whole = (0.0, True) if shank is None else _pin_in(ctx, m, pin)
        c_lo, c_hi = round(d_lo - pin.hi - thick, 6), round(d_hi - pin.lo - thick, 6)
        engaged, grips, sure = (None, [], []) if shank is None else _held(ctx, m, h.fit, d_lo, d_hi, pkg.fit_rules)
        out.append({"hole": h.id, "label": h.label, "part": h.part, "diameter": round(m.diameter, 3), "diameter_max": round(d_hi, 3),
                    "hole_length_mm": round(m.z1 - m.z0, 3),
                    "length_mm": None if engaged is None else round(engaged, 3),
                    "clearance_mm": [round(c_lo, 3), round(c_hi, 3)],
                    "fit": _fit_class(c_lo, h.fit, pkg.fit_rules), "fit_at_loosest": _fit_class(c_hi, h.fit, pkg.fit_rules),
                    "declared_fit": h.fit, "entry_chamfer_mm": round(m.entry_chamfer, 3),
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
    grips = [s for s in went if _fit_class(d_lo - s.hi, declared, rules) in ("self_tap", "tight", "clash")]
    sure = [s for s in went if _fit_class(d_hi - s.lo, declared, rules) in ("self_tap", "tight", "clash")]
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
    return ([sess.pkg.parts[p].label for p in ctx.installed if sess.pkg.parts[p].usable and
             geom.common_volume(ctx.obstacle(p), tip)[0] > 0], _bad_parts(sess.pkg, ctx.installed))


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
    if clearance < -rules["tight_max_interference"]:
        return "clash"
    if clearance <= rules["tight_max_clearance"]:
        return "tight"
    if clearance <= rules["slip_max_clearance"]:
        return "slip"
    return "loose"


FIT_ZH = {"tight": "紧配合", "slip": "滑配合", "loose": "松（间隙大）", "self_tap": "自攻", "clash": "过盈太大，压不进",
          None: "没找到孔"}


def _no_pin(sess: Session, step: Step) -> str:
    why = _bad_parts(sess.pkg, [step.part]) or sess.ctx(step).pin_problems
    return f"算不出每层插进去多深（{'；'.join(why)}）"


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
        return failed(iid, sid, title, "hole_missing", "有孔没找到：" + text, details, deps)
    out = [L["label"] for L in layers if L["reached"] is False]
    if out:
        return failed(iid, sid, title, "not_engaged", f"销到位后没插进 {'、'.join(out)}。" + text, details, deps)
    # wrong only if no size in the range gives the fit that was asked for
    wrong = [L for L in layers if not RANK[L["fit"]] <= RANK[L["declared_fit"]] <= RANK[L["fit_at_loosest"]]]
    if wrong:
        return failed(iid, sid, title, "fit_mismatch",
                      "说明和模型的配合对不上：" + "、".join(f"{L['label']} 说明写 {FIT_ZH[L['declared_fit']]}，模型是 {FIT_ZH[L['fit']]}"
                                                  for L in wrong) + "。" + text, details, deps, [FIX_DESCRIPTION])
    odd = [L["label"] for L in layers if not L["measured"]]
    if odd:
        return Item(iid, sid, title, UNCHECKED, f"未查：销上有比圆柱还粗的锥面或凸起要过 {'、'.join(odd)}，按圆柱算不准。" + text, details, deps)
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
    return Item(iid, sid, title, PASS, text, details, deps)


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
    clash = [L["label"] for L in tight if L["fit"] == "clash" and L["fit_at_loosest"] == "clash"]
    if clash:
        return failed(iid, sid, title, "clash", f"{'、'.join(clash)} 过盈太大，压不进", details, deps)
    at_once = _most_at_once(tight, "surely_tight_parts")
    if len(at_once) >= 2:
        total = sum(map(_press_mm, at_once))
        return failed(iid, sid, title, "double_tight",
                      f"{len(at_once)} 处紧配合（" + "、".join(f"{L['label']} {_press_mm(L):.2f}" for L in at_once) +
                      f" mm，共 {total:.2f} mm），要同时压过去", details, deps,
                      _one_tight(sess, maybe),
                      ["压入力未查（没有试片数据）"])
    may_clash = [L["label"] for L in maybe if L["fit"] == "clash"]
    if may_clash:
        return Item(iid, sid, title, UNCHECKED, f"未查：{'、'.join(may_clash)} 做到最小就压不进，要复测孔径", details, deps)
    others = _bad_parts(sess.pkg, ctx.installed)
    if not others:
        others = [f"{sess.pkg.parts[n].label} 有贴着销的地方，不是说明里的圆孔" for n in ctx.snug_on_the_way]
    if others or ctx.undeclared:
        reason = "；".join(others) or f"销还穿过说明里没写的孔（{_undeclared_text(sess.pkg, ctx)}）"
        return Item(iid, sid, title, UNCHECKED, f"未查：{reason}，紧配合可能不止这些", details, deps)
    n = _pin_length(sess, step)
    if len(_most_at_once(maybe, "tight_parts", max(0.0, max(n.hi, n.value) - ctx.pin_box.size.Z) if n else 0.0)) >= 2:
        return Item(iid, sid, title, UNCHECKED, "未查：按尺寸范围，可能有 2 处以上紧配合同时压，要复测", details, deps)
    text = "没有紧配合" if not maybe else "只有 1 处紧配合" if len(maybe) == 1 else f"{len(maybe)} 处紧配合，但不会同时压"
    return Item(iid, sid, title, PASS, f"{text}；压入力未查（无试片数据）", details, deps)


def _one_tight(sess: Session, tight: list[dict]) -> list[dict]:
    """How to get down to one tight hole, counting those that are tight at different moments too: freeing
    one of three may leave two. Only printed parts are drilled or drawn again, and a thread has to bite."""
    pkg, rules = sess.pkg, sess.pkg.fit_rules
    if any(L["declared_fit"] == "self_tap" for L in tight):
        return [FIX_DESCRIPTION]
    own = [L["label"] for L in tight if pkg.parts[L["part"]].kind == "printed"]
    free = len(tight) - 1
    if len(own) < free:
        return []
    which = f"{'、'.join(own)} 的孔" if len(own) == free else f"{'、'.join(own)} 里的 {free} 处孔"
    return [advice("ream_one", f"把 {which}用钻头或铰刀过一遍，扩成滑配合（直径间隙 {rules['tight_max_clearance']:g}–"
                   f"{rules['slip_max_clearance']:g} mm），只留一处紧", reprint=False),
            advice("one_tight", f"只留一处紧配合，{which}改成滑配合")]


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
    r = max(abs(v) for v in (ctx.pin_box.min.X, ctx.pin_box.max.X, ctx.pin_box.min.Y, ctx.pin_box.max.Y))
    top = max(z for h in ctx.through for z in ctx.hole_local(h)[1]) + ctx.approach + ctx.pin_box.size.Z
    room = geom.cylinder_z(r + NEAR_PATH, ctx.pin_box.min.Z, top)
    named = {h.part for h in ctx.through}
    return [n for n in ctx.installed if n in loose and n not in named and geom.common_volume(ctx.local(n), room)[0] > 0]


def _sway(pin: list[Segment], tip: float, layers: list[dict], i: int, drift) -> float:
    """How far off the axis the pin can be when its tip comes to the mouth of layer i (inf: nothing holds it). Only the
    holes it is in at that moment count, with the part of the pin that is in them then; a hole in a part
    that can move holds the pin no better than the part itself is held (`drift`)."""
    L = layers[i]
    up = L["mouth"] - tip           # how far the pin still is from home
    out = math.inf
    for M in layers[:i]:
        if M["fit"] is None:
            continue
        inside = [s.lo for s in pin if min(M["z"][1], s.z1 + up) - max(M["z"][0], s.z0 + up) >= ENGAGE_MIN]
        if inside:
            moves = 0.0 if M["part"] == L["part"] else drift(M["part"])
            out = min(out, max(0.0, M["diameter_max"] - max(inside)) / 2 + moves)
    return out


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
        play = sess.play(hold_of(part), step) if hold_of(part) else None
        return math.inf if not play or "error" in play or play["unbounded"] else play["max_free_mm"]

    for i, L in enumerate(layers):
        if L["fit"] is None:
            rows.append({"hole": L["hole"], "status": FAIL, "why": "没找到孔"})
            fails.append(f"{L['label']} 没找到孔")
            kinds.append("hole_missing")
            continue
        allowed = L["allowed_offset_mm"]
        row = {"hole": L["hole"], "allowed_mm": allowed, "guide_chamfer_mm": L["entry_chamfer_mm"]}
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
            if L["declared_fit"] in ("tight", "self_tap"):
                allowed = max(allowed, POSITION_TOL)
            row.update(source="固定件上的孔，按模型里离销轴多远算", expected_offset_mm=off, allowed_mm=allowed,
                       status=PASS if off <= allowed else FAIL)
            if row["status"] == FAIL and L["allowed_offset_mm"] < 0:
                row["status"] = UNCHECKED           # whether it goes in at all is for the fits to say
                unknown.append(L["label"])
            elif row["status"] == FAIL:
                fails.append(f"{L['label']} 偏 {off:.2f} mm，容许 {allowed:.2f} mm")
                kinds.append("fixed_offset")
        else:
            hold = hold_of(L["part"])
            play = sess.play(hold, step) if hold else None
            if not play or "error" in play:
                row.update(source="会动的件，没有写怎么对位，或算不出它能跑多远", expected_offset_mm=None, status=UNCHECKED)
                unknown.append(L["label"])
            else:
                off = round(play["max_free_mm"] + L["offset_mm"], 3)
                verdict = check_hold(sess, hold, step)[0]           # the same verdict as the hold step itself ...
                state = verdict.status
                own = next((r for r in verdict.details.get("holes", []) if r["hole"] == L["hole"]), None)
                if state == FAIL and own and own["margin_mm"] >= 0 and not play["unbounded"]:
                    state = PASS                                    # ... unless another hole of the part is what fails
                row.update(source=f"活动件 {pkg.parts[L['part']].label}，靠第 {hold.id} 步定位", expected_offset_mm=off,
                           status=state)
                if state == UNCHECKED:
                    unknown.append(L["label"])
                elif state == FAIL:
                    free = f"≥{off:.1f}" if play["unbounded"] else f"{off:.2f}"
                    fails.append(f"{L['label']} 是活动件，不扶能偏 {free} mm，只容许 {allowed:.2f} mm")
                    kinds.append("loose_part")
        # the pin is only as centred as the holes it is in by then let it be
        if row["status"] == PASS and i > 0:
            sway = _sway(shape, tip, layers, i, drift)
            if sway > allowed + 1e-6:
                row.update(status=UNCHECKED, sway_mm=round(sway, 3) if math.isfinite(sway) else None)
                swaying.append(L["label"])
        if L["entry_chamfer_mm"] <= 0 and i > 0:
            row["guide"] = "孔口无导向（没有倒角或喇叭口）"
        rows.append(row)
    no_guide = [L["label"] for L, r in zip(layers, rows) if r.get("guide")]
    tail = ("；看不见的孔口没有导向：" + "、".join(no_guide)) if no_guide else ""
    details = {"layers": rows, "pin_tip_chamfer": "模型里的销倒角是示意，不算导向"}
    if fails:
        kind = min(kinds, key=("hole_missing", "fixed_offset", "loose_part").index)     # the worst of them
        ways = []
        if kind == "loose_part":
            ways = hold_advice(pkg, step, [L["part"] for L, r in zip(layers, rows) if r["status"] == FAIL])
            if no_guide:
                ways.append(advice("add_lead_in", f"给 {'、'.join(no_guide)} 的孔口加倒角或喇叭口"))
        return failed(iid, sid, title, kind, "找孔风险：" + "；".join(fails) + tail, details, deps, ways,
                      ["只算了平移，销在孔里歪没查"])
    if unknown:
        return Item(iid, sid, title, UNCHECKED, "未查：" + "、".join(unknown) + " 的位置偏差算不出" + tail, details, deps)
    if swaying:
        return Item(iid, sid, title, UNCHECKED, "未查：销在上面的孔里还能晃（或没有孔扶着），不一定对得准 " + "、".join(swaying) + "，要靠手找" + tail, details, deps)
    others = _bad_parts(pkg, [step.part] + ctx.installed) or ctx.pin_problems
    if not others:
        others = [f"{pkg.parts[n].label} 是会动的件，离销走的路不到 {NEAR_PATH:g} mm，会不会滑过来没查" for n in _near_path(sess, ctx, sid)]
        others += [f"{pkg.parts[n].label} 有贴着销的地方，不是说明里的圆孔" for n in ctx.snug_on_the_way]
    if others or ctx.undeclared:
        reason = "；".join(others) or f"销还穿过说明里没写的孔（{_undeclared_text(pkg, ctx)}）"
        return Item(iid, sid, title, UNCHECKED, f"未查：{reason}，要找的孔可能不止这些" + tail, details, deps)
    return Item(iid, sid, title, PASS, "每层的实际偏差都在入口容许量以内（只算平移，销在孔里歪没查）" + tail, details, deps)
