"""Locating: how far a placed part can wander before the pin is in, against what its hole allows."""
from __future__ import annotations

import math

import build123d as bd

from . import geom
from .context import StepContext
from .core import FAIL, PASS, Item, _bad_parts, guarded, unchecked
from .holes import HoleMatch
from .package import Dim, Hole, Package, Step

PLAY_LIMIT = 2.0        # mm: lateral play is searched at least up to here; more is reported as "≥"
PLAY_DIRS = 48          # directions tested on every ring of the lateral play search


def lateral_play(pkg: Package, step: Step, part: str, axis_plane: bd.Plane, limit: float = PLAY_LIMIT) -> dict:
    """How far `part` can slide sideways (perpendicular to the pin axis) before it is stopped.
    This is what holds a hole in place before the pin is in. Rotation is not searched.

    Rings of growing radius are tested all the way round until one is blocked in every direction.
    The answer is on the safe side: a free spot counts even if the part could not slide there, and
    parts that are loose themselves are not taken as a stop."""
    loose = set(pkg.loose_before(step.id))
    names = [n for n in pkg.installed_before(step.id) if n != part and n not in loose]
    shape = axis_plane.to_local_coords(pkg.parts[part].shape)
    others = {n: axis_plane.to_local_coords(pkg.parts[n].shape) for n in names}
    boxes = {n: o.bounding_box() for n, o in others.items()}

    def blocked(r, a):
        moved = bd.Pos(r * math.cos(a), r * math.sin(a), 0) * shape
        mb = moved.bounding_box()
        for n, o in others.items():
            if geom.boxes_overlap(mb, boxes[n]) and geom.common_volume(o, moved)[0] > 0:
                return n
        return None

    start = blocked(0, 0)
    if start:
        return {"error": f"放到位时已经和 {pkg.parts[start].label} 重叠"}
    stops: set[str] = set()

    def free_angle(r, last):
        """A direction in which the part is free at distance r, or None. Tries near `last` first, so a
        narrow slot at an odd angle is followed outwards instead of slipping between the directions."""
        near = [last + math.radians(d) for d in (0, 1, -1, 2, -2, 3, -3, 5, -5)] if last is not None else []
        by = set()
        for a in near + [2 * math.pi * k / PLAY_DIRS for k in range(PLAY_DIRS)]:
            who = blocked(r, a)
            if who is None:
                return a
            by.add(who)
        stops.clear()
        stops.update(by)
        return None

    lo, angle, hi = 0.0, None, None
    while lo < limit - 1e-9:
        t = min(limit, lo + (0.05 if lo < 0.3 - 1e-9 else 0.1))
        a = free_angle(t, angle)
        if a is None:
            hi = t
            break
        lo, angle = t, a
    if hi is not None:
        while hi - lo > 0.005:
            mid = (lo + hi) / 2
            a = free_angle(mid, angle)
            if a is None:
                hi = mid
            else:
                lo, angle = mid, a
    return {"max_free_mm": round(hi if hi is not None else limit, 3), "unbounded": hi is None,
            "direction_deg": None if angle is None else round(math.degrees(angle) % 360, 1),
            "stopped_by": sorted(stops) if hi is not None else [], "searched_to_mm": limit,
            "not_a_stop": sorted(loose - {part}), "rotation": "未查"}


def _insert_for_hold(pkg: Package, hold: Step) -> Step | None:
    return next((s for s in pkg.steps if s.action == "insert" and hold.id in s.aligned_by), None)


def _pin_diameter(pkg: Package, ins: Step) -> Dim | None:
    spec = pkg.parts[ins.part].spec
    return pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")


def _allowed_offset(hole_d: float, pin: Dim, chamfer: float) -> float:
    """Largest sideways offset at which the pin still enters the straight bore (worst case pin)."""
    return (hole_d - pin.hi) / 2 + chamfer


def _hole_range(h: Hole, m: HoleMatch) -> tuple[float, float]:
    """Smallest and largest bore: the modelled one, widened by the range the description gives."""
    if h.diameter.range is None:
        return m.diameter, m.diameter
    return min(m.diameter, h.diameter.lo), max(m.diameter, h.diameter.hi)


def _untrusted(pin: Dim, holes: list[Hole]) -> str | None:
    bad = (["销的直径"] if not pin.trusted else []) + [f"{h.label}的孔径" for h in holes if not h.diameter.trusted]
    return "、".join(bad) + " 是估的又没写误差范围，要复测" if bad else None


def _probe_hint(pkg: Package, ins: Step) -> str:
    tool = pkg.tools.get(ins.raw.get("removal_tool") or "", {}).get("label")
    return f"先用 {tool} 探孔再换销" if tool else "先用比孔细的杆探孔再换销"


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
            # search past what the holes allow, or "not stopped yet" could pass for "stays inside"
            ctx, pin = self.ctx(ins), _pin_diameter(pkg, ins)
            allowed = [_allowed_offset(m.diameter, pin, m.entry_chamfer) for m in ctx.matches.values()
                       if m.found] if pin else []
            self._play[hold.id] = lateral_play(pkg, hold, hold.part, ctx.plane,
                                               max([PLAY_LIMIT] + [a + 0.5 for a in allowed]))
        return self._play[hold.id]


def check_hold(sess: Session, step: Step) -> list[Item]:
    iid, title = f"{step.id}.locating", "定位：不扶的时候孔会跑多远"
    deps = [step.part] + [n for n in sess.pkg.installed_before(step.id) if n != step.part]
    return [guarded(sess, iid, step.id, title, deps, lambda: _locating_item(sess, step, iid, title, deps))]


def _locating_item(sess: Session, step: Step, iid: str, title: str, deps: list[str]) -> Item:
    pkg = sess.pkg
    bad = _bad_parts(pkg, deps)
    if bad:
        return unchecked(iid, step.id, title, "；".join(bad), deps)
    ins = _insert_for_hold(pkg, step)
    if ins is None:
        return unchecked(iid, step.id, title, "没有哪一步的销靠这一步对位（insert.aligned_by）", deps)
    pin = _pin_diameter(pkg, ins)
    deps = deps + [f"standard_parts.{pkg.parts[ins.part].spec}.diameter"]
    if pin is None:
        return unchecked(iid, step.id, title, "缺销的直径（standard_parts），算不出孔能容许偏多少", deps)
    play = sess.play(step)
    if play is None or "error" in play:
        return unchecked(iid, step.id, title, (play or {}).get("error", "算不出"), deps)
    ctx = sess.ctx(ins)
    holes = [pkg.holes[h] for h in step.raw["for_holes"]]
    why = _untrusted(pin, holes)
    if why:
        return unchecked(iid, step.id, title, why, deps)
    rows = []
    free = play["max_free_mm"]
    for h in holes:
        m = ctx.matches.get(h.id)
        if m is None or not m.found:
            return unchecked(iid, step.id, title, f"{h.id} 在模型里没找到，算不出容许量", deps)
        allowed = _allowed_offset(_hole_range(h, m)[0], pin, m.entry_chamfer)
        rows.append({"hole": h.id, "allowed_mm": round(allowed, 3), "margin_mm": round(allowed - free, 3)})
    worst = min(rows, key=lambda x: x["margin_mm"])
    free_s = f"≥{free:.1f}" if play["unbounded"] else f"{free:.2f}"
    label = pkg.parts[step.part].label
    details = {"play": play, "holes": rows}
    if worst["margin_mm"] >= 0 and not play["unbounded"]:
        return Item(iid, step.id, title, PASS,
                    f"{label} 最多能横着跑 {free_s} mm，不超过孔容许的 {worst['allowed_mm']:.2f} mm："
                    "放上去孔就基本对正（只算平移，转动没查）", details, deps)
    return Item(iid, step.id, title, FAIL,
                f"{label} 不扶的时候能横着跑 {free_s} mm，孔只容许偏 {worst['allowed_mm']:.2f} mm："
                f"没有有效定位，要靠手扶对孔（建议：扶稳，{_probe_hint(pkg, ins)}；改模型就加定位台阶）",
                details, deps)
