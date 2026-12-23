"""A package that somebody opened on the page of `pac serve`, checked as a whole: the same as `pac check <package>`, with the steps
that are written in it (docs/serve-check.md). What stands on the table of the page has no part in it.

    assemblies/<key>/assembly.json, baseline.json      as they came in; the parts are in files/, by their fingerprint
    assemblies/<key>/result.json                       {"engine", "report_id", "checked_at", "report"}
    found/<fingerprint>.json                           what was found on the models: asked again when only what is said beside them has changed

One at a time, beside the checks of single steps, which would wait for minutes otherwise.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import tempfile
import threading
import time
from pathlib import Path, PureWindowsPath

from . import not_drawn
from .checking import ENGINE, KEEP
from .reading import Reader, Stopped, refers_to_files
from .requirements import NAME as AGREED
from .store import write
from .text import canonical, deeper, no_twins

BESIDE = {"not_drawn"}  # what no check of a model reads (`engine.check_parts`); baseline.json is a file of its own
LIMIT = 3600.0          # seconds for a whole package; estimated: the arm with its 28 steps takes three minutes
AT = "at.json"          # how far it is, in the scratch folder
DEVICE = re.compile(r"(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])\s*(\.|$)", re.I)      # Windows opens the device, whatever the folder and the ending


class Lost(ValueError):
    """Files of the package that are not here."""

    def __init__(self, files: list[str]):
        super().__init__("有零件文件找不到了，把装配包重新放进来")
        self.files = files


def _read(text: str, what: str) -> dict:
    def no(x):
        raise ValueError(x)
    try:
        out = json.loads(text, object_pairs_hook=no_twins, parse_constant=no)
        text.encode("utf-8")
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{what} 不是能用的 JSON") from exc
    if not isinstance(out, dict) or deeper(out, 40):
        raise ValueError(f"{what} 要是一个对象")
    return out


def _files(assembly: dict) -> dict[str, str]:
    """{file as the package calls it: fingerprint}. It is written below a folder of ours under that name, so nothing may lead out of it."""
    parts = assembly.get("parts")
    if not isinstance(parts, dict) or not 0 < len(parts) <= 1000:
        raise ValueError("assembly.json 里没有写零件")
    out, seen = {}, set()
    for n, p in parts.items():
        name, sha = (p.get("file"), p.get("sha256")) if isinstance(p, dict) else (None, None)
        if not isinstance(name, str) or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError(f"零件 {n[:60]} 要写 file 和 sha256")
        way = PureWindowsPath(name)             # knows both kinds of slash
        if way.anchor or not way.parts or ".." in way.parts or len(name) > 200 or re.search(r'[\x00-\x1f:*?"<>|\\]', name) or not name.lower().endswith((".step", ".stp")) or any(
                x != x.rstrip(". ") or DEVICE.match(x) for x in way.parts):
            raise ValueError(f"零件 {n[:60]} 的 file 要是装配包里面的一个 STEP 文件")
        if way.as_posix().lower() in seen:
            raise ValueError(f"零件 {n[:60]} 和别的零件写了同一个文件")
        seen.add(way.as_posix().lower())
        out[way.as_posix()] = sha
    return out


def _wrong(exc: ValueError) -> str:
    """What the engine says about a package is English, for whoever writes one by hand. The page says where it is, in Chinese."""
    text = str(exc)
    said = re.sub(r"'[^']*'|\"[^\"]*\"|\{[^}]*\}", "", text.split(": ", 1)[-1])       # the name of a part may be Chinese in an English sentence
    if len(re.findall(r"[\u4e00-\u9fff]", said)) > 3 * len(re.findall(r"[A-Za-z]{2,}", said)):          # and a name in a Chinese one English
        return f"装配包写错了：{text}"
    if m := re.match(r"parts\.(.+?): no step installs it", text):
        return f"装配包写错了：零件 {m[1]} 没有哪一步装它，要么写上装它的那一步，要么从零件表里去掉"
    where = text.split(": ", 1)[0] if ": " in text else ""
    m = re.fullmatch(r"step (\S{1,64})", where)
    at = f"，在步骤 {m[1]}" if m else f"，在 {where}" if re.fullmatch(r"\S{1,120}", where) else ""
    return f"装配包写错了{at}。用 pac check 查这个包，会说错在哪"


class Wholes:
    def __init__(self, folder: Path, limit: float = LIMIT):
        self.folder, self.limit = folder / "assemblies", limit
        self.files = folder / "files"
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.folder.chmod(0o700)
        for p in self.folder.iterdir():
            try:
                if time.time() - max(q.stat().st_mtime for q in (p, *p.iterdir())) > KEEP:
                    shutil.rmtree(p)
            except OSError:
                pass
        self.found = folder / "found"
        self.found.mkdir(exist_ok=True, mode=0o700)
        for p in self.found.iterdir():
            try:
                if time.time() - p.stat().st_mtime > KEEP:
                    shutil.rmtree(p) if p.is_dir() else p.unlink()          # a folder: somebody was stopped while writing
            except OSError:
                pass
        for left in folder.glob(".whole-*"):        # of a server that was killed
            if time.time() - left.stat().st_mtime > 2 * limit:
                shutil.rmtree(left, ignore_errors=True)
        self.lock = threading.Condition()
        self.jobs: dict[str, dict] = {}
        self.waiting: list[str] = []
        self.closed = False
        self.reader = Reader(True)
        self.scratch: Path | None = None
        self.thread: threading.Thread | None = None     # with the first one: most never ask, and it takes 400 MB

    def add(self, assembly: str, agreed: str | None) -> dict:
        """Keep it. ValueError: it cannot be checked, Lost: for want of files."""
        said = _read(assembly, "assembly.json")
        files = _files(said)
        if agreed is not None:
            _read(agreed, AGREED)
        if lost := sorted({s for s in files.values() if not (self.files / f"{s}.step").is_file()}):
            raise Lost(lost)
        key = hashlib.sha256(canonical([assembly, agreed])).hexdigest()
        at = self.folder / key
        at.mkdir(exist_ok=True, mode=0o700)
        if agreed is not None:
            write(at / AGREED, agreed.encode("utf-8"))
        write(at / "assembly.json", assembly.encode("utf-8"))       # last: it says the rest is there
        return self.about(key)

    def say(self, key: str, items: list) -> dict | None:
        """Somebody at the page said what is there and in none of the models (docs/assembly-format.md, `not_drawn`): the same package
        with that in it, beside the one without. It counts for the parts of this package, so they are written down here and not by the page."""
        if (said := self._said(key)) is None:
            return None
        if said.get("schema") == "pac.assembly/1":
            raise not_drawn.NotDrawnError(not_drawn.OLD_FORMAT)
        parts = {n: p["sha256"] for n, p in said["parts"].items()}
        said["not_drawn"] = {"by": "person", "parts": parts, "items": items}
        not_drawn.read(said["not_drawn"], parts)
        agreed = self.folder / key / AGREED
        return self.add(json.dumps(said, ensure_ascii=False, indent=1), agreed.read_text("utf-8") if agreed.is_file() else None)

    def _said(self, key: str) -> dict | None:
        try:
            return json.loads((self.folder / key / "assembly.json").read_bytes())
        except (OSError, ValueError):
            return None

    def result(self, key: str) -> dict | None:
        """Unless another version of the engine found it: then it is to be checked again."""
        try:
            out = json.loads((self.folder / key / "result.json").read_bytes())
        except (OSError, ValueError):
            return None
        return out if isinstance(out, dict) and out.get("engine") == ENGINE else None

    def about(self, key: str) -> dict | None:
        if (said := self._said(key)) is None:
            return None
        plan, steps = said.get("plan"), said.get("steps")
        found = self.result(key)
        with self.lock:
            job = next((j for j in reversed(self.jobs.values()) if j["key"] == key and j["status"] in ("queued", "running")), None)
        if old := said.get("schema") == "pac.assembly/1":       # has no place for it: the page says how to get one
            open_ = None
        else:
            try:
                open_ = not_drawn.read(said["not_drawn"], said["parts"]) if "not_drawn" in said else {}
            except not_drawn.NotDrawnError:             # the check says so
                open_ = {}
        return {"not_drawn": open_, "not_drawn_why": not_drawn.OLD_FORMAT if old else None, "parts": {n: {"label": p["label"] if isinstance(p.get("label"), str) else n, "sha256": p["sha256"]} for n, p in said["parts"].items()},
                "key": key, "steps": len(plan) if isinstance(plan, list) else None, "actions": sum(isinstance(s, dict) and s.get("action") != "state" for s in steps) if isinstance(steps, list) else 0,
                "job": job and job["id"], "result": found and {"report_id": found["report_id"], "checked_at": found["checked_at"], "counts": found["report"]["counts"]}}

    def report(self, id_: str) -> dict | None:
        """A report by its id, with the description it was made from: what the page draws it with."""
        for p in self.folder.iterdir():
            if (found := self.result(p.name)) and found["report_id"] == id_:
                return {"report": found["report"], "assembly": self._said(p.name), "checked_at": found["checked_at"],
                        "boxes": self._boxes(self._said(p.name))}
        return None

    def _boxes(self, said: dict) -> dict:
        """{part: the two corners of it}, of those that can be drawn."""
        out = {}
        for n, p in said["parts"].items():
            try:
                box = json.loads((self.folder.parent / "parts" / f"{p['sha256']}.json").read_bytes())["features"]["box"]
                out[n] = [box["min"], box["max"]]
            except (OSError, ValueError, TypeError, KeyError):
                pass
        return out

    def ask(self, key: str) -> dict | None:
        """The job that checks it. One that is under way already is that job."""
        if self._said(key) is None:
            return None
        with self.lock:
            for job in self.jobs.values():
                if job["key"] == key and job["status"] in ("queued", "running"):
                    return self._told(job)
            job = {"id": secrets.token_hex(8), "kind": "assembly", "key": key, "status": "queued", "seconds": 0.0, "error": None}
            self.jobs[job["id"]] = job
            if self.result(key):
                job["status"] = "done"
                return self._told(job)
            self.waiting.append(job["id"])
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()
            self.lock.notify()
            return self._told(job)

    def _told(self, job: dict) -> dict:
        out = {k: v for k, v in job.items() if k != "started"}
        if job["status"] == "running":
            out["seconds"] = round(time.monotonic() - job["started"], 1)
            try:
                out |= json.loads((self.scratch / AT).read_bytes())
            except (OSError, ValueError, TypeError):
                pass                    # it reads the parts first
        return out

    def job(self, id_: str) -> dict | None:
        with self.lock:
            return self._told(job) if (job := self.jobs.get(id_)) else None

    def cancel(self, id_: str) -> dict | None:
        with self.lock:
            if (job := self.jobs.get(id_)) and job["status"] in ("queued", "running"):
                if job["status"] == "queued":
                    self.waiting.remove(id_)
                job["status"] = "cancelled"
            return self._told(job) if job else None

    def _run(self) -> None:
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.waiting or self.closed)
                if self.closed:
                    break
                job = self.jobs[self.waiting.pop(0)]
                job |= {"status": "running", "started": time.monotonic()}
            error = None
            try:
                self._work(job)
            except Stopped:
                pass
            except TimeoutError:
                error = f"查了 {self.limit / 60:g} 分钟还没查完，放弃了，没有报告"
            except ChildProcessError:
                error = "几何内核查到一半崩了，没有报告"
            except ValueError as exc:
                error = _wrong(exc)
            except Exception as exc:  # noqa: BLE001 - the thread has to go on with the next one
                error = f"没查成：{getattr(exc, 'strerror', None) or exc or type(exc).__name__}"
            with self.lock:
                if job["status"] == "running":
                    job |= {"seconds": round(time.monotonic() - job["started"], 1), "status": "failed" if error else "done", "error": error}
                if self.scratch:
                    shutil.rmtree(self.scratch, ignore_errors=True)
                self.scratch = None
            self.reader.stop()          # 400 MB, and the next one may be a day away

    def _models(self, key: str) -> str:
        """What the checks of the models depend on: the package without what is said beside them, and this engine."""
        said = {k: v for k, v in self._said(key).items() if k not in BESIDE}
        return hashlib.sha256(canonical([ENGINE, said])).hexdigest()

    def _work(self, job: dict) -> None:
        self.scratch = Path(tempfile.mkdtemp(dir=self.folder.parent, prefix=".whole-"))
        at, root = self.folder / job["key"], self.scratch / "package"
        root.mkdir()
        for name, sha in _files(self._said(job["key"])).items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            data = (self.files / f"{sha}.step").read_bytes()
            if refers_to_files(data):
                raise ValueError(f"{name} 引用了别的文件，导出时选「单个文件」")
            (root / name).write_bytes(data)
        for name in ("assembly.json", AGREED):
            if (at / name).is_file():
                shutil.copyfile(at / name, root / name)
        got = self.reader.ask("whole", (root, self.scratch / "out", self.scratch / AT, self.found / f"{self._models(job['key'])}.json"), self.limit, lambda: self.closed or job["status"] == "cancelled")
        if isinstance(got, Exception):
            raise got
        with self.lock:                             # stopped in the last moment is stopped, and there is no report
            if job["status"] == "cancelled":
                raise Stopped
            write(at / "result.json", json.dumps({"engine": ENGINE, "report_id": got["report_id"], "checked_at": got["run"]["checked_at"], "report": got}, ensure_ascii=False).encode("utf-8"))
            job |= {"seconds": round(time.monotonic() - job["started"], 1), "status": "done"}

    def close(self) -> None:
        with self.lock:
            self.closed = True
            self.lock.notify_all()
        if self.thread:
            self.thread.join(10)
