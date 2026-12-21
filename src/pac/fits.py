"""Fits of every layer the pin goes through, how many are tight, and whether each entry can be found."""
from __future__ import annotations

from . import geom
from .context import ENGAGE_MIN, SPEC_TOL, StepContext, _undeclared_text
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, unchecked
from .holes import POSITION_TOL
from .locating import Session, _allowed_offset, _hole_range, _pin_diameter, _untrusted, check_hold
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
        thick, sits = (0.0, 0.0) if shank is None else _pin_in(ctx, m, pin)
        c_lo, c_hi = round(d_lo - pin.hi - thick, 6), round(d_hi - pin.lo - thick, 6)
        engaged = None if shank is None else sits
        out.append({"hole": h.id, "label": h.label, "part": h.part, "diameter": round(m.diameter, 3),
                    "hole_length_mm": round(m.z1 - m.z0, 3),
                    "length_mm": None if engaged is None else round(engaged, 3),
                    "clearance_mm": [round(c_lo, 3), round(c_hi, 3)],
                    "fit": _fit_class(c_lo, h.fit, pkg.fit_rules), "fit_at_loosest": _fit_class(c_hi, h.fit, pkg.fit_rules),
                    "declared_fit": h.fit, "entry_chamfer_mm": round(m.entry_chamfer, 3),
                    "allowed_offset_mm": round(_allowed_offset(d_lo, pin, m.entry_chamfer), 3),
                    "offset_mm": round(m.offset, 3), "open": m.is_open,
                    "thicker_mm": round(thick, 3), "short_mm": None if shank is None else round(_shortest(sess, step, m), 3),
                    "reached": None if engaged is None else h not in ctx.not_reached, "z": [round(m.z0, 3), round(m.z1, 3)]})
    return out, None, pin


def _pin_in(ctx: StepContext, m, pin: Dim) -> tuple[float, float]:
    """(how much thicker than the described diameter the pin is where it goes through this hole,
    how deep it sits in it). A collar further back counts: it has been in the hole or is in it now."""
    on = [b for b in ctx.pin_shafts if b.offset <= POSITION_TOL]
    went = [b.diameter for b in on if b.z0 < m.z1 - ENGAGE_MIN]
    thick = max(went, default=pin.value) - max(pin.value, pin.hi)
    sits = sum(max(0.0, min(m.z1, b.z1) - max(m.z0, b.z0)) for b in on)
    return (thick if thick > SPEC_TOL else 0.0), min(sits, m.z1 - m.z0)


def _shortest(sess: Session, step: Step, m) -> float:
    """How deep the shortest pin of the described range gets into a hole its tip ends in or before."""
    ctx, spec = sess.ctx(step), sess.pkg.parts[step.part].spec
    n = sess.pkg.spec_dim(sess.pkg.standard, spec, "length", f"standard_parts.{spec}")
    tip = min(b.z0 for b in ctx.pin_shafts if b.offset <= POSITION_TOL)
    less = max(0.0, ctx.pin_box.size.Z - n.lo) if n else 0.0
    return m.z1 - max(tip + less, m.z0)


def _fit_class(clearance: float, declared: str, rules: dict) -> str:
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
        return Item(iid, sid, title, FAIL, "有孔没找到：" + text, details, deps)
    out = [L["label"] for L in layers if L["reached"] is False]
    if out:
        return Item(iid, sid, title, FAIL, f"销到位后没插进 {'、'.join(out)}。" + text, details, deps)
    # wrong only if no size in the range gives the fit that was asked for
    wrong = [L for L in layers if not RANK[L["fit"]] <= RANK[L["declared_fit"]] <= RANK[L["fit_at_loosest"]]]
    if wrong:
        return Item(iid, sid, title, FAIL,
                    "说明和模型的配合对不上：" + "、".join(f"{L['label']} 说明写 {FIT_ZH[L['declared_fit']]}，模型是 {FIT_ZH[L['fit']]}"
                                                for L in wrong) + "。" + text, details, deps)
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
    if ctx.not_reached:
        return unchecked(iid, sid, title, f"销到位后没插进 {'、'.join(h.label for h in ctx.not_reached)}，数不清几处紧配合", deps)
    # a tight ring the pin only passes on its way still has to be pressed through
    maybe = [L for L in layers if L["reached"] and L["fit"] in ("tight", "clash")]
    tight = [L for L in maybe if L["fit_at_loosest"] in ("tight", "clash")]
    details = {"tight_layers": [L["hole"] for L in tight], "maybe_tight_layers": [L["hole"] for L in maybe],
               "tight_length_mm": round(sum(L["length_mm"] for L in tight), 3),
               "press_force": "未查：没有试片压入数据，不猜力气"}
    clash = [L["label"] for L in tight if L["fit"] == "clash" and L["fit_at_loosest"] == "clash"]
    if clash:
        return Item(iid, sid, title, FAIL, f"{'、'.join(clash)} 过盈太大，压不进", details, deps)
    size = ctx.pin_box.size.Z
    at_once = _most_at_once(tight, size)
    if len(at_once) >= 2:
        total = sum(L["length_mm"] for L in at_once)
        return Item(iid, sid, title, FAIL,
                    f"{len(at_once)} 处紧配合（" + "、".join(f"{L['label']} {L['length_mm']:.2f}" for L in at_once) +
                    f" mm，共 {total:.2f} mm），要同时压过去；压入力未查（无试片数据）。"
                    "建议只留一处紧配合，其余改滑配合", details, deps)
    may_clash = [L["label"] for L in maybe if L["fit"] == "clash"]
    if may_clash:
        return Item(iid, sid, title, UNCHECKED, f"未查：{'、'.join(may_clash)} 做到最小就压不进，要复测孔径", details, deps)
    others = _bad_parts(sess.pkg, ctx.installed)
    if not others:
        named = {h.part for h in ctx.through} | {u["part"] for u in ctx.undeclared}
        reach = sess.pkg.fit_rules["tight_max_clearance"] / 2
        others = [f"{sess.pkg.parts[n].label} 贴着销，说明里没写成孔" for n in ctx.installed
                  if n not in named and ctx.pin.distance_to(ctx.local(n)) <= reach]
    if others or ctx.undeclared:
        reason = "；".join(others) or f"销还穿过说明里没写的孔（{_undeclared_text(sess.pkg, ctx)}）"
        return Item(iid, sid, title, UNCHECKED, f"未查：{reason}，紧配合可能不止这些", details, deps)
    if len(_most_at_once(maybe, size)) >= 2:
        return Item(iid, sid, title, UNCHECKED, "未查：尺寸误差太大，可能有 2 处以上紧配合，要复测", details, deps)
    text = "没有紧配合" if not maybe else "只有 1 处紧配合" if len(maybe) == 1 else f"{len(maybe)} 处紧配合，但不会同时压"
    return Item(iid, sid, title, PASS, f"{text}；压入力未查（无试片数据）", details, deps)


def _most_at_once(layers: list[dict], pin_length: float) -> list[dict]:
    """The largest set of layers one pin can be in at the same time."""
    sets = [[M for M in layers if M["z"][1] >= L["z"][1] - 1e-9 and M["z"][0] < L["z"][1] + pin_length - 1e-6] for L in layers]
    return max(sets, key=len, default=[])


def _near_path(ctx: StepContext, loose: set[str]) -> list[str]:
    """Parts that can move, have no hole on this pin, and are close to where it travels."""
    r = max(abs(v) for v in (ctx.pin_box.min.X, ctx.pin_box.max.X, ctx.pin_box.min.Y, ctx.pin_box.max.Y))
    top = max(z for h in ctx.through for z in ctx.hole_local(h)[1]) + ctx.approach + ctx.pin_box.size.Z
    room = geom.cylinder_z(r + NEAR_PATH, ctx.pin_box.min.Z, top)
    named = {h.part for h in ctx.through}
    return [n for n in ctx.installed if n in loose and n not in named and geom.common_volume(ctx.local(n), room)[0] > 0]


def _entry_item(sess: Session, step: Step, iid, title, deps, layers, why, pin) -> Item:
    """Entry tolerance of every layer, and whether what positions that layer keeps it within it."""
    sid = step.id
    if why:
        return unchecked(iid, sid, title, why, deps)
    pkg, ctx = sess.pkg, sess.ctx(step)
    holds = [s for s in pkg.steps if s.id in step.aligned_by]
    loose, slack = sess.not_fixed(sid, step), sess.slack(sid, step)
    rows, fails, unknown = [], [], []
    for i, L in enumerate(layers):
        if L["fit"] is None:
            rows.append({"hole": L["hole"], "status": FAIL, "why": "没找到孔"})
            fails.append(f"{L['label']} 没找到孔")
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
            off = round(L["offset_mm"] + slack.get(L["part"], 0.0), 3)      # a part on tight pins still has a little play
            # an interference fit gives a negative allowance; that is a pressing problem (see .press),
            # for finding the hole a fixed bore only has to be on the axis the earlier layers guide
            if L["declared_fit"] in ("tight", "self_tap"):
                allowed = max(allowed, POSITION_TOL)
            row.update(source="固定件上的孔，按模型里离销轴多远算", expected_offset_mm=off, allowed_mm=allowed,
                       status=PASS if off <= allowed else FAIL)
            if row["status"] == FAIL:
                fails.append(f"{L['label']} 偏 {off:.2f} mm，容许 {allowed:.2f} mm")
        else:
            hold = next((h for h in holds if h.part == L["part"]), None)
            play = sess.play(hold, step) if hold else None
            if not play or "error" in play:
                row.update(source="会动的件，没有写怎么对位，或算不出它能跑多远", expected_offset_mm=None, status=UNCHECKED)
                unknown.append(L["label"])
            else:
                off = round(play["max_free_mm"] + L["offset_mm"], 3)
                state = check_hold(sess, hold, step)[0].status      # the same verdict as the hold step itself
                row.update(source=f"活动件 {pkg.parts[L['part']].label}，靠第 {hold.id} 步定位", expected_offset_mm=off,
                           status=state)
                if state == UNCHECKED:
                    unknown.append(L["label"])
                elif state == FAIL:
                    free = f"≥{off:.1f}" if play["unbounded"] else f"{off:.2f}"
                    fails.append(f"{L['label']} 是活动件，不扶能偏 {free} mm，只容许 {allowed:.2f} mm")
        if L["entry_chamfer_mm"] <= 0 and i > 0:
            row["guide"] = "孔口无导向（没有倒角或喇叭口）"
        rows.append(row)
    no_guide = [L["label"] for L, r in zip(layers, rows) if r.get("guide")]
    tail = ("；看不见的孔口没有导向：" + "、".join(no_guide)) if no_guide else ""
    details = {"layers": rows, "pin_tip_chamfer": "模型里的销倒角是示意，不算导向"}
    if fails:
        return Item(iid, sid, title, FAIL, "找孔风险：" + "；".join(fails) + tail, details, deps)
    if unknown:
        return Item(iid, sid, title, UNCHECKED, "未查：" + "、".join(unknown) + " 的位置偏差算不出" + tail, details, deps)
    others = _bad_parts(pkg, [step.part] + ctx.installed)
    if not others:
        others = [f"{pkg.parts[n].label} 是会动的件，离销走的路不到 {NEAR_PATH:g} mm，会不会滑过来没查" for n in _near_path(ctx, loose)]
    if others or ctx.undeclared:
        reason = "；".join(others) or f"销还穿过说明里没写的孔（{_undeclared_text(pkg, ctx)}）"
        return Item(iid, sid, title, UNCHECKED, f"未查：{reason}，要找的孔可能不止这些" + tail, details, deps)
    return Item(iid, sid, title, PASS, "每层的实际偏差都在入口容许量以内" + tail, details, deps)
