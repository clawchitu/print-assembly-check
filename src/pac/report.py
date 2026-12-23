"""report.json: what one check found, on which files, by which rules.

The report id is a fingerprint of the result. The same files checked by the same rules give the same id, and
a report that was changed afterwards no longer fits its id (`read_report` refuses it).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import re
from collections import Counter
from itertools import groupby
from pathlib import Path

from . import __version__, fixing, not_drawn
from .core import CATEGORY_ZH, DECIDES_ASSEMBLY, FAIL, NOT_YET, HARD, LOOSE, LOW, MISMATCH, PASS, STATUS_ZH, STUCK, UNCHECKED, CANNOT, Item
from .later import RULE_KEYS, as_drawn, not_compared, used
from .names import SCREW, called
from .package import Package, Step, nth
from .requirements import compare, dropped_steps, fingerprint, read, requirements
from .text import canonical, deeper, no_twins, one_line, tidy

SCHEMA = "pac.report/2"
TITLE = "# 装配检查："
RULES = 8               # goes up with every change that gives the same input another status, category or number
RULES_CHANGED = {       # {version: what is judged otherwise from then on}: said when two reports cannot be compared because of it
    2: "一个打印件的文件里有几块互不相连的实体时，留住一块不再算整件都留得住",
    3: "套在螺丝、销上的件，证明了一整圈过不去两头的大盘，「留不留得住」从未查改成通过（掉不出来）",
    4: "外面件的孔被坐在里面的铜螺母、套筒整圈包住，销和螺丝碰不到的，不再算漏写：「孔和说明对得上」「压不压得动」「入口」可能从未查改成通过，「留不留得住」可能从未查改成判得出",
    5: "没写 gear_min_depth_coef 时，齿顶高系数小于 1 的短齿按自己的齿高打折（系数的 1.7 倍），咬深可能从不通过改成通过；系数不到 0.8 的，咬深和重合度都够也报未查；模型的齿比说明写的高时按量到的算，可能从通过改成不通过",
    6: "只在说明里写了靠胶、卡扣、压进窝里、打印螺纹或一句话固定的件，不再能证明别的件被它挡住：「定位」「入口」可能从通过改成未查，铜螺母、套筒这样固定的，外面那个孔又算漏写；用 state 写明已经装好的照旧",
    7: "同一件上宽窄两段接着的孔，只写了一段时，另一段不看坐标的舍入误差了：销在宽的那段里按最不利也够松的，算同一个孔（螺丝头周围另看「螺丝头周围放不放得下」）；不够松的、里面有别的件的一律算漏写。「孔和说明对得上」「压不压得动」「入口」「留不留得住」两个方向都可能变",
    8: "插头插得进的，多一条「插的时候手或工具够不够得着」：旁边空的通过，深洞、窄缝里的未查，整套可能因此从通过改成未查",
}
NOT_THE_RESULT = ("report_id", "run", "images", "image_problems", "image_sha256", "meshes")


KEYS = ("versions", "fingerprints", "run", "package", "step_filter", "inputs", "requirements", "baseline", "coverage", "plan", "actions", "headline", "verdict",
        "overall", "overall_zh", "counts", "counts_by_category", "items", "notes", "images", "image_problems", "image_sha256")


class ReportError(ValueError):
    """This is not a report, or not the one it says it is."""


def report_id(report: dict) -> str:
    """Neither when, where and by whom it was run nor the pictures count: they do not change what was found."""
    core = {k: v for k, v in report.items() if k not in NOT_THE_RESULT}
    core["items"] = [{k: v for k, v in i.items() if k != "images"} for i in core["items"]]
    core["package"] = {k: v for k, v in core["package"].items() if k != "folder"}
    return "r-" + hashlib.sha256(canonical(core)).hexdigest()[:16]


def read_report(path: Path | str) -> dict:
    """Read a report.json, or the one in a folder. A report that does not fit its id is refused."""
    path = Path(path)
    path = path / "report.json" if path.is_dir() else path
    try:
        report = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_twins)
    except (OSError, ValueError, RecursionError) as exc:
        raise ReportError(f"读不了报告 {path.name}：{getattr(exc, 'strerror', None) or exc}") from exc
    if not isinstance(report, dict) or report.get("schema") != SCHEMA or deeper(report, 40):
        raise ReportError(f"{path.name} 不是 {SCHEMA} 的报告；旧报告要重新查一遍")
    try:
        same = report_id(report) == report.get("report_id")
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):      # no package, half a character ("\ud800")
        same = False
    if not same:
        raise ReportError(f"{path.name} 的内容和报告号对不上：报告被改过")
    if any(k not in report for k in KEYS):
        raise ReportError(f"{path.name} 是更早的版本写的，缺内容；重新查一遍")
    names = [report["images"], report["image_problems"], *(i.get("images", []) for i in report["items"])]     # not in the id
    if not (isinstance(report["run"], dict) and isinstance(report["image_sha256"], dict)
            and all(isinstance(x, list) and all(isinstance(n, str) for n in x) for x in names)):
        raise ReportError(f"{path.name} 里图片或调用记录的内容坏了；重新查一遍")
    try:
        summary_zh(report)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:        # somebody made up a report and its id
        raise ReportError(f"{path.name} 的内容不全或坏了；重新查一遍") from exc
    return report


def overall(items: list[Item]) -> str:
    st = {i.status for i in items}
    if FAIL in st:
        return FAIL
    if UNCHECKED in st or not items:
        return UNCHECKED
    return PASS


LONGEST = 30            # characters, spaces not counted: a longer conclusion goes without the names of the parts


def _name(pkg: Package, part: str) -> str:
    """The label of a part for a sentence: without the remark in brackets at its end, and with a space where
    Chinese follows a letter or a digit. The remark stays when it is what tells two parts apart, and the
    name in the description is added when nothing else does."""
    def bare(n: str) -> str:
        label = one_line(pkg.parts[n].label) or n
        return re.sub(r"\s*（[^（）]*）$", "", label) or label
    label = bare(part)
    if any(n != part and bare(n) == label for n in pkg.parts):
        label = one_line(pkg.parts[part].label) or part
        if any(n != part and (one_line(pkg.parts[n].label) or n) == label for n in pkg.parts):
            label += f" {part}"
    return label + (" " if label[-1:].isascii() else "")


def _standing(items: list[Item]) -> list[Item]:
    """What this version leaves open for every pin and screw alike. One of 150 of these is no news, so they
    are counted apart from what was not checked for a reason of its own."""
    return [i for i in items if i.status == UNCHECKED and i.check in NOT_YET]


def _kinds(items: list[Item]) -> str:
    return "、".join(zh for k, zh in NOT_YET.items() if any(i.check == k for i in items))


def _of_which(items: list[Item]) -> str:
    left = _standing(items)
    return f"（其中{_kinds(left)} {len(left)}）" if left else ""


def _asked(pkg: Package, step: Step, check: str) -> str:
    return {"final_clear": "到位后碰不碰", "path": "插入路线" if step.action == "insert" else "放入路线", "holes": "孔的位置",
            "pin": f"{called(pkg, step)}的尺寸", "fits": "配合松紧", "press": "拧不拧得动" if called(pkg, step) == SCREW else "压不压得动", "entry": "找孔", "plug": "插头"}[check]


def _odds(pkg: Package, items: list[Item]) -> str:
    """What does not agree, of the failures of that kind."""
    said = {"direction_blocked": "放入方向", "hole_mismatch": "孔", "fit_mismatch": "配合松紧", "size_mismatch": "螺丝和螺纹的规格"}
    steps = {s.id: s for s in pkg.steps}
    what = list(dict.fromkeys("垫圈" if "only" in i.details else called(pkg, steps[i.step]) if i.failure == "pin_mismatch" else said[i.failure] for i in items if i.category == MISMATCH))
    return "螺丝和螺纹不是一个规格，换螺丝或者改说明" if what == [said["size_mismatch"]] else f"说明和模型对不上（{'、'.join(what)}），先对齐资料"


def _left_open(pkg: Package, left: list[Item], short: bool) -> str:
    """What was not checked, by the name of the first that decides whether it goes together at all."""
    first = next((i for i in left if i.check in DECIDES_ASSEMBLY), None)
    if first is None:
        return f"另有 {len(left)} 项没查"
    step = next(s for s in pkg.steps if s.id == first.step)
    what = _asked(pkg, step, first.check)
    name = "" if short or not step.part else _name(pkg, step.part)
    if name and first.check == "pin":
        what = "的尺寸"         # not "肩螺丝螺丝的尺寸"
    return f"{name}{what}" + (f"等 {len(left)} 项没查" if len(left) > 1 else "没查")


def _cannot(pkg: Package, items: list[Item], short: bool) -> str:
    """"X is blocked by Y", when one of the failures knows by what."""
    for i in items:
        if i.category == CANNOT and i.failure in ("overlap", "blocked") and i.evidence.parts:
            if short:
                return "被挡住，装不上"
            step = next(s for s in pkg.steps if s.id == i.step)
            by = [_name(pkg, n) for n in i.evidence.parts]
            what = _name(pkg, step.part) if step.part else pkg.standard[step.raw["plug"]].get("label", "插头") if step.action == "connect" else f"{step.raw['sub']} 这一摊"
            return f"{what}被{'、'.join([n.strip() for n in by[:-1]] + by[-1:])}挡住，装不上"
    return "装不上"


def conclusion(pkg: Package, items: list[Item], only: list[str] = ()) -> str:
    """One step in one sentence: what is proven, then what was not checked, by name. It never says that
    something goes together. `only`: the actions that were checked, when that was not all of them."""
    if not items:
        return "未查"
    left = [i for i in items if i.status == UNCHECKED]
    bad = {i.category for i in items if i.status == FAIL}

    def say(short: bool) -> str:
        if CANNOT in bad:
            return _cannot(pkg, items, short) + (f"；另有 {len(left)} 项没查" if left else "")
        if MISMATCH in bad:
            return _odds(pkg, items) + (f"；另有 {len(left)} 项没查" if left else "")
        if bad:
            text = "，".join(zh for c, zh in ((LOOSE, "装上后留不住"), (HARD, "难装"), (STUCK, "装上后拆不出"), (LOW, "余量小")) if c in bad)
            return text + (f"；{_left_open(pkg, left, short)}" if left else "")
        if left and len(left) == len(_standing(items)):
            return f"已查的都通过；{_kinds(left)}没查"
        if left:
            return f"还不能下结论：{_left_open(pkg, left, short)}"
        return "已查的都通过" if only else "这一步检查全部通过"
    text = say(False)
    return (text if len(text.replace(" ", "")) <= LONGEST else say(True)) + (f"（只查了动作 {'、'.join(only)}）" if only else "")


def _count(items: list[Item]) -> dict:
    return {"counts": {k: sum(1 for i in items if i.status == k) for k in (PASS, FAIL, UNCHECKED)},
            "counts_by_category": {c: sum(1 for i in items if i.category == c) for c in CATEGORY_ZH}}


def _partly(pkg: Package, step: str, items: list[Item]) -> list[str]:
    """The actions of a step that were checked, when that was not all of them."""
    done = list(dict.fromkeys(i.step for i in items if i.status != UNCHECKED and pkg.plan_step(i.step) == step))
    there = [s.id for s in pkg.steps if s.action != "state" and pkg.plan_step(s.id) == step]
    return done if len(done) < len(there) else []


def _only_said(pkg: Package) -> set[str]:
    """The parts that are only said to be in place, so nobody checked how they got there. One part has to be
    the first, and nothing can be in its way."""
    first = {}                  # of every sub-assembly
    for s in pkg.steps:
        first.setdefault(s.where, s)
    return {n for s in pkg.steps if s.action == "state" and not (s is first[s.where] and len(s.raw["installed"]) == 1) for n in s.raw["installed"]}


def plan_rows(pkg: Package, items: list[Item], only: str | None = None) -> list[dict]:
    """Every step of the plan with what was found; without a plan, the steps the description mentions."""
    known = pkg.plan is not None
    rows = pkg.plan or [{"id": n, "name": next(s.title for s in pkg.steps if pkg.plan_step(s.id) == n), "desc": ""}
                        for n in dict.fromkeys(pkg.plan_step(s.id) for s in pkg.steps)]
    out = []
    for n, row in enumerate(rows, 1):
        there = [s for s in pkg.steps if pkg.plan_step(s.id) == row["id"]]
        mine = [i for i in items if pkg.plan_step(i.step) == row["id"] and i.id != not_drawn.ID]         # that is of the whole
        checked = any(i.status != UNCHECKED for i in mine)
        reason = None
        if not checked:
            reason = ("装配说明里没有这一步的做法" if not there else
                      "只写了装完的状态，没有检查" if all(s.action == "state" for s in there) else
                      "每一条都是未查" if mine else f"这次只查了第 {only} 步，没选这一步")
        cats = [c for c in CATEGORY_ZH if any(i.category == c for i in mine)]
        out.append({"n": n if known else None, **row, "actions": [s.id for s in there], "checked": checked,
                    "status": overall(mine), "worst_category": cats[0] if cats else None, **_count(mine),
                    "conclusion": conclusion(pkg, mine, _partly(pkg, row["id"], mine)), "reason": reason})
    return out


def coverage(pkg: Package, rows: list[dict], items: list[Item]) -> dict:
    """How much of the whole plan was looked at."""
    done = [r["id"] for r in rows if r["checked"]]
    total = len(rows) if pkg.plan is not None else None
    parts = {n: p for n in done if (p := _partly(pkg, n, items))}
    which = f"第 {'、'.join(done[:8])}{' ……' if len(done) > 8 else ''} 步" if done else ""
    if total is None:
        text = f"总步数未知（装配包里没有完整计划），查了 {len(done)} 步" + (f"：{which}" if done else "")
    elif len(done) == total and not parts:
        said = len(_only_said(pkg))
        text = f"共 {total} 步，" + (f"每步都查过，但有 {said} 个件只写了装完的状态" if said else "都查了")
    else:
        text = f"共 {total} 步，查了 {len(done)} 步" + (f"（{which}）" if done else "") + (f"，其余 {total - len(done)} 步未查" if total > len(done) else "")
    if parts:
        text += "，其中" + "、".join(f"第 {n} 步只查了 {'、'.join(p)}" for n, p in list(parts.items())[:3]) + (f" 等 {len(parts)} 步只查了一部分" if len(parts) > 3 else "")
    return {"total_steps": total, "checked_steps": len(done), "unchecked_steps": None if total is None else total - len(done),
            "text": text, "fixing": fixing.overview(pkg.steps), "unchecked_kinds": [zh for k, zh in NOT_YET.items() if any(i.check == k for i in _standing(items))],
            "standing_unchecked": {"total": len(_standing(items)), "by_check": {k: sum(1 for i in _standing(items) if i.check == k) for k in NOT_YET}}}


def agreed(base: dict) -> tuple[str, str]:
    """What is to be said about the requirements: (why this cannot be a pass, the end of the first line)."""
    n = len(base["changes"])
    return {"none": ("基准未确认", "基准未确认，结果只供探索"),
            "locked": ("", f"按 {base.get('accepted_by')} {str(base.get('accepted_at'))[:10]} 确认的基准查的"),
            "changed": (f"要求和确认过的基准有 {n} 处不同", f"要求和确认过的基准有 {n} 处不同，结果只供探索，要人确认"),
            "invalid": ("基准文件坏了或被改过", "基准文件坏了或被改过，结果只供探索")}[base["status"]]


def verdict(pkg: Package, items: list[Item], cover: dict, base: dict | None = None) -> dict:
    """What can be said of the whole assembly. It only passes when nothing is left open: every step of a
    known plan was checked in full, everything passed, and the requirements are the ones that were agreed on."""
    not_agreed, end = agreed(base or {"status": "none", "changes": []})
    confirmed = bool(base) and base["status"] == "locked"
    unseen = not_drawn.open_(pkg, confirmed)
    found = _count(items)
    c, kinds = found["counts"], [f"{CATEGORY_ZH[k]} {n}" for k, n in found["counts_by_category"].items() if n]
    parts = [n for n in dict.fromkeys(pkg.plan_step(i.step) for i in items)
             if _partly(pkg, n, items)]
    given, open_ = _only_said(pkg), not_compared(pkg)
    not_yet, unused = [i for i in items if i.check == "not_yet"], [f"rules.{k}" for k in used(pkg.data.get("rules") or {}, RULE_KEYS)]
    why = [text for bad, text in (
        (c[FAIL], f"有 {c[FAIL]} 条不通过"), (c[UNCHECKED], f"有 {c[UNCHECKED]} 条未查"), (not items, "什么都没查"),
        (cover["total_steps"] is None, "总步数未知"), (cover["unchecked_steps"], f"其余 {cover['unchecked_steps']} 步未查"),
        (parts, f"第 {'、'.join(parts)} 步只查了一部分"),
        (not_yet, f"有 {len(not_yet)} 个动作用到了本版还不会查的写法"), (unused, f"说明里的 {'、'.join(unused)} 本版没有查"),
        (open_, f"有 {len(open_)} 个标准件的尺寸没和模型核对，或对不上"),
        (given, f"有 {len(given)} 个件只写了装完的状态，怎么装上的没查"), (unseen, unseen), (not_agreed, not_agreed)) if bad]
    whole = FAIL if c[FAIL] else UNCHECKED if why else PASS
    line = [cover["text"], f"不通过 {c[FAIL]}" + (f"（{'、'.join(kinds)}）" if kinds else ""), f"未查 {c[UNCHECKED]}{_of_which(items)}", f"通过 {c[PASS]}", *not_drawn.line(pkg, confirmed), end]
    return {"checked": overall(items), "whole": whole, "whole_zh": STATUS_ZH[whole], "why_not_pass": why, "first_line": "｜".join(line)}


def headline(pkg: Package, items: list[Item], whole: str = UNCHECKED, not_done: int | None = None) -> str:
    """The whole report in one sentence: the conclusion of its only step, or every step with a problem,
    the worst five when there are more. `not_done`: steps nobody looked at, as the first line counts them."""
    if any(i.id == not_drawn.ID for i in items):            # of the whole, not of the step it is shown with
        return headline(pkg, [i for i in items if i.id != not_drawn.ID], whole, not_done) + "；没画进来的东西没查"
    says = {r["id"]: r["conclusion"] for r in plan_rows(pkg, items) if any(pkg.plan_step(i.step) == r["id"] for i in items)}
    if len(says) <= 1:
        return next(iter(says.values()), "什么都没查")
    left = [i for i in items if i.status == UNCHECKED]
    if not_done is None:
        not_done = sum(not r["checked"] for r in plan_rows(pkg, items)) if pkg.plan else 0
    rest = f"；其余 {not_done} 步未查" if not_done else ""
    bad: dict[str, list[int]] = {}         # {step: how many failures of each category, worst category first}
    for i in items:
        if i.status == FAIL:
            bad.setdefault(pkg.plan_step(i.step), [0] * len(CATEGORY_ZH))[list(CATEGORY_ZH).index(i.category)] += 1
    if not bad:
        if left and len(left) == len(_standing(items)):
            return f"已查的都通过；{_kinds(left)}没查{rest}"
        if left:
            first = next((i for i in left if i.check in DECIDES_ASSEMBLY), None)
            at = f"第 {pkg.plan_step(first.step)} 步的" if first else ""
            text = f"还不能下结论：{at}{_left_open(pkg, left, False)}"
            return (text if len(text.replace(" ", "")) <= LONGEST else f"还不能下结论：{at}{_left_open(pkg, left, True)}") + rest
        return "全部通过" if whole == PASS else "已查的都通过" + rest
    worst = sorted(bad, key=lambda n: bad[n], reverse=True)[:5]
    text = "；".join(f"第 {n} 步：{says[n]}" for n in says if n in worst)
    if len(bad) > 5:
        text += f"；另有 {len(bad) - 5} 步有不通过"
    other = [i for i in left if pkg.plan_step(i.step) not in worst]
    return text + (f"；其他步骤还有 {len(other)} 项没查{_of_which(other)}" if other else "") + rest


def run_info(via: str = "python", client: str | None = None, by: str | None = None) -> dict:
    """When and through what it was run. `client` and `by` are what the caller says, nothing is looked up."""
    def said(text):
        return one_line(text)[:200] or None if text else None
    return {"checked_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"), "via": via,
            "client": said(client), "by": said(by)}


def _references(pkg: Package, step: Step, item: Item) -> list[str]:
    """What an item depends on, as references into the description: `parts.<name>`, `standard_parts.<spec>`,
    `tools.<name>`, `steps.<id>`, `holes.<id>`, `limits`, `stackups` (a part that is there is where a guess puts it), and
    `before.<id>`: which parts are in place
    when that step starts and whether each is fixed, tied to a fixed one by a pin, or
    neither, as the order of the steps makes it. Rather one too many than one too few: a problem that
    goes away while something here changed is not taken for solved."""
    if item.id == not_drawn.ID:
        return ["not_drawn", *(f"parts.{d}" if d in pkg.parts else d for d in item.depends_on if d in pkg.parts or d.startswith("wires."))]
    out, specs = [], []
    for d in item.depends_on:
        table, _, rest = d.partition(".")
        if d in pkg.parts:
            out.append(f"parts.{d}")
        elif table == "standard_parts":
            specs.append(next((s for s in pkg.standard if rest.startswith(f"{s}.")), None))
        elif table == "tools" and rest in pkg.tools or table in ("steps", "holes", "limits", "gears", "stackups"):
            out.append(d)
    out += [f"steps.{step.id}", f"before.{step.id}"]
    if step.action == "insert" and item.check != "sight":
        specs.append(pkg.parts[step.part].spec)     # every one of them first asks whether the pin is as described
        out += [f"holes.{h}" for h in step.raw["through"]]
        if item.check == "entry":
            out.append(f"tools.{step.raw.get('removal_tool')}")         # may be what to feel for the hole with
            out += [f"{t}.{s}" for s in step.aligned_by for t in ("steps", "before")]
            # how the held part is judged also looks at the other pins that rely on the same hold
            out += [f"steps.{s.id}" for s in pkg.steps if s.action == "insert" and set(s.aligned_by) & set(step.aligned_by)]
        if item.check not in ("pin", "holes"):
            out.append("limits")                    # also decides how much the wall of a tight bore gives way
    elif step.action == "hold":
        for s in pkg.steps:
            if s.action == "insert" and step.id in s.aligned_by:
                specs.append(pkg.parts[s.part].spec)
                out.append(f"tools.{s.raw.get('removal_tool')}")
                out += [f"steps.{s.id}", f"parts.{s.part}"] + [f"holes.{h}" for h in s.raw["through"] if pkg.holes[h].part == step.part]
        out += [f"holes.{h}" for h in step.raw["for_holes"]]
    elif item.check == "passage":
        out.append("limits")
    out += [f"standard_parts.{s}" for s in specs if s in pkg.standard] + (["stackups"] if as_drawn(pkg, step) else [])
    return [r for r in dict.fromkeys(out) if r != "tools.None"]


def _subject(step: Step) -> dict:
    holes = step.raw["through"] if step.action == "insert" else step.raw["for_holes"] if step.action == "hold" else []
    return {"part": step.part, "holes": list(holes)}


def _entry(pkg: Package, item: Item) -> dict:
    step = next(s for s in pkg.steps if s.id == item.step)
    ev = item.evidence
    return {"id": item.id, "check": item.check, "step": item.step, "plan_step": pkg.plan_step(item.step),
            "title": item.title, "status": item.status,
            "status_zh": STATUS_ZH[item.status], "category": item.category, "category_zh": CATEGORY_ZH.get(item.category),
            "summary": item.summary, "reason": item.reason,
            "suggestions": item.suggestions, "unknowns": item.unknowns, "subject": {"part": None, "holes": []} if item.id == not_drawn.ID else _subject(step),
            "where": {"parts": ev.parts, "holes": ev.holes} if item.status == FAIL else None,
            "measurements": ev.measurements, "limits": ev.limits, "margin": item.margin, "anchors": ev.anchors, "images": [],
            "depends_on": _references(pkg, step, item), "details": item.details}


def _guesses(pkg: Package, baseline: str) -> str:
    """Stands right beside what is concluded, until a person has agreed to what is asked."""
    n = len(pkg.data.get("guessed", []))
    return f"（有 {n} 处是猜的，没有人确认）" if n and baseline != "locked" else ""


def build_report(pkg: Package, items: list[Item], step: str | None, run: dict | None = None) -> dict:
    """The whole report but for the pictures; `report_id` does not depend on those."""
    files = {p.file: p.sha256_found for p in pkg.parts.values()}
    asked = requirements(pkg)
    base = compare(pkg.root, asked)
    rows = plan_rows(pkg, items, step)
    if base["status"] == "changed":         # a step that was agreed on does not leave the count by leaving the description
        rows += [{"n": None, "id": n, "name": "", "desc": "", "actions": [], "checked": False, "status": UNCHECKED, "worst_category": None,
                  **_count([]), "conclusion": "未查", "reason": "基准里有，这次的说明里没有"} for n in dropped_steps(read(pkg.root)["requirements"], pkg)]
    cover = coverage(pkg, rows, items)
    says = verdict(pkg, items, cover, base)
    drawn = {s.id: as_drawn(pkg, s) for s in pkg.steps if s.action != "state" and s.id not in pkg.later and any(i.step == s.id for i in items)}
    report = {
        "schema": SCHEMA,
        "versions": {"engine": __version__, "rules": RULES, "assembly_schema": pkg.data["schema"]},
        "fingerprints": {"assembly": pkg.sha256,
                         "package": hashlib.sha256(canonical({"assembly": pkg.sha256, "files": files})).hexdigest(),
                         "requirements": fingerprint(asked), "baseline": base["fingerprint"]},
        "run": run or run_info(),
        "package": {"name": pkg.name, "folder": pkg.root.resolve().name, "version": pkg.data.get("version"), "frame": pkg.data.get("frame"),
                    "source": pkg.data.get("source")},
        "step_filter": step,
        "inputs": {n: {"file": p.file, "label": p.label, "kind": p.kind, "sha256_expected": p.sha256,
                       "sha256": p.sha256_found, "usable": p.usable, "problem": p.problem} for n, p in pkg.parts.items()},
        "requirements": {"entries": asked},
        "baseline": base,
        "coverage": cover,
        "plan": {"known": pkg.plan is not None, "steps": rows},
        "actions": {s.id: {"title": s.title, "action": s.action, "part": s.part, "repeat_of": s.id.partition("#")[0] if "#" in s.id else None,
                             "as_drawn": drawn.get(s.id, []), "not_compared": not_compared(pkg, s) if s.id in drawn else {}}
                    for s in pkg.steps},
        "headline": headline(pkg, items, says["whole"], cover["unchecked_steps"]) + _guesses(pkg, base["status"]),
        "verdict": says,
        "overall": overall(items),
        "overall_zh": STATUS_ZH[overall(items)],
        **_count(items),
        "items": tidy([_entry(pkg, i) for i in items]),
        "notes": pkg.notes,
        "images": [], "image_problems": [], "image_sha256": {},
    }
    return {"schema": SCHEMA, "report_id": report_id(report), **report}


def summary_zh(report: dict, passed: bool = True) -> str:
    """summary.md, from nothing but the report. `passed`: with a line for every item that passed."""
    if report.get("motion"):
        return _motion_zh(report, passed)
    c, kinds = report["counts"], [f"{CATEGORY_ZH[k]} {n}" for k, n in report["counts_by_category"].items() if n]
    plan = {s["id"]: s for s in report["plan"]["steps"] if s["checked"]}
    lines = [TITLE + f"{_md(report['package']['name'])}",
             "",
             report["verdict"]["first_line"],
             "",
             f"整套：**{report['verdict']['whole_zh']}**。查过的：**{report['overall_zh']}**（通过 {c[PASS]}，不通过 {c[FAIL]}"
             f"{'（' + '、'.join(kinds) + '）' if kinds else ''}，未查 {c[UNCHECKED]}）。未查的不算通过。",
             "",
             _md(report["headline"]) + "。",
             *([f"只查了第 {report['step_filter']} 步，其余步骤没查。"] if report["step_filter"] else []),
             *([_md(held["text"]) + "。"] if (held := report["coverage"].get("fixing")) else []),
             ""]
    bad_inputs = [f"- {_md(n)}：{_md(v['problem'])}" for n, v in report["inputs"].items() if v["problem"]]
    if bad_inputs:
        lines += ["输入有问题（受影响的项标了未查）：", *bad_inputs, ""]
    guessed: dict[str, tuple[dict, list[str]]] = {}
    for n, a in report["actions"].items():
        for g in a.get("as_drawn", []):          # a report from before does not have it
            guessed.setdefault(g["id"], (g, []))[1].append(_base(n))
    if guessed:
        lines += ["有的件画在估的位置上，下面这些步骤只按画的位置查；走到两头碰不碰，见「估的尺寸走到两头」那几条：",
                  *[f"- {_md(g['label'])}：画的是 {g['value']:g}" + (f"，可能是 {g['range'][0]:g}–{g['range'][1]:g}" if g["range"] else "，没写可能的范围") +
                    f"（第 {'、'.join(dict.fromkeys(steps))} 步）" for g, steps in guessed.values()], ""]
    beside = Counter(n for a in report["actions"].values() for n in a.get("not_compared", {}))
    if beside:
        lines += [f"旁边有 {len(beside)} 个标准件（{'、'.join(_md(x) for x in list(dict.fromkeys(report['inputs'][n]['label'] for n in beside))[:5])}{' 等' if len({report['inputs'][n]['label'] for n in beside}) > 5 else ''}），"
                  "说明里写的尺寸还没和模型核对，或对不上。下面的动作按画的模型判。", ""]
    shown = [i for i in report["items"] if passed or i["status"] != PASS]
    named = Counter(p["label"] for p in report["inputs"].values())
    shared = {n for n, p in report["inputs"].items() if named[p["label"]] > 1}
    everywhere = _everywhere(report["items"], shared)
    apart = {i["id"] for same in everywhere for i in same}
    group = None
    for base, run in groupby(shown, key=lambda i: _base(i["step"])):
        run = list(run)
        told = [i for i in run if i["id"] not in apart]
        if run[0]["plan_step"] != group:
            group = run[0]["plan_step"]
            if len(plan) > 1 and group in plan:
                lines += ([""] if lines[-1] else []) + [f"**第 {group} 步 {_md(plan[group]['name'])}：{_md(plan[group]['conclusion'])}**", ""]
        if not told:
            continue
        steps = list(dict.fromkeys(i["step"] for i in run))
        title = report["actions"][steps[0]]["title"]
        if len(steps) > 1:
            title = title.removesuffix(nth(1, len(steps)))
        lines += ([""] if lines[-1] else []) + [f"## 第 {f'{base} 步 ×{len(steps)}' if len(steps) > 1 else f'{steps[0]} 步'}：{_md(title)}", ""]
        for same in _alike(told, lambda i: i["id"].removeprefix(i["step"]), shared):
            lines += _item_lines(same[0], f"（{'、'.join(i['step'] for i in same)}）" if len(same) < len(steps) else "")
    lines.append("")
    if everywhere:
        lines += ["这几样哪一步都没查：", ""]
        for same in everywhere:
            times = [(b, len(list(g))) for b, g in groupby(same, key=lambda i: _base(i["step"]))]
            lines += _item_lines(same[0], f" ×{len(same)}（{'、'.join(b + (f' ×{n}' if n > 1 else '') for b, n in times)}）")
        lines.append("")
    if not passed and c[PASS]:
        lines += [f"通过的 {c[PASS]} 条没列在这里。", ""]
    if report.get("images"):
        lines += ["剖面图：", *[f"- {p}" for p in report["images"]], ""]
    if report["image_problems"]:
        lines += ["剖面图有问题（不影响上面的结论）：", *[f"- {_md(p)}" for p in report["image_problems"]], ""]
    if report["notes"]:
        lines += ["备注：", *[f"- {_md(n)}" for n in report["notes"]], ""]
    lines += [f"报告号 {report['report_id']}", ""]
    return "\n".join(lines)


def _motion_zh(report: dict, passed: bool) -> str:
    """The same for what came of a motion (`moved`)."""
    c, v = report["counts"], report["verdict"]
    lines = [f"# 动作检查：{_md(report['package']['name'])}，{_md(report['motion']['name'])}", "", _md(v["first_line"]), "",
             f"**{v['whole_zh']}**（通过 {c[PASS]}，不通过 {c[FAIL]}，未查 {c[UNCHECKED]}）。未查的不算通过。" + (f"还不能算通过：{'，'.join(map(_md, v['why_not_pass']))}。" if v["why_not_pass"] else ""), "",
             _md(report["headline"]) + "。", ""]
    for i in report["items"]:
        lines += _item_lines(i) if passed or i["status"] != PASS else []
    if not passed and c[PASS]:
        lines += ["", f"通过的 {c[PASS]} 条没列在这里。"]
    if ways := report["motion"].get("ways"):
        lines += ["", "每个关节单独转：", ""]
        lines += [f"- 从「{_md(w['pose'])}」转{_md(w['label'])}，{w['from']:g} → {w['to']:g} 度：" + (STATUS_ZH[w["status"]] if w["clear_to"] is None else f"{STATUS_ZH[w['status']]}，到 {w['clear_to']:g} 度为止不碰") for w in ways]
    return "\n".join([*lines, "", f"报告号 {report['report_id']}" if report["report_id"] else "没查完，没有报告号", ""])


def _base(step: str) -> str:
    return step.partition("#")[0]


def _item_lines(it: dict, more: str = "") -> list[str]:
    mark = {"pass": "✅", "fail": "❌", "unchecked": "⬜"}[it["status"]]
    return [f"- {mark} {it['category_zh'] or it['status_zh']}｜{_md(it['title'])}{more}：{_md(it['summary'])}",
            *[f"  - {_way(s)}：{_md(s['text'])}" for s in it["suggestions"]], *[f"  - 还不知道：{_md(u)}" for u in it["unknowns"]],
            *[f"  - 在 assembly.json 里填：{'、'.join(f'`{f}`' for f in fields)}{'：' + str(way) if (way := it['details'].get('clear_dir')) else ''}" for fields in [it["details"].get("fields")] if fields]]


def _alike(items: list[dict], check, shared: set[str]) -> list[list[dict]]:
    """Items of the same check that read the same, numbers rounded to 0.01, put together; checks in the order they came.
    `shared`: parts whose label another part has too, so that the words do not tell which one is meant."""
    out: dict = {}
    for i in items:
        text = re.sub(r"\d+\.\d+", lambda m: f"{float(m[0]):.2f}", "\n".join(_item_lines(i)))
        own = i["step"].partition("#")[2]
        if own:         # a hole named by its id: each has its own
            text = re.sub(rf"#{own}(?!\d)", "#", text)
        out.setdefault(check(i), {}).setdefault((text, _meant(i, shared)), []).append(i)
    return [same for texts in out.values() for same in texts.values()]


def _meant(item: dict, shared: set[str]) -> frozenset[str]:
    """Which of the parts with the same label an item is about. The third screw's own nut counts as the first one's does."""
    own, found = "#" + item["step"].partition("#")[2], set()

    def look(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k != "installed_later":      # there is one less of those for every next one
                    look(v)
        elif isinstance(x, list):
            for v in x:
                look(v)
        elif isinstance(x, str) and x in shared:
            found.add(x.removesuffix(own) if len(own) > 1 else x)
    look([item["where"], item["details"]])
    return frozenset(found) | frozenset(h.removesuffix(own) if len(own) > 1 else h for h in (item["where"] or {}).get("holes", []))


def _everywhere(items: list[dict], shared: set[str]) -> list[list[dict]]:
    """What is never checked so far and reads the same for more than one action: said once, at the end."""
    return [same for same in _alike([i for i in items if i["status"] == UNCHECKED and i["check"] in NOT_YET], lambda i: i["check"], shared)
            if len({_base(i["step"]) for i in same}) > 1]


def _md(text) -> str:
    """Text from a package where a "*" or a "[" of its own would change what the page looks like, or a "#" at the start of a line."""
    text = re.sub(r"[\\*`<\[]|(?<!\w)_+|_+(?!\w)", lambda m: "".join("\\" + c for c in m[0]), one_line(text))
    return re.sub(r"^([#>+~-]|\d+(?=[.)](\s|$)))", lambda m: m[1] + "\\" if m[1].isdigit() else "\\" + m[1], text)


def _way(s: dict) -> str:
    return ("不用重打" if s["kind"] == "no_reprint" else "改模型") + ("（算过）" if s["verified"] else "（建议，未验证）")
