"""Two reports side by side: what is solved, what is still there, what is new.

A problem only counts as solved when it failed, passes now, and nothing that was asked of it has changed.
Whatever was not checked in the newer report stays unchecked, whatever it was before.
"""
from __future__ import annotations

from .core import CANNOT_MOVE, CATEGORY_ZH, FAIL, PASS, UNCHECKED
from .not_drawn import ID as NOT_DRAWN, SAID_BEFORE
from .report import RULES, RULES_CHANGED, ReportError
from .requirements import differences, same
from .text import one_line

GROUPS = {"new": "新增", "still": "仍在", "resolved": "解决", "requirement_changed": "要求变化", "unchecked": "未查", "always_pass": "一直通过"}
MARKS = {"was_unchecked": "以前没查，不是这次改坏的", "requirements_changed": "要求也变了", "moved": "出问题的地方多了", "worse": "更重了",
         "regressed": "以前通过", "lost": "以前不通过，不算解决", "no_baseline": "以前没查，这次通过，没有可比的", "dropped": "这份报告里没有这一条"}


def _why_not(base: dict, head: dict) -> str | None:
    if why := _other_question(base.get("motion"), head.get("motion")):
        return why
    a, b = (r["versions"]["rules"] for r in (base, head))
    if a != b:
        return f"规则变过，不能直接比（{a} 和 {b}）：{'；'.join(_rules_changed(a, b)) or '改了什么这一版引擎不知道'}。用同一版引擎把两份都重查一遍再比"
    if base.get("motion") and base["versions"]["motion_rules"] != head["versions"]["motion_rules"]:
        return f"动作检查的规则变过，不能直接比（{base['versions']['motion_rules']} 和 {head['versions']['motion_rules']}）。用同一版引擎把两份都重查一遍再比"
    if not {i["id"] for i in base["items"]} & {i["id"] for i in head["items"]} - {NOT_DRAWN}:          # that one has the same name in any package
        return "没有一条对得上，不像同一套零件，或者查的不是同一步"
    return None


def _rules_changed(a: int, b: int) -> list[str]:
    """What is judged otherwise between two versions of the rules, whichever of them is the newer."""
    old, new = sorted((a, b))
    return [text for v, text in sorted(RULES_CHANGED.items()) if old < v <= new] + (["还有这一版引擎不认识的改动"] if new > RULES >= old else [])


def _other_question(a: dict | None, b: dict | None) -> str | None:
    """Reports of motions: only the same motion, or two sweeps, can be held against each other."""
    if bool(a) != bool(b):
        return "一份查的是装配，一份查的是动作"
    if not a:
        return None
    if a["kind"] != b["kind"]:
        return "一份是体检，一份是一段动作，问的不是一回事"
    if a["name"] != b["name"]:
        return "不是同一段动作（名字不同）；改的是同一段，就用同一个名字"
    return None


def _motion_change(a: dict, b: dict, rewritten: bool) -> dict:
    """What the motion does not do any more, or does now: changing it is a fair way out, but somebody should see what was given up."""
    turns = {j: [a["reach"].get(j), b["reach"].get(j)] for j in dict.fromkeys([*a["reach"], *b["reach"]]) if a["reach"].get(j) != b["reach"].get(j)}
    return ({"rewritten": True} if rewritten else {}) | {k: [a[k], b[k]] for k in ("seconds", "rows") if a[k] != b[k]} | ({"reach": turns} if turns else {})


def _asked_otherwise(ref: str, base: dict, head: dict) -> bool:
    if (ref in base) != (ref in head):
        return True
    a, b = base.get(ref), head.get(ref)
    if ref.startswith("before.") and isinstance(a, dict) and isinstance(b, dict):
        return any(b.get(part) != how for part, how in a.items())       # one more part in place is not asking for less
    return not same(a, b)


def _pair(old: dict | None, new: dict | None, was: dict, now: dict, added: bool = False) -> tuple[str, list[str], list[str]]:
    """(group, marks, the requirements behind this item that changed). `added`: what only the new one depends on counts too: a weight that
    is said for the first time can hold up an arm."""
    refs = []
    if old:
        used = set(new["depends_on"]) if new else set(old["depends_on"])
        refs = [d for d in old["depends_on"] if d not in used or _asked_otherwise(d, was, now)]
        if added and new:
            refs += [d for d in new["depends_on"] if d not in old["depends_on"]]
    before, after = (i["status"] if i else None for i in (old, new))
    asked = ["requirements_changed"] if refs else []
    if after == FAIL:
        if before == FAIL:
            order = [CANNOT_MOVE, *CATEGORY_ZH]
            marks = ["worse"] if order.index(new["category"]) < order.index(old["category"]) else []
            more = any(set(new["where"][k]) - set(old["where"][k]) for k in ("parts", "holes"))
            return "still", marks + (["moved"] if more else []) + asked, refs
        return "new", (["was_unchecked"] if before != PASS else []) + asked, refs
    if after == PASS:
        if before == FAIL:
            return ("requirement_changed" if refs else "resolved"), [], refs
        if before == PASS:
            return "always_pass", asked, refs
        return "unchecked", ["no_baseline"] + asked, refs
    marks = {PASS: ["regressed"], FAIL: ["lost"]}.get(before, [])
    return "unchecked", marks + (["dropped"] if new is None else []) + asked, refs


def compare(base: dict, head: dict) -> dict:
    """`base` and `head` as `read_report` gives them. `stop` is true when somebody has to look before going on."""
    try:
        return _compare(base, head)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:         # somebody made up a report and its id
        raise ReportError("有一份报告的内容不全或坏了，对比不了；重新查一遍") from exc


def _compare(base: dict, head: dict) -> dict:
    why = _why_not(base, head)
    out: dict = {"base": base["report_id"], "head": head["report_id"], "comparable": why is None, "not_comparable_reason": why,
                 "rules_changed": _rules_changed(*(r["versions"]["rules"] for r in (base, head))),
                 "counts": dict.fromkeys(GROUPS, 0), **{g: [] for g in GROUPS}, "coverage_change": None, "requirement_changes": [],
                 "baseline_changed": False, "same_version": False, "engine_differs": False, "say_again": None, "stop": True, "stop_reasons": []}
    if why:
        out["stop_reasons"] = [f"比不了：{why}"]
        out["summary_zh"] = f"比不了：{why}"
        return out
    was, now = base["requirements"]["entries"], head["requirements"]["entries"]
    old, new = ({i["id"]: i for i in r["items"]} for r in (base, head))
    marked: dict[str, list[str]] = {}
    for n in [*new, *(k for k in old if k not in new)]:
        a, b = old.get(n), new.get(n)
        group, marks, refs = _pair(a, b, was, now, added="motion" in base)
        for m in marks:
            marked.setdefault(m, []).append(n)
        out[group].append(n if group == "always_pass" and not marks else {
            "id": n, "title": (b or a)["title"], **{f"{k}_{f}": (i or {}).get(f) for k, i in (("base", a), ("head", b)) for f in ("status", "category")},
            "marks": marks, "marks_zh": [MARKS[m] for m in marks], "requirements": refs, "summary": (b or {}).get("summary")})
    out["counts"] = {g: len(out[g]) for g in GROUPS}
    steps = [{s["id"] for s in r["plan"]["steps"] if s["checked"]} for r in (base, head)]
    out["coverage_change"] = {k: [r["coverage"][k] for r in (base, head)] for k in ("total_steps", "checked_steps")} | {
        "dropped_steps": [s["id"] for s in base["plan"]["steps"] if s["id"] in steps[0] - steps[1]],
        "dropped_items": [n for n in old if n not in new]}
    out["requirement_changes"] = differences(was, now)
    out["baseline_changed"] = base["fingerprints"]["baseline"] != head["fingerprints"]["baseline"]
    out["same_version"] = base["fingerprints"]["package"] == head["fingerprints"]["package"]
    if base.get("motion"):
        out["same_version"] = out["same_version"] and base["fingerprints"]["motion"] == head["fingerprints"]["motion"]
        out["motion_change"] = _motion_change(base["motion"], head["motion"], base["fingerprints"]["motion"] != head["fingerprints"]["motion"])
    out["engine_differs"] = base["versions"]["engine"] != head["versions"]["engine"]
    drop = out["coverage_change"]
    still = "motion" in base and base["motion"]["reach"] and not head["motion"]["reach"]
    a, b = (r["motion"].get("start") if "motion" in base else None for r in (base, head))          # {}: as drawn
    away = b and a != b
    if b:
        out["motion_change"]["start"] = b
    out["stop_reasons"] = [text for bad, text in (
        (out["new"], f"新增 {len(out['new'])} 条不通过：{_ids(out['new'])}"),
        (marked.get("regressed"), f"以前通过，这次没查成：{_ids(marked.get('regressed', []))}"),
        (marked.get("lost"), f"以前不通过，这次没查成：{_ids(marked.get('lost', []))}"),
        (drop["dropped_steps"], f"少查了第 {'、'.join(drop['dropped_steps'])} 步"),
        (drop["dropped_items"], f"少查了 {_ids(drop['dropped_items'])}"),
        (marked.get("worse"), f"变得更重：{_ids(marked.get('worse', []))}"),
        (marked.get("moved"), f"出问题的地方多了：{_ids(marked.get('moved', []))}"),
        (out["requirement_changes"], f"要求变了 {len(out['requirement_changes'])} 处，要人确认"),
        (out["baseline_changed"], "两份按的基准不同"),
        (away, "起点换了，从画的样子转到新起点的那一段没查：原来碰的地方可能就在那一段里。把那一段写成第一行，从画的样子开始再查一次"),
        (still, "这段动作现在哪个关节都不转"),
        (base["verdict"]["whole"] == PASS != head["verdict"]["whole"] and not out["new"], f"{'整套' if 'motion' not in base else '体检' if base['motion']['kind'] == 'sweep' else '这段动作'}以前通过，现在不算了：{'；'.join(head['verdict']['why_not_pass'])}"),
        (out["same_version"], "两份查的是同一版，没有改东西")) if bad]
    out["stop"] = bool(out["stop_reasons"])
    out["say_again"] = next((w for w in head["verdict"]["why_not_pass"] if w.startswith(SAID_BEFORE)), None)       # no reason to stop: it is so after every new version of a part
    out["summary_zh"] = _summary(out)
    return out


def _ids(rows: list, most: int = 6) -> str:
    names = [r if isinstance(r, str) else r["id"] for r in rows]
    return "、".join(names[:most]) + (f" 等 {len(names)} 条" if len(names) > most else "")


def _reach(r: list[float] | None) -> str:
    return "不动" if r is None else f" {r[0]:g} 到 {r[1]:g} 度"


def _summary(c: dict) -> str:
    lines = ["｜".join(f"{zh} {c['counts'][g]}" for g, zh in GROUPS.items()) + ("｜停：先让人看" if c["stop"] else "｜没有要停的")]
    lines += [f"- {r}" for r in c["stop_reasons"]]
    for g, zh in GROUPS.items():
        for r in c[g] if g != "always_pass" else []:
            says = [m for m in r["marks_zh"] if m != MARKS["requirements_changed"]]
            says += [f"要求变了：{'、'.join(r['requirements'])}"] if r["requirements"] and g != "unchecked" else []
            text = r["summary"] if g != "unchecked" or says else None      # what never was checked is known already
            lines.append(f"- {zh}｜{r['id']} {r['title']}" + (f"（{'；'.join(says)}）" if says else "") + (f"：{text}" if text else ""))
    if m := c.get("motion_change"):
        said = [f"{one_line(j)} 原来{_reach(a)}，现在{_reach(b)}" for j, (a, b) in m.get("reach", {}).items()]
        said += [f"{zh}从 {m[k][0]:g} 变成 {m[k][1]:g}" for k, zh in (("seconds", "秒数"), ("rows", "行数")) if k in m]
        if "start" in m:
            lines.append("- 从画的样子转到起点的那一段没查")
        lines.append("- 动作改了：" + "；".join(said or ["先后、快慢，或者不转的关节停在几度"]) + "。看看还是不是想要的动作")
    if c["say_again"] and not any(c["say_again"] in r for r in c["stop_reasons"]):
        lines.append(f"- {c['say_again']}")
    if c["engine_differs"]:
        lines.append("- 两份不是同一版引擎查的，规则版本相同，可以比")
    return "\n".join(lines)
