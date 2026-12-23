"""`pac serve`: a page on this computer that takes STEP files and shows what can be done with them. See docs/serve.md.

What keeps others out:
- it listens on 127.0.0.1 and nowhere else; there is no option for that;
- everything but the empty page itself asks for the key that was made at the start. The key is in the part of the address
  that a browser never sends (after the #), and the page sends it in a header, which a page of somebody else cannot do;
- a request has to be addressed to 127.0.0.1 or localhost: a name on the internet that leads here (DNS rebinding) does not count;
- a file comes in as bytes. No request can say a path, and what is written is named after its fingerprint, in one folder.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import queue
import re
import secrets
import shutil
import signal
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .checking import Checks
from .features import SCHEMA as FEATURES
from .library import items
from .reading import SCHEMA as PART
from .reading import ENGINE, Reader
from .store import home, write
from .table import PartsMissing, Table, TableError
from .text import deeper, no_twins, one_line
from .wholes import Lost, Wholes

HOST = "127.0.0.1"
PORT = 47612                        # the usual one: what a browser keeps for a page belongs to the port too
MAX_BYTES = 100 * 1024 * 1024       # of one file; estimated: the largest part of the arm has 0.5 MB
MAX_TABLE = 5 * 1024 * 1024         # bytes of a table
MAX_WAITING = 200                   # files that wait to be read
READERS = 3                         # files that are read at the same time; each takes about 400 MB
LIMIT = 120.0                       # seconds for one file
IDLE = 30.0                         # seconds without a byte before a connection is given up
LEFT_OVER = 24 * 3600               # seconds after which half a file is nobody's any more
PAGE = Path(__file__).with_name("serve_page.html")
ROOT = Path(__file__).parents[2]    # of the repository, when it runs from there


def beside(there: Path, packed: str) -> Path:
    """What the repository has at `there` is in the package itself, when that was installed from a wheel (hatch_build.py). Its own goes first:
    a wheel may have been put into a folder of somebody else's repository."""
    own = Path(__file__).parent / packed
    return own if own.is_dir() else there


SITE = beside(ROOT / "web" / "dist", "site")        # the pages of web/, when somebody built them (npm run build)
KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
         ".glb": "model/gltf-binary", ".png": "image/png", ".svg": "image/svg+xml", ".wasm": "application/wasm", ".md": "text/plain; charset=utf-8"}
OURS = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'"
THEIRS = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
          "connect-src 'self' blob: data:; worker-src 'self' blob:")
SAMPLES = {"walle_step14": beside(ROOT / "fixtures" / "walle_step14", "samples/walle_step14")}


class Refused(Exception):
    def __init__(self, status: int, text: str, **more):
        super().__init__(text)
        self.status, self.more = status, more


class Work:
    """The folder of the server, and the files in it that are read one by one.

        files/<sha256>.step     as they came in
        parts/<sha256>.json     what docs/serve.md calls a part
        parts/<sha256>.glb      its mesh
    """

    def __init__(self, folder: Path, readers: int = READERS, limit: float = LIMIT):
        self.folder, self.limit = folder, limit
        for d in (folder, folder / "files", folder / "parts"):
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
        for d in (folder / "files", folder / "parts"):
            d.chmod(0o700)          # they may have been there before
        for left in folder.glob(".in-*"):           # of a server that was killed while a file came in
            try:
                if time.time() - left.stat().st_mtime > LEFT_OVER:
                    shutil.rmtree(left)
            except OSError:
                pass
        self.lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.waiting: queue.Queue = queue.Queue()
        self.readers = [Reader() for _ in range(readers)]
        self.closed = False
        self.checks, self.wholes = Checks(folder), Wholes(folder)
        self.threads = [threading.Thread(target=self._run, args=(r,), daemon=True) for r in self.readers]
        for t in self.threads:
            t.start()

    def add(self, name: str, take) -> dict:
        """A file that comes in. `take(write)` hands over its bytes, piece by piece. Returns the job that reads it."""
        with self.lock:
            if self.waiting.qsize() >= MAX_WAITING:
                raise Refused(429, "排队的文件太多了，等一会儿再传")
        h = hashlib.sha256()
        with tempfile.TemporaryDirectory(dir=self.folder, prefix=".in-") as d:
            part = Path(d) / "part.step"
            with part.open("wb") as f:
                def piece(data: bytes) -> None:
                    h.update(data)
                    f.write(data)
                take(piece)
            sha = h.hexdigest()
            part.replace(self.file(sha))
        with self.lock:
            for job in self.jobs.values():          # the same file, and nobody has read it yet: once is enough
                if job["sha256"] == sha and job["status"] in ("queued", "running"):
                    return dict(job) | {"name": name}
            job = {"id": secrets.token_hex(8), "sha256": sha, "name": name, "status": "queued", "seconds": 0.0, "error": None}
            self.jobs[job["id"]] = job
            if self.part(sha):
                job["status"] = "done"
            else:
                self.waiting.put(job["id"])
            return dict(job)

    def job(self, id_: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(id_)
            return dict(job) | ({"seconds": round(time.monotonic() - job["started"], 1)} if job["status"] == "running" else {}) if job else None

    def file(self, sha: str) -> Path:
        return self.folder / "files" / f"{sha}.step"

    def bundle(self, bench: dict, files: list[str]) -> bytes:
        """What the page has on its table and the files it needs, in one zip. What is in `bench` is the page's own."""
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("bench.json", json.dumps(bench, ensure_ascii=False, indent=1))
            for sha in dict.fromkeys(files):
                try:
                    z.writestr(f"parts/{sha}.step", self.file(sha).read_bytes())
                except FileNotFoundError:
                    raise Refused(409, "有零件文件找不到了，重新放进来再存", parts=[sha]) from None
        return out.getvalue()

    def mesh(self, sha: str) -> bytes | None:
        try:
            return (self.folder / "parts" / f"{sha}.glb").read_bytes()
        except OSError:
            return None

    def part(self, sha: str) -> dict | None:
        """What was found out about a file, unless another version of the engine did: then it is not there."""
        try:
            part = json.loads((self.folder / "parts" / f"{sha}.json").read_bytes())
            same = (part["schema"], part["engine"], part["sha256"]) == (PART, ENGINE, sha) and (
                part["features"] is None or part["features"]["schema"] == FEATURES)
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return part if same else None

    def _run(self, reader: Reader) -> None:
        try:
            reader.start()          # so that it is ready when the first file comes
        except OSError:
            pass                    # it is tried again with the first file
        while (id_ := self.waiting.get()) is not None and not self.closed:
            job = self.jobs[id_]
            with self.lock:
                job |= {"status": "running", "started": time.monotonic()}
            sha, error = job["sha256"], None
            try:
                part, glb = reader.read(self.file(sha), sha, self.limit)
                if glb is not None:
                    write(self.folder / "parts" / f"{sha}.glb", glb)
                write(self.folder / "parts" / f"{sha}.json", json.dumps(part, ensure_ascii=False).encode("utf-8"))      # last: it says the mesh is there
            except TimeoutError:
                error = f"读了 {self.limit:g} 秒还没读完，放弃了：零件太复杂，或者文件坏了"
            except ChildProcessError:
                error = "几何内核读这个文件时崩了，文件多半坏了"
            except Exception as exc:  # noqa: BLE001 - the thread has to go on with the next file
                error = f"存不下来：{getattr(exc, 'strerror', None) or type(exc).__name__}"
            with self.lock:
                job |= {"status": "failed" if error else "done", "error": error, "seconds": round(time.monotonic() - job["started"], 1)}
        reader.stop()

    def table(self, raw) -> Table:
        """What the page has laid out, with what was found out about its files."""
        return Table(raw, {f: self.part(f) for f in Table.files(raw) if re.fullmatch("[0-9a-f]{64}", f)})

    def sample(self, name: str) -> dict | None:
        """The jobs that read the parts of a sample, and its table."""
        try:
            table = json.loads((SAMPLES[name] / "table.json").read_bytes())
            files = {p.name: p.read_bytes() for p in SAMPLES[name].glob("*.step")}
        except (KeyError, OSError):
            return None
        return {"jobs": [self.add(n, lambda piece, data=data: piece(data)) for n, data in sorted(files.items())], "table": table}

    def close(self) -> None:
        self.closed = True
        self.checks.close()
        self.wholes.close()
        for _ in self.threads:
            self.waiting.put(None)
        for r in self.readers:
            r.interrupt()
        for t in self.threads:
            t.join(10)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128        # a page asks about all its files at once; the usual 5 turns some of them away

    def __init__(self, work: Work, port: int = 0, site: Path | None = None, moved: bool = False):
        self.work, self.key, self.moved = work, secrets.token_urlsafe(32), moved
        # looked up by name, never put together from what a request says; read again each time, somebody may build anew
        self.site = {"/" + p.relative_to(site).as_posix(): p for p in site.rglob("*") if p.is_file() and not p.is_symlink() and p.suffix in KINDS} if site else {}
        self.upload, self.start = ("/upload", "/assemble") if "/index.html" in self.site else ("/", "/")
        super().__init__((HOST, port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def address(self) -> str:
        return f"http://{HOST}:{self.port}{self.start}#key={self.key}"

    def handle_error(self, request, client_address) -> None:
        pass                        # the browser went away in the middle of something


class Handler(BaseHTTPRequestHandler):
    server: Server
    timeout = IDLE
    server_version, sys_version = "pac", ""

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        self._answer(self._get)

    def do_POST(self) -> None:
        self._answer(self._post)

    def _answer(self, what) -> None:
        try:
            try:
                url = urlsplit(self.path)
            except ValueError:
                raise Refused(400, "地址写错了") from None
            self._let_in(url)
            what(url)
        except Refused as exc:
            self.close_connection = True        # what else was sent is not read
            self._send(exc.status, {"error": str(exc)} | exc.more)
        except OSError as exc:
            self.close_connection = True
            self._send(500, {"error": f"读写不了：{exc.strerror or type(exc).__name__}"})

    def _let_in(self, url) -> None:
        here = {f"{h}:{self.server.port}" for h in (HOST, "localhost")}
        if self.headers.get_all("Host") is None or len(self.headers.get_all("Host")) != 1 or self.headers["Host"].lower() not in here:
            raise Refused(403, "只能从本机地址打开")
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() not in {f"http://{h}" for h in here}:
            raise Refused(403, "别的网页不能用这个服务")
        if self.command == "GET" and self._page(url.path):
            return                              # an empty page: it has the key from the address and gets everything with it
        said = self.headers.get("X-Pac-Key", "")
        if not hmac.compare_digest(said.encode("utf-8", "replace"), self.server.key.encode()):
            raise Refused(401, "口令不对：用终端里那个完整的地址打开")

    def _page(self, path: str) -> Path | None:
        """The file for an address that anybody may see: nothing of the user is in there."""
        site = self.server.site
        if path == self.server.upload:
            return PAGE
        if not site or path.startswith("/api/") or path == "/api":
            return None
        return site.get(path) or (site["/index.html"] if Path(path).suffix not in KINDS else None)         # the pages know their own addresses

    def _get(self, url) -> None:
        work, path = self.server.work, url.path
        if page := self._page(path):
            return self._send(200, page.read_bytes(), KINDS[page.suffix], OURS if page == PAGE else THEIRS)
        if path == "/api/state":
            return self._send(200, {"engine": ENGINE, "part_schema": PART, "features_schema": FEATURES, "max_bytes": MAX_BYTES, "moved": self.server.moved})
        if m := re.fullmatch(r"/api/jobs/([0-9a-f]{16})", path):
            if job := work.job(m[1]) or work.checks.job(m[1]) or work.wholes.job(m[1]):
                return self._send(200, job)
        if (m := re.fullmatch(r"/api/checks/([0-9a-f]{64})", path)) and (found := work.checks.result(m[1])):
            return self._send(200, found)
        if (m := re.fullmatch(r"/api/motions/([0-9a-f]{64})", path)) and (found := work.checks.motion(m[1])):
            return self._send(200, found)
        if (m := re.fullmatch(r"/api/packages/([0-9a-f]{64})\.zip", path)) and (data := work.checks.zip(m[1])):
            return self._send(200, data, "application/zip")
        if (m := re.fullmatch(r"/api/assemblies/([0-9a-f]{64})", path)) and (found := work.wholes.about(m[1])):
            return self._send(200, found)
        if (m := re.fullmatch(r"/api/reports/(r-[0-9a-f]{16})", path)) and (found := work.wholes.report(m[1])):
            return self._send(200, found)
        if m := re.fullmatch(r"/api/parts/([0-9a-f]{64})(/mesh\.glb)?", path):
            if part := work.part(m[1]):
                if not m[2]:
                    return self._send(200, part)
                if part["mesh"] and (glb := work.mesh(m[1])):
                    return self._send(200, glb, "model/gltf-binary")
        raise Refused(404, "没有这个")

    def _length(self, most: int) -> int:
        length = self.headers.get("Content-Length", "")
        if "Transfer-Encoding" in self.headers or not re.fullmatch(r"\d{1,12}", length):
            raise Refused(411, "没说文件有多大")
        if not 0 < int(length) <= most:
            raise Refused(413, f"内容是空的，或者超过 {most // 1024 // 1024} MB")
        return int(length)

    def _json(self, keys: set[str], needs: str = "table") -> dict:
        data = self.rfile.read(self._length(MAX_TABLE))

        def no(x):
            raise ValueError(x)
        try:
            out = json.loads(data.decode("utf-8"), object_pairs_hook=no_twins, parse_constant=no)
            json.dumps(out, ensure_ascii=False).encode("utf-8")         # half a character could not be written down
        except (ValueError, RecursionError) as exc:
            raise Refused(400, "内容不是能用的 JSON") from exc
        if not isinstance(out, dict) or deeper(out, 40) or not {needs} <= set(out) <= keys:
            raise Refused(400, f"内容要是一个对象，里面有 {'、'.join(sorted(keys))}")
        return out

    def _ask(self, url) -> None:
        work = self.server.work
        whole, look, move = (url.path == f"/api/{x}" for x in ("packages", "tables", "motions"))
        said = self._json({"table"} if whole or look else {"table", "motion", "lane"} if move else {"table", "step", "lane"})
        step, lane = said.get("step"), said.get("lane")
        if not whole and not look and not move and (not isinstance(step, str) or not 0 < len(step) <= 64) or lane is not None and (not isinstance(lane, str) or len(lane) > 100):
            raise Refused(400, "step 要写查第几步；lane 可以不写，写了要是 100 个字以内的文字")
        try:
            if look:
                return self._send(200, {"steps": work.checks.look(work.table(said["table"]))})
            table = work.table(said["table"])
            job = work.checks.ask_motion(table, said.get("motion"), lane) if move else work.checks.ask(table, step, lane)
        except PartsMissing as exc:
            raise Refused(409, str(exc), parts=exc.files) from exc
        except TableError as exc:
            raise Refused(400, str(exc)) from exc
        if job is None:
            raise Refused(429, "排队的太多了，等一会儿再查")
        self._send(202, job)

    def _bench(self) -> None:
        said = self._json({"bench", "files"}, "bench")
        files = said.get("files")
        if not isinstance(said["bench"], dict) or not isinstance(files, list) or not 0 < len(files) <= 1000 or not all(isinstance(f, str) and re.fullmatch(r"[0-9a-f]{64}", f) for f in files):
            raise Refused(400, "bench 要是一个对象，files 要是零件指纹的列表")
        self._send(200, self.server.work.bundle(said["bench"], files), "application/zip")

    def _assembly(self) -> None:
        said = self._json({"assembly", "agreed"}, "assembly")
        assembly, agreed = said["assembly"], said.get("agreed")
        if not isinstance(assembly, str) or not (agreed is None or isinstance(agreed, str)):
            raise Refused(400, "assembly 要是 assembly.json 的原文，agreed 要是确认记录的原文")
        try:
            self._send(200, self.server.work.wholes.add(assembly, agreed))
        except Lost as exc:
            raise Refused(409, str(exc), parts=exc.files) from exc
        except ValueError as exc:
            raise Refused(400, str(exc)) from exc

    def _post(self, url) -> None:
        work = self.server.work
        if url.path == "/api/benches":
            return self._bench()
        if url.path == "/api/assemblies":
            return self._assembly()
        if (m := re.fullmatch(r"/api/assemblies/([0-9a-f]{64})/check", url.path)) and (job := work.wholes.ask(m[1])):
            return self._send(202, job)
        if m := re.fullmatch(r"/api/assemblies/([0-9a-f]{64})/not_drawn", url.path):
            said = self._json({"items"}, "items")
            try:
                if found := work.wholes.say(m[1], said["items"]):
                    return self._send(200, found)
            except Lost as exc:
                raise Refused(409, str(exc), parts=exc.files) from exc
            except ValueError as exc:
                raise Refused(400, str(exc)) from exc
        if url.path in ("/api/checks", "/api/packages", "/api/tables", "/api/motions"):
            return self._ask(url)
        if m := re.fullmatch(r"/api/jobs/([0-9a-f]{16})/cancel", url.path):
            if job := work.checks.cancel(m[1]) or work.wholes.cancel(m[1]):
                return self._send(200, job)
        if (m := re.fullmatch(r"/api/samples/([a-z0-9_]{1,40})", url.path)) and (sample := work.sample(m[1])):
            return self._send(202, sample)
        if (m := re.fullmatch(r"/api/library/([A-Za-z0-9._-]{1,64})", url.path)) and (item := items().get(m[1])):
            data = item.file.read_bytes()
            return self._send(202, work.add(item.file.name, lambda piece: piece(data)))
        if url.path != "/api/parts":
            raise Refused(404, "没有这个")
        name = one_line((parse_qs(url.query).get("name") or [""])[0])[:200]
        if not name.lower().endswith((".step", ".stp")):
            raise Refused(415, "只收 STEP 文件（.step、.stp）")
        length = self._length(MAX_BYTES)

        def take(piece) -> None:
            left = length
            while left:
                data = self.rfile.read(min(left, 1024 * 1024))
                if not data:
                    raise Refused(400, "文件没传完")
                left -= len(data)
                piece(data)
        self._send(202, self.server.work.add(name, take))

    def _send(self, status: int, body: dict | bytes, kind: str = "application/json; charset=utf-8", may: str = OURS) -> None:
        data = body if isinstance(body, bytes) else json.dumps({k: v for k, v in body.items() if k != "started"}, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(data)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-origin",
                     "Content-Security-Policy": f"{may}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}.items():
            self.send_header(k, v)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)


def listen(work: Work, port: int | None, site: Path | None = None) -> Server:
    """At the port that was asked for, else at the usual one. When somebody else has that, at any, and the page is told: what the browser kept is not there."""
    try:
        return Server(work, PORT if port is None else port, site)
    except OSError:
        if port is not None:
            raise
        return Server(work, 0, site, moved=True)


def run(folder: str | None = None, port: int | None = None, open_page: bool = True) -> int:
    where = Path(folder).expanduser() if folder else home() / "serve"
    work = Work(where)
    try:
        server = listen(work, port, SITE if (SITE / "index.html").is_file() else None)
    except OSError as exc:
        work.close()
        raise ValueError(f"{port} 这个端口用不了：{exc.strerror}") from exc
    try:
        for s in (signal.SIGINT, signal.SIGTERM):       # both end it in order, with its processes; before it says how to stop it
            signal.signal(s, signal.default_int_handler)
        how = "浏览器会自己打开，没打开就点这个地址" if open_page else "打开这个地址"
        print(f"检查程序开着。{how}：\n  {server.address}\n地址里有口令，别发给别人。\n零件存在 {where}\n停：按 Ctrl+C", flush=True)
        if open_page:               # beside it: some browsers do not come back before they are closed
            import webbrowser
            threading.Thread(target=webbrowser.open, args=(server.address,), daemon=True).start()
        server.serve_forever()
    except KeyboardInterrupt:
        for s in (signal.SIGINT, signal.SIGTERM):       # once is enough: a second one would only break off the tidying
            signal.signal(s, signal.SIG_IGN)
        print("停了。", flush=True)
    finally:
        for s in (signal.SIGINT, signal.SIGTERM):
            signal.signal(s, signal.SIG_IGN)
        server.server_close()
        work.close()
    return 0
