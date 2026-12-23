"""A whole package checked from the page of `pac serve` (docs/serve-check.md): the same as `pac check` says, and nothing when it did not finish."""
import errno
import json
import os
import shutil
import threading
import time
from dataclasses import asdict
from pathlib import Path

import pytest
from test_serve import ask, put, wait

from pac import engine, wholes
from pac.core import Item
from pac.engine import check_assembly
from pac.geom import digest
from pac.serve import Server, Work

STEP14 = Path(__file__).parent.parent / "fixtures" / "walle_step14"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    with pytest.MonkeyPatch.context() as m:
        m.setenv("PAC_HOME", str(tmp_path_factory.mktemp("home")))
        work = Work(tmp_path_factory.mktemp("wholes") / "work", readers=2)
        s = Server(work)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        yield s
        s.shutdown()
        s.server_close()
        work.close()


def said():
    out = json.loads((STEP14 / "assembly.json").read_text("utf-8"))
    for p in out["parts"].values():
        p["sha256"] = digest(STEP14 / p["file"])
    return out


def post(server, path, body):
    return ask(server, "POST", path, json.dumps(body).encode())


def add(server, assembly, **more):
    return post(server, "/api/assemblies", {"assembly": json.dumps(assembly, ensure_ascii=False), **more})


@pytest.fixture(scope="module")
def there(server):
    for p in said()["parts"].values():
        assert wait(server, put(server, "a.step", (STEP14 / p["file"]).read_bytes()))["status"] == "done"
    return server


def bare(report):
    """Without who asked and when."""
    return {k: v for k, v in report.items() if k not in ("report_id", "run", "image_sha256", "images", "summary_zh", "store_problem", "files")} | {
        "items": [{k: v for k, v in i.items() if k != "images"} for i in report["items"]]}


def test_it_finds_what_the_command_line_finds(there, tmp_path):
    status, about = add(there, said())
    assert status == 200 and about["result"] is None and about["job"] is None
    status, job = post(there, f"/api/assemblies/{about['key']}/check", {})
    assert status == 202 and job["kind"] == "assembly" and job["status"] == "queued"
    assert post(there, f"/api/assemblies/{about['key']}/check", {})[1]["id"] == job["id"]       # asked twice is once
    seen = set()
    while job["status"] in ("queued", "running"):
        if "at" in job:
            seen.add((job["at"], job["of"]))
        time.sleep(0.02)
        job = ask(there, "GET", f"/api/jobs/{job['id']}")[1]
    assert job["status"] == "done", job
    assert seen and all(1 <= a <= n for a, n in seen)

    found = ask(there, "GET", f"/api/assemblies/{about['key']}")[1]["result"]
    status, got = ask(there, "GET", f"/api/reports/{found['report_id']}")
    assert status == 200 and got["assembly"] == said() and got["checked_at"] == found["checked_at"]
    assert got["boxes"].keys() == said()["parts"].keys() and all(a < b for low, high in got["boxes"].values() for a, b in zip(low, high))
    package = tmp_path / "package"
    package.mkdir()
    for f in STEP14.glob("*.step"):
        (package / f.name).write_bytes(f.read_bytes())
    (package / "assembly.json").write_text(json.dumps(said(), ensure_ascii=False), "utf-8")
    same = check_assembly(package, images=False, store=False)
    assert bare(got["report"]) == bare(json.loads(Path(same["files"]["report"]).read_text("utf-8")))
    assert str(there.work.folder) not in json.dumps(got)
    assert not list(there.work.folder.glob(".whole-*"))
    assert post(there, f"/api/assemblies/{about['key']}/check", {})[1]["status"] == "done"       # what is known is not done again


def test_only_what_is_said_beside_the_models_is_worked_out_again(there, tmp_path, monkeypatch):
    """It is quick, and word for word what it would be from the start."""
    first = add(there, said())[1]
    wait(there, post(there, f"/api/assemblies/{first['key']}/check", {})[1])
    told = said()
    told["not_drawn"] = {"by": "person", "parts": {n: p["sha256"] for n, p in told["parts"].items()}, "items": [{"kind": "wire", "label": "肩线", "at": [next(iter(told["parts"]))]}]}
    second = add(there, told)[1]
    assert second["key"] != first["key"]
    job = wait(there, post(there, f"/api/assemblies/{second['key']}/check", {})[1])
    assert job["status"] == "done" and "at" not in job
    result = ask(there, "GET", f"/api/assemblies/{second['key']}")[1]["result"]
    got = ask(there, "GET", f"/api/reports/{result['report_id']}")[1]["report"]
    root = tmp_path / "p"
    shutil.copytree(STEP14, root)
    (root / "assembly.json").write_text(json.dumps(told, ensure_ascii=False), encoding="utf-8")
    fresh = check_assembly(root, images=False, store=False)
    assert got["report_id"] == fresh["report_id"] and any(i["check"] == "not_drawn" for i in got["items"])
    monkeypatch.setattr(engine, "check_parts", lambda *a, **k: pytest.fail("looked at the models again"))
    kept = there.work.wholes.found / f"{there.work.wholes._models(second['key'])}.json"
    assert check_assembly(root, images=False, store=False, known=kept)["report_id"] == fresh["report_id"]


@pytest.mark.parametrize("bad_first", [False, True])
def test_a_file_that_is_not_as_it_was_is_not_answered_from_memory(there, bad_first):
    """Nor is what could not be checked kept until somebody changes the package."""
    def checked(told):
        about = add(there, told)[1]
        assert wait(there, post(there, f"/api/assemblies/{about['key']}/check", {})[1])["status"] == "done"
        result = ask(there, "GET", f"/api/assemblies/{about['key']}")[1]["result"]
        return ask(there, "GET", f"/api/reports/{result['report_id']}")[1]["report"]
    first, second = (said() | {"name": f"坏过 {bad_first}"} for _ in range(2))
    second["not_drawn"] = {"by": "person", "parts": {n: p["sha256"] for n, p in second["parts"].items()}, "items": []}
    add(there, first)
    name, part = next(iter(first["parts"].items()))
    f = there.work.wholes.files / f"{part['sha256']}.step"
    good = f.read_bytes()
    try:
        for n, told in enumerate((first, second)):
            bad = bad_first == (n == 0)
            f.write_bytes(good[: len(good) // 2] if bad else good)
            got = checked(told)
            on_it = [i["status"] for i in got["items"] if f"parts.{name}" in i["depends_on"] and i["check"] != "not_drawn"]
            assert got["inputs"][name]["usable"] is not bad and on_it and ("pass" in on_it) is not bad
    finally:
        f.write_bytes(good)


def test_what_was_kept_and_is_broken_is_found_again(tmp_path):
    f, of = tmp_path / "k.json", {"step": None, "parts": {"a": "1"}}
    row = asdict(Item("1.path", "1", "", "pass", ""))
    for kept in ([1], None, {}, [], "", {"of": of}, {"of": of, "items": []}, {"of": of, "items": [{"id": "x"}]}, {"of": of, "items": [row | {"status": "ok"}]},
                 {"of": of | {"step": "1"}, "items": [row]}, {"of": of | {"parts": {"a": "2"}}, "items": [row]}):
        f.write_text(json.dumps(kept))
        assert engine._recall(f, of) is None
    f.write_text("{")
    assert engine._recall(f, of) is None
    f.write_text(json.dumps({"of": of, "items": [row]}))
    assert engine._recall(f, of) == [Item("1.path", "1", "", "pass", "")]


def test_that_it_cannot_be_kept_does_not_matter(tmp_path):
    assert check_assembly(STEP14, out_dir=tmp_path / "out", images=False, store=False, known=tmp_path / "gone" / "k.json")["items"]


def test_what_is_left_of_a_stopped_one_does_not_stop_the_next_start(tmp_path):
    left = tmp_path / "found" / ".pac-x"
    left.mkdir(parents=True)
    os.utime(left, (0, 0))
    wholes.Wholes(tmp_path).close()
    assert not left.exists()


def test_another_engine_has_to_find_it_again(there, monkeypatch):
    about = add(there, said())[1]
    wait(there, post(there, f"/api/assemblies/{about['key']}/check", {})[1])
    monkeypatch.setattr(wholes, "ENGINE", "another")
    assert ask(there, "GET", f"/api/assemblies/{about['key']}")[1]["result"] is None
    assert ask(there, "GET", "/api/reports/r-" + "0" * 16)[0] == 404


def test_one_that_was_stopped_has_no_report(there):
    about = add(there, said() | {"name": "停"})[1]
    job = post(there, f"/api/assemblies/{about['key']}/check", {})[1]
    while job["status"] == "queued":
        time.sleep(0.02)
        job = ask(there, "GET", f"/api/jobs/{job['id']}")[1]
    assert post(there, f"/api/jobs/{job['id']}/cancel", {})[1]["status"] == "cancelled"
    after = add(there, said() | {"name": "停"})[1]
    assert after["result"] is None and after["job"] is None
    other = add(there, said() | {"name": "停以后"})[1]         # and the next one is still looked at
    assert wait(there, post(there, f"/api/assemblies/{other['key']}/check", {})[1])["status"] == "done"
    assert ask(there, "GET", f"/api/assemblies/{about['key']}")[1]["result"] is None


@pytest.mark.parametrize("limit,crash,text", [(0.0, None, "还没查完"), (60.0, ChildProcessError(), "崩了")])
def test_no_answer_is_no_report(there, monkeypatch, limit, crash, text):
    work = there.work.wholes
    monkeypatch.setattr(work, "limit", limit)
    if crash:
        monkeypatch.setattr(work.reader, "ask", lambda *a: (_ for _ in ()).throw(crash))
    about = add(there, said() | {"name": text})[1]
    job = wait(there, post(there, f"/api/assemblies/{about['key']}/check", {})[1])
    assert job["status"] == "failed" and text in job["error"]
    assert ask(there, "GET", f"/api/assemblies/{about['key']}")[1]["result"] is None


def test_what_a_person_says_at_the_page_is_written_into_the_package(there):
    first = said()
    about = add(there, first, agreed='{"a": 1}')[1]
    assert about["not_drawn"] == {} and about["parts"].keys() == first["parts"].keys()
    a, b = list(first["parts"])[:2]
    items = [{"kind": "wire", "label": "肩线", "at": [a, b]}]
    status, new = post(there, f"/api/assemblies/{about['key']}/not_drawn", {"items": items})
    assert status == 200 and new["key"] != about["key"] and new["result"] is None
    now = json.loads((there.work.wholes.folder / new["key"] / "assembly.json").read_text("utf-8"))
    assert now.pop("not_drawn") == {"by": "person", "parts": {n: p["sha256"] for n, p in first["parts"].items()}, "items": items}
    assert now == first and (there.work.wholes.folder / new["key"] / "baseline.json").read_text() == '{"a": 1}'
    assert new["not_drawn"]["items"] == items and new["not_drawn"]["by"] == "person"
    assert ask(there, "GET", f"/api/assemblies/{about['key']}")[1]["not_drawn"] == {}          # that one stays as it was
    again = post(there, f"/api/assemblies/{new['key']}/not_drawn", {"items": []})[1]
    assert again["not_drawn"]["items"] == []


@pytest.mark.parametrize("items", [None, {}, [1], [{"kind": "wire", "label": "线"}], [{"kind": "wire", "label": "线", "at": ["nobody"]}], [{"kind": "other", "label": "它", "at": ["palm"]}]])
def test_what_is_said_wrongly_at_the_page_is_refused(there, items):
    key = add(there, said())[1]["key"]
    status, body = post(there, f"/api/assemblies/{key}/not_drawn", {"items": items})
    assert status == 400 and "not_drawn" in body["error"]
    assert post(there, f"/api/assemblies/{'0' * 64}/not_drawn", {"items": []})[0] == 404


def test_the_first_format_has_no_place_for_it(there):
    old = add(there, said() | {"schema": "pac.assembly/1"})[1]
    assert old["not_drawn"] is None and "pac.assembly/2" in old["not_drawn_why"] and add(there, said())[1]["not_drawn_why"] is None       # and how to get one
    assert post(there, f"/api/assemblies/{old['key']}/not_drawn", {"items": []})[0] == 400
    assert add(there, said() | {"not_drawn": {"by": "nobody"}})[1]["not_drawn"] == {}


def test_what_is_wrong_in_it_is_said(there):
    about = add(there, said() | {"steps": [{"id": "1", "action": "fly"}]})[1]
    job = wait(there, post(there, f"/api/assemblies/{about['key']}/check", {})[1])
    assert job["status"] == "failed" and job["error"].startswith("装配包写错了")
    assert str(there.work.folder) not in job["error"]


def test_what_is_wrong_is_said_in_chinese():
    assert wholes._wrong(ValueError("parts.extra: no step installs it, so nothing would be checked against it")) == "装配包写错了：零件 extra 没有哪一步装它，要么写上装它的那一步，要么从零件表里去掉"
    assert wholes._wrong(ValueError("steps[1].fits: unknown fit")) == "装配包写错了，在 steps[1].fits。用 pac check 查这个包，会说错在哪"
    assert wholes._wrong(ValueError("a.step 引用了别的文件")) == "装配包写错了：a.step 引用了别的文件"
    assert wholes._wrong(ValueError("steps[3]: unknown part '底座'")) == "装配包写错了，在 steps[3]。用 pac check 查这个包，会说错在哪"
    assert wholes._wrong(ValueError("steps[2]: 底座 is drawn as it is, so its holes are in the model")).startswith("装配包写错了，在 steps[2]。")
    assert wholes._wrong(ValueError("motor shaft.step 引用了别的文件，导出时选「单个文件」")) == "装配包写错了：motor shaft.step 引用了别的文件，导出时选「单个文件」"
    assert wholes._wrong(ValueError("wires 要写成一列线，每根是 {id, length, points}")) == "装配包写错了：wires 要写成一列线，每根是 {id, length, points}"
    assert wholes._wrong(ValueError("step 3: comes after 4")) == "装配包写错了，在步骤 3。用 pac check 查这个包，会说错在哪"
    assert wholes._wrong(ValueError("steps: x and y are never joined")) == "装配包写错了，在 steps。用 pac check 查这个包，会说错在哪"


@pytest.mark.parametrize("name", ["../a.step", "/a.step", "C:\\a.step", "C:a.step", "a/../../b.step", "a\\b.step", "a.txt", "", "assembly.json", "a\x00.step", "a./b.step", "NUL.step", "sub/con.step", "com1.x.step", "aux/b.step", 5])
def test_a_file_stays_in_the_package(there, name):
    one = said()
    next(iter(one["parts"].values()))["file"] = name
    status, got = add(there, one)
    assert status == 400 and set(got) == {"error"}


def test_two_parts_do_not_share_a_file(there):
    one = said()
    a, b = list(one["parts"].values())[:2]
    b["file"] = a["file"].upper().replace(".STEP", ".step")
    assert add(there, one)[0] == 400


def test_a_file_that_is_not_here_is_named(there):
    one = said()
    next(iter(one["parts"].values()))["sha256"] = "0" * 64
    status, got = add(there, one)
    assert status == 409 and got["parts"] == ["0" * 64]


@pytest.mark.parametrize("body", [{"assembly": {}}, {"assembly": "{"}, {"assembly": "[]"}, {"assembly": "{}"}, {"assembly": '{"parts": {}}'}, {"assembly": '{"parts": {"a": 1}}'}, {"agreed": "{}"}])
def test_what_is_not_a_package_is_refused(there, body):
    assert post(there, "/api/assemblies", body)[0] == 400


@pytest.mark.parametrize("agreed", [5, "{", "[]"])
def test_what_was_agreed_is_read_too(there, agreed):
    assert add(there, said(), agreed=agreed)[0] == 400


def test_what_was_agreed_makes_it_another_one(there):
    assert add(there, said(), agreed='{"schema": "x"}')[1]["key"] != add(there, said())[1]["key"]


@pytest.mark.parametrize("method,path", [("POST", "/api/assemblies"), ("POST", "/api/assemblies/" + "0" * 64 + "/check"), ("GET", "/api/assemblies/" + "0" * 64), ("GET", "/api/reports/r-" + "0" * 16)])
def test_only_with_the_key(there, method, path):
    assert ask(there, method, path, b"{}" if method == "POST" else None, X_Pac_Key=None)[0] == 401
    assert path == "/api/assemblies" or ask(there, method, path, b"{}" if method == "POST" else None)[0] == 404


def test_the_next_one_is_still_looked_at_when_there_was_no_room(tmp_path, monkeypatch):
    monkeypatch.setenv("PAC_HOME", str(tmp_path / "home"))
    (tmp_path / "work" / "files").mkdir(parents=True)
    for p in said()["parts"].values():
        (tmp_path / "work" / "files" / f"{p['sha256']}.step").write_bytes((STEP14 / p["file"]).read_bytes())
    w = wholes.Wholes(tmp_path / "work")
    real, full = wholes.tempfile.mkdtemp, [True]

    def mkdtemp(*a, **k):
        if full and k.get("prefix") == ".whole-":
            full.clear()
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(*a, **k)
    monkeypatch.setattr(wholes.tempfile, "mkdtemp", mkdtemp)

    def end(name):
        job = w.ask(w.add(json.dumps(said() | {"name": name}), None)["key"])
        until = time.monotonic() + 60
        while job["status"] in ("queued", "running") and time.monotonic() < until:
            time.sleep(0.1)
            job = w.job(job["id"])
        return job["status"]
    try:
        assert end("a") == "failed"
        assert end("b") == "done"
    finally:
        w.close()


def test_stopped_in_the_last_moment_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setenv("PAC_HOME", str(tmp_path / "home"))
    (tmp_path / "work" / "files").mkdir(parents=True)
    for p in said()["parts"].values():
        (tmp_path / "work" / "files" / f"{p['sha256']}.step").write_bytes((STEP14 / p["file"]).read_bytes())
    w = wholes.Wholes(tmp_path / "work")
    key = w.add(json.dumps(said()), None)["key"]

    def answers(*a):                # it is through, and only then somebody presses the button
        w.cancel(next(iter(w.jobs)))
        return {"report_id": "r-1", "run": {"checked_at": ""}, "counts": {}}
    monkeypatch.setattr(w.reader, "ask", answers)
    try:
        job = w.ask(key)
        until = time.monotonic() + 10
        while (w.scratch or w.waiting or w.job(job["id"])["status"] in ("queued", "running")) and time.monotonic() < until:
            time.sleep(0.05)
        assert w.job(job["id"])["status"] == "cancelled" and w.about(key)["result"] is None
    finally:
        w.close()
