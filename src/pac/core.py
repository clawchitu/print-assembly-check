"""Results: every check returns pass / fail / unchecked; missing input is never a pass."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .evidence import Evidence
from .package import Package

PASS, FAIL, UNCHECKED = "pass", "fail", "unchecked"
STATUS_ZH = {PASS: "通过", FAIL: "不通过", UNCHECKED: "未查"}

# what a failure means for the one who assembles it, worst first
CANNOT, MISMATCH, LOOSE, HARD, STUCK, LOW = "cannot_assemble", "data_mismatch", "comes_loose", "hard_to_assemble", "cannot_remove", "low_margin"
CATEGORY_ZH = {CANNOT: "装不上", MISMATCH: "资料对不上", LOOSE: "留不住", HARD: "难装", STUCK: "拆不出", LOW: "余量小"}
CANNOT_MOVE = "cannot_move"             # only of motions (`moved`), and worse than any of these: not in CATEGORY_ZH, which every report of an assembly counts
# (check, kind of failure) -> category. As drawn it collides or does not go in: it cannot be assembled. The model is
# not what the description says, or the way it says is shut and another is not: one of the two has to be put right first. It goes, but only by feel, with force in several places or an extra hand: hard.
FAILURES = {
    ("final_clear", "overlap"): CANNOT,
    ("pin", "pin_mismatch"): MISMATCH,
    ("pin", "washer_misfit"): CANNOT,
    ("holes", "hole_mismatch"): MISMATCH,
    ("path", "not_reached"): CANNOT,
    ("path", "blocked"): CANNOT,
    ("path", "direction_blocked"): MISMATCH,
    ("passage", "passage_small"): LOW,
    ("fits", "hole_missing"): CANNOT,
    ("fits", "not_engaged"): CANNOT,
    ("fits", "fit_mismatch"): MISMATCH,
    ("fits", "size_mismatch"): MISMATCH,
    ("press", "clash"): CANNOT,
    ("press", "double_tight"): HARD,
    ("entry", "hole_missing"): CANNOT,
    ("entry", "fixed_offset"): CANNOT,
    ("entry", "loose_part"): HARD,
    ("locating", "no_locator"): HARD,
    ("plug", "blocked"): CANNOT,
    ("held", "adrift"): LOOSE,
    ("held", "falls_out"): LOOSE,
    ("mesh", "mesh_shallow"): LOW,
    ("float", "floats"): LOW,
    ("stackup", "range_too_close"): LOW,
    ("overrun", "bottoms_out"): CANNOT,
    ("overrun", "tip_too_close"): LOW,
    ("head", "head_room_small"): LOW,
    ("tool", "tool_blocked"): HARD,
    ("removal", "tool_too_thick"): STUCK,
    ("removal", "blocked_removable"): STUCK,
    ("removal", "blocked"): STUCK,
}
# the checks that can find that it does not go together: of what is left open, these are called by name
DECIDES_ASSEMBLY = {check for (check, _), c in FAILURES.items() if c in (CANNOT, MISMATCH)}

NOT_YET = {"sight": "视线", "print_fit": "打印后松紧"}       # checks that are always unchecked so far


@dataclass
class Item:
    id: str
    step: str
    title: str
    status: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    failure: str | None = None                                  # kind of failure, a key of FAILURES
    suggestions: list[dict] = field(default_factory=list)       # see `advice`
    unknowns: list[str] = field(default_factory=list)           # what is still open about a failure
    evidence: Evidence = field(default_factory=Evidence)        # what a failure rests on
    margin: dict | None = None                                  # how much is missing; goes with LOW and only with it

    def __post_init__(self):
        if (self.status == FAIL) != (self.failure is not None) or self.failure and (self.check, self.failure) not in FAILURES:
            raise ValueError(f"{self.id}: {self.status} with failure {self.failure!r}, which FAILURES does not have")
        if (self.category == LOW) != (self.margin is not None):
            raise ValueError(f"{self.id}: a small margin has to say how much is missing, and nothing else has one")

    @property
    def category(self) -> str | None:
        return FAILURES[self.check, self.failure] if self.failure else None

    @property
    def check(self) -> str:
        """Kind of check: the last part of the id; what belongs to a guessed size has its name there."""
        return "stackup" if self.id.startswith("stackup.") else self.id.rsplit(".", 1)[1]

    @property
    def reason(self) -> str | None:
        """Why it is unchecked; None for an item that was."""
        return self.details.get("reason") or self.summary.removeprefix("未查：") if self.status == UNCHECKED else None


def unchecked(id_: str, step: str, title: str, why: str, deps: list[str], fields: list[str] = ()) -> Item:
    """`fields`: what to fill in for it in assembly.json. Not in the words, which are shown to somebody who may never see that file."""
    return Item(id_, step, title, UNCHECKED, f"未查：{why}", {"reason": why} | ({"fields": list(fields)} if fields else {}), deps)


def failed(id_: str, step: str, title: str, kind: str, summary: str, details: dict, deps: list[str],
           suggestions: list[dict] = (), unknowns: list[str] = (),
           evidence: Callable[[], Evidence] | None = None, margin: dict | None = None) -> Item:
    """`summary` says why, and nothing else: what to do about it goes into `suggestions`.
    `evidence` is worked out here: if that goes wrong, the failure still stands."""
    unknowns = list(unknowns)
    try:
        found = evidence() if evidence else Evidence()
    except Exception as exc:  # noqa: BLE001
        found = Evidence()
        unknowns.append(f"判定用的数字没整理出来（{type(exc).__name__}）")
    return Item(id_, step, title, FAIL, summary, details, deps, kind, list(suggestions), unknowns, found, margin)


def told(fn: Callable[[], list[str]], what: str) -> list[str]:
    """What else is open about a failure; not being able to tell must not undo the failure."""
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return [f"{what}没算出来"]


def advice(key: str, text: str, reprint: bool = True, verified: bool = False) -> dict:
    """A way out. `reprint`: the model has to be changed. `verified`: worked out by the engine, not just known to help."""
    return {"kind": "change_model" if reprint else "no_reprint", "key": key, "text": text, "verified": verified}


FIX_SIZE = advice("fix_size", "看手里的螺丝和这个孔各是什么规格：不一样就换螺丝，是说明写错的就改说明")
FIX_DESCRIPTION = advice("fix_description", "核对说明和模型，看哪个是对的，把错的改过来")


class Unproved(ValueError):
    """It could not be shown that a way is clear. A caller that expects a contact or None must not mistake it for None."""


def guarded(id_: str, step: str, title: str, deps: list[str], fn) -> Item:
    """Run one check; a geometry-kernel error makes that check unchecked instead of losing the report."""
    try:
        return fn()
    except Unproved as exc:
        return unchecked(id_, step, title, str(exc), deps)
    except Exception as exc:  # noqa: BLE001
        return unchecked(id_, step, title, f"几何运算出错（{type(exc).__name__}：{exc}）", deps)


def _bad_parts(pkg: Package, names: list[str]) -> list[str]:
    return [f"{pkg.parts[n].label}：{pkg.parts[n].problem}" for n in names if not pkg.parts[n].usable]
