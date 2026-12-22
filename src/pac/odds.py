"""Where the description and the model do not say the same: what rests on either cannot be judged.

Which of the two is right is not known here. So what comes out of a check of the same pin or hole is set aside until they
agree. One thing stands: a pin that nobody disputes runs into a part that will be printed as it is drawn. However the
description is put right, that stays so.
"""
from __future__ import annotations

from .core import FAIL, MISMATCH, UNCHECKED, Item, unchecked
from .package import Package, Step
from .stackups import CLAMPS

NOT_BUILT_ON = {"pin": ("holes",), "holes": ("pin",), "fits": ("pin", "holes")}        # {what found it: who looks at something else}
SCREW_ONLY = ("overrun", "head", "tool")         # these ask how deep a thread goes, and nothing about the other fits


def _axles(pkg: Package, item: Item) -> list[Step]:
    """The inserts that put in the pins a pair of wheels turns on."""
    own = {g[k].get("axis_hole") for g in pkg.gears if item.id.startswith(f"gear.{g['id']}.") for k in "ab"}
    return [s for s in pkg.steps if s.action == "insert" and own & set(s.raw["through"])]


def _holes_of(pkg: Package, item: Item) -> set[str]:
    if item.id.startswith("gear."):         # the wheel sways with its pin, and that with all it goes through
        return {h for s in _axles(pkg, item) for h in s.raw["through"]}
    step = next(s for s in pkg.steps if s.id == item.step)
    return set(step.raw.get("through") or step.raw.get("for_holes") or [])


def _for_sure(pkg: Package, part: str, hole: str | None, disputed: set[str]) -> bool:
    """Whether running into this part, in this hole of the step or anywhere else, does not depend on what is disputed."""
    p, h = pkg.parts[part], pkg.holes.get(hole)
    h = h if h and h.part == part else None         # else it only sticks into that hole
    return p.kind == "printed" and p.model == "exact" and (h is None or h.modelled and h.fit != "thread" and h.diameter.range is None and h.id not in disputed)


def _stands(pkg: Package, item: Item, on: Item, fits: set[str], holes: set[str]) -> bool:
    """A failure that no change of the description undoes: one hole where that is so is enough. `fits`, `holes`: those whose
    fit is disputed, and those that are not where or as wide as the description says."""
    if on.check == "pin" or item.status != FAIL:
        return False
    if item.failure == "clash":             # too thick by the sizes both give, whatever kind of fit was meant
        return on.check == "fits" or any(_for_sure(pkg, pkg.holes[h].part, h, set()) for h in item.details["clash"])
    if item.check == "path" and item.failure == "blocked":
        at = item.details["first_contact"]
        return _for_sure(pkg, at["part"], at.get("hole"), fits)
    if item.check == "fits" and item.failure == "hole_missing":
        return any(_for_sure(pkg, L["part"], L["hole"], set()) for L in item.details["layers"] if L["fit"] is None)
    if item.failure in ("not_reached", "not_engaged"):          # the pin ends before a hole that is where it is said to be
        short = item.details["not_reached"] if item.failure == "not_reached" else [L["hole"] for L in item.details["layers"] if L["reached"] is False]
        return any(_for_sure(pkg, pkg.holes[h].part, h, holes) for h in short)
    if item.check == "entry" and item.failure in ("fixed_offset", "hole_missing"):
        bad = [r for r in item.details["layers"] if r["status"] == FAIL]
        return any(r["kind"] != "moving" and _for_sure(pkg, pkg.holes[r["hole"]].part, r["hole"], fits) for r in bad)
    return False


def _rests_on(pkg: Package, item: Item, on: Item, holes: set[str]) -> bool:
    if item.id == on.id or item.check in NOT_BUILT_ON[on.check]:
        return False
    if on.check == "pin":
        step = next(s for s in pkg.steps if s.id == on.step)
        return item.step in (on.step, *step.aligned_by) or item.id.startswith("gear.") and step in _axles(pkg, item)
    shared = holes & _holes_of(pkg, item)
    return bool(shared) and (item.check not in SCREW_ONLY or on.check == "holes" or any(pkg.holes[h].fit in CLAMPS for h in shared))


def set_aside(pkg: Package, items: list[Item], unsaid: frozenset[str] = frozenset()) -> list[Item]:
    """What rests on something the description and the model disagree about is unchecked, but for what stands anyhow.
    `unsaid`: holes whose fit is only a stand-in, because nobody has said it: that is no disagreement."""
    out = list(items)
    fits = {h for i in items if i.check == "fits" and i.category == MISMATCH for h in i.details["at_odds"]} - unsaid
    wrong = {h for i in items if i.check == "holes" and i.category == MISMATCH for h in i.details["at_odds"]}
    for check in NOT_BUILT_ON:                # a mismatch that itself rests on an earlier one is no finding any more
        for on in [i for i in out if i.check == check and i.status == FAIL and i.category == MISMATCH]:
            holes = set(on.details.get("at_odds", []))
            if check == "fits" and not (holes := holes - unsaid):
                continue
            for k, i in enumerate(out):
                if i.status != UNCHECKED and _rests_on(pkg, i, on, holes) and not _stands(pkg, i, on, fits, wrong):
                    out[k] = unchecked(i.id, i.step, i.title, f"说明和模型对不上（见 {on.id}），对齐以后再查", i.depends_on)
                    out[k].details["waits_on"] = on.id
    return out
