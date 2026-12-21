"""check_assembly: run every check for the selected steps and write the report."""
from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path

from . import __version__
from .checks import check_insert, check_place
from .core import FAIL, PASS, STATUS_ZH, UNCHECKED, Item
from .locating import Session, check_hold
from .package import Package, load


def select_steps(pkg: Package, step: str | None):
    """`step` None = every step; "14" = 14, 14a, 14b ...; "14c" = exactly that step."""
    steps = [s for s in pkg.steps if s.action != "state"]
    if step is None:
        return steps
    # "14" also selects 14a, 14b ...; "1" must not select 14a
    pref = [s for s in steps if s.id == step or
            (step[-1:].isdigit() and re.fullmatch(re.escape(step) + "[A-Za-z]+", s.id))]
    if not pref:
        known = ", ".join(s.id for s in steps)
        raise ValueError(f"没有第 {step} 步（有：{known}）")
    return pref


def run_checks(pkg: Package, step: str | None = None) -> list[Item]:
    sess = Session(pkg)
    items: list[Item] = []
    for s in select_steps(pkg, step):
        if s.action == "place":
            items += check_place(sess, s)
        elif s.action == "hold":
            items += check_hold(sess, s)
        elif s.action == "insert":
            items += check_insert(sess, s)
    return items


def overall(items: list[Item]) -> str:
    st = {i.status for i in items}
    if FAIL in st:
        return FAIL
    if UNCHECKED in st or not items:
        return UNCHECKED
    return PASS


def build_report(pkg: Package, items: list[Item], step: str | None) -> dict:
    counts = {k: sum(1 for i in items if i.status == k) for k in (PASS, FAIL, UNCHECKED)}
    return {
        "schema": "pac.report/1",
        "engine": f"print-assembly-check {__version__}",
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "package": {"name": pkg.name, "folder": pkg.root.resolve().name, "source": pkg.data.get("source")},
        "step_filter": step,
        "inputs": {n: {"file": p.file, "sha256_expected": p.sha256, "usable": p.usable, "problem": p.problem}
                   for n, p in pkg.parts.items()},
        "overall": overall(items),
        "overall_zh": STATUS_ZH[overall(items)],
        "counts": counts,
        "items": [i.as_dict() for i in items],
        "notes": pkg.notes,
    }


def summary_zh(report: dict, pkg: Package) -> str:
    c = report["counts"]
    steps = {s.id: s.title for s in pkg.steps}
    lines = [f"# 装配检查：{report['package']['name']}",
             "",
             f"结果：**{report['overall_zh']}**（通过 {c[PASS]}，不通过 {c[FAIL]}，未查 {c[UNCHECKED]}）。"
             "未查的不算通过。",
             *([f"只查了第 {report['step_filter']} 步，其余步骤没查。"] if report["step_filter"] else []),
             ""]
    bad_inputs = [f"- {n}：{v['problem']}" for n, v in report["inputs"].items() if v["problem"]]
    if bad_inputs:
        lines += ["输入有问题（受影响的项标了未查）：", *bad_inputs, ""]
    cur = None
    for it in report["items"]:
        if it["step"] != cur:
            cur = it["step"]
            lines += [f"## 第 {cur} 步：{steps.get(cur, '')}", ""]
        mark = {"pass": "✅", "fail": "❌", "unchecked": "⬜"}[it["status"]]
        lines.append(f"- {mark} {it['status_zh']}｜{it['title']}：{it['summary']}")
    lines.append("")
    if report.get("images"):
        lines += ["剖面图：", *[f"- {Path(p).name}" for p in report["images"]], ""]
    if report["image_problems"]:
        lines += ["剖面图有问题（不影响上面的结论）：", *[f"- {p}" for p in report["image_problems"]], ""]
    if report["notes"]:
        lines += ["备注：", *[f"- {n}" for n in report["notes"]], ""]
    return "\n".join(lines)


def check_assembly(package_dir: str | Path, step: str | None = None, out_dir: str | Path | None = None,
                   images: bool = True) -> dict:
    """Check an assembly package. Writes report.json, summary.md and section images to out_dir
    (default: <package>/report) and returns the report with `summary_zh` and file paths added."""
    pkg = load(package_dir)
    items = run_checks(pkg, step)
    report = build_report(pkg, items, step)
    out = Path(out_dir) if out_dir else Path(package_dir) / "report"
    out.mkdir(parents=True, exist_ok=True)
    drawn, report["image_problems"] = [], []
    if images:
        try:
            from .sections import render_sections
            drawn, report["image_problems"] = render_sections(pkg, step, out)
        except Exception as exc:  # noqa: BLE001 - a failed drawing must not lose the check results
            report["image_problems"] = [f"剖面图没画出来：{exc}"]
    report["images"] = [p.name for p in drawn]          # the files may be passed on: no local paths in them
    text = summary_zh(report, pkg)
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "summary.md").write_text(text, encoding="utf-8")
    report["summary_zh"] = text
    report["images"] = [str(p) for p in drawn]
    report["files"] = {"report": str(out / "report.json"), "summary": str(out / "summary.md")}
    return report
