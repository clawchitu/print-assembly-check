"""Parts of the library on the assembly page: named by their id, and what they are is not for the page to say."""
import copy
import io
import json
import zipfile

import build123d as bd
import pytest

from pac.library import items
from pac.package import load
from pac.table import Table
from synth import plate
from test_onestep import at, result, said, server  # noqa: F401
from test_serve import ask, put, wait

M3 = items()["iso4762-m3x8"]


@pytest.fixture(scope="module")
def laid(server, tmp_path_factory):  # noqa: F811
    """A cover on a base with a thread, and an M3 x 8 of the library in it."""
    d = tmp_path_factory.mktemp("library")
    files = {}
    for n, s in {"cover": plate(-3, 0, 3.4), "base": plate(-14, -3, 2.5)}.items():
        bd.export_step(s, str(d / f"{n}.step"))
        job = put(server, f"{n}.step", (d / f"{n}.step").read_bytes())
        assert wait(server, job)["status"] == "done"
        files[n] = job["sha256"]
    for i in (M3, items()["iso4762-m3x10"], items()["pa3x8"], items()["iso4032-m3"]):
        status, job = ask(server, "POST", f"/api/library/{i.id}")
        assert status == 202 and job["sha256"] == i.sha256 and wait(server, job)["status"] == "done"
    holes = {n: next(f["id"] for f in ask(server, "GET", f"/api/parts/{sha}")[1]["features"]["features"] if f["kind"] == "hole") for n, sha in files.items()}
    shaft = next(f["id"] for f in ask(server, "GET", f"/api/parts/{M3.sha256}")[1]["features"]["features"] if f["kind"] == "shaft" and abs(f["drawn_diameter"] - 3) < 1e-6)
    return {"schema": "pac.table/1", "instances": [
        {"id": "base", "file": files["base"], "pose": at(), "kind": "printed"}, {"id": "cover", "file": files["cover"], "pose": at(), "kind": "printed"},
        {"id": "screw", "file": M3.sha256, "pose": at(), "library": M3.id}],
        "steps": [{"id": "1", "action": "state", "installed": ["base"]}, {"id": "2", "action": "place", "part": "cover", "way": {"dir": [0, 0, -1]}, "secured_by": "胶"},
                  {"id": "3", "action": "insert", "part": "screw", "shaft": shaft, "way": {"dir": [0, 0, -1]},
                   "fits": {f"cover/{holes['cover']}": "loose", f"base/{holes['base']}": {"fit": "thread", "diameter": 3}}}]}


def changed(table, **more):
    t = copy.deepcopy(table)
    t["instances"][2] |= more
    return t


def test_its_sizes_come_from_the_library_and_say_where_they_were_read(server, laid):  # noqa: F811
    got = result(server, laid, "3")
    row = got["assembly"]["standard_parts"][M3.id]
    assert row == M3.size and "ISO 4762" in row["head_diameter"]["note"]
    part = got["assembly"]["parts"]["screw"]
    assert (part["kind"], part["label"], part["model"], part["spec"]) == ("standard", M3.label, "exact", M3.id)
    status = {i["id"]: i["status"] for i in got["report"]["items"]}
    assert not got["missing"] and status["3.pin"] == status["3.path"] == status["3.fits"] == "pass"
    where = {x["ref"]: x["from"] for x in got["inputs"]}
    assert where["instances.screw.spec"] == where["instances.screw.kind"] == where["instances.screw.model"] == "data" and not got["guessed"]


def test_one_nobody_measured_leaves_the_step_open_and_the_page_cannot_help_it(server, laid):  # noqa: F811
    pa = items()["pa3x8"]
    shaft = next(f["id"] for f in ask(server, "GET", f"/api/parts/{pa.sha256}")[1]["features"]["features"] if f["kind"] == "shaft" and abs(f["drawn_diameter"] - 3) < 1e-6)
    t = changed(laid, library=pa.id, file=pa.sha256)
    t["steps"][2]["shaft"] = shaft
    base = next(k for k in t["steps"][2]["fits"] if k.startswith("base/"))
    t["steps"][2]["fits"][base] = "self_tap"
    assert {i["status"] for i in result(server, t, "3")["report"]["items"]} == {"unchecked"}
    for more in ({"model": "exact"}, {"size": {"diameter": 3}}, {"spec": "x"}, {"kind": "printed"}):
        assert "由库说" in said(server, {"table": changed(t, **more), "step": "3"}, status=400)["error"]


@pytest.mark.parametrize("more, why", [({"library": "iso4762-m3x9"}, "库里没有"), ({"library": 3}, "库里没有"), ({"library": ["a"]}, "库里没有"), ({"library": "iso4762-m3x10"}, "更新检查程序")])
def test_another_part_is_not_taken_for_it(server, laid, more, why):  # noqa: F811
    assert why in said(server, {"table": changed(laid, **more), "step": "3"}, status=400)["error"]


def test_the_page_cannot_write_over_a_row_of_the_library(server, laid):  # noqa: F811
    t = laid | {"standard_parts": {M3.id: {"diameter": 3}}}
    assert "由库说" in said(server, {"table": t, "step": "3"}, status=400)["error"]
    t = t | {"steps": t["steps"][:2]}               # not even while no step has it
    assert "由库说" in said(server, {"table": t}, "/api/tables", status=400)["error"]


def test_a_drawing_nobody_measured_is_not_taken_without_its_name(server, laid):  # noqa: F811
    pa = items()["pa3x8"]
    t = copy.deepcopy(laid)
    t["instances"][2] = {"id": "screw", "file": pa.sha256, "pose": laid["instances"][2]["pose"], "kind": "standard"}
    assert 'library: "pa3x8"' in said(server, {"table": t, "step": "3"}, status=400)["error"]


def test_the_page_cannot_say_it_guessed_and_the_gap_is_that_of_the_library(server, laid):  # noqa: F811
    t = changed(laid, **{"from": {"model": "guess", "spec": "guess"}})
    got = result(server, t, "3")
    assert not got["guessed"] and {x["from"] for x in got["inputs"] if x["ref"] in ("instances.screw.model", "instances.screw.spec")} == {"data"}
    i = Table._library({"library": M3.id, "file": M3.sha256}, "")
    fake = Table.__new__(Table)
    fake.raw, fake.instances = {}, {"screw": i | {"library": M3.id}}
    assert fake._said_size("screw", "diameter") == M3.size["diameter"]


def test_what_is_guessed_of_a_hole_is_not_what_the_sizes_say_is_wrong(server, laid):  # noqa: F811
    """An M3 is 2.87 to 2.98 thick: in a hole of 3.4 that is a hole it goes through, by its name of 3.0 it would be one it slides in."""
    t = copy.deepcopy(laid)
    t["steps"][2]["fits"] = {k: v for k, v in t["steps"][2]["fits"].items() if k.startswith("base/")}
    cover = next(h for h in said(server, {"table": t}, "/api/tables", status=200)["steps"]["3"]["holes"] if h["instance"] == "cover")
    assert cover["gap_mm"] == pytest.approx(0.4) and cover["suggest"] == {"fit": "loose", "text": "孔比轴大 0.42–0.53 mm，像是只让它穿过去的"}
    t["steps"][2]["fits"][f"cover/{cover['feature']}"] = "loose"
    assert {i["id"]: i["status"] for i in result(server, t, "3")["report"]["items"]}["3.fits"] == "pass"



@pytest.mark.parametrize("hole, fit", [
    ({"value": 3.3, "source": "model"}, None),                                                 # 0.32 to 0.43 wider: slides or goes through
    ({"value": 3.2, "source": "model"}, "slip"), ({"value": 3.4, "source": "model"}, "loose"),
    ({"value": 3.2, "range": [3.0, 3.25], "source": "measured"}, None),                        # the hole may be tighter than it is drawn
    ({"value": 3.4, "range": [3.3, 3.5], "source": "measured"}, None),
])
def test_nobody_guesses_where_the_two_ends_are_not_one_fit(hole, fit):
    t = Table.__new__(Table)
    t.raw, t._said_size = {}, lambda *_: {"value": 3.0, "range": [2.874, 2.98], "source": "drawing"}
    got = t._gap("screw", {"d": 3.0}, {"size": hole, "ref": "cover/h1"})["suggest"]
    assert (got and got["fit"]) == fit


def test_a_gap_of_just_the_limit_is_on_the_tight_side():
    t = Table.__new__(Table)
    t.raw, t._said_size = {}, lambda *_: None
    assert t._gap("pin", {"d": 1.5}, {"size": {"value": 1.55, "source": "model"}, "ref": "a/h1"})["suggest"] is None

def test_one_more_on_the_table_leaves_the_answers_as_they_are(server, laid):  # noqa: F811
    keys = lambda t: {k: v["key"] for k, v in said(server, {"table": t}, "/api/tables", status=200)["steps"].items()}  # noqa: E731
    more = items()["iso4762-m3x10"]
    t = copy.deepcopy(laid)
    t["instances"].append({"id": "more", "file": more.sha256, "pose": at(40, 0, 0), "library": more.id})
    assert keys(t) == keys(laid)
    t["steps"].append({"id": "4", "action": "place", "part": "more", "way": {"dir": [0, 0, -1]}})
    assert {k: v for k, v in keys(t).items() if k != "4"} == keys(laid) and "4" in keys(t)
    t["instances"][2] = {"id": more.id, "file": t["instances"][0]["file"], "pose": at(80, 0, 0)}
    assert "换个 id" in said(server, {"table": t}, "/api/tables", status=400)["error"]


def test_a_part_that_is_not_from_the_library_cannot_borrow_its_sizes(server, laid):  # noqa: F811
    other = items()["iso4032-m3"]
    t = copy.deepcopy(laid)
    t["instances"].append({"id": "real", "file": M3.sha256, "pose": at(40, 0, 0), "library": M3.id})         # in no step
    t["instances"][2] = {"id": "screw", "file": other.sha256, "pose": laid["instances"][2]["pose"], "kind": "standard", "model": "exact", "spec": M3.id}
    for path in ("/api/checks", "/api/packages", "/api/tables"):
        assert "screw 的 spec 是库里的件" in said(server, {"table": t} | ({"step": "3"} if path == "/api/checks" else {}), path, status=400)["error"]


def test_a_part_that_is_only_put_down_and_a_name_of_ones_own(server, laid):  # noqa: F811
    nut = items()["iso4032-m3"]
    t = copy.deepcopy(laid)
    t["instances"].append({"id": "nut", "file": nut.sha256, "pose": at(0, 0, 5), "library": nut.id, "label": "备用螺母"})
    t["steps"].append({"id": "4", "action": "place", "part": "nut", "way": {"dir": [0, 0, -1]}})
    got = result(server, t, "4")
    assert got["assembly"]["parts"]["nut"]["label"] == "备用螺母" and "spec" not in got["assembly"]["parts"]["nut"]
    assert {i["id"]: i["status"] for i in got["report"]["items"]} == dict.fromkeys(("4.final_clear", "4.path", "4.passage"), "pass") | {"4.held": "unchecked"}  # only the whole can tell what stays in


def test_the_whole_package_can_be_loaded_again(server, laid, tmp_path):  # noqa: F811
    job = wait(server, said(server, {"table": laid}, "/api/packages"), 100)
    assert job["status"] == "done", job
    zipfile.ZipFile(io.BytesIO(ask(server, "GET", f"/api/packages/{job['key']}.zip")[1])).extractall(tmp_path)
    assert load(tmp_path / "package").standard[M3.id] == json.loads(json.dumps(M3.size))


def test_there_is_no_other_file_to_be_had(server):  # noqa: F811
    for bad in ("nothing", "..", "%2e%2e", "../table.json", "iso4762-m3x8.step"):
        assert ask(server, "POST", f"/api/library/{bad}")[0] == 404
