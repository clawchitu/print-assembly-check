"""check_assembly: run every check for the selected steps and write the report."""
from __future__ import annotations

import hashlib
import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from .checks import check_insert
from . import gears, not_drawn, stackups, together
from .held import check_held
from .core import STATUS_ZH, Item, unchecked
from .evidence import Evidence
from .names import spoken
from .odds import set_aside
from .locating import Session, check_hold
from .package import Package, PackageError, belongs, load
from .plug import check_connect
from .route import check_put
from .report import TITLE, build_report, run_info, summary_zh
from .store import NotLogged, as_json, keep, write
from .text import reason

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


def run_checks(pkg: Package, step: str | None = None, unsaid: frozenset[str] = frozenset(), tell=lambda action: None) -> list[Item]:
    """`tell` hears which action is next."""
    return check_parts(pkg, step, unsaid, tell) + said_beside(pkg, step)


def said_beside(pkg: Package, step: str | None) -> list[Item]:
    """What only depends on the description: quick, and so never kept."""
    last = next((s for s in reversed(pkg.steps) if s.action != "state"), None)
    rest = not_drawn.check(pkg, last) if last and last in select_steps(pkg, step) else None
    return [rest] if rest else []


def check_parts(pkg: Package, step: str | None = None, unsaid: frozenset[str] = frozenset(), tell=lambda action: None) -> list[Item]:
    """All that is found on the models: nothing here depends on what is said of things that are in none of them, nor on whether anybody has agreed."""
    sess = Session(pkg)
    items: list[Item] = []
    steps = select_steps(pkg, step)
    tables = [(mod.at_action(pkg, row).id, fn, row) for mod, fn, rows in ((gears, gears.check_gear, pkg.gears), (stackups, stackups.check_stackup, pkg.stackups)) for row in rows]
    for s in steps:
        tell(s)
        if s.id in pkg.later:
            items.append(unchecked(f"{s.id}.not_yet", s.id, "这一步的写法", f"用到了本版还不会查的写法：{'、'.join(pkg.later[s.id])}", []))
        elif s.action in ("place", "join"):
            items += check_put(sess, s)
        elif s.action == "hold":
            items += spoken(pkg, s, check_hold(sess, s))
        elif s.action == "insert":
            items += spoken(pkg, s, check_insert(sess, s))
        elif s.action == "connect":
            items += check_connect(sess, s)
        for at, fn, row in tables:
            items += fn(sess, row, s) if at == s.id else []
        items += together.check(sess, s) if together.at_action(pkg) is s else []
        sess.done(s)
    items = set_aside(pkg, items, unsaid)
    held = check_held(pkg, items, [s for s in steps if s.id not in pkg.later])       # needs all of them: a part is held by what comes later
    out: list[Item] = []
    for n, i in enumerate(items):
        out.append(i)
        if i.step in held and (n + 1 == len(items) or items[n + 1].step != i.step):
            out.append(held.pop(i.step))
    return out + list(held.values())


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


def _recall(known: Path, of: dict) -> list[Item] | None:
    """What was found on the models before; None when it is not there, not as it was written, or not of these."""
    try:
        kept = json.loads(known.read_text(encoding="utf-8"))
        items = [Item(**{**i, "evidence": Evidence(**i["evidence"])}) for i in kept["items"]] if kept["of"] == of else []
        return items if items and all(i.status in STATUS_ZH for i in items) else None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None


def _is_report(path: Path) -> bool:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("schema", "").startswith("pac.report/")
    except (ValueError, AttributeError, TypeError, RecursionError):
        return False


def check_assembly(package_dir: str | Path, step: str | None = None, out_dir: str | Path | None = None,
                   images: bool = True, *, store: bool = True, via: str = "python", client: str | None = None, by: str | None = None, tell=lambda pkg, action: None, known: Path | None = None) -> dict:
    """Check an assembly package. Writes report.json, summary.md and section images to out_dir
    (default: <package>/report) and returns the report with `summary_zh` and file paths added.
    `store`: also keep it under its id on this computer ($PAC_HOME, default ~/.pac).
    `via`, `client` and `by` only say who asked, `tell` hears how far it is; the result does not depend on them.
    `known`: a file for what was found on the models, so that it need not be done again when only what is said beside it has changed."""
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
    of = {"step": step, "parts": {n: p.sha256_found for n, p in pkg.parts.items()}}
    if not all(p.usable for p in pkg.parts.values()):
        known = None            # what could not be read may be there the next time, and what was found before was found on something else
    found = _recall(known, of) if known else None
    if found is None:
        found = check_parts(pkg, step, tell=lambda s: tell(pkg, s))
        if known:
            try:
                write(known, json.dumps({"of": of, "items": [asdict(i) for i in found]}, ensure_ascii=False).encode("utf-8"))
            except OSError:
                pass            # only takes longer the next time
    items = found + said_beside(pkg, step)
    report = build_report(pkg, items, step, run_info(via, client, by))
    drawn = []
    if images:
        try:
            from .sections import render_sections
            drawn, report["image_problems"] = render_sections(pkg, step, out)
        except Exception as exc:  # noqa: BLE001 - a failed drawing must not lose the check results
            report["image_problems"] = [f"剖面图没画出来：{reason(exc, out, package_dir)}"]
    report["images"] = [p.name for p in drawn]          # the files may be passed on: no local paths in them
    pictures = {s.id: s.picture for s in pkg.steps}
    for i in report["items"]:       # the picture is of the pin and its holes
        i["images"] = [n for n in report["images"] if n == pictures[i["step"]]]
    report["image_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in drawn}
    text = summary_zh(report)
    # both encoded before either is written
    files = {"summary.md": text.encode("utf-8"),
             "report.json": as_json(report)}
    try:
        for name, data in files.items():
            write(out / name, data)
    except OSError as exc:
        raise OutputError(f"报告写不到输出文件夹 {out}：{exc.strerror or exc}") from exc
    problem = None
    if store:
        try:
            keep(report, out)
        except NotLogged as exc:
            problem = f"报告存好了，但这次检查没记进 log.jsonl：{reason(exc, out, package_dir)}"
        except OSError as exc:      # the result is there all the same
            problem = f"报告没存进本机的存放区，以后不能按报告号取：{reason(exc, out, package_dir)}"
    report["store_problem"] = problem
    report["summary_zh"] = text
    report["images"] = [str(p) for p in drawn]
    report["files"] = {"report": str(out / "report.json"), "summary": str(out / "summary.md")}
    return report
