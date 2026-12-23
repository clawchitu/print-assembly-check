"""The assembly page asks about one step (docs/serve-check.md)."""
import copy
import io
import json
import math
import re
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import build123d as bd
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

from laid_out import compare, held_later, laid_out, shape_of
from pac import checking, geom, not_drawn, onestep, reading, route, serve
from pac.checking import Checks
from pac.cli import main
from pac.engine import run_checks
from pac.features import features
from pac.holes import match
from pac.package import load
from pac.report import build_report, report_id, summary_zh
from pac.serve import Server, Work
from pac.table import PartsMissing, Table, TableError
from synth import box, cyl
from test_serve import ask, put, wait

ROOT = Path(__file__).parent.parent
STEP14 = ROOT / "fixtures" / "walle_step14"
HERE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]


def at(x=0, y=0, z=0):
    return [1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z]


def said(server, body, path="/api/checks", status=202):
    got, out = ask(server, "POST", path, json.dumps(body))
    assert got == status, out
    return out


def result(server, table, step, **more):
    job = wait(server, said(server, {"table": table, "step": step} | more), 300)
    assert job["status"] == "done", job.get("error")
    return ask(server, "GET", f"/api/checks/{job['key']}")[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    work = Work(tmp_path_factory.mktemp("onestep") / "work", readers=2)
    s = Server(work)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()
    work.close()


@pytest.fixture(scope="module")
def parts(tmp_path_factory):
    """A plate with a hole of 2, a link with one of 2.2, a pin of 2 x 10: {name: (file, its features)}. Every hole is on its part's z axis."""
    d = tmp_path_factory.mktemp("parts")
    shapes = {"plate": box(-10, 10, -10, 10, 0, 5) - cyl(1, -1, 6), "link": box(-5, 15, -5, 5, 0, 3) - cyl(1.1, -1, 4), "pin": cyl(1, 0, 10),
              "roof": box(-10, 10, -10, 10, 0, 2)}
    out = {}
    for n, shape in shapes.items():
        bd.export_step(shape, str(d / f"{n}.step"), timestamp=onestep.STAMP)
        out[n] = d / f"{n}.step", features(d / f"{n}.step")
    return out


def of(parts, name, kind):
    return next(f["id"] for f in parts[name][1]["features"] if f["kind"] == kind)


@pytest.fixture
def table(parts):
    """The plate, the link on it, the pin through both from above."""
    rows = [{"id": n, "file": parts[n][1]["sha256"], "pose": pose, "label": label, "kind": kind} for n, pose, label, kind in (
        ("plate", at(), "底板", "printed"), ("link", at(z=5), "连杆", "printed"), ("pin", at(z=-2), "销", "standard"))]
    return {"schema": "pac.table/1", "name": "t", "instances": rows, "steps": [
        {"id": "1", "action": "state", "installed": ["plate"]},
        {"id": "2", "action": "place", "part": "link", "way": {"dir": [0, 0, -1]}},
        {"id": "3", "action": "insert", "part": "pin", "shaft": of(parts, "pin", "shaft"), "way": {"dir": [0, 0, -1]}, "hold": ["link"],
         "fits": {f"plate/{of(parts, 'plate', 'hole')}": "tight", f"link/{of(parts, 'link', 'hole')}": "slip"}}]}


@pytest.fixture
def known(parts):
    return {f["sha256"]: {"usable": True, "features": f} for _, f in parts.values()}


@pytest.fixture
def ready(server, parts):
    for path, _ in parts.values():
        assert wait(server, put(server, path.name, path.read_bytes()))["status"] == "done"
    return server


# the same answer as from a written package

@pytest.fixture(scope="module")
def written():
    pkg = load(STEP14)
    return build_report(pkg, run_checks(pkg), None)


def test_parts_that_were_moved_and_brought_back_give_what_the_written_package_gives():
    assert compare(STEP14, []) == 0


def test_the_sample_needs_no_upload_and_gives_what_the_written_package_gives(server, written):
    status, sample = ask(server, "POST", "/api/samples/walle_step14")
    assert status == 202 and len(sample["jobs"]) == 9
    for job in sample["jobs"]:
        assert wait(server, job)["status"] == "done"
    r = result(server, sample["table"], "14")
    assert r["report"]["step_filter"] == "14" and r["missing"] == [] and [h["fit"]["fit"] for h in r["holes"]] == ["tight", "slip", "tight"]
    for action in ("14a", "14b", "14c"):
        assert shape_of(r["report"], action) == shape_of(written, action)
        whole, alone = held_later(shape_of(written, action), shape_of(result(server, sample["table"], action)["report"], action))
        assert alone == whole
    assert ask(server, "POST", "/api/samples/..")[0] == ask(server, "POST", "/api/samples/other")[0] == 404


def test_the_table_of_the_sample_is_the_written_package():
    assert json.loads((STEP14 / "table.json").read_text()) == json.loads(json.dumps(laid_out(STEP14, None)[0]))


def test_the_package_that_is_handed_out_gives_the_same(ready, table, tmp_path):
    job = wait(ready, said(ready, {"table": table}, "/api/packages"))
    assert job["status"] == "done", job
    status, data = ask(ready, "GET", f"/api/packages/{job['key']}.zip")
    assert status == 200
    zipfile.ZipFile(io.BytesIO(data)).extractall(tmp_path)
    pkg = load(tmp_path / "package")
    assert "是猜的" not in build_report(pkg, [], None)["headline"]
    whole, one = build_report(pkg, run_checks(pkg), None), result(ready, table, "3")["report"]
    for action in ("3a", "3b"):
        assert shape_of(whole, action) == shape_of(one, action)
        assert [i["summary"] for i in whole["items"] if i["step"] == action] == [i["summary"] for i in one["items"]if i["step"] == action]


def test_what_is_said_of_things_that_are_not_drawn_goes_along(ready, table, tmp_path):
    """The page knows a part by the file it sent. In the package it is one where it stands; one that has been changed since stays another one."""
    files = {i["id"]: i["file"] for i in table["instances"]}
    for k, (said_of, out) in enumerate(((files, ""), (files | {"link": "0" * 64}, "换了"))):
        full = table | {"not_drawn": {"by": "person", "parts": said_of, "items": []}}
        job = wait(ready, said(ready, {"table": full}, "/api/packages"))
        assert job["status"] == "done", job
        zipfile.ZipFile(io.BytesIO(ask(ready, "GET", f"/api/packages/{job['key']}.zip")[1])).extractall(tmp_path / str(k))
        assert not_drawn.outdated(load(tmp_path / str(k) / "package"))[:2] == out


# what comes back

def test_a_step_that_is_said_in_full(ready, table):
    r = result(ready, table, "3")
    items = {i["id"]: i for i in r["report"]["items"]}
    assert items["3b.path"]["status"] == items["3b.fits"]["status"] == items["3b.holes"]["status"] == "pass", items["3b.holes"]["summary"]
    assert set(r["report"]["inputs"]) == {"plate", "link", "pin"} and r["after"] == ["1", "2"]
    assert r["assembly"]["schema"] == "pac.assembly/2" and set(r["assembly"]["parts"]) == {"plate", "link", "pin"}
    assert r["assembly"]["steps"][-1]["through"] == items["3b.path"]["subject"]["holes"] == [f"{h['instance']}/{h['feature']}" for h in r["holes"]]
    assert [(h["instance"], h["gap_mm"], h["secured"], h["held"]) for h in r["holes"]] == [("link", 0.2, False, True), ("plate", 0.0, True, False)]
    assert r["holes"][0]["suggest"]["fit"] == "slip" and r["holes"][1]["suggest"] is None
    assert report_id(r["report"]) == r["report"]["report_id"]


def test_something_in_the_way_is_said_with_where(ready, table, parts):
    table["instances"].append({"id": "roof", "file": parts["roof"][1]["sha256"], "pose": at(z=9), "label": "顶盖"})
    table["steps"][0]["installed"].append("roof")
    r = result(ready, table, "3")
    path = next(i for i in r["report"]["items"] if i["id"] == "3b.path")
    assert path["status"] == "fail" and path["category"] == "cannot_assemble" and path["where"]["parts"] == ["roof"] and path["anchors"]


def test_without_a_fit_what_does_not_rely_on_it_is_checked(ready, table):
    ref = next(iter(table["steps"][2]["fits"]))
    full = {i["check"]: i for i in result(ready, table, "3")["report"]["items"] if i["step"] == "3b"}
    del table["steps"][2]["fits"][ref]
    r = result(ready, table, "3")
    assert [(m["need"], f"{m['instance']}/{m['feature']}") for m in r["missing"]] == [("fit", ref)]
    items = {i["check"]: i for i in r["report"]["items"] if i["step"] == "3b"}
    assert {k: i["status"] for k, i in items.items() if k in ("pin", "holes", "path")} == {k: "pass" for k in ("pin", "holes", "path")}
    for k in ("fits", "press", "entry", "removal"):
        assert items[k]["status"] == "unchecked" and "没说底板 的孔要多紧" in items[k]["reason"], k
    assert items.keys() == full.keys() and any("没填全" in n for n in r["report"]["notes"])


def test_a_pin_thicker_than_its_hole_is_not_in_the_way_before_somebody_says_the_fit(ready, table, parts, tmp_path):
    bd.export_step(cyl(1.15, 0, 10), str(tmp_path / "thick.step"), timestamp=onestep.STAMP)
    assert wait(ready, put(ready, "thick.step", (tmp_path / "thick.step").read_bytes()))["status"] == "done"
    table["instances"][2]["file"] = geom.digest(tmp_path / "thick.step")
    table["steps"][2] |= {"fits": {}, "shaft": "s1"}
    path = next(i for i in result(ready, table, "3")["report"]["items"] if i["id"] == "3b.path")
    assert path["status"] == "unchecked" and "要多紧" in path["reason"]
    # a hole that no fit makes wide enough
    bd.export_step(cyl(2, 0, 10), str(tmp_path / "far.step"), timestamp=onestep.STAMP)
    assert wait(ready, put(ready, "far.step", (tmp_path / "far.step").read_bytes()))["status"] == "done"
    table["instances"][2]["file"] = geom.digest(tmp_path / "far.step")
    path = next(i for i in result(ready, table, "3")["report"]["items"] if i["id"] == "3b.path")
    assert path["status"] == "fail"


def test_a_threaded_hole_nobody_said_the_fit_of_is_not_in_the_way(ready, table, tmp_path):
    for n, shape in (("block", box(-15, 15, -15, 15, 0, 12) - cyl(2.1, -1, 13)), ("m5", cyl(2.5, 0, 16)), ("tight", box(-15, 15, -15, 15, 0, 12) - cyl(1.5, -1, 13))):
        bd.export_step(shape, str(tmp_path / f"{n}.step"), timestamp=onestep.STAMP)
        assert wait(ready, put(ready, f"{n}.step", (tmp_path / f"{n}.step").read_bytes()))["status"] == "done"
    t = {"schema": "pac.table/1", "instances": [{"id": n, "file": geom.digest(tmp_path / f"{n}.step"), "pose": at(z=z)} for n, z in (("block", 0), ("m5", 2))],
         "steps": [{"id": "1", "action": "state", "installed": ["block"]}, {"id": "2", "action": "insert", "part": "m5", "shaft": "s1", "way": {"dir": [0, 0, -1]}}]}

    def path():
        return next(i for i in result(ready, t, "2")["report"]["items"] if i["check"] == "path")["status"]
    t["steps"][1]["fits"] = {"block/h1": {"fit": "thread", "diameter": 5}}
    assert path() == "pass"
    del t["steps"][1]["fits"]
    assert path() == "unchecked"
    t["steps"][1]["from"] = {"way": "guess"}
    assert path() == "unchecked"
    del t["steps"][1]["from"]
    t["instances"][0]["file"] = geom.digest(tmp_path / "tight.step")            # 3.0: no thread of 5 is cut in that
    assert path() == "fail"


def test_a_hole_the_checks_would_ask_for_is_asked_for_first(ready, table, parts, tmp_path):
    """The screw is 2 wide with a head of 5. Its shank goes through a hole of 4 on the way: far too wide to hold it, and the checks want it named."""
    for n, shape in (("screw", cyl(1, 0, 12) + cyl(2.5, 12, 14)), ("horn", box(-10, 10, -10, 10, 0, 2) - cyl(2.02, -1, 3)),
                     ("slot", box(-10, 10, -10, 10, 0, 2) - cyl(2.02, -1, 3) - box(0, 11, -2.02, 2.02, -1, 3)), ("wide", box(-10, 10, -10, 10, 0, 2) - cyl(3.2, -1, 3))):
        bd.export_step(shape, str(tmp_path / f"{n}.step"), timestamp=onestep.STAMP)
        assert wait(ready, put(ready, f"{n}.step", (tmp_path / f"{n}.step").read_bytes()))["status"] == "done"
    shaft = next(f for f in features(tmp_path / "screw.step")["features"] if f["kind"] == "shaft" and f["drawn_diameter"] == pytest.approx(2))
    table["instances"][2] |= {"file": geom.digest(tmp_path / "screw.step"), "label": "螺丝"}
    table["steps"][2]["shaft"] = shaft["id"]
    table["instances"].append({"id": "horn", "file": geom.digest(tmp_path / "horn.step"), "pose": at(z=8), "label": "舵盘"})
    table["steps"][0]["installed"].append("horn")
    r = result(ready, table, "3")
    assert [(m["instance"], m["text"]) for m in r["missing"]] == [("horn", "没说舵盘 的孔要多紧")]
    hole = r["holes"][0]
    assert hole["instance"] == "horn" and hole["fit"] is None and hole["suggest"]["fit"] == "loose" and hole["gap_mm"] == pytest.approx(2.04)
    table["steps"][2]["fits"][f"horn/{hole['feature']}"] = "loose"
    table["steps"][2]["from"] = {f"fits.horn/{hole['feature']}": "guess"}
    r = result(ready, table, "3")
    items = {i["check"]: i for i in r["report"]["items"] if i["step"] == "3b"}
    assert r["missing"] == [] and r["guessed"] == [f"steps.3.fits.horn/{hole['feature']}"] and items["holes"]["status"] == "pass" and items["fits"]["status"] == "pass"
    del table["steps"][2]["fits"][f"horn/{hole['feature']}"]
    # wider than the head by far: the checks do not want it either. An open slot round the shank: nobody is asked, and nobody says it is fine
    for n, status in (("slot", "unchecked"), ("wide", "pass")):
        table["instances"][3]["file"] = geom.digest(tmp_path / f"{n}.step")
        r = result(ready, table, "3")
        assert r["missing"] == [] and next(i for i in r["report"]["items"] if i["id"] == "3b.holes")["status"] == status, n


@pytest.mark.parametrize("sits, bore, asked", [("state", 1.45, []), ("heat_set", 1.45, []), ("nothing", 1.45, ["底板 的孔"]), ("state", 1.2, ["底板 的孔"]), ("state", 1.3, ["底板 的孔"])],
                         ids=["there from the start", "melted in", "nobody says it is held", "too close below the nut", "may be printed too close"])
def test_the_hole_round_a_nut_is_not_asked_for(ready, table, parts, tmp_path, sits, bore, asked):
    """A nut in the lower part of a hole that begins above it. The screw cannot touch that hole, and to say how tight it is there would be
    two holes at one height."""
    for n, shape in (("block", box(-10, 10, -10, 10, 0, 5) - cyl(bore, -1, 6)), ("nut", cyl(bore, 1, 4.5) - cyl(1.05, 0, 5))):
        bd.export_step(shape, str(tmp_path / f"{n}.step"), timestamp=onestep.STAMP)
        assert wait(ready, put(ready, f"{n}.step", (tmp_path / f"{n}.step").read_bytes()))["status"] == "done"

    def first(n, kind):
        return next(f["id"] for f in features(tmp_path / f"{n}.step")["features"] if f["kind"] == kind)
    table["instances"][0]["file"] = geom.digest(tmp_path / "block.step")
    table["instances"].append({"id": "nut", "file": geom.digest(tmp_path / "nut.step"), "pose": at(), "label": "铜螺母", "kind": "standard"})
    pin = table["steps"][2]
    pin["fits"] = {k: v for k, v in pin["fits"].items() if k.startswith("link/")} | {f"nut/{first('nut', 'hole')}": "slip"}
    if sits == "state":
        table["steps"][0]["installed"].append("nut")
    else:
        table["steps"].insert(1, {"id": "9", "action": "insert", "part": "nut", "shaft": first("nut", "shaft"), "way": {"dir": [0, 0, -1]},
                                  "fits": {f"plate/{first('block', 'hole')}": "heat_set"}} if sits == "heat_set" else {"id": "9", "action": "place", "part": "nut", "way": {"dir": [0, 0, -1]}})
    r = result(ready, table, "3")
    assert [m["text"].removeprefix("没说").removesuffix("要多紧") for m in r["missing"]] == asked
    if not asked:
        item = next(i for i in r["report"]["items"] if i["id"] == "3b.holes")
        assert "底板" not in [h["instance"] for h in r["holes"]] and item["status"] == "pass" and "底板 Ø2.90 不用写：铜螺母 整圈包住 3.50 mm" in item["summary"], item["summary"]
        # named all the same it counts as before
        pin["fits"][f"plate/{first('block', 'hole')}"] = "loose"
        assert "plate" in [h["instance"] for h in result(ready, table, "3")["holes"]]


@pytest.mark.parametrize("z", [0, 3.3])
def test_a_hole_that_goes_on_in_a_narrower_one_is_asked_for(ready, table, tmp_path, z):
    """The nut sits in the wide end of a stepped hole. Where the two ends meet the checks may miss the wide one, by where it lies."""
    shapes = {"block": box(-10, 10, -10, 10, 0, 8) - cyl(1.1, -1, 4) - cyl(1.45, 4, 9), "nut": cyl(1.45, 5.5, 7.5) - cyl(1.05, 5, 8), "long": cyl(1, 0, 14)}
    for n, shape in shapes.items():
        bd.export_step(shape, str(tmp_path / f"{n}.step"), timestamp=onestep.STAMP)
        assert wait(ready, put(ready, f"{n}.step", (tmp_path / f"{n}.step").read_bytes()))["status"] == "done"
    ids = {n: geom.digest(tmp_path / f"{n}.step") for n in shapes}
    narrow = next(f["id"] for f in features(tmp_path / "block.step")["features"] if f["kind"] == "hole" and f["drawn_diameter"] < 2.3)
    table["instances"] = [{"id": n, "file": ids[f], "pose": at(z=z + up), "label": label, "kind": kind} for n, f, up, label, kind in (
        ("plate", "block", 0, "底板", "printed"), ("nut", "nut", 0, "铜螺母", "standard"), ("pin", "long", -2, "销", "standard"))]
    table["steps"] = [{"id": "1", "action": "state", "installed": ["plate", "nut"]},
                      {"id": "3", "action": "insert", "part": "pin", "shaft": "s1", "way": {"dir": [0, 0, -1]}, "fits": {"nut/h1": "slip", f"plate/{narrow}": "slip"}}]
    assert [m["text"] for m in result(ready, table, "3")["missing"]] == ["没说底板 的第 1 个孔要多紧"]


def test_a_hole_with_a_slot_across_it_does_not_say_it_cannot_be_assembled(ready, table, tmp_path):
    """A slot of 1.2 x 2 runs into the hole of the plate from the side. The pin goes through all the same."""
    shape = box(-10, 10, -10, 10, 0, 5) - cyl(1, -1, 6) - box(0, 11, -0.6, 0.6, 1, 3)
    bd.export_step(shape, str(tmp_path / "slotted.step"), timestamp=onestep.STAMP)
    assert wait(ready, put(ready, "slotted.step", (tmp_path / "slotted.step").read_bytes()))["status"] == "done"
    table["instances"][0]["file"] = geom.digest(tmp_path / "slotted.step")
    table["steps"][2]["fits"] = {k: v for k, v in table["steps"][2]["fits"].items() if k.startswith("link/")}
    items = {i["check"]: i["status"] for i in result(ready, table, "3")["report"]["items"] if i["step"] == "3b"}
    assert items["path"] == "pass" and items["holes"] == "unchecked"


def test_one_hole_nobody_can_be_sure_of_does_not_shut_the_whole_table(ready, table, tmp_path):
    """The pin is in a slotted hole only: that step waits for a person to name it, the others are checked."""
    shape = box(-10, 10, -10, 10, 0, 5) - cyl(1, -1, 6) - box(0, 11, -0.6, 0.6, 1, 3)
    bd.export_step(shape, str(tmp_path / "slotted.step"), timestamp=onestep.STAMP)
    assert wait(ready, put(ready, "slotted.step", (tmp_path / "slotted.step").read_bytes()))["status"] == "done"
    table["instances"][0]["file"] = geom.digest(tmp_path / "slotted.step")
    held = copy.deepcopy(table)
    table["instances"][1]["pose"] = at(x=30)
    for k in ("hold", "fits"):
        del table["steps"][2][k]
    assert result(ready, table, "2")["report"] and [s["missing"] for s in said(ready, {"table": table}, "/api/tables", 200)["steps"].values()][0] == []
    r = result(ready, table, "3")
    assert r["report"] is None and [(m["need"], m["instance"]) for m in r["missing"]] == [("hole", "plate")] and "底板 上那个 Ø2.00 的孔" in r["missing"][0]["text"]
    assert [(h["instance"], h["named"], h["certain"], h["suggest"]) for h in r["holes"]] == [("plate", False, False, None)]
    table["steps"][2]["fits"] = {f"plate/{r['missing'][0]['feature']}": "tight"}
    r = result(ready, table, "3")
    assert r["missing"] == [] and [h["named"] for h in r["holes"]] == [True] and r["report"]["items"]
    # held by a hand, and that is all it is held by
    held["steps"][2] |= {"hold": ["plate"], "fits": {k: v for k, v in held["steps"][2]["fits"].items() if k.startswith("link/")}}
    r = result(ready, held, "3")
    assert [(m["need"], m["instance"]) for m in r["missing"]] == [("hole", "plate")] and r["report"] is None


def cut_open():
    """The plate, with a slot all the way down one side of its hole: 328 degrees are left."""
    return box(-10, 10, -10, 10, 0, 5) - cyl(1, -1, 6) - box(0, 11, -0.276, 0.276, -1, 6)


def drawn_free():
    """The plate with its hole as a free-form face."""
    solid = (box(-10, 10, -10, 10, 0, 5) - cyl(1, -1, 6)).solid()
    return bd.Solid(BRepBuilderAPI_NurbsConvert(solid.wrapped, True).Shape())


@pytest.mark.parametrize("shape, named, words", [
    (cut_open, False, "说明里没写的孔：底板 Ø2.00（只有 328°，认不准）"), (cut_open, True, "这个孔有缺口，没法按整圆判（只有 328°）"),
    (drawn_free, False, "说明里没写的孔：底板 Ø2.00（文件里不是圆柱面，是自由曲面，认不准）"), (drawn_free, True, "这个孔没法按整圆判（文件里不是圆柱面，是自由曲面）")])
def test_a_hole_nobody_can_be_sure_of_is_never_passed_on_any_way_out(ready, table, tmp_path, capsys, shape, named, words):
    """What the page gets, the package it hands out and the command line say the same: not checked, and why. Not passed, and not impossible either."""
    bd.export_step(shape(), str(tmp_path / "odd.step"), timestamp=onestep.STAMP)
    assert wait(ready, put(ready, "odd.step", (tmp_path / "odd.step").read_bytes()))["status"] == "done"
    table["instances"][0]["file"] = geom.digest(tmp_path / "odd.step")
    hole = next(f["id"] for f in features(tmp_path / "odd.step")["features"] if f["kind"] == "hole")
    fits = {k: v for k, v in table["steps"][2]["fits"].items() if k.startswith("link/")}
    table["steps"][2]["fits"] = fits | ({f"plate/{hole}": "tight"} if named else {})
    page = result(ready, table, "3")
    assert [(h["instance"], h["named"]) for h in page["holes"] if h["instance"] == "plate"] == [("plate", named)]
    job = wait(ready, said(ready, {"table": table}, "/api/packages"))
    zipfile.ZipFile(io.BytesIO(ask(ready, "GET", f"/api/packages/{job['key']}.zip")[1])).extractall(tmp_path)
    package = tmp_path / "package"
    main(["check", str(package), "--out", str(tmp_path / "out"), "--no-images"])
    capsys.readouterr()
    pkg = load(package)
    for report in (page["report"], build_report(pkg, run_checks(pkg), None), json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))):
        items = {i["check"]: i for i in report["items"] if i["step"] == "3b"}
        assert items["holes"]["status"] == "unchecked" and words in items["holes"]["summary"]
        assert not [i["id"] for i in items.values() if i["status"] == "fail"]
        assert {items[k]["status"] for k in ("press", "entry", *(["fits"] if named else []))} == {"unchecked"}          # without the name it is about the link


def test_a_named_hole_that_is_not_there_still_fails():
    """Less than half a circle is no hole, and one somewhere else is not this one."""
    plate = box(-10, 10, -10, 10, 0, 5)
    for shape in (plate, plate - cyl(1, -1, 6) - box(-0.2, 11, -11, 11, -1, 6), bd.Pos(0.5, 0, 0) * cut_open()):
        m = match("h", shape, (0, 0), (5, 0), 2.0)
        assert not m.found and m.gap is None and [f.key for f in m.faults] == ["holes_found"]


def test_a_hole_only_the_point_of_the_pin_gets_to_is_not_missed_by_the_pin(ready, table, tmp_path):
    """The round part ends in the link, a point goes on into the plate."""
    shapes = {"pointed": cyl(1, 6, 14) + bd.Pos(0, 0, 5) * bd.Cone(0.1, 1, 2), "plate2": box(-10, 10, -10, 10, 0, 5) - cyl(1.1, -1, 6)}
    for n, shape in shapes.items():
        bd.export_step(shape, str(tmp_path / f"{n}.step"), timestamp=onestep.STAMP)
        assert wait(ready, put(ready, f"{n}.step", (tmp_path / f"{n}.step").read_bytes()))["status"] == "done"
    table["instances"][0]["file"], table["instances"][2] = geom.digest(tmp_path / "plate2.step"), table["instances"][2] | {"file": geom.digest(tmp_path / "pointed.step"), "pose": at()}
    table["steps"][2] |= {"shaft": "s1", "fits": {k: v for k, v in table["steps"][2]["fits"].items() if k.startswith("link/")}}
    r = result(ready, table, "3")
    items = {i["check"]: i["status"] for i in r["report"]["items"] if i["step"] == "3b"}
    assert [h["instance"] for h in r["holes"]] == ["link"] and items["path"] == "pass" and items["holes"] == "unchecked"


def test_a_screw_with_a_thin_end_is_as_wide_as_it_gets(ready, tmp_path):
    for n, shape in (("block", box(-15, 15, -15, 15, 0, 12) - cyl(2.1, -1, 13)), ("m5", cyl(1.5, 0, 3) + cyl(2.5, 3, 16))):
        bd.export_step(shape, str(tmp_path / f"{n}.step"), timestamp=onestep.STAMP)
        assert wait(ready, put(ready, f"{n}.step", (tmp_path / f"{n}.step").read_bytes()))["status"] == "done"
    thin = next(f["id"] for f in features(tmp_path / "m5.step")["features"] if f["kind"] == "shaft" and f["drawn_diameter"] < 4)
    t = {"schema": "pac.table/1", "instances": [{"id": n, "file": geom.digest(tmp_path / f"{n}.step"), "pose": at(z=z)} for n, z in (("block", 0), ("m5", 2))],
         "steps": [{"id": "1", "action": "state", "installed": ["block"]}, {"id": "2", "action": "insert", "part": "m5", "shaft": thin, "way": {"dir": [0, 0, -1]}}]}
    assert next(i for i in result(ready, t, "2")["report"]["items"] if i["check"] == "path")["status"] == "unchecked"


def test_without_a_way_or_a_shaft_nothing_is_guessed(ready, table):
    for key in ("way", "shaft"):
        t = copy.deepcopy(table)
        del t["steps"][2][key]
        r = result(ready, t, "3")
        assert r["report"] is None and r["assembly"] is None and [m["need"] for m in r["missing"]] == [key]


def test_a_place_without_a_way_leaves_only_the_way_open(ready, table):
    del table["steps"][1]["way"]
    items = {i["check"]: i["status"] for i in result(ready, table, "2")["report"]["items"]}
    assert items["final_clear"] == "pass" and items["path"] == "unchecked"


# where it is from

def test_what_was_guessed_stands_beside_the_answer(ready, table):
    ref = f"fits.{next(iter(table['steps'][2]['fits']))}"
    table["steps"][2]["from"] = {ref: "guess", "way": "person"}
    table["instances"][2] |= {"size": {"length": {"value": 10, "source": "drawing"}}, "from": {"size.length": "data"}}
    r = result(ready, table, "3")
    inputs = {x["ref"]: x for x in r["inputs"]}
    assert r["guessed"] == [f"steps.3.{ref}"] and "3b.fits" in inputs[f"steps.3.{ref}"]["items"]
    assert inputs["steps.3.way.dir"]["from"] == "person" and inputs["steps.3.way.approach_mm"]["from"] == "default"
    assert inputs["instances.pin.size.length"]["from"] == "data" and inputs["instances.pin.size.diameter"]["from"] == "default"
    assert inputs["steps.2.way.dir"]["from"] == "unsaid"
    assert "1 处是猜的" in r["report"]["headline"] and "1 处是猜的" in summary_zh(r["report"]) and any("猜的" in n for n in r["report"]["notes"])
    assert report_id(r["report"]) == r["report"]["report_id"]


def test_the_package_that_is_handed_out_says_it_too(ready, table, tmp_path):
    from pac import requirements
    table["steps"][2]["from"] = {"way": "guess", "hold": "guess"}
    job = wait(ready, said(ready, {"table": table}, "/api/packages"))
    zipfile.ZipFile(io.BytesIO(ask(ready, "GET", f"/api/packages/{job['key']}.zip")[1])).extractall(tmp_path)
    pkg = load(tmp_path / "package")
    assert "有 2 处是猜的" in build_report(pkg, run_checks(pkg, "2"), "2")["headline"]
    (pkg.root / requirements.NAME).write_text(json.dumps(requirements.accept(pkg, "me")))
    assert "是猜的" not in build_report(pkg, run_checks(pkg, "2"), "2")["headline"]         # a person has agreed


def test_a_pin_that_nobody_holds_is_said(ready, table):
    del table["steps"][2]["hold"]
    r = result(ready, table, "3")
    assert {"value": [], "from": "default"}.items() <= next(x for x in r["inputs"] if x["ref"] == "steps.3.hold").items()
    assert [h["held"] for h in r["holes"]] == [False, False]


def test_a_guessed_way_that_is_blocked_does_not_say_it_cannot_be_assembled(ready, table, parts):
    table["steps"][1]["way"] = {"dir": [0, 0, 1]}               # up through the plate
    blocked = next(i for i in result(ready, table, "2")["report"]["items"] if i["check"] == "path")
    assert blocked["status"] == "fail"
    table["steps"][1]["from"] = {"way": "guess"}
    r = result(ready, table, "2")
    path = next(i for i in r["report"]["items"] if i["check"] == "path")
    assert path["status"] == "unchecked" and "从猜的方向进不去" in path["reason"] and "反过来进可以" in path["reason"]
    assert [round(v, 6) for v in r["other_ways"][0]["dir"]] == [0, 0, -1]
    # that way it does go in
    table["steps"][1]["way"] = {"dir": r["other_ways"][0]["dir"]}
    assert next(i for i in result(ready, table, "2")["report"]["items"] if i["check"] == "path")["status"] == "pass"


def test_a_pin_from_the_wrong_end(ready, table, parts):
    table["instances"].append({"id": "roof", "file": parts["roof"][1]["sha256"], "pose": at(z=9)})
    table["steps"][0]["installed"].append("roof")
    table["steps"][2]["from"] = {"way.dir": "guess"}
    r = result(ready, table, "3")
    assert [w["dir"] for w in r["other_ways"]] == [[0, 0, 1]]
    # shut in from both ends
    table["instances"].append({"id": "floor", "file": parts["roof"][1]["sha256"], "pose": at(z=-5)})
    table["steps"][0]["installed"].append("floor")
    r = result(ready, table, "3")
    path = next(i for i in r["report"]["items"] if i["check"] == "path")
    assert r["other_ways"] == [] and path["status"] == "unchecked" and "试过的 2 个方向都进不去" in path["reason"]
    # a person said so: it is said of that way
    table["steps"][2]["from"] = {"way": "person"}
    assert next(i for i in result(ready, table, "3")["report"]["items"] if i["check"] == "path")["status"] == "fail"


def test_of_a_group_of_steps_only_the_guessed_one_is_tried_from_elsewhere(ready, table, parts):
    table["instances"].append({"id": "roof", "file": parts["roof"][1]["sha256"], "pose": at(z=9)})
    table["steps"][0]["installed"].append("roof")
    for s, id_ in zip(table["steps"], ("1", "2a", "2b")):
        s["id"] = id_
    del table["steps"][2]["hold"]
    table["steps"][1]["way"] = {"dir": [0, 0, 1]}               # a person says so: up through the plate
    table["steps"][2]["from"] = {"way": "guess"}
    r = result(ready, table, "2")
    items = {i["id"]: i for i in r["report"]["items"]}
    assert items["2a.path"]["status"] == "fail" and items["2b.path"]["status"] == "unchecked" and [w["dir"] for w in r["other_ways"]] == [[0, 0, 1]]


def test_a_guessed_way_to_a_place_that_is_taken_is_no_way_at_all(ready, table):
    table["instances"][1]["pose"] = at(z=3)
    table["steps"][1]["from"] = {"way": "guess"}
    items = {i["check"]: i["status"] for i in result(ready, table, "2")["report"]["items"]}
    assert items["final_clear"] == items["path"] == "fail"


# fingerprints

def keys(table, known):
    return {s["id"]: Table(table, known).package(s["id"]).key for s in table["steps"] if s["action"] != "state"}


def test_a_later_step_does_not_change_what_was_found_before(table, known):
    all_ = keys(table, known)
    assert keys(table | {"steps": table["steps"][:2]}, known) == {"2": all_["2"]}
    moved = copy.deepcopy(table)
    moved["instances"][1]["pose"] = at(z=5.1)
    now = keys(moved, known)
    assert now["2"] != all_["2"] and now["3"] != all_["3"]
    assert keys(copy.deepcopy(table), known) == all_            # undone


def test_a_group_that_is_moved_on_the_table_and_told_as_before_has_the_same_fingerprint(table, known):
    """The page tells where things are as seen from the base, so nothing changes when all of it is pushed aside."""
    again = json.loads(json.dumps(table))
    again["instances"] = again["instances"][::-1]
    assert keys(again, known) == keys(table, known)


def test_who_guessed_it_is_part_of_the_fingerprint(table, known):
    before = keys(table, known)
    table["steps"][2]["from"] = {"way": "guess"}
    assert keys(table, known)["2"] == before["2"] and keys(table, known)["3"] != before["3"]


def test_the_nearer_word_about_where_a_way_is_from_counts(table, known):
    for said, guessed in (({"way": "guess"}, ["3"]), ({"way": "guess", "way.dir": "person"}, []), ({"way": "person", "way.dir": "guess"}, ["3"])):
        table["steps"][2]["from"] = said
        assert Table(table, known).task("3")["guessed_ways"] == guessed


def test_marks_of_the_page_do_not_matter(table, known):
    before = keys(table, known)
    table["instances"][1] |= {"mates": [{"kind": "coaxial"}], "open": [], "page": {"x": 1}}
    table["steps"][1]["page"] = {"color": "red"}
    assert keys(table, known) == before


def test_a_part_in_no_step_is_left_out(table, known, parts):
    before = keys(table, known)
    table["instances"].append({"id": "roof", "file": "0" * 64, "pose": at(z=9)})
    assert keys(table, known) == before


def test_all_steps_at_a_glance(ready, table):
    got = said(ready, {"table": table}, "/api/tables", 200)["steps"]
    job = said(ready, {"table": table, "step": "3"})
    assert {n: s["key"] for n, s in got.items()} == job["keys"] and got["3"]["key"] == job["key"] and set(got) == {"2", "3"}
    assert len(got["3"]["holes"]) == 2 and got["3"]["missing"] == [] and got["3"]["after"] == ["1", "2"]


# only the last one counts

def test_of_many_questions_in_a_lane_only_the_last_is_answered(ready, table):
    pids = {r.process.pid for r in ready.work.checks.readers}
    jobs, first = [], copy.deepcopy(table)
    first["instances"][1]["pose"] = at(x=0.0077, z=5)
    said(ready, {"table": first, "step": "3"})            # keeps it busy while the others come in
    for i in range(20):
        t = copy.deepcopy(table)
        t["instances"][1]["pose"] = at(x=0.001 * i, z=5)
        jobs.append(said(ready, {"table": t, "step": "2", "lane": "drag"}))
        time.sleep(0.1 if i % 10 == 9 else 0)
    other = said(ready, {"table": table, "step": "3", "lane": "again"})
    assert wait(ready, jobs[-1])["status"] == "done" and wait(ready, other)["status"] == "done"
    now = [ask(ready, "GET", f"/api/jobs/{j['id']}")[1]["status"] for j in jobs]
    assert now.count("cancelled") >= 3 and set(now) <= {"cancelled", "done"} and now[-1] == "done"
    alive = {r.process.pid for r in ready.work.checks.readers}
    for pid in pids - alive:
        with pytest.raises(ProcessLookupError):
            __import__("os").kill(pid, 0)


def test_a_check_that_runs_can_be_stopped(ready, table):
    slow = copy.deepcopy(table)
    slow["instances"][1]["pose"] = at(x=0.0123, z=5)
    job = said(ready, {"table": slow, "step": "3"})
    while ask(ready, "GET", f"/api/jobs/{job['id']}")[1]["status"] == "queued":
        time.sleep(0.005)
    got = ask(ready, "POST", f"/api/jobs/{job['id']}/cancel")[1]
    assert got["status"] == "cancelled"
    t = time.monotonic()
    assert wait(ready, said(ready, {"table": table, "step": "2"}))["status"] == "done" and time.monotonic() - t < 20
    assert ask(ready, "GET", f"/api/checks/{job['key']}")[0] == 404
    assert ask(ready, "POST", "/api/jobs/" + "0" * 16 + "/cancel")[0] == 404
    # what the process that was ended had in hand is gone too
    until = time.monotonic() + 10
    while any(ready.work.checks.scratch.iterdir()) and time.monotonic() < until:
        time.sleep(0.05)
    assert list(ready.work.checks.scratch.iterdir()) == [] and not list((ready.work.folder / "placed").glob(".*"))
    assert not list(ready.work.folder.glob(".in-*"))


def test_when_time_runs_out_it_says_what_was_not_tried(table, known, parts, tmp_path, monkeypatch):
    (tmp_path / "files").mkdir()
    (tmp_path / "placed").mkdir()
    for path, f in parts.values():
        (tmp_path / "files" / f"{f['sha256']}.step").write_bytes(path.read_bytes())
    table["steps"][1] |= {"way": {"dir": [0, 0, 1]}, "from": {"way": "guess"}}
    monkeypatch.setattr(onestep, "OTHERS_LIMIT", -1)
    monkeypatch.setattr(route, "OTHER_WAYS", 0)         # the engine finds none itself
    task = Table(table, known).task("2")
    path = next(i for i in onestep.check(tmp_path, task)["report"]["items"] if i["check"] == "path")
    assert path["status"] == "unchecked" and f"还有 {len(task['others'])} 个没来得及试" in path["reason"]


def test_a_way_only_the_engine_finds_is_offered(table, known, parts, tmp_path, monkeypatch):
    (tmp_path / "files").mkdir()
    (tmp_path / "placed").mkdir()
    for path, f in parts.values():
        (tmp_path / "files" / f"{f['sha256']}.step").write_bytes(path.read_bytes())
    table["steps"][1] |= {"way": {"dir": [0, 0, 1]}, "from": {"way": "guess"}}
    monkeypatch.setattr(onestep, "OTHERS_LIMIT", -1)
    r = onestep.check(tmp_path, Table(table, known).task("2"))
    path = next(i for i in r["report"]["items"] if i["check"] == "path")
    assert path["status"] == "unchecked" and "换成那个方向再查一次" in path["reason"] and len(r["other_ways"]) == 1


def test_what_a_server_that_was_killed_left_behind_goes(tmp_path):
    import os
    for name, age in ((".steps-old", 2 * 24 * 3600), (".steps-new", 0)):
        (tmp_path / name).mkdir()
        os.utime(tmp_path / name, (time.time() - age,) * 2)
    c = Checks(tmp_path)
    assert not (tmp_path / ".steps-old").exists() and (tmp_path / ".steps-new").exists() and c.scratch.is_dir()
    c.close()
    assert not c.scratch.exists()


def test_too_long_is_said(tmp_path, monkeypatch, table, known, parts):
    c = Checks(tmp_path, limit=0.05)
    try:
        job = c.ask(Table(table, known), "3", None)
        while job["status"] in ("queued", "running"):
            time.sleep(0.02)
            job = c.job(job["id"])
        assert job["status"] == "failed" and "没查完" in job["error"]
    finally:
        c.close()
    assert all(r.process is None for r in c.readers)


def test_what_is_soft_goes_into_the_package(table, known):
    before = Table(table, known).package("2")
    table["instances"][1]["soft"] = True
    made = Table(table, known).package("2")
    assert made.data["parts"]["link"]["soft"] is True and "soft" not in made.data["parts"]["plate"] and made.key != before.key


# what is refused

@pytest.mark.parametrize("change,words", [
    (lambda t: t.pop("schema"), "schema"),
    (lambda t: t.update(stepz=[]), "stepz"),
    (lambda t: t["steps"][1].update(wey=1), "wey"),
    (lambda t: t["instances"][1].update(pose=[2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 2, 0]), "刚体"),
    (lambda t: t["instances"][1].update(pose=[-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]), "镜像"),
    (lambda t: t["instances"][1].update(pose=[1, 0, 0]), "12 个数"),
    (lambda t: t["instances"][1].update(id="../x"), "字母"),
    (lambda t: t["instances"][1].update(id="plate"), "写了两遍"),
    (lambda t: t["steps"].pop(0), "底座"),
    (lambda t: t["steps"].append({"id": "4", "action": "place", "part": "link"}), "又装了一遍"),
    (lambda t: t["steps"][2]["way"].update(dir=[1, 0, 0]), "不平行"),
    (lambda t: t["steps"][2].update(shaft="s9"), "没有轴"),
    (lambda t: t["steps"][2]["fits"].update({"plate/h9": "tight"}), "不是这根轴穿过的孔"),
    (lambda t: t["steps"][2]["fits"].update({"plate/h1": "snug"}), "fits"),
    (lambda t: t["steps"][2]["fits"].update({"plate/h1": "thread"}), "公称直径"),
    (lambda t: t["steps"][1].update({"from": {"way": "me"}}), "from"),
    (lambda t: t["steps"][1].update(fits={}), "不能写"),
    (lambda t: t["instances"].clear(), "instances"),
    (lambda t: t["steps"][2].update(part=["pin"]), "哪一件"),
    (lambda t: t["steps"][1].update(secured_by={"kind": "bluetack"}), "可以选：glue"),
    (lambda t: t["steps"][1].update(secured_by={}), "可以选：glue"),
    (lambda t: t["steps"][1].update(secured_by={"kind": ["glue"]}), "可以选：glue"),
    (lambda t: t.update(not_drawn=[]), "by"),
    (lambda t: t["steps"][2].update(shaft=[]), "shaft"),
    (lambda t: t["steps"][2].update(action=[]), "action"),
    (lambda t: t["steps"][2].update(aligned_by={}), "aligned_by"),
    (lambda t: t["steps"][2]["fits"].update({"plate/h1": []}), "fits"),
    (lambda t: t["steps"][2]["fits"].update({"plate/h1": {"fit": {}}}), "fits"),
    (lambda t: t["steps"][2]["way"].update(dir=3), "way.dir"),
    (lambda t: t["instances"][2].update(spec=[]), "spec"),
    (lambda t: t["instances"][2].update(holes=5), "holes"),
    (lambda t: t["instances"][2].update(kind=[]), "kind"),
    (lambda t: t["instances"][1].update(soft="yes"), "soft"),
    (lambda t: t.update(standard_parts=[]), "standard_parts"),
    (lambda t: t.update(fit_rules=3), "fit_rules"),
    (lambda t: t["steps"][2]["fits"].update({"plate/h1": {"fit": "slip", "diameter": []}}), "写错了"),
])
def test_a_table_that_makes_no_sense(ready, table, change, words):
    change(table)
    out = said(ready, {"table": table, "step": "2" if len(table["steps"]) > 1 else "3"}, status=400)
    assert words in out["error"], out


@pytest.mark.parametrize("body", [b"", b"[]", b"{", b'{"table": NaN, "step": "1"}', b'{"table": {}, "table": {}, "step": "1"}', b'{"table": {}}', b'{"table": [], "step": "1"}',
                                  b'{"table": {"instances": 3}, "step": "1"}', b'{"table": {}, "step": 1}', b'{"table": ' + b"[" * 100000, b'{"table": "\\ud800", "step": "1"}', b"\xff"])
def test_no_table_at_all(server, body):
    status, out = ask(server, "POST", "/api/checks", body)
    assert status in (400, 413) and set(out) == {"error"}


def test_a_file_that_was_not_sent(ready, table):
    table["instances"][1]["file"] = "0" * 64
    out = said(ready, {"table": table, "step": "3"}, status=409)
    assert out["parts"] == ["0" * 64]


def test_a_package_that_contradicts_itself_only_spoils_this_job(ready, table):
    table["tools"] = {"t": {"diameter": -1, "reach": 3}}
    job = wait(ready, said(ready, {"table": table, "step": "2"}))
    assert job["status"] == "failed" and "tools.t" in job["error"]


@pytest.mark.parametrize("method,path", [("POST", "/api/checks"), ("POST", "/api/tables"), ("POST", "/api/packages"), ("GET", "/api/checks/" + "0" * 64),
                                         ("GET", "/api/packages/" + "0" * 64 + ".zip"), ("POST", "/api/samples/walle_step14"), ("POST", "/api/jobs/" + "0" * 16 + "/cancel")])
def test_nothing_of_this_without_the_key(server, method, path):
    assert ask(server, method, path, b"{}" if method == "POST" else None, X_Pac_Key=None)[0] == 401
    assert ask(server, method, path, b"{}" if method == "POST" else None, Origin="http://evil.example")[0] == 403


# the pages of web/

def test_the_pages_are_served_without_the_key_and_nothing_else_is(tmp_path):
    site = tmp_path / "dist"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("<p>page")
    (site / "assets" / "a.js").write_text("1")
    (tmp_path / "secret.json").write_text("{}")
    (site / "out.json").symlink_to(tmp_path / "secret.json")
    work = Work(tmp_path / "work", readers=0)
    s = Server(work, site=site)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert "/assemble#key=" in s.address
        for path in ("/", "/assemble", "/r/r-0123456789abcdef..r-0123456789abcdef"):
            assert ask(s, "GET", path, X_Pac_Key=None) == (200, b"<p>page")
        assert ask(s, "GET", "/assets/a.js", X_Pac_Key=None) == (200, b"1") and ask(s, "GET", "/upload", X_Pac_Key=None)[1] == serve.PAGE.read_bytes()
        for path in ("/out.json", "/../secret.json", "/%2e%2e/secret.json", "/assets/../../secret.json", "//secret.json", "/api/state", "/api"):
            status, body = ask(s, "GET", path, X_Pac_Key=None)
            assert status == 401 and set(body) == {"error"}, path
        assert ask(s, "GET", "/", Host="evil.example")[0] == 403
    finally:
        s.shutdown()
        s.server_close()
        work.close()


# small things

def test_the_same_part_in_the_same_place_is_the_same_file(parts, tmp_path):
    for n in ("files", "placed"):
        (tmp_path / n).mkdir()
    path, f = parts["link"]
    (tmp_path / "files" / f"{f['sha256']}.step").write_bytes(path.read_bytes())
    c, s = math.cos(0.3), math.sin(0.3)
    pose = [c, -s, 0, 1.25, s, c, 0, -2, 0, 0, 1, 7]
    there, sha = onestep.place(tmp_path / "files", tmp_path / "placed", f["sha256"], [float(v) for v in pose])
    first = there.read_bytes()
    there.unlink()
    assert onestep.place(tmp_path / "files", tmp_path / "placed", f["sha256"], [float(v) for v in pose])[1] == sha and there.read_bytes() == first
    want = bd.Vector(c * 5 + 1.25, s * 5 - 2, 8.5) + bd.Vector(0, 0, 0)
    assert (geom.load_step(there).bounding_box().center() - want).length < 1.0
    assert onestep.place(tmp_path / "files", tmp_path / "placed", f["sha256"], [float(v) for v in HERE])[1] == f["sha256"]


def test_the_engine_of_a_check_changes_with_every_file_of_the_engine():
    assert checking.ENGINE != reading.ENGINE and re.fullmatch(r"[^+]+\+[0-9a-f]{8}", checking.ENGINE)


def test_a_washer_is_part_of_the_head_even_when_the_shank_ends_a_hair_higher():
    from pac.context import Segment, StepContext
    from types import SimpleNamespace as N
    pkg = N(parts={"s": N(spec=None)}, standard={}, spec_dim=lambda *a: None)
    for hair in (-1e-12, 0, 1e-12):
        me = N(segments=[Segment(0, 5 + hair, 1.8, 1.8), Segment(3.5, 5, 5.0, 5.0), Segment(5, 5.5, 3.42, 3.42)], pkg=pkg, moving="s", pin_box=None)
        assert StepContext.seat.func(me) == 3.5
