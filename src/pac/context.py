"""Geometry of one insertion, in its own frame: the pin axis is local Z through the origin and the
pin moves towards -Z while it is pressed in."""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

import build123d as bd

from . import geom, motion, sleeves
from .evidence import Fault, middle
from .holes import DIAMETER_TOL, POSITION_TOL, SEARCH_RADIUS, WALL_MISSING_MAX, WALL_SLICE, WALL_SLICE_MAX, HoleMatch, as_described, match
from .names import BRASS, called
from .package import APPROACH, Dim, Hole, Package, Step
from .rough import MODEL_SLACK, look, rough_parts
from .shallow import SURFACE_TOL

SWEEP_STEP = 0.5        # mm for extra collision witnesses only; never used to establish clearance
FINE_STEP = 0.1         # mm, extra witnesses on a moving part that is not a stack of cylinders
ENGAGE_MIN = 0.1        # mm: a pin that overlaps a declared hole by less than this is not in it
MEET_TOL = 1e-3          # mm: two holes that lie over each other by no more than this only meet end to end
BISECT_TOL = 0.01       # mm: first contact is located to this resolution
SPEC_TOL = 0.02         # mm: modelled pin diameter vs. standard_parts
LENGTH_TOL = 0.05       # mm: modelled pin length vs. standard_parts
THREAD_OVER = 0.02      # mm, estimated: a screw is never thicker than the size of its thread; this much is rounding
THREAD_UNDER = 0.1      # mm, estimated: how much thinner a screw may measure than the size of its thread, plus the next
SAME_NOMINAL = 0.05     # mm, estimated: two sizes from a drawing that differ by more are not the same nominal size
THREAD_UNDER_SHARE = 0.02   # share of the size, estimated: together a little more than the loosest usual tolerance


THREAD_CORE = 0.75      # share, estimated: a thread may be drawn as a plain hole this much narrower than its size


def _max_interference(declared: str, rules: dict) -> float:
    """Diametral interference a described fit may have; 0 = none."""
    return rules.get(f"{declared}_max_interference", 0.0)


def of_one_size(screw: Dim, thread: Dim) -> bool | None:
    """A screw belongs to a thread of this size. A little thinner is how screws are made; thicker is another size.
    None: only some of the diameters it may have do, or it is a little thin and nobody measured it."""
    def fits(d: float, size: float) -> bool:
        return size - THREAD_UNDER - THREAD_UNDER_SHARE * size - 5e-4 <= d <= size + THREAD_OVER + 5e-4
    ends = [fits(d, size) for d in (screw.lo, screw.hi) for size in (thread.lo, thread.hi)]
    if not any(ends) and (screw.lo > thread.hi or screw.hi < thread.lo):
        return False
    if screw.source != "measured" and thread.hi - screw.value > SAME_NOMINAL + 5e-4:      # M1.6 and M1.7 are two sizes
        return None
    return all(ends) or None


@dataclass(frozen=True)
class Segment:
    """One cylinder of the pin on its axis, where it is once the pin is home."""
    z0: float
    z1: float
    lo: float                # diameter, over the described tolerance
    hi: float


class StepContext:
    """Geometry of one insertion step in its local frame, built lazily and shared by the checks."""

    def __init__(self, pkg: Package, step: Step):
        self.pkg, self.step = pkg, step
        ax = step.raw["axis"]
        self.plane = geom.axis_plane(ax["point"], ax["dir"])
        self.moving = step.part
        self.installed = [n for n in pkg.installed_before(step.id) if n != self.moving]
        self.through = [pkg.holes[h] for h in step.raw["through"]]
        self.approach = float(step.raw.get("approach_mm", APPROACH))

    def local(self, name: str) -> bd.Shape:
        if name not in self._local:         # a copy each: only of the parts that are asked for
            self._local[name] = geom.to_local(self.plane, self.pkg.parts[name].shape)
        return self._local[name]

    @cached_property
    def _local(self) -> dict[str, bd.Shape]:
        return {}

    def hole_local(self, h: Hole) -> tuple[tuple[float, float], tuple[float, float]]:
        a = self.plane.to_local_coords(bd.Vector(*h.start))
        b = self.plane.to_local_coords(bd.Vector(*h.end))
        return ((a.X + b.X) / 2, (a.Y + b.Y) / 2), (a.Z, b.Z)

    @cached_property
    def matches(self) -> dict[str, HoleMatch]:
        out = {}
        cache: dict[str, list] = {}
        for h in self.through:
            if not self.pkg.parts[h.part].usable:
                continue
            shape = self.local(h.part)
            if h.part not in cache:
                cache[h.part] = geom.bores(shape)
            xy, z = self.hole_local(h)
            if not h.modelled:
                out[h.id] = as_described(h.id, shape, xy, z, h.diameter.value, MODEL_SLACK if self.pkg.parts[h.part].model == "schematic" else 0.0)
                continue
            m = out[h.id] = match(h.id, shape, xy, z, h.diameter.value, cache[h.part])
            if h.fit == "thread" and m.found:       # drawn as a plain hole, anywhere from the core of the thread up to its size
                m.faults = [f for f in m.faults if f.key != "diameter_off"]
                least = THREAD_CORE * h.diameter.value
                if not least - DIAMETER_TOL <= m.diameter <= h.diameter.value + DIAMETER_TOL:
                    m.faults.append(Fault(f"螺纹孔：说明写 M{h.diameter.value:g}，模型里的孔是 {m.diameter:.2f}，应该在 {least:.2f}–{h.diameter.value:g}", "thread_size",
                                          "螺纹孔画的孔径", m.diameter, (">=", least, f"公称直径的 {THREAD_CORE:.0%}（自己推的）") if m.diameter < least else
                                          ("<=", h.diameter.value, "螺纹的公称直径")))
        for i, a in enumerate(self.through):        # one bore must not pass for two
            for b in self.through[:i]:
                m, n = out.get(a.id), out.get(b.id)
                if m and n and m.found and n.found and a.part == b.part and math.dist((m.x, m.y, m.z0, m.z1), (n.x, n.y, n.z0, n.z1)) < 1e-3:
                    for one, other in ((m, b), (n, a)):
                        one.faults.append(Fault(f"和 {other.label}（{other.id}）对上的是同一段孔", "same_bore", "对上同一段孔的说明", 2,
                                                ("<=", 1, "说明里每条对着自己的一段孔"), "条"))
        return out

    # --- the moving pin -------------------------------------------------------------------------
    @cached_property
    def pin(self) -> bd.Shape:
        return self.local(self.moving)

    @cached_property
    def pin_box(self) -> bd.BoundBox:
        return self.pin.bounding_box()

    @cached_property
    def pin_shafts(self) -> list[geom.Bore]:
        return [b for b in geom.shafts(self.pin) if b.parallel]

    def shank_faces(self, diameter: Dim) -> list[geom.Bore]:
        """On-axis cylinders of the modelled pin that have the described diameter."""
        return [b for b in self.pin_shafts if b.offset <= POSITION_TOL and
                min(abs(b.diameter - diameter.value), abs(b.diameter - diameter.lo),
                    abs(b.diameter - diameter.hi)) <= SPEC_TOL]

    def shank(self, diameter: Dim) -> tuple[float, float] | None:
        """Heights of the modelled shank."""
        on = self.shank_faces(diameter)
        return (min(b.z0 for b in on), max(b.z1 for b in on)) if on else None

    @cached_property
    def pin_faults(self) -> list[Fault]:
        """What the modelled pin contradicts in the description."""
        out = []
        off, odd = [], 0
        for s in self.pin.solids():
            round_ = [b.offset for b in geom.shafts(s) if b.parallel]
            if not round_:
                odd += 1
            elif min(round_) > POSITION_TOL:
                off.append(min(round_))
        if odd:
            out.append(Fault("销的模型里没有和说明的轴线平行的圆柱面：斜着放，或者不是圆的", "not_round", "没有圆柱面和轴线平行的实体", odd,
                             ("<=", 0, "说明写的是一根圆销，沿这根轴放"), "个"))
        if off:
            out.append(Fault(f"销的模型不在说明写的轴线上（或一个文件里有好几个件，要拆成单件）：最远偏 {max(off):.2f} mm",
                             "pin_axis_offset", "销离说明写的轴线", max(off), "holes.POSITION_TOL"))
        spec = self.pkg.parts[self.moving].spec
        d = self.pkg.spec_dim(self.pkg.standard, spec, "diameter", f"standard_parts.{spec}")
        if d is not None and self.shank(d) is None and not self.pin_shafts:
            pass                                    # said above
        elif d is not None and self.shank(d) is None and off and any(abs(b.diameter - d.value) <= SPEC_TOL for b in self.pin_shafts):
            pass                                    # it is not the size that is wrong
        elif d is not None and self.shank(d) is None:
            have = "、".join(f"{x:.2f}" for x in sorted({round(b.diameter, 2) for b in self.pin_shafts}))
            out.append(Fault(f"销的直径：说明写 {d.value:g}，模型是 {have}", "pin_diameter_off", "销径和说明差",
                             min(abs(b.diameter - x) for x in (d.value, d.lo, d.hi) for b in self.pin_shafts), "context.SPEC_TOL"))
        elif d is not None:
            z0, _ = self.shank(d)
            front = [b.diameter for b in self.pin_shafts
                     if b.offset <= POSITION_TOL and b.z0 < z0 and b.diameter > max(d.value, d.hi) + SPEC_TOL]
            if front:
                out.append(Fault(f"销的直径：说明写 {d.value:g}，模型里先进孔的那一头有 {max(front):.2f}", "pin_front_off",
                                 "先进孔的那一头比说明粗", max(front) - max(d.value, d.hi), "context.SPEC_TOL"))
        n = self.pkg.spec_dim(self.pkg.standard, spec, "length", f"standard_parts.{spec}")
        size = self.pin_box.max.Z - self.pin_box.min.Z
        if n is not None and not min(n.lo, n.value) - LENGTH_TOL <= size <= max(n.hi, n.value) + LENGTH_TOL:
            out.append(Fault(f"销的长度：说明写 {n.value:g}，模型是 {size:.2f}", "pin_length_off", "销长和说明差",
                             max(min(n.lo, n.value) - size, size - max(n.hi, n.value)), "context.LENGTH_TOL"))
        return out

    @cached_property
    def pin_mismatch(self) -> list[str]:
        return [f.text for f in self.pin_faults]

    def world(self, z: float, x: float = 0.0, y: float = 0.0) -> bd.Vector:
        """The point at local height z, on the pin axis unless told otherwise, in the frame of the package."""
        return self.plane.from_local_coords(bd.Vector(x, y, z))

    def contact(self, part: str, shift: float) -> bd.Vector:
        """A point in what the pin, moved by `shift` along its axis from where it ends up, has in common with a part."""
        both = geom.common_pieces(self.obstacle(part), bd.Pos(0, 0, shift) * self.pin)
        return self.plane.from_local_coords(geom.inside_point(max(both, key=lambda s: abs(s.volume))))

    def fault_point(self, h: Hole, f: Fault):
        """Where to show a fault of a hole: at its height, or in the middle of the hole."""
        m = self.matches[h.id]
        return middle(h) if f.z is None else self.world(f.z, m.x, m.y)

    def depth(self, h: Hole) -> float:
        """How deep the pin has come into a declared hole once it is home, as `not_reached` sees it."""
        lo, hi = sorted(self.hole_local(h)[1])
        return max(0.0, max((min(b.z1, hi) - max(b.z0, lo) for b in self.pin_shafts if b.offset <= POSITION_TOL), default=0.0))

    @cached_property
    def pin_problems(self) -> list[str]:
        """Why the modelled pin cannot be used: it contradicts the description, or it is not a plain
        round pin (a flat, a slot, a groove), which the checks cannot judge."""
        out = list(self.pin_mismatch)
        spec = self.pkg.parts[self.moving].spec
        d = self.pkg.spec_dim(self.pkg.standard, spec, "diameter", f"standard_parts.{spec}")
        # without a described diameter the longest cylinder stands in: a flat pin is no rounder for it
        on = [b for b in self.pin_shafts if b.offset <= POSITION_TOL]
        same = self.shank_faces(d) if d is not None else [
            b for b in on if abs(b.diameter - max(on, key=lambda q: q.z1 - q.z0).diameter) <= SPEC_TOL]
        if same:
            b, z0, z1 = same[0], min(q.z0 for q in same), max(q.z1 for q in same)
            gone, worst = geom.shaft_missing(self.pin, b.diameter / 2, z0, z1, b.x, b.y)
            if gone > WALL_MISSING_MAX or worst > WALL_SLICE_MAX:
                much = f"外皮缺 {gone:.0%}、最差的 1 mm 缺 {worst:.0%}"
                out.append(f"销外面有花纹，不是整圆（{much}），按圆的算不准" if called(self.pkg, self.step) == BRASS else
                           f"销不是整根圆的，{much}（削扁、开了槽），按圆销算不准")
            # what sits in the holes has to be the shank itself, or a hole too small for it goes unnoticed
            # (a head or a collar is thicker, and shows up as a collision)
            d0 = b.diameter
            for h in self.through:
                lo, hi = sorted(self.hole_local(h)[1])
                other = [q.diameter for q in on if q.diameter < d0 - SPEC_TOL and min(q.z1, hi) - max(q.z0, lo) >= ENGAGE_MIN]
                if other:
                    out.append(f"销在{h.label}（{h.id}）里的那段是 {min(other):.2f}，不是 {d0:.2f}")
                    continue
                # any other shape: the skin at the shank's radius is missing, but for a point or a rounded end
                lo, hi = max(lo, self.pin_box.min.Z + d0), min(hi, self.pin_box.max.Z - d0 / 2)
                if hi - lo >= ENGAGE_MIN:
                    gone, worst = geom.shaft_missing(self.pin, d0 / 2, lo, hi, b.x, b.y)
                    if gone > WALL_MISSING_MAX or worst > WALL_SLICE_MAX:
                        out.append(f"销在{h.label}（{h.id}）里的那段不是 {d0:.2f} 的圆柱，外皮缺 {max(gone, worst):.0%}")
        return out

    @cached_property
    def passed(self) -> list[Hole]:
        """Declared holes the pin went through on its way and is no longer in once it is home."""
        out = []
        for h in self.through:
            (x, y), z = self.hole_local(h)
            room = geom.cylinder_z(h.diameter.value / 2, min(z), max(z), x, y)
            if h not in self.not_reached and geom.common_volume(self.pin, room)[0] < 0.01:
                out.append(h)
        return out

    @cached_property
    def not_reached(self) -> list[Hole]:
        """Declared holes the pin has not come to once it is home; all of them when it is in none.
        A hole it has passed (a ring that only the way in goes through) is fine."""
        on = [b for b in self.pin_shafts if b.offset <= POSITION_TOL]
        tip = min((b.z0 for b in on), default=math.inf)
        spans = [(h, sorted(self.hole_local(h)[1])) for h in self.through]
        if not any(min(b.z1, hi) - max(b.z0, lo) >= ENGAGE_MIN for b in on for _, (lo, hi) in spans):
            return list(self.through)
        return [h for h, (_, hi) in spans if hi - tip < ENGAGE_MIN]

    @property
    def gaps(self) -> str | None:
        """The holes of this step that are not round all the way: how the pin sits in those nobody can say, in the others it can be said."""
        return "；".join(f"{h.label}（{h.id}）{m.gap}" for h in self.through if (m := self.matches.get(h.id)) and m.gap) or None

    @cached_property
    def undeclared(self) -> list[dict]:
        """Those the step should have listed: `unlisted`, but for what a sleeve keeps the pin off."""
        return [u for u, by in self.unlisted if by is None]

    @cached_property
    def hidden(self) -> list[dict]:
        return [by for _, by in self.unlisted if by is not None]

    @cached_property
    def unlisted(self) -> list[tuple[dict, dict | None]]:
        """Bores the pin goes through (or past) that the step does not list, those with a gap in the wall too; and what keeps the pin off."""
        r_pin = max((b.diameter for b in self.pin_shafts if b.offset <= POSITION_TOL), default=0.0) / 2
        r_pin = max([r_pin] + [geom.reach_from_axis(self.local(n)) for n in self.step.raw.get("with", []) if self.pkg.parts[n].usable])      # a washer goes in with it
        out, self._wider = [], []
        for n in self.installed:
            if not self.pkg.parts[n].usable:
                continue
            known = [m for h, m in self.matches.items() if self.pkg.holes[h].part == n and m.found]
            near = r_pin + 0.5 + (MODEL_SLACK if self.pkg.parts[n].model == "schematic" else 0.0)
            whole = geom.bores(self.local(n))
            for b in whole + geom.open_bores(self.local(n), SEARCH_RADIUS):
                if (not b.parallel or b.offset > SEARCH_RADIUS or b.diameter / 2 > near or
                        b.z1 - max(b.z0, self.pin_box.min.Z) <= 0.1):
                    continue
                # where the step between two ends is not square they do lie over each other: it is the same one when it is as wide, or is over there
                if any(min(b.z1, m.z1) - max(b.z0, m.z0) > MEET_TOL and (abs(b.diameter - m.diameter) <= DIAMETER_TOL and math.hypot(b.x - m.x, b.y - m.y) <= POSITION_TOL or
                                                                       max(m.z0 - max(b.z0, self.pin_box.min.Z), b.z1 - m.z1) <= 0.1) for m in known):
                    continue
                if any(max(m.z0 - b.z1, b.z0 - m.z1) <= MEET_TOL and b.diameter > m.diameter and math.hypot(b.x - m.x, b.y - m.y) <= POSITION_TOL for m in known) and self._only_wider(n, b):
                    continue            # a listed hole that goes on wider, for the head say
                why = b.why if isinstance(b, geom.OpenBore) else None
                asked = [q for q in whole if q.z1 - max(q.z0, self.pin_box.min.Z) > 0.1]
                if why and b.z1 - b.z0 <= WALL_SLICE and any(math.hypot(b.x - q.x, b.y - q.y) < 1e-3 and abs(b.diameter - q.diameter) < 1e-3 and
                                                             max(q.z0 - b.z1, b.z0 - q.z1) < 0.01 for q in [*asked, *known]):
                    continue            # the end of a round hole where something cuts into it
                out.append(({"part": n, "diameter": round(b.diameter, 3), "z": [round(b.z0, 3), round(b.z1, 3)],
                            "offset_mm": round(b.offset, 3)} | ({"open": why} if why else {}) | ({"maybe": True} if b.diameter / 2 > r_pin + 0.5 else {}),
                            None if why else sleeves.hides(self, n, b)))
        return out

    @property
    def wider(self) -> list[tuple[str, float, bool]]:
        """The wider ends of listed holes that are not asked for: the part, the diameter, whether the head of the screw goes in."""
        return list(dict.fromkeys(self._wider)) if self.unlisted is not None else []

    def _only_wider(self, part: str, bore) -> bool:
        """Whether nothing can be tight in this end of a hole, which only goes on wider: whatever of the pin is in it is loose there with every size at its
        worst, or it is the head of a screw, round which `head` asks for room, whatever comes of that. Nothing else is in there, or meant to be."""
        shank = [s.hi for s in self.segments if s.z0 < self.seat - 1e-6]
        if self.pin_problems or not shank or self._something_in(part, bore):
            return False
        def rough(n: str) -> float:
            return 2 * SURFACE_TOL if self.pkg.parts[n].kind == "printed" else 0.0
        body, low, r = self.local(part), self.pin_box.min.Z - 1, (max(shank) + rough(self.moving)) / 2
        loose = max(self.pkg.fit_rules["slip_max_clearance"], 2 * (bore.offset + POSITION_TOL)) + rough(part) + (2 * MODEL_SLACK if self.pkg.parts[part].model != "exact" else 0.0)
        top = min(bore.z1, self.seat)
        if bore.diameter - 2 * r <= loose or top - bore.z0 > MEET_TOL and geom.common_volume(body, geom.cylinder_z(r + loose / 2, bore.z0 + MEET_TOL, top))[0] > geom.VOLUME_EPS:
            return False                # the wall may be round for a part of the way only, and closer beside that
        if geom.common_volume(self.pin, geom.cylinder_z(r + 50, low, self.seat - 1e-3) - geom.cylinder_z(max(shank) / 2 + 0.01, low - 1, self.seat + 1))[0] > geom.VOLUME_EPS:
            return False                # a taper, a square neck
        for n in self.step.raw.get("with", []):         # washers, which `head` does not count
            size = self.pkg.spec_dim(self.pkg.standard, self.pkg.parts[n].spec, "outer_diameter", "") if self.pkg.parts[n].spec else None
            if not self.pkg.parts[n].usable or bore.diameter - max(2 * geom.reach_from_axis(self.local(n)), size.hi if size else 0.0) - rough(n) <= loose:
                return False
        headed = min(bore.z1, self.pin_box.max.Z) > self.seat + MEET_TOL
        if headed and not any(h.fit in ("thread", "self_tap") for h in self.through):
            return False
        self._wider.append((part, round(bore.diameter, 3), headed))
        return True

    def _something_in(self, part: str, bore) -> bool:
        """Whether another part is in this end of a hole when the pin comes, or the description has one there: a nut, a sleeve, that may be missing."""
        for h in self.pkg.holes.values():
            (x, y), z = self.hole_local(h)
            if not (h.part == part and h in self.through) and math.hypot(x, y) <= SEARCH_RADIUS and min(bore.z1, max(z)) - max(bore.z0, min(z)) > MEET_TOL:
                return True
        room = geom.cylinder_z(bore.diameter / 2 - 0.01, bore.z0 + 0.01, bore.z1 - 0.01, bore.x, bore.y)
        return any(not self.pkg.parts[n].usable or geom.common_volume(self.local(n), room)[0] > geom.VOLUME_EPS for n in self.installed if n != part)

    @cached_property
    def segments(self) -> list[Segment]:
        """Every on-axis cylinder of the pin, from the tip up. The described tolerance goes for the shank
        and for whatever is turned thicker or thinner along with it."""
        on = [b for b in self.pin_shafts if b.offset <= POSITION_TOL]
        spec = self.pkg.parts[self.moving].spec
        d = self.pkg.spec_dim(self.pkg.standard, spec, "diameter", f"standard_parts.{spec}")
        same = self.shank_faces(d) if d is not None else []
        if not same:
            return sorted((Segment(b.z0, b.z1, b.diameter, b.diameter) for b in on), key=lambda s: s.z0)
        base = max(same, key=lambda b: b.z1 - b.z0).diameter
        out = []
        for b in on:
            more = b.diameter - base if abs(b.diameter - base) > SPEC_TOL else 0.0
            out.append(Segment(b.z0, b.z1, min(d.lo, d.value) + more, max(d.hi, d.value) + more))
        return sorted(out, key=lambda s: s.z0)

    @cached_property
    def seat(self) -> float:
        """Height of the underside of the head: the topmost cylinder and what is as wide right under it, a washer drawn
        along with it. The top of the pin when it has no head. A shoulder further down, or a thin tip, is none."""
        # a washer and the shank under it may end at one height but for the last digit: the washer first, or it is overlooked
        segments = sorted(self.segments, key=lambda s: (round(s.z1, 4), s.lo), reverse=True)
        spec = self.pkg.parts[self.moving].spec
        d = self.pkg.spec_dim(self.pkg.standard, spec, "diameter", f"standard_parts.{spec}")
        top = segments[0]
        if top.lo <= (d.value if d else min(s.lo for s in segments)) + 0.5:
            return self.pin_box.max.Z
        seat = top.z0
        for s in segments[1:]:
            if s.lo < top.lo or s.z1 < seat - 0.5:
                break
            seat = min(seat, s.z0)
        return seat

    def known_bores(self, name: str) -> list[tuple[float, float, float]]:
        """(z0, z1, diameter) of the round bores of a part around the pin axis, declared or not."""
        if name not in self._known:
            spans = [(b.z0, b.z1, b.diameter) for b in geom.bores(self.local(name)) if b.parallel and b.offset <= SEARCH_RADIUS]
            spans += [(m.z0, m.z1, m.diameter) for h, m in self.matches.items() if m.found and self.pkg.holes[h].part == name]
            self._known[name] = spans
        return self._known[name]

    @cached_property
    def _known(self) -> dict[str, list[tuple[float, float, float]]]:
        return {}

    def snug(self, direction: int, end: float, names: list[str]) -> list[str]:
        """Parts that touch the pin's skin other than in a round bore while the pin travels between home
        and `end` (the height it reaches above, direction +1, or below, -1): a square opening, a slot, a
        clip. Nothing else notices them, because a snug fit does not overlap. Every cylinder of the pin is
        looked at with its own radius over the heights it passes."""
        out = []
        for n in names:
            if any(self._touches(n, s, *((s.z0, end) if direction > 0 else (end, s.z1))) for s in self.segments):
                out.append(n)
        return out

    def snug_text(self, name: str) -> str:
        p = self.pkg.parts[name]
        return f"{p.label} 是示意模型，离销走的路不到 {MODEL_SLACK:g} mm，实物会不会贴着销说不准" if p.model == "schematic" else f"{p.label} 有贴着销的地方，不是说明里的圆孔"

    def _touches(self, name: str, s: Segment, z0: float, z1: float) -> bool:
        r = (s.hi + self.pkg.fit_rules["tight_max_clearance"]) / 2
        if self.pkg.parts[name].model == "schematic" and name not in {h.part for h in self.through if not h.modelled}:    # may be there, may be not; a hole that is only said is known
            return geom.common_volume(self.local(name), geom.cylinder_z(r + MODEL_SLACK, z0, z1))[0] > 1e-4
        gaps, at = [], z0
        for lo, hi, d in sorted(self.known_bores(name)):
            if d / 2 <= s.hi / 2 + 0.5:             # in a wider one the pin's skin touches nothing anyway
                gaps.append((at, lo - 0.1))         # a chamfer starts at the bore's own radius
                at = max(at, hi + 0.1)
        gaps.append((at, z1))
        return any(min(b, z1) - a > 0.01 and
                   geom.common_volume(self.local(name), geom.cylinder_z(r, a, min(b, z1)))[0] > 1e-4 for a, b in gaps)

    @cached_property
    def snug_on_the_way(self) -> list[str]:
        top = max(z for h in self.through for z in self.hole_local(h)[1]) + self.approach + self.pin_box.size.Z
        return self.snug(+1, top, [n for n in self.installed if self.pkg.parts[n].usable])

    @cached_property
    def _relieved(self) -> dict[str, bd.Shape]:
        return {}

    def obstacle(self, name: str) -> bd.Shape:
        """An installed part as the moving pin sees it: the wall of a bore described as tight or
        self-tapping gives way by the allowed interference, that of a thread up to the largest size it may have, and
        nothing else does. Only a thin ring of the wall is taken off, so material inside the bore or
        beyond the allowance still blocks."""
        if name not in self._relieved:
            shape = self.local(name)
            for h in self.through:
                m = self.matches.get(h.id)
                if h.part != name or m is None or not m.found:
                    continue
                give = _max_interference(h.fit, self.pkg.fit_rules) / 2
                if h.fit == "thread":               # the screw is drawn at its full size, the thread as a hole
                    give = max(0.0, h.diameter.hi + THREAD_OVER - m.diameter) / 2
                if not m.drawn:                     # said to be there: cut it out as said
                    shape = geom.cut_solids(shape, geom.cylinder_z(m.diameter / 2 + give, m.z0, m.z1, m.x, m.y))
                    continue
                if give <= 0:
                    continue
                r, z0, z1 = m.diameter / 2, m.z0 - give, m.z1 + give
                ring = (geom.cylinder_z(r + give, z0, z1, m.x, m.y) -
                        geom.cylinder_z(max(r - 0.005, 1e-3), z0 - 1, z1 + 1, m.x, m.y))
                shape = geom.cut_solids(shape, ring)
            self._relieved[name] = shape
        return self._relieved[name]

    def make_room(self, h: Hole) -> None:
        """From here on the wall of this hole is in nobody's way, as far as it is said or drawn to go with what widens it at its
        ends, nor when the pin gives way as far as `shallow` tries. The rest of its part is, and so is what was left inside the bore."""
        m = self.matches.get(h.id)
        seen = bool(m and m.found and m.drawn)
        ends = [*self.hole_local(h)[1], *(z for z in ((m.z0, m.z1, m.mouth, m.foot) if seen else ()) if z is not None)]
        low, high = min(ends) - LENGTH_TOL, max(ends) + LENGTH_TOL
        room = geom.cylinder_z(self.pin_radius + 2 * SURFACE_TOL, low, high)
        if seen:
            room -= geom.cylinder_z(max(m.diameter / 2 - 0.005, 1e-3), low - 1, high + 1, m.x, m.y)
        self._relieved[h.part] = geom.cut_solids(self.obstacle(h.part), room)

    # --- parts that are not drawn as they are ----------------------------------------------------
    @cached_property
    def pin_radius(self) -> float:
        return max([geom.reach_from_axis(self.pin), *(s.hi / 2 for s in self.segments)])

    def rough(self, names: list[str], rods: list[tuple[float, float, float]], use: str, solid: bool = True, relieved: bool = False) -> list[dict]:
        """What the parts among `names` that are not drawn as they are say about a path (see rough.py), given as rods
        (radius, from, to): it can be wider in one place than in another. `solid`: what goes there is, in the middle.
        `relieved`: the holes of this step in such a part are where the description says."""
        wide = max(rod[0] for rod in rods) + MODEL_SLACK + 0.1

        def beside(n: str) -> bd.Shape:
            """The part without what is around the holes it is said to have: how close that comes is known."""
            shape = self.obstacle(n)
            for m in (self.matches[h.id] for h in self.through if h.part == n and not h.modelled):
                shape = geom.cut_solids(shape, geom.cylinder_z(wide, m.z0 - MODEL_SLACK, m.z1 + 0.01, m.x, m.y))
            return shape
        own = {h.part for h in self.through if not h.modelled} if relieved else set()
        rows = [look(self.pkg, n, self.obstacle(n) if relieved else self.local(n), rods, use, solid, beside(n) if n in own and self.pkg.parts[n].model == "schematic" else None)
                for n in rough_parts(self.pkg, names)]
        for r in rows:          # there is a hole where the model has none: it may let it through
            if r["verdict"] == "blocks" and (said := self._undrawn_on(r["part"], rods)):
                r.update(verdict="unsure", undrawn=said)
        return rows

    def _undrawn_on(self, name: str, rods: list[tuple[float, float, float]]) -> str | None:
        """A hole nobody drew that one of the rods may go through: along it, over it, and not too narrow. Of a pin that
        is not a stack of cylinders the rod is as wide as its widest corner; what goes through may be the thinnest part."""
        if rods[0][0] == self.pin_radius and not geom.plain_stack(self.pin, self.pin_shafts):
            rods = [(r, z0, z1, min((s.lo for s in self.segments), default=0.0)) for r, z0, z1 in rods]
        else:
            rods = [(r, z0, z1, 2 * r) for r, z0, z1 in rods]
        for h in self.pkg.holes.values():
            if h.part == name and not h.modelled:
                a, b = (self.plane.to_local_coords(bd.Vector(*p)) for p in (h.start, h.end))
                d = b - a
                if abs(d.Z) > 0.99 * d.length and any(min(z1, max(a.Z, b.Z)) > max(z0, min(a.Z, b.Z)) and max(h.diameter.hi, h.diameter.value) > d_min - 0.5 and
                                                      min(math.hypot(p.X, p.Y) for p in (a, b)) < r + h.diameter.value / 2 for r, z0, z1, d_min in rods):
                    return h.label
        return None

    def swept(self, low: float, high: float) -> list[tuple[float, float, float]]:
        """The rods the pin sweeps when it goes `low` further down and `high` further up than where it ends up."""
        z0, z1 = self.pin_box.min.Z, self.pin_box.max.Z
        if not self.segments or not geom.plain_stack(self.pin, self.pin_shafts):
            return [(self.pin_radius, z0 - low, z1 + high)]
        last = max(self.segments, key=lambda s: s.z1)
        return [(s.hi / 2, (z0 if s is self.segments[0] else s.z0) - low, (z1 if s is last else s.z1) + high) for s in self.segments]

    def pin_solid(self, direction: int) -> bool:
        """Is the end that goes first, up (+1) or down (-1), solid on the axis: a tube goes over a post. Looked at a little
        behind the end: a point is solid."""
        end = self.pin_box.max.Z if direction > 0 else self.pin_box.min.Z
        core = geom.cylinder_z(0.02, *sorted((end - 0.2 * direction, end - 0.7 * direction)))
        return geom.common_volume(self.pin, core)[0] > 0.9 * core.volume

    @cached_property
    def sweep_step(self) -> float:
        """Never longer than half the thinnest solid or collar of the moving part, and short when a
        flange, cone or barb sticks out: such a shape can touch over a very short stretch only."""
        if not geom.plain_stack(self.pin, self.pin_shafts):
            return FINE_STEP
        thin = [s.bounding_box().size.Z for s in self.pin.solids()]
        thin += [b.z1 - b.z0 for b in self.pin_shafts if b.z1 - b.z0 > 0.05]
        return max(0.05, min([SWEEP_STEP] + [t / 2 for t in thin]))

    def _obstacle_body(self, name: str) -> geom.Body:
        if name not in self._bodies:
            self._bodies[name] = geom.body(self.obstacle(name))
        return self._bodies[name]

    @cached_property
    def _bodies(self) -> dict[str, geom.Body]:
        return {}

    def hit(self, shape: bd.Shape | geom.Body, names: list[str]) -> tuple[str, float, bd.BoundBox] | None:
        """First obstacle (by name order) that intersects `shape`."""
        me = geom.body(shape)
        for n in names:
            vol, box = geom.common_volume(self._obstacle_body(n), me)
            if vol > 0:
                return n, vol, box
        return None

    def sweep(self, shape: bd.Shape, names: list[str], direction: float, length: float, start: float = 0.0, step: float | None = None):
        """Move `shape` along local Z by `direction`*t, t from `start` to `start`+`length`.
        Returns None if the whole path is clear, else (t_first_contact, part, volume, box)."""
        if length <= 0:
            raise ValueError(f"nothing to sweep: travel {length:.3f} mm")

        me = motion.Part(shape)
        first = doubt = None
        for name in names:
            fixed = motion.Part(self.obstacle(name), self._obstacle_body(name))
            result = motion.travel(me, fixed, name, direction * start, direction * (start + length), probe_step=step or self.sweep_step)
            if result.reason:
                doubt = doubt or result.reason
            elif result.at is not None:
                t = result.at * direction
                if first is None or t < first[0]:
                    first = t, name, *result.volume_box()
        if not first and doubt:
            raise motion.Unproved(doubt)
        return first


def _undeclared_text(pkg: Package, ctx: StepContext) -> str:
    return "、".join(dict.fromkeys(f"{pkg.parts[u['part']].label} Ø{u['diameter']:.2f}" + (f"（{u['open']}，认不准）" if "open" in u else "") for u in ctx.undeclared))
