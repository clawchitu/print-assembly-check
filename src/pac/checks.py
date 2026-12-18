"""The checks. Every check returns pass / fail / unchecked; missing input is never a pass.

Geometry is evaluated in the local frame of an insertion: the pin axis is local Z
through the origin and the pin moves towards -Z while it is pressed in.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

import build123d as bd

from . import geom
from .holes import HoleMatch, match
from .package import Dim, Hole, Package, Step

PASS, FAIL, UNCHECKED = "pass", "fail", "unchecked"
STATUS_ZH = {PASS: "通过", FAIL: "不通过", UNCHECKED: "未查"}

SWEEP_STEP = 0.5        # mm between sampled positions (pin is 12 mm long, so samples overlap heavily)
BISECT_TOL = 0.01       # mm: first contact is located to this resolution
PROBE_INSET = 0.005     # mm: path probe is this much thinner than the tightest designed bore
PLAY_LIMIT = 2.0        # mm: lateral play is searched up to here; more is reported as "≥ 2.0"
PLAY_DIRS = 8
COAX_TOL = 0.01       # mm: a fixed bore this close to the guided axis counts as on-axis


@dataclass
class Item:
    id: str
    step: str
    title: str
    status: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"id": self.id, "step": self.step, "title": self.title, "status": self.status,
                "status_zh": STATUS_ZH[self.status], "summary": self.summary,
                "depends_on": self.depends_on, "details": self.details}


def unchecked(id_: str, step: str, title: str, why: str, deps: list[str]) -> Item:
    return Item(id_, step, title, UNCHECKED, f"未查：{why}", {"reason": why}, deps)


def _bad_parts(pkg: Package, names: list[str]) -> list[str]:
    return [f"{n}：{pkg.parts[n].problem}" for n in names if not pkg.parts[n].usable]


class StepContext:
    """Geometry of one insertion step in its local frame, built lazily and shared by the checks."""

    def __init__(self, pkg: Package, step: Step):
        self.pkg, self.step = pkg, step
        ax = step.raw["axis"]
        self.plane = geom.axis_plane(ax["point"], ax["dir"])
        self.moving = step.part
        self.installed = [n for n in pkg.installed_before(step.id) if n != self.moving]
        self.through = [pkg.holes[h] for h in step.raw["through"]]
        self.approach = float(step.raw.get("approach_mm", 20.0))

    def local(self, name: str) -> bd.Shape:
        return self._local[name]

    @cached_property
    def _local(self) -> dict[str, bd.Shape]:
        return {n: geom.to_local(self.plane, p.shape) for n, p in self.pkg.parts.items() if p.usable}

    def hole_local(self, h: Hole) -> tuple[tuple[float, float], tuple[float, float]]:
        a = self.plane.to_local_coords(bd.Vector(*h.start))
        b = self.plane.to_local_coords(bd.Vector(*h.end))
        return ((a.X + b.X) / 2, (a.Y + b.Y) / 2), (a.Z, b.Z)

    @cached_property
    def matches(self) -> dict[str, HoleMatch]:
        out = {}
        cache: dict[str, list] = {}
        for h in self.through:
            if not self.pkg.parts[h.part].usable:
                continue
            shape = self.local(h.part)
            if h.part not in cache:
                cache[h.part] = geom.bores(shape)
            xy, z = self.hole_local(h)
            out[h.id] = match(h.id, shape, xy, z, h.diameter.value, cache[h.part])
        return out

    # --- the moving pin -------------------------------------------------------------------------
    @cached_property
    def pin(self) -> bd.Shape:
        return self.local(self.moving)

    @cached_property
    def pin_box(self) -> bd.BoundBox:
        return self.pin.bounding_box()

    @cached_property
    def probe(self) -> bd.Shape:
        """The pin clipped to just inside the tightest coaxial designed bore: designed press-fit
        surfaces touch the pin by definition; anything else the probe hits is in the way."""
        r_pin = (self.pin_box.max.X - self.pin_box.min.X) / 2
        coax = [m.diameter / 2 for m in self.matches.values() if m.found and m.offset is not None and m.offset <= 0.05]
        r = min([r_pin] + coax) - PROBE_INSET
        b = self.pin_box
        clip = geom.cylinder_z(r, b.min.Z - 1, b.max.Z + 1)
        return self.pin & clip

    def hit(self, shape: bd.Shape, names: list[str]) -> tuple[str, float, bd.BoundBox] | None:
        """First obstacle (by name order) that intersects `shape`."""
        sb = shape.bounding_box()
        for n in names:
            o = self.local(n)
            if not geom.boxes_overlap(sb, o.bounding_box()):
                continue
            vol, box = geom.common_volume(o, shape)
            if vol > 0:
                return n, vol, box
        return None

    def sweep(self, shape: bd.Shape, names: list[str], direction: float, length: float, start: float = 0.0):
        """Move `shape` along local Z by `direction`*t, t from `start` to `start`+`length`.
        Returns None if the whole path is clear, else (t_first_contact, part, volume, box)."""
        def at(t):
            return bd.Pos(0, 0, direction * t) * shape
        n = max(1, math.ceil(length / SWEEP_STEP))
        prev = start
        for i in range(n + 1):
            t = start + min(length, i * SWEEP_STEP)
            h = self.hit(at(t), names)
            if h:
                if i == 0:
                    return t, *h
                lo, hi = prev, t   # lo clear, hi blocked
                while hi - lo > BISECT_TOL:
                    mid = (lo + hi) / 2
                    if self.hit(at(mid), names):
                        hi = mid
                    else:
                        lo = mid
                h = self.hit(at(hi), names)
                return hi, *h
            prev = t
        return None


# ------------------------------------------------------------------------------------------------
def check_place(pkg: Package, step: Step) -> list[Item]:
    deps = [step.part] + [n for n in pkg.installed_before(step.id) if n != step.part]
    title = "放到位后和已装件不重叠"
    iid = f"{step.id}.final_clear"
    bad = _bad_parts(pkg, deps)
    if bad:
        return [unchecked(iid, step.id, title, "；".join(bad), deps)]
    me = pkg.parts[step.part].shape
    hits = []
    for n in deps[1:]:
        vol, box = geom.common_volume(pkg.parts[n].shape, me)
        if vol > 0:
            hits.append({"part": n, "volume_mm3": round(vol, 4)})
    if hits:
        return [Item(iid, step.id, title, FAIL,
                     "到位后和 " + "、".join(pkg.parts[h["part"]].label for h in hits) + " 重叠",
                     {"overlaps": hits}, deps)]
    return [Item(iid, step.id, title, PASS, f"{pkg.parts[step.part].label} 放到位后不和已装件重叠", {}, deps)]


def lateral_play(pkg: Package, step: Step, part: str, axis_plane: bd.Plane) -> dict:
    """How far `part` can slide sideways (perpendicular to the pin axis) before it hits something.
    This is what holds a hole in place before the pin is in. Rotation is not searched."""
    names = [n for n in pkg.installed_before(step.id) if n != part]
    shape = axis_plane.to_local_coords(pkg.parts[part].shape)
    others = {n: axis_plane.to_local_coords(pkg.parts[n].shape) for n in names}

    def blocked(dx, dy):
        moved = bd.Pos(dx, dy, 0) * shape
        mb = moved.bounding_box()
        for n, o in others.items():
            if geom.boxes_overlap(mb, o.bounding_box()) and geom.common_volume(o, moved)[0] > 0:
                return n
        return None

    start = blocked(0, 0)
    if start:
        return {"error": f"放到位时已经和 {start} 重叠"}
    per_dir = []
    for k in range(PLAY_DIRS):
        a = 2 * math.pi * k / PLAY_DIRS
        ux, uy = math.cos(a), math.sin(a)
        lo, hi, who = 0.0, None, None
        t = 0.25
        while t <= PLAY_LIMIT + 1e-9:
            who = blocked(ux * t, uy * t)
            if who:
                hi = t
                break
            lo = t
            t += 0.25
        if hi is None:
            per_dir.append({"angle_deg": round(math.degrees(a)), "free_mm": PLAY_LIMIT, "limited": False, "by": None})
            continue
        while hi - lo > 0.005:
            mid = (lo + hi) / 2
            if blocked(ux * mid, uy * mid):
                hi = mid
            else:
                lo = mid
        per_dir.append({"angle_deg": round(math.degrees(a)), "free_mm": round(lo, 3), "limited": True, "by": who})
    worst = max(per_dir, key=lambda d: d["free_mm"])
    return {"max_free_mm": worst["free_mm"], "unbounded": not worst["limited"], "directions": per_dir,
            "names": names}


def _insert_for_hold(pkg: Package, hold: Step) -> Step | None:
    return next((s for s in pkg.steps if s.action == "insert" and s.raw.get("aligned_by") == hold.id), None)


def _pin_diameter(pkg: Package, ins: Step) -> Dim | None:
    spec = pkg.parts[ins.part].spec
    return pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")


def _allowed_offset(hole_d: float, pin: Dim, chamfer: float) -> float:
    """Largest sideways offset at which the pin still enters the straight bore (worst case pin)."""
    return (hole_d - pin.hi) / 2 + chamfer


class Session:
    """Caches per-step results that other steps reuse (e.g. locating play feeds the insert checks)."""

    def __init__(self, pkg: Package):
        self.pkg = pkg
        self._play: dict[str, dict] = {}
        self._ctx: dict[str, StepContext] = {}

    def ctx(self, step: Step) -> StepContext:
        if step.id not in self._ctx:
            self._ctx[step.id] = StepContext(self.pkg, step)
        return self._ctx[step.id]

    def play(self, hold: Step) -> dict | None:
        pkg = self.pkg
        deps = [hold.part] + [n for n in pkg.installed_before(hold.id) if n != hold.part]
        if _bad_parts(pkg, deps):
            return None
        ins = _insert_for_hold(pkg, hold)
        if ins is None:
            return None
        if hold.id not in self._play:
            self._play[hold.id] = lateral_play(pkg, hold, hold.part, self.ctx(ins).plane)
        return self._play[hold.id]


def check_hold(sess: Session, step: Step) -> list[Item]:
    pkg = sess.pkg
    iid, title = f"{step.id}.locating", "定位：不扶的时候孔会跑多远"
    deps = [step.part] + [n for n in pkg.installed_before(step.id) if n != step.part]
    bad = _bad_parts(pkg, deps)
    if bad:
        return [unchecked(iid, step.id, title, "；".join(bad), deps)]
    ins = _insert_for_hold(pkg, step)
    if ins is None:
        return [unchecked(iid, step.id, title, "没有哪一步的销靠这一步对位（insert.aligned_by）", deps)]
    pin = _pin_diameter(pkg, ins)
    deps = deps + [f"standard_parts.{pkg.parts[ins.part].spec}.diameter"]
    if pin is None:
        return [unchecked(iid, step.id, title, "缺销的直径（standard_parts），算不出孔能容许偏多少", deps)]
    play = sess.play(step)
    if play is None or "error" in play:
        return [unchecked(iid, step.id, title, (play or {}).get("error", "算不出"), deps)]
    ctx = sess.ctx(ins)
    rows, worst = [], None
    for hid in step.raw.get("for_holes", []):
        m = ctx.matches.get(hid)
        if m is None or not m.found:
            return [unchecked(iid, step.id, title, f"{hid} 在模型里没找到，算不出容许量", deps)]
        allowed = _allowed_offset(m.diameter, pin, m.entry_chamfer)
        margin = allowed - play["max_free_mm"]
        rows.append({"hole": hid, "allowed_mm": round(allowed, 3), "margin_mm": round(margin, 3)})
        worst = margin if worst is None else min(worst, margin)
    free = play["max_free_mm"]
    free_s = f"≥{free:.1f}" if play["unbounded"] else f"{free:.2f}"
    label = pkg.parts[step.part].label
    details = {"play": play, "holes": rows}
    if worst is not None and worst >= 0:
        return [Item(iid, step.id, title, PASS,
                     f"{label} 最多能横着跑 {free_s} mm，不超过孔容许的 {rows[0]['allowed_mm']:.2f} mm：放上去孔就基本对正",
                     details, deps)]
    return [Item(iid, step.id, title, FAIL,
                 f"{label} 不扶的时候能横着跑 {free_s} mm，孔只容许偏 {rows[0]['allowed_mm']:.2f} mm："
                 f"没有有效定位，要靠手扶对孔（建议：扶稳，先用 1.5 内六角探孔再换销；改模型就加定位台阶）",
                 details, deps)]


# ------------------------------------------------------------------------------------------------
def check_insert(sess: Session, step: Step) -> list[Item]:
    pkg = sess.pkg
    ctx = sess.ctx(step)
    items: list[Item] = []
    sid = step.id
    hole_parts = list(dict.fromkeys(h.part for h in ctx.through))
    spec = pkg.parts[step.part].spec
    pin = _pin_diameter(pkg, step)
    pin_key = f"standard_parts.{spec}.diameter"

    # 1. holes vs description ---------------------------------------------------------------------
    iid, title = f"{sid}.holes", "孔和说明对得上（逐段）"
    bad = _bad_parts(pkg, hole_parts)
    if bad:
        items.append(unchecked(iid, sid, title, "；".join(bad), hole_parts))
    else:
        rows = []
        for h in ctx.through:
            m = ctx.matches[h.id]
            rows.append({"hole": h.id, "label": h.label, "found": m.found, "diameter": m.diameter,
                         "z": [m.z0, m.z1], "offset_mm": None if m.offset is None else round(m.offset, 3),
                         "open": m.is_open, "entry_chamfer_mm": round(m.entry_chamfer, 3), "problems": m.problems})
        probs = [f"{r['label']}（{r['hole']}）{'；'.join(r['problems'])}" for r in rows if r["problems"]]
        if probs:
            items.append(Item(iid, sid, title, FAIL, "；".join(probs), {"holes": rows}, hole_parts))
        else:
            items.append(Item(iid, sid, title, PASS,
                              f"{len(rows)} 段孔都在销轴上找到了，孔径和位置和说明一致", {"holes": rows}, hole_parts))

    # 2. straight insertion along the whole path ---------------------------------------------------
    iid, title = f"{sid}.path", "整段直插：沿销轴一路压到底"
    deps = [step.part] + ctx.installed
    bad = _bad_parts(pkg, deps)
    if bad:
        items.append(unchecked(iid, sid, title, "；".join(bad), deps))
    else:
        items.append(_path_item(pkg, ctx, iid, title, deps))

    # 3–5. fits, press, entry ---------------------------------------------------------------------
    fit_deps = hole_parts + [pin_key]
    bad = _bad_parts(pkg, hole_parts)
    missing = None if pin is not None else "缺销的直径（standard_parts）"
    layers = []
    if not bad and missing is None:
        for h in ctx.through:
            m = ctx.matches[h.id]
            if not m.found:
                layers.append({"hole": h.id, "label": h.label, "fit": None})
                continue
            c_lo, c_hi = m.diameter - pin.hi, m.diameter - pin.lo
            cls = _fit_class(c_lo, pkg.fit_rules)
            layers.append({"hole": h.id, "label": h.label, "part": h.part, "diameter": round(m.diameter, 3),
                           "length_mm": round(m.z1 - m.z0, 3), "clearance_mm": [round(c_lo, 3), round(c_hi, 3)],
                           "fit": cls, "declared_fit": h.fit, "entry_chamfer_mm": round(m.entry_chamfer, 3),
                           "offset_mm": round(m.offset, 3), "z": [round(m.z0, 3), round(m.z1, 3)]})
    why = "；".join(bad) if bad else missing
    items.append(_fits_item(sid, layers, why, fit_deps, pin))
    items.append(_press_item(sid, layers, why, fit_deps))
    items.append(_entry_item(sess, step, ctx, layers, why, fit_deps, pin))

    # 6. removal ------------------------------------------------------------------------------------
    items.append(_removal_item(pkg, ctx, step))

    # 7–8. not done this round --------------------------------------------------------------------
    items.append(unchecked(f"{sid}.sight", sid, "视线：压销时看不看得见下面的孔", "视线本轮不做（第二轮做）", []))
    items.append(unchecked(f"{sid}.print_fit", sid, "打印出来以后的松紧",
                           "没有同机同料的试片数据，只报了设计值", fit_deps))
    return items


def _fit_class(clearance_min: float, rules: dict) -> str:
    if clearance_min <= rules["tight_max_clearance"]:
        return "tight"
    if clearance_min <= rules["slip_max_clearance"]:
        return "slip"
    return "loose"


FIT_ZH = {"tight": "紧配合", "slip": "滑配合", "loose": "松（间隙大）", None: "没找到孔"}


def _layer_text(L: dict) -> str:
    if L["fit"] is None:
        return f"{L['label']}：没找到孔"
    return (f"{L['label']} Ø{L['diameter']:.2f} 长 {L['length_mm']:.2f}：{FIT_ZH[L['fit']]}"
            f"（单边 {L['clearance_mm'][0] / 2:+.3f}～{L['clearance_mm'][1] / 2:+.3f}）")


def _fits_item(sid, layers, why, deps, pin) -> Item:
    iid, title = f"{sid}.fits", "每层配合（按设计值）"
    if why:
        return unchecked(iid, sid, title, why, deps)
    wrong = [L for L in layers if L["fit"] is not None and L["fit"] != L["declared_fit"]]
    missing = [L for L in layers if L["fit"] is None]
    text = "；".join(_layer_text(L) for L in layers)
    details = {"layers": layers, "pin_diameter": pin.describe()}
    if missing:
        return Item(iid, sid, title, FAIL, "有孔没找到：" + text, details, deps)
    if wrong:
        return Item(iid, sid, title, FAIL,
                    "说明和模型的配合对不上：" + "、".join(f"{L['label']} 说明写 {FIT_ZH[L['declared_fit']]}，模型是 {FIT_ZH[L['fit']]}"
                                                for L in wrong) + "。" + text, details, deps)
    return Item(iid, sid, title, PASS, text, details, deps)


def _press_item(sid, layers, why, deps) -> Item:
    iid, title = f"{sid}.press", "压不压得动：一根销几处紧配合"
    if why:
        return unchecked(iid, sid, title, why, deps)
    tight = [L for L in layers if L["fit"] == "tight"]
    details = {"tight_layers": [L["hole"] for L in tight],
               "tight_length_mm": round(sum(L["length_mm"] for L in tight), 3),
               "press_force": "未查：没有试片压入数据，不猜力气"}
    if len(tight) >= 2:
        return Item(iid, sid, title, FAIL,
                    f"{len(tight)} 处紧配合（" + "、".join(f"{L['label']} {L['length_mm']:.2f}" for L in tight) +
                    f" mm，共 {details['tight_length_mm']:.2f} mm），两处要同时压过去；压入力未查（无试片数据）。"
                    "建议只留一处紧配合，其余改滑配合", details, deps)
    text = "只有 1 处紧配合" if tight else "没有紧配合"
    return Item(iid, sid, title, PASS, f"{text}；压入力未查（无试片数据）", details, deps)


def _entry_item(sess: Session, step: Step, ctx: StepContext, layers, why, deps, pin) -> Item:
    """Entry tolerance of every layer, and whether what positions that layer keeps it within it."""
    sid = step.id
    iid, title = f"{sid}.entry", "找孔：每层入口容许偏多少、实际会偏多少（含导向）"
    if why:
        return unchecked(iid, sid, title, why, deps)
    pkg = sess.pkg
    hold = next((s for s in pkg.steps if s.id == step.raw.get("aligned_by")), None)
    rows, fails, unknown = [], [], []
    for i, L in enumerate(layers):
        if L["fit"] is None:
            rows.append({"hole": L["hole"], "status": FAIL, "why": "没找到孔"})
            fails.append(f"{L['label']} 没找到孔")
            continue
        allowed = _allowed_offset(L["diameter"], pin, L["entry_chamfer_mm"])
        row = {"hole": L["hole"], "allowed_mm": round(allowed, 3), "guide_chamfer_mm": L["entry_chamfer_mm"]}
        if i == 0:
            row.update(source="第一层：手送销对孔（看得见），不算盲装", expected_offset_mm=None, status=PASS)
        elif L["part"] != _held(hold) and L["part"] in ctx.installed:
            off = L["offset_mm"]
            # an interference fit gives a negative allowance; that is a pressing problem (see .press),
            # for finding the hole a fixed bore only has to be on the axis the earlier layers guide
            allowed = max(allowed, 0.0) + COAX_TOL
            row["allowed_mm"] = round(allowed, 3)
            row.update(source="固定件上的孔，按模型里离销轴多远算", expected_offset_mm=off,
                       status=PASS if off <= allowed else FAIL)
            if row["status"] == FAIL:
                fails.append(f"{L['label']} 偏 {off:.2f} mm，容许 {allowed:.2f} mm")
        else:
            play = sess.play(hold) if hold and hold.part == L["part"] else None
            if not play or "error" in play:
                row.update(source="活动件，没有对位步骤或算不出它能跑多远", expected_offset_mm=None, status=UNCHECKED)
                unknown.append(L["label"])
            else:
                off = play["max_free_mm"]
                row.update(source=f"活动件 {pkg.parts[L['part']].label}，靠第 {hold.id} 步定位", expected_offset_mm=off,
                           status=PASS if off <= allowed + 1e-9 else FAIL)
                if row["status"] == FAIL:
                    s = f"≥{off:.1f}" if play["unbounded"] else f"{off:.2f}"
                    fails.append(f"{L['label']} 是活动件，不扶能偏 {s} mm，只容许 {allowed:.2f} mm")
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
    return Item(iid, sid, title, PASS, "每层的实际偏差都在入口容许量以内" + tail, details, deps)


def _held(hold: Step | None) -> str | None:
    return hold.part if hold else None


def _layer_at(ctx: StepContext, z: float) -> str:
    for h in ctx.through:
        _, zz = ctx.hole_local(h)
        lo, hi = min(zz), max(zz)
        if lo - 0.05 <= z <= hi + 0.05:
            return f"{h.label}（{h.id}）"
    return "不在任何一层孔里（途中）"


def _path_item(pkg: Package, ctx: StepContext, iid: str, title: str, deps: list[str]) -> Item:
    tops = [max(ctx.hole_local(h)[1]) for h in ctx.through]
    pin_bottom = ctx.pin_box.min.Z
    S = max(tops) + ctx.approach - pin_bottom
    # move from S (pin well above the entry) down to 0 (final position)
    res = ctx.sweep(bd.Pos(0, 0, S) * ctx.probe, ctx.installed, -1.0, S)
    final = ctx.hit(ctx.probe, ctx.installed)
    details = {"travel_mm": round(S, 3), "approach_mm": ctx.approach, "probe_radius_mm": None,
               "final_position_clear": final is None}
    pb = ctx.probe.bounding_box()
    details["probe_radius_mm"] = round((pb.max.X - pb.min.X) / 2, 4)
    if res is None:
        return Item(iid, title=title, step=ctx.step.id, status=PASS,
                    summary=f"从入口上方 {ctx.approach:g} mm 一路压到底，沿途和到位后都不碰（设计压紧面除外）",
                    details=details, depends_on=deps)
    t, who, vol, box = res
    s_left = S - t                       # distance still to go when it first touches
    tip_z = pin_bottom + s_left          # local: 0 = entry face of the axis point, negative = deeper
    where = _layer_at(ctx, tip_z)
    tip_w = ctx.plane.from_local_coords(bd.Vector(0, 0, tip_z))
    details.update(first_contact={"part": who, "remaining_mm": round(s_left, 3), "tip_depth_mm": round(-tip_z, 3),
                                  "tip_world": [round(tip_w.X, 3), round(tip_w.Y, 3), round(tip_w.Z, 3)],
                                  "layer": where, "contact_depth_mm": [round(-box.max.Z, 3), round(-box.min.Z, 3)],
                                  "volume_mm3": round(vol, 5)})
    tail = "（到位的地方本身不碰，是半路被挡）" if final is None else "（到位后也重叠）"
    depth = f"入口下 {-tip_z:.2f} mm" if tip_z <= 0 else f"入口上方 {tip_z:.2f} mm"
    return Item(iid, ctx.step.id, title, FAIL,
                f"直插受阻：销尖到{depth}（{where}，坐标 {tip_w.X:.2f}, {tip_w.Y:.2f}, {tip_w.Z:.2f}）时碰到 "
                f"{pkg.parts[who].label}，离装到位还差 {s_left:.2f} mm{tail}", details, deps)


def _removal_item(pkg: Package, ctx: StepContext, step: Step) -> Item:
    sid = step.id
    iid, title = f"{sid}.removal", "反向顶出：装好以后能不能把销顶出来"
    tool_key = step.raw.get("removal_tool")
    deps = [step.part] + ctx.installed + [f"tools.{tool_key}"]
    bad = _bad_parts(pkg, [step.part] + ctx.installed)
    if bad:
        return unchecked(iid, sid, title, "；".join(bad), deps)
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

    def attempt(direction: int, removed: list[str]) -> dict:
        obst = [n for n in names if n not in removed]
        # the tool comes in from outside everything that is still installed
        world_lo = min([pb.min.Z] + [ctx.local(n).bounding_box().min.Z for n in obst]) - 1
        world_hi = max([pb.max.Z] + [ctx.local(n).bounding_box().max.Z for n in obst]) + 1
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
        ex = ctx.sweep(ctx.probe, obst, float(direction), need)
        if ex:
            t, who, vol, box = ex
            out["blocked_by"].append({"part": who, "what": "销退出的路被挡", "pin_can_move_mm": round(t, 3)})
        if tool_len > reach.lo:
            out["tool_too_short"] = f"工具要伸 {tool_len:.1f} mm，{tool_label} 最短只有 {reach.lo:g} mm"
        out["ok"] = not out["blocked_by"] and "tool_too_short" not in out
        return out

    tries = [attempt(+1, []), attempt(-1, [])]
    details: dict[str, Any] = {"tool": tool_label, "tool_diameter_mm": tool_d.hi, "direct": tries}
    if any(t["ok"] for t in tries):
        ok = next(t for t in tries if t["ok"])
        return Item(iid, sid, title, PASS, f"能直接顶出：{ok['side']}，用 {tool_label}", details, deps)
    # try again with the blocking parts taken off
    after = []
    for d, t in zip((+1, -1), tries):
        blockers = list(dict.fromkeys(b["part"] for b in t["blocked_by"]))
        if blockers:
            r = attempt(d, blockers)
            r["removed_first"] = blockers
            after.append(r)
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
    return Item(iid, sid, title, FAIL, f"顶不出来，拆了挡路的件也不行（{blocked_txt}）", details, deps)


def _gap_txt(b: dict) -> str:
    if "pin_can_move_mm" in b:
        return f" 挡住销（销只能走 {b['pin_can_move_mm']:.2f} mm）"
    return f" 挡住工具（离销端 {b['distance_from_pin_end_mm']:.2f} mm）"
