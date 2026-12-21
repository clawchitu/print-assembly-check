"""What a `pac.assembly/2` description may already say, and this version does not check by yet.

A package can be written once and in full. Whatever an unknown field changes, judging the step without it could
be wrong, so every action that uses one is unchecked and says why. The change that teaches the engine a field
takes it out of these tables; when they are empty this file goes.
"""
from __future__ import annotations

TOP = {"gears", "stackups"}
RULE_KEYS = {"passage_min", "head_recess_extra", "min_gap", "gear_min_depth_coef", "gear_min_contact_ratio", "axial_float_max", "hands_max"}
ACTIONS = {"join", "orient", "connect"}
STEP = {"path", "located_by", "mode", "gravity", "plug", "to", "port"}
TABLE = {"standard_parts": {"head_diameter", "head_height", "outer_diameter", "inner_diameter", "thickness", "width", "height", "body_length", "bend_room"},
         "tools": {"straight"}}


def used(raw: dict, keys: set[str]) -> list[str]:
    return sorted(k for k in raw if k in keys)


def of_step(pkg, step) -> list[str]:
    """What an action uses, itself or through its part."""
    raw = step.raw
    out = ([step.action] if step.action in ACTIONS else []) + used(raw, STEP)
    if step.part:
        out += ["model"] if any(pkg.parts[n].model != "exact" for n in (step.part, *step.brings)) else []
        if step.action != "insert":         # an insert holds them against the model, see `sizes`
            out += used(pkg.standard.get(pkg.parts[step.part].spec) or {}, TABLE["standard_parts"])
    return list(dict.fromkeys(out))


def of_package(pkg) -> dict[str, list[str]]:
    """{action: what its result would depend on and nobody looks at yet}. Besides what it uses itself: for a part that is
    put down, the parts there that are not drawn as they are; what was plugged in before (`connect`); and what the hold
    says that a pin relies on, or the pin that relies on a hold.

    Not carried on to other actions: `located_by`, because a hold measures what really stops the part; `stackups`,
    because every action is judged with the parts where they are drawn; and the sizes of a part next to it, because it
    is judged with the parts as they are drawn. Both are said (see `as_drawn`, `not_compared`)."""
    own = {s.id: of_step(pkg, s) for s in pkg.steps}
    out, before = {}, []
    for s in pkg.steps:
        if s.action != "state":
            near = ["model"] if s.action == "place" and any(pkg.parts[n].model != "exact" for n in pkg.installed_before(s.id)) else []
            tied = [k for t in pkg.steps if t.id in s.aligned_by or s.id in t.aligned_by for k in own[t.id]]
            if found := list(dict.fromkeys(own[s.id] + near + tied + before)):
                out[s.id] = found
        before += [k for k in own[s.id] if k == "connect"]
    return out


def as_drawn(pkg, step) -> list[dict]:
    """The guessed sizes that move a part that is there: what the action is judged with is where it is drawn."""
    there = {step.part, *pkg.installed_before(step.id)}
    return [{"id": s["id"], "label": s["label"], "value": s["dim"].value, "range": list(s["dim"].range) if s["dim"].range else None} for s in pkg.stackups if there & set(s["moves"])]


def not_compared(pkg, step=None) -> dict[str, list[str]]:
    """{part: the sizes that are said of it and that its model was not found to have}: of the parts next to an action, or
    of all there are. The insert that puts a part in place compares them; when it is not checked yet, not even its
    diameter and length were looked at."""
    from .sizes import compare          # it needs the package, which is made with this module
    by = {n: s for s in pkg.steps if s.action == "insert" for n in s.brings}
    there = pkg.installed_at_end() if step is None else pkg.installed_before(step.id)
    out = {}
    for n in there:
        said = pkg.standard.get(pkg.parts[n].spec) or {}
        new, asked = used(said, TABLE["standard_parts"]), n in by and by[n].id not in pkg.later
        if new or n in by and not asked:
            out[n] = [k for k in new if k not in compare(pkg, by[n], n).agree] if asked else used(said, {"diameter", "length"}) + new
    return {n: k for n, k in out.items() if k}
