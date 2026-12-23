"""A hole that the pin cannot touch, because a nut or a sleeve that sits in it is round the pin.

Such a hole need not be listed: what is asked with a hole that nobody listed is whether it is one more tight place, and there it is none. Along the
part of it that the sleeve covers there is metal all round the pin. Where the sleeve does not reach, the hole has to be loose. Every size is taken
at its worst. Nothing else is said here: whether the sleeve itself stays in, and what the tip runs into further on, have checks of their own.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from . import fixing, geom
from .holes import POSITION_TOL
from .package import Dim, Hole
from .shallow import SURFACE_TOL

if TYPE_CHECKING:
    from .context import StepContext

WALL = 0.2              # mm: a sleeve that has less than this all round the pin may be cut open, or a mere sheet
CLEAR = 0.01            # mm: the wall of its hole is not cut along itself
SITS = ("heat_set", "tight", "self_tap", "thread")      # a sleeve that went into a hole like this is held there


def hides(ctx: StepContext, part: str, bore: geom.Bore) -> dict | None:
    """The sleeve that keeps the pin off this hole of a part, and how: None when it may be touched."""
    pkg = ctx.pkg
    if pkg.parts[part].model != "exact" or pkg.parts[part].soft or bore.offset > POSITION_TOL or ctx.pin_problems or (more := _longer(ctx)) is None:
        return None
    low, top = max(bore.z0, ctx.pin_box.min.Z - more), bore.z1
    if (thick := _thickest(ctx, bore, more)) is None:
        return None
    room = bore.diameter - (2 * SURFACE_TOL if pkg.parts[part].kind == "printed" else 0.0) - thick
    # drawn beside each other they leave less on one side, however little the package calls loose
    loose = room > max(pkg.fit_rules["slip_max_clearance"], 2 * (bore.offset + POSITION_TOL))
    for h in ctx.through:
        m, sleeve = ctx.matches.get(h.id), pkg.parts[h.part]
        if (h.part == part or m is None or not m.found or not m.drawn or m.gap or m.faults or not sleeve.usable or sleeve.model != "exact" or sleeve.soft
                or max(m.offset, math.hypot(m.x - bore.x, m.y - bore.y)) > POSITION_TOL or (inner := max(m.diameter, thick) / 2 + CLEAR) + WALL > bore.diameter / 2 + POSITION_TOL
                or not _sits(ctx, h, part) or (less := _shorter(ctx, h.part)) is None):
            continue
        z0, z1 = max(low, m.z0 + less), min(top, m.z1 - less)
        if z1 - z0 < geom.SKIN_TOL:
            continue
        out = [(a, b) for a, b in ((low, z0), (z1, top)) if b - a > geom.SKIN_TOL]
        if out and not loose:
            continue
        # outside of the pin, not of the hole: a thread is drawn narrower than the screw that goes into it
        wall = geom.cylinder_z(inner + WALL, z0, z1, m.x, m.y) - geom.cylinder_z(inner, z0 - 1, z1 + 1, m.x, m.y)
        if geom.left_over(wall, [geom.body(ctx.local(h.part))]) > geom.VOLUME_EPS:
            continue
        return {"part": part, "diameter": round(bore.diameter, 3), "by": h.part, "covered": [round(z0, 3), round(z1, 3)], "covered_mm": round(z1 - z0, 3),
                "open_mm": round(sum(b - a for a, b in out), 3), "room_mm": round(room, 3)}
    return None


def text(pkg, rows: list[dict]) -> str:
    def one(u: dict) -> str:
        beyond = f"，露出 {u['open_mm']:.2f} mm，孔比销大 {u['room_mm']:.2f}（都按最不利算），碰不到" if u["open_mm"] else "，碰不到"
        return f"{pkg.parts[u['part']].label} Ø{u['diameter']:.2f} 不用写：{pkg.parts[u['by']].label} 整圈包住 {u['covered_mm']:.2f} mm{beyond}"
    return "；".join(map(one, rows))


def _thickest(ctx: StepContext, bore: geom.Bore, more: float) -> float | None:
    """The diameter of all of the pin that may get into this hole, `more` lower than it is drawn; not a head that is too wide for it. None when there is
    more to it than round lengths: a countersunk or a square head, a taper."""
    pkg, spec = ctx.pkg, ctx.pkg.parts[ctx.moving].spec
    d = pkg.spec_dim(pkg.standard, spec, "diameter", f"standard_parts.{spec}")
    head = min((s.lo for s in ctx.segments if s.z1 > ctx.seat), default=0.0)
    end = max(bore.z1, min(bore.z1 + more, ctx.seat)) if head > bore.diameter + 2 * SURFACE_TOL else bore.z1 + more
    on = [b for b in ctx.pin_shafts if b.offset <= POSITION_TOL and b.z0 < end]
    if d is None or not d.trusted or not on:
        return None
    low = ctx.pin_box.min.Z - 1
    wide = math.hypot(*(max(abs(a), abs(b)) for a, b in ((ctx.pin_box.min.X, ctx.pin_box.max.X), (ctx.pin_box.min.Y, ctx.pin_box.max.Y)))) + 1
    drawn = max(b.diameter for b in on) / 2 + CLEAR
    if wide > drawn and geom.common_volume(ctx.pin, geom.cylinder_z(wide, low, end) - geom.cylinder_z(drawn, low - 1, end + 1))[0] > geom.VOLUME_EPS:
        return None
    return max(s.hi for s in ctx.segments if s.z0 < end)


def _worst(d: Dim | None) -> bool:
    return d is None or d.trusted


def _longer(ctx: StepContext) -> float | None:
    """How much further than drawn the tip may be, as in `overrun`; None when nobody can say."""
    pkg, spec = ctx.pkg, ctx.pkg.parts[ctx.moving].spec
    long_, head = (pkg.spec_dim(pkg.standard, spec, k, f"standard_parts.{spec}") for k in ("length", "head_height"))
    if long_ is None or not ctx.segments or not _worst(long_) or not _worst(head):
        return None
    most = max(long_.hi, long_.value)
    return max(0.0, most - ctx.pin_box.size.Z, *([most - min(head.lo, head.value) - (ctx.seat - ctx.pin_box.min.Z)] if head else []))


def _shorter(ctx: StepContext, name: str) -> float | None:
    """How much less far than drawn the sleeve may reach, at either end."""
    pkg, spec = ctx.pkg, ctx.pkg.parts[name].spec
    long_ = pkg.spec_dim(pkg.standard, spec, "length", f"standard_parts.{spec}") if spec else None
    if not _worst(long_):
        return None
    return 0.0 if long_ is None else max(0.0, ctx.local(name).bounding_box().size.Z - min(long_.lo, long_.value))


def _sits(ctx: StepContext, h: Hole, part: str) -> bool:
    """Whether the description says how the sleeve is held in this very part."""
    pkg = ctx.pkg
    for s in pkg.steps:
        if s.id == ctx.step.id:
            return False
        if s.action == "insert" and s.part == h.part and any((x := pkg.holes[i]).part == part and x.fit in SITS for i in s.raw["through"]):
            return True
        if s.action == "state" and {h.part, part} <= set(s.brings) or (
                s.action == "place" and s.part == h.part and isinstance(how := s.raw.get("secured_by"), dict) and fixing.stops(how)):        # a sentence says anything
            return True
    return False
