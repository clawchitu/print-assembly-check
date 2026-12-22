"""A screw is called a screw and a brass insert a brass insert, wherever the engine speaks of one."""
import json
import re
from pathlib import Path

import pytest
from synth import box, build, cyl, hole, plate

from pac.core import FAIL
from pac.engine import check_assembly, run_checks
from pac.library import items
from pac.names import FAMILY, KEEP, called, speak
from pac.package import NOT_SAID, load


def put(root, fit, d=1.7, label="件", **kw):
    build(root, {"top": plate(7, 10, 2.4), "low": plate(0, 3, d), **kw.pop("more", {})}, [hole("a", "top", 10, 7, 2.4, "loose"), hole("b", "low", 3, 0, d, fit)], **kw)
    f = root / "assembly.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["schema"], data["parts"]["pin"]["label"] = "pac.assembly/2", label
    data["plan"] = [{"id": s["id"], "name": s["id"]} for s in data["steps"]]
    f.write_text(json.dumps(data), encoding="utf-8")
    return root


@pytest.mark.parametrize("fit, d, name", [("self_tap", 1.7, "螺丝"), ("thread", 1.6, "螺丝"), ("heat_set", 1.8, "铜螺母"), ("tight", 1.96, "销"), ("slip", 2.1, "销")])
def test_everything_the_report_says(tmp_path, fit, d, name):
    root = put(tmp_path / "p", fit, d, more={"rib": box(0.5, 5, -2, 2, 4, 6)})          # in its way: that brings the longest texts
    pkg = load(root)
    assert called(pkg, pkg.steps[-1]) == name
    r = check_assembly(root, images=False)
    text = json.dumps([[i["title"], i["summary"], i["suggestions"], i["unknowns"], i["measurements"], i["limits"], i["anchors"], i["details"]] for i in r["items"] if i["check"] != "held"], ensure_ascii=False)
    assert name in text and any(i["status"] == FAIL for i in r["items"])
    if name != "销":
        assert "销" not in re.sub("|".join(KEEP), "", text)


def change(root, fn):
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    fn(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return load(root)


def test_names_from_the_package_stay(tmp_path):
    root = put(tmp_path, "self_tap", label="肩螺丝", more={"rib": box(0.5, 5, -2, 2, 4, 6)})
    pkg = change(root, lambda d: d["parts"]["rib"].update(label="定位销座"))
    assert speak(pkg, pkg.steps[-1], "定位销座 卡住：销尖离销端 3 mm，要靠销或螺丝带着") == "定位销座 卡住：螺丝尖离螺丝末端 3 mm，要靠销或螺丝带着"
    assert "定位销座" in check_assembly(root, images=False)["headline"]
    pkg = change(root, lambda d: d["parts"]["low"].update(file="销座.step"))
    assert any("缺文件 销座.step" in i.summary for i in run_checks(pkg) if i.check == "path")


def test_nothing_is_renamed_when_a_part_is_just_called_that(tmp_path):
    pkg = change(put(tmp_path, "self_tap"), lambda d: d["parts"]["top"].update(label="销"))
    assert speak(pkg, pkg.steps[-1], "销尖碰到 销") == "销尖碰到 销"


@pytest.mark.parametrize("label, fit, name", [("M2×12 内六角螺丝", "loose", "螺丝"), ("M2 圆头自攻", "slip", "螺丝"), ("定位销", "self_tap", "销"), ("M3 铜螺母", "tight", "铜螺母"), ("件", "loose", "销")])
def test_its_label_comes_before_the_holes(tmp_path, label, fit, name):
    pkg = load(put(tmp_path, fit, label=label))
    assert called(pkg, pkg.steps[-1]) == name


def test_a_stand_in_for_a_fit_says_nothing(tmp_path):
    """On the assembly page nobody may have said how tight a hole is, and it is checked with one fit and then with another."""
    pkg = change(put(tmp_path, "self_tap"), lambda d: d["holes"][1].update(purpose=NOT_SAID))
    assert called(pkg, pkg.steps[-1]) == "销"


def test_the_conclusion_does_not_say_it_twice(tmp_path):
    root = put(tmp_path, "self_tap", label="肩螺丝")
    change(root, lambda d: d["standard_parts"]["pin"]["diameter"].update(source="estimated"))
    head = check_assembly(root, images=False)["headline"]
    assert "肩螺丝的尺寸" in head and "螺丝螺丝" not in head


def test_knurls_are_not_a_flat(tmp_path):
    """The outside of a brass insert is never a full round."""
    knurled = cyl(1.0, -1, 11)
    for x, y in ((0.7, -0.3), (-1.3, -0.3), (-0.3, 0.7), (-0.3, -1.3)):          # grooves between two plain bands
        knurled -= box(x, x + 0.6, y, y + 0.6, 1, 9)
    i = next(i for i in run_checks(load(put(tmp_path / "a", "heat_set", 1.8, pin=knurled))) if i.check == "pin")
    assert "铜螺母外面有花纹，不是整圆" in i.summary and "削扁" not in i.summary
    i = next(i for i in run_checks(load(put(tmp_path / "b", "tight", 1.96, pin=knurled))) if i.check == "pin")
    assert "销不是整根圆的" in i.summary and "削扁" in i.summary


def test_the_library_and_the_engine_call_things_the_same():
    """Every family has a name here, and the label of every item says that name (a screw goes by its head: 「内六角圆柱头」「圆头自攻」)."""
    assert {i.family for i in items().values()} <= FAMILY.keys()
    for i in items().values():
        said = {n for n in FAMILY.values() if n in i.label.replace("铜螺母", "铜") or n == "铜螺母" and n in i.label}
        assert said == {FAMILY[i.family]} or not said and i.family in ("screw", "tapping"), i.label


def test_a_step_that_puts_in_a_whole_assembly_has_no_part():
    """A `join` names a sub-assembly only."""
    pkg = load(Path(__file__).parent.parent / "fixtures" / "walle_arm_new")
    assert {called(pkg, s) for s in pkg.steps if s.action == "join"} == {"销"}
