"""Putting a part, or a whole sub-assembly, where it goes: whether it is clear of the others there, and on the way.

The way is what the description says: straight along `path.dir`, from `approach_mm` away. In the frame used here it runs
towards local -Z. Everything is as it is drawn: a part that could be turned out of the way is not.
"""
from __future__ import annotations

import math
from functools import cached_property
from typing import Iterator

import build123d as bd
import numpy as np

from . import geom
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, design_limit, engine_limit, measured
from .package import Package, Step
from .rough import KIND_ZH, MODEL_SLACK

ROUTE_STEP = 0.5        # mm between the positions looked at on the way, besides those where edges come level
LEVEL = 0.01            # mm: heights at which edges come level are told apart to this
OUT_STEP = 2.0          # mm between the positions looked at beyond the start
CONTACT_TOL = 0.01      # mm: first contact is located to this resolution
SIDE_STEP = 1.0         # mm between the positions on the way at which the room to the sides is measured
SIDE_DIRS = 24          # directions tried around the way
SIDE_FINE = 0.25        # mm: something as thin as this is not jumped over when looking to the side
SIDE_TOL = 0.005        # mm: room to the side is found to this resolution
LOCATED_REACH = 2.0     # mm: looked this far for what a part is said to be located by


class Route:
    """What moves in a `place` or `join`, what stands there, and how they meet."""

    def __init__(self, pkg: Package, step: Step):
        self.pkg, self.step = pkg, step
        self.moving = pkg.carried(step)
        self.fixed = [n for n in pkg.installed_before(step.id) if n not in self.moving]
        self.way = step.raw.get("path")
        self.length = float(self.way["approach_mm"]) if self.way else 0.0
        self.plane = geom.axis_plane((0, 0, 0), self.way["dir"]) if self.way else bd.Plane.XY
        self.what = pkg.parts[step.part].label if step.part else f"{step.raw['sub']} 这一摊"

    @cached_property
    def shapes(self) -> dict[str, bd.Shape]:
        return {n: geom.to_local(self.plane, self.pkg.parts[n].shape) for n in (*self.moving, *self.fixed)}

    @cached_property
    def bodies(self) -> dict[str, geom.Body]:
        return {n: geom.body(s) for n, s in self.shapes.items()}

    @cached_property
    def _features(self) -> dict[str, np.ndarray]:
        return {}

    def level(self, m: str, f: str, reach: float) -> list[float]:
        """Where on the way an edge of the one comes level with an edge of the other next to it, and between those places.
        Whatever meets, or passes at the side, over a stretch shorter than the steps does so at one of these."""
        for n in (m, f):
            if n not in self._features:
                self._features[n] = geom.features(self.shapes[n])
        a, b = self._features[m], self._features[f]
        near = np.all([(a[:, None, i] <= b[None, :, i + 3] + reach) & (b[None, :, i] <= a[:, None, i + 3] + reach) for i in (0, 1)], axis=0)
        i, j = np.nonzero(near)
        at = np.unique(np.round(np.concatenate([b[j, q] - a[i, p] for p in (2, 5) for q in (2, 5)]) / LEVEL) * LEVEL)
        at = at[(at > 0) & (at < self.length)]
        between = (at[1:] + at[:-1]) / 2
        return [float(t) for t in (*at, *between[np.diff(at) < ROUTE_STEP])]

    def rough(self, *names: str) -> list[str]:
        return [n for n in names if self.pkg.parts[n].model != "exact"]

    def pieces(self, m: str, f: str, t: float) -> list[bd.Solid]:
        """What a moving part has in common with one that stands there, `t` before it is home."""
        return geom.common_pieces(self.bodies[f], self.bodies[m].shifted(0, 0, t))

    def pairs(self, t: float = 0.0) -> Iterator[tuple[str, str]]:
        for m in self.moving:
            at = self.bodies[m].shifted(0, 0, t)
            yield from ((m, f) for f in self.fixed if at.near(self.bodies[f]))

    def certain(self, m: str, f: str, pieces: list[bd.Solid], t: float) -> bool:
        """They meet in reality too: exact models, or deep enough inside those that are not."""
        for s in pieces if self.rough(m, f) else []:
            p = geom.inside_point(s)
            if all(geom.depth_inside(self.shapes[n], p if n == f else p - bd.Vector(0, 0, t)) > MODEL_SLACK for n in self.rough(m, f)):
                return True
        return bool(pieces) and not self.rough(m, f)

    def close(self, m: str, f: str) -> bool:
        """Nothing in common where they are drawn, but one is a sketch, and may be bigger."""
        return any(self.pkg.parts[n].model == "schematic" for n in (m, f)) and geom.closer_than(self.shapes[m], self.shapes[f], MODEL_SLACK)

    def label(self, name: str) -> str:
        p = self.pkg.parts[name]
        return p.label + (f"（{KIND_ZH[p.model]}）" if p.model != "exact" else "")

    @cached_property
    def at_home(self) -> tuple[list[tuple[str, str, list[bd.Solid]]], list[tuple[str, str, list[bd.Solid]]]]:
        """(pairs that surely overlap once it is home, pairs of which nobody can tell)."""
        sure, open_ = [], []
        for m in self.moving:
            for f in self.fixed:
                both = self.pieces(m, f, 0.0) if self.bodies[m].near(self.bodies[f]) else []
                if self.certain(m, f, both, 0.0):
                    sure.append((m, f, both))
                elif both or self.close(m, f):
                    open_.append((m, f, both))
        return sure, open_

    def world(self, p: bd.Vector) -> bd.Vector:
        return self.plane.from_local_coords(p)

    @cached_property
    def contacts(self) -> tuple[tuple | None, tuple | None]:
        """On the way: (the first contact as it is drawn, the first that is certain), each (still to go, moving, standing,
        what they have in common)."""
        if any(self.certain(m, f, self.pieces(m, f, self.length), self.length) for m, f in self.pairs(self.length)):
            low = min(self.bodies[m].box[0][2] for m in self.moving)        # it starts inside: from further out, clear of everything
            self.length = max(self.bodies[f].box[1][2] for f in self.fixed) - low + 1.0
        drawn = sure = None
        for m in self.moving:
            for f in self.fixed:
                d, c = self._meets(m, f, drawn[0] if drawn else -1.0, sure[0] if sure else -1.0)
                drawn, sure = d or drawn, c or sure
        return drawn, sure

    def _meets(self, m: str, f: str, drawn_at: float, sure_at: float) -> tuple[tuple | None, tuple | None]:
        """The first contact of two parts as they are drawn, and the first that is certain; None when it is not before those known."""
        me, it = self.bodies[m], self.bodies[f]
        if not all(me.box[0][i] <= it.box[1][i] and it.box[0][i] <= me.box[1][i] for i in (0, 1)):
            return None, None
        top = min(self.length, it.box[1][2] - me.box[0][2])
        n = max(1, math.ceil(self.length / ROUTE_STEP))
        times = {self.length, *(max(0.0, self.length - k * ROUTE_STEP) for k in range(n + 1)), *self.level(m, f, 0.0), *(t for t in (drawn_at, sure_at) if t >= 0)}
        drawn, looked, before = None, False, self.length
        for t in sorted(times, reverse=True):
            if t < sure_at:
                break
            if t <= top + 1e-6 and (both := self.pieces(m, f, t)):
                if not looked and t >= drawn_at:
                    first = self._first(m, f, t, before, False)
                    drawn = first if first[0] > drawn_at + CONTACT_TOL else None
                looked = True
                if self.certain(m, f, both, t):
                    hit = self._first(m, f, t, before, True)
                    return drawn, hit if hit[0] > sure_at + CONTACT_TOL else None
            before = t
        return drawn, None

    @cached_property
    def beyond(self) -> tuple[float, str, str] | None:
        """Further out than the way starts, on the same line: (how far out, moving, standing) of the first that is there."""
        best = None
        for m in self.moving:
            for f in self.fixed:
                me, it = self.bodies[m], self.bodies[f]
                if self.rough(m, f) or not all(me.box[0][i] <= it.box[1][i] and it.box[0][i] <= me.box[1][i] for i in (0, 1)):
                    continue
                t, end = self.length + OUT_STEP, it.box[1][2] - me.box[0][2]
                while t < min(end, best[0] if best else end):
                    if self.pieces(m, f, t):
                        best = (t, m, f)
                        break
                    t += OUT_STEP
        return best

    def _first(self, m: str, f: str, hi: float, lo: float, sure: bool) -> tuple:
        """`hi`: they meet with this much to go; `lo`: they did not yet, or it is where the way starts."""
        def meet(t):
            both = self.pieces(m, f, t)
            return both if both and (not sure or self.certain(m, f, both, t)) else []
        if lo == hi or meet(lo):
            return lo, m, f, meet(lo)
        while lo - hi > CONTACT_TOL:
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if meet(mid) else (mid, hi)
        return hi, m, f, meet(hi)

    def _side(self, m: str, f: str, t: float, d: float, angle: float) -> list[bd.Solid]:
        return geom.common_pieces(self.bodies[f], self.bodies[m].shifted(d * math.cos(angle), d * math.sin(angle), t))

    def room(self, m: str, f: str, reach: float, heights: list[float]) -> tuple[float, float, float] | None:
        """(least room to the side, where, at which angle) between two parts at some places on the way; None: more than
        `reach`. They must not meet at any of them."""
        best, (lo, hi), (a, b), known = None, self.bodies[m].box, self.bodies[f].box, []
        for t in heights:
            far = best[0] if best else reach
            if not (lo[2] + t < b[2] and a[2] < hi[2] + t and all(lo[i] - far < b[i] and a[i] < hi[i] + far for i in (0, 1))):
                continue
            if any(d - abs(t - u) >= far for u, d in known):       # it cannot have come nearer than it moved
                continue
            d, p, q = geom.nearest(self.shapes[m].moved(bd.Location((0, 0, t))), self.shapes[f])
            known.append((t, d))
            if d >= far:                    # there is at least as much room to the side as there is at all
                continue
            way = q - p
            if d > SIDE_TOL and abs(way.Z) < SIDE_TOL and self._side(m, f, t, d + 2 * SIDE_TOL, math.atan2(way.Y, way.X)):
                best = (d, t, math.atan2(way.Y, way.X))
                continue
            for k in range(SIDE_DIRS):      # nearest above or below: look around
                angle, c = 2 * math.pi * k / SIDE_DIRS, best[0] if best else reach
                while c > max(d, SIDE_TOL) and not self._side(m, f, t, c, angle):
                    c = c / 2 if c > SIDE_FINE else 0.0
                if c <= max(d, SIDE_TOL):
                    continue
                near = d
                while c - near > SIDE_TOL:
                    mid = (near + c) / 2
                    near, c = (near, mid) if self._side(m, f, t, mid, angle) else (mid, c)
                best = (near, t, angle)
        return best

    def heights(self, m: str, f: str, reach: float) -> list[float]:
        return sorted({*(min(self.length, k * SIDE_STEP) for k in range(math.ceil(self.length / SIDE_STEP) + 1)), *self.level(m, f, reach)})

    def sketches(self) -> list[tuple[str, str, list]]:
        """Pairs that do not meet on the way as they are drawn, but one is a sketch, and a bigger one might be in the way:
        too close at its side, or anywhere once home. To end up against what it is located by is what is meant."""
        by = self.step.raw.get("located_by", [])
        return [(m, f, []) for m in self.moving for f in self.fixed if "schematic" in (self.pkg.parts[m].model, self.pkg.parts[f].model)
                and (f not in by and self.close(m, f) or self.room(m, f, MODEL_SLACK, self.heights(m, f, MODEL_SLACK)))]

    def rides_on(self, m: str, f: str, t: float, reach: float) -> bool:
        """A pocket around the head of a screw, or a bore around a pin: that one part stops it on two opposite sides."""
        if not any(s.action == "insert" and (f in s.brings or m in s.brings) for s in self.pkg.steps):
            return False
        meets = [any(self._side(m, f, t, reach / c, 2 * math.pi * k / SIDE_DIRS) for c in (1, 2, 4)) for k in range(SIDE_DIRS)]
        return any(meets[k] and meets[k + SIDE_DIRS // 2] for k in range(SIDE_DIRS // 2))


def check_put(sess, step: Step) -> list[Item]:
    r = Route(sess.pkg, step)
    deps, sid = [*r.moving, *r.fixed], step.id
    out = []
    for key, title, fn in (("final_clear", "放到位后和已装件不重叠", _home_item), ("path", "放得进去吗：从外面放到位的路线", _path_item),
                           ("passage", "放进去的路上，旁边留的空够不够", _passage_item)):
        iid = f"{sid}.{key}"
        if key == "path" and not r.way:
            out.append(unchecked(iid, sid, title, "只看了放到位以后重不重叠，没查放进去的路线" + ("；写了 located_by，没写 path，用不上" if step.raw.get("located_by") else ""), deps))
        elif key != "passage" or r.way:
            out.append(guarded(iid, sid, title, deps, lambda: fn(r, iid, title, deps) if not (bad := _bad_parts(r.pkg, deps)) else unchecked(iid, sid, title, "；".join(bad), deps)))
    return out


def _doubts(r: Route, pairs) -> str:
    return "；".join(f"{r.label(m)} 和 {r.label(f)} " + ("按模型重叠" if both else f"离得不到 {MODEL_SLACK:g} mm") for m, f, both in pairs) + "，模型不准，要对实物"


def _home_item(r: Route, iid: str, title: str, deps: list[str]) -> Item:
    pkg, sid = r.pkg, r.step.id
    sure, open_ = r.at_home
    joint = r.step.action == "join"
    if sure:
        hits = [{"part": f, "volume_mm3": round(sum(abs(s.volume) for s in both), 4)} | ({"of": m} if joint else {}) for m, f, both in sure]
        names = "、".join((f"{pkg.parts[h['of']].label} 和 " if joint else "") + pkg.parts[h["part"]].label for h in hits)
        keys = [f"overlap.{h['part']}" + (f".{h['of']}" if joint else "") for h in hits]
        return failed(iid, sid, title, "overlap", f"到位后和 {names} 重叠" if not joint else f"到位后重叠：{names}", {"overlaps": hits}, deps, evidence=lambda: Evidence(
            [h["part"] for h in hits], [],
            [measured(k, f"和 {pkg.parts[h['part']].label} 重叠", h["volume_mm3"], "mm³") for h, k in zip(hits, keys)],
            [engine_limit("geom.VOLUME_EPS", of=k) | {"key": "volume_eps" + k.removeprefix("overlap")} for k in keys],
            [anchor(r.world(geom.inside_point(max(both, key=lambda s: abs(s.volume)))), f"和 {pkg.parts[f].label} 重叠 {volume(h['volume_mm3'])} mm³", f, k)
             for (_, f, both), h, k in zip(sure, hits, keys)]))
    if open_:
        return Item(iid, sid, title, UNCHECKED, f"未查：{_doubts(r, open_)}。别的件都不重叠", {"rough_models": [{"part": f, "of": m} for m, f, _ in open_]}, deps)
    return Item(iid, sid, title, PASS, f"{r.what} 放到位后不和已装件重叠", {}, deps)


def volume(v: float) -> str:
    return f"{v:.2f}" if v >= 0.01 else f"{v:.2g}"


def _path_item(r: Route, iid: str, title: str, deps: list[str]) -> Item:
    pkg, sid, asked = r.pkg, r.step.id, float(r.way["approach_mm"])
    first, sure = r.contacts
    details = {"travel_mm": round(r.length, 3), "approach_mm": asked, "sample_step_mm": ROUTE_STEP}

    def row(hit):
        t, m, f, both = hit
        return {"part": f, "of": m, "remaining_mm": round(t, 3), "volume_mm3": round(sum(abs(s.volume) for s in both), 5)}
    if first:
        details["first_contact"] = row(first)
    if sure:
        t, m, f, both = sure
        details["blocked_by"] = row(sure)
        before = f"还差 {first[0]:.2f} mm 时先碰到 {r.label(first[2])}，" if first is not sure and first[0] - t > CONTACT_TOL else ""
        start = f"（说明写从 {asked:g} mm 外开始，那里已经在别的件里，改从 {r.length:.0f} mm 外查起）" if r.length > asked else ""
        return failed(iid, sid, title, "blocked", f"{r.what} 放不进去：{before}离到位还差 {t:.2f} mm 时 {r.label(m)} 被 {r.label(f)} 挡住{start}", details, deps,
                      [advice("other_way", "换个方向放，或者先装它再装挡路的件", reprint=False)], ["只按画的姿态试：能转开、能掰开的件没有转开再试"],
                      lambda: Evidence([f], [], [measured("remaining", "离到位还差", t), measured("overlap", f"碰到 {pkg.parts[f].label} 时重叠", row(sure)["volume_mm3"], "mm³")],
                                       [computed_limit("remaining_allowed", "离到位还差", "<=", 0, "按说明要一路放到位", of="remaining"), engine_limit("geom.VOLUME_EPS", of="overlap")],
                                       [anchor(r.world(geom.inside_point(max(both, key=lambda s: abs(s.volume)))), f"{pkg.parts[m].label} 在这里碰到 {pkg.parts[f].label}", f, "remaining")]))
    vague = r.sketches()
    if first or vague:
        why = f"离到位还差 {first[0]:.2f} mm 时 {r.label(first[1])} 碰到 {r.label(first[2])}，模型不准，要对实物" if first else _doubts(r, vague)
        return Item(iid, sid, title, UNCHECKED, f"未查：{why}。别的件都不碰", details, deps)
    if r.beyond:
        out, m, f = r.beyond
        details["beyond"] = {"out_mm": round(out, 1), "part": f, "of": m}
        return Item(iid, sid, title, UNCHECKED, f"未查：从 {asked:g} mm 外放到位，沿途都不碰，可再往外 {out - r.length:.0f} mm 左右 {r.label(m)} 就碰到 {r.label(f)}，从外面怎么到起点没查", details, deps)
    return Item(iid, sid, title, PASS, f"按画的姿态，从 {asked:g} mm 外直着放到位，沿途都不碰", details, deps)


def _passage_item(r: Route, iid: str, title: str, deps: list[str]) -> Item:
    pkg, sid, limit = r.pkg, r.step.id, r.pkg.rules["passage_min"]
    if r.contacts[1] or r.at_home[0]:
        return unchecked(iid, sid, title, "放不进去，量旁边的空没有意义", deps)
    by = r.step.raw.get("located_by", [])
    located, rows = [], []
    for f in r.fixed:
        for m in r.moving:
            if f in by:
                continue
            meets = r.rough(m, f) and (any(x and x[1:3] == (m, f) for x in r.contacts) or any((m, f) == (n, g) and both for n, g, both in r.at_home[1]) or r._meets(m, f, -1.0, -1.0)[0])
            got = None if meets else r.room(m, f, limit, r.heights(m, f, limit))
            if meets or got and got[0] < limit - 2 * SIDE_TOL:
                row = {"part": f, "of": m, "gap_mm": round(got[0], 3) if got else 0.0, "remaining_mm": round(got[1], 3) if got else None, "direction": got[2] if got else None}
                rows.append(row | {"kind": "rough" if r.rough(m, f) else "around_a_fastener" if r.rides_on(m, f, got[1], limit) else "gap"})
    for f in by:
        got = [(g[0], m) for m in r.moving if not r.pieces(m, f, 0.0) and (g := r.room(m, f, LOCATED_REACH, [0.0]))]
        stop = any(r.pieces(m, f, -0.02) for m in r.moving)
        located.append({"part": f, "gap_mm": round(min(got)[0], 3) if got else None, "stops_along_the_way": stop, "model": pkg.parts[f].model})
    rows.sort(key=lambda x: x["gap_mm"])
    tight, vague, around = ([x for x in rows if x["kind"] == k] for k in ("gap", "rough", "around_a_fastener"))
    details = {"gap_mm": tight[0]["gap_mm"] if tight else limit, "at_least": not tight, "asked_mm": limit, "sample_step_mm": SIDE_STEP,
               "beside": [{k: v for k, v in x.items() if k != "direction"} for x in rows], "located_by": located}
    said = [f"{r.label(x['part'])} 是定位的件，" + (f"缝 {x['gap_mm']:.2f}，不判大小" if x["gap_mm"] is not None else "顶在放入的方向上" if x["stops_along_the_way"] else "可是没挡着它，这条声明没起作用") for x in located]
    said += [f"罩在 {pkg.parts[x['part']].label} 上，周围 {x['gap_mm']:.2f}，没有适用的界限，不判" for x in around]
    tail = "。" + "；".join(said) if said else ""
    if tight:
        x = tight[0]
        gap, m, f, t, angle = x["gap_mm"], x["of"], x["part"], x["remaining_mm"], x["direction"]

        def proof() -> Evidence:
            both = r._side(m, f, t, gap + 4 * SIDE_TOL, angle)
            at = geom.inside_point(max(both, key=lambda s: abs(s.volume))) if both else bd.Vector(*r.bodies[m].box[0])
            return Evidence([f], [], [measured("side_gap", f"{pkg.parts[m].label} 和 {pkg.parts[f].label} 之间，一边的空", gap)],
                            [design_limit(pkg, "passage_min", ">=", "side_gap")], [anchor(r.world(at), f"这一边只空 {gap:.2f} mm", f, "side_gap")])
        details["direction"] = [round(v, 4) + 0.0 for v in (r.world(bd.Vector(math.cos(angle), math.sin(angle), 0)) - r.world(bd.Vector(0, 0, 0)))]
        return failed(iid, sid, title, "passage_small", f"{pkg.parts[m].label} 经过 {pkg.parts[f].label} 时一边只空 {gap:.2f} mm，至少要 {limit:g} mm{tail}", details, deps,
                      [advice("wider_opening", f"把这里每边放到 {limit:g} mm 以上", reprint=True),
                       advice("say_located", f"这里要是有意留小、靠它定位的，在说明里写进 located_by（{f}）", reprint=False)], evidence=proof,
                      margin={"value": gap, "limit": limit, "short_by": round(limit - gap, 3), "unit": "mm"})
    if vague:
        return Item(iid, sid, title, UNCHECKED, "未查：" + "；".join(f"{r.label(x['of'])} 经过 {r.label(x['part'])} 时按模型一边空 {x['gap_mm']:.2f} mm" for x in vague) + f"，要对实物{tail}", details, deps)
    return Item(iid, sid, title, PASS, f"路上每边都空 {limit:g} mm 以上{tail}", details, deps)
