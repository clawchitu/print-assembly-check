"""Locating: how far a placed part can wander before the pin is in, against what its hole allows."""
from __future__ import annotations

import math

import build123d as bd

from . import geom
from .context import StepContext
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, dimension, measured
from .holes import HoleMatch
from .package import Dim, Hole, Package, Step

PLAY_LIMIT = 2.0        # mm: lateral play is searched at least up to here; more is reported as "≥"
PLAY_DIRS = 48          # directions tested on every ring of the lateral play search, besides those along flat walls
MAX_DIPS = 6            # local minima of the overlap that are followed up on a ring that looks blocked
LEAD_GUESS = 0.05       # mm, estimated: lead-in of a pin tip when the description gives none; only ever leads to "unchecked"


def lateral_play(pkg: Package, step: Step, part: str, axis_plane: bd.Plane, limit: float = PLAY_LIMIT,
                 moving: set[str] = frozenset()) -> dict:
    """How far `part` can slide sideways (perpendicular to the pin axis) before it is stopped.
    This is what holds a hole in place before the pin is in. Rotation is not searched.

    Rings of growing radius are tested all the way round until one is blocked in every direction.
    The answer is on the safe side: a free spot counts even if the part could not slide there, and
    parts that can move themselves (`moving`) are not taken as a stop."""
    names = [n for n in pkg.installed_before(step.id) if n != part and n not in moving]
    shape = axis_plane.to_local_coords(pkg.parts[part].shape)
    others = {n: axis_plane.to_local_coords(pkg.parts[n].shape) for n in names}
    boxes = {n: o.bounding_box() for n, o in others.items()}

    def blocked(r, a):
        moved = bd.Pos(r * math.cos(a), r * math.sin(a), 0) * shape
        mb = moved.bounding_box()
        for n, o in others.items():
            vol = geom.common_volume(o, moved)[0] if geom.boxes_overlap(mb, boxes[n]) else 0.0
            if vol > 0:
                return n, vol
        return None

    start = blocked(0, 0)
    if start:
        return {"error": f"放到位时已经和 {pkg.parts[start[0]].label} 重叠"}
    stops: set[str] = set()
    # a part between two close walls can only slide exactly along them, so those directions are tried
    # too; a wall further away than `reach` leaves a gap wide enough for the evenly spaced ones
    reach = 0.05 + limit * math.sin(math.pi / PLAY_DIRS)
    walls = geom.wall_tangents(shape, list(others.values()), reach).union(
        *(geom.wall_tangents(o, [shape], reach) for o in others.values()))
    dirs = [a + turn for a in sorted(walls) for turn in (0, math.pi)] + [2 * math.pi * k / PLAY_DIRS for k in range(PLAY_DIRS)]

    def overlap(r, a):
        moved = bd.Pos(r * math.cos(a), r * math.sin(a), 0) * shape
        mb = moved.bounding_box()
        return sum(geom.common_volume(o, moved)[0] for n, o in others.items() if geom.boxes_overlap(mb, boxes[n]))

    def squeeze(r, a, around):
        """Last try at a ring that looks blocked: turn from `a`, a direction with less overlap than its
        neighbours, to where the overlap is smallest (golden section), for a narrow gap that lies
        between the tested directions. `around` is the larger overlap next to `a`: when what is left is
        too much to vanish within the remaining angle at twice that slope, the gap is not here."""
        slope = 2 * around / (2 * math.pi / PLAY_DIRS)
        g, lo_, hi_ = (math.sqrt(5) - 1) / 2, a - 2 * math.pi / PLAY_DIRS, a + 2 * math.pi / PLAY_DIRS
        m0, m1 = hi_ - g * (hi_ - lo_), lo_ + g * (hi_ - lo_)
        v0, v1 = overlap(r, m0), overlap(r, m1)
        while 0 < min(v0, v1) <= slope * (hi_ - lo_) and hi_ - lo_ > 5e-4:
            if v0 < v1:
                hi_, m1, v1 = m1, m0, v0
                m0 = hi_ - g * (hi_ - lo_)
                v0 = overlap(r, m0)
            else:
                lo_, m0, v0 = m0, m1, v1
                m1 = lo_ + g * (hi_ - lo_)
                v1 = overlap(r, m1)
        return m0 if v0 <= 0 else m1 if v1 <= 0 else None

    def free_angle(r, last):
        """A direction in which the part is free at distance r, or None. Tries near `last` first, so a
        narrow slot at an odd angle is followed outwards instead of slipping between the directions."""
        near = [last + math.radians(d) for d in (0, 1, -1, 2, -2, 3, -3, 5, -5)] if last is not None else []
        by, vols = set(), {}
        for a in near + dirs:
            who = blocked(r, a)
            if who is None:
                return a
            by.add(who[0])
            vols[a] = who[1]
        even = [vols[a] for a in dirs[-PLAY_DIRS:]]
        dips = [k for k in range(PLAY_DIRS) if even[k] <= even[k - 1] and even[k] <= even[(k + 1) % PLAY_DIRS]]
        for k in sorted(dips, key=even.__getitem__)[:MAX_DIPS]:
            a = squeeze(r, dirs[k - PLAY_DIRS], max(even[k - 1], even[(k + 1) % PLAY_DIRS]))
            if a is not None:
                return a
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
            "not_a_stop": sorted(set(moving) - {part}), "rotation": "未查"}


def _inserts_for_hold(pkg: Package, hold: Step) -> list[Step]:
    return [s for s in pkg.steps if s.action == "insert" and hold.id in s.aligned_by]


def _pin_diameter(pkg: Package, ins: Step) -> Dim | None:
    spec = pkg.parts[ins.part].spec
    return pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")


def _allowed_offset(hole_d: float, pin: Dim, chamfer: float) -> float:
    """Largest sideways offset at which the pin still enters the straight bore (worst case pin)."""
    return (hole_d - pin.hi) / 2 + chamfer


def offset_limit(h: Hole, hole_d: float, pin: Dim, chamfer: float, of: str) -> dict:
    """What the hole allows, as a limit, with how it was worked out."""
    return computed_limit(f"allowed_offset.{h.id}", f"{h.label} 入口容许偏", "<=", round(_allowed_offset(hole_d, pin, chamfer), 3),
                          f"（孔最小 {hole_d:.3g} − 销最大 {pin.hi:.4g}）÷ 2 + 入口倒角 {chamfer:.2g}", f"holes.{h.id}",
                          of=of, guessed="、".join(n for n, d in (("销径", pin), ("孔径", h.diameter)) if d.source == "estimated"))


def _hole_range(h: Hole, m: HoleMatch) -> tuple[float, float]:
    """Smallest and largest bore: the modelled one, widened by the range the description gives."""
    if h.diameter.range is None:
        return m.diameter, m.diameter
    return min(m.diameter, h.diameter.lo), max(m.diameter, h.diameter.hi)


def _untrusted(pin: Dim, holes: list[Hole]) -> str | None:
    bad = (["销的直径"] if not pin.trusted else []) + [f"{h.label}的孔径" for h in holes if not h.diameter.trusted]
    return "、".join(bad) + " 是估的又没写误差范围，要复测" if bad else None


def hold_advice(pkg: Package, ins: Step, parts: list[str]) -> list[dict]:
    """What helps when `parts` can wander before the pin of `ins` is in."""
    key = ins.raw.get("removal_tool") or ""
    thick = pkg.spec_dim(pkg.tools, key, "diameter", f"tools.{key}")
    way = [pkg.holes[h] for h in ins.raw["through"]]
    last = max((i for i, h in enumerate(way) if h.part in parts), default=len(way) - 1)
    holes = [h.diameter for h in way[:last + 1]]
    # a tool that does not go into the hole, or into one before it, cannot feel for it
    tool = pkg.tools[key].get("label", key) if thick and all(thick.hi < min(d.lo, d.value) for d in holes) else None
    who = "、".join(pkg.parts[n].label for n in dict.fromkeys(parts))
    return [advice("hold_and_probe", f"扶稳，先用 {tool} 探孔再换销" if tool else "扶稳，先用比孔细的杆探孔再换销", reprint=False),
            advice("add_locator", f"加定位台阶，让 {who} 放上去孔就对正")]


class Session:
    """Caches per-step results that other steps reuse (e.g. locating play feeds the insert checks)."""

    def __init__(self, pkg: Package):
        self.pkg = pkg
        self._play: dict[tuple[str, str, bool], dict] = {}
        self._ctx: dict[str, StepContext] = {}
        self._held: dict[str, dict[str, str]] = {}

    def ctx(self, step: Step) -> StepContext:
        if step.id not in self._ctx:
            self._ctx[step.id] = StepContext(self.pkg, step)
        return self._ctx[step.id]

    def not_fixed(self, step_id: str, how: tuple[str, ...] = ("loose", "wobbly")) -> set[str]:
        """Parts in place when `step_id` starts that the description does not declare fixed.

        Fixed means listed in a `state` step or placed with `secured_by`. Everything else may move:
        wobbly when a pin or screw ties it to a fixed part, loose when nothing does. How far a pinned
        part can move is not worked out, so it is never taken for a stop, however tight the pin."""
        if step_id not in self._held:
            fixed: set[str] = set()
            seen: list[str] = []
            pins: list[set[str]] = []
            for s in self.pkg.steps:
                if s.id == step_id:
                    break
                if s.action == "state":
                    fixed |= set(s.installed)
                elif s.action == "place":
                    seen.append(s.part)
                    if s.raw.get("secured_by"):
                        fixed.add(s.part)
                elif s.action == "insert":
                    seen.append(s.part)
                    pins.append({s.part} | {self.pkg.holes[h].part for h in s.raw["through"]})
            tied, before = set(fixed), None
            while tied != before:
                before = set(tied)
                for p in pins:
                    if p & tied:
                        tied |= p
            self._held[step_id] = {n: "wobbly" if n in tied else "loose" for n in seen if n not in fixed}
        return {n for n, h in self._held[step_id].items() if h in how}

    def play(self, hold: Step, ins: Step, wobbly_stops: bool = False) -> dict | None:
        """How far the held part can wander, sideways to the pin of `ins`. With `wobbly_stops`, parts
        held by a pin or screw count as a stop too, as if they stood exactly where they are drawn."""
        pkg = self.pkg
        deps = [hold.part] + [n for n in pkg.installed_before(hold.id) if n != hold.part]
        if _bad_parts(pkg, deps):
            return None
        key = (hold.id, ins.id, wobbly_stops)
        if key not in self._play:
            # search past what the holes allow, or "not stopped yet" could pass for "stays inside"
            ctx, pin = self.ctx(ins), _pin_diameter(pkg, ins)
            allowed = [_allowed_offset(m.diameter, pin, m.entry_chamfer) for m in ctx.matches.values()
                       if m.found] if pin else []
            self._play[key] = lateral_play(pkg, hold, hold.part, ctx.plane,
                                           max([PLAY_LIMIT] + [a + 0.5 for a in allowed]),
                                           self.not_fixed(hold.id, ("loose",) if wobbly_stops else ("loose", "wobbly")))
        return self._play[key]


def check_hold(sess: Session, step: Step, ins: Step | None = None) -> list[Item]:
    """The locating item of a hold step: for the pin of `ins`, or the worst over every pin that relies on it."""
    iid, title = f"{step.id}.locating", "定位：不扶的时候孔会跑多远"
    deps = [step.part] + [n for n in sess.pkg.installed_before(step.id) if n != step.part]
    pins = [ins] if ins else _inserts_for_hold(sess.pkg, step)
    if not pins:
        return [unchecked(iid, step.id, title, "没有哪一步的销靠这一步对位（insert.aligned_by）", deps)]
    items = [guarded(iid, step.id, title, deps, lambda p=p: _locating_item(sess, step, p, iid, title, deps)) for p in pins]
    k = min(range(len(items)), key=lambda i: (FAIL, UNCHECKED, PASS).index(items[i].status))
    if len(pins) > 1:
        items[k].summary = f"几根销都靠这一步，最差的是 {sess.pkg.parts[pins[k].part].label}：{items[k].summary}"
    return [items[k]]


def _locating_item(sess: Session, step: Step, ins: Step, iid: str, title: str, deps: list[str]) -> Item:
    pkg = sess.pkg
    bad = _bad_parts(pkg, deps)
    if bad:
        return unchecked(iid, step.id, title, "；".join(bad), deps)
    pin = _pin_diameter(pkg, ins)
    deps = deps + [f"standard_parts.{pkg.parts[ins.part].spec}.diameter"]
    if pin is None:
        return unchecked(iid, step.id, title, "缺销的直径（standard_parts），算不出孔能容许偏多少", deps)
    play = sess.play(step, ins)
    if play is None or "error" in play:
        return unchecked(iid, step.id, title, (play or {}).get("error", "算不出"), deps)
    ctx = sess.ctx(ins)
    # every hole of this part on this pin has to line up, listed in for_holes or not
    listed = [pkg.holes[h] for h in step.raw["for_holes"]]
    known = {h for s in _inserts_for_hold(pkg, step) for h in s.raw["through"]}
    stray = [h.id for h in listed if h.id not in known]
    if stray:
        return unchecked(iid, step.id, title, f"{'、'.join(stray)} 没有哪根靠这一步对位的销穿过", deps)
    holes = [h for h in ctx.through if h.part == step.part]
    why = _untrusted(pin, holes)
    if why:
        return unchecked(iid, step.id, title, why, deps)

    def margins(play: dict) -> dict:
        """The hole with the least room left."""
        rows.clear()
        for h in holes:
            m = ctx.matches[h.id]
            allowed = _allowed_offset(_hole_range(h, m)[0], pin, m.entry_chamfer)
            rows.append({"hole": h.id, "allowed_mm": round(allowed, 3), "hole_offset_mm": round(m.offset, 3),
                         "margin_mm": round(allowed - play["max_free_mm"] - m.offset, 3)})
        return min(rows, key=lambda x: x["margin_mm"])

    rows: list[dict] = []
    for h in holes:
        m = ctx.matches.get(h.id)
        if m is None or not m.found:
            return unchecked(iid, step.id, title, f"{h.id} 在模型里没找到，算不出容许量", deps)
        if m.problems:
            return unchecked(iid, step.id, title, f"{h.label}（{h.id}）本身就不对（{'；'.join(m.problems)}），对不对得正没有意义", deps)
    free = play["max_free_mm"]
    worst = margins(play)
    free_s = f"≥{free:.1f}" if play["unbounded"] else f"{free:.2f}"
    label = pkg.parts[step.part].label
    details = {"play": play, "holes": rows}
    if worst["margin_mm"] >= 0 and not play["unbounded"]:
        return Item(iid, step.id, title, PASS,
                    f"{label} 最多能横着跑 {free_s} mm，不超过孔容许的 {worst['allowed_mm']:.2f} mm："
                    "放上去孔就基本对正（只算平移，转动没查）", details, deps)
    wobbly = sess.not_fixed(step.id, ("wobbly",))
    if wobbly:
        second = sess.play(step, ins, wobbly_stops=True)
        if second is None or "error" in second:
            return unchecked(iid, step.id, title, "它要靠销或螺丝带着的件挡住，能晃多少算不出：" + (second or {}).get("error", "有件不能用"), deps)
        if not second["unbounded"] and margins(second)["margin_mm"] >= 0:
            return unchecked(iid, step.id, title, "要靠 " + "、".join(pkg.parts[n].label for n in ([n for n in second["stopped_by"] if n in wobbly] or sorted(wobbly))) +
                             " 挡住，可它只是被销或螺丝带着，说明里没写固定，会不会一起动没算；确实装牢的，在它的 place 里写 secured_by；是销或螺丝本身的，列进后面一步 state", deps)
        margins(play)
    lead = pkg.spec_dim(pkg.standard, pkg.parts[ins.part].spec, "tip_chamfer", f"standard_parts.{pkg.parts[ins.part].spec}")
    if not play["unbounded"] and worst["margin_mm"] + (lead.lo if lead else LEAD_GUESS) >= 0:
        return unchecked(iid, step.id, title, f"{label} 能横着跑 {free_s} mm，孔只容许偏 {worst['allowed_mm']:.2f} mm，"
                         "差的这一点要靠销头的倒角导进去，倒角没核实过", deps)
    return failed(iid, step.id, title, "no_locator",
                  f"{label} 不扶的时候能横着跑 {free_s} mm，孔只容许偏 {worst['allowed_mm']:.2f} mm："
                  "没有有效定位，要靠手扶对孔", details, deps, hold_advice(pkg, ins, [step.part]), ["只算了平移，转动没查"], lambda: _loose_evidence(pkg, ctx, pin, step.part, play, worst))


def _loose_evidence(pkg: Package, ctx: StepContext, pin: Dim, part: str, play: dict, worst: dict) -> Evidence:
    h, m = pkg.holes[worst["hole"]], ctx.matches[worst["hole"]]
    free, more = play["max_free_mm"], " 以上" if play["unbounded"] else ""
    found = [measured("free_play", f"{pkg.parts[part].label} 不扶时能横着跑", free, at_least=play["unbounded"])]
    if m.offset >= 0.001:
        found.append(measured(f"hole_offset.{h.id}", f"{h.label} 的孔本来就离销轴", m.offset, ref=f"holes.{h.id}"))
    spec = pkg.parts[ctx.step.part].spec
    found.append(dimension("pin_diameter", "销径", pin, f"standard_parts.{spec}.diameter"))
    return Evidence([], [h.id], found, [offset_limit(h, _hole_range(h, m)[0], pin, m.entry_chamfer, "free_play")],
                    [anchor(h.start, f"{h.label} 的孔：不扶能偏 {free:.2f} mm{more}，只容许 {worst['allowed_mm']:.2f} mm", part, "free_play")])
