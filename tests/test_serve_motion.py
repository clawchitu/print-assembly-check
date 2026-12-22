"""The page asks about a motion (docs/serve-check.md, 查一段动作)."""
import copy
import json
import threading
import time

import pytest

from pac import checking
from pac.cli import main
from pac.serve import Server, Work
from pac.table import Table, TableError
from synth import box
from test_onestep import said
from test_serve import ask, put, wait

HERE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
UP = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 100]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    s = Server(Work(tmp_path_factory.mktemp("motions") / "work", readers=2))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture(scope="module")
def table(server, tmp_path_factory):
    """A foot with a post, and an arm that turns above it around Z and meets the post at 90° but for its width."""
    import build123d as bd
    d = tmp_path_factory.mktemp("parts")
    foot, arm = box(-5, 5, -5, 30, -10, -1) + box(-2, 2, 20, 24, -10, 8), box(0, 40, -2, 2, 0, 5)
    out = {}
    for n, shape, pose in (("foot", foot.moved(bd.Pos(0, 0, -100)), UP), ("arm", arm, HERE)):
        bd.export_step(shape, str(d / f"{n}.step"))
        job = wait(server, put(server, f"{n}.step", (d / f"{n}.step").read_bytes()))
        out[n] = {"id": n, "file": job["sha256"], "pose": pose, "label": {"foot": "底座", "arm": "臂"}[n]}
    return {"schema": "pac.table/1", "name": "转台", "instances": list(out.values()),
            "steps": [{"id": "1", "action": "state", "installed": ["foot"]}, {"id": "2", "action": "place", "part": "arm"}],
            "joints": [{"id": "turn", "label": "转", "axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}, "base": "foot", "moves": ["arm"], "limits": [-170, 170]}],
            "poses": {"收": {"turn": -60}}}


def go(to, start="收", **more):
    return {"schema": "pac.motion/1", "name": "扫", "start": start, "rows": [{"to": to if isinstance(to, str) else {"turn": to}, "seconds": 2} | more]}


def look(server, table, motion, **more):
    job = wait(server, said(server, {"table": table, "motion": motion} | more, "/api/motions"), 200)
    assert job["status"] == "done", job
    status, out = ask(server, "GET", f"/api/motions/{job['key']}")
    assert (status, out["schema"], out["key"]) == (200, "pac.move/1", job["key"])
    return out["report"]


def item(report, name):
    return next(i for i in report["items"] if i["id"] == f"motion.{name}")


def test_it_says_what_the_command_line_says_of_the_package(server, table, tmp_path, capsys):
    import io
    import zipfile
    report = look(server, table, go(120))
    hit = item(report, "clear")["details"]["hits"][0]
    assert set(hit["parts"]) == {"foot", "arm"} and 78 < hit["angles"]["turn"] < 90
    job = wait(server, said(server, {"table": table}, "/api/packages"), 60)
    zipfile.ZipFile(io.BytesIO(ask(server, "GET", f"/api/packages/{job['key']}.zip")[1])).extractall(tmp_path)
    d = json.loads((tmp_path / "package" / "assembly.json").read_text(encoding="utf-8"))
    assert d["joints"] == table["joints"] and d["poses"] == table["poses"]
    (tmp_path / "m.json").write_text(json.dumps(go(120)), encoding="utf-8")
    capsys.readouterr()
    assert main(["motion", "check", str(tmp_path / "package"), str(tmp_path / "m.json"), "--json"]) == 1
    there = json.loads(capsys.readouterr().out)
    assert [(i["id"], i["status"], i["summary"], i["details"]) for i in there["items"]] == [(i["id"], i["status"], i["summary"], i["details"]) for i in report["items"]]


def test_a_wheel_in_a_hole_is_a_wheel_round_the_axis_of_that_hole(server, tmp_path):
    """Whether or not somebody has said how tight the pin is."""
    import build123d as bd
    from pac.features import features
    from synth import cyl
    rows, first = [], {}
    for n, shape in (("foot", box(-30, 30, -30, 30, 0, 4) - cyl(1.5, -1, 5)), ("arm", box(-3, 25, -3, 3, 4.5, 8) - cyl(1.5, 4, 9)), ("pin", cyl(1.45, 0, 10))):
        bd.export_step(shape, str(tmp_path / f"{n}.step"))
        job = wait(server, put(server, f"{n}.step", (tmp_path / f"{n}.step").read_bytes()))
        rows.append({"id": n, "file": job["sha256"], "pose": HERE})
        first[n] = [f["id"] for f in features(tmp_path / f"{n}.step")["features"] if f["kind"] in ("hole", "shaft")][0]
    gear = {"id": "g", "module": 1.0, "pressure_angle": 20, "addendum_coef": 1.0, "a": {"part": "foot", "teeth": 12, "axis": {"point": [20, 0, 0], "dir": [0, 0, 1]}},
            "b": {"part": "arm", "teeth": 12, "axis_hole": f"arm/{first['arm']}"}}
    insert = {"id": "3", "action": "insert", "part": "pin", "shaft": first["pin"], "way": {"dir": [0, 0, -1]}, "fits": {f"foot/{first['foot']}": "tight", f"arm/{first['arm']}": "slip"}}
    t = {"schema": "pac.table/1", "instances": rows, "gears": [gear], "joints": [{"id": "turn", "axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}, "base": "foot", "moves": ["arm"], "limits": [-90, 90]}],
         "steps": [{"id": "1", "action": "state", "installed": ["foot"]}, {"id": "2", "action": "place", "part": "arm"}, insert]}
    report = look(server, t, go(30, start={"turn": 0}))
    assert item(report, "clear")["status"] == "pass", report["summary_zh"]
    unsaid = t | {"steps": [*t["steps"][:2], {k: v for k, v in insert.items() if k != "fits"}]}
    assert look(server, unsaid, go(30, start={"turn": 0}))["items"] == report["items"]
    wrong = t | {"gears": [gear | {"b": gear["b"] | {"axis_hole": "arm/h99"}}]}
    assert "h99" in said(server, {"table": wrong, "motion": go(30, start={"turn": 0})}, "/api/motions", 400)["error"]


def test_only_what_it_rests_on_makes_it_another_question(server, table):
    def key(t, m):
        return said(server, {"table": t, "motion": m}, "/api/motions")["key"]
    first = key(table, go(60))
    same = copy.deepcopy(table)
    same["poses"] = {"别的名字": {"turn": -60}}
    same["steps"][1]["way"] = {"dir": [0, 0, -1]}
    assert key(same, go(60, start="别的名字")) == first == key(table, go(60, start={"turn": -60}))
    for change in ({"joints": [table["joints"][0] | {"limits": [-90, 90]}]}, {"poses": {"收": {"turn": -50}}},
                   {"instances": [table["instances"][0], table["instances"][1] | {"pose": UP}]}):
        assert key(table | change, go(60)) != first
    assert key(table, go(61)) != first


def test_the_steps_do_not_ask_about_joints(server, table):
    bare = {k: v for k, v in table.items() if k not in ("joints", "poses")}
    steps = [said(server, {"table": t}, "/api/tables", 200)["steps"]["2"]["key"] for t in (table, bare)]
    assert steps[0] == steps[1]


def test_weights_volts_and_wires_reach_the_engine(server, table):
    """An arm of 100 g whose middle is 20 mm from its axis, on its side: 0.2 kg·cm, and at most 0.4."""
    grams, spec = {"value": 100, "source": "measured"}, {"stall_kgcm": {"6": {"value": 9, "source": "measured"}}}
    foot, arm = table["instances"]
    t = table | {"joints": [table["joints"][0] | {"servo": "s"}], "standard_parts": {"s": spec}, "up": [0, 1, 0], "volts": 6,
                 "instances": [foot, arm | {"mass_g": grams}],
                 "wires": [{"id": "w", "label": "线", "length": {"value": 50, "source": "measured"}, "mass_g": {"value": 0.001, "source": "measured"},
                            "points": [{"on": "foot", "at": [0, 0, 20]}, {"on": "arm", "at": [30, 0, 20]}]}]}
    empty = go(0) | {"load": {"grams": 0}}
    report = look(server, t, empty)
    held = item(report, "torque.turn")
    assert held["status"] == "pass" and held["details"]["volts"] == "6" and held["details"]["needs_kgcm"] == pytest.approx(0.2, abs=0.01), held
    assert item(report, "wire.w")["status"] == "pass"

    def key(t):
        return said(server, {"table": t, "motion": empty}, "/api/motions")["key"]
    for change in ({"up": [1, 0, 0]}, {"volts": 7.4}, {"wires": []}, {"instances": [foot, arm | {"density_gcm3": grams}]}):
        assert key(t | change) != key(t)
    # taking them away does not make a step another question
    steps = [said(server, {"table": x}, "/api/tables", 200)["steps"]["2"]["key"] for x in (t, {k: v for k, v in t.items() if k not in ("up", "volts", "wires")} | {"instances": [foot, arm]})]
    assert steps[0] == steps[1]


def test_a_newer_question_ends_the_older_one_and_a_known_one_is_there_at_once(server, table):
    look(server, table, go(30))
    assert said(server, {"table": table, "motion": go(30)}, "/api/motions")["status"] == "done"
    old = said(server, {"table": table, "motion": go(31), "lane": "a"}, "/api/motions")
    new = said(server, {"table": table, "motion": go(32), "lane": "a"}, "/api/motions")
    assert ask(server, "GET", f"/api/jobs/{old['id']}")[1]["status"] == "cancelled"
    assert wait(server, new, 200)["status"] == "done"


def test_one_that_was_not_finished_is_looked_at_again(server, table, monkeypatch):
    monkeypatch.setattr(checking, "PATIENCE", 0.0)
    assert look(server, table, go(33))["complete"] is False
    monkeypatch.undo()
    job = said(server, {"table": table, "motion": go(33)}, "/api/motions")
    assert job["status"] != "done"
    wait(server, job, 200)
    assert look(server, table, go(33))["complete"] is True


@pytest.mark.parametrize("change, motion, words", [
    ({"joints": []}, go(1), "还没设哪里会转"),
    ({"joints": [{"id": "a", "axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}, "base": "foot", "moves": ["nobody"]}]}, go(1), "nobody"),
    ({}, go("没有的"), "没有这个姿势"),
    ({}, None, "motion"),
    ({"joints": 5}, go(1), ""),
    ({"poses": {"收": {"turn": 10 ** 400}}}, go(1), "turn"),
    ({"joints": [{"id": "a", "axis": {"point": [0, 0, 10 ** 400], "dir": [0, 0, 1]}, "base": "foot", "moves": ["arm"]}]}, go(1), "三个数"),
])
def test_what_cannot_be_asked_is_refused_at_the_door(server, table, change, motion, words):
    assert words in said(server, {"table": table | change, "motion": motion}, "/api/motions", 400)["error"]


def test_a_motion_that_is_written_wrong_says_so(server, table):
    job = wait(server, said(server, {"table": table, "motion": go(10, fast=1)}, "/api/motions"), 60)
    assert job["status"] == "failed" and "fast" in job["error"]
    assert wait(server, said(server, {"table": table, "motion": go(10 ** 400)}, "/api/motions"), 60)["status"] == "failed"
