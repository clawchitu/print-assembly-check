"""What a failure rests on: numbers, limits with where they come from, and points in the assembly."""
import ast
import json
import math
from importlib import import_module
from pathlib import Path

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate
from test_categories import BOTH_TIGHT, CASES, HOLD, HOLES, PARTS, TIGHT
from test_gears import pair
from test_plug import plug, wall
from test_second_look import screwed as other_size
from test_route import block, frame, put
from test_stackups import stack
from variants import VARIANTS, _json, _load, _save, _write

from pac import core
from pac.core import FAIL, FAILURES, LOW, failed
from pac.engine import check_assembly, run_checks
from pac.evidence import BASIS_ZH, ENGINE, engine_limit, rule_limit
from pac.package import load

SRC = Path(__file__).resolve().parents[1] / "src" / "pac"
MORE = {
    "double_tight": lambda t: check(build(t, BOTH_TIGHT, TIGHT))["press"],
    "loose_part": lambda t: check(build(t, PARTS, HOLES, **HOLD))["entry"],
    "no_locator": lambda t: check(build(t, PARTS, HOLES, **HOLD), "8b")["locating"],
    "blocked_removable": lambda t: check(build(t, {**PARTS, "stop": box(-3, 3, -3, 3, -4, -1.2)}, HOLES))["removal"],
    "hole_mismatch": lambda t: check(build(t, {**PARTS, "low": plate(0, 3, x=0.3)}, HOLES))["holes"],
}


def complete(i):
    ev = i.evidence
    assert ev.measurements and ev.limits and ev.anchors and ev.parts + ev.holes or i.check == "pin" and ev.measurements, i.id
    for m in ev.measurements:
        assert m["key"] and m["label"] and m["unit"] and ("value" in m or "range" in m)
        assert m["source"] in ("geometry", "computed", "measured", "drawing", "model", "estimated")
        assert all(math.isfinite(v) for v in [m.get("value", 0), *m.get("range", [])])
    for x in ev.limits:
        assert x["source"] in ("package", "engine", "computed") and x["basis"] in BASIS_ZH and x["basis_zh"] and x["op"] in ("<=", ">=", "<", ">")
    keys = [m["key"] for m in ev.measurements]
    assert len(set(keys)) == len(keys) and {a["measurement"] for a in ev.anchors if "measurement" in a} <= set(keys)


MORE["mesh_shallow"] = lambda root: pair(root, coef=0.85, change=lambda d: d.update(rules={"gear_min_depth_coef": 2.0}))["gear.g.mesh"]
MORE["floats"] = lambda root: pair(root, above=1.25)["gear.g.float"]
MORE["range_too_close"] = lambda root: stack(root, (4.9, 6.5), lid=12.3)
MORE["adrift"] = lambda root: check(build(root, {**PARTS, "x": box(15, 19, -2, 2, 2, 8)}, HOLES, after=[{"id": "10", "action": "place", "part": "x"}]), "10")["held"]
MORE["falls_out"] = lambda root: check(build(root, PARTS, HOLES))["held"]
MORE["direction_blocked"] = lambda root: put(root, {"bar": box(43, 52, -2, 2, 14, 15)}, block())["path"]
MORE["size_mismatch"] = lambda root: other_size(root, 2.2)["fits"]
MORE["passage_small"] = lambda root: put(root, {"fr": frame(0.3)}, block())["passage"]


def test_every_kind_of_failure_is_made_here():
    assert set(CASES) | set(MORE) == {kind for _, kind in FAILURES}


@pytest.mark.parametrize("kind", {**CASES, **MORE})
@pytest.mark.usefixtures("alone")
def test_every_failure_says_what_it_rests_on(tmp_path, kind):
    i = {**CASES, **MORE}[kind](tmp_path)
    assert (i.status, i.failure) == (FAIL, kind)
    complete(i)


@pytest.mark.parametrize("name", [n for n in VARIANTS if n != "original"])
def test_versions_of_step_14(tmp_path, name):
    for i in run_checks(load(VARIANTS[name](tmp_path / "p"))):
        if i.status == FAIL:
            complete(i)
        else:
            assert not i.evidence.measurements and not i.evidence.limits and not i.evidence.anchors


def test_plug_that_does_not_go_in(tmp_path):
    complete(plug(tmp_path, {"rib": wall(58.5)}))


def broken(ev):
    """The limits that the number they are held against does not keep, whatever its range."""
    ops = {"<=": lambda lo, hi, x: lo > x, "<": lambda lo, hi, x: lo >= x, ">=": lambda lo, hi, x: hi < x, ">": lambda lo, hi, x: hi <= x}
    by = {m["key"]: m.get("range") or [m["value"]] * 2 for m in ev.measurements}
    return [x["key"] for x in ev.limits if "measurement" in x and ops[x["op"]](*by[x["measurement"]], x["value"])]


@pytest.mark.parametrize("kind", {**CASES, **MORE})
@pytest.mark.usefixtures("alone")
def test_measured_number_breaks_its_limit(tmp_path, kind):
    """The page shows a number next to its limit: they have to contradict each other."""
    ev = {**CASES, **MORE}[kind](tmp_path).evidence
    assert broken(ev), [(m["key"], m.get("value", m.get("range"))) for m in ev.measurements]


def limits(ev):
    return {x["key"]: (x["op"], x["value"]) for x in ev.limits}


def test_limits_are_those_of_the_described_fit_of_each_hole(tmp_path):
    clash = check(build(tmp_path / "a", {**PARTS, "low": plate(0, 3, 1.8)}, [HOLES[0], hole("b", "low", 3, 0, 1.8, "slip")]))["press"]
    assert clash.failure == "clash" and limits(clash.evidence) == {"tight_max_interference.b": (">=", -0.1)}
    screw = check(build(tmp_path / "b", PARTS, [HOLES[0], hole("b", "low", 3, 0, 2.2, "self_tap")]))["fits"]
    assert limits(screw.evidence)["self_tap_bites.b"] == ("<", 0) and broken(screw.evidence) == ["self_tap_bites.b"]
    two = check(build(tmp_path / "c", {"top": plate(7, 10, 2.2), "low": plate(0, 3, 2.0)},
                      [hole("a", "top", 10, 7, 2.2, "tight"), hole("b", "low", 3, 0, 2.0, "slip")]))["fits"]
    assert broken(two.evidence) == ["tight_max_clearance.a", "tight_max_clearance.b"]


def test_depth_shown_is_the_one_judged(tmp_path):
    """The tip is in the entry chamfer only: 0 of straight wall, not the least that would do."""
    low = box(-10, 10, -10, 10, 0, 3) - cyl(1.1, -1, 4) - bd.Pos(0, 0, 2.5) * bd.Cone(1.1, 2.1, 1)
    i = check(build(tmp_path, {**PARTS, "low": low}, HOLES, pin=cyl(1, 2.4, 11)))["fits"]
    assert i.failure == "not_engaged" and i.evidence.measurements[0]["value"] == 0


def test_tool_that_meets_something_further_in(tmp_path):
    """Following the pin the tool meets the bottom of the cup. Nothing stands at the end of the pin: that is not a gap of 0."""
    cup = box(-3, 3, -3, 3, -6, -1.2) - cyl(0.95, -5, 0)
    i = check(build(tmp_path, {**PARTS, "cup": cup}, HOLES))["removal"]
    got = {m["key"]: m["value"] for m in i.evidence.measurements}
    assert got["tool_follow_from_entry"] == 16 and "tool_gap_from_entry" not in got and got["tool_gap"] == 4
    assert {"tool_gap_needed", "tool_follow_from_entry_needed", "pin_travel_needed"} <= set(broken(i.evidence))
    assert "0.00" not in i.summary


def test_way_of_the_tool_is_what_to_change_when_nothing_else_is_in_it(tmp_path):
    """A ring between the plates that the pin passes and the tool, which is wider than the pin, does not."""
    root = build(tmp_path, {**PARTS, "ring": box(-3, 3, -3, 3, 4, 6) - cyl(1.02, 3, 7)}, HOLES)
    f = root / "assembly.json"
    f.write_text(f.read_text(encoding="utf-8").replace("1.7", "2.1"), encoding="utf-8")
    i = check(root)["removal"]
    assert i.status == FAIL and i.evidence.parts == ["ring"] and "tool_follow" in {m["key"] for m in i.evidence.measurements}
    assert all(s["text"] for s in i.suggestions) and any("5.00 mm 就碰到 ring" in s["text"] for s in i.suggestions)


def test_distances_of_the_way_out_are_what_they_say(tmp_path):
    """Pin -1..11, the last bore ends at 0, the stop reaches down to -9. What the engine adds is said, not hidden."""
    i = check(build(tmp_path, {**PARTS, "stop": box(-3, 3, -3, 3, -9, -4)}, HOLES))["removal"]
    lim = {x["key"]: x for x in i.evidence.limits}
    assert lim["tool_gap_needed"]["value"] == 8 and lim["pin_travel_needed"]["value"] == 11 + lim["exit_more"]["value"]
    assert "余量 0.5 mm" in lim["pin_travel_needed"]["basis_zh"] and lim["exit_more"]["basis"] == "guess"


def test_thick_part_of_the_pin_is_shown_where_it_is_the_one_in_the_hole(tmp_path):
    pin = cyl(1, -1, 8) + cyl(1.5, 7, 11)
    i = check(build(tmp_path, {**PARTS, "top": plate(7, 10, 3.2)}, [hole("a", "top", 10, 7, 3.2, "tight"), HOLES[1]], pin=pin))["fits"]
    got = {m["key"]: m.get("value", m.get("range")) for m in i.evidence.measurements}
    assert got["pin_here.a"] == 3 and got["clearance.a"] == [0.2, 0.2]


def test_point_of_a_tight_hole_names_its_length(tmp_path):
    parts = {"top": plate(6, 10, 3.0), "low": plate(0, 3, 2.0)}
    holes = [hole("a", "top", 10, 6, 3.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]
    i = check(build(tmp_path, parts, holes, pin=cyl(1, -1, 5) + cyl(1.5, 5, 11)))["press"]
    assert i.failure == "double_tight" and [a["measurement"] for a in i.evidence.anchors] == ["tight_length.a", "tight_length.b"]


def test_what_fills_a_hole_and_what_is_missing_of_it_are_shown_there(tmp_path):
    film = box(-10, 10, -10, 10, 0, 30) - cyl(1.1, 0.2, 31)
    i = check(build(tmp_path, {"low": film}, [hole("b", "low", 30, 0)], pin=cyl(1, 1, 31), insert={"axis": {"point": [0, 0, 30], "dir": [0, 0, -1]}}))["holes"]
    at = {a["measurement"]: a["at"][2] for a in i.evidence.anchors}
    assert 0 <= at["filled.b"] <= 0.2 and 0 <= at["too_short.b"] <= 0.2


def test_contact_on_two_sides_is_shown_on_one_of_them(tmp_path):
    """The head of a screw comes down on two posts: the point is on a post, not between them."""
    posts = box(-4, -1.5, -1, 1, 10, 15) + box(1.5, 4, -1, 1, 10, 15)
    i = check(build(tmp_path, {**PARTS, "posts": posts}, HOLES, pin=cyl(1, -1, 11) + cyl(2, 11, 13)))["path"]
    assert abs(i.evidence.anchors[0]["at"][0]) == pytest.approx(1.75, abs=0.1) and i.evidence.parts == ["posts"]


@pytest.mark.usefixtures("alone")
def test_point_of_contact_is_where_they_touch(tmp_path):
    pin = cyl(1, -1, 11) + cyl(2, 11, 13)
    size = {"value": 14, "source": "drawing"}
    side = check(build(tmp_path / "a", {**PARTS, "clip": box(1.5, 4, -3, 3, 14, 15)}, HOLES, pin=pin, length=size))["path"]
    point, = side.evidence.anchors
    assert point["part"] == "clip" and point["at"][0] == pytest.approx(1.75, abs=0.01) and point["at"][2] == pytest.approx(15, abs=0.02)
    head = check(build(tmp_path / "b", {**PARTS, "low": plate(0, 3, 1.8)}, HOLES))["path"]
    assert head.evidence.parts == ["low"] and head.evidence.holes == ["b"]
    x = box(-9, 9, -2, 2, 4, 6) + box(-9, -6, -2, 2, 4, 8) + box(6, 9, -2, 2, 4, 8)
    both = check(build(tmp_path / "c", {**PARTS, "x": x}, HOLES, after=[{"id": "10", "action": "place", "part": "x"}]), "10")["final_clear"]
    top = next(a for a in both.evidence.anchors if a["part"] == "top")
    assert 6 < abs(top["at"][0]) < 9 and 7 < top["at"][2] < 8


def test_faults_say_what_is_wrong_and_where(tmp_path):
    split = {"top": plate(0, 10) - box(-3, 3, -3, 3, 2, 3) - box(-3, 3, -3, 3, 6, 8.5)}
    i = check(build(tmp_path / "a", split, [hole("a", "top", 10, 0)]))["holes"]
    assert {a["measurement"]: a["at"][2] for a in i.evidence.anchors if "split" in a["measurement"]} == {"split.a": 2.5, "split.a.2": 7.25}
    gone = check(build(tmp_path / "b", {**PARTS, "low": plate(-4, -1)}, HOLES))["holes"]
    assert gone.evidence.measurements[0]["value"] == 0 and broken(gone.evidence)
    off = check(build(tmp_path / "c", PARTS, HOLES, pin=cyl(1, -1, 11, x=5)))["pin"]
    assert [m["key"] for m in off.evidence.measurements] == ["pin_axis_offset"] and off.evidence.anchors[0]["at"][0] == 5
    for n, pin in (("d", bd.Pos(0, 0, 5) * bd.Rot(5, 0, 0) * bd.Cylinder(1, 12)), ("e", box(-.9, .9, -.9, .9, -1, 11))):
        odd = check(build(tmp_path / n, PARTS, HOLES, pin=pin))["pin"]
        assert odd.evidence.measurements[0]["key"] == "not_round" and "偏 0.00" not in odd.summary and "直径" not in odd.summary


def test_holes_with_the_same_name_are_kept_apart(tmp_path):
    h = [hole("a", "top", 10, 7, 1.95, "tight"), hole("b", "low", 3, 0, 1.8, "tight")]
    for x in h:
        x["label"] = "轴孔"
    i = check(build(tmp_path, {"top": plate(7, 10, 1.95), "low": plate(0, 3, 1.8)}, h))["press"]
    assert i.failure == "clash" and i.evidence.holes == ["b"] and broken(i.evidence) == ["tight_max_interference.b"]


def test_estimated_sizes_are_called_so(tmp_path):
    guess = {"value": 2, "source": "estimated", "range": [1.9, 2.05]}
    i = check(build(tmp_path, PARTS, HOLES, diameter=guess, **HOLD), "8b")["locating"]
    assert i.evidence.limits[0]["basis"] == "guess" and i.evidence.measurements[-1]["source"] == "estimated"


def test_every_number_the_engine_judges_by_has_a_source():
    """A new constant without a row, or a row without a reason, is not let through."""
    found = set()
    for f in ("bands", "geom", "holes", "context", "fits", "locating", "removal", "checks", "rough", "overrun", "washers", "sizes", "head", "route", "motion", "gears", "stackups", "together", "plug", "held", "dumbbell", "sleeves", "cavity", "odds", "shallow"):
        for node in ast.parse((SRC / f"{f}.py").read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float)):
                found |= {f"{f}.{t.id}" for t in node.targets}
    assert found == set(ENGINE)
    for name, (label, _, basis, why) in ENGINE.items():
        assert label and basis in BASIS_ZH and why
        module, const = name.split(".")
        shown = engine_limit(name)["value"]
        assert shown == pytest.approx(getattr(import_module(f"pac.{module}"), const) * (100 if ENGINE[name][1] == "%" else 1))


def test_limit_of_the_package_that_is_looser_than_ours_is_marked(tmp_path):
    root = build(tmp_path, PARTS, HOLES)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    assert rule_limit(load(root), "slip_max_clearance")["source"] == "engine"
    d["fit_rules"] = {"slip_max_clearance": 0.6, "tight_max_clearance": 0.02, "tight_max_interference": 0.05}
    f.write_text(json.dumps(d), encoding="utf-8")
    pkg = load(root)
    for key, op, counting, looser in (
            ("slip_max_clearance", "<=", False, True), ("tight_max_interference", ">=", False, False),
            # 0.02 instead of 0.05: stricter for a hole that should be tight, looser for one that should slip, fewer count as tight
            ("tight_max_clearance", "<=", False, False), ("tight_max_clearance", ">", False, True), ("tight_max_clearance", "<=", True, True)):
        x = rule_limit(pkg, key, op, counting=counting)
        assert x["source"] == "package" and x.get("looser_than_default", False) == looser and "引擎默认" in x["basis_zh"]


def test_points_of_step_14(tmp_path):
    items = {i.id: i for i in run_checks(load(VARIANTS["original"](tmp_path / "p")))}
    for i in items.values():
        if i.status == FAIL:
            complete(i)
    gap = items["14c.removal"].evidence
    point, = gap.anchors
    assert point["at"][2] == pytest.approx(13.20, abs=0.02) and point["to"][2] == pytest.approx(9.55, abs=0.02)
    size = next(m["value"] for m in gap.measurements if m["key"] == "tool_gap")
    assert math.dist(point["at"], point["to"]) == pytest.approx(size, abs=0.02) == 3.65


def test_points_turn_with_the_assembly(tmp_path):
    """They are in the frame of the package, not in the one a check works in."""
    root = VARIANTS["original"](tmp_path / "p")
    before = {i.id: i for i in run_checks(load(root))}
    move = bd.Pos(12, -7, 30) * bd.Rot(35, 20, 50)

    def turn(p, free=False):
        v = (move * bd.Pos(*p)).position - ((move * bd.Pos(0, 0, 0)).position if free else bd.Vector(0, 0, 0))
        return [v.X, v.Y, v.Z]
    d = _json(root)
    for n in d["parts"]:
        _save(root, n, move * _load(root, n))
    for h in d["holes"]:
        h["from"], h["to"] = turn(h["from"]), turn(h["to"])
    for s in d["steps"]:
        if "axis" in s:
            s["axis"] = {"point": turn(s["axis"]["point"]), "dir": turn(s["axis"]["dir"], free=True)}
    _write(root, d)
    after = {i.id: i for i in run_checks(load(root))}
    assert {k: i.status for k, i in after.items()} == {k: i.status for k, i in before.items()}
    seen = 0
    for k, i in before.items():
        assert len(i.evidence.anchors) == len(after[k].evidence.anchors)
        for a, b in zip(i.evidence.anchors, after[k].evidence.anchors):
            for end in {"at", "to"} & set(a):
                assert math.dist(turn(a[end]), b[end]) < 0.02, (k, end)
                seen += 1
    assert seen >= 7


def test_small_margin_has_to_say_how_much_is_missing(monkeypatch):
    monkeypatch.setitem(core.FAILURES, ("press", "short"), LOW)
    margin = {"value": 0.5, "limit": 1.0, "short_by": 0.5, "unit": "mm", "estimated_dim": None, "measure": None}
    assert failed("9.press", "9", "", "short", "", {}, [], margin=margin).category == LOW
    with pytest.raises(ValueError):
        failed("9.press", "9", "", "short", "", {}, [])
    with pytest.raises(ValueError):
        failed("9.press", "9", "", "clash", "", {}, [], margin=margin)


def test_report_has_the_fields_on_every_item(tmp_path):
    r = check_assembly(build(tmp_path, BOTH_TIGHT, TIGHT))
    for i in r["items"]:
        assert (i["where"] is None) == (i["status"] != FAIL) and i["margin"] is None
        assert i["images"] == ["section_9.png"]
        assert {"measurements", "limits", "anchors"} <= i.keys()


def test_what_the_page_needs_is_in_fields(tmp_path):
    """Nothing has to be read out of a sentence: how far each hole may be off and whether that has an end,
    what brings the hole to the pin, and which end the pin is pushed from."""
    items = {i.id: i for i in run_checks(load(VARIANTS["original"](tmp_path / "p")))}
    entry = items["14c.entry"]
    assert [x["kind"] for x in entry.details["layers"]] == ["hand", "moving", "fixed"]
    off = {m["key"]: m for m in entry.evidence.measurements}
    assert off["offset.link_a_l.A"]["at_least"] and off["offset.link_a_l.A"]["source"] == "geometry"
    assert "at_least" not in off["offset.palm.A_l.deck"] and entry.evidence.holes == ["link_a_l.A"]
    removal = items["14c.removal"]
    assert [x["from"] for x in removal.details["direct"]] == ["far_end", "entry"]
    assert all(x["from"] in ("far_end", "entry") for x in removal.details["after_removing"])
    assert any("之前还要拆哪些件" in u for u in removal.unknowns) and "只算了平移，转动没查" in items["14b.locating"].unknowns
