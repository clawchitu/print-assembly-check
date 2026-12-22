"""What comes along under the head of a screw: washers have to sit around it, one by one, between the head and the first hole."""
from __future__ import annotations

from . import geom
from .context import StepContext
from .evidence import Fault
from .holes import POSITION_TOL
from .package import Dim

# these say that it does not go round the screw, or not on top of the hole; the others, that it is drawn in another place
WHATEVER_HEAD = ("washer_too_narrow", "washer_too_small")          # these do not ask how wide or high the head is
WONT_FIT = ("washer_overlap", "washer_too_narrow", "washer_too_wide", "washer_too_small")


def washer_faults(ctx: StepContext, screw: Dim) -> list[Fault]:
    out = []
    first = ctx.matches.get(ctx.through[0].id)
    top = max(ctx.hole_local(ctx.through[0])[1]) if first is None or first.mouth is None else first.mouth
    head = ctx.seat
    under, wide = ctx.step.raw.get("with", []), geom.reach_from_axis(ctx.pin)
    for n in under:
        shape, label = ctx.local(n), ctx.pkg.parts[n].label
        for other, what in ((ctx.pin, "螺丝"), *((ctx.local(k), ctx.pkg.parts[k].label) for k in under[:under.index(n)])):
            if vol := geom.common_volume(shape, other)[0]:
                out.append(Fault(f"{label} 和 {what} 重叠", "washer_overlap", f"{label} 和 {what} 重叠", vol, "geom.VOLUME_EPS", "mm³"))
        holes = [b for b in geom.bores(shape) if b.parallel]
        off = min((b.offset for b in holes), default=None)
        if off is None:
            continue            # split, or not round inside: see `washers_open`
        if off > POSITION_TOL:
            out.append(Fault(f"{label} 离螺丝的轴线 {off:.2f} mm", "washer_offset", f"{label} 离螺丝的轴线", off, "holes.POSITION_TOL"))
            continue
        inner = min(b.diameter for b in holes if b.offset <= POSITION_TOL)
        if inner < max(screw.hi, screw.value):
            out.append(Fault(f"{label} 的孔 {inner:.2f}，比螺丝细", "washer_too_narrow", f"{label} 的孔径", inner, (">=", max(screw.hi, screw.value), "垫片要套得进螺丝")))
        elif inner >= 2 * wide:
            out.append(Fault(f"{label} 的孔 {inner:.2f}，比螺丝头大，套不住", "washer_too_wide", f"{label} 的孔径", inner, ("<", round(2 * wide, 3), "垫片要被螺丝头压住")))
        if first is not None and first.found and 2 * geom.reach_from_axis(shape) <= first.diameter:
            out.append(Fault(f"{label} 比第一层孔小，会掉进孔里", "washer_too_small", f"{label} 的外径", 2 * geom.reach_from_axis(shape), (">", round(first.diameter, 3), "垫片要搁在第一层孔的边上")))
        box = shape.bounding_box()
        beyond = max(box.max.Z - head, top - box.min.Z)
        if beyond > POSITION_TOL:
            out.append(Fault(f"{label} 不在螺丝头和第一层孔之间，差 {beyond:.2f} mm", "washer_place", f"{label} 伸到外面", beyond, "holes.POSITION_TOL"))
    return out


def washers_open(ctx: StepContext) -> list[str]:
    """Washers of which nobody can tell whether they go around the screw."""
    return [f"{ctx.pkg.parts[n].label} 上没有一整圈的孔（开口的弹簧垫圈也是这样），套不套得住螺丝看不出来"
            for n in ctx.step.raw.get("with", []) if not any(b.parallel for b in geom.bores(ctx.local(n)))]
