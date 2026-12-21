"""check_assembly: run every check for the selected steps and write the report."""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path

from .checks import check_insert, check_place
from .core import CATEGORY_ZH, FAIL, PASS, UNCHECKED, Item
from .locating import Session, check_hold
from .package import Package, PackageError, belongs, load
from .report import build_report, run_info
from .text import one_line, reason

TITLE = "# 装配检查："
MADE_BY = "print-assembly-check"       # in every picture, to know our own again


class OutputError(ValueError):
    """The report cannot be written where it was asked for."""


def select_steps(pkg: Package, step: str | None):
    """`step` None = every step; "14" = 14, 14a, 14b ...; "14c" = exactly that step."""
    steps = [s for s in pkg.steps if s.action != "state"]
    if step is None:
        return steps
    # "14" also selects 14a, 14b ...; "1" must not select 14a
    pref = [s for s in steps if belongs(s.id, step)]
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


def summary_zh(report: dict, pkg: Package) -> str:
    c, kinds = report["counts"], [f"{CATEGORY_ZH[k]} {n}" for k, n in report["counts_by_category"].items() if n]
    plan = {s["id"]: s for s in report["plan"]["steps"] if s["checked"]}
    steps = {s.id: s.title for s in pkg.steps}
    lines = [TITLE + f"{_md(report['package']['name'])}",
             "",
             report["verdict"]["first_line"],
             "",
             f"整套：**{report['verdict']['whole_zh']}**。查过的：**{report['overall_zh']}**（通过 {c[PASS]}，不通过 {c[FAIL]}"
             f"{'（' + '、'.join(kinds) + '）' if kinds else ''}，未查 {c[UNCHECKED]}）。未查的不算通过。",
             "",
             _md(report["headline"]) + "。",
             *([f"只查了第 {report['step_filter']} 步，其余步骤没查。"] if report["step_filter"] else []),
             ""]
    bad_inputs = [f"- {_md(n)}：{_md(v['problem'])}" for n, v in report["inputs"].items() if v["problem"]]
    if bad_inputs:
        lines += ["输入有问题（受影响的项标了未查）：", *bad_inputs, ""]
    cur = group = None
    for it in report["items"]:
        if it["step"] != cur:
            cur = it["step"]
            if it["plan_step"] != group:
                group = it["plan_step"]
                if len(plan) > 1 and group in plan:
                    lines += ([""] if lines[-1] else []) + [f"**第 {group} 步 {_md(plan[group]['name'])}：{_md(plan[group]['conclusion'])}**", ""]
            lines += ([""] if lines[-1] else []) + [f"## 第 {cur} 步：{_md(steps.get(cur, ''))}", ""]
        mark = {"pass": "✅", "fail": "❌", "unchecked": "⬜"}[it["status"]]
        lines.append(f"- {mark} {it['category_zh'] or it['status_zh']}｜{_md(it['title'])}：{_md(it['summary'])}")
        lines += [f"  - {_way(s)}：{_md(s['text'])}" for s in it["suggestions"]]
        lines += [f"  - 还不知道：{_md(u)}" for u in it["unknowns"]]
    lines.append("")
    if report.get("images"):
        lines += ["剖面图：", *[f"- {Path(p).name}" for p in report["images"]], ""]
    if report["image_problems"]:
        lines += ["剖面图有问题（不影响上面的结论）：", *[f"- {_md(p)}" for p in report["image_problems"]], ""]
    if report["notes"]:
        lines += ["备注：", *[f"- {_md(n)}" for n in report["notes"]], ""]
    lines += [f"报告号 {report['report_id']}", ""]
    return "\n".join(lines)


def _md(text) -> str:
    """Text from a package where a "*" or a "[" of its own would change what the page looks like."""
    return re.sub(r"([\\*`<\[])", r"\\\1", one_line(text))


def _way(s: dict) -> str:
    return ("不用重打" if s["kind"] == "no_reprint" else "改模型") + ("（算过）" if s["verified"] else "（建议，未验证）")


def _folder(path: str | Path) -> Path:
    try:
        return Path(path).expanduser()
    except RuntimeError as exc:
        raise PackageError(f"找不到文件夹 {path}：没有这个用户") from exc


def _prepare(out: Path) -> None:
    """Make sure the report can be written, before any time goes into the checks, and take away the last
    report with its pictures: if this run fails, or draws none, they must not pass for its result.
    A file that this tool did not write is never removed or written over."""
    try:
        out.mkdir(parents=True, exist_ok=True)
        old, text = out / "report.json", out / "summary.md"
        if old.exists() and not _is_report(old) or text.exists() and not text.read_bytes().startswith(TITLE.encode()):
            raise OutputError(f"输出文件夹 {out} 里已经有别的 report.json 或 summary.md，不覆盖；换一个文件夹")
        for p in out.glob("section_*.png"):
            with p.open("rb") as f:
                ours = MADE_BY.encode() in f.read(4096)
            if ours:
                p.unlink()
        text.unlink(missing_ok=True)
        old.unlink(missing_ok=True)
        with tempfile.TemporaryFile(dir=out):
            pass
    except OSError as exc:
        raise OutputError(f"报告写不到输出文件夹 {out}：{exc.strerror or exc}") from exc


def _is_report(path: Path) -> bool:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("schema", "").startswith("pac.report/")
    except (ValueError, AttributeError, TypeError, RecursionError):
        return False


def _write(path: Path, data: bytes) -> None:
    """All of it or nothing: half a report would not be recognised as ours the next time."""
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".pac-") as d:      # a name nobody else has
        part = Path(d) / path.name
        part.write_bytes(data)
        part.replace(path)


def check_assembly(package_dir: str | Path, step: str | None = None, out_dir: str | Path | None = None,
                   images: bool = True, *, via: str = "python", client: str | None = None, by: str | None = None) -> dict:
    """Check an assembly package. Writes report.json, summary.md and section images to out_dir
    (default: <package>/report) and returns the report with `summary_zh` and file paths added.
    `via`, `client` and `by` only say who asked; the result does not depend on them."""
    package_dir = _folder(package_dir)
    out = _folder(out_dir) if out_dir else package_dir / "report"
    if out_dir:
        _prepare(out)
    try:
        there = (package_dir / "assembly.json").is_file()
    except OSError as exc:
        raise PackageError(f"读不了装配包 {package_dir}：{exc.strerror or exc}") from exc
    if there and not out_dir:   # no report folder next to a package that is not there
        _prepare(out)
    pkg = load(package_dir)
    items = run_checks(pkg, step)
    report = build_report(pkg, items, step, run_info(via, client, by))
    drawn = []
    if images:
        try:
            from .sections import render_sections
            drawn, report["image_problems"] = render_sections(pkg, step, out)
        except Exception as exc:  # noqa: BLE001 - a failed drawing must not lose the check results
            report["image_problems"] = [f"剖面图没画出来：{reason(exc, out, package_dir)}"]
    report["images"] = [p.name for p in drawn]          # the files may be passed on: no local paths in them
    for i in report["items"]:       # the picture is of the pin and its holes
        i["images"] = [n for n in report["images"] if n == f"section_{i['step']}.png"]
    report["image_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in drawn}
    text = summary_zh(report, pkg)
    # both encoded before either is written
    files = {"summary.md": text.encode("utf-8"),
             "report.json": (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")}
    try:
        for name, data in files.items():
            _write(out / name, data)
    except OSError as exc:
        raise OutputError(f"报告写不到输出文件夹 {out}：{exc.strerror or exc}") from exc
    report["summary_zh"] = text
    report["images"] = [str(p) for p in drawn]
    report["files"] = {"report": str(out / "report.json"), "summary": str(out / "summary.md")}
    return report
