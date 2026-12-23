"""Whether every part stays in once all is assembled: one item for every part that is put in, for every joined sub-assembly,
and for a pin that no hole grips. Where exactly it sits, and whether it can turn, is not asked.

"Pass" comes from three proofs only, worked out from what the main assembly stands on outwards, so that two loose parts
never keep each other:
- a screw that bites it, or a pin that is tight in it whatever its real size, and that is held in turn;
- a ring of it goes round a bar with a wider disc at both ends, all of that in the pin and in what it bites (`dumbbell`): it does
  not come off, but how far it can move is not known, so it is no wall for others;
- the part is shut in: the biggest ball found in it cannot get out between the walls, on any way at all. A wall is only what is
  one with the base. A part that hangs on screws may turn a little, and how far that goes is not worked out: it is no wall.
That a part on a screw or pin is stopped at both ends is no proof: a pin may end inside the part, and what grips it may
stand inside the part too, so that the part goes round the end. Where no bar with two discs is found, a person has to look.
"Fail" comes from a way out that was shown to be clear. That none was found is no proof: a ball rolls out of a bent slot
in which every straight way is blocked. Forces (glue, a snap, a magnet, friction, weight) are not checked.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import product

import build123d as bd

from . import cavity, dumbbell, fixing, geom, motion
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, engine_limit, measured
from .package import Package, Step
from .rough import MODEL_SLACK
from .stackups import CLAMPS, GRIPS, PRESS
from .text import toward

ONE = 0.01              # mm: two solids of a printed part no further apart than this are printed as one
STOP = 0.5              # mm³: what a pulled part runs into has to be in its way by so much
PULLS = (0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0, 34.0)       # mm: how far out it is first looked for something in the way
WAY_DIGITS = 7          # two ways that agree to so many digits are looked at once
FACES = 12              # further ways to pull, out of the faces of the part
WORK = 300              # looks at one pair on one way out; there are many ways, and one that is not shown in this is left open
ADRIFT = 1.0            # mm: a part this far from all others hangs in the air
TITLE = "留不留得住"
LOOK = "能不能掉出来还没法证明，请人看一眼"        # for what hangs on a screw or pin
HARD = f"按硬的件算，掰得开、压得扁的不算；圈和盘至少厚 {dumbbell.THICK:g} mm 才当硬的，这个数是估的"


@dataclass
class Link:
    a: str                          # the screw or pin
    b: str
    step: str                       # the action that makes it
    kind: str                       # state: they were one from the start; grip: the hole holds it; ring: hangs on it, shown by `dumbbell`; said: only words, or friction
    how: str                        # for a person: what holds here, or would
    why: str = ""                   # why it was not shown; "" = it was
    unsure: bool = False            # not shown, but it may well hold: that it can be pulled out then says nothing
    seen: list[dict] = field(default_factory=list)          # what was measured
    limits: list[dict] = field(default_factory=list)
    proof: dict | None = None       # of a ring: where it is, and the two discs that it does not get over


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


class Holding:
    """Who is held by whom in the finished assembly, from the items of the inserts that were checked."""

    def __init__(self, pkg: Package, items: list[Item], asked: list[str] | None = None):
        self.pkg = pkg
        self.there = pkg.installed_at_end()
        self.found = {i.id: i for i in items}
        self.checked = {i.step for i in items}
        self.links: list[Link] = []
        self._bodies: dict[str, geom.Body] = {}
        self._pieces: dict[str, int] = {}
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
            hub = next((n for n in names if self.pieces(n) == 1), names[0])         # by a part in pieces nothing could be told of the others
            self.links += [Link(hub, n, "", "state", "一开始就写着是连好的") for n in names if n != hub]
        self.open: dict[str, str] = {}          # {pin: why it may well be held by a hole although no hole that is written grips it}
        for s in pkg.steps:
            if s.action == "insert":
                self._insert(s)
        for k in [k for k in self.links if k.kind == "ring" and self.pieces(k.a) == self.pieces(k.b) == 1]:
            if not self._soft(k.b, k.a):
                self._ringed(k)
            if k.why.endswith(LOOK) and (soft := self._soft(k.b, k.a, *(g.b for g in self.links if g.kind == "grip" and g.a == k.a))):
                k.why = f"{soft} 写了是软的，套着也可能挤得出来，{LOOK}"
        for k in self.links:
            if not k.why and (loose := next((n for n in (k.b, k.a) if self.pieces(n) > 1), None)):
                k.why, k.unsure = self._in_pieces(loose), True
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

    def label(self, name: str) -> str:
        return self.pkg.parts[name].label or name

    def solid(self, name: str) -> bool:
        """Whether its model can be built on."""
        return self.pkg.parts[name].usable and self.pkg.parts[name].model == "exact"

    def _soft(self, *names: str) -> str:
        """The first of these that bends or can be squeezed, as it is called."""
        return next((self.label(n) for n in names if self.pkg.parts[n].soft), "")

    def pieces(self, name: str) -> int:
        """Of how many pieces a printed part is, that nothing ties to each other: what keeps one of them does not keep the rest.
        What is bought comes as one thing, however many solids it is drawn with."""
        if name not in self._pieces:
            part = self.pkg.parts[name]
            left = [geom.Body([s], s[1]) for s in self.body(name).solids] if part.usable and part.kind == "printed" else []
            self._pieces[name] = 0 if left else 1
            while left:
                line, self._pieces[name] = [left.pop()], self._pieces[name] + 1
                while line:
                    s = line.pop()
                    apart = []
                    for t in left:
                        tied = geom._overlap(s.box, t.box, ONE) and geom.nearest(bd.Solid(s.solids[0][0]), bd.Solid(t.solids[0][0]))[0] <= ONE
                        (line if tied else apart).append(t)
                    left = apart
        return self._pieces[name]

    def _in_pieces(self, name: str) -> str:
        return f"{self.label(name)} 的文件里有 {self.pieces(name)} 块互不相连的实体，留住一块不等于留住别的；连成一块，或者拆成几个件；是买来的一整个，就把 kind 写成 bought"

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
        if not bites and (why := self._not_shown(step, "holes")):
            self.open[pin] = why
        around = [h for h in holes if h.fit not in GRIPS and h.part not in bites]
        rough = [n for n in dict.fromkeys(h.part for h in holes) if not self.solid(n)]
        pressed = self._pressed_by(step) if (screw or no) and self.solid(pin) else set()
        for n in dict.fromkeys([h.part for h in around] + (step.raw.get("with") or [])):
            unsure = bool(no or self._vague(pin, n) or [m for m in rough if m != n]) or n in pressed or any(h.part == n and h.diameter.source == "estimated" for h in around)
            self.links.append(Link(pin, n, step.id, "ring", f"{self.label(n)} 套在 {self.label(pin)} 上", f"{self.label(n)} 套在 {self.label(pin)} 上，{LOOK}", unsure))
        for n in sorted(pressed - {h.part for h in holes} - set(step.raw.get("with") or [])):       # a long slot, a clamp
            self.links.append(Link(pin, n, step.id, "said", "", f"{self.label(n)} 只被 {self.label(pin)} 压着，说明里没写它穿过去；螺丝压着才不滑，这个力没查", True))

    def _ringed(self, k: Link) -> None:
        """Whether the part cannot get off the pin at all (`dumbbell`). Only the pin itself and what it was
        shown to bite can stop it; who holds whom to the base is not asked here, so nothing is shown in a circle."""
        pkg, step = self.pkg, next(s for s in self.pkg.steps if s.id == k.step)
        holes = [h for h in (pkg.holes[h] for h in step.raw["through"]) if h.part == k.b]
        head = pkg.spec_dim(pkg.standard, pkg.parts[k.a].spec, "head_diameter", "")
        if not holes or self._not_shown(step, "fits") or self._not_shown(step, "pin") or not all(d.trusted for d in (*(h.diameter for h in holes), *([head] if head else []))):
            return
        bites = sorted({g.b for g in self.links if g.kind == "grip" and not g.why and g.a == k.a and not self._soft(g.b)} - {k.b})
        if self._vague(k.b, k.a, *bites):
            return
        plane = geom.axis_plane(step.raw["axis"]["point"], step.raw["axis"]["dir"])

        def rows(part: str, *fits: str) -> list[tuple[float, float, float]]:
            return [(*sorted(plane.to_local_coords(bd.Vector(*p)).Z for p in (h.start, h.end)), max(h.diameter.hi, h.diameter.value))
                    for h in (pkg.holes[h] for h in step.raw["through"]) if h.part == part and (not fits or h.fit in fits)]
        try:
            tied = {}
            for n in bites:
                there = rows(n, *GRIPS)
                one = [dumbbell.bitten(self.body(n), z0, z1, d / 2, plane) for z0, z1, d in there]
                around = pkg.spec_dim(pkg.standard, pkg.parts[n].spec, "outer_diameter", "")          # of a nut, a collar: it may be less wide than it is drawn
                if one and all(o is not None and o.box == one[0].box for o in one):
                    tied[n] = one[0], max(d for _, _, d in there) / 2, math.inf if around is None else min(around.lo, around.value) / 2 if around.trusted else 0.0
            got = dumbbell.prove(self.body(k.b), rows(k.b), (k.a, pkg.parts[k.a].shape), tied, {n for n in (k.a, *bites) if pkg.parts[n].kind == "printed"},
                                 min(head.lo, head.value) / 2 if head else math.inf, plane)
        except Exception:  # noqa: BLE001 - a kernel error shows nothing; the link stays as it is
            return
        if got is None:
            return
        rough = [f"{h.label} 的孔径" for h in holes if h.diameter.source == "estimated"] + ([f"{self.label(k.a)} 的头径"] if head and head.source == "estimated" else [])
        ends = [f"{self.label(d.part)} 里 Ø{2 * d.radius:.2f}" for d in got.discs]
        k.why = ""             # `unsure` stays: whether the screw also presses it on to something else was not looked at
        k.how = f"{self.label(k.b)} 掉不出来：套在 {self.label(k.a)} 上的一整圈（Ø{2 * got.radius:.2f}）过不去两头的实心圆盘（{'；'.join(ends)}）" + (f"；{'、'.join(rough)}是估的，按最不利的算" if rough else "")
        k.seen = [measured(f"ring.{k.b}", f"{self.label(k.b)} 上那一整圈的内径", 2 * got.radius)] + [
            measured(f"disc.{i}.{k.b}", f"第 {i} 头的实心圆盘直径，模型里至少", 2 * d.radius, at_least=True) for i, d in enumerate(got.discs, 1)]
        k.limits = [computed_limit(f"wider.{i}.{k.b}", "圆盘要比那一圈大", ">", 2 * got.radius, "圆圈过不去比它大的盘", of=f"disc.{i}.{k.b}") for i in (1, 2)] + [engine_limit("dumbbell.THICK", ">=")]
        k.proof = {"pin": k.a, "ring": {"part": k.b, "at": [round(x, 3) + 0.0 for x in got.at], "diameter_mm": round(2 * got.radius, 3)},
                   "discs": [{"part": d.part, "at": [round(x, 3) + 0.0 for x in d.at], "diameter_mm": round(2 * d.radius, 3)} for d in got.discs]}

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

    def rigid(self, bends: bool = False) -> set[str]:
        """What cannot move at all: the base, and the screws and pins that bite into it. Not what these hold in turn: a part
        with room around its screws can turn a little, and at the end of a long arm that is a lot. Every formula that was
        tried for how far left out some shape of hole or screw, so none is used: no number goes into a pass.
        Nor what only something soft ties to the rest. How the parts of the base hang together is not written, so with a soft one
        among them just one of the others is sure to be one with itself: the biggest. `bends`: as if nothing was soft."""
        out, more = set(self.base), True
        if not bends and self._soft(*self.base):
            stiff = [n for n in self.begun["main"] if self.solid(n) and not self._soft(n)]
            out = {max(stiff, key=lambda n: math.prod(b - a for a, b in zip(*self.body(n).box)))} if stiff else set()
        while more:
            new = {k.a for k in self.links if k.kind == "grip" and not k.why and k.b in out and (bends or not self._soft(k.a))} - out
            out, more = out | new, bool(new)
        return out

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
        walls = [n for n in self.there if n in self.rigid() and self.solid(n) and self.pieces(n) == 1]
        need, ways = list(dict.fromkeys(lot_of(n) for n in asked if n not in self.held)), {}
        for lot in need:
            ways[lot] = self._ways(lot)
            if all(self._meets(lot, [n for n in walls if n not in lot], w) for w in ways[lot]):
                self._shut_in(lot, walls)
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

    def _shut_in(self, lot: frozenset[str], rigid: list[str]) -> None:
        balls = [(geom.depth_inside(self.pkg.parts[n].shape, at), tuple(at)) for n in lot if self.solid(n) for s in self.pkg.parts[n].shape.solids()
                 for at in (geom.inside_point(s), s.center(bd.CenterOf.MASS))]
        radius, at = max(balls, default=(0.0, None))
        names = [n for n in rigid if n not in lot and self.body(n).near(self._wider(lot, cavity.MARGIN))]
        if at is None or radius <= 0 or any(self.pieces(n) > 1 for n in lot) or self._soft(*lot) or any(geom.common_pieces(self.body(m), self.body(n)) for n in names for m in lot):
            return
        walls = cavity.Walls([self.pkg.parts[n].shape for n in names], (at, at))
        if far := cavity.stays(walls, at, radius):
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
        key = tuple(round(x, WAY_DIGITS) + 0.0 for x in way)         # out of two faces that are parallel the same way comes twice, a hair apart
        if (m, n, key) not in self._hit:
            hit = self._runs_into(self.body(m), self.body(n), way)
            self._hit[m, n, key] = self._hit[n, m, tuple(0.0 - x for x in key)] = hit        # it is the same to pull the other one back
        return self._hit[m, n, key]

    @staticmethod
    def _runs_into(me: geom.Body, it: geom.Body, way) -> bool:
        (lo, hi), (a, b) = me.box, it.box
        if any(lo[i] + min(0.0, PULLS[-1] * x) > b[i] or a[i] > hi[i] + max(0.0, PULLS[-1] * x) for i, x in enumerate(way)):
            return False                    # all the way past each other
        at = [me.shifted(*(t * x for x in way)) for t in PULLS]
        # where their boxes share most first; where these share less than STOP, the parts do too
        most = sorted(((v, k) for k, a in enumerate(at) if (v := _shared(a, it)) >= STOP), reverse=True)
        broken = None
        for _, k in most:
            try:
                if sum(abs(s.volume) for s in geom.common_pieces(at[k], it)) >= STOP:
                    return True
            except Exception as exc:  # noqa: BLE001 - another place may still show it; if none does, it was not told
                broken = exc
        if broken:
            raise broken
        return False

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
            found = motion.travel(me, it, n, 0.0, end, MODEL_SLACK if rough else 0.0, budget=WORK)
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

    def force(self, group) -> str | dict | None:
        """What the description says holds one of these (`fixing`)."""
        return next((s.raw["secured_by"] for s in self.pkg.steps if s.raw.get("secured_by") and (group & set(s.brings) or s.action == "join" and group & set(subjects(self.pkg, s)))), None)

    def unsure(self, group) -> bool:
        """Whether something may well hold these to others, though it was not shown."""
        return bool(self.open.keys() & group) or any(k.unsure and len({k.a, k.b} & group) == (2 if k.proof else 1) for k in self.links)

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


def _shared(a: geom.Body, b: geom.Body) -> float:
    """mm³: what the boxes of two parts have in common, solid by solid; the parts never have more."""
    return sum(math.prod(max(0.0, min(p[1][i], q[1][i]) - max(p[0][i], q[0][i])) for i in range(3)) for _, p in a.solids for _, q in b.solids)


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


def _item(hold: Holding, step: Step, name: str, deps: list[str], said: dict[tuple, str]) -> Item:
    pkg, iid, way, pull = hold.pkg, f"{step.id}.held", hold.way(name), hold.pulls.get(name)
    me = hold.label(name) if step.action != "join" else f"{step.raw['sub']} 这一摊（{hold.label(name)}）"
    details = {"links": [{"by": k.step, "parts": [k.a, k.b], "how": k.how or k.why, "shown": not k.why, "measurements": k.seen, "limits": k.limits} | ({"proof": k.proof} if k.proof else {}) for k in way]}

    loose = [n for n in ([m for s in pkg.steps if s.action == "state" and s.where == step.raw["sub"] for m in s.installed] if step.action == "join" else [name]) if hold.pieces(n) > 1]
    if name in hold.held and not loose:
        if name in hold.shut:
            ball, far = hold.shut[name]
            if any(k.kind == "ring" and not k.why for k in hold.links if {k.a, k.b} <= hold._reached({name})):         # the ball may be in another one, and this one moves on its pin
                return Item(iid, step.id, TITLE, PASS, f"{me} 和套着它、它套着的件分不开，这一摊被围死：里面放得下 Ø{ball:.2f} 的球，这么大的球怎么拐弯都出不去；晃多少没查，{HARD}",
                            details | {"shut_in": {"ball_mm": round(ball, 3)}}, deps)
            text = f"{me} 被围死：它里面放得下 Ø{ball:.2f} 的球，这么大的球怎么拐弯都出不去；X、Y、Z 每边最多能动 {far[0]:.1f}、{far[1]:.1f}、{far[2]:.1f} mm"
            return Item(iid, step.id, TITLE, PASS, text, details | {"shut_in": {"ball_mm": round(ball, 3), "play_mm": [round(x, 2) for x in far]}}, deps)
        parts = ["；".join(dict.fromkeys(k.how for k in way[-1:] if k.how)) or f"{me} 和底座连着"]
        if len({k.step for k in hold.links if not k.why and k.kind != "state" and name in (k.a, k.b)}) == 1 and step.action != "insert":
            parts += ["只有一颗，能绕它转"]
        if any(k.kind == "ring" for k in way):
            parts += [f"{HARD}；晃多少没查"]
        if soft := next((s for k in way if k.kind in ("grip", "ring") and (s := hold._soft(k.b, k.a))), ""):
            parts += [f"{soft} 写了是软的，咬不咬得住没查"]
        if any(k.kind != "state" and any(pkg.holes[h].fit in CLAMPS for s in pkg.steps if s.id == k.step for h in s.raw["through"]) for k in way):
            parts += ["螺丝以后会不会松没查"]
        return Item(iid, step.id, TITLE, PASS, "；".join(parts), details, deps)

    if pull:
        details["pulled"] = {"ways": pull.ways, "way_out": [round(x, 4) + 0.0 for x in pull.way] if pull.way else None, "with": [n for n in pull.group if n != name],
                             "stopped_by": sorted(pull.by), "stopped_by_loose": sorted(pull.loose)}
    turning = sorted(pull.by - hold.rigid()) if pull else []        # held, but no wall
    if pull and not turning and pull.exit and pull.exit - pull.ball > cavity.blur(pull.ball / 2):
        details["ball_mm"], details["way_out_mm"] = round(pull.ball, 2), round(pull.exit, 1)

    def left(why: str, first: str | None = None) -> Item:
        return Item(iid, step.id, TITLE, UNCHECKED, f"未查：{why}", details | {"reason": why} | ({"waits_on": first} if first and first != iid else {}), deps)
    group = set(pull.group if pull and pull.way else hold._reached({name}))
    force = hold.force(group)
    out = f"，不算这个力，往 {toward(pull.way)} 拿得出来" if pull and pull.way else ""
    if loose and not (pull and pull.way):
        return left(hold._in_pieces(loose[0]))
    if force:
        return left(f"{me} {fixing.unproven(force)}{out}。装的时候拽一拽、倒过来看掉不掉")
    if maybe := sorted(hold.open.keys() & group):
        return left(f"{hold.open[maybe[0]]}。查清了就能判；先在装的时候拽一拽 {me}")
    if pull and pull.way and not hold.unsure(group):
        others = [hold.label(n) for n in pull.group if n != name]
        at = geom.inside_point(pkg.parts[name].shape.solids()[0])
        spot = anchor(at, f"往 {toward(pull.way)} 出来", name, to=at + bd.Vector(*pull.way) * pull.far)
        if (room := hold.adrift.get(name)) and not others:
            return failed(iid, step.id, TITLE, "adrift", f"{me} 悬在空中：离最近的件（{hold.label(room[1])}）还有 {room[0]:.2f} mm，也没有螺丝或销连着它",
                          details | {"gap_mm": round(room[0], 3), "nearest": room[1]}, deps,
                          [advice("say_secured", "核对它画的位置；确实有东西托着的，把那个件也写进来", reprint=False)],
                          evidence=lambda: Evidence([name], [], [measured("gap", "离最近的件", room[0])], [engine_limit("held.ADRIFT", "<=", "gap")], [spot]))
        details["fields"] = (["schema"] if step.action == "insert" and pkg.data["schema"] == "pac.assembly/1" else []) + [f"steps.{step.id}.secured_by"]       # the older format has none for a pin
        text = f"{me} 留不住：" + (f"和 {'、'.join(others[:4])}{' 等' if len(others) > 4 else ''} 一起，都没有连到底座，整组" if others else "没有螺丝或销留住它，") + f"往 {toward(pull.way)} 直着就出来了，一路不碰"
        return failed(iid, step.id, TITLE, "falls_out", text, details, deps,
                      [advice("say_secured", "本来就靠卡扣、胶、磁铁或自重留住的，在这一步写明靠什么，由人确认", reprint=False), advice("add_retainer", "加螺丝、紧配的销，或者一个后装的挡件")],
                      evidence=lambda: Evidence(sorted(group), [], [measured("way_out", "直着走这么远就完全出来了", pull.far)],
                                                [computed_limit("no_way_out", "出得来的路", "<=", 0.0, "有一条能走通的路就是留不住", of="way_out")], [spot]))
    root = next((k for k in reversed(way) if k.why), None) or hold.own(name, step)
    if root is not None:
        first = said.setdefault((root.step, root.a, root.b), iid)
        return left((f"{root.why}：装好以后拽一拽、歪一歪 {me}" if root.why.endswith(LOOK) else f"{root.why}。查清了就能判；先在装的时候拽一拽 {me}") if first == iid else f"和 {next((hold.label(n) for n, i in hold.item_of.items() if i == first), first)} 是同一处没查清", first)
    if pull and pull.way:
        return left(f"{me}{' 和拧在一起的件' if len(pull.group) > 1 else ''} 没连到底座，往 {toward(pull.way)} 直着拿得出来；但有没有被夹在别的件上没查。装好以后往那边拽一拽")
    if not hold.base:
        details["fields"] = ["steps[state].installed"]
        return left("没写整套装在什么上面")
    if pull is None or pull.why:
        return left(pull.why if pull else f"{me} 留不留得住没查清")
    if pull.loose:
        names = sorted(pull.loose)
        first = said.setdefault(("loose", *names), next((i for n in names if (i := hold.item_of.get(n)) and i != iid), iid))
        return left(f"{me} 只被没证明固定的 {'、'.join(hold.label(n) for n in names[:3])}{' 等' if len(names) > 3 else ''} 挡着", first)
    if apart := sorted(n for n in pull.by if hold.pieces(n) > 1):
        return left(f"{me} 被 {hold.label(apart[0])} 挡着，可是 {hold._in_pieces(apart[0])}")
    if soft := hold._soft(name, *sorted(group - {name}), *sorted(pull.by)):
        return left(f"{me} 没证明留得住：直着拉都被挡住，但 {soft} 写了是软的，压一压、弯一弯能不能让它出来没法证明。装好以后使劲拽一拽")
    if hung := sorted(pull.by & (hold.rigid(bends=True) - hold.rigid())):
        soft = "、".join(hold.label(n) for n in sorted(hold.rigid(bends=True)) if pkg.parts[n].soft)        # which of them is in between is not looked for
        return left(f"{me} 没证明留得住：直着拉都被挡住，但 {hold.label(hung[0])} 和底座之间可能只靠软的件连着（写了是软的：{soft}），弯一弯能不能让它出来没法证明。装好以后把 {hold.label(hung[0])} 往旁边掰一掰，看它出不出得来")
    walls = "、".join(hold.label(n) for n in sorted(pull.by)[:3]) + (" 等" if len(pull.by) > 3 else "")
    if turning:
        who = "、".join(hold.label(n) for n in turning[:3]) + (" 等" if len(turning) > 3 else "")
        return left(f"{me} 没证明留得住：原路和别的方向共 {pull.ways} 个，直着拉都被 {walls} 挡住；但 {who} 靠螺丝或销固定，孔里有间隙，能不能稍微转开、让它出来，还没法证明。装好以后晃一晃 {who}，看它出不出得来")
    gap = (f"出口大约 {pull.exit:.1f} mm，件里放得下 Ø{pull.ball:.1f} 的球，没围死，拐着弯可能出来" if pull.exit and pull.exit - pull.ball > cavity.blur(pull.ball / 2) else
           f"出口和件里放得下的球（Ø{pull.ball:.1f}）差不多大，出不出得去算不准" if pull.exit else "拐着弯、转着会不会出来没证明")
    return left(f"{me} 没证明留得住：原路和别的方向共 {pull.ways} 个，直着拉都被 {walls} 挡住；但{gap}。装的时候倒过来试一下。要变通过：把出口收小，或加一个后装的挡件")
