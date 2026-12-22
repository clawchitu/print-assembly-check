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
import json
import queue
import re
import secrets
import shutil
import signal
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .features import SCHEMA as FEATURES
from .reading import SCHEMA as PART
from .reading import ENGINE, Reader
from .store import home, write
from .text import one_line

HOST = "127.0.0.1"
MAX_BYTES = 100 * 1024 * 1024       # of one file; estimated: the largest part of the arm has 0.5 MB
MAX_WAITING = 200                   # files that wait to be read
READERS = 3                         # files that are read at the same time; each takes about 400 MB
LIMIT = 120.0                       # seconds for one file
IDLE = 30.0                         # seconds without a byte before a connection is given up
LEFT_OVER = 24 * 3600               # seconds after which half a file is nobody's any more
PAGE = Path(__file__).with_name("serve_page.html")


class Refused(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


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

    def close(self) -> None:
        self.closed = True
        for _ in self.threads:
            self.waiting.put(None)
        for r in self.readers:
            r.interrupt()
        for t in self.threads:
            t.join(10)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128        # a page asks about all its files at once; the usual 5 turns some of them away

    def __init__(self, work: Work, port: int = 0):
        self.work, self.key = work, secrets.token_urlsafe(32)
        super().__init__((HOST, port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def address(self) -> str:
        return f"http://{HOST}:{self.port}/#key={self.key}"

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
            self._send(exc.status, {"error": str(exc)})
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
        if self.command == "GET" and url.path == "/":
            return                              # the empty page: it has the key from the address and gets everything with it
        said = self.headers.get("X-Pac-Key", "")
        if not hmac.compare_digest(said.encode("utf-8", "replace"), self.server.key.encode()):
            raise Refused(401, "口令不对：用终端里那个完整的地址打开")

    def _get(self, url) -> None:
        work, path = self.server.work, url.path
        if path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/state":
            return self._send(200, {"engine": ENGINE, "part_schema": PART, "features_schema": FEATURES, "max_bytes": MAX_BYTES})
        if m := re.fullmatch(r"/api/jobs/([0-9a-f]{16})", path):
            if job := work.job(m[1]):
                return self._send(200, job)
        if m := re.fullmatch(r"/api/parts/([0-9a-f]{64})(/mesh\.glb)?", path):
            if part := work.part(m[1]):
                if not m[2]:
                    return self._send(200, part)
                if part["mesh"] and (glb := work.mesh(m[1])):
                    return self._send(200, glb, "model/gltf-binary")
        raise Refused(404, "没有这个")

    def _post(self, url) -> None:
        if url.path != "/api/parts":
            raise Refused(404, "没有这个")
        name = one_line((parse_qs(url.query).get("name") or [""])[0])[:200]
        if not name.lower().endswith((".step", ".stp")):
            raise Refused(415, "只收 STEP 文件（.step、.stp）")
        length = self.headers.get("Content-Length", "")
        if "Transfer-Encoding" in self.headers or not re.fullmatch(r"\d{1,12}", length):
            raise Refused(411, "没说文件有多大")
        if not 0 < int(length) <= MAX_BYTES:
            raise Refused(413, f"文件是空的，或者超过 {MAX_BYTES // 1024 // 1024} MB")

        def take(piece) -> None:
            left = int(length)
            while left:
                data = self.rfile.read(min(left, 1024 * 1024))
                if not data:
                    raise Refused(400, "文件没传完")
                left -= len(data)
                piece(data)
        self._send(202, self.server.work.add(name, take))

    def _send(self, status: int, body: dict | bytes, kind: str = "application/json; charset=utf-8") -> None:
        data = body if isinstance(body, bytes) else json.dumps({k: v for k, v in body.items() if k != "started"}, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(data)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-origin",
                     "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}.items():
            self.send_header(k, v)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)


def run(folder: str | None = None, port: int = 0, open_page: bool = True) -> int:
    where = Path(folder).expanduser() if folder else home() / "serve"
    work = Work(where)
    try:
        server = Server(work, port)
    except OSError as exc:
        work.close()
        raise ValueError(f"{port} 这个端口用不了：{exc.strerror}") from exc
    print(f"打开这个地址（只有这台电脑能打开，口令在地址里，别发给别人）：\n  {server.address}\n零件存在 {where}。按 Ctrl-C 停。", flush=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)      # ends like Ctrl-C, with its processes
    try:
        if open_page:               # beside it: some browsers do not come back before they are closed
            import webbrowser
            threading.Thread(target=webbrowser.open, args=(server.address,), daemon=True).start()
        server.serve_forever()
    except KeyboardInterrupt:
        print("停了。")
    finally:
        server.server_close()
        work.close()
    return 0
