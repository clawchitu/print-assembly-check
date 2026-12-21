"""Fields a description may use before the engine can: whatever uses one is unchecked, never judged without it."""
import json

import build123d as bd
import pytest
from synth import build, cyl, hole, plate

from pac import requirements as req
from pac.core import UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.later import ACTIONS, RULE_KEYS, STEP, TOP
from pac.locating import Session
from pac.package import PackageError, load
from pac.store import issue

PARTS = {"top": plate(7, 10), "low": plate(0, 3), "ring": plate(10.2, 11, 2.4, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def described(root, change, schema="pac.assembly/2"):
    build(root, PARTS, HOLES, pin=cyl(1.0, -1, 11), insert={"axis": {"point": [0, 0, 11], "dir": [0, 0, -1]}})
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": schema}
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


CASES = [(lambda d, k=k: d["steps"][1].update({k: "x"}), k) for k in sorted(STEP)]


@pytest.mark.parametrize("change, field", CASES)
def test_action_that_uses_it_is_unchecked(tmp_path, change, field):
    root = described(tmp_path, change)
    pkg = load(root)
    items = run_checks(pkg)
    assert [(i.id, i.status) for i in items] == [("9.not_yet", UNCHECKED)] and field in items[0].reason
    plain = req.requirements(load(described(tmp_path / "plain", lambda d: None)))
    assert req.differences(plain, req.requirements(pkg))           # and it is something a person agrees to
    with pytest.raises(PackageError, match="unknown field"):
        load(described(tmp_path / "old", change, "pac.assembly/1"))


def test_orient_says_nothing_about_what_comes_after(tmp_path):
    """How the whole thing lies is looked at where it is said; a pin goes in along its axis all the same."""
    items = run_checks(load(described(tmp_path, lambda d: d["steps"].insert(1, {"id": "2", "action": "orient"}))))
    assert [i.id for i in items if i.check == "not_yet"] == ["2.not_yet"] and any(i.step == "9" and i.status == "pass" for i in items)


@pytest.mark.parametrize("on, field", [("8b", "mode"), ("9", "gravity")])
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


def test_part_drawn_as_it_is_has_all_its_holes(tmp_path):
    with pytest.raises(PackageError, match="drawn as it is"):
        load(described(tmp_path, lambda d: d["holes"][1].update(modelled=False)))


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
    r = check_assembly(described(tmp_path, lambda d: d.update({field: [GUESS] if field == "stackups" else {"x": 1}})), images=False)
    assert f"说明里的 {field} 本版没有查" in r["verdict"]["why_not_pass"] and field in r["requirements"]["entries"]
    assert r["counts"]["pass"] > 0                          # the actions do not depend on it


@pytest.mark.parametrize("key", sorted(RULE_KEYS))
def test_rule_that_is_not_used_yet_is_said(tmp_path, key):
    r = check_assembly(described(tmp_path, lambda d: d.update(rules={key: 1, "tip_min_gap": 2})), images=False)
    assert f"说明里的 rules.{key} 本版没有查" in r["verdict"]["why_not_pass"] and r["requirements"]["entries"]["rules"] == {key: 1}
    assert r["requirements"]["entries"]["limits"]["tip_min_gap"] == 2


@pytest.mark.parametrize("rules, why", [({"tip_mingap": 1}, "unknown field"), ({"tip_min_gap": -1}, "0 or more"), ({"min_gap": "1"}, "0 or more")])
def test_rules_are_known_and_numbers(tmp_path, rules, why):
    with pytest.raises(PackageError, match=why):
        load(described(tmp_path, lambda d: d.update(rules=rules)))


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_action_of_a_new_kind_is_unchecked(tmp_path, action):
    def change(d):
        d["steps"].append({"id": "10", "action": action})
        if action == "join":
            d["steps"].insert(0, {"id": "0", "action": "state", "in": "bench", "installed": ["ring"]})
            d["steps"][1]["installed"].remove("ring")
            d["steps"][-1]["sub"] = "bench"
    r = check_assembly(described(tmp_path, change), images=False)
    assert [i["status"] for i in r["items"] if i["step"] == "10"] == [UNCHECKED]
    assert "有 1 个动作用到了本版还不会查的写法" in r["verdict"]["why_not_pass"]
    with pytest.raises(PackageError, match="needs id and action|unknown field 'in'"):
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


def _plug(d):
    d["steps"].insert(1, {"id": "5", "action": "connect", "plug": "usb"})


def _beside(root, change):
    build(root, BESIDE | {"lid": plate(10.5, 12, 13, half=9)}, HOLES[:2], before=[{"id": "8", "action": "place", "part": "lid"}])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


@pytest.mark.parametrize("change, field", [(_plug, "connect")])
def test_what_is_said_of_a_part_reaches_every_action_it_is_there_for(tmp_path, change, field):
    pkg = load(_beside(tmp_path, change))
    assert all(field in pkg.later[n] for n in ("8", "9")) and {i.status for i in run_checks(pkg)} == {UNCHECKED}


@pytest.mark.parametrize("value", ["yes", None, 1])
def test_tool_is_straight_or_not(tmp_path, value):
    with pytest.raises(PackageError, match="straight: must be true or false"):
        load(described(tmp_path, lambda d: d["tools"]["rod"].update(straight=value)))


GUESS = {"id": "h", "label": "多高", "dim": {"value": 3.2, "source": "estimated", "range": [1.8, 4.3]}, "dir": [0, 0, 1], "moves": "low", "relative_to": "top"}


def test_part_whose_place_is_a_guess_is_judged_where_it_is_drawn(tmp_path):
    """And that is said, of the action and of the whole."""
    r = check_assembly(_beside(tmp_path, lambda d: d.update(stackups=[GUESS | {"moves": ["scr", "low"]}])), images=False)
    assert r["actions"]["9"]["as_drawn"] == [{"id": "h", "label": "多高", "value": 3.2, "range": [1.8, 4.3]}] and r["actions"]["1"]["as_drawn"] == []
    assert all("stackups" in i["depends_on"] for i in r["items"]) and issue(r, tmp_path / "report", "9.path")["as_drawn"][0]["id"] == "h"
    assert "多高：画的是 3.2，可能是 1.8–4.3（第 8、9 步）" in (tmp_path / "report" / "summary.md").read_text(encoding="utf-8")
    assert r["verdict"]["whole"] != "pass" and "说明里的 stackups 本版没有查" in r["verdict"]["why_not_pass"]


@pytest.mark.parametrize("change, why", [
    ({"moves": "lwo"}, "unknown part 'lwo'"), ({"moves": []}, "must name a part"), ({"moves": "top"}, "not the one it is measured from"), ({"relative_to": None}, "unknown part"),
    ({"dir": [0, 0, 0]}, "must not be zero"), ({"dim": "3"}, "expected a number"), ({"mvoes": "low"}, "unknown field"), ({"id": "a b"}, "id may only")])
def test_guessed_place_that_is_written_wrong(tmp_path, change, why):
    with pytest.raises(PackageError, match=why):
        load(described(tmp_path, lambda d: d.update(stackups=[GUESS | change])))


@pytest.mark.parametrize("value", [{}, "", 0, False, None])
def test_guessed_places_are_a_list(tmp_path, value):
    with pytest.raises(PackageError, match="expected a list"):
        load(described(tmp_path, lambda d: d.update(stackups=value)))


HEADED = cyl(1, 0, 8) + cyl(2.2, 8, 10)


def _next_to(root, shape, said, gone_in=True):
    """A screw off to the side that went in before, or that has been there from the start."""
    screw = bd.Pos(40, 0, 0) * shape
    own = hole("own", "ring", 0, 0) | {"from": [40, 0, 8], "to": [40, 0, 5]}
    before = [{"id": "3", "action": "insert", "part": "scr", "axis": {"point": [40, 0, 8], "dir": [0, 0, -1]}, "through": ["own"]}] if gone_in else []
    build(root, {**PARTS, "scr": screw}, [*HOLES, own] if gone_in else HOLES, through=["a", "b"], before=before)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["scr"]["spec"] = "scr"
    d["standard_parts"].setdefault("scr", {"diameter": MM | {"value": 2}, "length": MM | {"value": 10}})
    d["standard_parts"]["scr"] |= {k: MM | {"value": v} for k, v in said.items()}
    f.write_text(json.dumps(d), encoding="utf-8")
    return check_assembly(root, images=False), (root / "report" / "summary.md").read_text(encoding="utf-8")


def _statuses(r):
    return {i["id"]: i["status"] for i in r["items"] if i["step"] == "9"}


@pytest.mark.parametrize("shape, height, gone_in, left, pin", [
    (HEADED, 2, True, {}, "pass"),                                                      # held against the model where it goes in
    (HEADED, 2, False, {"scr": ["diameter", "length", "head_diameter", "head_height"]}, None),                # nothing puts it in
    (HEADED, 3, True, {"scr": ["head_height"]}, "fail"), (cyl(1, 0, 10), 2, True, {"scr": ["head_diameter", "head_height"]}, "fail")])
def test_sizes_next_to_an_action(tmp_path, shape, height, gone_in, left, pin):
    """The action is judged with the screw as it is drawn. Whether that is what the description says is asked where the
    screw goes in; a size its model was not found to have is said next to every action that has it there, and for the whole."""
    r, text = _next_to(tmp_path / "said", shape, {"head_diameter": 4.4, "head_height": height}, gone_in)
    plain, plain_text = _next_to(tmp_path / "plain", shape, {}, gone_in)
    assert _statuses(r) == _statuses(plain) and "pass" in _statuses(r).values()
    assert r["actions"]["9"]["not_compared"] == left and plain["actions"]["9"]["not_compared"] == {}
    why = "有 1 个标准件的尺寸没和模型核对，或对不上"
    assert r["verdict"]["whole"] != "pass" and (why in r["verdict"]["why_not_pass"]) == bool(left) and why not in plain["verdict"]["why_not_pass"]
    assert ("和模型核对" in text) == bool(left) and "和模型核对" not in plain_text
    assert next((i["status"] for i in r["items"] if i["id"] == "3.pin"), None) == pin


def test_screw_whose_own_action_is_not_checked_yet_was_not_measured_at_all(tmp_path):
    """Its diameter and length are open too, whatever the action was not checked for."""
    _next_to(tmp_path, HEADED, {})
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["standard_parts"]["scr"]["diameter"]["value"] = 6
    assert "3.pin" in {i["id"] for i in _again(f, d)["items"]} and _again(f, d)["actions"]["9"]["not_compared"] == {}
    next(s for s in d["steps"] if s["id"] == "3")["gravity"] = "z"
    assert _again(f, d)["actions"]["9"]["not_compared"] == {"scr": ["diameter", "length"]}


def _again(f, d):
    f.write_text(json.dumps(d), encoding="utf-8")
    return check_assembly(f.parent, images=False)


def test_head_that_is_drawn_and_in_the_way_is_found(tmp_path):
    build(tmp_path, {**PARTS, "scr": bd.Pos(0, 0, 14) * bd.Rot(0, 90, 0) * HEADED}, HOLES)
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["scr"]["spec"] = "s"
    d["standard_parts"]["s"] = {"diameter": MM | {"value": 2}, "length": MM | {"value": 10}, "head_diameter": MM | {"value": 4.4}}
    f.write_text(json.dumps(d), encoding="utf-8")
    assert {i.id: i.status for i in run_checks(load(tmp_path))}["9.path"] == "fail"
