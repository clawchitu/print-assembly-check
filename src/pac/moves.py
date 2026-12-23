"""A motion: what the joints do one after another (`pac.motion/1`), and whether that goes well. docs/motion-format.md.

The table is all there is: nobody's program runs here. Angles in it are absolute, all joints of a row start and stop together
and turn evenly. `check` proves the whole way clear with `turning`, or says where they meet, or that it does not know.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import build123d as bd
import numpy as np

from . import __version__, geom, strain, turning
from .core import CATEGORY_ZH, FAIL, LOW, PASS, STATUS_ZH, UNCHECKED
from .gears import TIP_TOL, axis_line, meshing
from .joints import JointError, Linkage, check_angles
from .package import Dim, Package, PackageError, _unique_keys, parse_dim
from .text import canonical, one_line
from .turning import Between, Found, Late, Pair, Stretch, between, follow, skin

SCHEMA, REPORT = "pac.motion/1", "pac.motion-report/1"
RULES = 3                       # goes up when the same input gets another answer
MOST_ROWS, MOST_SECONDS, MOST_BYTES = 2000, 600.0, 1_000_000
LEAST_SECONDS, MOST_DEGREES = 0.001, 3600.0      # of a row in which something moves, so that there is time to look at; and of any angle
GAP = 1.0                       # mm that parts of different links keep while they move, when rules.motion_min_gap does not say (what xiaobu's arm was designed with)
PATIENCE, SWEEP_PATIENCE = 120.0, 600.0         # seconds after which what is left stays unchecked
SWEEP_SPEED = 30.0              # degrees a second, only so that the report can say when
ONWARD = 30.0                   # degrees further than asked for in which the next obstacle is looked for
ATTACHED = 0.3                  # mm, estimated: parts that are fixed to each other are not further apart than this
SHOWN = 5                       # places listed in the summary
CLEAR, ROOM = "动起来碰不碰", "离别的件够不够 {:g} mm"
TEETH = "\0齿"                   # the teeth of a gear are looked at apart from the rest of it


class MotionError(ValueError):
    """The motion cannot be used as written."""


@dataclass
class Row:
    n: int                      # as people count, from 1
    start: float
    end: float                  # when it gets there
    until: float                # and when the next one starts
    angles: dict[str, float]    # of every joint at the start
    to: dict[str, float]


@dataclass
class Motion:
    name: str
    rows: list[Row]
    raw: dict
    load: strain.Load | None = None     # what is in the hand; None = the table does not say

    @property
    def seconds(self) -> float:
        return self.rows[-1].until

    def at(self, t: float) -> dict[str, float]:
        """The angles of all joints t seconds after the start."""
        r = next((r for r in self.rows if t < r.until), self.rows[-1])
        k = min(1.0, max(0.0, (t - r.start) / (r.end - r.start))) if r.end > r.start else 1.0
        return {j: v + (r.to[j] - v) * k for j, v in r.angles.items()}


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e300         # not isfinite: that fails on a whole number no float can hold


def read(source: dict | Path | str, pkg: Package, arm: Linkage) -> Motion:
    """`source`: the table itself, or the file it is in."""
    if not isinstance(source, dict):
        try:
            if not Path(source).is_file():          # a pipe would never end
                raise MotionError("读不了动作表：没有这个文件，或者它不是普通文件")
            with Path(source).open("rb") as f:
                text = f.read(MOST_BYTES + 1)
            if len(text) > MOST_BYTES:
                raise MotionError(f"动作表最大 {MOST_BYTES // 1_000_000} MB")
            source = json.loads(text.decode("utf-8"), object_pairs_hook=_unique_keys)
        except MotionError:
            raise
        except (OSError, ValueError, RecursionError) as exc:
            raise MotionError(f"读不了动作表：{getattr(exc, 'strerror', None) or exc}") from exc
    if not isinstance(source, dict) or source.get("schema") != SCHEMA:
        raise MotionError(f"动作表的 schema 要写 {SCHEMA}")
    if extra := sorted(set(source) - {"schema", "name", "start", "rows", "load"}):
        raise MotionError(f"动作表里有不认识的字段 {extra[0]!r}（认识的有：schema、name、start、rows、load）")
    rows = source.get("rows")
    if not isinstance(rows, list) or not rows:
        raise MotionError("动作表里一行都没有")
    if len(rows) > MOST_ROWS:
        raise MotionError(f"动作表最多 {MOST_ROWS} 行，这里有 {len(rows)} 行")
    if not isinstance(source.get("name", ""), str):
        raise MotionError("动作的名字要是文字")

    def pose(raw: Any, what: str) -> dict[str, float]:
        if isinstance(raw, str):
            if raw not in pkg.poses:
                raise MotionError(f"{what} 要到 {raw!r}，可是没有这个姿势（有：{'、'.join(one_line(p)[:60] for p in pkg.poses) or '一个都没有'}）")
            raw = pkg.poses[raw]
        if not isinstance(raw, dict):
            raise MotionError(f"{what} 要写一个姿势的名字，或者 {{关节: 度数}}")
        try:
            check_angles(raw, list(arm.joints.values()), what)
        except JointError as exc:
            raise MotionError(str(exc)) from exc
        if far := [j for j, v in raw.items() if abs(v) > MOST_DEGREES]:
            raise MotionError(f"{what} 里 {far[0]} 超过 {MOST_DEGREES:g} 度")
        return raw
    drives = {j.id: j.drawn for j in arm.joints.values() if not j.follows}
    now = drives | pose(source.get("start", {}), "开始的姿势")
    out, clock = [], 0.0
    for n, r in enumerate(rows, 1):
        what = f"第 {n} 行"
        if not isinstance(r, dict) or "to" not in r:
            raise MotionError(f"{what} 没写到哪里（to）")
        if extra := sorted(set(r) - {"to", "seconds", "speed", "hold"}):
            raise MotionError(f"{what} 有不认识的字段 {extra[0]!r}（认识的有：to、seconds、speed、hold）")
        to = now | pose(r["to"], what)
        if ("seconds" in r) == ("speed" in r):
            raise MotionError(f"{what} 要写用几秒（seconds）或者每秒几度（speed），写一样")
        for k in ("seconds", "speed", "hold"):
            if k in r and (not _number(r[k]) or r[k] < 0 or r[k] == 0 and k != "hold"):
                raise MotionError(f"{what} 的 {k} 要是一个大于零的数")
        most = max((abs(to[j] - now[j]) for j in drives), default=0.0)
        takes = float(r["seconds"]) if "seconds" in r else most / r["speed"]
        end = clock + takes
        if most and takes < LEAST_SECONDS:
            raise MotionError(f"{what} 转得太快：会动的一行至少要用 {LEAST_SECONDS:g} 秒")
        until = end + float(r.get("hold", 0.0))
        if until > MOST_SECONDS:
            raise MotionError(f"整段动作最多 {MOST_SECONDS:g} 秒，到第 {n} 行已经超了")
        out.append(Row(n, clock, end, until, arm.angles(now), arm.angles(to)))
        now, clock = to, until
    return Motion(source.get("name") or "动作", out, source, _load(source["load"], pkg) if "load" in source else None)


def _load(raw: Any, pkg: Package) -> strain.Load:
    if not isinstance(raw, dict) or "grams" not in raw:
        raise MotionError("load 要写 {grams 几克, on 拿在哪个件上, at 重心在哪}；空手写 {\"grams\": 0}")
    if extra := sorted(set(raw) - {"grams", "on", "at"}):
        raise MotionError(f"load 里有不认识的字段 {extra[0]!r}（认识的有：grams、on、at）")
    if "on" in raw and (not isinstance(raw["on"], str) or raw["on"] not in pkg.parts):
        raise MotionError(f"load 写着拿在 {raw['on']!r} 上，可是没有这个件")
    at = raw.get("at")
    if at is not None and (not isinstance(at, list) or len(at) != 3 or not all(map(_number, at))):
        raise MotionError("load 的 at 要写成三个数 [x, y, z]：重心在画的样子里的坐标")
    try:
        grams = Dim(0.0, "drawing") if _number(raw["grams"]) and raw["grams"] == 0 else parse_dim(raw["grams"], "load.grams")
    except PackageError as exc:
        raise MotionError(str(exc)) from exc
    return strain.Load(grams, raw.get("on"), None if at is None else tuple(map(float, at)))


# ---------------------------------------------------------------- limits

def _item(id_: str, title: str, status: str, summary: str, details: dict | None = None, low: bool = False) -> dict:
    return {"id": f"motion.{id_}", "title": title, "status": status, "status_zh": STATUS_ZH[status],
            "category_zh": CATEGORY_ZH[LOW] if low and status == FAIL else None, "summary": ("未查：" if status == UNCHECKED else "") + summary, "details": details or {}}


def _deg(v: float) -> str:
    return f"{round(v, 1) + 0.0:g}"


def limits(arm: Linkage, rows: list[Row]) -> dict:
    over, asked = [], [(0, rows[0].angles), *((r.n, r.to) for r in rows)]
    moving = {j for r in rows for j in r.to if r.to[j] != r.angles[j]}
    for n, angles in asked:
        for j, v in arm.beyond(angles):
            over.append({"row": n, "joint": j.id, "label": j.label, "asked": v, "limits": list(j.limits)})
    said = [f"{'开始的姿势' if o['row'] == 0 else '第 %d 行' % o['row']}里{one_line(o['label'])}要到 {_deg(o['asked'])} 度，限位是 {_deg(o['limits'][0])} 到 {_deg(o['limits'][1])}" for o in over]
    unsaid = [j.label for j in arm.joints.values() if j.id in moving and j.limits is None and not (j.follows and arm.joints[j.follows[0]].limits)]
    title = "超没超限位"
    if over:
        return _item("limits", title, FAIL, "；".join(said[:SHOWN]) + (f"；还有 {len(said) - SHOWN} 处" if len(said) > SHOWN else ""), {"over": over})
    if unsaid:
        return _item("limits", title, UNCHECKED, f"没写限位的关节：{'、'.join(map(one_line, unsaid))}", {"without": unsaid})
    return _item("limits", title, PASS, "每一行都在限位以内")


def within(arm: Linkage, stretches: list[Stretch]) -> tuple[list[Stretch], float | None]:
    """The motion up to where the first joint would leave its limits, and when that is: what comes after does not happen."""
    out: list[Stretch] = []
    for s in stretches:
        if arm.beyond(s.angles):
            return out, s.start
        out_at = 1.0
        for j in arm.joints.values():
            v, w = s.angles[j.id], s.to[j.id]
            if j.limits and arm.beyond(s.to) and w != v and not j.limits[0] - 1e-9 <= w <= j.limits[1] + 1e-9:
                out_at = min(out_at, ((j.limits[1] if w > v else j.limits[0]) - v) / (w - v))
        if out_at < 1.0:
            t = s.start + (s.end - s.start) * max(0.0, out_at)
            return (out + [replace(s, end=t, to=s.at(t))], t) if t - s.start > 1e-6 else (out, s.start)
        out.append(s)
    return out, None


def servos(pkg: Package, arm: Linkage, rows: list[Row]) -> list[dict]:
    """Whether the servo turns that far, and that fast without a load. Only for joints that say which one they have."""
    out = []
    for key, title, unit in (("travel", "舵机转不转得到", "度"), ("speed", "舵机跟不跟得上（空载）", "度每秒")):
        bad, open_, some = [], [], False
        for j in arm.joints.values():
            angles = [rows[0].angles[j.id], *(r.to[j.id] for r in rows)]
            fast = max((abs(r.to[j.id] - r.angles[j.id]) / (r.end - r.start) for r in rows if r.end > r.start), default=0.0)
            need = max(angles) - min(angles) if key == "travel" else fast
            if j.servo is None or need == 0:
                continue
            some, spec, name = True, pkg.standard[j.servo], one_line(j.label)
            raw = [spec["travel_deg"]] if "travel_deg" in spec and key == "travel" else [v for u, v in spec.get("speed_dps", {}).items() if pkg.volts in (None, u)] if key == "speed" else []
            dims = [parse_dim(r, key) for r in raw]
            if not dims:
                open_.append(f"{name}的舵机没写{'行程' if key == 'travel' else '转速' if pkg.volts is None else f'{pkg.volts} V 的转速'}")
            elif need > max(d.hi for d in dims) + 1e-9 and all(d.trusted for d in dims):
                bad.append(f"{name}要 {_deg(need)} {unit}，舵机最多 {_deg(max(d.hi for d in dims))}")
            elif need > min(d.lo for d in dims) + 1e-9 or not all(d.trusted for d in dims):
                open_.append(f"{name}要 {_deg(need)} {unit}，舵机的数" + ("是估的，没写范围" if not all(d.trusted for d in dims) else f"最低只到 {_deg(min(d.lo for d in dims))}" + ("，没写用几伏" if len(dims) > 1 else "")))
        if some:
            out.append(_item(key, title, FAIL if bad else UNCHECKED if open_ else PASS, "；".join(bad or open_) or "都在舵机的范围里"))
    return out


# ---------------------------------------------------------------- clear all the way

@dataclass
class _Look:
    """One pair of links, and one class of how far their models are to be trusted."""
    pair: Pair
    rough: str | None           # None: both sides are drawn as they are; "schematic" or "envelope": at least one is not
    seen: dict = field(default_factory=dict)        # {what its joints did: what came of it}


@dataclass
class _Result:
    hits: list[tuple[int, Found, _Look]] = field(default_factory=list)          # (run, where, of what)
    near: list[tuple[int, Found, _Look]] = field(default_factory=list)
    open: list[tuple[int, int, float, float, tuple[str, str]]] = field(default_factory=list)      # (run, row, from, to, parts)
    late: tuple[int, int] | None = None                                         # (run, row) at which the time was up
    drawn: set[tuple[int, str, str]] = field(default_factory=set)               # (run, two parts that overlap as drawn and where it starts)


def _again(arm: Linkage, link: str | None, f: Found, s: Stretch) -> Found:
    """What was found when these joints did the same in another pose of the rest: the place goes along with the link."""
    now = s.at(f.time)
    was, there = arm.place(f.angles)[link], arm.place(now)[link]
    point = None if f.point is None else tuple(turning.apply(there @ np.linalg.inv(was), np.array([f.point]))[0])
    return replace(f, row=s.row, angles=now, point=point, clear=None if f.clear_time is None else s.at(f.clear_time))


def part_of(name: str) -> str:
    return name.partition(TEETH)[0]


class Clear:
    """What is prepared once for a package, whatever it does then."""

    def __init__(self, pkg: Package, arm: Linkage, gap: float):
        self.pkg, self.arm, self.gap = pkg, arm, gap
        self.bad = [n for n, p in pkg.parts.items() if not p.usable]
        self.meshed: list[set[str]] = []                # pairs of gears whose teeth are not looked at against each other
        self.teeth = self._teeth()
        self.torn: list[tuple[str, str]] = []           # a pin and its hole that part when the joints turn as described
        self.looks: list[_Look] = []
        self.sides = sides = {}                         # {(link, model): (its parts, their skin)}
        for link, names in arm.links.items():
            for model in ("exact", "envelope", "schematic"):
                shapes, drawn = {}, {}
                for n in names:
                    if n in self.bad or pkg.parts[n].model != model:
                        continue
                    mine = self.teeth.get(n) or {n: pkg.parts[n].shape}
                    try:
                        drawn |= {k: turning.draw(v) for k, v in mine.items()}
                    except ValueError:
                        self.bad.append(n)
                        continue
                    shapes |= mine
                if shapes:
                    sides[link, model] = shapes, skin(shapes, drawn)
        for a, b in itertools.combinations(arm.links, 2):
            rel = between(arm, a, b)
            for m, n in itertools.product(("exact", "envelope", "schematic"), repeat=2):
                if (a, m) not in sides or (b, n) not in sides:
                    continue
                (sa, ka), (sb, kb) = sides[a, m], sides[b, n]
                rough = "schematic" if "schematic" in (m, n) else "envelope" if "envelope" in (m, n) else None
                away = [(x, y) for pair in self.meshed for x, y in itertools.product(sa, sb) if {x, y} == pair]
                if torn := self._torn(rel, ka, kb):
                    self.torn += torn
                    away += torn
                # the real part is smaller than an envelope, so what is measured is the least it can be: enough when it is as much as is proved elsewhere
                limit = turning.ROUGH_NEAR + gap if rough == "schematic" else gap if rough is None else max(0.0, gap - turning.SHARP)
                pair = Pair(arm, rel, sa, sb, (ka, kb), limit, away)
                pair.strict = rough == "schematic"
                self.looks.append(_Look(pair.as_drawn(self._overlap(pair, arm.angles({}))), rough))
        self.lost = self._lost()

    def _teeth(self) -> dict[str, dict[str, bd.Shape]]:
        """{gear: {its name: all but the teeth, the same with TEETH and a number: a round of teeth}}, where the models bear out that it is one.
        How teeth go past teeth is not looked at; everything else of both is."""
        rims: dict[str, list[bd.Shape]] = {}
        pairs = []
        for g in self.pkg.gears:
            if not (pieces := meshing(self.pkg, g)):
                continue
            for w in (g["a"], g["b"]):
                p, d = axis_line(self.pkg, w)
                plane = bd.Plane(origin=p, z_dir=d)
                box = geom.to_local(plane, pieces[w["part"]]).bounding_box()
                rims.setdefault(w["part"], []).append(plane.from_local_coords(geom.cylinder_z(g["module"] * (w["teeth"] / 2 + g["addendum_coef"]) + TIP_TOL, box.min.Z, box.max.Z)))
            pairs.append([(w["part"], len(rims[w["part"]]) - 1) for w in (g["a"], g["b"])])
        out: dict[str, dict[str, bd.Shape]] = {}
        ring: dict[tuple[str, int], str] = {}               # which round of teeth of a wheel a pair is about
        for n, mine in rims.items():
            rounds: list[tuple[list[int], bd.Shape]] = []
            for k, rim in enumerate(mine):                  # a wheel between two others has the same one for both, a double wheel has two
                same = [r for r in rounds if geom.common_volume(r[1], rim)[0] > 0]
                rounds = [r for r in rounds if not any(r is x for x in same)]
                rounds.append(([k, *(i for r in same for i in r[0])], rim.fuse(*(r[1] for r in same)) if same else rim))
            shape = rest = self.pkg.parts[n].shape
            cut = {}
            for m, (which, rim) in enumerate(rounds):
                cut[f"{n}{TEETH}{m}"], rest = bd.Compound((shape & rim).solids()), bd.Compound((rest - rim).solids())
                ring |= {(n, k): f"{n}{TEETH}{m}" for k in which}
            if not all(c.solids() for c in cut.values()) or abs(sum(c.volume for c in (*cut.values(), rest)) - shape.volume) > 1e-3 * shape.volume:
                self.bad.append(n)              # the kernel could not cut it: nothing can be said of it
                continue
            out[n] = cut | ({n: rest} if rest.solids() else {})
        self.meshed = [{ring[a], ring[b]} for a, b in pairs]
        return out

    def _lost(self) -> list[str]:
        """Parts that no joint moves, that touch what moves, and that nothing holds to a part a joint sits on: they may go along,
        and nobody said so. `fixed` in the package says so."""
        still = [n for n in self.arm.links[None] if n not in self.bad]
        near = lambda n, m: geom.closer_than(self.pkg.parts[n].shape, self.pkg.parts[m].shape, ATTACHED)            # noqa: E731
        held = [n for n in still if n in self.pkg.fixed or n in {j.base for j in self.arm.joints.values()}]
        left = [n for n in still if n not in held]
        while held:
            n = held.pop()
            on = [m for m in left if near(n, m)]
            held += on
            left = [m for m in left if m not in on]
        moved = [n for link, names in self.arm.links.items() if link is not None for n in names if n not in self.bad]
        out = [n for n in left if any(near(n, m) for m in moved)]
        for n in out:                           # and what hangs on those
            out += [m for m in left if m not in out and near(n, m)]
        return out

    def _torn(self, rel: Between, a: turning.Skin, b: turning.Skin) -> list[tuple[str, str]]:
        """Links that close a ring are only said to follow. Does the pin at the end of one stay in the hole of the other?"""
        joints = [self.arm.joints[j] for j in (*rel.of_a, *rel.of_b)]
        if len(joints) < 2 or not any(j.follows for j in joints):
            return []
        out, leads = [], sorted({j.follows[0] if j.follows else j.id for j in joints})
        for n, m, line in turning.pinned(a, b):
            for turn in (-17.0, 11.0, 29.0):
                place = self.arm.place(self.arm.angles({j: self.arm.joints[j].drawn + turn for j in leads}))
                if abs(turning.apply(place[rel.a], line) - turning.apply(place[rel.b], line)).max() > 0.01:
                    out.append((n, m))
                    break
        return out

    def _overlap(self, pair: Pair, angles) -> list[tuple[str, str]]:
        """Parts of the two links that have some of their volume in common then."""
        close = set(pair.touching(angles)) | set(pair.boxed(angles))
        return sorted(p for p in close if p not in pair.ignored and pair.common(angles, p) is not None)

    def run(self, runs: list[list[Stretch]], until: float) -> _Result:
        """Every run starts afresh from its first pose; a pair that met in a run is not followed further in it."""
        out, home = _Result(), self.arm.angles({})
        for look in self.looks:
            look.seen.clear()
        for r, stretches in enumerate(runs):
            if not stretches:
                continue
            first = stretches[0]
            begin = Stretch(first.row, first.start, first.start, first.angles, first.angles)
            now: dict[int, Pair] = {}
            ended: set[int] = set()
            for s in (begin, *(s for s in stretches if s.end > s.start)):
                for k, look in enumerate(self.looks):
                    on = (*look.pair.rel.of_a, *look.pair.rel.of_b)
                    moves = lambda t: any(t.angles[j] != t.to[j] for j in on)           # noqa: B023, E731
                    ever = any(map(moves, stretches))
                    if k in ended or s is not begin and not moves(s) or s is begin and not ever and all(s.angles[j] == home[j] for j in on):
                        continue
                    pair = look.pair
                    try:
                        if time.monotonic() > until:
                            raise Late
                        if s is begin:
                            over = self._overlap(pair, s.angles)
                            if stuck := [p for p in over if p in pair.over]:       # as drawn and here: a thread, a press fit, or a mistake that the check of the assembly finds
                                out.drawn |= {(r, part_of(x), part_of(y)) for x, y in stuck}
                                now[k] = pair = pair.without(stuck)
                            if new := [p for p in over if p not in pair.over]:
                                out.hits.append((r, Found(new[0], s.row, s.start, s.angles, 0.0, tuple(pair.common(s.angles, new[0]))), look))
                                ended.add(k)
                                continue
                        pair = now.get(k, pair)
                        key = (s.end > s.start, k in now, *((s.angles[j], s.to[j]) for j in on))
                        if key in look.seen and len(runs) == 1:
                            continue            # it did so before, and the first time is what is asked for
                        seen = look.seen[key] if key in look.seen else follow(pair, s, until, pair.gap)
                    except Late:
                        out.late = r, s.row
                        return out
                    look.seen[key] = seen
                    if seen.hit:
                        out.hits.append((r, _again(self.arm, look.pair.rel.b, seen.hit, s), look))
                        ended.add(k)
                    elif seen.near:
                        out.near.append((r, _again(self.arm, look.pair.rel.b, seen.near, s), look))
                    out.open += [(r, s.row, lo, hi, names) for lo, hi, names in seen.open if not seen.hit or hi < seen.hit.clear_time]
        return out


# ---------------------------------------------------------------- the report

def fingerprint(pkg: Package, motion: Any) -> str:
    """The same joints, the same motion, the same parts and the same engine: the same result."""
    said = {"engine": __version__, "rules": RULES, "motion": motion, "gap": min_gap(pkg), "servos": {j.servo: pkg.standard[j.servo] for j in pkg.joints if j.servo},
            "weights": {n: [pkg.data["parts"][n].get(k) for k in ("mass_g", "density_gcm3")] + [pkg.standard.get(p.spec, {}).get("mass_g")] for n, p in pkg.parts.items()}, "share": strain.share(pkg),
            **{k: pkg.data.get(k) for k in ("joints", "gears", "poses", "fixed", "up", "volts", "wires")}, "parts": {n: [p.sha256_found, p.model] for n, p in pkg.parts.items()}}
    return "m-" + hashlib.sha256(canonical(said)).hexdigest()[:16]


def min_gap(pkg: Package) -> float:
    return float((pkg.data.get("rules") or {}).get("motion_min_gap", GAP))


def check(pkg: Package, motion: dict | Path | str, patience: float = PATIENCE, prepared: Clear | None = None) -> dict:
    """What comes of a motion. `prepared`: Clear(pkg, ...) from before, for several motions of one package."""
    arm = _arm(pkg)
    m = read(motion, pkg, arm)
    stretches = [Stretch(r.n, r.start, r.end, r.angles, r.to) for r in m.rows if r.end > r.start]
    stretches, over = within(arm, stretches or [Stretch(1, 0.0, 0.0, m.rows[0].angles, m.rows[0].angles)])
    if not stretches and not arm.beyond(m.rows[0].angles):         # it begins at a limit and goes on from there
        stretches = [Stretch(m.rows[0].n, 0.0, 0.0, m.rows[0].angles, m.rows[0].angles)]
    until = time.monotonic() + patience
    clear, found = None, None
    if stretches:
        clear = prepared or Clear(pkg, arm, min_gap(pkg))
        found = clear.run([stretches], until)
        items = [*_clear_items(clear, found, [stretches], until, None, over), *_gear_items(pkg, arm, [stretches])]
    else:
        items = [_item(k, title, UNCHECKED, "开始的姿势就超了限位，没查") for k, title in (("clear", CLEAR), ("gap", ROOM.format(min_gap(pkg))))]
    # the time may also have run out later, over how much further it could go: then that is not said
    done = not stretches or found.late is None and time.monotonic() < until
    more, late = strain.strain(pkg, arm, m.load, stretches, over, clear, until)
    items = [limits(arm, m.rows), *servos(pkg, arm, m.rows), *items, *(_item(*i) for i in more)]
    return _report(pkg, m.name, m.raw, m.seconds, items, None, done and not late)


def sweep(pkg: Package, patience: float = SWEEP_PATIENCE) -> dict:
    """Every joint that has limits by itself, from each pose on to both ends; the others stay as they are in the pose."""
    arm = _arm(pkg)
    poses = {"画的样子": {}, **pkg.poses}
    runs, said, without, cut, past = [], [], [], [], {}
    for name, pose in poses.items():
        at = arm.angles(pose)
        for j in arm.joints.values():
            if j.follows:
                continue
            if j.limits is None:
                without += [j.label] if name == "画的样子" else []
                continue
            for end in j.limits:
                to = arm.angles({k: v for k, v in at.items() if not arm.joints[k].follows} | {j.id: end})
                if to == at:
                    continue
                way, over = within(arm, [Stretch(1, 0.0, abs(end - at[j.id]) / SWEEP_SPEED, at, to)])
                runs.append(way)
                said.append({"pose": name, "joint": j.id, "label": j.label, "from": at[j.id], "to": end})
                cut.append(over is not None)
                if over is not None:
                    bad = arm.beyond(at) or [(k, v) for k, v in arm.beyond(to)]
                    past |= {f"姿势「{one_line(name)}」里" + "、".join(f"{one_line(k.label)}是 {_deg(v)} 度，限位是 {_deg(k.limits[0])} 到 {_deg(k.limits[1])}" for k, v in bad): None} if arm.beyond(at) else {
                        f"{one_line(j.label)}还没到 {_deg(end)} 度，跟着转的" + "、".join(f"{one_line(k.label)}就过了限位（要到 {_deg(v)} 度）" for k, v in bad): None}
    if not runs:
        raise MotionError("没有一个关节写了限位，不知道转到哪里算到头")
    until = time.monotonic() + patience
    clear = Clear(pkg, arm, min_gap(pkg))
    found = clear.run(runs, until)
    title = "超没超限位"
    items = [_item("limits", title, FAIL, "；".join(past) + "。那以后没查", {"over": list(past)}) if past else
             _item("limits", title, UNCHECKED, f"没写限位、没有转的关节：{'、'.join(map(one_line, without))}", {"without": without}) if without else
             _item("limits", title, PASS, "只在限位以内转")]
    if not any(runs):
        items += [_item(k, t, UNCHECKED, "没有一个姿势在限位以内，没查") for k, t in (("clear", CLEAR), ("gap", ROOM.format(clear.gap)))]
    else:
        items += [*_clear_items(clear, found, runs, until, said, cut=[w for w, c in zip(said, cut) if c]), *_gear_items(pkg, arm, runs)]
    done = found.late is None and time.monotonic() < until          # as in `check`
    ways = [w | _way(clear, found, r, runs[r], w["joint"], cut[r]) for r, w in enumerate(said)]
    return _report(pkg, "体检", {"sweep": True}, sum(s.end for r in runs for s in r), items, ways, done)


def _way(clear: Clear, found: _Result, r: int, way: list[Stretch], joint: str, cut: bool) -> dict:
    """How far one joint can go in one run, and how sure that is. `clear_to` is only given where nothing at all was left out up to there."""
    if not way or found.late is not None and r >= found.late[0]:
        return {"status": UNCHECKED, "clear_to": None}
    hits = [f for k, f, look in found.hits if k == r and look.rough is None]
    # from when on something is not known; 0 for what is not known at all
    doubts = [0.0] if clear.bad or clear.lost or clear.torn or any(k == r for k, *_ in found.drawn) else []
    doubts += [lo for k, _, lo, _, _ in found.open if k == r]
    doubts += [0.0 for k, f, look in found.near if k == r and look.rough == "schematic" and f.apart < turning.ROUGH_NEAR]
    doubts += [f.clear_time or 0.0 for k, f, look in found.hits if k == r and look.rough]
    end = min([way[0].end, *(f.clear_time or 0.0 for f in hits), *doubts])
    met = min((f.time for f in hits), default=None)
    status = FAIL if hits else UNCHECKED if doubts or cut else PASS
    return {"status": status, "clear_to": None if status == UNCHECKED or doubts and end < min(f.clear_time or 0.0 for f in hits) or met == 0 else way[0].at(end)[joint]}


def _arm(pkg: Package) -> Linkage:
    if not pkg.joints:
        raise MotionError("这个装配包没有写关节（joints），没有东西会动")
    return Linkage(pkg.joints, pkg.parts)


def _gear_items(pkg: Package, arm: Linkage, runs: list[list[Stretch]]) -> list[dict]:
    out = []
    for g in pkg.gears:
        a, b = (arm.link_of[g[k]["part"]] for k in "ab")
        if a == b:
            continue
        rel = between(arm, a, b)
        if any(s.angles[j] != s.to[j] for run in runs for s in run for j in (*rel.of_a, *rel.of_b)):
            out.append(_item(f"gear.{g['id']}", "齿轮转起来齿和齿碰不碰", UNCHECKED, f"{one_line(pkg.parts[g['a']['part']].label)}和{one_line(pkg.parts[g['b']['part']].label)}的齿面还不会查", {"gear": g["id"]}))
    return out


def _clear_items(clear: Clear, found: _Result, runs, until: float, said: list[dict] | None, over: float | None = None, cut: list[dict] = ()) -> list[dict]:
    pkg, arm = clear.pkg, clear.arm
    label = lambda n: one_line(pkg.parts[part_of(n)].label)            # noqa: E731

    def where(r: int, f: Found) -> str:
        """Which row, when, and how the joints that move there stand."""
        s = next((s for s in runs[r] if s.row == f.row), runs[r][0])
        turning_ = [j for j in arm.joints.values() if s.angles[j.id] != s.to[j.id] and not j.follows]
        at = "，".join(f"{one_line(j.label)} {_deg(f.angles[j.id])} 度" for j in turning_)
        if said is not None:
            return f"从「{one_line(said[r]['pose'])}」单独转{one_line(said[r]['label'])}，到 {_deg(f.angles[said[r]['joint']])} 度"
        return f"第 {f.row} 行第 {f.time:.2f} 秒" + (f"（{at}）" if at else "")

    def row(r: int, f: Found) -> dict:
        place = arm.place(f.angles)
        names = [part_of(n) for n in f.parts]
        return {"row": f.row, "seconds": round(f.time, 3), "angles": {k: round(v, 3) for k, v in f.angles.items()}, "parts": names,
                "point": None if f.point is None else [round(float(v), 3) for v in f.point], "matrices": {n: place[arm.link_of[n]][:3].tolist() for n in names},
                **({"from": said[r]["pose"], "joint": said[r]["joint"]} if said is not None else {})}
    hits = sorted(((r, f) for r, f, look in found.hits if look.rough is None), key=lambda x: (x[0], x[1].time))
    first = {}
    for r, f in hits:
        first.setdefault(r, f.time)
    late_ = lambda r, t: r in first and t > first[r]            # noqa: E731  once they have met, what would come next does not come
    # what keeps both answers open
    why = []
    if clear.bad:
        why.append("读不了、画不准的件没算进去：" + "、".join(label(n) for n in clear.bad))
    if clear.lost:
        why.append("不知道跟谁走的件（哪个关节都没写它，它又只挨着会动的件）：" + "、".join(label(n) for n in clear.lost))
    if clear.torn:
        why.append("转起来销和孔对不上，多半是跟着转的关节（follows）写得不对：" + "、".join(f"{label(a)}和{label(b)}" for a, b in dict.fromkeys((part_of(a), part_of(b)) for a, b in clear.torn)))
    if found.drawn:
        why.append("画的样子就叠在一起的，没法查：" + "、".join(f"{label(a)}和{label(b)}" for a, b in sorted({(a, b) for _, a, b in found.drawn})))
    rough_hits = [(r, f, look) for r, f, look in found.hits if look.rough and not late_(r, f.time)]
    why += [f"{where(r, f)}，{label(f.parts[0])}会碰到{label(f.parts[1])}，可是有一个的模型不准，要对实物" for r, f, _ in rough_hits[:SHOWN]]
    why += [f"{where(r, f)}，{label(f.parts[0])}离{label(f.parts[1])}只有 {f.apart:.2f}，有一个是示意模型，可能差 {turning.ROUGH_NEAR:g} mm" for r, f in
            sorted({tuple(sorted(map(part_of, f.parts))): (r, f) for r, f, look in sorted(found.near, key=lambda x: -x[1].apart) if look.rough == "schematic" and f.apart < turning.ROUGH_NEAR and not late_(r, f.time)}.values(),
                   key=lambda x: x[1].apart)[:SHOWN]]
    seen_open = {}
    for r, n, lo, hi, names in found.open:
        if late_(r, lo):
            continue
        k = (r, n, tuple(map(part_of, names)))
        a, b = seen_open.get(k, (lo, hi))
        seen_open[k] = min(a, lo), max(b, hi)

    def span(r: int, n: int, lo: float, hi: float) -> str:
        if said is None:
            return f"第 {n} 行第 {lo:.2f} 到 {hi:.2f} 秒"
        j = said[r]["joint"]
        return f"从「{one_line(said[r]['pose'])}」单独转{one_line(said[r]['label'])}，{_deg(runs[r][0].at(lo)[j])} 到 {_deg(runs[r][0].at(hi)[j])} 度"
    why += [f"{span(r, n, lo, hi)}，{label(names[0])}和{label(names[1])}贴得太近，分不清碰没碰" for (r, n, names), (lo, hi) in list(seen_open.items())[:SHOWN]]
    why += [f"贴得太近的还有 {len(seen_open) - SHOWN} 处"] if len(seen_open) > SHOWN else []
    if cut:
        why.append("有几段超了限位，那以后没查：" + "、".join(f"从「{one_line(w['pose'])}」转{one_line(w['label'])}到 {_deg(w['to'])} 度" for w in cut[:SHOWN]) + (f"，还有 {len(cut) - SHOWN} 段" if len(cut) > SHOWN else ""))
    if over is not None:
        why.append(f"第 {over:.2f} 秒起有关节超了限位，那以后没查")
    if found.late is not None:
        r, n = found.late
        # inside a row one pair of links is followed after the other, so what is sure for all of them ends where the row starts
        done = next(s.start for s in runs[r] if s.row == n)
        why.append(f"时间到了没查完：只查到「{one_line(said[r]['pose'])}」单独转{one_line(said[r]['label'])}之前" if said is not None else f"时间到了没查完：只查完前 {done:.2f} 秒")
    details = {"open": [{"row": n, "seconds": [round(lo, 3), round(hi, 3)], "parts": list(names), **({"from": said[r]["pose"], "joint": said[r]["joint"]} if said is not None else {})} for (r, n, names), (lo, hi) in seen_open.items()],
               "rough": [row(r, f) for r, f, _ in rough_hits],
               # the same again for a page, which has its own words for them
               **({"lost": list(clear.lost)} if clear.lost else {}),
               **({"torn": [list(x) for x in dict.fromkeys((part_of(a), part_of(b)) for a, b in clear.torn)]} if clear.torn else {}),
               **({"until": round(done, 3)} if found.late is not None and said is None else {})}
    title = CLEAR
    out = []
    if hits:
        rows = []
        for r, f in hits:
            one = row(r, f)
            if f.clear is not None:
                one["clear"] = {"seconds": round(f.clear_time, 3), "angles": {k: round(v, 3) for k, v in f.clear.items()}}
            rows.append(one)
        lines = []
        for r, f in hits[:SHOWN]:
            text = f"{where(r, f)}，{label(f.parts[0])}碰到{label(f.parts[1])}"
            back = [f"{one_line(j.label)} {_deg(f.clear[j.id])} 度" for j in arm.joints.values() if f.clear and not j.follows and abs(f.clear[j.id] - f.angles[j.id]) > 1e-9]
            lines.append(text + (f"，这两个件在{'、'.join(back)}之前不碰" if back else "，一开始就碰着"))
        out.append(_item("clear", title, FAIL, "；".join(lines) + (f"；还有 {len(hits) - SHOWN} 处" if len(hits) > SHOWN else "") + (f"。另外没查清：{'；'.join(why)}" if why else ""), {"hits": rows, "unknowns": why, **details}))
    elif why:
        out.append(_item("clear", title, UNCHECKED, "；".join(why), {"unknowns": why, **details}))
    else:
        out.append(_item("clear", title, PASS, "整段都证明不碰，不是隔几度看一眼"))
    if not clear.gap:
        return out
    near: dict[tuple, tuple[int, Found]] = {}
    unsure = []
    for r, f, look in sorted(found.near, key=lambda x: x[1].apart):
        k = tuple(sorted(map(part_of, f.parts)))
        if late_(r, f.time):
            continue
        if look.rough:
            unsure += [(r, f)] if k not in {tuple(sorted(map(part_of, g.parts))) for _, g in unsure} else []
        elif f.apart < clear.gap - 1e-6 and k not in near:
            near[k] = r, f
    title = ROOM.format(clear.gap)
    why_gap = [f"{where(r, f)}，{label(f.parts[0])}离{label(f.parts[1])}按模型是 {f.apart:.2f}，可是有一个的模型不准，真的可能不够" for r, f in unsure]
    if near:
        rows, lines = [], []
        for n, (r, f) in enumerate(near.values()):
            on = _onward(clear, f, next(s for s in runs[r] if s.row == f.row) if f.row else runs[r][0], until) if n < SHOWN else {}
            rows.append(row(r, f) | {"apart": round(f.apart, 3), "onward": {j: v and v[0] for j, v in on.items()}, "onward_parts": {j: v[1] for j, v in on.items() if v}})
            if n < SHOWN:
                lines.append(f"{where(r, f)}，{label(f.parts[0])}离{label(f.parts[1])}最近，只有 {f.apart:.2f}" + "".join(f"，{one_line(arm.joints[j].label)}再多转 {_deg(v[0])} 度就碰" + ("" if set(v[1]) == set(map(part_of, f.parts)) else f"（{'和'.join(map(label, v[1]))}）") for j, v in on.items() if v))
        out.append(_item("gap", title, FAIL, "；".join(lines) + (f"；还有 {len(near) - SHOWN} 处" if len(near) > SHOWN else ""), {"near": rows, "unknowns": why_gap}, low=True))
    elif why or why_gap:
        out.append(_item("gap", title, UNCHECKED, "；".join([*why_gap[:SHOWN], *(["碰不碰还没查清"] if why else [])]), {"unknowns": [*why_gap, *why]}))
    elif hits:
        out.append(_item("gap", title, UNCHECKED, "先把碰的地方改好"))
    else:
        out.append(_item("gap", title, PASS, f"整段最近也有 {clear.gap - turning.SHARP:g} 以上；画的时候就有的小缝，转起来没有再小 {turning.SHARP:g} 的不算"))
    return out


def _onward(clear: Clear, f: Found, s: Stretch, until: float) -> dict[str, tuple[float, list[str]] | None]:
    """{joint that moves there: how many degrees further something of the same two links meets, and what}, None when nothing does within ONWARD."""
    look = next(x for x in clear.looks if set(f.parts) <= x.pair.shapes.keys() and x.rough is None)
    pair = look.pair.without(clear._overlap(look.pair, f.angles))          # what is drawn through each other says nothing
    out: dict[str, tuple[float, list[str]] | None] = {}
    for j in dict.fromkeys((clear.arm.joints[k].follows or (k,))[0] for k in (*look.pair.rel.of_a, *look.pair.rel.of_b)):
        way = s.to[j] - s.angles[j]
        if not way:
            continue
        free = {k: v for k, v in f.angles.items() if not clear.arm.joints[k].follows}
        to = clear.arm.angles(free | {j: free[j] + math.copysign(ONWARD, way)})
        try:
            hit = follow(pair, Stretch(0, 0.0, ONWARD, f.angles, to), until, 0.0).hit
        except Late:
            continue
        out[j] = (round(hit.time, 2), [part_of(n) for n in hit.parts]) if hit else None
    return out


def _report(pkg: Package, name: str, raw: dict, seconds: float, items: list[dict], ways: list[dict] | None, complete: bool = True) -> dict:
    n = {s: sum(i["status"] == s for i in items) for s in (PASS, FAIL, UNCHECKED)}
    overall = FAIL if n[FAIL] else UNCHECKED if n[UNCHECKED] else PASS
    first = f"{one_line(name)}：{STATUS_ZH[overall]}。" + (f"{len(ways)} 段单独转" if ways is not None else f"一共 {seconds:.2f} 秒") + f"，不通过 {n[FAIL]}，未查 {n[UNCHECKED]}，通过 {n[PASS]}。"
    if ways is not None:
        first += "两个关节一起转的组合没查。"
        first += "线够不够长、舵机吃不吃力，体检里不算。"
    first += "起步急停的冲力、夹东西的力、线会不会被夹，都还不会查。"
    if (raw.get("load") or {}).get("grams"):
        first += "手上拿的东西会不会碰到别的，没查。"
    mark = {PASS: "通过", FAIL: "不通过", UNCHECKED: "未查"}
    lines = [first, *(f"- {i['category_zh'] or mark[i['status']]}｜{i['title']}：{i['summary'].removeprefix('未查：')}" for i in items)]
    if ways is not None:
        lines += [f"- {one_line(w['pose'])}，{one_line(w['label'])} {_deg(w['from'])} → {_deg(w['to'])} 度：" + ("没查清" if w["status"] == UNCHECKED else "一路不碰" if w["status"] == PASS else "会碰，到几度为止不碰没查清" if w["clear_to"] is None else f"到 {_deg(w['clear_to'])} 度为止不碰") for w in ways]
    return {"schema": REPORT, "key": fingerprint(pkg, raw), "versions": {"engine": __version__, "rules": RULES}, "package": {"name": pkg.name, "sha256": pkg.sha256}, "name": name,
            "seconds": round(seconds, 3), "overall": overall, "overall_zh": STATUS_ZH[overall], "complete": complete, "counts": n, "items": items, **({"ways": ways} if ways is not None else {}),
            "summary_zh": "\n".join(lines)}
