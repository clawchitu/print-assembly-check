"""The queue of `pac serve` for what the assembly page asks: check one step, write the package down (docs/serve-check.md).

One is worked on at a time. Somebody who drags a part asks again and again, and only the last answer is of use: a new question in
the same lane takes the place of the older ones, and the process that works on one of those is ended.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import tempfile
import threading
import time
from collections import deque
from pathlib import Path

from .onestep import SCHEMA
from .reading import Reader, Stopped, engine
from .store import write
from .table import Table
from .text import canonical

ENGINE = engine(sorted(p.name for p in Path(__file__).parent.glob("*.py")))
MOTION = "pac.move/1"
LIMIT = 120.0           # seconds for one step
MOTION_LIMIT = 300.0    # seconds for one motion, getting the arm ready included
PATIENCE = 120.0        # of these for the motion itself: what is left then is said to be unchecked
MAX_WAITING = 200
LEFT_OVER = 24 * 3600   # seconds after which what a server only needed meanwhile is nobody's any more
KEEP = 30 * 24 * 3600   # seconds a result and a part that was moved are kept after they were last written


class Checks:
    """In the folder of the server:

        .steps-<...>/           what is only needed while something is worked on

        placed/<...>.step       a part where it stood on the table
        checks/<key>.json       pac.check/1
        packages/<key>.zip
        moves/<key>.json        pac.move/1
    """

    def __init__(self, folder: Path, limit: float = LIMIT):
        self.folder, self.limit = folder, limit
        for name in ("placed", "checks", "packages", "moves"):
            (folder / name).mkdir(parents=True, exist_ok=True, mode=0o700)
            (folder / name).chmod(0o700)
            for p in (folder / name).iterdir():
                try:
                    if p.is_file() and time.time() - p.stat().st_mtime > KEEP:
                        p.unlink()
                except OSError:
                    pass
        for left in folder.glob(".steps-*"):        # of a server that was killed. Another one may run, but it writes there all the time
            if time.time() - left.stat().st_mtime > LEFT_OVER:
                shutil.rmtree(left, ignore_errors=True)
        self.scratch = Path(tempfile.mkdtemp(dir=folder, prefix=".steps-"))
        self.lock = threading.Condition()
        self.jobs: dict[str, dict] = {}
        self.waiting: deque[str] = deque()
        self.drafts: dict[str, dict] = {}           # job -> what the process is told
        self.closed = False
        # the second is ready when the first had to be ended: the kernel takes seconds to load
        self.readers = deque([Reader(True), Reader(True)])
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def ask(self, table: Table, step: str | None, lane: str | None) -> dict | None:
        """The job that checks a step, or with None that writes the whole package. None: too many are waiting."""
        task = table.task(step) | {"what": "check" if step is not None else "bundle"}
        keys = {} if step is None else {n: s["key"] for n, s in self.look(table).items()}
        job = {"id": secrets.token_hex(8), "kind": "check" if step is not None else "package", "step": step, "lane": lane, "key": self._key(task["key"]), "keys": keys,
               "status": "queued", "seconds": 0.0, "error": None}
        return self._put(job, task, (self.result if step is not None else self.zip)(job["key"]) is not None)

    def ask_motion(self, table: Table, motion, lane: str | None) -> dict | None:
        """The job that checks a motion. One that was not finished in time is looked at again."""
        task = table.motion(motion) | {"what": "move", "patience": PATIENCE}
        job = {"id": secrets.token_hex(8), "kind": "motion", "lane": lane, "key": self._key(task["key"]), "status": "queued", "seconds": 0.0, "error": None}
        found = self.motion(job["key"])
        return self._put(job, task, found is not None and found["report"]["complete"])

    def _put(self, job: dict, task: dict, there: bool) -> dict | None:
        lane = job["lane"]
        with self.lock:
            if lane is not None:
                for old in self.jobs.values():
                    if old["lane"] == lane:
                        self._cancel(old)
            if len(self.waiting) >= MAX_WAITING:
                return None
            self.jobs[job["id"]] = job
            if there:
                job["status"] = "done"
            else:
                self.drafts[job["id"]] = task
                self.waiting.append(job["id"])
                self.lock.notify()
            return dict(job)

    def look(self, table: Table) -> dict[str, dict]:
        """What can be said of every step at once, without looking at geometry."""
        out = {}
        for s in table.steps:
            if s["action"] != "state":
                try:
                    d = table.package(s["id"])
                    out[s["id"]] = {"key": self._key(d.key), "missing": d.missing, "holes": d.holes, "after": d.after}
                except ValueError:          # this one cannot be asked about on its own
                    pass
        return out

    @staticmethod
    def _key(key: str) -> str:
        return hashlib.sha256(canonical([ENGINE, key])).hexdigest()

    def _cancel(self, job: dict) -> None:
        if job["status"] in ("queued", "running"):
            if job["status"] == "queued":
                self.waiting.remove(job["id"])
                self.drafts.pop(job["id"], None)
            job |= {"status": "cancelled", "seconds": self._seconds(job)}

    @staticmethod
    def _seconds(job: dict) -> float:
        return round(time.monotonic() - job["started"], 1) if job["status"] == "running" else job["seconds"]

    def cancel(self, id_: str) -> dict | None:
        with self.lock:
            if job := self.jobs.get(id_):
                self._cancel(job)
        return self.job(id_)

    def job(self, id_: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(id_)
            return dict(job) | {"seconds": self._seconds(job)} if job else None

    def result(self, key: str) -> dict | None:
        try:
            out = json.loads((self.folder / "checks" / f"{key}.json").read_bytes())
        except (OSError, ValueError):
            return None
        return out if isinstance(out, dict) and (out.get("schema"), out.get("engine"), out.get("key")) == (SCHEMA, ENGINE, key) else None

    def motion(self, key: str) -> dict | None:
        try:
            out = json.loads((self.folder / "moves" / f"{key}.json").read_bytes())
        except (OSError, ValueError):
            return None
        return out if isinstance(out, dict) and (out.get("schema"), out.get("engine"), out.get("key")) == (MOTION, ENGINE, key) else None

    def zip(self, key: str) -> bytes | None:
        try:
            return (self.folder / "packages" / f"{key}.zip").read_bytes()
        except OSError:
            return None

    def _run(self) -> None:
        for r in self.readers:
            self._start(r)
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.waiting or self.closed)
                if self.closed:
                    break
                job = self.jobs[self.waiting.popleft()]
                task = self.drafts.pop(job["id"])
                job |= {"status": "running", "started": time.monotonic()}
            error = None
            try:
                self._work(job, task)
            except Stopped:
                pass
            except TimeoutError:
                error = f"查了 {MOTION_LIMIT if task['what'] == 'move' else self.limit:g} 秒还没查完，放弃了"
            except ChildProcessError:
                error = "几何内核查到一半崩了" if task["what"] == "move" else "几何内核查这一步时崩了"
            except ValueError as exc:
                error = str(exc) if task["what"] == "move" else f"台面写错了：{exc}"
            except Exception as exc:  # noqa: BLE001 - the thread has to go on with the next one
                error = f"没查成：{getattr(exc, 'strerror', None) or exc or type(exc).__name__}"
            with self.lock:
                if job["status"] == "running":
                    job |= {"seconds": self._seconds(job), "status": "failed" if error else "done", "error": error}
            if self.readers[0].process is None and not self.closed:         # it was ended: the other one is ready
                self._clear()
                self.readers.rotate(1)
                self._start(self.readers[1])
        for r in self.readers:
            r.stop()
        shutil.rmtree(self.scratch, ignore_errors=True)

    def _clear(self) -> None:
        """A process that is ended cannot put its own things away."""
        for left in self.scratch.iterdir():
            shutil.rmtree(left, ignore_errors=True)

    @staticmethod
    def _start(reader: Reader) -> None:
        try:
            reader.start()
        except OSError:
            pass                        # it is tried again when it is needed

    def _work(self, job: dict, task: dict) -> None:
        self.scratch.mkdir(exist_ok=True)

        def ask():
            got = self.readers[0].ask(task["what"], (self.folder, task, self.scratch), MOTION_LIMIT if task["what"] == "move" else self.limit, lambda: self.closed or job["status"] == "cancelled")
            if isinstance(got, Exception):
                raise got
            return got
        if task["what"] == "bundle":
            return write(self.folder / "packages" / f"{job['key']}.zip", ask())
        if task["what"] == "move":
            out = {"schema": MOTION, "key": job["key"], "engine": ENGINE, "report": ask()}
            if not out["report"]["complete"] and (found := self.motion(job["key"])) and found["report"]["complete"]:
                return              # asked twice, and the one before got further
            return write(self.folder / "moves" / f"{job['key']}.json", json.dumps(out, ensure_ascii=False).encode("utf-8"))
        out = {"schema": SCHEMA, "key": job["key"], "step": job["step"], "engine": ENGINE, "report": None, "assembly": None, "other_ways": [], "missing": task["missing"], "holes": task["holes"],
               "inputs": [{k: v for k, v in x.items() if k != "hole"} | {"items": []} for x in task["inputs"]]}
        if all(m["need"] == "fit" for m in task["missing"]):
            out |= ask()
        out |= {"guessed": [x["ref"] for x in out["inputs"] if x["from"] == "guess"], "after": task["after"]}
        write(self.folder / "checks" / f"{job['key']}.json", json.dumps(out, ensure_ascii=False).encode("utf-8"))

    def close(self) -> None:
        with self.lock:
            self.closed = True
            self.lock.notify_all()
        self.thread.join(10)
