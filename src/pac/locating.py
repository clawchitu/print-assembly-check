"""Locating: how far a placed part can wander before the pin is in, against what its hole allows."""
from __future__ import annotations

import math

import build123d as bd

from . import fixing, geom
from .context import StepContext
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, dimension, measured
from .holes import POSITION_TOL, HoleMatch
from .names import called, spoken
from .package import Dim, Hole, Package, Step
from .rough import MODEL_SLACK, rough_parts
from .text import mm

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
    me, stops_at = geom.body(shape), {n: geom.body(o) for n, o in others.items()}

    def blocked(r, a):
        moved = me.shifted(r * math.cos(a), r * math.sin(a), 0)
        for n, o in stops_at.items():
            vol = geom.common_volume(o, moved)[0]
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
        moved = me.shifted(r * math.cos(a), r * math.sin(a), 0)
        return sum(geom.common_volume(o, moved)[0] for o in stops_at.values())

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


def _allowed_offset(hole_d: float, pin: Dim, chamfer: float, fit: str = "") -> float:
    """Largest sideways offset at which the pin still enters the straight bore (worst case pin). A screw is wider than
    the hole it cuts or turns into; it only has to stand on its axis."""
    return max((hole_d - pin.hi) / 2 + chamfer, POSITION_TOL if fit in ("thread", "self_tap", "heat_set") else -math.inf)


def offset_limit(h: Hole, hole_d: float, pin: Dim, chamfer: float, of: str) -> dict:
    """What the hole allows, as a limit, with how it was worked out."""
    return computed_limit(f"allowed_offset.{h.id}", f"{h.label} 入口容许偏", "<=", round(_allowed_offset(hole_d, pin, chamfer, h.fit), 3),
                          ("销只要在孔的轴线上就找得到；" if h.fit in ("thread", "self_tap", "heat_set") else "") + f"（孔最小 {hole_d:.3g} − 销最大 {pin.hi:.4g}）÷ 2 + 入口倒角 {chamfer:.2g}", f"holes.{h.id}",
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
        self._play: dict[tuple[str, str, bool, bool], dict] = {}
        self._play_along: dict[tuple, dict] = {}
        self._ctx: dict[str, StepContext] = {}
        self._held: dict[tuple[str, bool], dict[str, str]] = {}

    def ctx(self, step: Step) -> StepContext:
        if step.id not in self._ctx:
            self._ctx[step.id] = StepContext(self.pkg, step)
        return self._ctx[step.id]

    def done(self, step: Step) -> None:
        """Let go of the copies made for a step: over the 70 fasteners of an arm they would fill the memory."""
        self._ctx.pop(step.id, None)

    def not_fixed(self, step_id: str, how: tuple[str, ...] = ("loose", "wobbly")) -> set[str]:
        """Parts in place when `step_id` starts that the description does not declare fixed.

        Fixed means listed in a `state` step or placed with a `secured_by` that can be leaned on (`fixing`). Everything else may move:
        wobbly when a pin or screw ties it to a fixed part, loose when nothing does. How far a pinned
        part can move is not worked out, so it is never taken for a stop, however tight the pin."""
        return {n for n, h in self._how(step_id).items() if h in how}

    def _how(self, step_id: str, stops=fixing.stops) -> dict[str, str]:
        """{part that is not fixed: loose or wobbly}. `stops`: what of all that is said to hold a part does."""
        key = (step_id, stops)
        if key not in self._held:
            # fixed to what: every sub-assembly starts as a frame of its own, and one that was joined to another stays one
            frame: dict[str, str] = {}
            links: list[set[str]] = []
            at = next((s.where for s in self.pkg.steps if s.id == step_id), "main")
            for s in self.pkg.steps:
                if s.id == step_id:
                    break
                if s.action == "state" or s.action == "place" and stops(s.raw.get("secured_by")):
                    frame |= dict.fromkeys(s.brings, s.where)
                elif s.action == "join" and stops(s.raw.get("secured_by")):
                    frame |= {n: s.where for n, f in frame.items() if f == s.raw["sub"]}
                elif s.action == "insert":
                    links.append({s.part} | {self.pkg.holes[h].part for h in s.raw["through"]})
            here = self.pkg.installed_before(step_id)
            fixed = {n for n in here if frame.get(n) == at}
            links += [{n for n in here if frame.get(n) == f} for f in set(frame.values()) - {at}]
            tied, before = set(fixed), None
            while tied != before:
                before = set(tied)
                for p in links:
                    if p & tied:
                        tied |= p
            self._held[key] = {n: "wobbly" if n in tied else "loose" for n in here if n not in fixed}
        return self._held[key]

    def on_word(self, step_id: str) -> set[str]:
        """Parts that are fixed when `step_id` starts only because of a `secured_by`: glue, a clip. Nobody has worked out whether that holds, so such
        a part stands still itself, but is no proof that another one does."""
        return set(self._how(step_id, _nothing)) - set(self._how(step_id))

    def over_on_word(self, hold: Step, ins: Step, play: dict) -> list[Step]:
        """The joins, between a hold and the pin that relies on it, that are fixed only by what is said. Not those after which it is stated to be in
        place, or all that stops it is."""
        ids = [s.id for s in self.pkg.steps]
        after = self.pkg.steps[ids.index(hold.id):ids.index(ins.id)]
        return [s for i, s in enumerate(after) if s.action == "join" and hold.part in self.pkg.carried(s) and s.raw.get("secured_by")
                and not (there := {n for q in after[i:] if q.action == "state" for n in q.brings}) & {hold.part}
                and not (play["stopped_by"] and set(play["stopped_by"]) <= there)]

    def sure_play(self, hold: Step, ins: Step, rough_stops: bool = True) -> dict | None:
        """`play`, when it is known and hangs on nothing that is only said to hold; None otherwise."""
        said, play = (self.play(hold, ins, rough_stops=rough_stops, said_stops=s) for s in (True, False))       # what it overlaps shows in the first only
        if not said or not play or "error" in said or "error" in play or play["unbounded"] or self.over_on_word(hold, ins, play):
            return None
        return play

    def said(self, step_id: str) -> dict[str, list[tuple[dict | str, bool]]]:
        """{part in place when `step_id` starts: everything the description says holds it, and whether that holds all it came over with}.
        What is stated to be there needs none."""
        out: dict[str, list[tuple[dict | str, bool]]] = {}
        for s in self.pkg.steps:
            if s.id == step_id:
                break
            if s.action == "state":
                for n in s.brings:
                    out.pop(n, None)
            elif raw := s.raw.get("secured_by"):
                for n in self.pkg.carried(s):
                    out.setdefault(n, []).append((raw, s.action == "join"))
        here = set(self.pkg.installed_before(step_id))
        return {n: rows for n, rows in out.items() if n in here}

    def _given(self, step_id: str) -> set[str]:
        """Parts that would stand firmer if all that is said to hold something did not give way: a magnet, their own weight."""
        now, then = self._how(step_id), self._how(step_id, bool)
        return {n for n, h in now.items() if then.get(n) != h}

    def _taken_along(self, hold: Step, ins: Step) -> str | None:
        """The join, between a hold and the pin that relies on it, that takes the held part along without fixing it."""
        ids, where = [s.id for s in self.pkg.steps], hold.where
        for s in self.pkg.steps[ids.index(hold.id):ids.index(ins.id)]:
            if s.action == "join" and s.raw["sub"] == where:
                if not fixing.stops(s.raw.get("secured_by")):
                    return s.id
                where = s.where
        return None

    def play(self, hold: Step, ins: Step, wobbly_stops: bool = False, rough_stops: bool = True, said_stops: bool = False) -> dict | None:
        """How far the held part can wander, sideways to the pin of `ins`. With `said_stops`, parts that only a `secured_by` fixes are stops too. With
        `wobbly_stops`, these and parts held by a pin or screw, or by what others may not lean on, as if they stood exactly where they are drawn. Without
        `rough_stops`, parts that are not drawn as they are stop nothing."""
        pkg = self.pkg
        deps = [hold.part] + [n for n in pkg.installed_before(hold.id) if n != hold.part]
        if _bad_parts(pkg, deps):
            return None
        if away := self._taken_along(hold, ins):
            return {"error": f"第 {hold.id} 步是在 {hold.where} 这一摊上扶的，第 {away} 步把整摊并了过去，没写靠什么固定，或者写的那种不算装牢，并过去以后还对不对得准算不出"}
        rough = set(rough_parts(pkg, deps[1:]))
        rough_stops = rough_stops or not rough
        word = set() if wobbly_stops or said_stops else self.on_word(hold.id)
        key = (hold.id, ins.id, wobbly_stops, rough_stops, bool(word))
        if key not in self._play:
            # search past what the holes allow, or "not stopped yet" could pass for "stays inside"
            ctx, pin = self.ctx(ins), _pin_diameter(pkg, ins)
            allowed = [_allowed_offset(m.diameter, pin, m.entry_chamfer) for m in ctx.matches.values()
                       if m.found] if pin else []
            limit, way = max([PLAY_LIMIT] + [a + 0.5 for a in allowed]), (*ctx.plane.x_dir, *ctx.plane.z_dir)
            # sideways to one of two pins that run the same way is sideways to the other
            shared = (hold.id, wobbly_stops, rough_stops, bool(word), limit, *(round(x, 9) for x in way))
            if shared not in self._play_along:
                self._play_along[shared] = lateral_play(pkg, hold, hold.part, ctx.plane, limit, (
                    self.not_fixed(hold.id, ("loose",)) - self._given(hold.id) if wobbly_stops else self.not_fixed(hold.id)) | word | (set() if rough_stops else rough))
            self._play[key] = self._play_along[shared]
        return self._play[key]


def check_hold(sess: Session, step: Step, ins: Step | None = None) -> list[Item]:
    """The locating item of a hold step: for the pin of `ins`, or the worst over every pin that relies on it."""
    iid, title = f"{step.id}.locating", "定位：不扶的时候孔会跑多远"
    deps = [step.part] + [n for n in sess.pkg.installed_before(step.id) if n != step.part]
    pins = [ins] if ins else _inserts_for_hold(sess.pkg, step)
    if not pins:
        return [unchecked(iid, step.id, title, "扶着它，可没有哪颗销或螺丝说是靠这一步对正的", deps, ["steps[insert].aligned_by"])]
    items = [guarded(iid, step.id, title, deps, lambda p=p: _locating_item(sess, step, p, iid, title, deps)) for p in pins]
    k = min(range(len(items)), key=lambda i: (FAIL, UNCHECKED, PASS).index(items[i].status))
    if len(pins) > 1:
        one = len({called(sess.pkg, p) for p in pins}) == 1
        items[k] = spoken(sess.pkg, pins[k], [items[k]])[0]
        items[k].summary = f"{'几根销' if one else '几个件'}都靠这一步，最差的是 {sess.pkg.parts[pins[k].part].label}：{items[k].summary}"
    return [items[k]]


def _locating_item(sess: Session, step: Step, ins: Step, iid: str, title: str, deps: list[str]) -> Item:
    pkg = sess.pkg
    bad = _bad_parts(pkg, deps)
    if bad:
        return unchecked(iid, step.id, title, "；".join(bad), deps)
    pin = _pin_diameter(pkg, ins)
    deps = deps + [f"standard_parts.{pkg.parts[ins.part].spec}.diameter"]
    if pin is None:
        return unchecked(iid, step.id, title, "没写销的直径，算不出孔能容许偏多少", deps, [f"standard_parts.{pkg.parts[ins.part].spec}.diameter"])
    play = sess.play(step, ins)
    if play is None or "error" in play:
        return unchecked(iid, step.id, title, (play or {}).get("error", "算不出"), deps)
    ctx = sess.ctx(ins)
    # every hole of this part on this pin has to line up, listed in for_holes or not
    listed = [pkg.holes[h] for h in step.raw["for_holes"]]
    known = {h for s in _inserts_for_hold(pkg, step) for h in s.raw["through"]}
    stray = [f"{h.label}（{h.id}）" for h in listed if h.id not in known]
    if stray:
        return unchecked(iid, step.id, title, f"{'、'.join(stray)}没有哪根靠这一步对位的销穿过", deps)
    holes = [h for h in ctx.through if h.part == step.part]
    why = _untrusted(pin, holes)
    if why:
        return unchecked(iid, step.id, title, why, deps)

    def margins(play: dict) -> dict:
        """The hole with the least room left."""
        rows.clear()
        for h in holes:
            m = ctx.matches[h.id]
            allowed = _allowed_offset(_hole_range(h, m)[0], pin, m.entry_chamfer, h.fit)
            rows.append({"hole": h.id, "allowed_mm": round(allowed, 3), "hole_offset_mm": round(m.offset, 3),
                         "margin_mm": round(allowed - play["max_free_mm"] - m.offset, 3)})
        return min(rows, key=lambda x: x["margin_mm"])

    rows: list[dict] = []
    for h in holes:
        m = ctx.matches.get(h.id)
        if m and m.gap:
            return unchecked(iid, step.id, title, f"{h.label}（{h.id}）{m.gap}", deps)
        if m is None or not m.found:
            return unchecked(iid, step.id, title, f"{h.label}（{h.id}）在模型里没找到，算不出容许量", deps)
        if m.problems:
            return unchecked(iid, step.id, title, f"{h.label}（{h.id}）本身就不对（{'；'.join(m.problems)}），对不对得正没有意义", deps)
    worst = margins(play)
    lean = sess.on_word(step.id)
    with_them = sess.play(step, ins, said_stops=True) if lean else play
    if "error" in with_them:            # drawn into one of them
        return unchecked(iid, step.id, title, with_them["error"], deps)
    if lean and (play["unbounded"] or worst["margin_mm"] < 0):
        play = with_them                # what is not enough even so is not enough
        worst = margins(play)
    else:
        lean = set()
    free = play["max_free_mm"]
    free_s = f"≥{free:.1f}" if play["unbounded"] else f"{free:.2f}"
    label = pkg.parts[step.part].label
    details = {"play": play, "holes": rows}
    rough = [n for n in rough_parts(pkg, deps[:-1]) if n != step.part]
    if rough:
        details["rough_stops"] = rough
    if worst["margin_mm"] >= 0 and not play["unbounded"]:
        sure = sess.play(step, ins, rough_stops=False) if rough else play       # what is drawn as it is may do without the others
        does = "error" not in sure and not sure["unbounded"] and margins(sure)["margin_mm"] >= 0
        margins(play)
        if why := _on_whose_word(sess, step, ins, play if lean or not does else sure, lean, details):
            return Item(iid, step.id, title, UNCHECKED, why, details | {"fields": ["steps[state].installed"]}, deps)
        if rough and not does:
            return Item(iid, step.id, title, UNCHECKED, f"未查：要靠 {_names(pkg, [n for n in play['stopped_by'] if n in rough] or rough)} 挡住，模型只是包络或示意，要对实物", details, deps)
    if worst["margin_mm"] >= 0 and not play["unbounded"]:
        return Item(iid, step.id, title, PASS,
                    f"{label} 最多能横着跑 {free_s} mm，不超过孔容许的 {mm(worst['allowed_mm'])} mm："
                    "放上去孔就基本对正（只算平移，转动没查）", details, deps)
    given = sess._given(step.id)
    wobbly = sess.not_fixed(step.id, ("wobbly",)) | given
    if wobbly:
        second = sess.play(step, ins, wobbly_stops=True)
        if second is None or "error" in second:
            return unchecked(iid, step.id, title, "它要靠销或螺丝带着的件挡住，能晃多少算不出：" + (second or {}).get("error", "有件不能用"), deps)
        if not second["unbounded"] and margins(second)["margin_mm"] >= 0:
            stops = [n for n in second["stopped_by"] if n in wobbly] or sorted(wobbly)
            if weak := [n for n in stops if n in given]:
                said = sess.said(step.id)
                return unchecked(iid, step.id, title, "要靠 " + "、".join(f"{pkg.parts[n].label}（{_weak(said.get(n, []))}）" for n in weak) +
                                 " 挡住，这样留住的件推得动，不算挡块。扶着它装，或者真的装牢以后，在后面加一步 state 写明它已经装好", deps, ["steps[state].installed"])
            return unchecked(iid, step.id, title, "要靠 " + "、".join(pkg.parts[n].label for n in stops) +
                             " 挡住，可它只是被销或螺丝带着，会不会一起动没算。确实装牢的，在后面加一步 state，写明它已经装好", deps, ["steps[state].installed"])
        margins(play)
    lead = pkg.spec_dim(pkg.standard, pkg.parts[ins.part].spec, "tip_chamfer", f"standard_parts.{pkg.parts[ins.part].spec}")
    if not play["unbounded"] and worst["margin_mm"] + (lead.lo if lead else LEAD_GUESS) >= 0:
        return unchecked(iid, step.id, title, f"{label} 能横着跑 {free_s} mm，孔只容许偏 {mm(worst['allowed_mm'])} mm，"
                         "差的这一点要靠销头的倒角导进去，倒角没核实过", deps)
    # going just past what the hole allows is enough; a sketch that is further off than that cannot be what stops it
    past = MODEL_SLACK + max(0.0, worst["allowed_mm"] - worst["hole_offset_mm"]) + (lead.hi if lead else LEAD_GUESS) + 0.01
    vague = [n for n in rough if pkg.parts[n].model == "schematic" and geom.closer_than(pkg.parts[step.part].shape, pkg.parts[n].shape, past)]
    if vague:
        return Item(iid, step.id, title, UNCHECKED, f"未查：能横着跑 {free_s} mm，可旁边的 {_names(pkg, vague)} 是示意模型，实物大一点就可能挡住，要对实物", details, deps)
    return failed(iid, step.id, title, "no_locator",
                  f"{label} 不扶的时候能横着跑 {free_s} mm，孔只容许偏 {mm(worst['allowed_mm'])} mm："
                  "没有有效定位，要靠手扶对孔", details, deps, hold_advice(pkg, ins, [step.part]), ["只算了平移，转动没查"], lambda: _loose_evidence(pkg, ctx, pin, step.part, play, worst))


def _on_whose_word(sess: Session, step: Step, ins: Step, play: dict, lean: set[str], details: dict) -> str:
    """Why it is not known to stay over its holes, when that hangs on a `secured_by`; empty when it does not."""
    label = sess.pkg.parts[step.part].label
    by = sorted(set(play["stopped_by"]) & lean) or sorted(lean)
    over = sess.over_on_word(step, ins, play)
    if not by and not over:
        return ""
    said = sess.said(step.id)
    details["relies_on_said"] = {n: [fixing.kind(raw) for raw, _ in said.get(n, [])] for n in by} | ({step.part: [fixing.kind(s.raw["secured_by"]) for s in over]} if over else {})
    words = ["要靠 " + "、".join(sess.pkg.parts[n].label + (f"（说明里写靠「{_named(said[n])}」固定）" if n in said else "（它连着的件，说明里写了靠什么固定）") for n in by) + f" 挡住，{label} 才对得准"] if by else []
    words += [f"第 {s.id} 步把整摊并过去，是说明里写的靠「{fixing.name(s.raw['secured_by'])}」固定" for s in over]
    there = [f"在第 {step.id} 步之前加一步 state，写明 {_names(sess.pkg, by)} 已经装好"] if by else []
    there += [f"在第 {over[-1].id} 步之后、第 {ins.id} 步之前加一步 state，写明挡住它的 {_names(sess.pkg, sorted(play['stopped_by']))} 已经装好"] if over else []
    return "未查：" + "；".join(words) + f"，牢不牢没查。确认装牢了，{'；'.join(there)}。没把握的，扶着它装，或者换别的件定位"


def _nothing(raw) -> bool:
    return False


def _named(rows: list[tuple[dict | str, bool]]) -> str:
    return "、".join(dict.fromkeys(fixing.name(raw) for raw, _ in rows))


def _weak(rows: list[tuple[dict | str, bool]]) -> str:
    """What gives way of all that a part is said to be held by."""
    weak = [(raw, along) for raw, along in rows if not fixing.stops(raw)]
    if not weak:
        return "它连着的件，说明里写的固定方式推得动"
    return "，".join(f"说明里写{'它那一摊' if along else ''}靠「{fixing.name(raw)}」留住" for raw, along in weak)


def _names(pkg: Package, names: list[str]) -> str:
    return "、".join(pkg.parts[n].label for n in names)


def _loose_evidence(pkg: Package, ctx: StepContext, pin: Dim, part: str, play: dict, worst: dict) -> Evidence:
    h, m = pkg.holes[worst["hole"]], ctx.matches[worst["hole"]]
    free, more = play["max_free_mm"], " 以上" if play["unbounded"] else ""
    found = [measured("free_play", f"{pkg.parts[part].label} 不扶时能横着跑", free, at_least=play["unbounded"])]
    if m.offset >= 0.001:
        found.append(measured(f"hole_offset.{h.id}", f"{h.label} 的孔本来就离销轴", m.offset, ref=f"holes.{h.id}"))
    spec = pkg.parts[ctx.step.part].spec
    found.append(dimension("pin_diameter", "销径", pin, f"standard_parts.{spec}.diameter"))
    return Evidence([], [h.id], found, [offset_limit(h, _hole_range(h, m)[0], pin, m.entry_chamfer, "free_play")],
                    [anchor(h.start, f"{h.label} 的孔：不扶能偏 {free:.2f} mm{more}，只容许 {mm(worst['allowed_mm'])} mm", part, "free_play")])
