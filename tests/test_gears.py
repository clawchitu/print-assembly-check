"""A pair of gears: how deep the teeth reach, and how far a wheel slides along its pin."""
import json
import math

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate

from pac import motion
from pac.core import FAIL, LOW, MISMATCH, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.gears import _travel, contact_ratio
from pac.geom import digest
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
    assert i.status == UNCHECKED and "写成 axis_hole" in i.reason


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


def test_plain_discs_and_wrong_teeth(tmp_path):
    """The right size is not enough: the teeth are counted, at a height where both wheels have them."""
    def model(part):
        def change(d):
            bd.export_step(part, str(tmp_path / d["parts"]["one"]["file"]))
            d["parts"]["one"]["sha256"] = digest(tmp_path / d["parts"]["one"]["file"])
        return change
    disc = cyl(7, 4, 8, X, 0) - cyl(1.25, 0, 9, X, 0)
    nine = cyl(4.6, 4, 8, X, 0) - cyl(1.25, 0, 9, X, 0)
    for k in range(9):
        nine += bd.Pos(X, 0, 0) * bd.Rot(0, 0, 40 * k) * box(4, 6.98, -0.5, 0.5, 4, 8)
    low = cyl(4.6, 4, 8, X, 0) + wheel(X, 7, 0, 4, 1.25, 0) - cyl(1.25, -1, 9, X, 0)
    for part, why in ((disc, "量不出齿"), (nine, "对不上"), (low, "量不出齿")):
        i = pair(tmp_path, change=model(part))["gear.g.mesh"]
        assert i.status == UNCHECKED and why in i.reason, i.summary


def test_wheel_wider_than_the_other(tmp_path):
    """Its corners are above and below the other one; its teeth are there all the same."""
    def change(d):
        f = tmp_path / d["parts"]["one"]["file"]
        bd.export_step(wheel(X, 7, 3.8, 8.2, 1.25, 0), str(f))
        d["parts"]["one"]["sha256"] = digest(f)
    assert pair(tmp_path, apart=11.9, change=change)["gear.g.mesh"].status == PASS


def test_few_teeth_leave_the_involute(tmp_path):
    """10 and 10 teeth: contact ends where the line of action meets the base circles, whatever the height of the tips."""
    base, apart = 5 * math.cos(math.radians(20)), 9.94
    want = math.sqrt(apart ** 2 - (2 * base) ** 2) / (math.pi * math.cos(math.radians(20)))
    assert want == pytest.approx(1.098, abs=0.001)
    assert contact_ratio(1, 20, (10, 10), (6, 6), apart) == pytest.approx(want, abs=0.001)


@pytest.mark.parametrize("seat, axis, status", [("tight", False, PASS), ("slip", False, FAIL), ("tight", True, UNCHECKED)])
@pytest.mark.usefixtures("alone")
def test_all_that_lets_the_axes_wander(tmp_path, seat, axis, status):
    def change(d):
        next(h for h in d["holes"] if h["id"] == "seat").update(fit=seat, diameter=2.2 if seat == "slip" else 2.0)
        if axis:
            d["gears"][0]["b"] = {"part": "two", "teeth": 12, "axis": {"point": [X + 11.95, 0, 0], "dir": [0, 0, 1]}}
    assert pair(tmp_path, apart=11.95, change=change)["gear.g.mesh"].status == status


def test_axes_too_close(tmp_path):
    i = pair(tmp_path, apart=10.5)["gear.g.mesh"]
    assert i.status == UNCHECKED and "靠得太近" in i.reason


def _lid_later(d, **more):
    d["steps"][0]["installed"].remove("lid")
    d["steps"].append({"id": "30", "action": "place", "part": "lid"})
    if more:
        d["steps"].append({"id": "31", "action": "state", "installed": ["floor", "lid"]})


def test_stop_that_comes_after_the_wheel(tmp_path):
    """It counts, but nobody said that it stays where it is."""
    i = pair(tmp_path, change=_lid_later)["gear.g.float"]
    assert i.status == UNCHECKED and i.details["float_mm"] == pytest.approx(0.6, abs=0.01) and "没写怎么和它的轴固定" in i.reason
    assert pair(tmp_path / "x", change=lambda d: _lid_later(d, said=True))["gear.g.float"].status == PASS


def test_sketch_just_behind_the_stop(tmp_path):
    """It may be nearer than the stop that is drawn as it is."""
    def change(d):
        f = tmp_path / "sketch.step"
        bd.export_step(box(X + 14, X + 17, -2, 2, 9.4, 11), str(f))
        d["parts"]["sk"] = {"file": "sketch.step", "sha256": digest(f), "kind": "bought", "model": "schematic"}
        d["steps"][0]["installed"].append("sk")
    i = pair(tmp_path, above=1.25, below=0.2, change=change)["gear.g.float"]
    assert i.status == UNCHECKED and i.details["float_mm"] == pytest.approx(1.45, abs=0.01)


def test_teeth_behind_the_wheel_do_not_matter(tmp_path):
    """An arm on the far side is no tooth."""
    def change(d):
        f = tmp_path / d["parts"]["one"]["file"]
        bd.export_step(wheel(X, 7, 4, 8, 1.25, 0) + box(X - 15, X - 5, -2, 2, 4, 8), str(f))
        d["parts"]["one"]["sha256"] = digest(f)
    assert pair(tmp_path, apart=11.9, change=change)["gear.g.mesh"].status == PASS


# --- what lets a wheel move though the description names it elsewhere ---

ON_AXIS = {"part": "two", "teeth": 12, "axis": {"point": [X + 11.95, 0, 0], "dir": [0, 0, 1]}}


def fits(d, turn, seat):
    for h in d["holes"]:
        h.update({"turn": turn, "seat": seat}.get(h["id"], {}))


def put(root, d, n, shape):
    f = root / d["parts"][n]["file"]
    bd.export_step(shape, str(f))
    d["parts"][n]["sha256"] = digest(f)


@pytest.mark.parametrize("written, seat, status", [("axis_hole", "slip", FAIL), ("axis", "slip", UNCHECKED), ("axis_hole", "tight", UNCHECKED), ("axis", "tight", PASS)])
@pytest.mark.usefixtures("alone")
def test_tight_wheel_on_a_pin(tmp_path, written, seat, status):
    def change(d):
        fits(d, {"fit": "tight", "diameter": 2.0}, {"fit": seat, "diameter": 2.4 if seat == "slip" else 2.0})
        if written == "axis":
            d["gears"][0]["b"] = ON_AXIS
    i = pair(tmp_path, apart=11.95, bore=2.0, change=change)["gear.g.mesh"]
    assert i.status == status and (status != UNCHECKED or ("有松的地方" if seat == "slip" else "说不清是谁托着谁") in i.reason) and (status != PASS or "按不晃算" in i.summary)


def test_pin_through_a_wheel_that_is_not_said_to_be_on_it(tmp_path):
    def change(d):
        d["steps"][-1]["through"] = ["seat"]
        d["holes"] = [h for h in d["holes"] if h["id"] != "turn"]
        d["gears"][0]["b"] = ON_AXIS
    i = pair(tmp_path, apart=11.95, change=change)["gear.g.mesh"]
    assert i.status == UNCHECKED and "是松是紧" in i.reason


@pytest.mark.parametrize("seat, status", [("slip", UNCHECKED), ("tight", PASS)])
def test_own_shaft_in_a_hole(tmp_path, seat, status):
    def change(d):
        put(tmp_path, d, "two", wheel(X + 11.95, 7, 4, 8, 0.5, 15) + cyl(1.0, -2, 8, X + 11.95, 0))
        d["holes"] = [h for h in d["holes"] if h["id"] != "turn"]
        fits(d, {}, {"fit": seat, "diameter": 2.4 if seat == "slip" else 2.0})
        d["steps"][0]["installed"].remove("two")
        del d["parts"]["axle"]
        d["parts"]["two"].update(kind="standard", spec="axle")
        d["steps"][-1].update(part="two", through=["seat"])
        d["gears"][0]["b"] = ON_AXIS
    assert pair(tmp_path, apart=11.95, change=change)["gear.g.mesh"].status == status


@pytest.mark.parametrize("above, status", [(9, FAIL), (1.2, PASS)])
@pytest.mark.usefixtures("alone")
def test_wheel_that_takes_its_pin_along(tmp_path, above, status):
    """Tight on a pin with a head, and the pin is loose in the floor: its own head stops nothing."""
    def change(d):
        put(tmp_path, d, "axle", cyl(1.0, -2, 8, X + 12, 0) + cyl(2.0, 8, 9, X + 12, 0))
        fits(d, {"fit": "tight", "diameter": 2.0}, {"fit": "slip", "diameter": 2.2})
    i = pair(tmp_path, bore=2.0, above=above, change=change)["gear.g.float"]
    assert i.status == status and i.details["wheels"][0]["stopped_by"][1] == "floor"
    assert i.details["float_mm"] == pytest.approx(0.5, abs=0.02) if status == PASS else i.details["at_least"]


def test_stop_that_only_slips_on_the_pin(tmp_path):
    def change(d):
        put(tmp_path, d, "lid", box(X - 20, X + 30, -15, 15, 8.3, 12.3) - cyl(1.1, 5, 20, X + 12, 0))
        put(tmp_path, d, "axle", cyl(1.0, -2, 13, X + 12, 0))
        d["standard_parts"]["axle"]["length"]["value"] = 15
        d["steps"][0]["installed"].remove("lid")
        d["steps"].insert(-1, {"id": "15", "action": "place", "part": "lid"})
        d["holes"].append({"id": "lh", "part": "lid", "label": "lh", "from": [X + 12, 0, 12.3], "to": [X + 12, 0, 8.3], "diameter": 2.2, "fit": "slip"})
        d["steps"][-1]["axis"]["point"][2] = 12.3
        d["steps"][-1]["through"] = ["lh", "turn", "seat"]
    i = pair(tmp_path, change=change)["gear.g.float"]
    assert i.status == UNCHECKED and "axle 在 lid 里是松的，在 floor 里是紧的" in i.reason


def test_head_of_a_pin_that_nothing_holds(tmp_path):
    """Loose in the wheel and in the floor: the head goes up with the wheel."""
    def change(d):
        put(tmp_path, d, "axle", cyl(1.0, -2, 8.1, X + 12, 0) + cyl(2.0, 8.1, 9, X + 12, 0))
        fits(d, {}, {"fit": "slip", "diameter": 2.2})
    i = pair(tmp_path, above=9, change=change)["gear.g.float"]
    assert i.status == UNCHECKED and "axle 没写怎么" in i.reason


def test_thin_stop(tmp_path):
    """Thinner than any step: found all the same, at the right place."""
    shapes = {n: motion.Part(box(-1, 1, -1, 1, *z)) for n, z in (("tooth", (0, 0.1)), ("stop", (0.21, 0.23)))}
    far, by, doubt = _travel([("tooth", "stop")], shapes, 1, 3)
    assert by == ("tooth", "stop") and not doubt and far == pytest.approx(0.11, abs=0.006)
    assert _travel([("tooth", "stop")], shapes, -1, 3) == (3, None, ())


def test_teeth_that_barely_share_a_height(tmp_path):
    """0.3 mm of the teeth are beside each other, and the wheel can slide 0.6."""
    def change(d):
        put(tmp_path, d, "one", wheel(X, 7, 7.7, 11, 1.25, 0))
        put(tmp_path, d, "lid", box(X + 5.5, X + 30, -15, 15, 8.3, 12.3) - cyl(1.5, 5, 20, X + 11.9, 0))
    r = pair(tmp_path, apart=11.9, change=change)
    i = r["gear.g.float"]
    assert i.details["both_toothed_mm"] == pytest.approx(0.3, abs=0.01) and i.status == UNCHECKED and "只有 0.30 mm 宽" in i.reason
    assert "宽 0.30 mm" in r["gear.g.mesh"].summary


def test_one_long_tooth_among_short_ones(tmp_path):
    def change(d):
        short = wheel(X, 6.6, 4, 8, 1.25, 0) + bd.Pos(X, 0, 0) * box(4, 6.98, -0.5, 0.5, 4, 8)
        put(tmp_path, d, "one", short)
    i = pair(tmp_path, apart=11.9, change=change)["gear.g.mesh"]
    assert i.status == UNCHECKED and "量到 6.60" in i.reason


def test_flange_screwed_to_the_wheel(tmp_path):
    """It goes up with the wheel and stops nothing."""
    def change(d):
        put(tmp_path, d, "lid", cyl(3, 8.1, 9, X + 12, 0) - cyl(1.5, 5, 20, X + 12, 0))
        f = tmp_path / "s.step"
        bd.export_step(cyl(0.4, 6, 9, X + 14, 0) + cyl(0.8, 9, 10, X + 14, 0), str(f))
        d["parts"]["s"] = {"file": "s.step", "sha256": digest(f), "kind": "standard", "spec": "s"}
        d["standard_parts"]["s"] = {"diameter": {"value": 0.8, "source": "drawing"}, "length": {"value": 3, "source": "drawing"}}
        d["holes"] += [{"id": f"s{n}", "part": n, "label": "s", "from": [X + 14, 0, a], "to": [X + 14, 0, b], "diameter": 0.8, "fit": fit} for n, a, b, fit in (("lid", 9, 8.1, "slip"), ("two", 8, 4, "self_tap"))]
        d["steps"].append({"id": "21", "action": "insert", "part": "s", "axis": {"point": [X + 14, 0, 9], "dir": [0, 0, -1]}, "through": ["slid", "stwo"]})
    i = pair(tmp_path, change=change)["gear.g.float"]
    assert i.status == FAIL and i.details["at_least"]


def add(root, d, n, shape, **more):
    bd.export_step(shape, str(root / f"{n}.step"))
    d["parts"][n] = {"file": f"{n}.step", "sha256": digest(root / f"{n}.step"), "kind": "printed", **more}


def screw(root, d, n, x, z, top, bottom):
    """A screw of 0.8 from `top` (part, from, to) into `bottom`."""
    add(root, d, n, cyl(0.4, z[0], z[1], x, 0), kind="standard", spec="s")
    d["standard_parts"]["s"] = {"diameter": {"value": 0.8, "source": "drawing"}, "length": {"value": z[1] - z[0], "source": "drawing"}}
    d["holes"] += [{"id": f"{n}{p}", "part": p, "label": "s", "from": [x, 0, a], "to": [x, 0, b], "diameter": 0.8, "fit": fit} for (p, a, b), fit in ((top, "slip"), (bottom, "self_tap"))]
    d["steps"].append({"id": n, "action": "insert", "part": n, "axis": {"point": [x, 0, z[1]], "dir": [0, 0, -1]}, "through": [f"{n}{top[0]}", f"{n}{bottom[0]}"]})


@pytest.mark.parametrize("written, screwed, bore, status", [("axis_hole", False, 2.4, UNCHECKED), ("axis", False, 2.4, UNCHECKED), ("axis_hole", True, 2.4, UNCHECKED), ("axis", True, 2.4, PASS), ("axis_hole", False, 2.05, PASS)])
@pytest.mark.usefixtures("alone")
def test_collar_on_a_loose_shaft(tmp_path, written, screwed, bore, status):
    """Tight in a collar the shaft is held only when the collar is held, too."""
    x = X + 11.95

    def change(d):
        fits(d, {"fit": "tight", "diameter": 2.0}, {"fit": "slip", "diameter": bore})
        if written == "axis":
            d["gears"][0]["b"] = ON_AXIS
        add(tmp_path, d, "collar", box(x - 3, x + 12, -3, 3, 8, 8.1) - cyl(1.0, 5, 20, x, 0))
        put(tmp_path, d, "axle", cyl(1.0, -1.9, 8.1, x, 0))
        d["steps"][0]["installed"].append("collar")
        d["holes"].append({"id": "c", "part": "collar", "label": "c", "from": [x, 0, 8.1], "to": [x, 0, 8], "diameter": 2.0, "fit": "tight"})
        d["steps"][-1]["axis"]["point"][2] = 8.1
        d["steps"][-1]["through"] = ["c", "turn", "seat"]
        if screwed:
            screw(tmp_path, d, "s1", x + 10, (0, 8.1), ("collar", 8.1, 8), ("floor", 3.7, -4))
    r = pair(tmp_path, apart=11.95, bore=2.0, change=change)
    assert r["gear.g.mesh"].status == status, r["gear.g.mesh"].summary
    assert r["gear.g.float"].status == UNCHECKED


@pytest.mark.parametrize("above, model, status", [(1.3, "exact", PASS), (1.3, "envelope", UNCHECKED), (1.3, "schematic", UNCHECKED), (2.0, "exact", FAIL), (2.0, "envelope", FAIL), (2.0, "schematic", UNCHECKED)])
@pytest.mark.usefixtures("alone")
def test_flange_that_goes_along(tmp_path, above, model, status):
    """A flange 1 thick on the wheel: only as sure as its model is."""
    def change(d):
        put(tmp_path, d, "lid", box(X + 5.5, X + 30, -15, 15, 8 + above, 12 + above) - cyl(1.5, 5, 20, X + 12, 0))
        add(tmp_path, d, "fl", cyl(3, 8, 9, X + 12, 0) - cyl(1.5, 5, 20, X + 12, 0), kind="bought", model=model)
        d["steps"][0]["installed"].append("fl")
        screw(tmp_path, d, "s", X + 14, (6, 8.5), ("fl", 8.5, 8), ("two", 8, 4))
    i = pair(tmp_path, change=change)["gear.g.float"]
    assert i.status == status and i.details["float_mm"] == pytest.approx(above - 0.7, abs=0.01)


def test_wheel_screwed_to_what_holds_its_pin(tmp_path):
    def change(d):
        put(tmp_path, d, "lid", box(X - 20, X - 15, -15, 15, 8.3, 12.3))
        screw(tmp_path, d, "s1", X + 15, (0, 8), ("two", 8, 4), ("floor", 4, -4))
    i = pair(tmp_path, below=0, change=change)["gear.g.float"]
    assert i.status == UNCHECKED and "说不清是谁托着它" in i.reason


@pytest.mark.parametrize("r", [5.5, 6.5])
def test_flange_beside_the_teeth(tmp_path, r):
    """Wider than the pitch circle or not: the teeth are as wide as they are."""
    def change(d):
        put(tmp_path, d, "one", wheel(X, 7, 4, 8.1, 1.25, 0) + cyl(r, 8.1, 9, X, 0) - cyl(1.25, 0, 10, X, 0))
        put(tmp_path, d, "lid", box(X + 7.5, X + 30, -15, 15, 8.3, 12.3) - cyl(1.5, 5, 20, X + 11.9, 0))
    i = pair(tmp_path, apart=11.9, change=change)
    assert i["gear.g.mesh"].details["both_toothed_mm"] == pytest.approx(4, abs=0.01) and i["gear.g.float"].status == PASS


@pytest.mark.parametrize("far, status", [(30, PASS), (0.5, UNCHECKED)])
def test_loose_pin_further_along_the_same_line(tmp_path, far, status):
    """An idler on the other side of the joint has nothing to do with the wheel, unless it is right at it."""
    def change(d):
        z = 8 + far
        put(tmp_path, d, "lid", box(X + 5.5, X + 30, -15, 15, 8.3, 12.3) - cyl(1.5, 5, 20, X + 11.9, 0))
        add(tmp_path, d, "idler", cyl(1, z, z + 5, X, 0), kind="standard", spec="axle")
        add(tmp_path, d, "arm", box(X - 9, X + 5, -5, 5, z + 1, z + 4) - cyl(1.2, 0, 99, X, 0))
        d["steps"][0]["installed"].append("arm")
        d["holes"].append({"id": "i", "part": "arm", "label": "i", "from": [X, 0, z + 4], "to": [X, 0, z + 1], "diameter": 2.4, "fit": "slip"})
        d["steps"].append({"id": "25", "action": "insert", "part": "idler", "axis": {"point": [X, 0, z + 5], "dir": [0, 0, -1]}, "through": ["i"]})
    assert pair(tmp_path, apart=11.9, change=change)["gear.g.mesh"].status == status


def test_trimmed_tooth_at_the_edge(tmp_path):
    """Two teeth away it does not mesh; next to the one that does it counts."""
    def change(at):
        def do(d):
            cut = bd.Pos(X, 0, 0) * bd.Rot(0, 0, at) * box(6.4, 8, -0.6, 0.6, 3, 9)
            put(tmp_path, d, "one", wheel(X, 7, 4, 8, 1.25, 0) - cut)
        return do
    assert pair(tmp_path, apart=11.9, change=change(60))["gear.g.mesh"].status == PASS
    assert pair(tmp_path, apart=11.9, change=change(30))["gear.g.mesh"].status == UNCHECKED


def on_two_pins(root, more):
    """Both wheels turn on pins that are tight in the floor. The lid is over the first one only."""
    def change(d):
        put(root, d, "one", wheel(X, 7, 4, 8, 1.05, 0))
        put(root, d, "floor", box(X - 20, X + 30, -15, 15, -4, 3.7) - cyl(1.0, -5, 5, X + 11.9, 0) - cyl(1.0, -5, 5, X, 0))
        put(root, d, "lid", box(X - 20, X + 4.5, -15, 15, 8.3, 12.3) - cyl(1.5, 5, 20, X, 0))
        add(root, d, "p1", cyl(1.0, -2, 8, X, 0), kind="standard", spec="axle")
        d["holes"] += [{"id": "t1", "part": "one", "label": "t1", "from": [X, 0, 8], "to": [X, 0, 4], "diameter": 2.1, "fit": "slip"},
                       {"id": "f1", "part": "floor", "label": "f1", "from": [X, 0, 3.7], "to": [X, 0, -4], "diameter": 2.0, "fit": "tight"}]
        d["steps"].append({"id": "21", "action": "insert", "part": "p1", "axis": {"point": [X, 0, 8], "dir": [0, 0, -1]}, "through": ["t1", "f1"]})
        d["gears"][0]["a"] = {"part": "one", "teeth": 12, "axis_hole": "t1"}
        more(d)
    return pair(root, apart=11.9, change=change)


def pin_of(d):
    return next(s for s in d["steps"] if s["id"] == "20")


def two_holes(d, fit="slip", diameter=2.1):
    """The bore of the second wheel is written as two holes, as for a fork."""
    first = next(h for h in d["holes"] if h["id"] == "turn")
    first["to"][2] = 6
    first.update(fit=fit, diameter=diameter)
    d["holes"].append({**first, "id": "turn2", "from": [X + 11.9, 0, 6], "to": [X + 11.9, 0, 4]})
    pin_of(d)["through"] = ["turn", "turn2", "seat"]


def plate_on_it(root, d, fit):
    """A plate is screwed to the second wheel; `fit`: how it sits on the pin, if that is said."""
    x, r = X + 11.9, 1.0 if fit == "tight" else 1.05
    add(root, d, "plate", cyl(3, 8, 9, x, 0) - cyl(r, 5, 20, x, 0))
    d["steps"][0]["installed"].append("plate")
    screw(root, d, "s", x + 2, (6, 9), ("plate", 9, 8), ("two", 8, 4))
    if fit:
        put(root, d, "axle", cyl(1.0, -1, 9, x, 0))
        d["holes"].append({"id": "pl", "part": "plate", "label": "pl", "from": [x, 0, 9], "to": [x, 0, 8], "diameter": 2 * r, "fit": fit})
        pin_of(d)["axis"]["point"][2] = 9
        pin_of(d)["through"] = ["pl", "turn", "seat"]


@pytest.mark.parametrize("how", ["one_hole", "two_holes", "plate", "plate_on_the_pin"])
@pytest.mark.usefixtures("alone")
def test_wheel_that_nothing_stops(tmp_path, how):
    more = {"one_hole": lambda d: None, "two_holes": two_holes, "plate": lambda d: plate_on_it(tmp_path, d, None), "plate_on_the_pin": lambda d: plate_on_it(tmp_path, d, "slip")}[how]
    r = on_two_pins(tmp_path, more)
    assert r["gear.g.float"].status == FAIL and r["gear.g.mesh"].status == PASS


@pytest.mark.parametrize("how", ["two tight holes", "tight plate"])
@pytest.mark.usefixtures("alone")
def test_wheel_and_pin_go_together(tmp_path, how):
    """The pin is loose in the floor, tight in the wheel or in what is screwed to it: all of it goes up."""
    def more(d):
        next(h for h in d["holes"] if h["id"] == "seat").update(fit="slip", diameter=2.4)
        two_holes(d, "tight", 2.0) if how == "two tight holes" else plate_on_it(tmp_path, d, "tight")
        if how == "two tight holes":
            put(tmp_path, d, "two", wheel(X + 11.9, 7, 4, 8, 1.0, 15))
    r = on_two_pins(tmp_path, more)
    assert r["gear.g.float"].status == FAIL and {w["part"] for w in r["gear.g.float"].details["wheels"]} == {"one", "two"}
    assert r["gear.g.mesh"].status == FAIL and r["gear.g.mesh"].details["play_mm"] >= 0.2


@pytest.mark.parametrize("fit", ["tight", "slip"])
def test_pin_in_a_collar_and_a_hole_nobody_wrote_down(tmp_path, fit):
    """Only the collar is named. The floor has a hole of 2.4 around the pin, so all of it can go up."""
    x = X + 11.9

    def more(d):
        r = 1.0 if fit == "tight" else 1.05
        put(tmp_path, d, "two", wheel(x, 7, 4, 8, r, 15))
        add(tmp_path, d, "collar", cyl(2.5, 8.3, 9, x, 0) - cyl(1.0, 5, 20, x, 0))
        d["steps"][0]["installed"].append("collar")
        put(tmp_path, d, "axle", cyl(1.0, -1, 9, x, 0))
        put(tmp_path, d, "floor", box(X - 20, X + 30, -15, 15, -4, 3.7) - cyl(1.2, -5, 5, x, 0) - cyl(1.0, -5, 5, X, 0))
        d["holes"] = [h for h in d["holes"] if h["id"] != "seat"]
        fits(d, {"fit": fit, "diameter": 2 * r}, {})
        d["holes"].append({"id": "c", "part": "collar", "label": "c", "from": [x, 0, 9], "to": [x, 0, 8.3], "diameter": 2.0, "fit": "tight"})
        pin_of(d)["axis"]["point"][2] = 9
        pin_of(d)["through"] = ["c", "turn"]
    r = on_two_pins(tmp_path, more)
    for k in ("mesh", "float"):
        assert r[f"gear.g.{k}"].status == UNCHECKED and "axle 还插在 floor 的孔里" in r[f"gear.g.{k}"].reason


def test_wheel_that_is_said_to_be_fixed_is_named(tmp_path):
    """Its float is not looked at, and the report says so."""
    assert "one 说明里写成固定的轴，按不窜算，没查" in pair(tmp_path)["gear.g.float"].summary


@pytest.mark.usefixtures("alone")
def test_loose_plate_does_not_hold_a_pin(tmp_path):
    """Tight in the wheel, loose in the floor, and loose in a plate that is screwed to the wheel."""
    def more(d):
        plate_on_it(tmp_path, d, "slip")
        put(tmp_path, d, "two", wheel(X + 11.9, 7, 4, 8, 1.0, 15))
        fits(d, {"fit": "tight", "diameter": 2.0}, {"fit": "slip", "diameter": 2.4})
    r = on_two_pins(tmp_path, more)
    assert r["gear.g.float"].status == FAIL and r["gear.g.mesh"].status == FAIL


@pytest.mark.parametrize("through", [["turn", "turn2"], ["turn"]])
def test_pin_only_in_the_wheel(tmp_path, through):
    def change(d):
        two_holes(d)
        pin_of(d)["through"] = through
    i = pair(tmp_path, apart=11.9, change=change)["gear.g.mesh"]
    assert i.status == UNCHECKED and "没写它还穿过哪个件" in i.reason


@pytest.mark.parametrize("what", ["seat", "axle"])
def test_wheel_waits_for_its_pin(tmp_path, what):
    """How far a wheel sways rests on the pin it turns on and on all that this one goes through."""
    def change(d):
        if what == "seat":
            next(h for h in d["holes"] if h["id"] == "seat")["fit"] = "loose"
        else:
            d["standard_parts"]["axle"]["diameter"]["value"] = 1.8
            d["steps"][0]["installed"].remove("one")            # the wheels are judged at a later step
            d["steps"].append({"id": "30", "action": "place", "part": "one"})
    r = pair(tmp_path, apart=11.9, change=change)
    on = "20.fits" if what == "seat" else "20.pin"
    assert r[on].category == "data_mismatch" and r["gear.g.mesh"].status == UNCHECKED and r["gear.g.mesh"].details["waits_on"] == on


@pytest.mark.parametrize("said", [2.0, 2.4])
def test_gear_on_an_axis_waits_for_the_disputed_seat(tmp_path, said):
    """Its pin may be loose in the floor: the model says so, or the description."""
    def change(d):
        fits(d, {"fit": "tight", "diameter": 2.0}, {"fit": "tight", "diameter": said})
        d["gears"][0]["b"] = ON_AXIS
        put(tmp_path, d, "floor", box(X - 20, X + 30, -15, 15, -4, 3.7) - cyl(1.2, -5, 5, X + 11.95, 0))
    r = pair(tmp_path, apart=11.95, bore=2.0, change=change)
    assert r["20.holes" if said == 2.0 else "20.fits"].category == MISMATCH
    assert r["gear.g.mesh"].status == UNCHECKED and "waits_on" in r["gear.g.mesh"].details


@pytest.mark.parametrize("fit, said", [("self_tap", 1.8), ("slip", 2.4)])
def test_gear_on_an_axis_waits_for_a_screw_that_does_not_name_it(tmp_path, fit, said):
    """It runs along the axis, through the lid and into the floor. As described it holds, as drawn it is loose there."""
    x = X + 11.95

    def change(d):
        d["gears"][0]["b"] = ON_AXIS
        d["holes"] = [h for h in d["holes"] if h["id"] != "turn"] + [hole("lidh", "lid", 12.3, 8.3, 3.0, "loose") | {"from": [x, 0, 12.3], "to": [x, 0, 8.3]}]
        next(h for h in d["holes"] if h["id"] == "seat").update(fit=fit, diameter={"value": said, "source": "model"})
        put(tmp_path, d, "floor", box(X - 20, X + 30, -15, 15, -4, 3.7) - cyl(1.2, -5, 5, x, 0))
        put(tmp_path, d, "axle", cyl(1.0, -2, 12.3, x, 0) + cyl(2, 12.3, 14, x, 0))
        d["standard_parts"]["axle"]["length"]["value"] = 16
        d["steps"][-1]["through"] = ["lidh", "seat"]
    i = pair(tmp_path, apart=11.95, bore=2.1, change=change)["gear.g.mesh"]
    assert i.status == UNCHECKED and ("waits_on" in i.details) == (fit == "self_tap")


def test_the_screw_a_wheel_turns_on_is_called_one(tmp_path):
    def change(d):
        fits(d, {"fit": "tight", "diameter": 2.0}, {"fit": "tight", "diameter": 2.0})
        d["parts"]["axle"]["label"] = "塞打螺丝"
    r = pair(tmp_path, apart=11.9, bore=2.0, change=change)["gear.g.mesh"]
    assert "和它的螺丝 塞打螺丝 是一起的，螺丝在" in r.reason
