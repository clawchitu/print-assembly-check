"""Straight ways in, set by somebody who did not write the engine: each problem with good cases that have to stay good.

What the engine does not find yet is marked; the mark goes when it does."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import check_assembly
from pac.geom import common_volume, digest
from pac.package import load
from pac.requirements import accept

NOT_YET = pytest.mark.xfail(strict=True, reason="the way in is only looked at in steps, and not from outside")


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
    assert put(tmp_path / "wide", lid_with(10), SHEET) == (PASS, PASS)
    assert put(tmp_path / "from_outside", lid_with(4), SHEET, 12) == (FAIL, FAIL)


@NOT_YET
def test_start_that_is_already_inside(tmp_path):
    """A 6 by 6 sheet under a window of 4 by 4: from the start that is written it goes, but it cannot get there."""
    assert overlap(lid_with(4), SHEET, 11) > 0
    path, whole = put(tmp_path / "p", lid_with(4), SHEET)
    assert path in (FAIL, UNCHECKED) and whole != PASS


def rail(radius, x, z):
    return bd.Pos(x, 0, z) * bd.Rot(90, 0, 0) * bd.Rot(0, 0, 90) * bd.Cylinder(radius, 8)


@pytest.mark.parametrize("x, z, want", [(2.4, 2.25, (PASS, PASS)), (1.18, 2.5, (FAIL, FAIL)), pytest.param(1.18, 2.25, (FAIL, FAIL), marks=NOT_YET), pytest.param(2.18, 2.25, (PASS, FAIL), marks=NOT_YET)])
def test_two_rods_that_pass_each_other(tmp_path, x, z, want):
    """Radii 0.8 and 0.4: at 1.18 they are 0.02 into each other for a moment, at 2.18 there is 0.98 between them."""
    assert (overlap(rail(0.8, x, z), rail(0.4, 0, 0), z) > 0) == (x < 1.2)
    assert put(tmp_path / "p", rail(0.8, x, z), rail(0.4, 0, 0)) == want


@pytest.mark.parametrize("mouth, path, tool", [(20, PASS, PASS), pytest.param(8, PASS, FAIL, marks=NOT_YET), pytest.param(3.4, FAIL, FAIL, marks=NOT_YET)])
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


@pytest.mark.parametrize("fixed, want", [(CLOSED, UNCHECKED), pytest.param(CLOSED - box(4, 7, -4, 4, 9, 15), PASS, marks=NOT_YET)], ids=["closed", "window"])
def test_start_in_a_pocket_with_a_window_at_its_side(tmp_path, fixed, want):
    path, whole = put(tmp_path / "p", fixed, box(-3, 3, -3, 3, 0, 4))
    assert path == want and (want == PASS or whole != PASS)
