"""Putting a part, or a whole sub-assembly, where it goes: whether it is clear of the others there, and on the way.

The way is what the description says: straight along `path.dir`, from `approach_mm` away. In the frame used here it runs
towards local -Z. Everything is as it is drawn: a part that could be turned out of the way is not.
"""
from __future__ import annotations

import math
from functools import cached_property
from typing import Iterator

import build123d as bd

from . import geom
from .core import PASS, UNCHECKED, Item, _bad_parts, advice, failed, guarded, unchecked
from .evidence import Evidence, anchor, computed_limit, design_limit, engine_limit, measured
from .package import Package, Step
from .rough import KIND_ZH, MODEL_SLACK

ROUTE_STEP = 0.5        # mm between the positions looked at on the way
CONTACT_TOL = 0.01      # mm: first contact is located to this resolution
SIDE_STEP = 1.0         # mm between the positions on the way at which the room to the sides is measured
SIDE_DIRS = 24          # directions tried around the way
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
        drawn = None
        if any(self.certain(m, f, self.pieces(m, f, self.length), self.length) for m, f in self.pairs(self.length)):
            low = min(self.bodies[m].box[0][2] for m in self.moving)        # it starts inside: from further out, clear of everything
            self.length = max(self.bodies[f].box[1][2] for f in self.fixed) - low + 1.0
        n = max(1, math.ceil(self.length / ROUTE_STEP))
        for k in range(n + 1):
            t = max(0.0, self.length - k * ROUTE_STEP)
            for m, f in self.pairs(t):
                both = self.pieces(m, f, t)
                sure = self.certain(m, f, both, t)
                if not both or drawn and not sure:
                    continue
                hit = self._first(m, f, t, min(self.length, t + ROUTE_STEP), sure)
                drawn = drawn or hit
                if sure:
                    return drawn, hit
        return drawn, None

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

    def _side(self, m: str, f: str, t: float, d: float, k: int) -> list[bd.Solid]:
        a = 2 * math.pi * k / SIDE_DIRS
        return geom.common_pieces(self.bodies[f], self.bodies[m].shifted(d * math.cos(a), d * math.sin(a), t))

    def room(self, m: str, f: str, reach: float, heights: list[float]) -> tuple[float, float, int] | None:
        """(least room to the side, where, which way) between two parts at some places on the way; None: more than `reach`.
        They must not meet at any of them."""
        best, (lo, hi), (a, b) = None, self.bodies[m].box, self.bodies[f].box
        for t in heights:
            if not (lo[2] + t < b[2] and a[2] < hi[2] + t and all(lo[i] - reach < b[i] and a[i] < hi[i] + reach for i in (0, 1))):
                continue
            for k in range(SIDE_DIRS):
                far = best[0] if best else reach
                if not self._side(m, f, t, far, k):
                    continue
                near = 0.0
                while far - near > SIDE_TOL:
                    mid = (near + far) / 2
                    near, far = (near, mid) if self._side(m, f, t, mid, k) else (mid, far)
                best = (near, t, k)
        return best

    @cached_property
    def heights(self) -> list[float]:
        return [min(self.length, k * SIDE_STEP) for k in range(math.ceil(self.length / SIDE_STEP) + 1)]

    def sketches(self) -> list[tuple[str, str, list]]:
        """Pairs that do not meet on the way as they are drawn, but one is a sketch, and a bigger one might be in the way:
        too close at its side, or anywhere once home. To end up against what it is located by is what is meant."""
        by = self.step.raw.get("located_by", [])
        return [(m, f, []) for m in self.moving for f in self.fixed if "schematic" in (self.pkg.parts[m].model, self.pkg.parts[f].model)
                and (f not in by and self.close(m, f) or self.room(m, f, MODEL_SLACK, self.heights))]

    def rides_on(self, m: str, f: str, t: float, reach: float) -> bool:
        """A pocket around the head of a screw, or a bore around a pin: that one part stops it on two opposite sides."""
        if not any(s.action == "insert" and f in s.brings for s in self.pkg.steps):
            return False
        meets = [bool(self._side(m, f, t, reach, k)) for k in range(SIDE_DIRS)]
        return any(meets[k] and meets[k + SIDE_DIRS // 2] for k in range(SIDE_DIRS // 2))


def check_put(sess, step: Step) -> list[Item]:
    r = Route(sess.pkg, step)
    deps, sid = [*r.moving, *r.fixed], step.id
    out = []
    for key, title, fn in (("final_clear", "放到位后和已装件不重叠", _home_item), ("path", "放得进去吗：从外面放到位的路线", _path_item),
                           ("passage", "放进去的路上，旁边留的空够不够", _passage_item)):
        iid = f"{sid}.{key}"
        if key == "path" and not r.way:
            out.append(unchecked(iid, sid, title, "只看了放到位以后重不重叠，没查放进去的路线", deps))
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
    return Item(iid, sid, title, PASS, f"按画的姿态，从 {asked:g} mm 外直着放到位，沿途都不碰", details, deps)


def _passage_item(r: Route, iid: str, title: str, deps: list[str]) -> Item:
    pkg, sid, limit = r.pkg, r.step.id, r.pkg.rules["passage_min"]
    if r.contacts[1] or r.at_home[0]:
        return unchecked(iid, sid, title, "放不进去，量旁边的空没有意义", deps)
    by = r.step.raw.get("located_by", [])
    located, rows = [], []
    for f in r.fixed:
        for m in r.moving:
            meets = f in [x[2] for x in r.contacts if x] or any(f == g and both for _, g, both in r.at_home[1])
            if f in by:
                continue
            got = None if meets else r.room(m, f, limit, r.heights)
            if meets or got:
                row = {"part": f, "of": m, "gap_mm": round(got[0], 3) if got else 0.0, "remaining_mm": round(got[1], 3) if got else None, "direction": got[2] if got else None}
                rows.append(row | {"kind": "rough" if r.rough(m, f) else "around_a_fastener" if got[0] < limit and r.rides_on(m, f, got[1], limit) else "gap"})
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
    if tight and tight[0]["gap_mm"] < limit - 2 * SIDE_TOL:
        x = tight[0]
        gap, m, f, t, k = x["gap_mm"], x["of"], x["part"], x["remaining_mm"], x["direction"]
        angle = 2 * math.pi * k / SIDE_DIRS

        def proof() -> Evidence:
            both = r._side(m, f, t, gap + 2 * SIDE_TOL, k)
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
