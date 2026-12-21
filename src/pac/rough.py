"""Parts that are not drawn as they are: what a model of one can prove.

`envelope` is a hull the real part stays inside of, `schematic` may be too big or too small. Something that has to pass by
such a part is a round path (of a pin, of a tool). It is `clear` of it, `blocks` for sure when the middle of the path runs
deeper than MODEL_SLACK inside the model, and in between nobody can say without looking at the real part.
"""
from __future__ import annotations

import build123d as bd

from . import geom
from .evidence import engine_limit, measured
from .package import Package

MODEL_SLACK = 1.0       # mm, estimated: how far the surface of such a model may be from that of the real part
KIND_ZH = {"envelope": "包络模型", "schematic": "示意模型"}


def rough_parts(pkg: Package, names) -> list[str]:
    return [n for n in names if pkg.parts[n].model != "exact" and pkg.parts[n].usable]


def look(pkg: Package, name: str, shape: bd.Shape, rods: list[tuple[float, float, float]], use: str, solid: bool = True, beside: bd.Shape | None = None) -> dict:
    """What the model of a part says about a path along local Z, given as rods (radius, from, to). `use`: what goes there.
    `beside`: the path is through a hole of this part that the description has; this is what else of it may be too close."""
    model = pkg.parts[name].model
    more = MODEL_SLACK if model == "schematic" else 0.0
    row = {"part": name, "model": model, "path_of": use, "verdict": "clear", "depth_mm": None}
    near = shape if beside is None else beside
    if all(geom.common_volume(near, geom.cylinder_z(r + more, z0 - more, z1 + more))[0] <= 0 and
           (beside is None or geom.common_volume(shape, geom.cylinder_z(r, z0, z1))[0] <= 0) for r, z0, z1 in rods):
        return row
    deepest, z0, z1 = 0.0, min(r[1] for r in rods), max(r[2] for r in rods)
    for piece in geom.common_pieces(shape, geom.cylinder_z(0.02, z0, z1)):
        b = piece.bounding_box()
        steps = max(2, int(b.size.Z / (MODEL_SLACK / 2)) + 1)
        for k in range(steps + 1):
            deepest = max(deepest, geom.depth_inside(shape, bd.Vector(0, 0, b.min.Z + b.size.Z * k / steps)))
            if deepest > MODEL_SLACK:
                break
    return row | {"verdict": "blocks" if solid and deepest > MODEL_SLACK else "unsure", "depth_mm": round(deepest, 2)}


def doubt(pkg: Package, row: dict) -> str:
    who, kind = pkg.parts[row["part"]].label, KIND_ZH[row["model"]]
    if row.get("undrawn"):
        return f"{who} 挡在{row['path_of']}上，可说明里写那里有个模型没画的孔（{row['undrawn']}），要对实物"
    if (row["depth_mm"] or 0) > MODEL_SLACK:
        return f"{who} 是{kind}，伸在{row['path_of']}的正中，可走过去的是空心的，套不套得过要对实物"
    if row["depth_mm"]:
        return f"{who} 是{kind}，{row['path_of']}只碰进去 {row['depth_mm']:.2f} mm，要对实物"
    return f"{who} 是{kind}，" + (f"离{row['path_of']}不到 {MODEL_SLACK:g} mm，要对实物" if row["model"] == "schematic" else f"{row['path_of']}只擦到它，要对实物")


def surely(pkg: Package, rows: list[dict], who) -> str:
    """Said behind a failure that such a part is the reason of."""
    said = {r["part"]: r for r in rows if r["verdict"] == "blocks" and r["part"] in who}
    return "".join(f"（{pkg.parts[n].label} 是{KIND_ZH[r['model']]}，{r['path_of']}的正中进到里面 {MODEL_SLACK:g} mm 以上，实物也挡）" for n, r in said.items())


def add_evidence(ev, pkg: Package, rows: list[dict], who) -> None:
    for r in rows:
        if r["verdict"] == "blocks" and r["part"] in who:
            key = f"inside_model.{r['part']}"
            ev.measurements.append(measured(key, f"{r['path_of']}的正中进到 {pkg.parts[r['part']].label} 的模型里", r["depth_mm"], at_least=True))
            ev.limits.append(engine_limit("rough.MODEL_SLACK", ">", key) | {"key": f"model_slack.{r['part']}"})
    ev.__post_init__()


def holes_in(pkg: Package, holes) -> str | None:
    """Why nothing can be said about these holes, when one is in such a part."""
    bad = dict.fromkeys(f"{pkg.parts[h.part].label} 是{KIND_ZH[pkg.parts[h.part].model]}" for h in holes if h.modelled and pkg.parts[h.part].model != "exact")
    return "、".join(bad) + "，上面的孔不能当真，要对实物" if bad else None
