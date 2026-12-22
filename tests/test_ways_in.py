"""Straight ways in, set by somebody who did not write the engine: each problem with good cases that have to stay good."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate
from test_head import BIT, turned

from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import check_assembly
from pac.geom import common_volume, digest
from pac.package import load
from pac.requirements import accept


def put(root, fixed, moving, travel=10, direction=(0, 0, -1)):
    """(status of the way in, verdict on the whole) with a locked baseline, so that the whole can pass."""
    root.mkdir()
    data = {"schema": "pac.assembly/2", "name": "one part put in", "units": "mm", "parts": {}, "plan": [{"id": "1", "name": "put in"}],
            "steps": [{"id": "1a", "action": "state", "installed": ["base"]},
                      {"id": "1b", "action": "place", "part": "piece", "path": {"dir": list(direction), "approach_mm": travel}}]}
    for name, shape in (("base", fixed), ("piece", moving)):
        path = root / f"{name}.step"
        bd.export_step(shape, str(path))
        data["parts"][name] = {"file": path.name, "sha256": digest(path)}
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    (root / "baseline.json").write_text(json.dumps(accept(load(root), "synthetic-test")), encoding="utf-8")
    report = check_assembly(root, images=False, store=False)
    assert report["baseline"]["status"] == "locked"
    return next(i["status"] for i in report["items"] if i["check"] == "path"), report["verdict"]["whole"]


def overlap(fixed, moving, z):
    """Worked out at one place, not by the engine's way of choosing places."""
    return common_volume(fixed, bd.Pos(0, 0, z) * moving)[0]


SHELL = box(-6, 6, -6, 6, -1, 11.6) - box(-5, 5, -5, 5, 0, 11)
SHEET = box(-3, 3, -3, 3, 0, 0.6)


def lid_with(width):
    return SHELL - box(-width / 2, width / 2, -width / 2, width / 2, 10, 13)


def test_start_outside(tmp_path):
    assert put(tmp_path / "wide", lid_with(10), SHEET) == (PASS, FAIL)           # it goes in, and out again
    assert put(tmp_path / "from_outside", lid_with(4), SHEET, 12) == (FAIL, FAIL)


def test_start_that_is_already_inside(tmp_path):
    """A 6 by 6 sheet under a window of 4 by 4: from the start that is written it goes, but it cannot get there."""
    assert overlap(lid_with(4), SHEET, 11) > 0
    path, whole = put(tmp_path / "p", lid_with(4), SHEET)
    assert path in (FAIL, UNCHECKED) and whole != PASS


def rail(radius, x, z):
    return bd.Pos(x, 0, z) * bd.Rot(90, 0, 0) * bd.Rot(0, 0, 90) * bd.Cylinder(radius, 8)


@pytest.mark.parametrize("x, z, want", [(2.4, 2.25, (PASS, FAIL)), (1.18, 2.5, (FAIL, FAIL)), (1.18, 2.25, (FAIL, FAIL)), (1.2, 2.25, (PASS, FAIL)), (2.18, 2.25, (PASS, FAIL))])
@pytest.mark.usefixtures("as_drawn")
def test_two_rods_that_pass_each_other(tmp_path, x, z, want):
    """Radii 0.8 and 0.4: at 1.18 they are 0.02 into each other for a moment, at 2.18 there is 0.98 between them."""
    assert (overlap(rail(0.8, x, z), rail(0.4, 0, 0), z) > 0) == (x < 1.2)
    assert put(tmp_path / "p", rail(0.8, x, z), rail(0.4, 0, 0)) == want


@pytest.mark.parametrize("mouth, path, tool", [(20, PASS, PASS), (8, PASS, FAIL), (3.4, FAIL, FAIL)])
def test_screw_and_driver_have_to_get_into_a_deep_tube(tmp_path, mouth, path, tool):
    """Head 3.8, blade 2, handle 16; the tube is 20 wide and open only at its far end."""
    parts = {"cover": plate(7, 10, 2.6), "base": plate(0, 3, 1.6), "guide": cyl(12, 10, 127) - cyl(10, 9, 125) - cyl(mouth / 2, 124, 128)}
    build(tmp_path, parts, [hole("a", "cover", 10, 7, 2.6, "loose"), hole("b", "base", 3, 0, 2, "thread")], pin=cyl(1, -1, 10) + cyl(1.9, 10, 11.4))
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["standard_parts"]["pin"].update(head_diameter=3.8, head_height=1.4)
    d["tools"]["driver"] = {"straight": True, "diameter": 2, "reach": 50, "handle_diameter": 16}
    d["steps"][-1]["tool"] = "driver"
    f.write_text(json.dumps(d), encoding="utf-8")
    r = check(tmp_path)
    assert (r["path"].status, r["tool"].status) == (path, tool)


def test_sliding_along_walls_without_play(tmp_path):
    channel = box(-6, 6, -6, 6, -1, 12) - box(-3, 3, -3, 3, 0, 13)
    assert put(tmp_path / "square", channel, box(-3, 3, -3, 3, 0, 6), 14)[0] == PASS
    assert put(tmp_path / "round", box(-6, 6, -6, 6, -1, 12) - cyl(3, 0, 13), cyl(3, 0, 6), 14)[0] == PASS


def test_from_the_side_into_a_pocket(tmp_path):
    base = box(-10, 10, -10, 10, -2, 0) + box(-10, -4, -10, 10, 0, 30) + box(-4, 4, -10, 10, 8, 10)
    assert put(tmp_path / "p", base, box(-3, 3, -3, 3, 1, 7), 8, (-1, 0, 0))[0] == PASS


CLOSED = box(-6, 6, -6, 6, -1, 20) - box(-5, 5, -5, 5, 0, 19)


@pytest.mark.parametrize("fixed, want", [(CLOSED, UNCHECKED), (CLOSED - box(4, 7, -4, 4, 9, 15), PASS)], ids=["closed", "window"])
def test_start_in_a_pocket_with_a_window_at_its_side(tmp_path, fixed, want):
    path, whole = put(tmp_path / "p", fixed, box(-3, 3, -3, 3, 0, 4))
    assert path == want and (want == PASS or whole != PASS)


PLATES, HOLES = {"top": plate(7, 10), "low": plate(0, 3)}, [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


@pytest.mark.parametrize("z", [40, 312])
def test_beam_beyond_the_start_of_a_pin(tmp_path, z):
    r = check(build(tmp_path, {**PLATES, "beam": box(-3, 3, -3, 3, z, z + 1)}, HOLES))["path"]
    assert r.status == PASS and "从侧面拿进来" in r.summary and r.details["side_travel_mm"] > 0


def test_beam_within_the_way_that_is_said(tmp_path):
    assert check(build(tmp_path, {**PLATES, "beam": box(-3, 3, -3, 3, 15, 16)}, HOLES))["path"].status == FAIL


def test_beam_far_above_a_screw(tmp_path):
    r = turned(tmp_path, {"beam": box(-3, 3, -3, 3, 312, 313)})
    assert r["path"].status == PASS and r["tool"].status == UNCHECKED


@pytest.mark.parametrize("model, want", [("exact", FAIL), ("envelope", UNCHECKED)])
def test_pin_that_is_shut_in_from_all_sides(tmp_path, model, want):
    """A closed can around the place where the pin starts: only a part that is drawn as it is shuts it in for certain."""
    root = build(tmp_path, {**PLATES, "can": cyl(12, 10, 60) - cyl(10, 9, 58)}, HOLES)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["can"] |= {"kind": "bought", "model": model}
    f.write_text(json.dumps(d), encoding="utf-8")
    assert check(root)["path"].status == want


WELL = box(-10, 10, -10, 10, 10, 25) - cyl(4, 9, 26)
CAN = cyl(12, 10, 60) - cyl(10, 9, 58)
WINDOW = box(5, 15, -2, 2, 38, 57)


@pytest.mark.parametrize("around", [
    {"well": WELL, "roof": box(-10, 10, -10, 10, 100, 101)}, {"can": CAN - WINDOW}, {"can": CAN - bd.Rot(0, 0, 7.5) * box(5, 15, -1.2, 1.2, 12, 57)},
    {"can": CAN - cyl(1.5, 57, 61, 5, 0)}], ids=["above the well", "high window", "between the directions", "beside the axis"])
def test_way_in_that_was_not_found_is_not_shut(tmp_path, around):
    r = check(build(tmp_path, {**PLATES, **around}, HOLES))["path"]
    assert r.status == UNCHECKED, r.summary


@pytest.mark.parametrize("d, want", [(1.9, FAIL), (2.1, PASS)])
def test_can_with_a_hole_for_the_pin(tmp_path, d, want):
    assert check(build(tmp_path, {**PLATES, "can": CAN - cyl(d / 2, 57, 61)}, HOLES))["path"].status == want


@pytest.mark.parametrize("handle", [{}, {"handle_diameter": {"value": 16, "source": "drawing"}}])
def test_tool_over_a_low_well_and_under_a_beam(tmp_path, handle):
    assert turned(tmp_path, tool=BIT | handle, extra={"well": box(-10, 10, -10, 10, 10, 13) - cyl(4, 9, 14), "beam": box(-3, 3, -3, 3, 312, 313)})["tool"].status == UNCHECKED


@pytest.mark.parametrize("top, lid, want", [(40, 30, UNCHECKED), (12, 40, FAIL)])
def test_only_what_ends_up_below_the_lid_has_to_get_through_it(tmp_path, top, lid, want):
    """A shank of 2 goes through a square of 3, a head of 5 does not; the head ends up above the lid, or below it."""
    shell = box(-12, 12, -12, 12, 10, lid + 2) - box(-10, 10, -10, 10, 9, lid) - box(-1.5, 1.5, -1.5, 1.5, lid - 1, lid + 3)
    pin = cyl(1, -1, top) + cyl(2.5, top, top + 2)
    r = check(build(tmp_path, {**PLATES, "shell": shell, "beam": box(-3, 3, -3, 3, 200, 201)}, HOLES, pin=pin))["path"]
    assert r.status == want, r.summary


def test_way_out_that_is_open_does_not_hide_what_stops_the_tool(tmp_path):
    """The pin slides without play along half an oval nobody can measure; the tool is stopped at both ends."""
    oval = bd.extrude(bd.Pos(0, 0, 9) * bd.Ellipse(1, 3), 4)
    parts = {**PLATES, "under": box(-8, 8, -8, 8, -6, -5), "over": box(-8, 8, -8, 8, 16, 17), "oval": box(-6, 6, -6, 6, 10, 12) - oval}
    assert check(build(tmp_path, parts, HOLES))["removal"].status == FAIL
