"""What a `pac.assembly/2` description may already say, and this version does not check by yet.

A package can be written once and in full. Whatever an unknown field changes, judging the step without it could
be wrong, so every action that uses one is unchecked and says why. The change that teaches the engine a field
takes it out of these tables; when they are empty this file goes.
"""
from __future__ import annotations

TOP = {"rules", "gears", "stackups"}
ACTIONS = {"join", "orient", "connect"}
STEP = {"in", "tool", "with", "path", "located_by", "mode", "sub", "gravity", "plug", "to", "port"}
HOLE = {"modelled"}
FITS = {"thread", "heat_set"}
PART = {"model"}
TABLE = {"standard_parts": {"head_diameter", "head_height", "outer_diameter", "inner_diameter", "thickness", "width", "height", "body_length", "bend_room"},
         "tools": {"straight"}}


def used(raw: dict, keys: set[str]) -> list[str]:
    return sorted(k for k in raw if k in keys)


def of_step(pkg, step) -> list[str]:
    """What an action uses, itself or through its part, its holes and its tools."""
    raw = step.raw
    out = ([step.action] if step.action in ACTIONS else []) + used(raw, STEP)
    parts = pkg.data.get("parts") or {}
    holes = [pkg.holes[h] for h in (*raw.get("through", []), *raw.get("for_holes", []))]
    if step.part:
        out += used(parts[step.part], PART)
        out += used(pkg.standard.get(pkg.parts[step.part].spec) or {}, TABLE["standard_parts"])
    for h in holes:
        out += ([h.fit] if h.fit in FITS else []) + ([] if h.modelled else ["modelled"])
    if raw.get("removal_tool"):
        out += used(pkg.tools[raw["removal_tool"]], TABLE["tools"])
    return list(dict.fromkeys(out))


def of_package(pkg) -> dict[str, list[str]]:
    """{action: what its result would depend on and nobody looks at yet}. Besides what it uses itself: any part in place
    that is not drawn as it is, how the parts came together before (`in`, `join`, `orient`), and what the hold says that
    a pin relies on, or the pin that relies on a hold."""
    parts, own = pkg.data.get("parts") or {}, {s.id: of_step(pkg, s) for s in pkg.steps}
    out, before = {}, []
    for s in pkg.steps:
        if s.action != "state":
            near = [k for n in pkg.installed_before(s.id) for k in used(parts[n], PART)]
            tied = [k for t in pkg.steps if t.id in s.aligned_by or s.id in t.aligned_by for k in own[t.id]]
            if found := list(dict.fromkeys(own[s.id] + near + tied + before)):
                out[s.id] = found
        before += [k for k in own[s.id] if k in ("in", "join", "orient")]
    return out
