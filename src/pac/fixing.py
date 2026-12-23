"""What a part is held by, when that is neither a screw nor a pin the engine looks at: `secured_by` of a step. docs/assembly-format.md.

Nobody works out how well glue sticks, so none of these is ever a pass. What a kind says is whether the part stands still itself: what is glued or
clicked in does, on somebody's word; what only lies there or is pulled by a magnet does not. Either way it is no proof that another part, which leans
on it, stays where it is (`Session.on_word`): that takes a `state`, which somebody has confirmed.
A sentence instead of a kind is how it was written before. It counts like glue, and nobody guesses which kind it means.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from .text import one_line

LONG = 200              # characters of a note


@dataclass(frozen=True)
class Kind:
    label: str
    open: str                   # what of it nobody looks at
    stops: bool = False         # whether the part itself stands still
    checked: bool = False       # whether the engine finds out when it does not hold; tests/test_fixing.py wants an example that fails


KINDS = {
    "glue": Kind("胶", "粘没粘牢引擎不查", stops=True),
    "press_fit": Kind("压进窝里", "过盈够不够引擎还不查", stops=True),
    "snap": Kind("卡扣", "勾不勾得住、掰不掰得断引擎不查", stops=True),
    "thread": Kind("打印的螺纹", "咬不咬得上引擎不查", stops=True),
    "magnet": Kind("磁铁吸", "引擎不查这种力"),
    "gravity": Kind("自重", "引擎不查这种力"),
    "friction": Kind("摩擦", "引擎不查这种力"),
    "tie": Kind("扎带", "引擎不查扎得紧不紧"),
    "other": Kind("", "引擎不认识"),
}


SCREWS = "靠后面的螺丝或销固定的，这一栏不用写，引擎自己会找；要拿它挡住别的件，用 state 写明已经装好"


class FixingError(ValueError):
    pass


def check(raw: Any, new: bool) -> None:
    """`new`: the format that has kinds."""
    if raw is None or isinstance(raw, str):
        return
    if not isinstance(raw, dict) or not new:
        raise FixingError("secured_by 要写成一句话" + ("，或者 {kind, note}" if new else "；{kind, note} 的写法只有 pac.assembly/2 认"))
    if not isinstance(raw.get("kind"), str) or raw["kind"] not in KINDS:
        raise FixingError(f"secured_by 的 kind 没有 {one_line(raw.get('kind'))[:60]!r}，可以选：" + "、".join(f"{k}（{v.label or '别的，要写 note'}）" for k, v in KINDS.items()) + "。" + SCREWS)
    if extra := sorted(set(raw) - {"kind", "note"}):
        raise FixingError(f"secured_by 里有不认识的字段 {one_line(extra[0])[:60]!r}（认识的有：kind、note）")
    note = raw.get("note", "")
    if not isinstance(note, str) or len(note) > LONG:
        raise FixingError(f"secured_by 的 note 要是文字，最多 {LONG} 个字")
    if raw["kind"] == "other" and not note.strip():
        raise FixingError("secured_by 选了 other，要在 note 里写明靠什么")


def stops(raw: Any) -> bool:
    """Whether a part that is held like this stands still itself."""
    return KINDS[raw["kind"]].stops if isinstance(raw, dict) else bool(raw)


def kind(raw: dict | str) -> str:
    return raw if isinstance(raw, str) else raw["kind"]


def name(raw: dict | str) -> str:
    if isinstance(raw, str):
        return raw
    return KINDS[raw["kind"]].label or one_line(raw["note"])


def unproven(raw: dict | str) -> str:
    """What is said of a part that is held by this."""
    if isinstance(raw, str):
        return f"说明里写靠「{raw}」留住，引擎不查这种力"
    return f"说明里写靠「{name(raw)}」留住，{KINDS[raw['kind']].open}"


def asked(raw: Any) -> Any:
    """As it goes into the requirements: a note only counts where it is all there is."""
    return {k: raw[k] for k in ("kind", "note") if k in raw and (k == "kind" or raw["kind"] == "other")} if isinstance(raw, dict) else raw


def overview(steps) -> dict | None:
    """How the parts that are put in are said to be held, over the whole description; None when nothing is said of any."""
    put = [s.raw.get("secured_by") for s in steps if s.action in ("place", "join") or s.raw.get("secured_by")]
    kinds, sentences, unsaid = Counter(r["kind"] for r in put if isinstance(r, dict)), sum(isinstance(r, str) and bool(r) for r in put), sum(not r for r in put)
    if not kinds and not sentences:
        return None
    said = [f"{unsaid} 处没写，引擎自己找螺丝和销"] if unsaid else []
    said += [f"{sum(kinds.values())} 处写了靠{'、'.join(KINDS[k].label or '别的' for k in KINDS if k in kinds)}，引擎不查牢不牢"] if kinds else []
    said += [f"{sentences} 处是旧写法的一句话，引擎不查牢不牢"] if sentences else []
    return {"unsaid": unsaid, "kinds": dict(sorted(kinds.items())), "sentences": sentences, "text": "靠什么固定：" + "；".join(said)}
