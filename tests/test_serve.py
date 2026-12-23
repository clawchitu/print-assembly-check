"""`pac serve` (docs/serve.md): who gets in, what comes back, and that a bad file only spoils itself."""
import http.client
import io
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build123d as bd
import numpy as np
import pytest

from pac import reading, serve
from pac.geom import digest
from pac.reading import Reader, mesh
from pac.serve import Server, Work

ROOT = Path(__file__).parent.parent
ARM = ROOT / "fixtures" / "walle_arm_new"
PIN = ROOT / "fixtures" / "walle_step14" / "pin_al.step"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    work = Work(tmp_path_factory.mktemp("serve") / "work", readers=2)
    s = Server(work)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()
    work.close()


def ask(server, method, path, body=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=60)
    c.request(method, path, body, {k: v for k, v in ({"X-Pac-Key": server.key} | {k.replace("_", "-"): v for k, v in headers.items()}).items() if v is not None})
    r = c.getresponse()
    data = r.read()
    return r.status, json.loads(data) if r.headers["Content-Type"].startswith("application/json") else data


def put(server, name, data):
    status, job = ask(server, "POST", f"/api/parts?name={name}", data)
    assert status == 202, job
    return job


def wait(server, job, seconds=60):
    until = time.monotonic() + seconds
    while job["status"] in ("queued", "running"):
        assert time.monotonic() < until, job
        time.sleep(0.05)
        job = ask(server, "GET", f"/api/jobs/{job['id']}")[1]
    return job


# who gets in

API = [("GET", "/api/state"), ("GET", "/api/jobs/" + "0" * 16), ("GET", "/api/parts/" + "0" * 64), ("GET", "/api/parts/" + "0" * 64 + "/mesh.glb"),
       ("POST", "/api/parts?name=a.step"), ("POST", "/api/benches"), ("GET", "/anything")]


@pytest.mark.parametrize("method,path", API)
@pytest.mark.parametrize("key", [None, "", "wrong", "é"])
def test_without_the_key_nothing_is_answered(server, method, path, key):
    before = set(server.work.folder.rglob("*"))
    status, said = ask(server, method, path, b"x" if method == "POST" else None, X_Pac_Key=key)
    assert status == 401 and set(said) == {"error"}
    assert set(server.work.folder.rglob("*")) == before


def test_the_page_without_the_key_has_nothing_in_it(server):
    status, page = ask(server, "GET", "/", X_Pac_Key=None)
    assert status == 200 and page == serve.PAGE.read_bytes() and server.key.encode() not in page


def test_it_is_always_at_the_same_port(tmp_path, monkeypatch):
    with socket.socket() as s:                  # any that is free now, not the real one: somebody may be using it
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(serve, "PORT", s.getsockname()[1])
    work = Work(tmp_path / "work", readers=1)
    first = second = None
    try:
        first = serve.listen(work, None)
        assert (first.port, first.moved, first.server_address[0]) == (serve.PORT, False, "127.0.0.1")
        second = serve.listen(work, None)       # taken: another one, and the page is told
        assert second.port != serve.PORT and second.moved and second.server_address[0] == "127.0.0.1"
        with pytest.raises(OSError):
            serve.listen(work, serve.PORT)      # asked for by name: not another one behind their back
        threading.Thread(target=second.serve_forever, daemon=True).start()
        assert ask(second, "GET", "/api/state")[1]["moved"] is True
        # everybody knows the port now: who gets in does not hang on it, and the other port is another page
        for headers in ({"Host": f"evil.example:{second.port}"}, {"Origin": "http://evil.example"}, {"Origin": f"http://127.0.0.1:{first.port}"}):
            assert ask(second, "GET", "/api/state", **headers)[0] == 403
            assert ask(second, "POST", "/api/benches", b"{}", **headers)[0] == 403
        second.shutdown()
    finally:
        for s in (first, second):
            if s:
                s.server_close()
        work.close()


def test_a_bench_comes_back_with_its_files(server):
    data = PIN.read_bytes()
    sha = wait(server, put(server, "pin.step", data))["sha256"]
    bench = {"schema": "pac.bench/1", "说": "什么都行"}
    status, got = ask(server, "POST", "/api/benches", json.dumps({"bench": bench, "files": [sha, sha]}))
    assert status == 200
    with zipfile.ZipFile(io.BytesIO(got)) as z:
        assert sorted(z.namelist()) == ["bench.json", f"parts/{sha}.step"]
        assert json.loads(z.read("bench.json")) == bench and z.read(f"parts/{sha}.step") == data


@pytest.mark.parametrize("body,status", [({"bench": {}, "files": ["0" * 64]}, 409), ({"bench": {}, "files": []}, 400), ({"bench": {}, "files": ["../../x"]}, 400),
                                         ({"bench": [], "files": ["0" * 64]}, 400), ({"bench": {}}, 400), ({"files": ["0" * 64]}, 400), ({"bench": {}, "files": ["0" * 64], "x": 1}, 400)])
def test_a_bench_that_cannot_be_written(server, body, status):
    assert ask(server, "POST", "/api/benches", json.dumps(body))[0] == status


def test_only_this_computer_can_connect(server):
    assert server.server_address[0] == "127.0.0.1"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))             # sends nothing; says which address others would see
        except OSError:
            pytest.skip("this computer is in no network")
        outside = s.getsockname()[0]
    if outside.startswith("127."):
        pytest.skip("this computer is in no network")
    with pytest.raises(OSError):
        socket.create_connection((outside, server.port), timeout=3).close()


@pytest.mark.parametrize("host", ["evil.example", "evil.example:{port}", "127.0.0.1", "127.0.0.1:1", ""])
def test_a_name_that_leads_here_is_refused(server, host):
    assert ask(server, "GET", "/api/state", Host=host.format(port=server.port))[0] == 403
    assert ask(server, "GET", "/", Host=host.format(port=server.port))[0] == 403


def test_a_page_of_somebody_else_is_refused(server):
    assert ask(server, "GET", "/api/state", Origin="http://evil.example")[0] == 403
    assert ask(server, "GET", "/api/state", Origin="null")[0] == 403
    assert ask(server, "GET", "/api/state", Origin=f"http://127.0.0.1:{server.port}")[0] == 200
    assert ask(server, "OPTIONS", "/api/parts", Origin="http://evil.example")[0] == 501         # so no browser goes on to send it


def test_the_key_is_a_new_one_each_time(server, tmp_path):
    work = Work(tmp_path, readers=0)
    with Server(work) as other:
        assert other.key != server.key and len(other.key) >= 43
        assert re.fullmatch(r"http://127\.0\.0\.1:\d+/#key=[\w-]+", other.address)


# only its own folder

@pytest.mark.parametrize("name", ["../../../evil.step", "/etc/evil.step", "..%2f..%2fevil.step", "a%00b.step"])
def test_a_name_is_never_a_path(server, name):
    root = server.work.folder.parent
    job = wait(server, put(server, name, PIN.read_bytes()))
    assert job["status"] == "done" and job["sha256"] == digest(PIN)
    assert not [p for p in root.rglob("*") if "evil" in p.name]
    assert {p.parent.name for p in root.rglob("*") if p.is_file()} == {"files", "parts"}


@pytest.mark.parametrize("path", ["/api/parts/../../files", "/api/parts/%2e%2e%2f%2e%2e", "/etc/passwd", "//etc/passwd", "/serve.py", "/api/parts/" + "A" * 64])
def test_no_request_can_say_a_path(server, path):
    assert ask(server, "GET", path)[0] == 404


@pytest.mark.skipif(os.name == "nt", reason="no such rights")
def test_others_on_this_computer_cannot_look_into_the_folder(server):
    for d in ("files", "parts"):
        assert (server.work.folder / d).stat().st_mode & 0o077 == 0


# what comes in

def test_what_is_not_a_step_file_is_refused_at_the_door(server):
    assert ask(server, "POST", "/api/parts?name=a.stl", b"x")[0] == 415
    assert ask(server, "POST", "/api/parts", b"x")[0] == 415
    assert ask(server, "POST", "/api/parts?name=a.step", b"")[0] == 413
    assert ask(server, "POST", "/api/parts?name=a.step", None, Content_Length=str(serve.MAX_BYTES + 1))[0] == 413
    assert ask(server, "POST", "/api/parts?name=a.step", None, Content_Length="-1")[0] == 411


def test_a_file_that_breaks_off_leaves_nothing(server):
    before = set(server.work.folder.rglob("*"))
    with socket.create_connection(("127.0.0.1", server.port)) as s:
        s.sendall(f"POST /api/parts?name=a.step HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nX-Pac-Key: {server.key}\r\nContent-Length: 100\r\n\r\nabc".encode())
        s.shutdown(socket.SHUT_WR)
        assert b" 400 " in s.recv(100)
    assert set(server.work.folder.rglob("*")) == before


def test_too_many_waiting(tmp_path, monkeypatch):
    monkeypatch.setattr(serve, "MAX_WAITING", 1)
    work = Work(tmp_path, readers=0)                # nobody reads
    work.add("a.step", lambda piece: piece(b"a"))
    with pytest.raises(serve.Refused, match="排队"):
        work.add("b.step", lambda piece: piece(b"b"))


# what comes back

def test_three_parts_of_the_arm_within_ten_seconds(server):
    t = time.monotonic()
    jobs = [put(server, f"{n}.step", (ARM / f"{n}.step").read_bytes()) for n in ("upper_arm", "forearm", "palm")]
    for n, job in zip(("upper_arm", "forearm", "palm"), jobs):
        job = wait(server, job)
        part = ask(server, "GET", f"/api/parts/{job['sha256']}")[1]
        glb = ask(server, "GET", f"/api/parts/{job['sha256']}/mesh.glb")[1]
        assert job["status"] == "done" and job["name"] == f"{n}.step" and part["usable"] and part["problem"] is None
        assert part["features"]["sha256"] == part["sha256"] == digest(ARM / f"{n}.step")
        assert glb[:4] == b"glTF" and len(part["mesh"]["faces"]) == part["features"]["faces"]
    assert time.monotonic() - t < 10


def test_a_file_that_is_no_model_says_so_and_the_next_one_is_read(server):
    job = wait(server, put(server, "a.step", b"nothing"))
    part = ask(server, "GET", f"/api/parts/{job['sha256']}")[1]
    assert job["status"] == "done" and not part["usable"] and part["problem"] == reading.WORDS["no valid solids"]
    assert part["features"] is None and part["mesh"] is None
    assert ask(server, "GET", f"/api/parts/{job['sha256']}/mesh.glb")[0] == 404
    assert wait(server, put(server, "pin.step", PIN.read_bytes()))["status"] == "done"


def test_a_part_that_runs_through_itself_is_drawn_but_not_used(tmp_path):
    line = bd.Polyline((0, 0), (10, 10), (10, 0), (0, 10), close=True)
    solid = bd.Solid.extrude(bd.Face(bd.Wire(line.edges())), (0, 0, 5))
    bd.export_step(solid, str(tmp_path / "x.step"))
    part, _ = reading.read(tmp_path / "x.step", digest(tmp_path / "x.step"))
    assert not part["usable"] and part["problem"] in reading.WORDS.values() and part["features"] is None


def test_the_same_file_is_read_once(server):
    first = wait(server, put(server, "one.step", PIN.read_bytes()))
    again = put(server, "two.step", PIN.read_bytes())
    assert again["status"] == "done" and again["sha256"] == first["sha256"] and again["name"] == "two.step"


def test_a_result_of_another_engine_does_not_count(server):
    sha = wait(server, put(server, "pin.step", PIN.read_bytes()))["sha256"]
    file = server.work.folder / "parts" / f"{sha}.json"
    kept = file.read_bytes()
    file.write_text(json.dumps(json.loads(kept) | {"engine": "0.0.0"}))
    assert ask(server, "GET", f"/api/parts/{sha}")[0] == 404
    assert put(server, "pin.step", PIN.read_bytes())["status"] != "done"


def test_a_file_that_hangs_or_crashes_the_kernel_only_spoils_itself(tmp_path):
    reader = Reader()
    try:
        with pytest.raises(TimeoutError):
            reader.read(PIN, digest(PIN), 0.0)
        assert reader.process is None
        reader.start()
        threading.Timer(0.1, reader.process.kill).start()       # it still loads the kernel then
        with pytest.raises(ChildProcessError):
            reader.read(PIN, digest(PIN), 60)
        assert reader.read(PIN, digest(PIN), 60)[0]["usable"]
    finally:
        reader.stop()


def test_the_triangles_of_a_face_lie_on_it():
    part = bd.Box(20, 20, 5) - bd.Cylinder(2, 5)
    glb, about = mesh(part)
    n, = struct.unpack_from("<I", glb, 12)
    doc = json.loads(glb[20:20 + n])
    at, tri = doc["accessors"]
    pos = np.frombuffer(glb, "<f4", at["count"] * 3, 28 + n).reshape(-1, 3)
    idx = np.frombuffer(glb, "<u4", tri["count"], 28 + n + doc["bufferViews"][1]["byteOffset"]).reshape(-1, 3)
    assert about["triangles"] == len(idx) == sum(k for _, k in about["faces"])
    for face, (first, count) in zip(part.faces(), about["faces"]):
        corners = pos[idx[first:first + count]].reshape(-1, 3)
        assert count and max(face.distance_to(tuple(map(float, c))) for c in corners) < 1e-3
    a, b, c = (pos[idx[:, k]].astype(float) for k in range(3))
    assert np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6 == pytest.approx(part.volume, rel=0.01)      # closed, and outwards


def test_the_document_names_every_field(server):
    text = re.sub(r"```.*?```", "", (ROOT / "docs/serve.md").read_text(encoding="utf-8"), flags=re.S)
    named = set(re.findall(r"\w+", " ".join(re.findall(r"`([^`]+)`", text))))
    job = wait(server, put(server, "pin.step", PIN.read_bytes()))
    part = ask(server, "GET", f"/api/parts/{job['sha256']}")[1]
    assert set(job) | set(part) | set(part["mesh"]) | set(ask(server, "GET", "/api/state")[1]) <= named


# it ends as it should

def test_a_reader_is_ended_while_it_is_just_being_started(monkeypatch):
    """Ctrl-C right after `pac serve` came up: there was an error about a process that had not been started yet."""
    reader, process = Reader(), reading.mp.get_context("spawn").Process
    begun, go, real = threading.Event(), threading.Event(), process.start

    def slow(self):
        begun.set()
        go.wait(10)
        real(self)
    monkeypatch.setattr(process, "start", slow)
    with ThreadPoolExecutor(2) as pool:
        up = pool.submit(reader.start)
        assert begun.wait(10)
        down = pool.submit(reader.interrupt)
        time.sleep(0.2)
        go.set()
        up.result(20), down.result(20)
    try:
        reader.process.join(20)
        assert reader.process.exitcode not in (None, 0)
    finally:
        reader.stop()


@pytest.mark.skipif(os.name == "nt", reason="no such signals")
def test_a_reader_that_nobody_is_left_to_stop_ends_by_itself():
    reader = Reader()
    reader.start()
    try:
        assert reader.pipe.recv() == "ready"
        reader.pipe.send(("part", (Path("/dev/zero"), "0" * 64), -4))           # never ends; one second is left
        reader.process.join(20)
        assert reader.process.exitcode == -signal.SIGALRM
    finally:
        reader.stop()


@pytest.mark.skipif(os.name == "nt", reason="no such signals")
@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGINT])
def test_stopping_it_while_it_reads_leaves_no_process(tmp_path, how):
    p = subprocess.Popen([sys.executable, "-m", "pac.cli", "serve", "--no-open", "--port", "0", "--dir", str(tmp_path / "w")], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        port, key = next(m for m in (re.search(r":(\d+)/(?:assemble)?#key=(\S+)", line) for line in p.stdout) if m).groups()
        big = tmp_path / "big.step"                             # some seconds of work
        bd.export_step(bd.Box(200, 200, 5) - bd.GridLocations(9, 9, 20, 20) * bd.Cylinder(2, 5), str(big))
        c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=30)
        c.request("POST", "/api/parts?name=big.step", big.read_bytes(), {"X-Pac-Key": key})
        job = json.loads(c.getresponse().read())
        while job["status"] == "queued":
            time.sleep(0.05)
            c.request("GET", f"/api/jobs/{job['id']}", headers={"X-Pac-Key": key})
            job = json.loads(c.getresponse().read())
        assert job["status"] == "running"
        p.send_signal(how)
        out, err = p.communicate(timeout=20)
        assert p.returncode == 0 and "停了" in out and "Traceback" not in err, err
        until = time.monotonic() + 10
        while time.monotonic() < until:
            try:
                os.killpg(p.pid, 0)
            except (ProcessLookupError, PermissionError):
                return
            time.sleep(0.1)
        pytest.fail("a process was left")
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def test_many_questions_at_once_are_all_answered(server):
    with ThreadPoolExecutor(60) as pool:
        assert [s for s, _ in pool.map(lambda _: ask(server, "GET", "/api/state"), range(300))] == [200] * 300


def test_a_reader_that_cannot_start_is_tried_again(tmp_path, monkeypatch):
    start, failed = Reader.start, []

    def once(self):
        if not failed:
            failed.append(1)
            raise BlockingIOError
        start(self)
    monkeypatch.setattr(Reader, "start", once)
    work = Work(tmp_path, readers=1)
    try:
        job = work.add("pin.step", lambda piece: piece(PIN.read_bytes()))
        until = time.monotonic() + 60
        while work.job(job["id"])["status"] != "done" and time.monotonic() < until:
            time.sleep(0.05)
        assert work.job(job["id"])["status"] == "done"
    finally:
        work.close()


def test_an_address_that_is_none(server):
    with socket.create_connection(("127.0.0.1", server.port)) as s:
        s.sendall(f"GET http://[ HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nX-Pac-Key: {server.key}\r\n\r\n".encode())
        assert b" 400 " in s.recv(100)


def test_what_a_killed_server_left_is_cleared(tmp_path):
    for name, age in (("old", 2 * serve.LEFT_OVER), ("new", 0)):
        (tmp_path / f".in-{name}").mkdir()
        os.utime(tmp_path / f".in-{name}", (time.time() - age,) * 2)
    Work(tmp_path, readers=0).close()
    assert [p.name for p in tmp_path.glob(".in-*")] == [".in-new"]


def test_a_file_that_points_to_other_files_is_not_given_to_the_kernel(tmp_path, monkeypatch):
    """The kernel opens them, by any path on this computer."""
    monkeypatch.setattr("pac.features.features", lambda *a: pytest.fail("it was read"))
    text = PIN.read_text()
    for n, line in enumerate(("#9001=DOCUMENT_FILE('/etc/x.stp','','',#1,'','');", "#9001=( document_file() );",
                              "#9001=DCMFL('/etc/x.stp','','',#1,'','');")):
        f = tmp_path / f"{n}.step"
        f.write_text(text.replace("DATA;", "DATA;\n" + line, 1))
        part, glb = reading.read(f, digest(f))
        assert not part["usable"] and "引用了别的文件" in part["problem"] and glb is None and part["features"] is None
    assert not reading.refers_to_files(PIN.read_bytes())


@pytest.mark.skipif(os.name == "nt", reason="no such rights")
def test_a_folder_that_was_open_to_others_is_closed(tmp_path):
    (tmp_path / "files").mkdir(mode=0o755)
    Work(tmp_path, readers=0).close()
    assert (tmp_path / "files").stat().st_mode & 0o077 == 0


def test_every_reason_the_engine_gives_is_said_in_chinese():
    said = re.findall(r'(?:raise ValueError\(|return |else |if crossed else )"((?:a|no|has|cannot) [^"{}]+)"', (ROOT / "src/pac/geom.py").read_text())
    assert len(said) >= 6 and set(said) - {"a solid"} <= set(reading.WORDS), set(said) - set(reading.WORDS)


def test_another_kernel_is_another_engine(monkeypatch):
    found = [d for n in ("build123d", "cadquery-ocp", "cadquery-ocp-novtk") for d in reading.distributions(name=n)]
    assert len({d.name for d in found}) >= 2, "a package has another name now: then old results pass for new ones"
    names = ["bands.py", "features.py", "geom.py", "holes.py", "reading.py"]
    assert reading.engine(names) == reading.ENGINE
    monkeypatch.setattr(reading, "distributions", lambda name: [type("D", (), {"name": name, "version": "0"})])
    assert reading.engine(names) != reading.ENGINE
