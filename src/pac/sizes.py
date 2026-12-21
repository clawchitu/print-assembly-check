"""The sizes that are said of a screw's head and of what goes under it, held against the models.

Asked once, where the part goes in: the other actions are judged with the parts as they are drawn. The head is the
topmost cylinder about the axis; a head without one (a hexagon, a cone) is not guessed at.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import geom
from .evidence import Fault
from .holes import POSITION_TOL
from .later import TABLE, used
from .package import Dim

SIZE_TOL = 0.05         # mm: modelled head or washer vs. standard_parts
HEAD = {"head_diameter": "头的直径", "head_height": "头的高度"}
WASHER = {"outer_diameter": "外径", "inner_diameter": "内径", "thickness": "厚度"}


@dataclass
class Sizes:
    """Of one part: what its model contradicts, which sizes agree, which its model does not
    show, and which are only guessed, with no range."""
    faults: list[Fault] = field(default_factory=list)
    agree: list[str] = field(default_factory=list)
    unseen: list[str] = field(default_factory=list)
    guessed: list[str] = field(default_factory=list)


def _said(pkg, name: str, names: dict[str, str]) -> dict[str, Dim]:
    spec = pkg.parts[name].spec
    dims = {k: pkg.spec_dim(pkg.standard, spec, k, f"standard_parts.{spec}") for k in names}
    return {k: d for k, d in dims.items() if d is not None}


def _drawn_head(shape, on: list[geom.Bore], shank: float) -> dict[str, float] | None:
    """What the model shows of the head; {} when there is none, None when it has one that is not round. No diameter when
    something wider than that cylinder is above it (a hexagon on its washer face), no height when it goes on below it
    without a cylinder (a countersunk head, a chamfer)."""
    top, box = max(on, key=lambda b: b.z1), shape.bounding_box()
    if top.diameter > shank + SIZE_TOL:
        r, far = top.diameter / 2, geom.reach_from_axis(shape) + 1
        ring = geom.cylinder_z(far, top.z0 + 0.01, box.max.Z + 1) - geom.cylinder_z(r + SIZE_TOL / 2, top.z0, box.max.Z + 2)
        if geom.common_volume(shape, ring)[0] > 0:
            return None
        below = geom.cylinder_z(r, top.z0 - 0.06, top.z0 - 0.01) - geom.cylinder_z(shank / 2 + SIZE_TOL, top.z0 - 1, top.z0)
        flat = any(abs(b.z1 - top.z0) < 0.01 and b.diameter >= top.diameter for b in on) or geom.common_volume(shape, below)[0] <= 0
        return {"head_diameter": top.diameter} | ({"head_height": box.max.Z - top.z0} if flat else {})
    wide = 2 * max(-box.min.X, box.max.X, -box.min.Y, box.max.Y)
    return {} if wide <= shank + 2 * SIZE_TOL else None


def compare(pkg, step, name: str) -> Sizes:
    """The part `name` that `step` (an insert) puts in place: the screw itself, or what goes under its head."""
    if name in pkg.sizes:
        return pkg.sizes[name]
    part, under = pkg.parts[name], name != step.part
    table = WASHER if under else HEAD
    out, said = Sizes(), _said(pkg, name, table)
    out.unseen = [k for k in used(pkg.standard.get(part.spec) or {}, TABLE["standard_parts"]) if k not in table]      # not a size of such a part
    if not said:
        return pkg.sizes.setdefault(name, out)
    if not part.usable or part.model != "exact":
        out.unseen += said
        return pkg.sizes.setdefault(name, out)
    shape = geom.to_local(geom.axis_plane(step.raw["axis"]["point"], step.raw["axis"]["dir"]), part.shape)
    on = [b for b in geom.shafts(shape) if b.parallel and b.offset <= POSITION_TOL]
    if under:
        holes = [b for b in geom.bores(shape) if b.parallel and b.offset <= POSITION_TOL]
        box = shape.bounding_box()
        shown = {"thickness": box.max.Z - box.min.Z} | ({"outer_diameter": max(b.diameter for b in on)} if on else {}) | (
            {"inner_diameter": min(b.diameter for b in holes)} if holes else {})
    else:
        d = pkg.spec_dim(pkg.standard, part.spec, "diameter", f"standard_parts.{part.spec}")
        head = _drawn_head(shape, on, max(d.value, d.hi)) if on and d is not None and "head_diameter" in said else None
        shown = head or {}
        if head == {}:
            out.faults.append(Fault(f"说明写了头的直径 {said['head_diameter'].value:g}，模型里没有头", "head_missing", "模型里的头", 0, (">=", 1, "说明写了头的尺寸"), "个"))
            return pkg.sizes.setdefault(name, out)
    for k, d in said.items():
        if k not in shown:
            out.unseen.append(k)
        elif not d.trusted:
            out.guessed.append(k)
        elif min(d.lo, d.value) - SIZE_TOL <= shown[k] <= max(d.hi, d.value) + SIZE_TOL:
            out.agree.append(k)
        else:
            what = f"{part.label} {table[k]}"
            out.faults.append(Fault(f"{what}：说明写 {d.value:g}，模型是 {shown[k]:.2f}", f"{k}_off", f"{what}和说明差",
                                    max(min(d.lo, d.value) - shown[k], shown[k] - max(d.hi, d.value)), "sizes.SIZE_TOL"))
    return pkg.sizes.setdefault(name, out)


def unseen_text(pkg, name: str, sizes: Sizes) -> str:
    def names(keys: list[str]) -> str:
        return "、".join((HEAD | WASHER).get(k, k) for k in keys)
    return f"{pkg.parts[name].label} 的" + "；".join([f"{names(sizes.unseen)}说明里写了，模型上量不出来，没法核对"] * bool(sizes.unseen) + [f"{names(sizes.guessed)}是估的又没写误差范围，要量"] * bool(sizes.guessed))
