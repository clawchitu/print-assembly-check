"""Fits of every layer the pin goes through, how many are tight, and whether each entry can be found."""
from __future__ import annotations

from .context import _undeclared_text
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, unchecked
from .holes import POSITION_TOL
from .locating import Session, _allowed_offset, _hole_range, _pin_diameter, _untrusted, check_hold
from .package import Dim, Step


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
        c_lo, c_hi = d_lo - pin.hi, d_hi - pin.lo
        engaged = None if shank is None else max(0.0, min(m.z1, shank[1]) - max(m.z0, shank[0]))
        out.append({"hole": h.id, "label": h.label, "part": h.part, "diameter": round(m.diameter, 3),
                    "hole_length_mm": round(m.z1 - m.z0, 3),
                    "length_mm": None if engaged is None else round(engaged, 3),
                    "clearance_mm": [round(c_lo, 3), round(c_hi, 3)],
                    "fit": _fit_class(c_lo, h.fit, pkg.fit_rules), "fit_at_loosest": _fit_class(c_hi, h.fit, pkg.fit_rules),
                    "declared_fit": h.fit, "entry_chamfer_mm": round(m.entry_chamfer, 3),
                    "allowed_offset_mm": round(_allowed_offset(d_lo, pin, m.entry_chamfer), 3),
                    "offset_mm": round(m.offset, 3), "open": m.is_open,
                    "reached": None if engaged is None else h not in ctx.not_reached, "z": [round(m.z0, 3), round(m.z1, 3)]})
    return out, None, pin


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
    wrong = [L for L in layers if L["declared_fit"] not in (L["fit"], L["fit_at_loosest"])]
    if wrong:
        return Item(iid, sid, title, FAIL,
                    "说明和模型的配合对不上：" + "、".join(f"{L['label']} 说明写 {FIT_ZH[L['declared_fit']]}，模型是 {FIT_ZH[L['fit']]}"
                                                for L in wrong) + "。" + text, details, deps)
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
    # a tight ring the pin only passes on its way still has to be pressed through
    maybe = [L for L in layers if L["reached"] and L["fit"] in ("tight", "clash")]
    tight = [L for L in maybe if L["fit_at_loosest"] in ("tight", "clash")]
    details = {"tight_layers": [L["hole"] for L in tight], "maybe_tight_layers": [L["hole"] for L in maybe],
               "tight_length_mm": round(sum(L["length_mm"] for L in tight), 3),
               "press_force": "未查：没有试片压入数据，不猜力气"}
    clash = [L["label"] for L in tight if L["fit"] == "clash" and L["fit_at_loosest"] == "clash"]
    if clash:
        return Item(iid, sid, title, FAIL, f"{'、'.join(clash)} 过盈太大，压不进", details, deps)
    if len(tight) >= 2:
        return Item(iid, sid, title, FAIL,
                    f"{len(tight)} 处紧配合（" + "、".join(f"{L['label']} {L['length_mm']:.2f}" for L in tight) +
                    f" mm，共 {details['tight_length_mm']:.2f} mm），两处要同时压过去；压入力未查（无试片数据）。"
                    "建议只留一处紧配合，其余改滑配合", details, deps)
    others = _bad_parts(sess.pkg, ctx.installed)
    if others or ctx.undeclared:
        reason = "；".join(others) or f"销还穿过说明里没写的孔（{_undeclared_text(sess.pkg, ctx)}）"
        return Item(iid, sid, title, UNCHECKED, f"未查：{reason}，紧配合可能不止这些", details, deps)
    if len(maybe) >= 2:
        return Item(iid, sid, title, UNCHECKED, "未查：尺寸误差太大，可能有 2 处以上紧配合，要复测", details, deps)
    text = "只有 1 处紧配合" if maybe else "没有紧配合"
    return Item(iid, sid, title, PASS, f"{text}；压入力未查（无试片数据）", details, deps)


def _entry_item(sess: Session, step: Step, iid, title, deps, layers, why, pin) -> Item:
    """Entry tolerance of every layer, and whether what positions that layer keeps it within it."""
    sid = step.id
    if why:
        return unchecked(iid, sid, title, why, deps)
    pkg, ctx = sess.pkg, sess.ctx(step)
    holds = [s for s in pkg.steps if s.id in step.aligned_by]
    loose = set(pkg.loose_before(sid)) | set(pkg.wobbly_before(sid))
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
            row.update(source="第一层：手送销对孔（看得见），不算盲装", expected_offset_mm=None, status=PASS)
        elif L["part"] not in loose:
            off = L["offset_mm"]
            # an interference fit gives a negative allowance; that is a pressing problem (see .press),
            # for finding the hole a fixed bore only has to be on the axis the earlier layers guide
            allowed = max(allowed, POSITION_TOL)
            row.update(source="固定件上的孔，按模型里离销轴多远算", expected_offset_mm=off, allowed_mm=allowed,
                       status=PASS if off <= allowed else FAIL)
            if row["status"] == FAIL:
                fails.append(f"{L['label']} 偏 {off:.2f} mm，容许 {allowed:.2f} mm")
        else:
            hold = next((h for h in holds if h.part == L["part"]), None)
            play = sess.play(hold) if hold else None
            if not play or "error" in play:
                row.update(source="会动的件，没有写怎么对位，或算不出它能跑多远", expected_offset_mm=None, status=UNCHECKED)
                unknown.append(L["label"])
            else:
                off = round(play["max_free_mm"] + L["offset_mm"], 3)
                state = check_hold(sess, hold)[0].status      # the same verdict as the hold step itself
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
    others = _bad_parts(pkg, ctx.installed)
    if others or (pkg.parts[step.part].usable and ctx.undeclared):
        reason = "；".join(others) or f"销还穿过说明里没写的孔（{_undeclared_text(pkg, ctx)}）"
        return Item(iid, sid, title, UNCHECKED, f"未查：{reason}，要找的孔可能不止这些" + tail, details, deps)
    return Item(iid, sid, title, PASS, "每层的实际偏差都在入口容许量以内" + tail, details, deps)
