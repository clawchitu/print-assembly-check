"""Fields a description may use before the engine can: whatever uses one is unchecked, never judged without it."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac import requirements as req
from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.later import ACTIONS, FITS, HOLE, STEP, TABLE, TOP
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


SIZE = {"value": 2, "source": "drawing"}
CASES = [(lambda d, k=k: d["steps"][1].update({k: "x" if k != "with" else []}), k) for k in sorted(STEP)] + \
        [(lambda d: (d["holes"][1].update(modelled=False), d["parts"]["low"].update(kind="bought", model="envelope")), "modelled")] + [(lambda d, k=k: d["holes"][1].update(fit=k), k) for k in sorted(FITS)] + \
        [(lambda d, k=k: d["standard_parts"]["pin"].update({k: SIZE}), k) for k in sorted(TABLE["standard_parts"])]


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


def test_everything_after_an_orient_is_unchecked(tmp_path):
    """How the whole thing lies decides what falls out from then on."""
    items = {i.step: i for i in run_checks(load(described(tmp_path, lambda d: d["steps"].insert(1, {"id": "2", "action": "orient"}))))}
    assert items["9"].id == "9.not_yet" and items["9"].status == UNCHECKED and "orient" in items["9"].reason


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


def _head(d):           # the screw in place has a head, its model has none
    d["parts"]["scr"]["spec"] = "s"
    d["standard_parts"]["s"] = {"diameter": MM | {"value": 2}, "length": MM | {"value": 6}, "head_diameter": MM | {"value": 5.5}}


def _plug(d):
    d["steps"].insert(1, {"id": "5", "action": "connect", "plug": "usb"})


def _beside(root, change):
    build(root, BESIDE | {"lid": plate(10.5, 12, 13, half=9)}, HOLES[:2], before=[{"id": "8", "action": "place", "part": "lid"}])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


@pytest.mark.parametrize("change, field", [(_head, "head_diameter"), (_plug, "connect")])
def test_what_is_said_of_a_part_reaches_every_action_it_is_there_for(tmp_path, change, field):
    pkg = load(_beside(tmp_path, change))
    assert all(field in pkg.later[n] for n in ("8", "9")) and {i.status for i in run_checks(pkg)} == {UNCHECKED}


HEADED = cyl(1, 0, 8) + cyl(2.2, 8, 10)


@pytest.mark.parametrize("shape, said, hidden", [
    (HEADED, {"head_diameter": 4.4, "head_height": 2}, []),
    (cyl(1, 0, 10), {"head_diameter": 4.4}, ["head_diameter"]),
    (HEADED, {"head_diameter": [4.4, 4.0, 5.4]}, ["head_diameter"]),                    # it may be bigger than drawn
    (HEADED, {"head_diameter": 4.4, "head_height": 3}, ["head_height"]),
    (HEADED, {"head_diameter": 4.4, "width": 3}, ["width"]),                            # nobody can tell what that is
    (cyl(2, 0, 1) - cyl(1.1, -1, 2), {"outer_diameter": 4, "inner_diameter": 2.2, "thickness": 1}, [])])
@pytest.mark.parametrize("tilt", [0, 45])
def test_model_that_shows_what_is_said_of_it(tmp_path, shape, said, hidden, tilt):
    """Another screw, off to the side, put in before; how it lies must not matter."""
    turn = bd.Pos(40, 0, 0) * bd.Rot(0, tilt, 0)
    start, down = turn.position, bd.Plane(turn).z_dir * -1
    own = hole("own", "ring", 0, 0) | {"from": list(start - down * 8), "to": list(start - down * 5)}
    build(tmp_path, {**PARTS, "scr": turn * shape}, [*HOLES, own], through=["a", "b"], before=[{"id": "3", "action": "insert", "part": "scr", "axis": {"point": list(start - down * 8), "dir": list(down)}, "through": ["own"]}])
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["standard_parts"]["scr"] |= {k: MM | ({"value": v[0], "range": v[1:]} if isinstance(v, list) else {"value": v}) for k, v in said.items()}
    f.write_text(json.dumps(d), encoding="utf-8")
    assert load(tmp_path).later.get("9", []) == hidden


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


def _lying(root, head, tip, said=True, off=0.0):
    """The screw that is there lies across, its head towards the way of the pin and drawn `head` high."""
    scr = (cyl(1.2, -12, -9) + cyl(1.5, -9, 0) if tip else cyl(1.5, -12, 0)) + cyl(2.75, 0, head)
    turn = bd.Pos(5, 0, 14) * bd.Rot(0, -90, 0)
    base = box(5, 18, -5, 5, 9, 19) - turn * cyl(1.7, -20, 5)
    own = hole("s", "base", 0, 0, 3.4) | {"from": [5, off, 14], "to": [18, off, 14]}
    build(root, {"top": plate(7, 10, half=4), "low": plate(0, 3), "base": base, "scr": turn * scr}, [*HOLES, own], through=["a", "b"],
          before=[{"id": "3", "action": "insert", "part": "scr", "axis": {"point": [2, off, 14], "dir": [1, 0, 0]}, "through": ["s"]}])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["standard_parts"]["scr"] |= {"diameter": MM | {"value": 3}, "length": MM | {"value": 12 + head}}
    if said:
        d["standard_parts"]["scr"] |= {"head_diameter": MM | {"value": 5.5}, "head_height": MM | {"value": 5}}
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


@pytest.mark.parametrize("tip", [False, True])
def test_head_drawn_too_low(tmp_path, tip):
    """A shank with a thinner end is not all head."""
    assert check(_lying(tmp_path / "real", 5, tip, said=False))["path"].status == FAIL
    assert PASS not in {i.status for i in check(_lying(tmp_path / "low", 1, tip)).values()}


def test_axis_beside_the_screw_shows_nothing(tmp_path):
    assert load(_lying(tmp_path, 5, False, off=1.3)).later["9"] == ["head_diameter", "head_height"]
