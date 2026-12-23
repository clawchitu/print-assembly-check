"""What is really there and in none of the models: `not_drawn` of a package. docs/assembly-format.md.

A cable, a rubber ring or a spring takes room and can be in the way, and nothing here sees it. So the whole does not pass
before somebody said what there is, looking at the very parts that are there now: with another part, or another version of one, it
has to be said again. All of it is one item, however much it is: a list to look through, not a finding each.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import TYPE_CHECKING, Any

from .fixing import LONG
from .text import canonical, one_line

if TYPE_CHECKING:
    from .core import Item

ID = "package.not_drawn"        # belongs to no step, so that the same item is found again when a step is added
TITLE = "没画进来的东西"
NAME = 40
OF_A_SERVO = {"stall_kgcm", "speed_dps", "travel_deg"}      # what only the row of a servo has in standard_parts
SHOWN = 6                       # names in the sentence; all of them are in the details
KINDS = {                       # {kind: (what it is, what to look at)}
    "wire": ("线", "线走哪里，合上时压不压得到、转动时扯不扯得到"),
    "tie": ("扎带", "扎带头朝哪边，旁边的件碰不碰得到它"),
    "soft": ("软的件", "密封圈、皮带、垫子压扁以后有多厚，会不会把件顶开"),
    "glue": ("胶", "溢出来的胶会不会流进孔里、流到会动的地方"),
    "spring": ("弹簧", "压到底有多长，往外顶的时候件按不按得住"),
    "other": ("别的", "占多大地方，碰不碰得到旁边的件"),
}
BY = {"person": "人写的", "ai": "AI 填的"}
NOBODY_SAID = "还没说有没有没画进来的东西（线、密封圈、弹簧、胶），写上「没有」（not_drawn 的 items 写 []）或列出来就行"
SAID_BEFORE = "有没有没画进来的东西，是按以前的件说的"
OLD_FORMAT = ("还没说有没有没画进来的东西（线、密封圈、弹簧、胶）。这份装配包是旧格式 pac.assembly/1，写不了这一栏，先转成新格式：把 assembly.json 的 schema 改成 \"pac.assembly/2\"，"
              "别的都不用动；再加 not_drawn，没有就把 items 写 []。以前有人确认过的，改完要重新确认")
NOT_CONFIRMED = "「没有没画进来的东西」是 AI 填的，要人确认"
NOTHING = "没画的东西：说明里写的是没有"


class NotDrawnError(ValueError):
    pass


def read(raw: Any, parts) -> dict:
    if not isinstance(raw, dict) or not {"by", "parts", "items"} <= raw.keys():
        raise NotDrawnError('not_drawn 要写成 {"by": "person" 或 "ai", "parts": {件: 文件的 sha256}, "items": [...]}；真的没有，items 就写 []')
    if extra := sorted(set(raw) - {"by", "name", "parts", "items"}):
        raise NotDrawnError(f"not_drawn 里有不认识的字段 {one_line(extra[0])[:60]!r}（认识的有：by、name、parts、items）")
    if not isinstance(raw["by"], str) or raw["by"] not in BY:
        raise NotDrawnError("not_drawn 的 by 要写明这一栏是谁写的：person（人写的）或 ai（AI 填的）")
    if not isinstance(raw.get("name", ""), str) or len(raw.get("name", "")) > LONG:
        raise NotDrawnError(f"not_drawn 的 name 要是文字，最多 {LONG} 个字")
    seen = raw["parts"]
    if not isinstance(seen, dict) or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in seen.values()):
        raise NotDrawnError("not_drawn 的 parts 要写清楚说这话的时候有哪几个件：{件: 文件的 sha256}")
    return {"by": raw["by"], "name": one_line(raw.get("name", "")), "parts": seen, "items": _items(raw["items"], {*parts, *seen})}


def _items(raw: Any, parts) -> list[dict]:
    if not isinstance(raw, list) or not all(isinstance(r, dict) for r in raw):
        raise NotDrawnError("not_drawn.items 要是一个列表，一样一行 {kind, label, at}；真的没有就写 []")
    for n, r in enumerate(raw):
        where = f"not_drawn.items[{n}]"
        if extra := sorted(set(r) - {"kind", "label", "at", "note"}):
            raise NotDrawnError(f"{where} 里有不认识的字段 {one_line(extra[0])[:60]!r}（认识的有：kind、label、at、note）")
        if not isinstance(r.get("kind"), str) or r["kind"] not in KINDS:
            raise NotDrawnError(f"{where} 的 kind 没有 {one_line(r.get('kind'))[:60]!r}，可以选：" + "、".join(f"{k}（{v[0]}）" for k, v in KINDS.items()))
        for k in ("label", "note"):
            if not isinstance(r.get(k, ""), str) or len(r.get(k, "")) > LONG:
                raise NotDrawnError(f"{where} 的 {k} 要是文字，最多 {LONG} 个字")
        if not one_line(r.get("label", "")):
            raise NotDrawnError(f"{where} 要有 label：它叫什么")
        if r["kind"] == "other" and not one_line(r.get("note", "")):
            raise NotDrawnError(f"{where} 选了 other，要在 note 里写明是什么")
        at = r.get("at")
        if not isinstance(at, list) or not at or not all(isinstance(p, str) for p in at):
            raise NotDrawnError(f"{where} 要有 at：它挨着哪几个件，写成列表")
        if lost := [p for p in at if p not in parts]:
            raise NotDrawnError(f"{where} 的 at 里没有这个件：{one_line(lost[0])[:60]!r}")
    return raw


def asked(said: dict) -> dict:
    """As it goes into the requirements: neither the order nor a remark counts, but what an `other` is does."""
    rows = sorted(({"kind": r["kind"], "label": one_line(r["label"]), "at": sorted(set(r["at"]))} | ({"note": one_line(r["note"])} if r["kind"] == "other" else {})
                   for r in said["items"]), key=lambda r: (r["kind"], r["label"], r["at"], r.get("note", "")))
    return {"by": said["by"], "name": said["name"], "parts": hashlib.sha256(canonical(said["parts"])).hexdigest()[:16], "items": rows}


def _unread(pkg) -> list[str]:
    return [n for n, p in pkg.parts.items() if n in pkg.not_drawn["parts"] and not p.sha256_found]


def outdated(pkg) -> str:
    """What is not as it was when it was said; "" when nothing."""
    then, now = pkg.not_drawn["parts"], {n: p.sha256_found for n, p in pkg.parts.items()}
    kinds = (("多了", [n for n in now if n not in then]), ("少了", [n for n in then if n not in now]), ("换了", [n for n in now if n in then and now[n] and now[n] != then[n]]), ("读不到", _unread(pkg)))
    return "，".join(word + "、".join(one_line(pkg.parts[n].label if n in pkg.parts else n)[:60] for n in names[:3]) + (f" 等 {len(names)} 件" if len(names) > 3 else "") for word, names in kinds if names)


def _wires(pkg) -> list[dict]:
    """What is said of wires already, for the check of a motion: nobody has to say it twice."""
    return [{"kind": "wire", "label": w.label, "at": list(dict.fromkeys(on for on, _, _ in w.points))} for w in pkg.wires]


def _no_cable(pkg) -> list[str]:
    """Plugs and servos that no wire is said to go to."""
    wires = [*_wires(pkg), *(r for r in pkg.not_drawn["items"] if r["kind"] == "wire")]
    wired = {n for r in wires for n in r["at"]}
    out, plugs = [], Counter()
    for s in pkg.steps:
        if s.action == "connect":           # each has a cable of its own: two plugs in one part need two
            plugs[s.raw["to"]] += 1
            out += [f"第 {s.id} 步的插头"] if plugs[s.raw["to"]] > sum(s.raw["to"] in r["at"] for r in wires) else []
    servos = {j.servo for j in pkg.joints if j.servo} | {n for n, row in pkg.standard.items() if OF_A_SERVO & row.keys()}         # also when nobody said what it turns
    there = {n: p for n, p in pkg.parts.items() if p.spec in servos}
    out += [f"{one_line(p.label) or n} 的线" for n, p in there.items() if n not in wired]          # each has its own, also when two are of one kind
    out += [f"关节 {j.id} 的舵机" for j in pkg.joints if j.servo and j.servo not in {p.spec for p in there.values()} and not wired & {j.base, *j.moves}]
    return out


def said_none(pkg) -> bool:
    return pkg.not_drawn is not None and not pkg.not_drawn["items"] and not pkg.wires and not _no_cable(pkg) and not outdated(pkg)


def open_(pkg, agreed: bool) -> str:
    """Why the whole is no pass yet, once and not at every step. `agreed`: a person has confirmed the requirements, this among them."""
    if pkg.not_drawn is None:
        return OLD_FORMAT if pkg.data["schema"] == "pac.assembly/1" else NOBODY_SAID
    if changed := outdated(pkg):
        if changed.startswith("读不到"):        # it comes last: nothing else has changed
            return f"{changed}的文件，不知道换没换过，「有没有没画进来的东西」先不能算数；把文件找回来再查"
        return f"{SAID_BEFORE}，后来件变了（{changed}），要再看一遍、重新说"
    return NOT_CONFIRMED if said_none(pkg) and pkg.not_drawn["by"] == "ai" and not agreed else ""


def line(pkg, agreed: bool) -> list[str]:
    """For the first line of a report: that nothing is said to be missing, and by whom."""
    if not said_none(pkg):
        return []
    name = re.sub("[「」｜|（）()]", "", pkg.not_drawn["name"])[:NAME]           # so that it does not go on as if this program said it
    who = (f"「{name}」" if name else "") + BY[pkg.not_drawn["by"]]
    return [f"{NOTHING}（{who}" + ("" if pkg.not_drawn["by"] == "person" else "，有人确认过" if agreed else "，没有人确认") + "）"]


def check(pkg, last) -> Item | None:
    """`last`: the action it is shown with, when everything is in place."""
    if pkg.not_drawn is None:
        return None
    listed, lost = [*_wires(pkg), *pkg.not_drawn["items"]], _no_cable(pkg)
    if not listed and not lost:
        return None
    from .core import unchecked         # reads the package too
    rows = [{"kind": r["kind"], "label": one_line(r["label"]), "at": list(r["at"]), "look": KINDS[r["kind"]][1]} | ({"note": one_line(r["note"])} if one_line(r.get("note", "")) else {})
            for r in listed]
    names = "、".join(r["label"] for r in rows[:SHOWN]) + (" 等" if len(rows) > SHOWN else "")
    says = [f"有 {len(rows)} 样没画进来，引擎没查：{names}。装的时候看一眼它们碰不碰得到别的件"] if rows else []
    says += ["、".join(lost[:SHOWN]) + (f" 等 {len(lost)} 处" if len(lost) > SHOWN else "") + "没说线在哪，补上"] if lost else []
    it = unchecked(ID, last.id, TITLE, "；".join(says), ["not_drawn", *dict.fromkeys(p for r in rows for p in r["at"] if p in pkg.parts), *(f"wires.{w.id}" for w in pkg.wires)], ["not_drawn"] if lost else [])
    it.details |= {"not_drawn": rows, "no_cable": lost, "said_by": pkg.not_drawn["by"]}
    return it
