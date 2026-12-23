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
from pac.package import gear_depth, PackageError, load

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
    r = pair(tmp_path, coef=0.85, change=lambda d: d.update(rules={"gear_min_depth_coef": 2.0}))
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
    # Two 0.05 radial plays can close the centres to 11.8. There the ratio is only 1.178.
    assert r["gear.g.float"].status == FAIL and r["gear.g.mesh"].status == FAIL
    assert r["gear.g.mesh"].details["worst_contact_ratio"] == pytest.approx(1.178, abs=.001)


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


@pytest.mark.usefixtures("alone")
@pytest.mark.parametrize("apart,bore", [(12, 2.1), (12, 2.02), (12.1, 2.1), (11.94, 2.08)])
def test_default_allows_working_clearance(tmp_path, apart, bore):
    i = pair(tmp_path, apart=apart, bore=bore)["gear.g.mesh"]
    assert i.status == PASS and i.details["needed_mm"] == 1.7
    assert "朝对方" in i.summary


def test_play_in_both_directions(tmp_path):
    i = pair(tmp_path, apart=11.76, bore=2.4)["gear.g.mesh"]
    assert i.status == FAIL
    assert i.details["worst_contact_ratio"] < i.details["contact_ratio"] < 1.2


@pytest.mark.parametrize("back", ["normal", "extra", "missing"])
def test_full_turn(tmp_path, back):
    def change(d):
        d["gears"][0]["full_turn"] = True
        w = wheel(X, 7, 4, 8, 2.5, 0)
        if back == "extra":
            w += box(X - 8.2, X - 4, -.5, .5, 4, 8)
        elif back == "missing":
            w -= box(X - 8, X - 4.6, -.6, .6, 3, 9)
        put(tmp_path, d, "one", w)

    i = pair(tmp_path, change=change)["gear.g.mesh"]
    assert i.status == (PASS if back == "normal" else UNCHECKED)
    assert "整圈" in i.summary


def test_no_backlash_is_a_warning(tmp_path):
    """Flanks that touch keep the axes from coming closer: no tip reaches a root. Printed so, the wheels may jam."""
    def change(thick):
        def f(d):
            for n, x, first in (("one", X, 0), ("two", X + 12, 195)):
                put(tmp_path / str(thick), d, n, involute(x, 2.5 if n == "one" else 1.05, first, thick))
        return f
    tight, free = (pair(tmp_path / str(t), change=change(t))["gear.g.mesh"] for t in (0.0, 0.1))
    assert tight.status == free.status == PASS and "没有侧隙" in tight.summary and "没有侧隙" not in free.summary


def involute(x, bore, first, thinner, teeth=12, tip=7.0, root=4.75, module=1.0):
    """`tip` and `root` in modules. 20 degrees, z 4..8; `first`: the angle of a tooth."""
    al, r0 = math.radians(20), teeth / 2
    rb = r0 * math.cos(al)

    def half(r):
        a = math.acos(rb / max(r, rb))
        return (math.pi / 2 - thinner) / r0 / 2 + math.tan(al) - al - math.tan(a) + a
    radii, outline = [root + (tip - root) * i / 14 for i in range(15)], []
    for k in range(teeth):
        c = math.radians(first) + 2 * math.pi * k / teeth
        outline += [(module * r * math.cos(c + s * half(r)), module * r * math.sin(c + s * half(r))) for s, rr in ((-1, radii), (1, radii[::-1])) for r in rr]
    return bd.Pos(x, 0, 4) * bd.extrude(bd.Polygon(*outline, align=None), 4, dir=(0, 0, 1)) - cyl(bore, 3, 9, x, 0)


def test_a_hole_in_the_back_is_not_the_root(tmp_path):
    """The tip of the other wheel is 0.03 from the root and the axes may come 0.05 closer; screw holes behind change nothing."""
    from synth import cyl as rod
    apart = 22 - 0.05 - 2.17

    def change(full):
        def f(d):
            for n, x, bore, first, back in (("one", X, 2.5, 0, -7), ("two", X + apart, 1.05, 189, 7)):
                put(tmp_path / str(full), d, n, involute(x, bore, first, 0.4, teeth=20, tip=11.0, root=8.75) - rod(0.6, 3, 9, x + back, 0))
            for k in "ab":
                d["gears"][0][k]["teeth"] = 20
            d["gears"][0]["full_turn"] = full
        return f
    for full in (False, True):
        i = pair(tmp_path / str(full), apart=apart, change=change(full))["gear.g.mesh"]
        assert i.status == UNCHECKED and "顶到对方齿根" in i.summary, full


@pytest.mark.parametrize("depth, status", [(1.71, PASS), (1.69, FAIL)])
def test_the_limit_goes_with_the_module(tmp_path, depth, status):
    """Module 0.4: 1.69 modules are only 0.004 mm short of 1.70."""
    apart = 0.4 * (22 - depth) - 0.05

    def change(d):
        for n, x, bore, first in (("one", X, 2.5, 0), ("two", X + apart, 1.05, 189)):
            put(tmp_path, d, n, involute(x, bore, first, 0.4, teeth=20, tip=11.0, root=8.75, module=0.4))
        for k in "ab":
            d["gears"][0][k]["teeth"] = 20
        d["gears"][0]["module"] = 0.4
    i = pair(tmp_path, apart=apart, change=change)["gear.g.mesh"]
    assert i.status == status, i.summary


def test_the_default_for_teeth_of_another_length(tmp_path):
    """As much of what they can reach as for the usual ones; and a package that asks for less than that is told so."""
    i = pair(tmp_path / "a", coef=0.85)["gear.g.mesh"]
    assert i.status == PASS and i.details["needed_mm"] == 1.445 and i.details["needed_is_a_guess"] and "齿顶高系数的 1.7 倍），1.7 是估的，没有实物数据" in i.summary
    i = pair(tmp_path / "far", apart=12.3, coef=0.85)["gear.g.mesh"]
    assert i.status == FAIL and i.details["depth_mm"] == pytest.approx(1.4, abs=0.01) and "咬得不够深" in i.summary
    limits = {x["key"]: x for x in i.evidence.limits}
    assert limits["depth_needed"]["basis"] == "guess" and "没有实物数据" in str(limits["gear_min_depth_coef"])
    i = pair(tmp_path / "b", apart=11.9, change=lambda d: d.update(rules={"gear_min_depth_coef": 1.2}))["gear.g.mesh"]
    assert i.status == PASS and "比引擎默认的 1.7 松" in i.summary and not i.details["needed_is_a_guess"]
    assert gear_depth({"addendum_coef": 0.8}) == pytest.approx(1.36) and gear_depth({"addendum_coef": 1.25}) == pytest.approx(2.125) and gear_depth({"addendum_coef": 1.25}, {"gear_min_depth_coef": 1.7}) == 1.7


def test_nobody_can_say_how_deep_very_short_teeth_have_to_reach(tmp_path):
    """Forty teeth of .7: deep enough and enough of them at a time by the usual share, which is no more than a guess there."""
    def wheels(root, coef, **more):
        return involutes(root, 19.95, 0.3, bore=2.06, teeth=40, tip=20 + coef, base=18.75, module=0.5, change=lambda d, _: (d["gears"][0].update(addendum_coef=coef), d.update(more)))
    i = wheels(tmp_path / "a", 0.7)
    assert i.status == UNCHECKED and "没有依据" in i.summary and i.details["worst_contact_ratio"] >= 1.2 and i.details["fields"] == ["rules.gear_min_depth_coef"], i.summary
    i = wheels(tmp_path / "b", 0.7, rules={"gear_min_depth_coef": 1.2})
    assert i.status == PASS, i.summary
    i = wheels(tmp_path / "low", 0.7, rules={"gear_min_depth_coef": 1.0})
    assert "引擎没有依据，按说明里写的至少 1 个模数算" in i.summary and "比引擎默认" not in i.summary
    assert "没有依据" in wheels(tmp_path / "d", 0.79).summary
    i = wheels(tmp_path / "c", 0.8)
    assert i.status == PASS, i.summary


@pytest.mark.parametrize("module, real, said, apart, want", [(0.5, 1.0, 0.91, 20.15, FAIL), (0.3, 1.0, 0.84, 12.1, FAIL), (0.5, 0.71, 0.8, 20.0, UNCHECKED)])
def test_teeth_that_are_said_too_short_are_asked_for_as_much_as_they_are_drawn(tmp_path, module, real, said, apart, want):
    """What is said may be .05 mm off the model, and with small teeth that is a lot."""
    i = involutes(tmp_path, apart, 0.1, bore=2.06, teeth=40, tip=20 + real, base=18.75, module=module, change=lambda d, _: d["gears"][0].update(addendum_coef=said))
    assert i.status == want and ("按模型上量到的齿高算" in i.summary) == (want == FAIL), i.summary


def involutes(root, apart, thinner, bore=2.1, teeth=12, tip=7.0, base=4.75, change=lambda d, put_: None, cut=None, module=1.0):
    """A pair with true flanks; `cut`: what is done to each wheel, given the place of its axis and which way the other lies."""
    def f(d):
        for n, x, hole_, first, way in (("one", X, 2.5, 0, 1), ("two", X + apart, bore / 2, 180 + 180 / teeth, -1)):
            w = involute(x, hole_, first, thinner, teeth=teeth, tip=tip, root=base, module=module)
            put(root, d, n, cut(w, x, way) if cut else w)
        for k in "ab":
            d["gears"][0][k]["teeth"] = teeth
        d["gears"][0]["module"] = module
        change(d, None)
    return pair(root, apart=apart, bore=bore, change=f)["gear.g.mesh"]


def test_flanks_that_meet_keep_the_axes_apart(tmp_path):
    """At 11.8 the ratio is 1.178, but with next to no backlash the wheels stop at about 11.93; with twice that nobody can say."""
    said = {n: involutes(tmp_path / n, 12.0, thin, bore=2.4) for n, thin in (("a", 0.02), ("b", 0.05), ("c", 0.4))}
    assert [said[n].status for n in "abc"] == [PASS, UNCHECKED, FAIL], [i.summary for i in said.values()]
    assert "晃不到那么近" in said["b"].summary and said["b"].details["needed_is_a_guess"]


def test_small_teeth_whose_flanks_meet_before_a_tip_reaches_a_root(tmp_path):
    """Module 0.5 with 0.15 of play, 0.125 between tip and root: with little backlash the flanks stop the wheels first."""
    said = {thin: involutes(tmp_path / str(thin), 10.0, thin, bore=2.3, teeth=20, tip=11.0, base=8.75, module=0.5) for thin in (0.04, 0.3)}
    assert said[0.04].status == PASS, said[0.04].summary
    assert said[0.3].status == UNCHECKED and "顶到对方齿根" in said[0.3].summary and said[0.3].details["needed_is_a_guess"], said[0.3].summary


def test_a_hole_towards_the_other_wheel_is_not_the_root_either(tmp_path):
    i = involutes(tmp_path, 19.78, 0.4, teeth=20, tip=11.0, base=8.75, cut=lambda w, x, way: w - cyl(0.6, 3, 9, x + 7 * way, 0))
    assert i.status == UNCHECKED and "顶到对方齿根" in i.summary


def test_a_gap_in_the_back_that_is_filled(tmp_path):
    """The wheel cannot be turned round: the tips of the other one reach in to 5."""
    def fill(w, x, way):
        half = (cyl(5.85, 4, 8, x, 0) - cyl(4, 3, 9, x, 0)) - box(x - 1.5, x + 9, -9, 9, 3, 9) if way == 1 else None
        return w + half if half else w
    whole = lambda d, _: d["gears"][0].update(full_turn=True)
    assert involutes(tmp_path / "a", 12.0, 0.4, cut=fill).status == PASS
    assert involutes(tmp_path / "b", 12.0, 0.4, change=whole).status == PASS
    i = involutes(tmp_path / "c", 12.0, 0.4, cut=fill, change=whole)
    assert i.status == UNCHECKED and "齿尖顶进对方齿根" in i.summary


def test_big_teeth_get_no_more_slack(tmp_path):
    def big(d):
        for n, x, bore, first in (("one", X, 2.5, 0), ("two", X + 47.965, 1.05, 195)):
            put(tmp_path, d, n, involute(x, bore, first, 0.4, module=4))
        x = X + 47.965
        put(tmp_path, d, "floor", box(X - 60, X + 130, -70, 70, -4, 3.7) - cyl(1.0, -5, 5, x, 0))
        put(tmp_path, d, "lid", box(X - 60, X + 130, -70, 70, 8.3, 12.3) - cyl(1.5, 5, 20, x, 0))
        d["gears"][0]["module"] = 4
        d["rules"] = {"gear_min_depth_coef": 2.0}
    i = pair(tmp_path, apart=47.965, change=big)["gear.g.mesh"]
    assert i.status == FAIL and i.margin["short_by"] == pytest.approx(0.015, abs=0.002), i.summary


@pytest.mark.parametrize("hub", [4.0, 5.5])
def test_the_hub_of_a_segment_is_not_the_root(tmp_path, hub):
    def segment(w, x, way):
        far = bd.Pos(x, 0, 0) * bd.Rot(0, 0, 0 if way == 1 else 180) * bd.Pos(0, 0, 3) * bd.extrude(bd.Polygon((0, 0), (20, 20), (20, -20), align=None), 6, dir=(0, 0, 1))
        return (w & far) + (cyl(hub, 4, 8, x, 0) - cyl(2.5 if way == 1 else 1.05, 3, 9, x, 0))
    i = involutes(tmp_path, 19.78, 0.4, teeth=20, tip=11.0, base=8.75, cut=segment)
    assert i.status == UNCHECKED and "顶到对方齿根" in i.summary


@pytest.mark.parametrize("apart, how", [(12.35, "挪近"), (11.8, "挪远")])
def test_without_play_the_axes_have_to_move(tmp_path, apart, how):
    """Two fixed shafts. With 12 teeth the ratio drops when they are too close as well."""
    def fixed(d, _):
        d["gears"][0]["b"] = {"part": "two", "teeth": 12, "axis": {"point": [X + apart, 0, 0], "dir": [0, 0, 1]}}
        d["steps"] = [s for s in d["steps"] if s.get("part") != "axle"]
        d["holes"] = [h for h in d["holes"] if h["id"] not in ("turn", "seat")]
        del d["parts"]["axle"], d["standard_parts"]["axle"]
    i = involutes(tmp_path, apart, 0.4, change=fixed)
    assert i.status == FAIL and i.details["play_mm"] == 0 and how in i.suggestions[0]["text"], i.summary
