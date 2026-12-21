"""Locating: how far a placed part can wander before the pin is in, against what its hole allows."""
from __future__ import annotations

import math

import build123d as bd

from . import geom
from .context import ENGAGE_MIN, StepContext
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, guarded, unchecked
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


def _slack(start: set[str], links: list[dict[str, float]]) -> dict[str, float]:
    """How far each part can shift against the parts in `start`, along its shortest chain of pins.
    A link is one pin: {part: radial play of the pin in that part}."""
    out = dict.fromkeys(start, 0.0)
    changed = True
    while changed:
        changed = False
        for link in links:
            pin = min((out[n] + play for n, play in link.items() if n in out), default=math.inf)
            for n, play in link.items():
                if pin + play < out.get(n, math.inf) - 1e-9:
                    out[n], changed = pin + play, True
    return out


class Session:
    """Caches per-step results that other steps reuse (e.g. locating play feeds the insert checks)."""

    def __init__(self, pkg: Package):
        self.pkg = pkg
        self._play: dict[tuple[str, str, bool], dict] = {}
        self._ctx: dict[str, StepContext] = {}
        self._held: dict[tuple[str, str], tuple] = {}

    def ctx(self, step: Step) -> StepContext:
        if step.id not in self._ctx:
            self._ctx[step.id] = StepContext(self.pkg, step)
        return self._ctx[step.id]

    def _grips(self, ins: Step, along: Step) -> dict[str, float]:
        """Parts the pin of `ins` sits in, with its radial play there, measured: a sound pin whose
        shank is in a sound bore. What the description calls the fit is not enough. A pin that is not
        parallel to the pin of `along` stops nothing sideways to it that could slide along the pin."""
        pkg = self.pkg
        ctx, pin = self.ctx(ins), _pin_diameter(pkg, ins)
        parallel = abs(ctx.plane.z_dir.dot(self.ctx(along).plane.z_dir)) > 1 - 1e-6
        if (not parallel or not pkg.parts[ins.part].usable or pin is None or not pin.trusted or ctx.pin_problems or
                len(ctx.pin.solids()) != 1):
            return {}
        shank = ctx.shank_faces(pin)
        out: dict[str, float] = {}
        for h in ctx.through:
            m = ctx.matches.get(h.id)
            if (m and m.ok and h.diameter.trusted and
                    any(min(b.z1, m.z1) - max(b.z0, m.z0) >= ENGAGE_MIN for b in shank)):
                play = max(0.0, _hole_range(h, m)[1] - min(pin.lo, pin.value)) / 2
                out[h.part] = min(play, out.get(h.part, math.inf))
        return {**out, ins.part: 0.0} if out else {}

    def slack(self, step_id: str, along: Step) -> dict[str, float]:
        """How far each part in place when `step_id` starts can shift sideways to the pin of `along`,
        for parts that pins tie to fixed ones; parts that nothing measurable ties down are left out.
        Fixed (0) means the description says so: listed in a `state` step or placed with `secured_by`."""
        return self._holding(step_id, along)[0]

    def not_fixed(self, step_id: str, along: Step, how: tuple[str, ...] = ("loose", "wobbly")) -> set[str]:
        """Parts that can move sideways to the pin of `along` by more than a tight fit allows.

        Wobbly: tied to a fixed part by a pin or screw, but with more play than that, or in a way that
        is not measured. That includes a part clamped under a screw head: whether the head really
        presses on it is not checked, so it is not taken for granted. Loose: tied to nothing fixed."""
        slack, tied, seen = self._holding(step_id, along)
        limit = self.pkg.fit_rules["tight_max_clearance"]
        return {n for n in seen if slack.get(n, math.inf) > limit + 1e-9 and ("wobbly" if n in tied else "loose") in how}

    def _holding(self, step_id: str, along: Step) -> tuple[dict[str, float], set[str], list[str]]:
        key = (step_id, along.id)
        if key not in self._held:
            fixed: set[str] = set()
            seen: list[str] = []
            pins = []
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
                    pins.append(s)
            open_ = not fixed >= set(seen)       # nothing to work out when everything is declared fixed
            slack = _slack(fixed, [self._grips(s, along) for s in pins] if open_ else [])
            links = [{s.part: 0.0, **{self.pkg.holes[h].part: 0.0 for h in s.raw["through"]}} for s in pins]
            self._held[key] = slack, set(_slack(fixed, links)), seen
        return self._held[key]

    def play(self, hold: Step, ins: Step, wobbly_stops: bool = False) -> dict | None:
        """How far the held part can wander, sideways to the pin of `ins`. With `wobbly_stops`, parts
        tied down with some play count as a stop too, as if they stood exactly where they are drawn."""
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
                                           self.not_fixed(hold.id, ins, ("loose",) if wobbly_stops else ("loose", "wobbly")))
        return self._play[key]


def check_hold(sess: Session, step: Step, ins: Step | None = None) -> list[Item]:
    """The locating item of a hold step: for the pin of `ins`, or the worst over every pin that relies on it."""
    iid, title = f"{step.id}.locating", "定位：不扶的时候孔会跑多远"
    deps = [step.part] + [n for n in sess.pkg.installed_before(step.id) if n != step.part]
    pins = [ins] if ins else _inserts_for_hold(sess.pkg, step)
    if not pins:
        return [unchecked(iid, step.id, title, "没有哪一步的销靠这一步对位（insert.aligned_by）", deps)]
    items = [guarded(iid, step.id, title, deps, lambda p=p: _locating_item(sess, step, p, iid, title, deps)) for p in pins]
    return [min(items, key=lambda i: (FAIL, UNCHECKED, PASS).index(i.status))]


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

    def margins(play: dict, still: bool = False) -> dict:
        """The hole with the least room left. What stops the part may shift a little itself,
        unless it is taken to stand `still`."""
        rows.clear()
        give = 0.0 if still else max((slack.get(n, 0.0) for n in play["stopped_by"]), default=0.0)
        for h in holes:
            m = ctx.matches[h.id]
            allowed = _allowed_offset(_hole_range(h, m)[0], pin, m.entry_chamfer)
            rows.append({"hole": h.id, "allowed_mm": round(allowed, 3), "hole_offset_mm": round(m.offset, 3),
                         "stop_play_mm": round(give, 3),
                         "margin_mm": round(allowed - play["max_free_mm"] - m.offset - give, 3)})
        return min(rows, key=lambda x: x["margin_mm"])

    rows: list[dict] = []
    slack = sess.slack(step.id, ins)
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
    wobbly = sess.not_fixed(step.id, ins, ("wobbly",))
    if wobbly:
        second = sess.play(step, ins, wobbly_stops=True)
        if second is None or "error" in second:
            return unchecked(iid, step.id, title, "它要靠会晃的件挡住，能晃多少算不出：" + (second or {}).get("error", "有件不能用"), deps)
        if not second["unbounded"] and margins(second, still=True)["margin_mm"] >= 0:
            return unchecked(iid, step.id, title, "要靠 " + "、".join(pkg.parts[n].label for n in ([n for n in second["stopped_by"] if n in wobbly] or sorted(wobbly))) +
                             " 挡住，可它自己没有紧固在固定件上（销有间隙，或者只靠螺丝头压着），会不会一起动没算", deps)
        margins(play)
    lead = pkg.spec_dim(pkg.standard, pkg.parts[ins.part].spec, "tip_chamfer", f"standard_parts.{pkg.parts[ins.part].spec}")
    if not play["unbounded"] and worst["margin_mm"] + (lead.lo if lead else LEAD_GUESS) >= 0:
        return unchecked(iid, step.id, title, f"{label} 能横着跑 {free_s} mm，孔只容许偏 {worst['allowed_mm']:.2f} mm，"
                         "差的这一点要靠销头的倒角导进去，倒角没核实过", deps)
    return Item(iid, step.id, title, FAIL,
                f"{label} 不扶的时候能横着跑 {free_s} mm，孔只容许偏 {worst['allowed_mm']:.2f} mm："
                f"没有有效定位，要靠手扶对孔（建议：扶稳，{_probe_hint(pkg, ins)}；改模型就加定位台阶）",
                details, deps)
