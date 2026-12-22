"""What a thing that goes into a hole is called: every check of an insert speaks of a pin, and here that becomes a screw
or a brass insert where it is one. Names from the package stay as they are.
"""
from __future__ import annotations

import re
from dataclasses import fields

from .core import Item
from .library import items
from .package import NOT_SAID, Package, Step
from .stackups import CLAMPS

# {family in the library of standard parts: what a person calls it}: the one table of names
FAMILY = {"screw": "螺丝", "tapping": "螺丝", "insert": "铜螺母", "pin": "销", "nut": "螺母", "bearing": "轴承", "servo": "舵机", "horn": "舵盘"}
PIN, SCREW, BRASS = FAMILY["pin"], FAMILY["screw"], FAMILY["insert"]
LABEL = ((PIN, "销"), (BRASS, "铜螺母|(热熔|滚花|嵌入)螺母"), (SCREW, "螺丝(?!刀)|螺钉|自攻|圆柱头"))         # the page has nearly the same words (web/src/model/fastener.ts)
OTHER = "(?<!铜)螺母|轴承|铜柱|螺柱|舵机|舵盘"          # a label with none of the words above, but one of these, is no screw
KEEP = ("螺丝或销", "销或螺丝",
        "没有哪根靠这一步对位的销穿过")           # the page looks for this sentence, to put labels for the ids before it, and then puts the name itself
# words that do not come out right by putting one name for the other; `{}` is the name
WORDS = {"一根销": {SCREW: "一颗{}", BRASS: "一个{}"}, "几根销": {SCREW: "几颗{}", BRASS: "几个{}"}, "哪根靠": {SCREW: "哪颗靠", BRASS: "哪个靠"},
         "销轴": "{}轴线", "销径": "{}直径", "销长是": "{}长度是", "量销长": "量{}长度", "销长和": "{}长度和", "销头": "{}前端", "离销端": "离{}末端", "销端": "{}末端", "一根圆销": "圆的", "圆销": "圆的",
         "销尖": {SCREW: "{}尖", BRASS: "{}前端"},
         "压不压得动：一根销几处紧配合": {SCREW: "拧不拧得动：一颗{}几处紧配合", BRASS: "压不压得动：一个{}几处紧配合"},
         "反向顶出：刚装完这一步时能不能把销顶出来": {SCREW: "取不取得出来：刚装完这一步时能不能把{}取出来", BRASS: "反向顶出：刚装完这一步时能不能把{}顶出来"},
         "压到底": {SCREW: "拧到底", BRASS: "压到底"}, "销": "{}"}


def called(pkg: Package, step: Step) -> str:
    """Told by what it is in the library, by its label, or by the holes it goes through when somebody said how tight those are
    (a guess: an unnamed stud in a thread is called a screw too). A label that speaks of a screw and of a brass insert (「拧进铜螺母的螺丝」) tells nothing.
    For a hold: by all that rely on it, when they are of one kind."""
    if step.action == "hold":
        kinds = {called(pkg, s) for s in pkg.steps if s.action == "insert" and step.id in s.aligned_by}
        return kinds.pop() if len(kinds) == 1 else PIN
    if step.action != "insert":
        return PIN
    part = pkg.parts[step.part]
    if part.spec in items():
        name = FAMILY[items()[part.spec].family]
        return name if name in (SCREW, BRASS) else PIN
    label = f"{part.label} {(pkg.standard.get(part.spec) or {}).get('label', '')}"
    known = [name for name, words in LABEL if re.search(words, label)]
    if PIN in known or not known and re.search(OTHER, label):
        return PIN
    if len(known) == 1:
        return known[0]
    fits = {h.fit for h in map(pkg.holes.get, step.raw.get("through", [])) if h.purpose != NOT_SAID}
    return SCREW if fits & set(CLAMPS) else BRASS if "heat_set" in fits else PIN


def speak(pkg: Package, step: Step, said):
    """The same, whatever it is (text, or lists and tables with text in them), with the thing called by its name."""
    name = called(pkg, step)
    if name == PIN:
        return said
    own = {*pkg.parts, *map(str, pkg.holes), *pkg.tools, *pkg.standard, *(x for p in pkg.parts.values() for x in (p.label, p.file)), *(h.label for h in pkg.holes.values()),
           *(str(t.get("label", "")) for t in (*pkg.tools.values(), *pkg.standard.values()))}
    if PIN in own:          # then nobody can tell which of the two a sentence is about
        return said
    keep = {*KEEP, *(n for n in own if any(w in n for w in WORDS))}
    find = re.compile("|".join(map(re.escape, [*sorted(keep, key=len, reverse=True), *sorted(WORDS, key=len, reverse=True)])))

    def word(m: re.Match) -> str:
        if (t := m.group()) in keep:
            return t
        to = WORDS[t]
        return (to if isinstance(to, str) else to[name]).format(name)

    def every(x):
        if isinstance(x, str):
            return find.sub(word, x)
        if isinstance(x, dict):
            return {k: every(v) for k, v in x.items()}
        return type(x)(every(v) for v in x) if isinstance(x, (list, tuple)) else x
    return every(said)


def spoken(pkg: Package, step: Step, found: list[Item]) -> list[Item]:
    for i in found if called(pkg, step) != PIN else []:
        for k in ("title", "summary", "details", "suggestions", "unknowns", "margin"):
            setattr(i, k, speak(pkg, step, getattr(i, k)))
        for f in fields(i.evidence):
            if f.name in ("measurements", "limits", "anchors"):
                setattr(i.evidence, f.name, speak(pkg, step, getattr(i.evidence, f.name)))
    return found
