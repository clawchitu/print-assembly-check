"""What a motion asks of the servos and of the wires: whether they hold the weight that hangs on them, and whether a wire reaches.

Only standing still: at every moment the weight of all that a joint carries, times how far it is out from the axis. Between two
moments that are looked at nothing is guessed: all angles go evenly, so a lever cannot leave the straight line between its two
ends by more than (what the joints turn in between)^2 / 8 times the way to it over the joints, and that much is added.

Where in a part its weight sits is not known: a servo has its motor at one end, a print is shell and infill. So every part is
taken at the best and at the worst place in its convex hull; the number people read is for the middle of the model.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Iterator

import build123d as bd
import numpy as np
from scipy.spatial import ConvexHull

from . import geom, turning
from .core import FAIL, PASS, UNCHECKED
from .joints import Linkage, turn
from .package import SOURCE_ZH, Dim, Package, Part, Wire, parse_dim
from .text import one_line
from .turning import TOL, Late, Stretch, apply

SHARE = 1 / 3           # of its stall torque a servo gives for long; estimated: what xiaobu was designed with, and what the data sheet of the 12 V STS3215 has as rated (10 of 30)
STEP = 2.0              # degrees all joints together turn between two looks
TORQUE_TIME = 10.0      # seconds that are always there for the torques, however long the rest took
MOST_LOOKS = 20_000    # in one motion; a longer one is looked at less often, and more is added for what lies in between
AT_ONCE = 500           # looks
PLUG = 10.0             # mm, estimated: so far from its two ends a wire is in the plug and may be inside the part it is plugged into
KGCM = 1e4              # g mm
SHOWN = 5


@dataclass
class Load:
    grams: Dim
    on: str | None
    at: tuple[float, float, float] | None


def share(pkg: Package) -> float:
    return float((pkg.data.get("rules") or {}).get("servo_share", SHARE))


def _deg(v: float) -> str:
    return f"{round(v, 1) + 0.0:g}"


# ---------------------------------------------------------------- where everything is, many moments at a time

@dataclass
class Looks:
    stretch: Stretch
    times: np.ndarray
    angles: dict[str, np.ndarray]
    place: dict[str | None, np.ndarray]         # (looks, 4, 4)
    slack: float                                # what lies d away over the joints is off the straight line between two looks by no more than this times d


def looks(arm: Linkage, stretches: list[Stretch], until: float = math.inf) -> Iterator[Looks]:
    """Raises Late."""
    total = [sum(abs(s.to[j] - v) for j, v in s.angles.items()) for s in stretches]
    step = max(STEP, sum(total) / MOST_LOOKS)
    turns = {}
    for j in arm.joints.values():           # a turn by a is  still + cos a * c + sin a * s
        half, quarter = turn(j.point, j.dir, 180.0), turn(j.point, j.dir, 90.0)
        still = (np.eye(4) + half) / 2
        turns[j.id] = still, (np.eye(4) - half) / 2, quarter - still
    for s, whole in zip(stretches, total):
        n = max(1, math.ceil(whole / step))
        for first in range(0, n + 1, AT_ONCE):
            if time.monotonic() > until:
                raise Late
            k = np.arange(first, min(first + AT_ONCE, n + 1)) / n
            angles = {j: v + (s.to[j] - v) * k for j, v in s.angles.items()}
            place = {None: np.broadcast_to(np.eye(4), (len(k), 4, 4))}
            for j in arm.joints.values():
                a = np.radians(angles[j.id] - j.drawn)[:, None, None]
                still, c, d = turns[j.id]
                place[j.id] = place[arm.parent[j.id]] @ (still + np.cos(a) * c + np.sin(a) * d)
            yield Looks(s, s.start + (s.end - s.start) * k, angles, place, math.radians(whole / n) ** 2 / 8)


def _near_axis(arm: Linkage, j: str, x: np.ndarray) -> np.ndarray:
    """The point of the axis next to x, both as drawn."""
    p, d = np.array(arm.joints[j].point), np.array(arm.joints[j].dir)
    return p + d * ((x - p) @ d)


def _ways(axes: list[np.ndarray], x: np.ndarray) -> np.ndarray:
    """From each of these axes, one joint after the other, on to the points x, which hang on the last: no turn makes it longer."""
    out = [np.linalg.norm(x - axes[-1], axis=1)]
    for a, b in zip(axes[-2::-1], axes[:0:-1]):
        out.insert(0, out[0] + np.linalg.norm(b - a))
    return np.array(out)


# ---------------------------------------------------------------- torque

@dataclass
class Weight:
    """A part, or what is in the hand."""
    name: str
    label: str
    link: str | None
    mass: Dim | None                # None: only that it is no more than solid
    solid: tuple[float, float] | None           # only then: g if it were solid, as said, and at most
    middle: np.ndarray
    hull: np.ndarray
    pad: float                      # mm that the hull may be too small


def _solid(p: Part) -> tuple[float, np.ndarray]:
    parts = [(s.volume, np.array([*s.center()])) for s in p.shape.solids()]
    v = sum(x for x, _ in parts)
    return v, sum(x * c for x, c in parts) / v


def weigh(pkg: Package, arm: Linkage, name: str) -> Weight | str:
    """Or what is missing."""
    p = pkg.parts[name]
    if not p.usable:
        return "零件文件用不了"
    mass = p.mass or pkg.spec_dim(pkg.standard, p.spec, "mass_g", f"standard_parts.{p.spec}")
    if mass is None and (p.density is None or p.model == "schematic"):
        return "重量" if p.density is None else "重量（示意模型的体积不准，写密度不够）"
    try:
        faces = [f for s in p.shape.solids() for f in geom.triangles(s, turning.MESH)]
        points = np.unique(np.concatenate(faces).reshape(-1, 3), axis=0)
        hull = points[ConvexHull(points).vertices]
        volume, middle = _solid(p)
    except Exception:       # noqa: BLE001  the kernel or qhull gave up on it
        return "模型算不出体积和外形"
    dense = None if mass is not None else (p.density.value * volume / 1000, max(p.density.value, p.density.hi) * volume / 1000)
    return Weight(name, one_line(p.label), arm.link_of[name], mass, dense, middle, hull, turning.ROUGH_NEAR if p.model == "schematic" else 0.1)


def _most(mass: Dim | None, solid: float | None, near: np.ndarray, mid: np.ndarray, far: np.ndarray) -> np.ndarray:
    """The most that the weight of a part can turn: `near`, `mid`, `far` are the levers of its nearest end, its middle and its far end."""
    if mass is not None:
        return np.where(far > 0, max(mass.value, mass.hi), min(mass.value, mass.lo)) * far
    with np.errstate(divide="ignore", invalid="ignore"):        # nowhere denser than solid. Across the axis: max(lever, 0) lies under the line between its two ends
        across = far * np.clip((mid - near) / (far - near), 0, 1)
    return solid * np.where(near >= 0, mid, np.where(far <= 0, 0.0, across))


@dataclass
class Need:
    """g mm that one servo has to hold."""
    middle: float = -1.0            # with the weight of every part in its middle ...
    row: int = 0                    # ... when that is most
    time: float = 0.0
    angles: dict[str, float] | None = None
    most: float = 0.0               # never more than this
    least: float = 0.0              # and at some moment at least this
    open: dict[str, float] | None = None        # {part: how much of the room between the two is about it}, where `most` is


def torque(arm: Linkage, lead: str, weights: list[Weight], wires: list[tuple[Wire, list[tuple[str, np.ndarray, float, float]]]], up: np.ndarray, seen: Iterator[Looks]) -> Need:
    """By the work that is done: what follows `lead` and turns r times as far passes on r times what it holds."""
    drives = {lead: 1.0} | {j.id: j.follows[1] for j in arm.joints.values() if j.follows and j.follows[0] == lead}
    chain = {w.link: arm.chain(w.link) for w in weights} | {link: arm.chain(link) for _, nodes in wires for link, *_ in nodes}
    chain = {link: c for link, c in chain.items() if set(c) & drives.keys()}
    axes = {}
    for link, c in chain.items():
        at = np.mean([w.middle for w in weights if w.link == link] or [arm.joints[link].point], axis=0)
        axes[link] = [_near_axis(arm, j, at) for j in c]
    reach = lambda link, x: sum(abs(drives[j]) * w for j, w in zip(chain[link], _ways(axes[link], x)) if j in drives)          # noqa: E731
    out = Need(open={})
    held = [(w, float(reach(w.link, w.hull).max()) + w.pad * sum(map(abs, drives.values()))) for w in weights if w.link in chain]
    hung = [(w, [(link, x, part, round_, float(reach(link, x[None]).max()) + round_) for link, x, part, round_ in nodes if link in chain]) for w, nodes in wires]
    for look in seen:
        normal, off = {}, {}
        for link, c in chain.items():
            n, o = 0.0, 0.0
            for j in c:
                if j in drives:
                    m = look.place[j]
                    k = drives[j] * np.cross(up, m[:, :3, :3] @ np.array(arm.joints[j].dir))
                    n, o = n + k, o - ((m[:, :3, :3] @ np.array(arm.joints[j].point) + m[:, :3, 3]) * k).sum(1)
            m = look.place[link]
            normal[link], off[link] = (m[:, :3, :3].transpose(0, 2, 1) @ n[:, :, None])[:, :, 0], o + (m[:, :3, 3] * n).sum(1)
        middle, rows = np.zeros(len(look.times)), []
        for w, far_off in held:
            n, o = normal[w.link], off[w.link]
            levers, mid = w.hull @ n.T, n @ w.middle + o
            pad = w.pad * np.linalg.norm(n, axis=1)
            near, far = levers.min(0) + o - pad, levers.max(0) + o + pad
            solid = w.solid[1] if w.solid else None
            heavy = max(w.mass.value, w.mass.hi) if w.mass else solid
            middle += (w.mass.value if w.mass else w.solid[0]) * mid
            rows.append((w.name, _most(w.mass, solid, near, mid, far), -_most(w.mass, solid, -far, -mid, -near), heavy * far_off * look.slack))
        for w, nodes in hung:
            if nodes and w.mass:
                levers = np.array([normal[link] @ x + off[link] for link, x, *_ in nodes])
                pad = np.array([round_ * np.linalg.norm(normal[link], axis=1) for link, _, _, round_, _ in nodes])
                middle += w.mass.value * sum(part * lever for (_, _, part, *_), lever in zip(nodes, levers))
                heavy = max(w.mass.value, w.mass.hi)
                rows.append((f"wire:{w.id}", heavy * np.maximum((levers + pad).max(0), 0), heavy * np.minimum((levers - pad).min(0), 0), heavy * max(d for *_, d in nodes) * look.slack))
        if not rows:
            continue
        high, low = sum(r[1] for r in rows), sum(r[2] for r in rows)
        out.least = max(out.least, float(low.max()), float(-high.min()))
        worst = np.maximum(high, -low)
        k = int(worst.argmax())
        if worst[k] + sum(r[3] for r in rows) > out.most:
            out.most, out.open = float(worst[k] + sum(r[3] for r in rows)), {r[0]: float(r[1][k] - r[2][k]) for r in rows}
        k = int(np.abs(middle).argmax())
        if abs(middle[k]) > out.middle + 1e-6:
            out.middle, out.row, out.time, out.angles = float(abs(middle[k])), look.stretch.row, float(look.times[k]), {j: float(v[k]) for j, v in look.angles.items()}
    return out


def _nodes(arm: Linkage, w: Wire) -> list[tuple[str | None, np.ndarray, float, float]]:
    """Where a wire hangs, how much of it (half of what lies between two places goes to each), and how far it is out from there where it goes around a joint."""
    at = np.array([p for _, p, _ in w.points])
    long = np.linalg.norm(at[1:] - at[:-1], axis=1) + 1e-9
    out = np.zeros(len(at))
    for k, (_, _, how) in enumerate(w.points):
        if how:                     # to the other side of the round, and along to the other point
            j = arm.joints[how.joint]
            out[k - 1:k + 1] = np.maximum(out[k - 1:k + 1], max(2 * np.linalg.norm(np.cross(x - np.array(j.point), np.array(j.dir))) for x in at[k - 1:k + 1]) + abs((at[k] - at[k - 1]) @ np.array(j.dir)))
    return [(arm.link_of[on], x, float(part), float(far)) for (on, _, _), x, part, far in zip(w.points, at, (np.append(long, 0) + np.append(0, long)) / 2 / long.sum(), out)]


def _said(d: Dim) -> str:
    return f"{d.value:g}（{SOURCE_ZH[d.source]}" + (f"，{d.lo:g}–{d.hi:g}" if d.range else "，没写范围" if d.source == "estimated" else "") + "）"


def torque_items(pkg: Package, arm: Linkage, load: Load | None, stretches: list[Stretch], over: float | None, doubts: list[str], until: float) -> tuple[list[tuple], bool]:
    out, known, part_of_stall, late = [], {}, share(pkg), False
    until = max(until, time.monotonic() + TORQUE_TIME)
    whose = "经验数，估的" if "servo_share" not in (pkg.data.get("rules") or {}) else "装配包写的，经验数"
    for j in arm.joints.values():
        if j.servo is None:
            continue
        name, title = f"torque.{j.id}", f"{one_line(j.label)}的舵机停着不动时托不托得住"
        drives = {j.id} | {f.id for f in arm.joints.values() if f.follows and f.follows[0] == j.id}
        carried = [n for n, link in arm.link_of.items() if set(arm.chain(link)) & drives]
        for n in carried:
            if n not in known:
                known[n] = weigh(pkg, arm, n)
        weights = [known[n] for n in carried if isinstance(known[n], Weight)]
        missing = [{"part": n, "label": one_line(pkg.parts[n].label), "what": known[n]} for n in carried if isinstance(known[n], str)]
        wires = [(w, _nodes(arm, w)) for w in pkg.wires if w.points and any(set(arm.chain(arm.link_of[on])) & drives for on, _, _ in w.points)]
        missing += [{"wire": w.id, "label": one_line(w.label), "what": "重量"} for w, _ in wires if w.mass is None] + [{"wire": w.id, "label": one_line(w.label), "what": "走线点（不知道重量挂在哪）"} for w in pkg.wires if not w.points]
        stall, volts = None, pkg.standard[j.servo].get("stall_kgcm", {})
        why = [{"up": "没写哪边朝上（up）", "volts": "没写舵机用几伏（volts）"}[k] for k in ("up", "volts") if getattr(pkg, k) is None]
        if pkg.volts in volts:
            stall = parse_dim(volts[pkg.volts], "stall_kgcm")
        elif pkg.volts is not None:
            why.append(f"{one_line(str(pkg.standard[j.servo].get('label', j.servo)))}没有 {pkg.volts} V 的堵转力矩" + (f"（只有 {'、'.join(volts)} V 的）" if volts else ""))
        for what in dict.fromkeys(m["what"] for m in missing):
            who = [m["label"] for m in missing if m["what"] == what]
            why.append(f"{len(who)} 样没写{what}：" + "、".join(who[:SHOWN]) + ("……" if len(who) > SHOWN else "") if "重量" in what else f"{what}：" + "、".join(who[:SHOWN]))
        if load is None:
            why.append("没写手上拿多重（load），这里按空手算；真的空手就写 0 克")
        elif load.grams.value and (load.on is None or load.at is None):
            why.append(f"手上拿 {load.grams.value:g} 克，没写拿在哪个件上（on）、重心在哪（at）")
        elif load.grams.value and set(arm.chain(arm.link_of[load.on])) & drives:
            at = np.array(load.at)
            weights.append(Weight("\0load", "手上拿的", arm.link_of[load.on], load.grams, None, at, at[None], 0.0))
        details = {"joint": j.id, "servo": j.servo, "volts": pkg.volts, "stall_kgcm": None if stall is None else {"value": stall.value, "source": stall.source, "range": list(stall.range) if stall.range else None, "note": stall.note},
                   "servo_share": part_of_stall, "load_g": None if load is None else load.grams.value, "missing": missing, "why": why}
        if pkg.up is None or missing or not stretches:
            out.append((name, title, UNCHECKED, "；".join(why or ["开始的姿势就超了限位，没查"]), details))
            continue
        try:
            need = torque(arm, j.id, weights, wires, np.array(pkg.up), looks(arm, stretches, until))
        except Late:
            late = True
            out.append((name, title, UNCHECKED, "；".join([*why, "时间到了没算完"]), details))
            continue
        middle, most, least = max(need.middle, 0.0) / KGCM, need.most / KGCM, need.least / KGCM
        used = [(f"{w.label}的重量", w.mass or pkg.parts[w.name].density) for w in weights] + [(f"{one_line(w.label)}的重量", w.mass) for w, _ in wires] + ([(f"{pkg.volts} V 的堵转力矩", stall)] if stall else [])
        guessed = [n for n, d in used if d.source == "estimated"]
        loose = [n for n, d in used if not d.trusted]
        solid = [w.label for w in weights if w.mass is None]
        details |= {"needs_kgcm": round(middle, 3), "between_kgcm": [round(least, 3), round(most, 3)], "row": need.row, "seconds": round(need.time, 3),
                    "angles": {k: round(v, 3) for k, v in (need.angles or {}).items()}, "estimated": guessed, "as_solid": solid}
        at = "，".join(f"{one_line(k.label)} {_deg(need.angles[k.id])} 度" for k in arm.joints.values() if not k.follows and k.servo) if need.angles else ""
        text = f"最吃力在第 {need.row} 行第 {need.time:.2f} 秒（{at}），要 {middle:.2f} kg·cm；每个件里面哪头重不知道，最坏到 {most:.2f}"
        status, low = UNCHECKED, False
        if stall is not None:
            may = part_of_stall * min(stall.value, stall.lo), part_of_stall * max(stall.value, stall.hi)
            details |= {"allowed_kgcm": round(part_of_stall * stall.value, 3), "part_of_allowed": round(middle / (part_of_stall * stall.value), 3)}
            text += f"。{pkg.volts} V 的堵转力矩是 {_said(stall)}，长时间只按它的 {part_of_stall:.0%} 算（{whose}）是 {part_of_stall * stall.value:.2f}，占 {middle / (part_of_stall * stall.value):.0%}"
            text += f"。堵转力矩：{one_line(stall.note)}" if stall.note else ""
            why += [f"估的数没写范围：{'、'.join(loose[:SHOWN])}" + ("……" if len(loose) > SHOWN else "")] if loose else []
            why += doubts
            if len(drives) > 1:
                why.append("只算了托住重量的力，夹东西的力、连杆的摩擦没算")
            if not why and least > max(stall.value, stall.hi):
                status = FAIL
                text = "带不动。" + text
            elif not why and least > may[1]:
                status, low = FAIL, True
            elif not why and most > may[0]:
                wide = sorted(need.open, key=need.open.get, reverse=True)[:3]
                names = {w.name: w.label for w in weights} | {f"wire:{w.id}": one_line(w.label) for w, _ in wires}
                why.append(f"最坏的情况过了 {may[0]:.2f}，说不准。差得最多的是{'、'.join(names[n] for n in wide)}" + ("，先称没称过的" if set(solid) & {names[n] for n in wide} else ""))
            if over is not None and status != FAIL:
                why.append(f"第 {over:.2f} 秒起有关节超了限位，那以后没查")
            if not why and status != FAIL:
                status = PASS
        if guessed and not loose:
            text += f"。估的数：{'、'.join(guessed[:SHOWN])}" + (f"等 {len(guessed)} 个" if len(guessed) > SHOWN else "")
        if solid:
            text += f"。没称过、按实心算的：{'、'.join(solid[:SHOWN])}" + (f"等 {len(solid)} 样" if len(solid) > SHOWN else "")
        out.append((name, title, status, "；".join(why) + ("。" if why else "") + text, details, low))
    if out:
        out.append(("torque.dynamic", "起步急停的冲力、摩擦、夹东西的力", UNCHECKED, "还不会算；线拉着、别着关节的力，没写进装配包的件和线，也没算。上面只是停着不动时托住重量的力", {}))
    return out, late


# ---------------------------------------------------------------- wires

@dataclass
class Reach:
    """How long a wire has to be, mm."""
    least: float = -1.0             # at some moment at least this ...
    row: int = 0
    time: float = 0.0
    angles: dict[str, float] | None = None
    shortest: float = math.inf
    most: float = 0.0               # and never more than this


def _apart_chain(arm: Linkage, a: str | None, b: str | None) -> tuple[list[str], list[str]]:
    ca, cb = arm.chain(a), arm.chain(b)
    while ca and cb and ca[0] == cb[0]:
        ca, cb = ca[1:], cb[1:]
    return ca, cb


def _out(arm: Linkage, chain: list[str], x: np.ndarray) -> float:
    """How far x is from the first of these joints, over all of them; 0 without any."""
    return float(_ways([_near_axis(arm, j, x) for j in chain], x[None])[0, 0]) if chain else 0.0


def wire_length(arm: Linkage, w: Wire, seen: Iterator[Looks]) -> Reach:
    at = [(arm.link_of[on], np.array(p), how) for on, p, how in w.points]
    out = Reach()
    for look in seen:
        need, extra = np.zeros(len(look.times)), 0.0
        for (a, p, _), (b, q, how) in zip(at, at[1:]):
            if how:                 # evenly around and along: longest where the angle is, so at one of the looks
                j = arm.joints[how.joint]
                axis, way = np.array(j.point), np.array(j.dir)
                radii = [np.linalg.norm(np.cross(x - axis, way)) for x in (p, q)]
                turned = np.radians(how.wrap + (1 if b == j.id else -1) * (look.angles[j.id] - j.drawn))
                along = abs((q - p) @ way)
                need += np.hypot(min(radii) * turned, along)
                extra += float((np.hypot(max(radii) * turned, along) - np.hypot(min(radii) * turned, along)).max()) + max(radii) - min(radii)
            elif a == b:
                need += np.linalg.norm(q - p)
            else:
                ma, mb = look.place[a], look.place[b]
                need += np.linalg.norm(mb[:, :3, :3] @ q + mb[:, :3, 3] - ma[:, :3, :3] @ p - ma[:, :3, 3], axis=1)
                ca, cb = _apart_chain(arm, a, b)
                extra += look.slack * (_out(arm, ca, p) + _out(arm, cb, q))
        k = int(need.argmax())
        out.most, out.shortest = max(out.most, float(need[k]) + extra), min(out.shortest, float(need.min()))
        if need[k] > out.least:
            out.least, out.row, out.time, out.angles = float(need[k]), look.stretch.row, float(look.times[k]), {j: float(v[k]) for j, v in look.angles.items()}
    return out


def _to_segment(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    d = b - a
    t = np.clip((p - a) @ d / max(d @ d, 1e-12), 0, 1)
    return np.linalg.norm(p - a - t[:, None] * d, axis=1)


def _nearest(tri: np.ndarray, mid: np.ndarray, rad: np.ndarray, a: np.ndarray, b: np.ndarray, enough: float) -> tuple[float, int]:
    """The segment a-b to the triangles (their balls: `mid`, `rad`): how far, and to which. What is more than `enough` need not be exact."""
    far = _to_segment(mid, a, b)
    least = far - rad
    if least.min() > enough:
        return float(least.min()), int(least.argmin())
    k = np.nonzero(least <= (far + rad).min())[0]
    d = turning.apart(np.broadcast_to(np.array([a, a, b]), (len(k), 3, 3)), tri[k])
    return float(d.min()), int(k[d.argmin()])


def _holds(shapes: dict, x: np.ndarray) -> str | None:
    """The part that has this point inside, where a line may be without coming near its skin."""
    for name, shape in shapes.items():
        for s in shape.solids():
            b = s.bounding_box()
            if (x > np.array([*b.min])).all() and (x < np.array([*b.max])).all() and s.is_inside(bd.Vector(*x)):
                return name.partition("\0")[0]
    return None


def blocked(clear, arm: Linkage, w: Wire, stretches: list[Stretch], until: float) -> tuple[str, int, float, bool] | None:
    """The first piece of the wire that is not shown to stay out of every part all the time: (part, row, seconds, whether only the ball around a joint is what it came into). The pieces are as
    thin as a line; one that goes around a joint is taken as all of that ring, and against what neither side of the joint carries as a ball. Raises Late."""
    at = [(on, arm.link_of[on], np.array(p), how) for on, p, how in w.points]
    first = stretches[0]
    begin = Stretch(first.row, first.start, first.start, first.angles, first.angles)
    for n, ((on, a, p, _), (to, b, q, how)) in enumerate(zip(at, at[1:])):
        ball = 0.0
        if how:
            j = arm.joints[how.joint]
            way, axis = np.array(j.dir), np.array(j.point)
            (lo, hi), radii = sorted((p @ way, q @ way)), [np.linalg.norm(np.cross(x - axis, way)) for x in (p, q)]
            ball, ring = math.hypot(max(radii), (hi - lo) / 2), (p, axis + way * ((lo + hi) / 2 - axis @ way))
        for (link, model), (shapes, skin) in clear.sides.items():
            count, room = len(skin.tri), TOL + ball + (turning.ROUGH_NEAR if model == "schematic" else 0.0)
            names = [s.partition("\0")[0] for s in skin.parts]
            if how and link in (j.id, arm.parent[j.id]):
                room -= ball
                shape = turning._profile(skin, way, axis)               # no turn changes it
                hit = (shape[:, 0] < hi + room) & (shape[:, 1] > lo - room) & (shape[:, 2] < max(radii) + room) & (shape[:, 3] > min(radii) - room)
                if hit.any():
                    return names[skin.owner[skin.face[int(hit.argmax())]]], begin.row, begin.start, False
                if part := _holds(shapes, ring[0]):
                    return part, begin.row, begin.start, False
                continue
            if how:
                a, b, p, q = j.id, j.id, ring[1], ring[1]
            owner = np.array(names)[skin.owner[skin.face]]
            # near a plug the part it is in does not count; (triangles, how much of the piece is left out at either end)
            cut = {on: (PLUG, 0.0)} if n == 0 and not how else {}
            if n == len(at) - 2 and not how:
                cut[to] = (cut.get(to, (0.0, 0.0))[0], PLUG)
            sets = [(np.nonzero(~np.isin(owner, list(cut)))[0], (0.0, 0.0)), *((np.nonzero(owner == part)[0], c) for part, c in cut.items())]
            sets = [(which, c) for which, c in sets if len(which)]
            ways = []
            for end, x in ((a, p), (b, q)):
                mine, its = _apart_chain(arm, link, end)
                chain = [*reversed(mine), *its]
                ways.append((chain, _ways([_near_axis(arm, k, x) for k in chain], x[None])[:, 0] if chain else np.zeros(0)))
            home = arm.place(first.angles)
            x, y = (apply(np.linalg.inv(home[link]) @ home[end], v[None])[0] for end, v in ((a, p), (b, q)))
            for which, (skip, stop) in sets:
                # what the piece never comes near to is outside of it all the time when it is so at first
                mine = set(owner[which])
                near = {k: v for k, v in shapes.items() if k.partition("\0")[0] in mine}
                if not skip + stop and (part := _holds(near, x)):
                    return part, begin.row, begin.start, bool(how)
                tri, mid, rad = skin.tri[which], skin.mid[:count][which], skin.rad[:count][which]

                def open_(s: Stretch, lo: float, hi: float) -> tuple[str, int, float] | None:
                    if time.monotonic() > until:
                        raise Late
                    t = (lo + hi) / 2
                    k = math.radians(1) * (hi - lo) / 2 / (s.end - s.start) if s.end > s.start else 0.0
                    shift = max(sum(abs(s.to[j] - s.angles[j]) * d for j, d in zip(*x)) * k for x in ways)         # noqa: B023
                    place = arm.place(s.at(t))
                    back = np.linalg.inv(place[link])                                                               # noqa: B023
                    x, y = apply(back @ place[a], p[None])[0], apply(back @ place[b], q[None])[0]                   # noqa: B023
                    run = np.linalg.norm(y - x)
                    if skip + stop:                                                                                 # noqa: B023
                        if run + 2 * shift <= skip + stop or run <= skip + stop and shift <= turning.FINE:          # noqa: B023
                            return None                     # all of it is in the plug, or sticks out by less than a few FINE for a moment: that bit is not looked at
                        if run <= skip + stop:                                                                      # noqa: B023
                            return open_(s, lo, t) or open_(s, t, hi)                                               # noqa: B023
                        shift *= 3                          # what is left out is as long when the piece is not: its new end slides along it as well
                        x, y = x + (y - x) * skip / run, y - (y - x) * stop / run                                   # noqa: B023
                    d, i = _nearest(tri, mid, rad, x, y, room + shift)                                              # noqa: B023
                    if d > room + shift:                                                                            # noqa: B023
                        inside = skip + stop and _holds(near, x)        # it may only just have come out of the plug        # noqa: B023
                        return (inside, s.row, t) if inside else None
                    if d <= room or shift <= 3 * turning.FINE:                                                          # noqa: B023
                        return str(owner[which[i]]), s.row, t                                                       # noqa: B023
                    return open_(s, lo, t) or open_(s, t, hi)                                                       # noqa: B023
                for s in (begin, *stretches):
                    moves = s is begin or any(s.angles[j] != s.to[j] for chain, _ in ways for j in chain)
                    if moves and (found := open_(s, s.start, s.end)):
                        return *found, bool(how)
    return None


def wire_items(pkg: Package, arm: Linkage, stretches: list[Stretch], over: float | None, clear, until: float, doubts: list[str]) -> tuple[list[tuple], bool]:
    out, late = [], False
    for w in pkg.wires:
        name, title = f"wire.{w.id}", f"{one_line(w.label)}：照写的走法拉直够不够长"
        length = w.length
        why = ([] if w.points else ["没写走线点（points）"]) + ([] if length else ["没写线长（length）"])
        details = {"wire": w.id, "length": None if length is None else {"value": length.value, "source": length.source, "range": list(length.range) if length.range else None}, "why": why}
        if not w.points or not stretches:
            out.append((name, title, UNCHECKED, "；".join(why or ["开始的姿势就超了限位，没查"]), details))
            continue
        r = wire_length(arm, w, looks(arm, stretches))
        details |= {"needs": round(r.least, 2), "shortest": round(r.shortest, 2), "row": r.row, "seconds": round(r.time, 3), "angles": {k: round(v, 3) for k, v in r.angles.items()}}
        text = f"最长要 {r.least:.1f}（第 {r.row} 行第 {r.time:.2f} 秒），最短 {r.shortest:.1f}" + (f"；线长 {_said(length)}" if length else "")
        why += doubts
        if length and not length.trusted:
            why.append("线长是估的，没写范围，要量")
        if not why and r.least > max(length.value, length.hi) + 1e-6:
            out.append((name, title, FAIL, f"差 {r.least - max(length.value, length.hi):.1f}。" + text, details))
            continue
        if length and length.trusted and r.most > min(length.value, length.lo):
            why.append("线长的范围里，短的那头不够" if r.least > min(length.value, length.lo) else "差得太少，分不清够不够")
        if over is not None:
            why.append(f"第 {over:.2f} 秒起有关节超了限位，那以后没查")
        if not why:
            try:
                if stop := blocked(clear, arm, w, stretches, until):
                    part, row, t, ball = stop
                    details["blocked"] = {"part": part, "row": row, "seconds": round(t, 3)}
                    why.append(f"绕着转轴的那一段，没能证明{one_line(pkg.parts[part].label)}不挡着（第 {row} 行第 {t:.2f} 秒离得近）：引擎只会粗看，请人看一眼" if ball else f"有一段照直线走会穿过或贴着{one_line(pkg.parts[part].label)}（第 {row} 行第 {t:.2f} 秒），真的线要绕，会更长：在那里多写几个走线点")
            except Late:
                late = True
                why.append("时间到了，没查完每一段直线穿不穿过零件")
        out.append((name, title, UNCHECKED if why else PASS, "；".join(why) + ("。" if why else "") + text, details))
    if pkg.wires:
        out.append(("wire.pinch", "线会不会被夹、磨、缠，弯得急不急", UNCHECKED, "还不会查。线按一根没有粗细的线算", {}))
    elif any(j.servo for j in arm.joints.values()):
        out.append(("wire", "线够不够长、会不会被夹", UNCHECKED, "装配包里没写线（wires）", {}))
    return out, late


def strain(pkg: Package, arm: Linkage, load: Load | None, stretches: list[Stretch], over: float | None, clear, until: float) -> tuple[list[tuple], bool]:
    """(what to say, whether the time was up). `clear`: moves.Clear, or None when there is nothing to look at."""
    doubts = []
    if clear is not None and clear.lost:
        doubts.append("不知道跟谁走的件没算：" + "、".join(one_line(pkg.parts[n].label) for n in clear.lost[:SHOWN]))
    if clear is not None and clear.torn:
        doubts.append("跟着转的关节（follows）多半写错了，件的位置不可靠")
    # what cannot be read or drawn is not seen to touch anything: it may ride along, and when it moves something nobody put on a joint may ride on it
    stands = {*pkg.fixed, *(j.base for j in arm.joints.values())}
    stray = [n for n in clear.bad if arm.link_of[n] is not None or n not in stands] if clear else []
    held, slow = torque_items(pkg, arm, load, stretches, over, doubts + ([f"读不了、画不准的件，看不出它跟着谁、上面还带着什么：{'、'.join(one_line(pkg.parts[n].label) for n in stray[:SHOWN])}"] if stray else []), until)
    wires, late = wire_items(pkg, arm, stretches, over, clear, until, doubts + ([f"读不了、画不准的件没算进去：{'、'.join(one_line(pkg.parts[n].label) for n in clear.bad[:SHOWN])}"] if clear and clear.bad else []))
    if load is not None and (unsaid := [one_line(j.label) for j in arm.joints.values() if not j.servo and not j.follows]):
        # somebody asked what the hand can hold: silence would pass for a yes
        held.append(("torque", "舵机托不托得住", UNCHECKED, f"没写舵机的关节，托不托得住没查：{'、'.join(unsaid)}", {"without": unsaid}))
    return [*held, *wires], late or slow
