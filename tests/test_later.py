"""Fields a description may use before the engine can: whatever uses one is unchecked, never judged without it."""
import json

import pytest
from synth import build, cyl, hole, plate

from pac import requirements as req
from pac.core import UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.later import ACTIONS, FITS, HOLE, PART, STEP, TABLE, TOP
from pac.locating import Session
from pac.package import PackageError, load

PARTS = {"top": plate(7, 10), "low": plate(0, 3), "ring": plate(10.2, 11, 2.4, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def described(root, change, schema="pac.assembly/2"):
    build(root, PARTS, HOLES, pin=cyl(1.0, -1, 11), insert={"axis": {"point": [0, 0, 11], "dir": [0, 0, -1]}})
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": schema}
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


SIZE = {"value": 2, "source": "drawing"}
CASES = [(lambda d, k=k: d["steps"][1].update({k: "x" if k != "with" else []}), k) for k in sorted(STEP)] + \
        [(lambda d: d["holes"][1].update(modelled=False), "modelled")] + [(lambda d, k=k: d["holes"][1].update(fit=k), k) for k in sorted(FITS)] + \
        [(lambda d, k=k: d["parts"]["low"].update({k: "x"}), k) for k in sorted(PART)] + \
        [(lambda d, k=k: d["standard_parts"]["pin"].update({k: SIZE}), k) for k in sorted(TABLE["standard_parts"])] + \
        [(lambda d, k=k: d["tools"]["rod"].update({k: True}), k) for k in sorted(TABLE["tools"])]


@pytest.mark.parametrize("change, field", CASES)
def test_action_that_uses_it_is_unchecked(tmp_path, change, field):
    root = described(tmp_path, change)
    pkg = load(root)
    items = run_checks(pkg)
    assert [(i.id, i.status) for i in items] == [("9.not_yet", UNCHECKED)] and field in items[0].reason
    plain = req.requirements(load(described(tmp_path / "plain", lambda d: None)))
    assert req.differences(plain, req.requirements(pkg))           # and it is something a person agrees to
    with pytest.raises(PackageError, match="unknown field|fit must be"):
        load(described(tmp_path / "old", change, "pac.assembly/1"))


def _state_elsewhere(d):
    d["steps"][0]["installed"].remove("ring")
    d["steps"].insert(1, {"id": "2", "action": "state", "in": "bench", "installed": ["ring"]})


@pytest.mark.parametrize("change, field", [
    (lambda d: d["parts"]["ring"].update(model="schematic"), "model"), (_state_elsewhere, "in"),
    (lambda d: d["steps"].insert(1, {"id": "2", "action": "orient"}), "orient"), (lambda d: d["steps"].insert(1, {"id": "2", "action": "join"}), "join")])
def test_action_after_or_next_to_it_is_unchecked_too(tmp_path, change, field):
    """The ring is not a part of the step of the pin, but in its way or not."""
    items = {i.step: i for i in run_checks(load(described(tmp_path, change)))}
    assert items["9"].id == "9.not_yet" and items["9"].status == UNCHECKED and field in items["9"].reason


@pytest.mark.parametrize("on, field", [("8b", "mode"), ("9", "tool")])
def test_hold_and_the_pin_that_relies_on_it_go_together(tmp_path, on, field):
    def change(d):
        d["steps"][0]["installed"].remove("low")
        d["steps"][1:1] = [{"id": "8", "action": "place", "part": "low"}, {"id": "8b", "action": "hold", "part": "low", "for_holes": ["b"]}]
        d["steps"][3]["aligned_by"] = "8b"
        next(s for s in d["steps"] if s["id"] == on)[field] = "x"
    assert load(described(tmp_path, change)).later == {"8b": [field], "9": [field]}


@pytest.mark.parametrize("value", ["false", 0, None])
def test_hole_is_modelled_or_not(tmp_path, value):
    with pytest.raises(PackageError, match="modelled must be"):
        load(described(tmp_path, lambda d: d["holes"][1].update(modelled=value)))


def test_part_that_comes_with_a_screw_is_not_a_stop(tmp_path):
    def change(d):
        d["steps"][0]["installed"].remove("ring")
        d["steps"][1]["with"] = ["ring"]
        d["steps"].append({"id": "10", "action": "hold", "part": "low", "for_holes": ["b"]})
    pkg = load(described(tmp_path, change))
    asked = req.requirements(pkg)
    assert "ring" in Session(pkg).not_fixed("10", ("loose",)) and asked["before.10"]["ring"] == "loose" and asked["parts.ring"]["fixed"] == "with pin"


@pytest.mark.parametrize("field", sorted(TOP))
def test_table_that_is_not_used_yet_is_said(tmp_path, field):
    r = check_assembly(described(tmp_path, lambda d: d.update({field: {"x": 1}})), images=False)
    assert f"说明里的 {field} 本版没有查" in r["verdict"]["why_not_pass"] and field in r["requirements"]["entries"]
    assert r["counts"]["pass"] > 0                          # the actions do not depend on it


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_action_of_a_new_kind_is_unchecked(tmp_path, action):
    def change(d):
        d["steps"].append({"id": "10", "action": action})
    r = check_assembly(described(tmp_path, change), images=False)
    assert [i["status"] for i in r["items"] if i["step"] == "10"] == [UNCHECKED]
    assert "有 1 个动作用到了本版还不会查的写法" in r["verdict"]["why_not_pass"]
    with pytest.raises(PackageError, match="needs id and action"):
        load(described(tmp_path / "old", change, "pac.assembly/1"))


def test_part_that_comes_with_the_screw_is_installed_by_it(tmp_path):
    def change(d):
        d["steps"][0]["installed"].remove("ring")
        d["steps"][1]["with"] = ["ring"]
    pkg = load(described(tmp_path, change))
    assert pkg.installed_at_end() == ["top", "low", "pin", "ring"]
    with pytest.raises(PackageError, match="unknown part 'nut'"):
        load(described(tmp_path / "x", lambda d: d["steps"][1].update({"with": ["nut"]})))


MM = {"source": "drawing"}
BESIDE = {**PARTS, "scr": cyl(1, 7, 13, 6, 6)}


def _head(d):           # the screw in place has a head, its model has none
    d["parts"]["scr"]["spec"] = "s"
    d["standard_parts"]["s"] = {"diameter": MM | {"value": 2}, "length": MM | {"value": 6}, "head_diameter": MM | {"value": 5.5}}


def _undrawn(on):
    return lambda d: d["holes"].append(hole("c", on, 12, 10.5) | {"from": [6, 6, 12], "to": [6, 6, 10.5], "modelled": False})


def _plug(d):
    d["steps"].insert(1, {"id": "5", "action": "connect", "plug": "usb"})


@pytest.mark.parametrize("change, field", [
    (_head, "head_diameter"), (_undrawn("lid"), "modelled"), (_undrawn("scr"), "modelled"), (_plug, "connect"),
    (lambda d: d.update(stackups=[{"id": "h", "moves": "low"}]), "stackups"), (lambda d: d.update(stackups=[{"id": "h", "moves": ["x", "lid"]}]), "stackups"),
    (lambda d: d["parts"]["low"].update(model="envelope", kind="bought"), "model"),
    (lambda d: d["steps"][1].update(located_by=["top"]), "located_by")])
def test_what_is_said_of_a_part_reaches_every_action_it_is_there_for(tmp_path, change, field):
    build(tmp_path, BESIDE | {"lid": plate(10.5, 12, 13, half=9)}, HOLES[:2], before=[{"id": "8", "action": "place", "part": "lid"}])
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    pkg = load(tmp_path)
    assert all(field in pkg.later[n] for n in ("8", "9")) and {i.status for i in run_checks(pkg)} == {UNCHECKED}


@pytest.mark.parametrize("value", ["yes", None, 1])
def test_tool_is_straight_or_not(tmp_path, value):
    with pytest.raises(PackageError, match="straight: must be true or false"):
        load(described(tmp_path, lambda d: d["tools"]["rod"].update(straight=value)))
