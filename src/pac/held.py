"""Whether every part stays in once all is assembled: one item for every part that is put in, for every joined sub-assembly,
and for a pin that no hole grips. Where exactly it sits, and whether it can turn, is not asked.

"Pass" comes from three proofs only, worked out from what the main assembly stands on outwards, so that two loose parts
never keep each other:
- a screw that bites, or a pin that is tight whatever its real size, goes through a round hole of the part, and at both
  ends of the way the part could slide along it something meets the part all round. All round, so turning does not help;
- it grips the part itself;
- the part is shut in: the biggest ball found in it cannot get out between the walls, on any way at all.
"Fail" comes from a way out that was shown to be clear. That none was found is no proof: a ball rolls out of a bent slot
in which every straight way is blocked. Forces (glue, a snap, a magnet, friction, weight) are not checked.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import combinations, product
from typing import NamedTuple

import build123d as bd

from . import cavity, geom, motion
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, engine_limit, measured
from .holes import POSITION_TOL
from .package import Package, Step
from .rough import MODEL_SLACK
from .stackups import CLAMPS, GRIPS, PRESS

SEAT = 0.2              # mm: so wide a ring has to meet, all round
RING = 3.0              # mm: so far out from a hole such a ring is looked for
DEEP = 0.05             # mm: and it has to be so thick
STILL_ON = 1.0          # mm: slid as far as it goes, a part has to be so far on its pin (all of it when it is thinner)
TURNS = 0.5             # radians: a part that can turn further on its two screws is not said to be held by them
APART = 1.0             # mm: two screws so far apart keep a part from turning
STOP = 0.5              # mm³: what a pulled part runs into has to be in its way by so much
PULLS = (0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0, 34.0)       # mm: how far out it is first looked for something in the way
FACES = 12              # further ways to pull, out of the faces of the part
ADRIFT = 1.0            # mm: a part this far from all others hangs in the air
TITLE = "留不留得住"


@dataclass
class Link:
    a: str                          # the screw or pin
    b: str
    step: str                       # the action that makes it
    kind: str                       # state: they were one from the start; grip: the hole holds it; ring: stopped at both ends; said: only words, or friction
    how: str                        # for a person: what holds here, or would
    why: str = ""                   # why it was not shown; "" = it was
    unsure: bool = False            # not shown, but it may well hold: that it can be pulled out then says nothing
    seen: list[dict] = field(default_factory=list)          # what was measured
    limits: list[dict] = field(default_factory=list)
    along: float = 0.0              # mm: how far it can slide at most
    across: float = 0.0             # mm: and how far it can shift to a side
    radius: float = 0.0             # mm: of the ring that stops it all round, however it is shifted; 0: not all round


@dataclass
class Layer:
    """A hole of a part that a pin or screw goes through without being held by it, along the axis of that step."""
    step: Step
    part: str
    label: str
    widest: float                   # mm: the diameter it may have at most
    thin: float                     # mm: the radius the pin has at least
    off: float                      # mm: how far it is drawn off the axis
    z0: float
    z1: float
    across: float = 0.0             # mm: how far it can go sideways from where it is drawn


@dataclass
class Pull:
    """What came of pulling a part."""
    way: tuple | None = None            # the way out that was shown
    far: float = 0.0                    # mm: until it is past everything
    group: list[str] = field(default_factory=list)      # all that comes along
    ways: int = 0
    by: set[str] = field(default_factory=set)           # what is in the way and stays itself
    loose: set[str] = field(default_factory=set)        # in the way, but nothing shows that it stays
    why: str = ""                       # what could not be told
    ball: float = 0.0                   # mm: the thickest ball found in it
    exit: float | None = None           # mm: about how thick a ball gets out


class Motion(NamedTuple):
    """How far a rigid part can go at most: its point `at`, and how much more per mm away from that."""
    at: tuple[float, float, float]
    shift: float
    turn: float


def _goes(m: Motion, points: list[tuple]) -> float:
    return m.shift + m.turn * max(math.dist(m.at, p) for p in points) if points and m.turn else m.shift if points else math.inf


class Tie(NamedTuple):
    """How a part hangs on one screw or pin."""
    way: tuple[float, float, float]     # along the pin
    where: list[tuple]                  # corners of a box in which all of the part's hole is, around the pin
    side: float                         # mm: how far the hole can go sideways, against the base
    along: float                        # mm: and along the pin
    lean: float                         # radians: how far the part can lean over, against the base
    middle: tuple[float, float, float]  # a point on the pin


def steadied(ties: list[Tie], box: list[tuple], middle: tuple) -> Motion | None:
    """How far a part can move at most that hangs on some pins, two of them parallel: the least of what each such pair leaves.
    None: no pair keeps it. One pin leaves it free to turn; pins at an angle to each other are not worked out.

    Leaning moves the higher of two holes sideways, and turning about the pins makes up for that: a part with one hole high
    above the other turns about the line through both. A turn this large is no longer in proportion to the play, so a
    little is added; one that gets out of hand (`TURNS`) is no hold."""
    best = None
    for one, two in combinations(ties, 2):
        a, b = bd.Vector(*one.way), bd.Vector(*two.way)
        apart = bd.Vector(*two.middle) - bd.Vector(*one.middle)
        apart = (apart - a * apart.dot(a)).length
        if abs(a.dot(b)) < 1 - 1e-6 or apart < APART:
            continue
        high = max(abs((bd.Vector(*x) - bd.Vector(*y)).dot(a)) for x in one.where for y in two.where)
        lean = min(one.lean, two.lean)
        turn = (one.side + two.side + lean * high) / apart + lean
        if turn > TURNS:
            continue
        turn *= 1 + turn * turn
        shift = min(math.hypot(t.side, t.along) + turn * max(math.dist(middle, x) for x in t.where) for t in (one, two))
        got = Motion(middle, shift, turn)
        best = got if best is None or _goes(got, box) < _goes(best, box) else best
    return best


class Holding:
    """Who is held by whom in the finished assembly, from the items of the inserts that were checked."""

    def __init__(self, pkg: Package, items: list[Item], asked: list[str] | None = None):
        self.pkg = pkg
        self.there = pkg.installed_at_end()
        self.found = {i.id: i for i in items}
        self.checked = {i.step for i in items}
        self.links: list[Link] = []
        self._bodies: dict[str, geom.Body] = {}
        self._locals: dict[tuple[str, str], geom.Body] = {}
        self._mouths: dict[tuple, list[tuple[float, float]]] = {}
        self._stops: dict[tuple, tuple[float, float] | None] = {}
        self._hit: dict[tuple, bool] = {}
        self._past: dict[tuple, tuple[str | None, float]] = {}
        self._towards: dict[tuple, motion.Part] = {}
        self.item_of: dict[str, str] = {}       # {part: the item that answers for it}
        first: dict[str, Step] = {}
        for s in pkg.steps:
            for n in s.brings:
                first.setdefault(n, s)
        own: dict[str, list[str]] = {}          # what each sub-assembly was begun with
        for n, s in first.items():
            if s.action == "state":
                own.setdefault(s.where, []).append(n)
        self.base = set(own.get("main", []))
        self.begun = own
        for names in own.values():
            self.links += [Link(names[0], n, "", "state", "一开始就写着是连好的") for n in names[1:]]
        self.layers: list[Layer] = []
        for s in pkg.steps:
            if s.action == "insert":
                self._insert(s)
        self._slide()
        self.held = self._reached(self.base)
        self.shut: dict[str, tuple] = {}         # {part: thickest ball in it, how far that can go, or how thick a one gets out}
        self.pulls: dict[str, Pull] = {}
        self.adrift: dict[str, tuple[float, str]] = {}          # {part: how far from the nearest, which one}
        if self.base:
            self._rest(self.there if asked is None else asked)

    def body(self, name: str) -> geom.Body:
        if name not in self._bodies:
            self._bodies[name] = geom.body(self.pkg.parts[name].shape)
        return self._bodies[name]

    def local(self, step: Step, name: str) -> geom.Body:
        """A part in the frame of an insert: it is put in towards -Z."""
        if (step.id, name) not in self._locals:
            self._locals[step.id, name] = geom.body(geom.to_local(self._plane(step), self.pkg.parts[name].shape))
        return self._locals[step.id, name]

    @staticmethod
    def _plane(step: Step) -> bd.Plane:
        return geom.axis_plane(step.raw["axis"]["point"], step.raw["axis"]["dir"])

    def label(self, name: str) -> str:
        return self.pkg.parts[name].label or name

    def solid(self, name: str) -> bool:
        """Whether its model can be built on."""
        return self.pkg.parts[name].usable and self.pkg.parts[name].model == "exact"

    def _not_shown(self, step: Step, check: str) -> str:
        """Why a check of an insert is nothing to build on; "" when it passed."""
        if (item := self.found.get(f"{step.id}.{check}")) is None:
            return f"第 {step.id} 步这次没查" if step.id not in self.checked else f"第 {step.id} 步用到了还不会查的写法"
        return "" if item.status == PASS else f"{self.label(step.part)} 的配合或尺寸没过（见 {item.id}）" if item.status != UNCHECKED else f"{self.label(step.part)} 咬不咬得住没查清（见 {item.id}）"

    # held by screws and pins

    def _insert(self, step: Step) -> None:
        pkg, pin = self.pkg, step.part
        holes = [pkg.holes[h] for h in step.raw["through"]]
        screw = any(h.fit in CLAMPS for h in holes)
        no = self._not_shown(step, "fits") or self._not_shown(step, "pin")
        layers = {} if no else {L["hole"]: L for L in self.found[f"{step.id}.fits"].details["layers"]}
        bites = list(dict.fromkeys(h.part for h in holes if h.fit in GRIPS))
        for h in (h for h in holes if h.fit in GRIPS):
            why, seen, limits = no, [], []
            if not no and not (screw and h.fit in CLAMPS):
                most = layers[h.id]["clearance_mm"][1]          # the widest hole on the thinnest pin
                seen = [measured(f"clearance.{h.id}", f"{h.label} 最松时的直径间隙", most, ref=f"holes.{h.id}")]
                limits = [computed_limit(f"grips.{h.id}", "最松时也要是过盈", "<", 0.0, "有间隙就会滑出来", of=f"clearance.{h.id}")]
                why = "" if most < 0 else f"{self.label(pin)} 在 {h.label} 里按尺寸最松时没有过盈，会不会滑出来说不准"
            elif not no:
                seen = [measured(f"depth.{h.id}", f"拧进 {h.label}", layers[h.id]["length_mm"], ref=f"holes.{h.id}")]
                limits = [engine_limit("context.ENGAGE_MIN", ">=", f"depth.{h.id}")]
            self.links.append(Link(pin, h.part, step.id, "grip", f"{self.label(pin)} {'拧在' if h.fit in CLAMPS else '压在'} {self.label(h.part)} 里", why, bool(why), seen, limits))
        for h in (h for h in holes if h.fit not in GRIPS and h.part not in bites):
            why = no or (f"{h.label} 的直径是估的" if h.diameter.source == "estimated" else "") or self._vague(pin, h.part)
            if why:
                self.links.append(Link(pin, h.part, step.id, "ring", f"{self.label(h.part)} 套在 {self.label(pin)} 上", why, True))
            else:
                L = layers[h.id]
                widest = max(h.diameter.hi, h.diameter.value, L["diameter_max"])
                self.layers.append(Layer(step, h.part, h.label, widest, (L["diameter_max"] - L["clearance_mm"][1]) / 2, L["offset_mm"], *L["z"]))
        for n in step.raw.get("with") or []:
            if why := no or self._vague(pin, n):
                self.links.append(Link(pin, n, step.id, "ring", f"{self.label(n)} 套在 {self.label(pin)} 上", why, True))
                continue
            for b in geom.bores(geom.to_local(self._plane(step), pkg.parts[n].shape)):
                if b.parallel and b.offset < b.diameter / 2:
                    self.layers.append(Layer(step, n, self.label(n), b.diameter + 2 * b.offset, min(((L["diameter_max"] - L["clearance_mm"][1]) / 2 for L in layers.values()), default=0.0),
                                             b.offset, b.z0, b.z1))
        if screw and not no and self.solid(pin):
            named = {h.part for h in holes} | set(step.raw.get("with") or [])
            for n in self._pressed_by(step) - named:       # a long slot, a clamp
                self.links.append(Link(pin, n, step.id, "said", "", f"{self.label(n)} 只被 {self.label(pin)} 压着，说明里没写它穿过去；螺丝压着才不滑，这个力没查", True))

    def _vague(self, *names: str) -> str:
        if bad := _bad_parts(self.pkg, names):
            return "；".join(bad)
        rough = [self.label(n) for n in names if not self.solid(n)]
        return f"{'、'.join(rough)} 的模型不准，挡不挡得住要对实物" if rough else ""

    def _pressed_by(self, step: Step) -> set[str]:
        """What a screw pushes on, and what that pushes on, down to what the screw bites into and what all stands on."""
        way = bd.Vector(*step.raw["axis"]["dir"]).normalized()
        bites = {self.pkg.holes[h].part for h in step.raw["through"] if self.pkg.holes[h].fit in GRIPS}
        out, line = set(), [step.part]
        while line:
            n = line.pop()
            for m in self.there:
                if m not in out and m != step.part and self.pkg.parts[m].usable and self._presses(n, m, way):
                    out.add(m)
                    line += [m] if m not in bites and m not in self.base else []
        return out - bites

    def _presses(self, a: str, b: str, way: bd.Vector) -> bool:
        """Whether `a` meets `b` when it is pushed on a little; not when they are in each other as drawn."""
        at = self.body(a).shifted(*(way * PRESS))
        return at.near(self.body(b)) and bool(geom.common_pieces(at, self.body(b))) and not geom.common_pieces(self.body(a), self.body(b))

    def _full(self, body: geom.Body, r: float, z0: float, z1: float, wide: float = SEAT, at: tuple[float, float] = (0.0, 0.0)) -> bool:
        """Whether a ring from `r` on (from the middle on, when that is 0 or less), so wide, is all in the body between two heights."""
        ring = geom.cylinder_z(r + wide, z0, z1)
        ring = bd.Pos(*at) * (ring - geom.cylinder_z(r, z0 - 1, z1 + 1) if r > 0 else ring)
        # solid by solid: where two solids of a part overlap, half a ring would count twice
        return any(sum(abs(s.volume) for s in geom.common_pieces(geom.Body([one], one[1]), ring, keep_small=True)) >= (1 - 1e-4) * ring.volume for one in body.solids)

    def _mouth(self, at: Layer, up: bool) -> list[float]:
        """The rings (inner radius) that the part has all round, right at one end of the hole."""
        key = (at.step.id, at.part, at.z0, at.z1, up)
        if key not in self._mouths:
            me, z = self.local(at.step, at.part), at.z1 - DEEP if up else at.z0
            r = [at.widest / 2 + 0.01 + k * SEAT for k in range(int(RING / SEAT))]
            self._mouths[key] = [x for x in r if self._full(me, x, z, z + DEEP)]
        return self._mouths[key]

    def _stop(self, at: Layer, name: str, up: bool) -> tuple[float, float] | None:
        """(how far the part slides along the pin until this one meets it all round, the radius there)"""
        key = (at.step.id, at.part, at.z0, at.z1, up, name)
        if key not in self._stops:
            it, best = self.local(at.step, name), None
            top, low = it.box[1][2], it.box[0][2]
            start, end = (at.z1 - PRESS, top) if up else (low, at.z0 + PRESS)
            if end - start > DEEP:
                for r in self._mouth(at, up):
                    if best is not None and best[0] <= PRESS:
                        break
                    tube = geom.cylinder_z(r + SEAT, start, end) - geom.cylinder_z(r, start - 1, end + 1)
                    ends = sorted({round(b.min.Z if up else -b.max.Z, 4) for p in geom.common_pieces(it, tube) for b in [p.bounding_box()]})
                    for e in ends[:4]:
                        z = e if up else -e
                        if self._full(it, r, *((z + 1e-4, z + DEEP) if up else (z - DEEP, z - 1e-4))):
                            far = max(0.0, z - at.z1 if up else at.z0 - z)
                            if best is None or far < best[0]:
                                best = (far, r)
                            break
            self._stops[key] = best
        return self._stops[key]

    def _sideways(self, at: Layer, up: float, down: float) -> float:
        """How far a hole can go sideways from where it is drawn, wherever it is slid to. What counts is the shank where the
        hole always is, or, when it slides further than it is long, all it can come to: a neck there lets it go further."""
        shape = geom.to_local(self._plane(at.step), self.pkg.parts[at.step.part].shape)
        rod, (low, high) = self.local(at.step, at.step.part), (at.z0 + up, at.z1 - down)
        if high - low < DEEP:
            low, high = at.z0 - down, at.z1 + up
        low, high = max(low, rod.box[0][2]), min(high, rod.box[1][2])
        shank = max((b for b in geom.shafts(shape) if b.parallel and b.offset <= POSITION_TOL), key=lambda b: min(b.z1, high) - max(b.z0, low), default=None)
        r, off = (min(at.thin, shank.diameter / 2), shank.offset) if shank else (0.0, 0.0)
        if r <= 0 or high - low < 1e-3 or not self._full(rod, 0.0, low, high, r - 1e-3, (shank.x, shank.y)):
            r = 0.0
        return max(at.widest / 2 - r, 0.0) + at.off + off

    def _lever(self, at: Layer, name: str, up: bool, far: float, aside: float) -> float:
        """The radius at which the part meets its stop all round even when they are so far beside each other: there its lean
        is held. 0: only in places, then it may lean much further."""
        me, it = self.local(at.step, at.part), self.local(at.step, name)
        here, there = (at.z1 - DEEP, at.z1 + far + 1e-4) if up else (at.z0, at.z0 - far - DEEP)
        for r in self._mouth(at, up):
            if not self._full(it, r, there, there + DEEP - 1e-4):
                continue
            wide = SEAT + 2 * aside
            if aside < SEAT / 2 or self._full(it, r - aside, there, there + DEEP - 1e-4, wide) or self._full(me, r - aside, here, here + DEEP, wide):
                return r
        return 0.0

    def _slide(self) -> None:
        """Find what goes no further along its pin than it may, over and over: a washer that is stopped stops the next one."""
        done: dict[tuple[str, str], Link] = {}
        while True:
            firm, more = self.firm(), False
            for at in self.layers:
                pin, key = at.step.part, (at.step.id, at.part)
                if key in done:
                    continue
                # {what may stop it: how far that can move itself, along the pin and to a side}
                stops = {pin: (0.0, 0.0)} | {k.b: (0.0, 0.0) for k in self.links if k.step == at.step.id and k.kind == "grip" and not k.why}
                for (s, n), k in done.items():
                    if s == at.step.id and k.radius:            # it leans too: its rim goes further than its middle
                        box, lean = self.local(at.step, n).box, k.along / k.radius
                        stops[n] = k.along + lean * max(math.hypot(x, y) for x in (box[0][0], box[1][0]) for y in (box[0][1], box[1][1])), k.across + lean * (box[1][2] - box[0][2])
                if pin in firm:
                    # both can move against the base: this one, and the pin with what it sits in
                    stops |= {n: (p + firm[pin], p + firm[pin]) for n, p in firm.items() if n not in stops}
                got, most = [], [a for a in self.layers if a.step is at.step and a.part == at.part]
                for up in (True, False):
                    # two rings of radius r still cross each other when one is shifted by less than 2 r; half of that is allowed
                    sides = [(s[0] + move, s[1], n, s[0], a.across + aside, a) for a in most
                             for n, (move, aside) in stops.items() if n != at.part and self.solid(n) and (s := self._stop(a, n, up)) and a.across + aside < s[1]]
                    got.append(min(sides, key=lambda x: x[:3], default=None))
                if None in got:
                    continue
                (u, _, nu, *above), (d, _, nd, *below) = got
                if any(self._sideways(a, u, d) > a.across + 1e-9 for a in most):
                    for a in most:
                        a.across = max(a.across, self._sideways(a, u, d))
                    more = True         # look again: with so much play a stop may not do
                    continue
                arm = min(self._lever(x[2], n, up, x[0], x[1]) for x, n, up in ((above, nu, True), (below, nd, False)))
                rod = self.local(at.step, pin).box
                on = min(min(at.z1 + m, rod[1][2]) - max(at.z0 + m, rod[0][2]) for m in (u, -d))
                need = min(STILL_ON, at.z1 - at.z0)
                if on < need - 1e-6:
                    continue
                how = f"{self.label(at.part)} 套在 {self.label(pin)} 上，一头被 {self.label(nu)}{'的头' if nu == pin else ''}、另一头被 {self.label(nd)} 整圈挡住"
                seen = [measured("along", f"{self.label(at.part)} 沿 {self.label(pin)} 最多能滑", u + d), measured("still_on", "滑到头还套着", on)]
                done[key] = Link(pin, at.part, at.step.id, "ring", how, "", False, seen, [engine_limit("held.STILL_ON", ">=", "still_on") if need == STILL_ON else
                                 computed_limit("still_on", "滑到头还套着", ">=", need, "整个孔都还在销上", of="still_on")], u + d, at.across, arm)
                self.links.append(done[key])
                more = True
            if not more:
                break
        for at in self.layers:
            if (key := (at.step.id, at.part)) in done:
                continue
            pin, screw = at.step.part, any(self.pkg.holes[h].fit in CLAMPS for h in at.step.raw["through"])
            clamped = screw and at.part in self._pressed_by(at.step)
            rough = [self.label(n) for n in dict.fromkeys(self.pkg.holes[h].part for h in at.step.raw["through"]) if n != at.part and not self.solid(n)]
            why = (f"{self.label(at.part)} 套在 {self.label(pin)} 上，挡着它的 {'、'.join(rough)} 模型不准，要对实物" if rough else
                   f"{self.label(at.part)} 套在 {self.label(pin)} 上，两头没有都被整圈挡住（孔不是整圈封口、{'头' if screw else '挡着的面'}不比孔大，或者挡着它的件自己没固定）" + ("；螺丝压着才不滑，这个力没查" if clamped else ""))
            done[key] = Link(pin, at.part, at.step.id, "ring", f"{self.label(at.part)} 套在 {self.label(pin)} 上", why, clamped or bool(rough))
            self.links.append(done[key])

    def firm(self) -> dict[str, float]:
        """{part: how far any point of it can move at most}, of those that cannot even turn: the base, what is driven or
        pressed into it, and what two parallel screws or pins that are so themselves go through. (A screw that is loose in the
        base and bites into the part may tilt; how far the part then goes is not worked out.)"""
        sure, steps = [k for k in self.links if not k.why and k.kind in ("grip", "ring")], {s.id: s for s in self.pkg.steps}

        def corners(*names: str) -> list[tuple]:
            """Of what the boxes of these have in common."""
            if not all(self.pkg.parts[n].usable for n in names):
                return []
            low, high = zip(*(self.body(n).box for n in names))
            return list(product(*zip(map(max, *low, low[0]), map(min, *high, high[0]))))

        firm, more = dict.fromkeys(self.base, Motion((0.0, 0.0, 0.0), 0.0, 0.0)), True
        while more:
            more = False
            for k in sure:
                if k.kind == "grip" and k.b in firm and k.a not in firm:
                    firm[k.a], more = firm[k.b], True           # as one with it: a long pin swings further than what it sits in
            for n in dict.fromkeys(k.b for k in sure if k.b not in firm):
                if not (box := corners(n)):
                    continue
                middle = tuple((x + y) / 2 for x, y in zip(box[0], box[-1]))
                ties = []
                for k in (k for k in sure if k.b == n and k.a in firm and k.radius):         # the part is on the pin somewhere in here
                    if both := corners(n, k.a):
                        pin, at = _goes(firm[k.a], both), self._plane(steps[k.step])
                        ties.append(Tie(tuple(at.z_dir), both, pin + k.across, pin + k.along, k.along / k.radius + firm[k.a].turn, tuple(at.origin)))
                best = steadied(ties, box, middle)
                if best is not None:
                    firm[n], more = best, True
        return {n: _goes(m, corners(n)) for n, m in firm.items()}

    def _reached(self, start: set[str]) -> set[str]:
        sure: dict[str, set[str]] = {}
        for k in self.links:
            if not k.why:
                sure.setdefault(k.a, set()).add(k.b)
                sure.setdefault(k.b, set()).add(k.a)
        out, line = set(start), deque(start)
        while line:
            for m in sure.get(line.popleft(), ()):
                if m not in out:
                    out.add(m)
                    line.append(m)
        return out

    # shut in, or free to go

    def _rest(self, asked: list[str]) -> None:
        """What no screw or pin ties to the base: is it shut in, and if not, does it come out?"""
        lots: dict[str, frozenset[str]] = {}

        def lot_of(n: str) -> frozenset[str]:
            if n not in lots:
                lot = frozenset(self._reached({n}))
                lots.update(dict.fromkeys(lot, lot))
            return lots[n]
        firm = {n: p for n, p in self.firm().items() if self.solid(n)}
        need, ways = list(dict.fromkeys(lot_of(n) for n in asked if n not in self.held)), {}
        for lot in need:
            ways[lot] = self._ways(lot)
            if all(self._meets(lot, [n for n in firm if n not in lot], w) for w in ways[lot]):
                self._shut_in(lot, firm)
        bad = _bad_parts(self.pkg, self.there)
        for lot in need:
            if lot <= self.held:
                continue
            if bad:
                got = Pull(why="；".join(bad))
            else:
                if (room := self.gap(lot)) and ADRIFT < room[0] < math.inf:
                    self.adrift |= dict.fromkeys(lot, room)
                got = self._pull(lot, ways[lot], lot_of)
                got.ball, got.exit = self.shut.get(min(lot), (0.0, None))
            self.pulls |= dict.fromkeys(lot, got)

    def _shut_in(self, lot: frozenset[str], firm: dict[str, float]) -> None:
        balls = [(geom.depth_inside(self.pkg.parts[n].shape, at), tuple(at)) for n in lot if self.solid(n) for s in self.pkg.parts[n].shape.solids()
                 for at in (geom.inside_point(s), s.center(bd.CenterOf.MASS))]
        radius, at = max(balls, default=(0.0, None))
        names = [n for n in firm if n not in lot and self.body(n).near(self._wider(lot, cavity.MARGIN))]
        loose = max((firm[n] for n in names), default=0.0)          # so far a wall may give way
        if at is None or radius - loose <= 0 or any(geom.common_pieces(self.body(m), self.body(n)) for n in names for m in lot):
            return
        walls = cavity.Walls([self.pkg.parts[n].shape for n in names], (at, at))
        if far := cavity.stays(walls, at, radius - loose):
            self.held |= lot
            self.shut |= dict.fromkeys(lot, (2 * radius, far))
        else:
            self.shut |= dict.fromkeys(lot, (2 * radius, cavity.way_out(walls, at, radius)))

    def _wider(self, lot, by: float) -> geom.Body:
        boxes = [self.body(n).box for n in lot]
        return geom.Body([], (tuple(min(b[0][i] for b in boxes) - by for i in range(3)), tuple(max(b[1][i] for b in boxes) + by for i in range(3))))

    def _ways(self, lot: frozenset[str]) -> list[tuple[float, float, float]]:
        """Back the way it came, along its own faces, and all round."""
        out: list[bd.Vector] = []

        def add(v: bd.Vector) -> bool:
            v = v.normalized()
            if any(v.dot(o) > 1 - 1e-6 for o in out):
                return False
            out.append(v)
            return True
        for s in self.pkg.steps:
            if set(s.brings) & lot or s.action == "join" and set(self.begun.get(s.raw["sub"], [])) & lot:
                if way := (s.raw.get("path") or s.raw.get("axis") or {}).get("dir"):
                    add(-bd.Vector(*way))
        more = 0
        faces = [f for n in sorted(lot) if self.pkg.parts[n].usable for f in self.pkg.parts[n].shape.faces()]
        for f in sorted(faces, key=lambda f: -f.area):
            if more >= FACES:
                break
            if f.geom_type == bd.GeomType.PLANE:
                axis = f.normal_at()
            elif f.geom_type == bd.GeomType.CYLINDER:
                axis = f.axis_of_rotation.direction
            else:
                continue
            more += add(axis) + add(-axis)
        for v in product((0, 1, -1), repeat=3):
            if any(v):
                add(bd.Vector(*v))
        return [(v.X, v.Y, v.Z) for v in out]

    def _pull(self, lot: frozenset[str], ways: list[tuple[float, float, float]], lot_of) -> Pull:
        """Look for a way out: alone first, then together with what is in the way and not held either."""
        got, seen = Pull(ways=len(ways)), set()
        # with others along it only matters when nothing else may hold it
        for along in (False,) if self.force(lot) or self.unsure(lot) else (False, True):
            for way in ways:
                group = lot
                while True:
                    if (group, way) in seen and along:
                        break
                    rest = [n for n in self.there if n not in group]
                    by = self._meets(group, [n for n in rest if n in self.held], way) or self._meets(group, [n for n in rest if n not in self.held], way)
                    far = 0.0
                    if by is None and not rest:
                        break
                    if by is None:
                        by, far = self._way_out(group, rest, way)
                    if by is None:
                        got.way, got.far, got.group = way, far, sorted(group)
                        return got
                    if by not in self.pkg.parts:
                        got.why = got.why or by
                        break
                    if not along:
                        (got.by if by in self.held else got.loose).add(by)
                    if not along or by in self.held:
                        break
                    seen.add((group, way))
                    group = group | lot_of(by)
        return got

    def _meets(self, lot, among: list[str], way) -> str | None:
        """What it is seen to run into. Only looked at here and there: that it meets nothing shows nothing."""
        return next((n for m in sorted(lot) for n in among if self._hits(m, n, way)), None)

    def _hits(self, m: str, n: str, way) -> bool:
        if (m, n, way) not in self._hit:
            me, it = self.body(m), self.body(n)
            self._hit[m, n, way] = any((at := me.shifted(*(t * x for x in way))).near(it) and sum(abs(s.volume) for s in geom.common_pieces(at, it)) >= STOP
                                       for t in PULLS)
        return self._hit[m, n, way]

    def _way_out(self, lot, others: list[str], way) -> tuple[str | None, float]:
        """(None, how far) when it was shown to go all this way and past everything; else what is in the way, or what could not be told."""
        far = 0.0
        for m in sorted(lot):       # the same words every time
            for n in others:
                no, d = self._passes(m, n, way)
                if no:
                    return no, 0.0
                far = max(far, d)
        return None, far

    def _passes(self, m: str, n: str, way) -> tuple[str | None, float]:
        """The same for one part and one other."""
        if (m, n, way) not in self._past:
            me, it = self._turned(m, way), self._turned(n, way)
            end = max(it.body.box[1][2] - me.body.box[0][2] + 1.0, 0.0)
            rough = "schematic" in (self.pkg.parts[m].model, self.pkg.parts[n].model)
            found = motion.travel(me, it, n, 0.0, end, MODEL_SLACK if rough else 0.0)
            no = None
            if found.status != PASS and rough:
                no = f"{self.label(n if self.pkg.parts[n].model == 'schematic' else m)} 只有示意模型，拉不拉得出来要对实物"
            elif found.status == FAIL:
                sure = sum(abs(s.volume) for s in found.pieces or []) >= STOP or self._deeper(me, it, found.at, end)
                no = n if sure else f"{self.label(n)} 只擦到一点，拉不拉得出来说不准"
            elif found.status == UNCHECKED:
                no = f"和 {self.label(n)} 挨得太近，拉不拉得出来算不准"
            self._past[m, n, way] = no, end
        return self._past[m, n, way]

    def _turned(self, name: str, way) -> motion.Part:
        if (name, way) not in self._towards:
            self._towards[name, way] = motion.Part(geom.to_local(bd.Plane(origin=(0, 0, 0), z_dir=way), self.pkg.parts[name].shape))
        return self._towards[name, way]

    @staticmethod
    def _deeper(me: motion.Part, it: motion.Part, at: float, end: float) -> bool:
        """Whether what is met is more than a graze a little further on."""
        return any(sum(abs(s.volume) for s in geom.common_pieces(it.body, me.body.shifted(0, 0, min(end, at + t)))) >= STOP for t in PULLS[:4])

    # what the report says

    def way(self, name: str) -> list[Link]:
        """The links from the base to a part: over as few as can be that were not shown, and rather over a screw than over what one only rests on."""
        near: dict[str, list[tuple[str, Link]]] = {}
        for k in self.links:
            near.setdefault(k.a, []).append((k.b, k))
            near.setdefault(k.b, []).append((k.a, k))
        cost, came = dict.fromkeys(self.base, 0.0), {}
        line = [(0.0, n) for n in sorted(self.base)]
        while line:
            c, n = heappop(line)
            for m, k in near.get(n, ()) if c <= cost[n] else ():
                d = c + (0.0 if not k.why else 1.0 if k.how else 1.5)
                if d < cost.get(m, math.inf):
                    cost[m], came[m] = d, (n, k)
                    heappush(line, (d, m))
        out = []
        while name in came:
            name, k = came[name]
            out.append(k)
        return out[::-1]

    def force(self, group) -> str | None:
        """The words that say what holds one of these."""
        return next((s.raw["secured_by"] for s in self.pkg.steps if s.raw.get("secured_by") and (group & set(s.brings) or s.action == "join" and group & set(subjects(self.pkg, s)))), None)

    def unsure(self, group) -> list[Link]:
        """What may well hold these to others, though it was not shown."""
        return [k for k in self.links if k.unsure and len({k.a, k.b} & group) == 1]

    def own(self, name: str, step: Step) -> Link | None:
        """What was meant to hold a part to something that was there before it, and was not shown to. What is held by the part does not count."""
        lot, along = self._reached({name}), {name, *self.pkg.carried(step)}
        before = set(self.pkg.installed_before(step.id)) - lot - along
        through = {s.id: {self.pkg.holes[h].part for h in s.raw["through"]} for s in self.pkg.steps if s.action == "insert"}
        return next((k for k in sorted(self.links, key=lambda k: not k.how) if k.why and {k.a, k.b} & lot and ({k.a, k.b} | through.get(k.step, set())) & before), None)

    def gap(self, lot) -> tuple[float, str] | None:
        """(how far these are from the nearest of the others, which one); None when a part cannot be used."""
        if any(not self.pkg.parts[n].usable for n in self.there):
            return None
        best = (math.inf, "")
        for n in lot:
            for m in self.there:
                if m in lot:
                    continue
                p, q = self.body(n).box, self.body(m).box
                if math.hypot(*(max(p[0][i] - q[1][i], q[0][i] - p[1][i], 0.0) for i in range(3))) < best[0]:
                    d = geom.nearest(self.pkg.parts[n].shape, self.pkg.parts[m].shape)[0]
                    slack = MODEL_SLACK if any(self.pkg.parts[x].model != "exact" for x in (n, m)) else 0.0
                    best = min(best, (d - slack, m))
        return best


def subjects(pkg: Package, step: Step) -> list[str]:
    """The part an action has to answer for: what it puts in, what a joined sub-assembly was begun with, and a pin that no hole grips."""
    if step.action == "join":
        return [n for s in pkg.steps if s.action == "state" and s.where == step.raw["sub"] for n in s.installed][:1]
    return [step.part] if step.action == "place" or not any(pkg.holes[h].fit in GRIPS for h in step.raw["through"]) else []


def check_held(pkg: Package, items: list[Item], steps: list[Step]) -> dict[str, Item]:
    """{action: its item}, for the actions that were checked."""
    todo = [s for s in steps if s.action in ("place", "join", "insert") and subjects(pkg, s)]
    deps = [*pkg.installed_at_end(), "limits", *(f"steps.{s.id}" for s in pkg.steps if s.action in ("state", "place", "join", "insert")),
            *(f"holes.{h}" for h in pkg.holes)]
    if not todo:
        return {}
    try:
        hold = Holding(pkg, items, [n for s in todo for n in subjects(pkg, s)])
    except Exception as exc:  # noqa: BLE001 - a geometry-kernel error must not lose the report
        return {s.id: unchecked(f"{s.id}.held", s.id, TITLE, f"几何运算出错（{type(exc).__name__}：{exc}）", deps) for s in todo}
    hold.item_of = {n: f"{s.id}.held" for s in todo for n in subjects(pkg, s)}
    said: dict[tuple, str] = {}
    return {s.id: guarded(f"{s.id}.held", s.id, TITLE, deps, lambda: _item(hold, s, subjects(pkg, s)[0], deps, said)) for s in todo}


def _toward(way) -> str:
    x = [round(v, 3) + 0.0 for v in way]
    named = {(1, 0, 0): "+X", (-1, 0, 0): "-X", (0, 1, 0): "+Y", (0, -1, 0): "-Y", (0, 0, 1): "+Z", (0, 0, -1): "-Z"}
    return named.get(tuple(x), f"({', '.join(f'{v:g}' for v in x)}) 方向")


def _item(hold: Holding, step: Step, name: str, deps: list[str], said: dict[tuple, str]) -> Item:
    pkg, iid, way, pull = hold.pkg, f"{step.id}.held", hold.way(name), hold.pulls.get(name)
    me = hold.label(name) if step.action != "join" else f"{step.raw['sub']} 这一摊（{hold.label(name)}）"
    details = {"links": [{"by": k.step, "parts": [k.a, k.b], "how": k.how or k.why, "shown": not k.why, "measurements": k.seen, "limits": k.limits} for k in way]}

    if name in hold.held:
        if name in hold.shut:
            ball, far = hold.shut[name]
            text = f"{me} 被围死：它里面放得下 Ø{ball:.2f} 的球，这么大的球怎么拐弯都出不去；X、Y、Z 每边最多能动 {far[0]:.1f}、{far[1]:.1f}、{far[2]:.1f} mm"
            return Item(iid, step.id, TITLE, PASS, text, details | {"shut_in": {"ball_mm": round(ball, 3), "play_mm": [round(x, 2) for x in far]}}, deps)
        rings = [k for k in hold.links if not k.why and k.kind == "ring" and name in (k.a, k.b)]
        parts = ["；".join(dict.fromkeys(k.how for k in rings or way[-1:] if k.how)) or f"{me} 和底座连着"]
        if rings:
            parts += [f"沿轴最多动 {min(k.along for k in rings):.2f} mm，横向每边最多 {min(k.across for k in rings):.2f} mm"]
        if len({k.step for k in hold.links if not k.why and k.kind != "state" and name in (k.a, k.b)}) == 1 and step.action != "insert":
            parts += ["只有一颗，能绕它转"]
        if any(k.kind != "state" and any(pkg.holes[h].fit in CLAMPS for s in pkg.steps if s.id == k.step for h in s.raw["through"]) for k in way):
            parts += ["螺丝以后会不会松没查"]
        return Item(iid, step.id, TITLE, PASS, "；".join(parts), details, deps)

    if pull:
        details["pulled"] = {"ways": pull.ways, "way_out": [round(x, 4) + 0.0 for x in pull.way] if pull.way else None, "with": [n for n in pull.group if n != name],
                             "stopped_by": sorted(pull.by), "stopped_by_loose": sorted(pull.loose)}
    if pull and pull.exit and pull.exit - pull.ball > cavity.blur(pull.ball / 2):
        details["ball_mm"], details["way_out_mm"] = round(pull.ball, 2), round(pull.exit, 1)

    def left(why: str, first: str | None = None) -> Item:
        return Item(iid, step.id, TITLE, UNCHECKED, f"未查：{why}", details | {"reason": why} | ({"waits_on": first} if first and first != iid else {}), deps)
    group = set(pull.group if pull and pull.way else hold._reached({name}))
    force = hold.force(group)
    out = f"，不算这个力，往 {_toward(pull.way)} 拿得出来" if pull and pull.way else ""
    if force:
        return left(f"{me} 说明里写靠「{force}」留住，引擎不查这种力{out}。装的时候拽一拽、倒过来看掉不掉")
    if pull and pull.way and not hold.unsure(group):
        others = [hold.label(n) for n in pull.group if n != name]
        at = geom.inside_point(pkg.parts[name].shape.solids()[0])
        spot = anchor(at, f"往 {_toward(pull.way)} 出来", name, to=at + bd.Vector(*pull.way) * pull.far)
        if (room := hold.adrift.get(name)) and not others:
            return failed(iid, step.id, TITLE, "adrift", f"{me} 悬在空中：离最近的件（{hold.label(room[1])}）还有 {room[0]:.2f} mm，也没有螺丝或销连着它",
                          details | {"gap_mm": round(room[0], 3), "nearest": room[1]}, deps,
                          [advice("say_secured", "核对它画的位置；确实有东西托着的，把那个件也写进来", reprint=False)],
                          evidence=lambda: Evidence([name], [], [measured("gap", "离最近的件", room[0])], [engine_limit("held.ADRIFT", "<=", "gap")], [spot]))
        old = "先把说明的 schema 换成 pac.assembly/2，再" if step.action == "insert" and pkg.data["schema"] == "pac.assembly/1" else ""
        text = f"{me} 留不住：" + (f"和 {'、'.join(others[:4])}{' 等' if len(others) > 4 else ''} 一起，都没有连到底座，整组" if others else "没有螺丝或销留住它，") + f"往 {_toward(pull.way)} 直着就出来了，一路不碰"
        return failed(iid, step.id, TITLE, "falls_out", text, details, deps,
                      [advice("say_secured", f"本来就靠卡扣、胶、磁铁或自重留住的，{old}在这一步写 secured_by，由人确认", reprint=False), advice("add_retainer", "加螺丝、紧配的销，或者一个后装的挡件")],
                      evidence=lambda: Evidence(sorted(group), [], [measured("way_out", "直着走这么远就完全出来了", pull.far)],
                                                [computed_limit("no_way_out", "出得来的路", "<=", 0.0, "有一条能走通的路就是留不住", of="way_out")], [spot]))
    root = next((k for k in reversed(way) if k.why), None) or hold.own(name, step)
    if root is not None:
        first = said.setdefault((root.step, root.a, root.b), iid)
        return left(f"{root.why}。查清了就能判；先在装的时候拽一拽 {me}" if first == iid else f"和 {first} 是同一处没查清", first)
    if not hold.base:
        return left("说明里没写整套装在什么上面（main 里没有 state）")
    if pull is None or pull.why:
        return left(pull.why if pull else f"{me} 留不留得住没查清")
    if pull.loose:
        names = sorted(pull.loose)
        first = said.setdefault(("loose", *names), next((i for n in names if (i := hold.item_of.get(n)) and i != iid), iid))
        return left(f"{me} 只被没证明固定的 {'、'.join(hold.label(n) for n in names[:3])}{' 等' if len(names) > 3 else ''} 挡着", first)
    walls = "、".join(hold.label(n) for n in sorted(pull.by)[:3]) + (" 等" if len(pull.by) > 3 else "")
    gap = (f"出口大约 {pull.exit:.1f} mm，件里放得下 Ø{pull.ball:.1f} 的球，没围死，拐着弯可能出来" if pull.exit and pull.exit - pull.ball > cavity.blur(pull.ball / 2) else
           f"出口和件里放得下的球（Ø{pull.ball:.1f}）差不多大，出不出得去算不准" if pull.exit else "拐着弯、转着会不会出来没证明")
    return left(f"{me} 没证明留得住：原路和别的方向共 {pull.ways} 个，直着拉都被 {walls} 挡住；但{gap}。装的时候倒过来试一下。要变通过：把出口收小，或加一个后装的挡件")
