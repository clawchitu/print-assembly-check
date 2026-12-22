"""Match declared holes to real bores, segment by segment along the pin axis.

physical-engineering's verify_geometry._hole_match looks holes up by their XY
position and requires exactly one bore per position. A pin that passes two
coaxial bores of the same part (the guard and the deck of the palm) breaks that:
both bores sit at the same XY. Here every declared hole carries its own axial
span, and a bore matches only if it is coaxial with the declared hole *and*
overlaps that span, so two segments of one part on one axis are matched
independently.

Adapted from OpenAI community-plugins, plugins/physical-engineering/scripts/verify_geometry.py
(Apache-2.0, commit 7df7a41). Modified: see `match` and THIRD_PARTY_NOTICES.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import build123d as bd

from .evidence import Fault
from .geom import Bore, bore_fill, bores, common_volume, cones, cylinder_z, open_bores, wall_missing

POSITION_TOL = 0.05   # mm: bore axis must be this close to the declared axis to count as "the" hole
DIAMETER_TOL = 0.01   # mm: declared vs. modelled diameter
WALL_MISSING_MAX = 0.05   # estimated: share of the wall that may be open, enough for a small cross hole
WALL_SLICE = 1.0          # mm, estimated: the wall is also judged over its worst 1 mm ...
WALL_SLICE_MAX = 0.35     # ... so that a long good bore cannot average away a short stretch with half a wall
GUIDE_SLOPE = 0.5         # estimated: depth over width; a flatter cone does not lead a pin into the hole
SEARCH_RADIUS = 1.5   # mm: look this far off-axis for a misplaced bore before saying "no hole"


@dataclass
class HoleMatch:
    hole_id: str
    found: bool
    diameter: float | None = None
    z0: float | None = None
    z1: float | None = None
    x: float = 0.0                       # bore axis in the local frame
    y: float = 0.0
    offset: float | None = None          # distance of the bore axis from the pin axis (local origin)
    is_open: bool | None = None
    entry_chamfer: float = 0.0           # radial size of a conical entry at the top (insertion side), 0 = none
    mouth: float | None = None           # height where the opening ends: z1, or the wide end of the cone above it
    faults: list[Fault] = field(default_factory=list)
    gap: str | None = None               # there is a hole, but not all the way round: nothing that takes it as round can be said
    drawn: bool = True                   # False: not in the model, everything here is as the description says

    @property
    def problems(self) -> list[str]:
        return [f.text for f in self.faults] + ([self.gap] if self.gap else [])

    @property
    def ok(self) -> bool:
        return self.found and not self.problems

    @property
    def there(self) -> bool:
        """Found, or some of it."""
        return self.found or self.gap is not None


def _merge(segs: list[Bore]) -> tuple[float, float, float, float, float]:
    """Merge coaxial faces of one bore (a hole wall can be split into several faces)."""
    z0 = min(s.z0 for s in segs)
    z1 = max(s.z1 for s in segs)
    d = max(s.diameter for s in segs)
    x = sum(s.x for s in segs) / len(segs)
    y = sum(s.y for s in segs) / len(segs)
    return x, y, d, z0, z1


def match(hole_id: str, part_local: bd.Shape, decl_xy: tuple[float, float], decl_z: tuple[float, float],
          decl_d: float, part_bores: list[Bore] | None = None) -> HoleMatch:
    """Find the bore for one declared hole. Everything is in the insertion's local frame (axis = Z).

    Modified from verify_geometry._hole_match: matches by axis and axial span instead of a unique XY
    position, reports what is wrong with a bore instead of only "no match", and checks the wall by
    probing the material behind it (`wall_missing`) instead of comparing face areas.
    """
    z_lo, z_hi = min(decl_z), max(decl_z)
    length = z_hi - z_lo
    allb = part_bores if part_bores is not None else bores(part_local)
    near = [b for b in allb if b.parallel and _overlap(b.z0, b.z1, z_lo, z_hi) >= min(0.1, 0.3 * length)]
    coax = [b for b in near if math.hypot(b.x - decl_xy[0], b.y - decl_xy[1]) <= POSITION_TOL]
    m = HoleMatch(hole_id, False)
    if not coax and (part := [b for b in open_bores(part_local, math.hypot(*decl_xy) + POSITION_TOL)
                              if b.offset_from(decl_xy) <= POSITION_TOL and _overlap(b.z0, b.z1, z_lo, z_hi) >= min(0.1, 0.3 * length)]):
        part.sort(key=lambda b: abs(b.diameter - decl_d))
        b = part[0]
        m.x, m.y, m.diameter, m.z0, m.z1 = _merge([q for q in part if abs(q.diameter - b.diameter) <= 1e-6])
        m.offset, m.mouth = math.hypot(m.x, m.y), m.z1
        m.gap = f"这个孔有缺口，没法按整圆判（{b.why}）" if b.degrees < 359.5 else f"这个孔没法按整圆判（{b.why}）"
        if abs(b.diameter - decl_d) > DIAMETER_TOL:
            m.gap += f"；说明写 Ø{decl_d:g}，模型里画的是 {b.diameter:.2f}"
        return m
    if not coax:
        off = [b for b in near if math.hypot(b.x - decl_xy[0], b.y - decl_xy[1]) <= SEARCH_RADIUS]
        tilted = [b for b in allb if not b.parallel and b.offset_from(decl_xy) <= SEARCH_RADIUS and
                  _overlap(b.z0, b.z1, z_lo, z_hi) > 0]
        if not off and tilted:
            m.faults.append(Fault("这里的孔是斜的，和说明写的轴线不平行", "tilted", "斜的孔", len(tilted), ("<=", 0, "说明写的孔和销轴平行"), "处"))
            return m
        if not off:
            m.faults.append(Fault(f"在说明写的位置附近 {SEARCH_RADIUS} mm 内没找到孔", "holes_found", "在说明写的位置和深度找到的孔", 0,
                                  (">=", 1, f"按说明这里有一个孔；在周围 {SEARCH_RADIUS} mm 内、说明写的那段深度上找"), "个"))
            return m
        best = min(off, key=lambda b: math.hypot(b.x - decl_xy[0], b.y - decl_xy[1]))
        coax = [b for b in off if math.hypot(b.x - best.x, b.y - best.y) <= POSITION_TOL]
        dev = math.hypot(best.x - decl_xy[0], best.y - decl_xy[1])
        m.faults.append(Fault(f"孔偏离说明写的轴线 {dev:.2f} mm", "axis_offset", "离说明写的轴线", dev, "holes.POSITION_TOL"))
    # group by diameter: keep the group closest to the declared diameter
    coax.sort(key=lambda b: abs(b.diameter - decl_d))
    group = [b for b in coax if abs(b.diameter - coax[0].diameter) <= 1e-6]
    x, y, d, z0, z1 = _merge(group)
    m.found = True
    m.diameter, m.z0, m.z1 = d, z0, z1
    m.x, m.y = x, y
    m.offset = math.hypot(x, y)
    if abs(d - decl_d) > DIAMETER_TOL:
        m.faults.append(Fault(f"孔径：说明写 {decl_d:g}，模型是 {d:.3f}", "diameter_off", "孔径和说明差", abs(d - decl_d), "holes.DIAMETER_TOL"))
    if m.offset > POSITION_TOL and not m.faults:
        # drawn where declared, but the step's axis misses it
        m.faults.append(Fault(f"孔离销轴 {m.offset:.2f} mm", "pin_axis_offset", "离销轴", m.offset, "holes.POSITION_TOL"))
    m.entry_chamfer, top = _chamfer(part_local, x, y, d / 2, z1, +1)
    m.mouth = top
    _, bottom = _chamfer(part_local, x, y, d / 2, z0, -1)
    # a declared end may sit on the part's face, i.e. at the far end of a chamfer
    short = bottom > z_lo + POSITION_TOL or top < z_hi - POSITION_TOL
    if short and (rest := [b for b in open_bores(part_local, m.offset + POSITION_TOL) if abs(b.diameter - d) <= 1e-4 and b.offset_from((x, y)) <= 1e-4
                           and _overlap(b.z0, b.z1, z_lo, z_hi) > 0]):       # it goes on, only not all the way round
        lo, hi = min(bottom, *(b.z0 for b in rest)), max(top, *(b.z1 for b in rest))
        short = lo > z_lo + POSITION_TOL or hi < z_hi - POSITION_TOL
        m.gap = f"这个孔有缺口，没法按整圆判（有一段{min(rest, key=lambda b: b.degrees).why}）"
    if short:
        m.faults.append(Fault(f"孔只到 z {z0:.2f}–{z1:.2f}，说明写 {z_lo:.2f}–{z_hi:.2f}", "too_short", "比说明写的短",
                              max(bottom - z_lo, z_hi - top), "holes.POSITION_TOL",
                              z=(z_lo + bottom) / 2 if bottom - z_lo >= z_hi - top else (top + z_hi) / 2))
    walls = sorted((b.z0, b.z1) for b in group)
    end = walls[0][1]
    for a, b in walls[1:]:
        if a > end + POSITION_TOL:
            m.faults.append(Fault(f"孔壁在 z {end:.2f}–{a:.2f} 断开了：是两段孔，要分成两条写", "split", "孔壁断开的长度", a - end,
                                  "holes.POSITION_TOL", z=(end + a) / 2))
        end = max(end, b)
    # over the whole declared span: neither a film at an end nor a plug in the chamfer may hide in a tolerance
    fill, at = bore_fill(part_local, d / 2, z_lo, z_hi, x, y)
    m.is_open = fill == 0.0
    if not m.is_open:
        m.faults.append(Fault("孔里有料（被封住或有薄膜）", "filled", "孔里的料", fill, "geom.VOLUME_EPS", "mm³", z=at))
    gone = _wall_gap(part_local, d / 2, x, y, (z0, z1), (max(z0, z_lo), min(z1, z_hi)))
    if gone:
        m.gap = f"这个孔有缺口，没法按整圆判：孔壁不完整，{gone}（开了槽、一边被切掉，或孔口在斜面上）"
    return m


def as_described(hole_id: str, part_local: bd.Shape, xy: tuple[float, float], z: tuple[float, float], d: float, slack: float = 0.0) -> HoleMatch:
    """A hole that is not in the model. All that can be seen is whether there is something it could be in. `slack`: the
    part may be that much bigger than it is drawn."""
    lo, hi = min(z), max(z)
    m = HoleMatch(hole_id, True, d, lo, hi, *xy, math.hypot(*xy), True, mouth=hi, drawn=False)
    core = cylinder_z(d / 2, lo, hi, *xy)
    share = common_volume(part_local, core)[0] / core.volume
    if share < 1 - WALL_MISSING_MAX and not (slack and part_local.distance_to(core) <= slack):
        m.faults.append(Fault(f"模型里没画这个孔，可说明写的地方有 {1 - share:.0%} 不在这个件里面", "outside", "说明写的孔不在件里的部分",
                              (1 - share) * 100, ("<=", WALL_MISSING_MAX * 100, "没画的孔要整段在件的里面（自己推的）"), "%"))
    if m.offset > POSITION_TOL:
        m.faults.append(Fault(f"孔离销轴 {m.offset:.2f} mm", "pin_axis_offset", "离销轴", m.offset, "holes.POSITION_TOL"))
    return m


def _wall_gap(part_local: bd.Shape, r: float, x: float, y: float, found: tuple[float, float],
              declared: tuple[float, float]) -> str | None:
    """Where the wall is too incomplete to count as a hole (in words), or None.

    Judged over the declared span, over the whole wall that was found (later checks take the pin's
    grip from it), and over the worst 1 mm anywhere in it."""
    whole, worst = wall_missing(part_local, r, *found, x, y, WALL_SLICE)
    share = max(whole, wall_missing(part_local, r, *declared, x, y)[0]) if whole > 0 else 0.0
    if share > WALL_MISSING_MAX:
        return f"缺 {share:.0%}"
    if worst > WALL_SLICE_MAX:
        return f"最差的 {WALL_SLICE:g} mm 缺 {worst:.0%}"
    return None


def _chamfer(part_local: bd.Shape, x: float, y: float, r: float, z_end: float, side: int) -> tuple[float, float]:
    """Radial size of the cone that widens the bore at one end (side +1 = entry, -1 = exit), and the
    height where the opening ends (`z_end` itself when there is no cone)."""
    best, end, steep = 0.0, z_end, True
    for c in cones(part_local):
        near, far = (c.z0, c.z1) if side > 0 else (c.z1, c.z0)
        if (math.hypot(c.x - x, c.y - y) <= POSITION_TOL and abs(near - z_end) <= 0.05 and
                c.r_min <= r + 0.02 and c.wide_up == (side > 0)):
            if c.r_max - r > best:
                best, end = c.r_max - r, far
                steep = c.z1 - c.z0 >= GUIDE_SLOPE * (c.r_max - c.r_min)
    return (best if steep else 0.0), end


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))
