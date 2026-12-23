"""Where reports are kept on this computer, so that one can be asked for again by its id.

    $PAC_HOME (default ~/.pac)
      reports/<report_id>/   report.json, summary.md and the pictures, as in the output folder
      log.jsonl              one line for every check: when, through what, which package

Nothing in there says where the package was. A report is read through `read_report`, so one that was changed
is refused here too, and its summary is written anew from it rather than taken from the file.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from .report import ReportError, read_report, summary_zh

ID = re.compile(r"r-[0-9a-f]{16}")
START = re.compile(r"(?:r-)?([0-9a-f]{8,16})")
MANY = 40               # items; a longer report is told to an AI without those that passed
PICTURE = re.compile(r"section_[A-Za-z0-9._-]+\.png")


class NotLogged(OSError):
    """The report was kept, but not the line that says when it was checked."""


def home() -> Path:
    try:
        return Path(os.environ.get("PAC_HOME") or Path.home() / ".pac").expanduser()
    except RuntimeError as exc:         # ~somebody who has no account here
        raise OSError(f"PAC_HOME 用不了：{exc}") from exc


def as_json(report: dict) -> bytes:
    return (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def write(path: Path, data: bytes) -> None:
    """All of it or nothing: half a report would not be recognised as ours the next time."""
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".pac-") as d:      # a name nobody else has
        part = Path(d) / path.name
        part.write_bytes(data)
        part.replace(path)


def pictures(report: dict, folder: Path) -> list[Path]:
    """The pictures of a report that are there and are the ones it was written with."""
    sums = report.get("image_sha256")
    out = []
    for name in report.get("images") or [] if isinstance(sums, dict) else []:
        if isinstance(name, str) and PICTURE.fullmatch(name):
            try:
                if hashlib.sha256((folder / name).read_bytes()).hexdigest() == sums.get(name):
                    out.append(folder / name)
            except OSError:
                pass
    return out


def _read(folder: Path) -> dict:
    """A report that fits its id. The names of its pictures do not count for that: only those that are there are left."""
    report = read_report(folder)
    try:
        brief(report)
    except (AttributeError, KeyError, TypeError) as exc:
        raise ReportError("report.json 的内容不全或坏了；重新查一遍") from exc
    names = [p.name for p in pictures(report, folder)]
    gone = [n for n in report["images"] if PICTURE.fullmatch(n) and n not in names]
    if gone:
        report["image_problems"] = [*report["image_problems"], f"有 {len(gone)} 张图不在了，或者不是查的时候那张：{'、'.join(gone[:5])}"]
    report["images"] = names
    for i in report["items"]:
        i["images"] = [n for n in i.get("images") or [] if n in names]
    return report


def keep(report: dict, folder: Path = Path(), log: bool = True) -> Path:
    """Put the report written to `folder` into the store. One with the same id says the same: it only takes
    its place when that one cannot be read, is not the one its folder says or has fewer pictures. A report without
    pictures needs no folder."""
    at = home() / "reports" / report["report_id"]
    at.mkdir(parents=True, exist_ok=True)
    try:
        old = _read(at)
        there = len(old["images"]) if old["report_id"] == at.name else -1
    except ReportError:
        there = -1
    mine = pictures(report, folder)
    if len(mine) > there:
        for p in mine:
            write(at / p.name, p.read_bytes())
        write(at / "summary.md", summary_zh(report).encode("utf-8"))
        write(at / "report.json", as_json(report))      # not the file: another check may have written there since
    if log:
        run, pack = report["run"], report["package"]
        line = {"report_id": report["report_id"], "checked_at": run.get("checked_at"), "via": run.get("via"), "package": pack["name"],
                "version": (pack["version"] or {}).get("name"), "step": report["step_filter"], "overall": report["overall"],
                "fingerprint": report["fingerprints"]["package"]} | ({"motion": report["motion"]["name"], "key": report["motion"]["key"]} if "motion" in report else {})
        try:
            with (home() / "log.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError as exc:
            raise NotLogged(*exc.args) from exc
    return at


def listed() -> list[dict]:
    """Every report in the store, the one checked last first: its last line in the log, or only its id."""
    at, last = home(), {}
    try:
        lines = (at / "log.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for n, text in enumerate(lines):
        try:
            line = json.loads(text)
            last[line["report_id"]] = (n, line)
        except (ValueError, KeyError, TypeError, RecursionError):
            pass
    try:
        ids = [p.name for p in (at / "reports").iterdir() if ID.fullmatch(p.name) and (p / "report.json").is_file()]
    except OSError:
        ids = []
    return [last.get(i, (0, {"report_id": i}))[1] for i in sorted(ids, key=lambda i: last.get(i, (-1,))[0], reverse=True)]


def _said(rows: list[dict]) -> str:
    return "；".join("，".join(str(r[k]) for k in ("report_id", "package", "version", "checked_at") if r.get(k)) for r in rows)


def find(ref: str) -> tuple[dict, Path]:
    """The report `ref` stands for and the folder it is in: a whole id, the first 8 or more digits of one,
    or a report.json or the folder it is in, which is then kept in the store too."""
    ref = str(ref).strip()
    start = START.fullmatch(ref.lower())
    if start:
        rows = [r for r in listed() if r["report_id"].startswith(f"r-{start[1]}")]
        if len(rows) == 1:
            at = home() / "reports" / rows[0]["report_id"]
            report = _read(at)
            if report["report_id"] != rows[0]["report_id"]:
                raise ReportError(f"存放的 {rows[0]['report_id']} 里是另一份报告，重新查一遍")
            return report, at
        if rows:
            raise ReportError(f"{ref} 对上了 {len(rows)} 份报告，写长一点：{_said(rows[:5])}")
    try:
        folder = Path(ref).expanduser()
        folder = folder.parent if folder.name == "report.json" else folder
        there = bool(ref) and (folder / "report.json").is_file()
    except (OSError, RuntimeError, ValueError):
        there = False
    if there:
        report = _read(folder)
        try:
            keep(report, folder, log=False)
        except OSError:
            pass                # it can be read where it is
        return report, folder
    rows = listed()[:5]
    raise ReportError(f"找不到报告 {ref}。" + (f"最近的几份：{_said(rows)}" if rows else "这台机器上还没有存过报告"))


def last_checked(report: dict) -> str | None:
    """When this result was last found again; the report itself keeps the time of the first check."""
    return next((r.get("checked_at") for r in listed() if r["report_id"] == report["report_id"]), None) or report["run"].get("checked_at")


def prune(days: float) -> tuple[list[str], list[str]]:
    """Delete the reports that were last checked more than `days` ago: (their ids, those that could not be deleted).
    The log stays."""
    before = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=days)
    gone, stuck = [], []
    for r in listed():
        at = home() / "reports" / r["report_id"]
        try:
            try:
                when = _dt.datetime.fromisoformat(r["checked_at"])
                when = when if when.tzinfo else when.replace(tzinfo=_dt.timezone.utc)
            except (KeyError, TypeError, ValueError):
                when = _dt.datetime.fromtimestamp((at / "report.json").stat().st_mtime, _dt.timezone.utc)
            if when < before:
                shutil.rmtree(at)
                gone.append(r["report_id"])
        except OSError:         # a link to another folder, or one that must not be changed
            stuck.append(r["report_id"])
    return gone, stuck


def brief(report: dict) -> dict:
    """What an AI is told about a whole report. Long ones only name the items that passed; everything about
    one item comes with `issue`."""
    items = [{k: i[k] for k in ("id", "status", "category", "summary")} for i in report["items"]]
    out = {k: report[k] for k in ("report_id", "overall", "overall_zh", "headline", "counts", "counts_by_category")}
    out |= {k: report["verdict"][k] for k in ("first_line", "whole", "why_not_pass")}
    out["baseline"] = report["baseline"]["status"]
    c = report["coverage"]
    out["coverage"] = {k: c[k] for k in ("total_steps", "checked_steps", "unchecked_steps", "text")} | {
        "unchecked_step_ids": [s["id"] for s in report["plan"]["steps"] if not s["checked"]]}
    if len(items) > MANY:
        out["passed_ids"] = [i["id"] for i in items if i["status"] == "pass"]
        items = [i for i in items if i["status"] != "pass"]
    return out | {"items": items}


def issue(report: dict, folder: Path, name: str) -> dict:
    """Everything about one item, with the pictures it is in."""
    for i in report["items"]:
        if i["id"] == name:
            return {"report_id": report["report_id"], "first_line": report["verdict"]["first_line"], **i,
                    "as_drawn": report["actions"][i["step"]].get("as_drawn", []), "not_compared": report["actions"][i["step"]].get("not_compared", {}),
                    "image_paths": [str(p) for p in pictures(report, folder) if p.name in (i.get("images") or [])]}
    raise ReportError(f"报告 {report['report_id']} 里没有 {name}。有这些：{'、'.join(i['id'] for i in report['items'])}")
