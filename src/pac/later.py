"""What a `pac.assembly/2` description may already say, and this version does not check by yet.

A package can be written once and in full. Whatever an unknown field changes, judging the step without it could
be wrong, so every action that uses one is unchecked and says why. The change that teaches the engine a field
takes it out of these tables; when they are empty this file goes.
"""
from __future__ import annotations

from . import geom

TOP = {"rules", "gears", "stackups"}
ACTIONS = {"join", "orient", "connect"}
STEP = {"tool", "with", "path", "located_by", "mode", "gravity", "plug", "to", "port"}
HOLE = {"modelled"}
FITS = {"thread", "heat_set"}
TABLE = {"standard_parts": {"head_diameter", "head_height", "outer_diameter", "inner_diameter", "thickness", "width", "height", "body_length", "bend_room"},
         "tools": {"straight"}}


def used(raw: dict, keys: set[str]) -> list[str]:
    return sorted(k for k in raw if k in keys)


def of_step(pkg, step) -> list[str]:
    """What an action uses, itself or through its part, its holes and its tools."""
    raw = step.raw
    out = ([step.action] if step.action in ACTIONS else []) + used(raw, STEP)
    holes = [pkg.holes[h] for h in (*raw.get("through", []), *raw.get("for_holes", []))]
    if step.part:
        out += ["model"] if pkg.parts[step.part].model != "exact" else []
        out += used(pkg.standard.get(pkg.parts[step.part].spec) or {}, TABLE["standard_parts"])
    for h in holes:
        out += ([h.fit] if h.fit in FITS else []) + ([] if h.modelled else ["modelled"])
    return list(dict.fromkeys(out))


DRAWN_TOL = 0.1         # mm: a model this much smaller than what is said still shows it


def _not_drawn(pkg, name: str) -> list[str]:
    """The sizes that are said of a standard part and that its model does not show, or nobody can tell: it takes up more
    room than one sees. Measured about the axis it goes in along; a range counts at its upper end."""
    p = pkg.parts[name]
    keys = [k for k in used(pkg.standard.get(p.spec) or {}, TABLE["standard_parts"]) if k != "inner_diameter"]
    way = next((s.raw["axis"] for s in pkg.steps if name in s.brings and "axis" in s.raw), None)
    if not keys or not p.usable or way is None:
        return keys if p.usable else []
    shape = geom.to_local(geom.axis_plane(way["point"], way["dir"]), p.shape)
    on = [b for b in geom.shafts(shape) if b.parallel and b.offset <= DRAWN_TOL]
    if not on:
        return keys
    widest, box = max(b.diameter for b in on), shape.bounding_box()
    head = max((b for b in on if b.diameter > widest - DRAWN_TOL), key=lambda b: b.z1)       # it goes in with its head up
    shown = {"head_diameter": widest, "outer_diameter": widest, "thickness": box.size.Z, "head_height": box.max.Z - head.z0}
    return [k for k in keys if k not in shown or max((d := pkg.spec_dim(pkg.standard, p.spec, k, k)).value, d.hi) > shown[k] + DRAWN_TOL]


def of_package(pkg) -> dict[str, list[str]]:
    """{action: what its result would depend on and nobody looks at yet}. Besides what it uses itself: for a part that is
    put down, the parts there that are not drawn as they are; how it was laid down (`orient`) and what was plugged in
    before (`connect`); a part in place that is said to be bigger than it is drawn, a screw without its head; and what the
    hold says that a pin relies on, or the pin that relies on a hold.

    Not carried on to other actions: `located_by`, because a hold measures what really stops the part; and `stackups`,
    because every action is judged with the parts where they are drawn, and says so (see `as_drawn`)."""
    own = {s.id: of_step(pkg, s) for s in pkg.steps}
    hidden = {n: _not_drawn(pkg, n) for n in pkg.parts}
    out, before = {}, []
    for s in pkg.steps:
        if s.action != "state":
            near = ["model"] if s.action == "place" and any(pkg.parts[n].model != "exact" for n in pkg.installed_before(s.id)) else []
            near += [k for n in pkg.installed_before(s.id) for k in hidden[n]]
            tied = [k for t in pkg.steps if t.id in s.aligned_by or s.id in t.aligned_by for k in own[t.id]]
            if found := list(dict.fromkeys(own[s.id] + near + tied + before)):
                out[s.id] = found
        before += [k for k in own[s.id] if k in ("orient", "connect")]
    return out


def as_drawn(pkg, step) -> list[dict]:
    """The guessed sizes that move a part that is there: what the action is judged with is where it is drawn."""
    there = {step.part, *pkg.installed_before(step.id)}
    return [{"id": s["id"], "label": s["label"], "value": s["dim"].value, "range": list(s["dim"].range) if s["dim"].range else None} for s in pkg.stackups if there & set(s["moves"])]
