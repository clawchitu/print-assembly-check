"""Whether every part stays where it is once all is assembled: one item for every part that is put in, and for every
joined sub-assembly.

Two things keep a part. A screw that bites and whose head sits on it, or a pin that is tight whatever its real size,
ties it to another; that rests on what the checks of the screws and pins found, not on what the description calls them.
Or it cannot get out: it is pulled every way, the way it came in too, and each time meets a part that stays itself.
That is worked out from what the main assembly stands on outwards, so two parts never keep each other.
A way out that was found is a proof that nothing but a force keeps the part (glue, friction, its weight), and forces are
not checked. That none was found is none: only straight pulls with at most one bend are tried, never a turn.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import product

import build123d as bd

from . import geom, motion
from .core import FAIL, PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, computed_limit, engine_limit, measured
from .package import Package, Step
from .rough import MODEL_SLACK
from .stackups import CLAMPS, GRIPS, PRESS

SEAT = 0.2              # mm: a head has to sit on a part this wide all round
SEAT_AREA = 1.0         # mm²: what stops a part has to meet it over so much
STOP = 0.5              # mm³: what a pulled part runs into has to be in its way by so much
PULLS = (0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0, 34.0)       # mm: how far out it is first looked for something in the way
SHORT = 0.05            # mm: how near a pulled part is brought to what stops it
FACES = 12              # further ways to pull, out of the faces of the part
ADRIFT = 1.0            # mm: a part this far from all others hangs in the air
TITLE = "留不留得住（转着、扭着没试）"


@dataclass
class Link:
    a: str
    b: str
    step: str                       # the action that makes it
    how: str                        # for a person: what holds here, or would
    why: str = ""                   # why it was not shown; "" = it was
    seen: list[dict] = field(default_factory=list)          # what was measured
    limits: list[dict] = field(default_factory=list)


@dataclass
class Pull:
    """What came of pulling a part."""
    out: tuple | None = None            # the way out that was shown: ((direction, mm), ...)
    ways: int = 0
    by: list[str] = field(default_factory=list)         # what is in the way and stays itself
    open: list[str] = field(default_factory=list)       # in the way, but nobody showed that it stays
    why: str = ""                       # what could not be told
    far: float = 0.0                    # mm: the furthest it was seen to go before it met something


class Holding:
    """Who is held by whom in the finished assembly, from the items of the inserts that were checked."""

    def __init__(self, pkg: Package, items: list[Item], asked: list[str] | None = None):
        """`asked`: the parts somebody wants to know about, and all that is in their way; every part without it."""
        self.pkg = pkg
        self.there = pkg.installed_at_end()
        self.found = {i.id: i for i in items}
        self.checked = {i.step for i in items}
        self.links: list[Link] = []
        self._bodies: dict[str, geom.Body] = {}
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
            self.links += [Link(names[0], n, "", "一开始就写着是连好的") for n in names[1:]]
        for s in pkg.steps:
            if s.action == "insert":
                self._insert(s)
            elif s.action in ("place", "join") and s.raw.get("secured_by"):
                me = [s.part] if s.action == "place" else own.get(s.raw["sub"], [])[:1]
                to = s.raw.get("located_by") or own.get(s.where, [])[:1] or [n for n in pkg.installed_before(s.id)][:1]
                self.links += [Link(m, n, s.id, "", f"说明写靠「{s.raw['secured_by']}」固定，这种固定方式引擎还不会查") for m in me for n in to]
        self.held = self._reached(self.base)
        self.pulls: dict[str, Pull] = {}         # of what the links alone do not hold
        self.adrift: dict[str, tuple[float, str]] = {}          # {part: how far from the nearest, which one}
        self._pull_all(self.there if asked is None else asked)

    def body(self, name: str) -> geom.Body:
        if name not in self._bodies:
            self._bodies[name] = geom.body(self.pkg.parts[name].shape)
        return self._bodies[name]

    def label(self, name: str) -> str:
        return self.pkg.parts[name].label or name

    def _not_shown(self, step: Step, check: str) -> str:
        """Why a check of an insert is nothing to build on; "" when it passed."""
        if (item := self.found.get(f"{step.id}.{check}")) is None:
            return f"第 {step.id} 步这次没查" if step.id not in self.checked else f"第 {step.id} 步用到了还不会查的写法"
        return "" if item.status == PASS else f"{self.label(step.part)} 的配合或尺寸没过（见 {item.id}）" if item.status != UNCHECKED else f"{self.label(step.part)} 咬不咬得住没查清（见 {item.id}）"

    def _insert(self, step: Step) -> None:
        pkg, pin = self.pkg, step.part
        holes = [pkg.holes[h] for h in step.raw["through"]]
        parts = list(dict.fromkeys(h.part for h in holes))
        screw = any(h.fit in CLAMPS for h in holes)
        bites = list(dict.fromkeys(h.part for h in holes if h.fit in GRIPS))
        no = self._not_shown(step, "fits")
        layers = {} if no else {L["hole"]: L for L in self.found[f"{step.id}.fits"].details["layers"]}
        for h in (h for h in holes if h.fit in GRIPS):
            why, seen, limits = no, [], []
            if not no and not (screw and h.fit in CLAMPS):
                most = layers[h.id]["clearance_mm"][1]          # the widest hole on the thinnest pin
                seen = [measured(f"clearance.{h.id}", f"{h.label} 最松时的直径间隙", most, ref=f"holes.{h.id}")]
                limits = [{"key": f"grips.{h.id}", "label": "最松时也要是过盈", "op": "<", "value": 0.0, "unit": "mm", "source": "computed", "ref": None,
                           "basis": "geometry", "basis_zh": "有间隙就会滑出来", "measurement": f"clearance.{h.id}"}]
                why = "" if most < 0 else f"{self.label(pin)} 在 {h.label} 里按尺寸最松时没有过盈，会不会滑出来说不准"
            elif not no:
                seen = [measured(f"depth.{h.id}", f"拧进 {h.label}", layers[h.id]["length_mm"], ref=f"holes.{h.id}")]
                limits = [engine_limit("context.ENGAGE_MIN", ">=", f"depth.{h.id}")]
            self.links.append(Link(pin, h.part, step.id, f"{self.label(pin)} {'拧在' if h.fit in CLAMPS else '压在'} {self.label(h.part)} 里", why, seen, limits))
        free = [n for n in parts if n not in bites]
        extra = list(step.raw.get("with") or [])
        if screw:
            self._clamp(step, free + extra, bites)
        if not (screw and bites):
            self.links += [Link(pin, n, step.id, "", f"{self.label(n)} 只套在 {self.label(pin)} 上，说明里没写是不是压住的") for n in extra]

    def _clamp(self, step: Step, free: list[str], bites: list[str]) -> None:
        """A screw holds what its head presses, directly or through others, onto what it bites into."""
        pkg, screw = self.pkg, step.part
        way = bd.Vector(*step.raw["axis"]["dir"]).normalized()
        near = [n for n in self.there if n != screw and pkg.parts[n].usable and self.body(n).near(self.body(screw).shifted(*(way * PRESS)))]
        # what the head sits on may be wider than the screw: what lies under that is looked at as it is found
        no = self._not_shown(step, "fits") or self._not_shown(step, "pin")
        onto: dict[str, dict[str, float]] = {}

        def presses(n: str) -> dict[str, float]:
            if n not in onto:
                among = near if n == screw else [m for m in dict.fromkeys(free + bites + near) if m not in (n, screw) and pkg.parts[m].usable]
                onto[n] = {m: a for m in among if (a := self._pressed(n, m, way)) > 0}
            return onto[n]

        for n in free:
            why, seen, limits = no, [], []
            how = f"{self.label(screw)} 的头把它压在 {'、'.join(self.label(b) for b in bites)} 上"
            if not why and (bad := _bad_parts(pkg, [screw, n, *bites])):
                why = "；".join(bad)
            if not why:
                down, up = self._chain(screw, n, presses), next((c for b in bites if (c := self._chain(n, b, presses))), None)
                through = [*(down or [n]), *(up or [])]
                if vague := [m for m in dict.fromkeys(through) if pkg.parts[m].model != "exact"]:
                    why = f"{'、'.join(self.label(m) for m in vague)} 的模型不准，{self.label(screw)} 的头压不压得住 {self.label(n)} 要对实物"
                elif down is None:
                    why = f"{self.label(screw)} 的头没有压在 {self.label(n)} 上"
                elif up is None:
                    why = f"{self.label(n)} 没有贴着 {'、'.join(self.label(b) for b in bites)}，{self.label(screw)} 拧紧了也夹不住它"
                else:
                    first = down[1]
                    size = self.body(screw).box
                    wide = max(self._across(screw, way), 0.0) if size else 0.0
                    area = presses(screw)[first]
                    seat = area / (math.pi * wide) if wide else 0.0
                    seen = [measured("seat", f"{self.label(screw)} 的头一圈平均压着", seat)]
                    limits = [engine_limit("held.SEAT", ">=", "seat")]
                    if seat < SEAT:
                        why = f"{self.label(screw)} 的头一圈平均只压着 {self.label(first)} {seat:.2f} mm 宽，会不会穿过去说不准"
            self.links.append(Link(screw, n, step.id, how, why, seen, limits))
        if not no:          # what it presses on without going through it: a long slot
            for n in presses(screw):
                if n not in free and n not in bites:
                    self.links.append(Link(screw, n, step.id, "", f"{self.label(n)} 只被 {self.label(screw)} 的头压着，说明里没写它穿过去，会不会滑开没查"))

    def _across(self, name: str, way: bd.Vector) -> float:
        """The width of a part seen along an axis."""
        b = geom.to_local(bd.Plane(origin=(0, 0, 0), z_dir=way), self.pkg.parts[name].shape).bounding_box()
        return min(b.size.X, b.size.Y)

    def _chain(self, a: str, b: str, presses) -> list[str] | None:
        """[a, ..., b], each pressing on the next."""
        came, line = {a: None}, deque([a])
        while line:
            n = line.popleft()
            if n == b:
                out = []
                while n is not None:
                    out.append(n)
                    n = came[n]
                return out[::-1]
            for m in presses(n):
                if m not in came:
                    came[m] = n
                    line.append(m)
        return None

    def _pressed(self, a: str, b: str, way: bd.Vector) -> float:
        """Over how many mm² `a` meets `b` when it is pushed on a little; 0 when they are in each other as drawn."""
        at = self.body(a).shifted(*(way * PRESS))
        if not at.near(self.body(b)) or geom.common_pieces(self.body(a), self.body(b)):
            return 0.0
        area = sum(abs(s.volume) for s in geom.common_pieces(at, self.body(b))) / PRESS
        return area if area >= SEAT_AREA else 0.0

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

    def _pull_all(self, asked: list[str]) -> None:
        """Pull what nothing ties to the base, against what stays by now, again and again until no more is found to stay."""
        pkg, ways, lots = self.pkg, {}, {}
        bad = _bad_parts(pkg, self.there)

        def lot_of(n: str) -> frozenset[str]:
            if n not in lots:
                lot = frozenset(self._reached({n}))
                lots.update(dict.fromkeys(lot, lot))
            return lots[n]
        need, done = list(dict.fromkeys(lot_of(n) for n in asked if n not in self.held)), {}
        while todo := [lot for lot in need if not lot & self.held and done.get(lot) != len(self.held)]:
            for lot in todo:
                done[lot] = len(self.held)
                if bad:
                    got = Pull(why="；".join(bad))
                elif (room := self.gap(lot)) and ADRIFT < room[0] < math.inf:
                    got = Pull(why=f"离最近的件（{self.label(room[1])}）还有 {room[0]:.2f} mm")
                    self.adrift |= dict.fromkeys(lot, room)
                else:
                    if lot not in ways:
                        ways[lot] = self._ways(lot)
                    got = self._pull(lot, ways[lot])
                self.pulls |= dict.fromkeys(lot, got)
                if got.ways and not (got.out or got.open or got.why):
                    self.held |= lot
                need += [x for n in got.open if n not in self.held and (x := lot_of(n)) not in need]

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
        faces = [f for n in lot if self.pkg.parts[n].usable for f in self.pkg.parts[n].shape.faces()]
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

    def _pull(self, lot: set[str], ways: list[tuple[float, float, float]]) -> Pull:
        pkg = self.pkg
        others = [n for n in self.there if n not in lot]
        if mixed := [n for n in others for m in lot if geom.common_pieces(self.body(n), self.body(m))]:
            return Pull(why=f"和 {'、'.join(self.label(n) for n in dict.fromkeys(mixed))} 按画的就有重叠，拉不拉得出来说不准")
        exact = all(pkg.parts[n].model == "exact" for n in lot)
        stays = [n for n in others if exact and n in self.held and pkg.parts[n].model == "exact"]
        rest = [n for n in others if n not in stays]
        heads = {s.part: s for s in pkg.steps if s.action == "insert" and any(pkg.holes[h].fit in CLAMPS for h in s.raw["through"])}
        got, free = Pull(), []
        for way in ways:
            got.ways += 1
            clear, by = self._meets(lot, stays, (0, 0, 0), way)
            got.far = max(got.far, clear)
            if by in heads and self._only_just(lot, by, heads[by], way, clear):
                got.open += [by]
                continue
            if by:
                got.by += [by]
                free += [(way, clear)] if clear else []
                continue
            _, by = self._meets(lot, rest, (0, 0, 0), way)
            if by:
                got.open += [by]
                continue
            shown = self._way_out(lot, others, ((way, None),))
            if shown is True:
                if all(pkg.parts[n].model != "schematic" for n in self.there):
                    return Pull(((way, None),), got.ways)
                got.why = got.why or "旁边有示意模型，拉不拉得出来要对实物"
            elif shown in stays:
                got.by += [shown]
            elif shown in rest:
                got.open += [shown]
            else:
                got.why = got.why or shown or "有个方向拉不拉得出来算不准"
        if got.open or got.why:
            return got
        # nothing straight: a little that way and then out
        for first, end in free:
            for far, way in product((end, *(t for t in PULLS if t < end)), ways):
                at = tuple(far * x for x in first)
                if self._meets(lot, stays, at, way)[1]:
                    continue
                path = ((first, far), (way, None))
                shown = self._way_out(lot, others, path)
                if shown is True:
                    return Pull(path, got.ways)
                if shown not in stays:
                    if shown in rest:
                        got.open += [shown]
                    else:
                        got.why = "拐一下能不能拿出来算不准"
                    return got
        return got

    def _only_just(self, lot: set[str], screw: str, step: Step, way, clear: float) -> bool:
        """Whether a part pulled against the head of a screw hangs on too thin an edge of it."""
        along = bd.Vector(*step.raw["axis"]["dir"]).normalized()
        if along.dot(bd.Vector(*way)) > -0.9:
            return False
        at = tuple((clear + SHORT + PULLS[0]) * x for x in way)
        area = sum(abs(s.volume) for m in lot for s in geom.common_pieces(self.body(m).shifted(*at), self.body(screw))) / PULLS[0]
        return area < SEAT * math.pi * self._across(screw, along)

    def _meets(self, lot: set[str], among: list[str], start, way) -> tuple[float, str | None]:
        """(how far it was last seen clear, what it was then seen to run into). Only looked at here and there: what it
        meets is really in the way, that it meets nothing shows nothing."""
        def met(t: float, names: list[str], least: float) -> str | None:
            for m in lot:
                me = self.body(m).shifted(*(start[i] + t * way[i] for i in range(3)))
                for n in names:
                    if me.near(self.body(n)) and sum(abs(s.volume) for s in geom.common_pieces(me, self.body(n))) >= least:
                        return n
            return None
        clear = 0.0
        for t in PULLS:
            if by := met(t, among, STOP):
                while t - clear > SHORT:            # right up to it: from there may be the only way on
                    mid = (clear + t) / 2
                    clear, t = (clear, mid) if met(mid, among, 1e-6) else (mid, t)
                return clear, by
            clear = t
        return clear, None

    def _way_out(self, lot: set[str], others: list[str], path) -> bool | str:
        """True when it was shown to go all this way and past everything; else what is in the way, or what could not be told."""
        at = bd.Vector(0, 0, 0)
        for way, far in path:
            plane = bd.Plane(origin=(0, 0, 0), z_dir=way)
            fixed = {n: motion.Part(geom.to_local(plane, self.pkg.parts[n].shape)) for n in others}
            for m in lot:
                me = motion.Part(geom.to_local(plane, self.pkg.parts[m].shape.moved(bd.Pos(*at))))
                end = far if far is not None else max([b.body.box[1][2] for b in fixed.values()] + [0.0]) - me.body.box[0][2] + 1.0
                for n, it in fixed.items():
                    found = motion.travel(me, it, n, 0.0, max(end, 0.0))
                    if found.status == FAIL:
                        return n if sum(abs(s.volume) for s in found.pieces or []) >= STOP or self._deeper(me, it, found.at, end) else f"{self.label(n)} 只擦到一点，拉不拉得出来说不准"
                    if found.status == UNCHECKED:
                        return f"和 {self.label(n)} 挨得太近，拉不拉得出来算不准"
            at += bd.Vector(*way) * (far or 0.0)
        return True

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

    def came(self, name: str) -> bool:
        """Whether the description says which way it was put in."""
        return any(s.raw.get("path") or s.raw.get("axis") for s in self.pkg.steps if name in s.brings or s.action == "join" and name in self.begun.get(s.raw["sub"], []))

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
    out: dict[str, Item] = {}
    said: dict[tuple, str] = {}
    for s in todo:
        for name in subjects(pkg, s):
            iid = f"{s.id}.held"
            out[s.id] = guarded(iid, s.id, TITLE, deps, lambda: _item(hold, s, name, iid, deps, said))
    return out


def _item(hold: Holding, step: Step, name: str, iid: str, deps: list[str], said: dict[tuple, str]) -> Item:
    pkg, way, pull = hold.pkg, hold.way(name), hold.pulls.get(name)
    links = [{"by": k.step, "parts": [k.a, k.b], "how": k.how or k.why, "shown": not k.why} for k in way]
    me = hold.label(name) if step.action != "join" else f"{step.raw['sub']} 这一摊（{hold.label(name)}）"
    details = {"links": links} | ({"pulled": {"ways": pull.ways, "way_out": [{"dir": [round(x, 4) + 0.0 for x in d], "mm": far} for d, far in pull.out or ()],
                                              "stopped_by": sorted(set(pull.by)), "stopped_by_unsure": sorted(set(pull.open))}} if pull else {})

    def left(why: str, waits_on: str | None = None) -> Item:
        return Item(iid, step.id, TITLE, UNCHECKED, f"未查：{why}", details | {"reason": why} | ({"waits_on": waits_on} if waits_on and waits_on != iid else {}), deps)
    if name in hold.held and pull:
        stops = list(dict.fromkeys(hold.label(n) for n in pull.by))
        text = f"{me} 往 {pull.ways} 个方向直着拉{'（有原路）' if hold.came(name) else ''}、拐一次弯再拉，都被挡住（{'、'.join(stops[:4])}{' 等' if len(stops) > 4 else ''}）" + (f"，碰到之前最多能挪 {pull.far:g} mm 左右" if pull.far >= 1 else "")
        return Item(iid, step.id, TITLE, PASS, text, details, deps, evidence=Evidence([], [], [measured("ways_out", "找到的出路", 0, "条"), measured("ways", "试了几个方向", pull.ways, "个")],
                    [computed_limit("no_way_out", "出路", "<=", 0, "拿得出来就是留不住", unit="条", of="ways_out")]))
    if name in hold.held:
        last = next((k for k in reversed(way) if k.how and k.step), None)
        text = f"{last.how}，一路连到 {hold.label(way[0].a if way[0].a in hold.base else way[0].b)}" if last else f"{me} 和底座写着是一起的"
        return Item(iid, step.id, TITLE, PASS, text, details, deps, evidence=Evidence([], [], [m for k in way for m in k.seen], [m for k in way for m in k.limits]))
    force = next((s.raw["secured_by"] for s in pkg.steps if s.raw.get("secured_by") and (name in s.brings or s is step)), None)
    if not force and (room := hold.adrift.get(name)):
        near = room[1]
        return failed(iid, step.id, TITLE, "adrift", f"{me} 悬在空中：离最近的件（{hold.label(near)}）还有 {room[0]:.2f} mm，也没有螺丝或销连着它",
                      details | {"gap_mm": round(room[0], 3), "nearest": near, "with": sorted(hold._reached({name}) - {name})}, deps,
                      [advice("say_secured", "核对它画的位置；确实有东西托着的，把那个件也写进来", reprint=False)],
                      evidence=lambda: Evidence([name], [], [measured("gap", "离最近的件", room[0])], [engine_limit("held.ADRIFT", "<=", "gap")]))
    if pull and pull.out:
        text = "，再".join(f"往 ({', '.join(f'{round(x, 3) + 0.0:g}' for x in d)})" + (f" 挪 {far:g} mm" if far else " 一直拉") for d, far in pull.out)
        return left(f"{me} 拿得出来（{text}），" + (f"说明写靠「{force}」留住，留不留得住引擎不查" if force else "没写靠什么留住。确实留得住的，在这一步写 secured_by"))
    root = next((k for k in reversed(way) if k.why), None) or hold.own(name, step)
    if root is not None:
        first = said.setdefault((root.step, root.a, root.b), iid)
        return left(root.why if first == iid else f"和 {first} 是同一处没查清", first)
    if not hold.base:
        return left("说明里没写整套装在什么上面（main 里没有 state）")
    if pull and pull.open:
        unsure = list(dict.fromkeys(pull.open))
        on = next((i for n in unsure if (i := hold.item_of.get(n)) and i != iid), None)
        first = said.setdefault(("open", *sorted(unsure)), on or iid)
        return left(f"挡着 {me} 的 {'、'.join(hold.label(n) for n in unsure[:3])}{' 等' if len(unsure) > 3 else ''} 自己留不留得住还没查清", first)
    return left(pull.why if pull and pull.why else f"{me} 留不留得住没查清")
