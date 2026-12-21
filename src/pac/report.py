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
from pathlib import Path

from . import __version__
from .core import CATEGORY_ZH, DECIDES_ASSEMBLY, FAIL, HARD, LOW, PASS, STATUS_ZH, STUCK, UNCHECKED, CANNOT, Item
from .package import Package, Step
from .text import one_line

SCHEMA = "pac.report/2"
RULES = 1               # goes up with every change that gives the same input another status, category or number
NOT_THE_RESULT = ("report_id", "run", "images", "image_problems", "image_sha256", "meshes")


class ReportError(ValueError):
    """This is not a report, or not the one it says it is."""


def canonical(data) -> bytes:
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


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
        report = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_twins)
    except (OSError, ValueError, RecursionError) as exc:
        raise ReportError(f"读不了报告 {path.name}：{getattr(exc, 'strerror', None) or exc}") from exc
    if not isinstance(report, dict) or report.get("schema") != SCHEMA:
        raise ReportError(f"{path.name} 不是 {SCHEMA} 的报告；旧报告要重新查一遍")
    try:
        same = report_id(report) == report.get("report_id")
    except (AttributeError, KeyError, ValueError, RecursionError):      # no package, half a character ("\ud800")
        same = False
    if not same:
        raise ReportError(f"{path.name} 的内容和报告号对不上：报告被改过")
    return report


def _no_twins(pairs: list) -> dict:
    """A key written twice shows a reader one value and a program the other."""
    if len(dict(pairs)) != len(pairs):
        raise ValueError("同一个键写了两遍")
    return dict(pairs)


def _tidy(x):
    """Numbers as they go into the report: the last digits differ from one machine to the next."""
    if isinstance(x, float) and math.isfinite(x):
        return round(x, 6) + 0.0        # + 0.0: no -0.0
    if isinstance(x, dict):
        return {k: _tidy(v) for k, v in x.items()}
    return [_tidy(v) for v in x] if isinstance(x, (list, tuple)) else x


def overall(items: list[Item]) -> str:
    st = {i.status for i in items}
    if FAIL in st:
        return FAIL
    if UNCHECKED in st or not items:
        return UNCHECKED
    return PASS


def plan_step(step_id: str) -> str:
    """The step of the plan an action belongs to: 14a, 14b and 14c are all step 14."""
    m = re.fullmatch(r"(.*[0-9])[A-Za-z]+", step_id)
    return m.group(1) if m else step_id


def conclusion(items: list[Item], only: list[str] = ()) -> str:
    """One step in one sentence. `only`: the actions that were checked, when that was not all of them."""
    seen = [i for i in items if i.status != UNCHECKED]
    note = f"（只查了动作 {'、'.join(only)}）" if only else ""
    if not seen:
        return "未查" + note
    left = len(items) - len(seen)
    bad = {i.category for i in seen if i.status == FAIL}
    if CANNOT in bad:
        rest = [zh for c, zh in CATEGORY_ZH.items() if c in bad and c != CANNOT]
        text = "装不上" + (f"；另外{'、'.join(rest)}" if rest else "")
    elif bad:
        decide = [i.status for i in items if i.check in DECIDES_ASSEMBLY]       # none at all for a step that only holds a part
        sure = not only and decide and set(decide) == {PASS}
        text = ("能装上" if sure else "查过的没发现装不上") + "，但" + "，".join(
            zh for c, zh in ((HARD, "难装"), (STUCK, "装上拆不出"), (LOW, "余量小")) if c in bad)
    else:
        text = "已查的都通过" if left or only else "通过"
    return text + (f"；还有 {left} 项未查" if left else "") + note


def _partly(pkg: Package, step: str, items: list[Item]) -> list[str]:
    """The actions of a step that were checked, when that was not all of them."""
    done = list(dict.fromkeys(i.step for i in items if plan_step(i.step) == step))
    there = [s.id for s in pkg.steps if s.action != "state" and plan_step(s.id) == step]
    return done if len(done) < len(there) else []


def conclusions(pkg: Package, items: list[Item]) -> dict[str, str]:
    """{step of the plan: its conclusion}, for the steps that have items."""
    out = {}
    for n in dict.fromkeys(plan_step(i.step) for i in items):
        out[n] = conclusion([i for i in items if plan_step(i.step) == n], _partly(pkg, n, items))
    return out


def headline(pkg: Package, items: list[Item]) -> str:
    """The whole report in one sentence: every step with a problem, the worst five when there are more."""
    left = [i for i in items if i.status == UNCHECKED]
    bad: dict[str, list[int]] = {}         # {step: how many failures of each category, worst category first}
    for i in items:
        if i.status == FAIL:
            bad.setdefault(plan_step(i.step), [0] * len(CATEGORY_ZH))[list(CATEGORY_ZH).index(i.category)] += 1
    part = [a for n in dict.fromkeys(plan_step(i.step) for i in items) for a in _partly(pkg, n, items)]
    if not bad:
        if len(left) == len(items):
            return f"什么都没查成，{len(left)} 项未查"
        return "已查的都通过" + (f"，还有 {len(left)} 项未查" if left else "") + (f"（只查了动作 {'、'.join(part)}）" if part else "")
    says = conclusions(pkg, items)
    worst = sorted(bad, key=lambda n: bad[n], reverse=True)[:5]
    text = "；".join(f"第 {n} 步：{says[n]}" for n in says if n in worst)
    if len(bad) > 5:
        text += f"；另有 {len(bad) - 5} 步有不通过"
    other = sum(1 for i in left if plan_step(i.step) not in bad)
    return text + (f"；其他步骤还有 {other} 项未查" if other else "")


def run_info(via: str = "python", client: str | None = None, by: str | None = None) -> dict:
    """When and through what it was run. `client` and `by` are what the caller says, nothing is looked up."""
    def said(text):
        return one_line(text)[:200] or None if text else None
    return {"checked_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"), "via": via,
            "client": said(client), "by": said(by)}


def _references(pkg: Package, step: Step, item: Item) -> list[str]:
    """What an item depends on, as references into the description: `parts.<name>`, `standard_parts.<spec>`,
    `tools.<name>`, `steps.<id>`, `holes.<id>`, `limits`, and `before.<id>`: which parts are in place
    when that step starts and whether each is fixed, tied to a fixed one by a pin, or
    neither, as the order of the steps makes it. Rather one too many than one too few: a problem that
    goes away while something here changed is not taken for solved."""
    out, specs = [], []
    for d in item.depends_on:
        table, _, rest = d.partition(".")
        if d in pkg.parts:
            out.append(f"parts.{d}")
        elif table == "standard_parts":
            specs.append(next((s for s in pkg.standard if rest.startswith(f"{s}.")), None))
        elif table == "tools" and rest in pkg.tools:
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
    out += [f"standard_parts.{s}" for s in specs if s in pkg.standard]
    return [r for r in dict.fromkeys(out) if r != "tools.None"]


def _subject(step: Step) -> dict:
    holes = step.raw["through"] if step.action == "insert" else step.raw["for_holes"] if step.action == "hold" else []
    return {"part": step.part, "holes": list(holes)}


def _entry(pkg: Package, item: Item) -> dict:
    step = next(s for s in pkg.steps if s.id == item.step)
    ev = item.evidence
    return {"id": item.id, "check": item.check, "step": item.step, "title": item.title, "status": item.status,
            "status_zh": STATUS_ZH[item.status], "category": item.category, "category_zh": CATEGORY_ZH.get(item.category),
            "summary": item.summary, "reason": item.reason,
            "suggestions": item.suggestions, "unknowns": item.unknowns, "subject": _subject(step),
            "where": {"parts": ev.parts, "holes": ev.holes} if item.status == FAIL else None,
            "measurements": ev.measurements, "limits": ev.limits, "margin": item.margin, "anchors": ev.anchors, "images": [],
            "depends_on": _references(pkg, step, item), "details": item.details}


def build_report(pkg: Package, items: list[Item], step: str | None, run: dict | None = None) -> dict:
    """The whole report but for the pictures; `report_id` does not depend on those."""
    files = {p.file: p.sha256_found for p in pkg.parts.values()}
    report = {
        "schema": SCHEMA,
        "versions": {"engine": __version__, "rules": RULES, "assembly_schema": pkg.data["schema"]},
        "fingerprints": {"assembly": pkg.sha256,
                         "package": hashlib.sha256(canonical({"assembly": pkg.sha256, "files": files})).hexdigest()},
        "run": run or run_info(),
        "package": {"name": pkg.name, "folder": pkg.root.resolve().name, "frame": pkg.data.get("frame"),
                    "source": pkg.data.get("source")},
        "step_filter": step,
        "inputs": {n: {"file": p.file, "label": p.label, "kind": p.kind, "sha256_expected": p.sha256,
                       "sha256": p.sha256_found, "usable": p.usable, "problem": p.problem} for n, p in pkg.parts.items()},
        "headline": headline(pkg, items),
        "overall": overall(items),
        "overall_zh": STATUS_ZH[overall(items)],
        "counts": {k: sum(1 for i in items if i.status == k) for k in (PASS, FAIL, UNCHECKED)},
        "counts_by_category": {c: sum(1 for i in items if i.category == c) for c in CATEGORY_ZH},
        "items": _tidy([_entry(pkg, i) for i in items]),
        "notes": pkg.notes,
        "images": [], "image_problems": [], "image_sha256": {},
    }
    return {"schema": SCHEMA, "report_id": report_id(report), **report}
