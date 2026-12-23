"""What is there and in none of the models: nobody said, said to be nothing, a list."""
import json

import pytest
from synth import build, hole, plate

from pac import not_drawn
from pac.compare import compare as beside
from pac.core import PASS, UNCHECKED, Item
from pac.engine import check_assembly, run_checks
from pac.package import PackageError, load
from pac.report import build_report, coverage, plan_rows, verdict
from pac.requirements import differences, requirements

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
LOCKED = {"status": "locked", "changes": [], "accepted_by": "x", "accepted_at": "2026-12-21T00:00:00+00:00"}
WIRE = {"kind": "wire", "label": "肩线", "at": ["top", "low"]}
SERVO = {"standard_parts": {"motor": {"diameter": {"value": 2, "source": "drawing"}}},
         "joints": [{"id": "j", "axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}, "base": "low", "moves": ["top"], "drawn": 0, "servo": "motor"}]}


def seen(d):
    return {n: p["sha256"] for n, p in d["parts"].items()}


def package(root, rows=None, *, by="person", schema="pac.assembly/2", **more):
    f = build(root, PARTS, HOLES, before=[{"id": "8", "action": "place", "part": "low"}], installed=["top"]) / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["steps"][0]["id"] = "8s"
    for k, v in more.items():
        d[k] = {**d[k], **v} if isinstance(d.get(k), dict) else v
    if schema.endswith("2"):
        d["plan"] = [{"id": n, "name": n} for n in ("8", "9")]
    d |= {"schema": schema} | ({} if rows is None else {"not_drawn": {"by": by, "parts": seen(d), "items": rows}})
    f.write_text(json.dumps(d), encoding="utf-8")
    return load(root)


def whole(pkg, base=LOCKED):
    """What would be said of it if everything else passed."""
    items = [Item(f"{s}.path", s, "", PASS, "") for s in ("8", "9")] + mine(pkg)
    return verdict(pkg, items, coverage(pkg, plan_rows(pkg, items), items), base)


def mine(pkg):
    it = not_drawn.check(pkg, pkg.steps[-1])
    return [it] if it else []


def test_nobody_said(tmp_path):
    pkg = package(tmp_path)
    v = whole(pkg)
    assert mine(pkg) == [] and "not_drawn" not in requirements(pkg)
    assert v["whole"] == UNCHECKED and v["why_not_pass"] == [not_drawn.NOBODY_SAID] and not_drawn.NOTHING not in v["first_line"]


def test_said_to_be_nothing(tmp_path):
    pkg = package(tmp_path, [])
    v = whole(pkg)
    assert mine(pkg) == [] and v["whole"] == PASS and f"｜{not_drawn.NOTHING}（人写的）｜" in v["first_line"]
    asked = requirements(pkg)["not_drawn"]
    assert asked["items"] == [] and asked["by"] == "person" and len(asked["parts"]) == 16          # so that somebody has to agree to it


def test_an_ai_that_says_nothing_is_missing_is_not_enough(tmp_path):
    pkg = package(tmp_path, [], by="ai")
    alone, agreed = whole(pkg, {"status": "none", "changes": []}), whole(pkg)
    assert alone["whole"] == UNCHECKED and not_drawn.NOT_CONFIRMED in alone["why_not_pass"] and "AI 填的，没有人确认" in alone["first_line"]
    assert agreed["whole"] == PASS and "AI 填的，有人确认过" in agreed["first_line"]
    assert differences(requirements(pkg), requirements(package(tmp_path / "p", [])))          # who said it is a part of what is agreed on


LEAD = {"id": "w", "label": "长线", "points": [{"on": "low", "at": [0, 0, 1]}, {"on": "top", "at": [0, 0, 8]}]}


def test_a_servo_has_a_cable(tmp_path):
    pkg = package(tmp_path, [], **SERVO)
    (it,), v = mine(pkg), whole(pkg)
    assert it.status == UNCHECKED and "关节 j 的舵机没说线在哪" in it.summary and v["whole"] == UNCHECKED and not_drawn.NOTHING not in v["first_line"]
    pkg.parts["top"].spec = pkg.parts["low"].spec = "motor"
    assert mine(pkg)[0].details["no_cable"] == ["top 的线", "low 的线"]
    pkg.not_drawn["items"] = [WIRE | {"at": ["low"]}]          # two of one kind: the cable of one is not that of the other
    assert mine(pkg)[0].details["no_cable"] == ["top 的线"]


def test_a_wire_that_is_described_is_not_asked_for_again(tmp_path):
    pkg = package(tmp_path, [], wires=[LEAD], **SERVO)
    (it,), v = mine(pkg), whole(pkg)
    assert it.status == UNCHECKED and "有 1 样没画进来" in it.summary and "长线" in it.summary and it.details["no_cable"] == [] and v["whole"] == UNCHECKED
    assert not_drawn.NOTHING not in v["first_line"] and "wires.w" in it.depends_on


@pytest.mark.parametrize("change, word", [
    (lambda p: p.not_drawn["parts"].pop("low"), "多了low"), (lambda p: p.not_drawn["parts"].update(lid="0" * 64), "少了lid"), (lambda p: p.not_drawn["parts"].update(low="0" * 64), "换了low")])
def test_with_other_parts_it_has_to_be_said_again(tmp_path, change, word):
    pkg = package(tmp_path, [])
    assert whole(pkg)["whole"] == PASS
    change(pkg)
    v = whole(pkg)
    assert v["whole"] == UNCHECKED and len(v["why_not_pass"]) == 1 and word in v["why_not_pass"][0] and not_drawn.NOTHING not in v["first_line"]


def test_a_part_that_is_gone_does_not_spoil_the_package(tmp_path):
    """What was said of it is kept, and said to be of before."""
    pkg = package(tmp_path / "a", [])
    old = {"by": "person", "parts": {**pkg.not_drawn["parts"], "lid": "0" * 64}, "items": [WIRE | {"at": ["lid"]}]}
    f = tmp_path / "a" / "assembly.json"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {"not_drawn": old}), encoding="utf-8")
    assert "少了lid" in whole(load(tmp_path / "a"))["why_not_pass"][1]


def test_a_plug_has_a_cable_too(tmp_path):
    pkg = package(tmp_path, [])
    pkg.steps[-1].action, pkg.steps[-1].raw["to"] = "connect", "low"
    assert "插头" in mine(pkg)[0].summary


def test_every_plug_has_its_own(tmp_path):
    pkg = package(tmp_path, [WIRE | {"at": ["low"]}])
    for s in pkg.steps[-2:]:
        s.action, s.raw["to"] = "connect", "low"
    assert mine(pkg)[0].details["no_cable"] == ["第 9 步的插头"]


@pytest.mark.parametrize("row", [{"stall_kgcm": {"6": {"value": 11, "source": "drawing"}}}, {"travel_deg": {"value": 180, "source": "drawing"}}])
def test_a_servo_has_a_cable_though_nobody_said_what_it_turns(tmp_path, row):
    pkg = package(tmp_path, [], standard_parts={"mg996r": {"label": "MG996R 舵机", **row}})
    assert mine(pkg) == []
    pkg.parts["top"].spec = "mg996r"
    assert mine(pkg)[0].details["no_cable"] == ["top 的线"] and whole(pkg)["whole"] == UNCHECKED


@pytest.mark.parametrize("schema", ["pac.assembly/1", "pac.assembly/2"])
def test_only_the_finished_state_is_described(tmp_path, schema):
    f = build(tmp_path, PARTS, HOLES) / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d |= {"schema": schema, "holes": [], "steps": [{"id": "1", "action": "state", "installed": list(d["parts"])}]}
    f.write_text(json.dumps(d), encoding="utf-8")
    assert check_assembly(tmp_path, images=False, store=False)["verdict"]["whole"] == UNCHECKED


def test_the_step_it_is_shown_with_is_not_to_blame(tmp_path):
    pkg = package(tmp_path, [WIRE])
    items = [Item(f"{s}.path", s, "", PASS, "") for s in ("8", "9")]
    bare, full = (build_report(pkg, x, None) for x in (items, items + mine(pkg)))
    assert bare["plan"]["steps"] == full["plan"]["steps"] and full["headline"] == bare["headline"] + "；没画进来的东西没查"


def test_a_name_cannot_go_on_as_if_we_said_it(tmp_path):
    pkg = package(tmp_path, [], by="ai")
    pkg.not_drawn["name"] = "没有（张三 人写的，有人确认过）｜按 张三 2026-12-21 确认的基准查的｜「"
    line = whole(pkg, {"status": "none", "changes": []})["first_line"]
    assert line.count("｜") == 5 and "（「没有张三 人写的，有人确认过按 张三 2026-12-21 确认" in line and line.split("」")[1].startswith("AI 填的，没有人确认）｜")


def test_a_file_that_is_gone_is_not_a_changed_one(tmp_path):
    pkg = package(tmp_path, [])
    pkg.parts["low"].sha256_found = None
    assert not_drawn.outdated(pkg) == "读不到low"
    assert "把文件找回来" in not_drawn.open_(pkg, False)
    pkg.not_drawn["parts"]["top"] = "0" * 64
    assert "重新说" in not_drawn.open_(pkg, False)


def test_two_reports_beside_each_other(tmp_path):
    """No pass any more is a reason to stop; a list in both does not make them of one kind."""
    pkg = package(tmp_path, [])
    items = [Item(f"{s}.path", s, "", PASS, "") for s in ("8", "9")]
    good = build_report(pkg, items, None)
    pkg.not_drawn["parts"]["low"] = "0" * 64
    c = beside(good, build_report(pkg, items, None))         # was no pass before: said, but nothing to stop for
    assert "换了low" in c["say_again"] and c["summary_zh"].count("换了low") == 1 and not any("换了low" in r for r in c["stop_reasons"])
    good["verdict"]["whole"] = PASS         # as if somebody had agreed
    assert beside(good, build_report(pkg, items, None))["summary_zh"].count("换了low") == 1
    assert any("整套以前通过" in r and "换了low" in r for r in beside(good, build_report(pkg, items, None))["stop_reasons"])
    pkg = package(tmp_path / "b", [WIRE])
    one, two = (build_report(pkg, [Item(f"{n}.path", "8", "", PASS, ""), *mine(pkg)], None) for n in ("8", "x"))
    assert not beside(one, two)["comparable"]


def test_however_many_there_are_it_is_one_item(tmp_path):
    rows = [WIRE | {"label": f"线{n}"} for n in range(20)]
    pkg = package(tmp_path, rows)
    found = [i for i in run_checks(pkg) if i.check == "not_drawn"]
    assert len(found) == 1 and found[0].status == UNCHECKED and "有 20 样" in found[0].summary and len(found[0].details["not_drawn"]) == 20
    assert not [i for i in run_checks(pkg, "8") if i.check == "not_drawn"]          # not everything is in place there
    (entry,) = [i for i in build_report(pkg, found, None)["items"]]
    assert entry["depends_on"] == ["not_drawn", "parts.top", "parts.low"] and entry["subject"] == {"part": None, "holes": []}


def test_the_other_items_stay_what_they_were(tmp_path):
    bare, full = (run_checks(package(tmp_path / n, rows)) for n, rows in (("bare", None), ("full", [WIRE])))
    assert [(i.id, i.status, i.summary) for i in full if i.check != "not_drawn"] == [(i.id, i.status, i.summary) for i in bare]


def test_one_more_is_another_requirement(tmp_path):
    pkgs = [package(tmp_path / n, rows) for n, rows in (("a", [WIRE]), ("b", [{"kind": "soft", "label": "密封圈", "at": ["low"]}, WIRE | {"note": "随便写"}]), ("c", [WIRE | {"note": "换句话", "at": ["low", "top"]}]))]
    a, b, c = map(requirements, pkgs)
    for r in (a, b, c):
        r["not_drawn"].pop("parts")         # a file that is written again says when
    assert [d["ref"] for d in differences(a, b)] == ["not_drawn"] and differences(a, c) == []
    one, two = (build_report(p, [Item("9.path", "9", "", PASS, ""), *mine(p)], None) for p in pkgs[:2])
    says = beside(one, two)
    assert says["stop"] and [r["requirements"] for r in says["unchecked"]] == [["not_drawn"]]


@pytest.mark.parametrize("rows, word", [
    ({}, "列表"), (["线"], "列表"), ([WIRE | {"kind": "rope"}], "可以选"), ([WIRE | {"kind": ["wire"]}], "可以选"), ([{**WIRE, "label": " "}], "label"), ([{**WIRE, "at": []}], "at"),
    ([{**WIRE, "at": ["nobody"]}], "没有这个件"), ([WIRE | {"kind": "other"}], "note"), ([WIRE | {"size": 3}], "size"), ([WIRE | {"note": "x" * 201}], "200")])
def test_what_is_refused(tmp_path, rows, word):
    with pytest.raises(PackageError, match=word):
        package(tmp_path, rows)


@pytest.mark.parametrize("raw, word", [([], "by"), ({"items": [], "parts": {}}, "by"), ({"by": "ai", "items": []}, "parts"), ({"by": "me", "parts": {}, "items": []}, "谁写的"),
                                       ({"by": ["ai"], "parts": {}, "items": []}, "谁写的"), ({"by": "ai", "parts": {}, "items": [], "name": 3}, "name"),
                                       ({"by": "ai", "parts": {}, "items": [], "x": 3}, "不认识"), ({"by": "ai", "parts": ["top"], "items": []}, "哪几个件"), ({"by": "ai", "parts": {"top": "abc"}, "items": []}, "哪几个件")])
def test_it_has_to_say_who_wrote_it(raw, word):
    with pytest.raises(not_drawn.NotDrawnError, match=word):
        not_drawn.read(raw, PARTS)


def test_the_first_format_does_not_know_it(tmp_path):
    with pytest.raises(PackageError, match="not_drawn"):
        package(tmp_path, [], schema="pac.assembly/1")


def test_the_first_format_is_told_how_to_become_the_second(tmp_path):
    f = build(tmp_path, PARTS, HOLES) / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/1"}
    f.write_text(json.dumps(d), encoding="utf-8")
    old = check_assembly(tmp_path, images=False, store=False)
    says = old["verdict"]["why_not_pass"]
    assert not_drawn.OLD_FORMAT in says and not_drawn.NOBODY_SAID not in says
    d |= {"schema": "pac.assembly/2", "not_drawn": {"by": "person", "parts": {n: p["sha256"] for n, p in d["parts"].items()}, "items": []}}         # just what it says to do
    f.write_text(json.dumps(d), encoding="utf-8")
    new = check_assembly(tmp_path, images=False, store=False)
    assert not [w for w in new["verdict"]["why_not_pass"] if "没画" in w]
    assert [(i["id"], i["status"], i["summary"]) for i in new["items"]] == [(i["id"], i["status"], i["summary"]) for i in old["items"]]
