"""A pair of gears: how deep the teeth reach, and how far a wheel slides along its pin."""
import json
import math

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate

from pac.core import FAIL, LOW, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.gears import contact_ratio
from pac.package import PackageError, load

BASE = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
X = 60.0            # where the pair is, away from the pin


def wheel(x, tip, z0, z1, bore, first):
    """12 teeth cut straight, `first`: the angle of one of them."""
    out = cyl(4.6, z0, z1, x, 0)
    for k in range(12):
        out += bd.Pos(x, 0, 0) * bd.Rot(0, 0, first + 30 * k) * box(4, math.sqrt(tip ** 2 - 0.25), -0.5, 0.5, z0, z1)
    return out - cyl(bore, z0 - 1, z1 + 1, x, 0)


def pair(root, apart=12.0, coef=1.0, above=0.3, below=0.3, bore=2.1, change=None, step=None, models=(), tip=None):
    """Two wheels of module 1, z 4..8, between a floor and a lid; the second one turns on a pin that is tight in the floor."""
    tip = tip or 6 + coef
    parts = {**BASE, "floor": box(X - 20, X + 30, -15, 15, -4, 4 - below) - cyl(1.0, -5, 5, X + apart, 0) , "lid": box(X - 20, X + 30, -15, 15, 8 + above, 12 + above) - cyl(1.5, 5, 20, X + apart, 0),
             "one": wheel(X, tip, 4, 8, 2.5, 0), "two": wheel(X + apart, tip, 4, 8, bore / 2, 15), "axle": cyl(1.0, -2, 8, X + apart, 0)}
    holes = [*HOLES, hole("turn", "two", 8, 4, bore, "slip") | {"from": [X + apart, 0, 8], "to": [X + apart, 0, 4]}, hole("seat", "floor", 0, 0, 2.0, "tight") | {"from": [X + apart, 0, 4 - below], "to": [X + apart, 0, -4]}]
    build(root, parts, holes, through=["a", "b"], installed=[*BASE, "floor", "lid", "one", "two"])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["axle"].update(kind="standard", spec="axle")
    d["standard_parts"]["axle"] = {"diameter": {"value": 2.0, "source": "drawing"}, "length": {"value": 10, "source": "drawing"}}
    for n, m in dict(models).items():
        d["parts"][n].update(kind="bought", model=m)
    d["steps"].append({"id": "20", "action": "insert", "part": "axle", "axis": {"point": [X + apart, 0, 8], "dir": [0, 0, -1]}, "through": ["turn", "seat"]})
    d["gears"] = [{"id": "g", "module": 1.0, "pressure_angle": 20, "addendum_coef": coef, "a": {"part": "one", "teeth": 12, "axis": {"point": [X, 0, 0], "dir": [0, 0, 1]}}, "b": {"part": "two", "teeth": 12, "axis_hole": "turn"}}]
    if change:
        change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return {i.id: i for i in run_checks(load(root), step)}


def test_depth_and_play(tmp_path):
    r = pair(tmp_path, coef=0.85)
    i = r["gear.g.mesh"]
    assert i.step == "20" and i.status == FAIL and i.category == LOW and i.evidence.parts == ["one", "two"] and i.evidence.holes == ["turn"]
    assert i.details["depth_mm"] == pytest.approx(1.7, abs=0.005) and i.details["worst_depth_mm"] == pytest.approx(1.65, abs=0.005) and i.margin["short_by"] == pytest.approx(0.35, abs=0.005)
    assert r["gear.g.float"].status == PASS and r["gear.g.float"].details["float_mm"] == pytest.approx(0.6, abs=0.01)


def test_deep_enough(tmp_path):
    """Full teeth reach two modules deep, with the axes a hair nearer for the play of the bore."""
    r = pair(tmp_path, apart=11.9)
    assert r["gear.g.mesh"].status == PASS and r["gear.g.mesh"].details["worst_depth_mm"] == pytest.approx(2.05, abs=0.005)


def test_play_of_the_bore_counts(tmp_path):
    assert pair(tmp_path / "a", apart=11.95, bore=2.1)["gear.g.mesh"].status == PASS
    assert pair(tmp_path / "b", apart=11.95, bore=2.3)["gear.g.mesh"].status == FAIL


def test_limits_are_rules(tmp_path):
    r = pair(tmp_path, coef=0.85, change=lambda d: d.update(rules={"gear_min_depth_coef": 1.6, "gear_min_contact_ratio": 1.1, "axial_float_max": 0.5}))
    assert r["gear.g.mesh"].status == PASS and r["gear.g.float"].status == FAIL
    r = pair(tmp_path / "x", coef=0.85, change=lambda d: d.update(rules={"gear_min_depth_coef": 1.6, "gear_min_contact_ratio": 1.4}))
    assert r["gear.g.mesh"].status == FAIL and r["gear.g.mesh"].margin["limit"] == 1.4 and "重合度至少" in r["gear.g.mesh"].summary


def test_contact_ratio_of_full_teeth():
    """24 and 24 teeth, 20 degrees, full height, worked out by hand; less when the axes move apart."""
    full = contact_ratio(1, 20, (24, 24), (13, 13), 24)
    assert full == pytest.approx(1.602, abs=0.001) and contact_ratio(2, 20, (24, 24), (26, 26), 48) == pytest.approx(full)
    assert contact_ratio(1, 20, (24, 24), (13, 13), 24.3) < full


@pytest.mark.parametrize("above, below, found", [(1.25, 0.2, 1.45), (0.3, 0.5, 0.8), (9, 0.2, None)])
def test_slides_along_its_pin(tmp_path, above, below, found):
    i = pair(tmp_path, above=above, below=below)["gear.g.float"]
    assert i.status == FAIL and i.category == LOW and i.details["at_least"] == (found is None)
    assert i.details["float_mm"] == pytest.approx(found, abs=0.01) if found else i.details["float_mm"] > 3


@pytest.mark.parametrize("model, above, status", [("envelope", 1.25, FAIL), ("schematic", 1.25, UNCHECKED), ("envelope", 0.2, UNCHECKED), ("schematic", 0.2, UNCHECKED)])
def test_stop_that_is_not_drawn_as_it_is(tmp_path, model, above, status):
    """Behind a hull there is only more room."""
    assert pair(tmp_path, above=above, models={"lid": model})["gear.g.float"].status == status


@pytest.mark.parametrize("change, why", [
    (lambda d: d["gears"][0].update(addendum_coef=0.9), "对不上"), (lambda d: d["gears"][0]["a"].update(teeth=14), "对不上"),
    (lambda d: d["gears"][0]["a"]["axis"].update(point=[X + 0.2, 0, 0]), "找不到说明写的那根轴"), (lambda d: d["gears"][0]["a"]["axis"].update(dir=[0, 1, 0]), "不平行"),
    (lambda d: d["parts"]["one"].update(kind="bought", model="schematic"), "模型不准"), (lambda d: d["parts"]["one"].update(sha256="0" * 64), "sha256"),
    (lambda d: d["standard_parts"]["axle"].update(diameter={"value": 2, "source": "estimated"}), "没写误差范围")])
def test_what_cannot_be_told(tmp_path, change, why):
    i = pair(tmp_path, change=change)["gear.g.mesh"]
    assert i.status == UNCHECKED and why in i.reason


def test_wheel_nobody_said_turns_on_a_pin(tmp_path):
    def change(d):
        d["gears"][0]["b"] = {"part": "two", "teeth": 12, "axis": {"point": [X + 12, 0, 0], "dir": [0, 0, 1]}}
    i = pair(tmp_path, change=change, step="9")["gear.g.float"]
    assert i.status == UNCHECKED and "套在销上" in i.reason


def test_report(tmp_path):
    pair(tmp_path, coef=0.85, above=1.25)
    r = check_assembly(tmp_path, images=False)
    i = next(i for i in r["items"] if i["id"] == "gear.g.float")
    assert {"gears", "limits", "steps.20", "holes.turn", "parts.lid", "standard_parts.axle"} <= set(i["depends_on"]) and i["check"] == "float" and i["plan_step"] == "20"
    assert r["requirements"]["entries"]["gears"][0]["id"] == "g" and next(x for x in i["limits"] if x["ref"] == "rules.axial_float_max")["basis"] == "guess"


@pytest.mark.parametrize("change, why", [
    ({"module": 0}, "positive numbers"), ({"teeth": 1}, "unknown field"), ({"a": {"part": "one", "teeth": 12}}, "either axis or axis_hole"), ({"a": {"part": "one", "teeth": 12.5, "axis_hole": "turn"}}, "whole number"),
    ({"a": {"part": "one", "teeth": 12, "axis_hole": "turn"}}, "must be a hole of"), ({"b": {"part": "one", "teeth": 12, "axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}}}, "same part"), ({"id": "a b"}, "id may only")])
def test_written_wrong(tmp_path, change, why):
    with pytest.raises(PackageError, match=why):
        pair(tmp_path, change=lambda d: d["gears"][0].update(change))


@pytest.mark.parametrize("value", [{}, "", None, [1]])
def test_gears_are_a_list(tmp_path, value):
    with pytest.raises(PackageError, match="expected a list"):
        pair(tmp_path, change=lambda d: d.update(gears=value))


def test_ids_that_would_be_mixed_up(tmp_path):
    with pytest.raises(PackageError, match="is kept for"):
        pair(tmp_path, change=lambda d: d["steps"][-1].update(id="gear.g"))
