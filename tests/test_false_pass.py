"""Situations that must never come out as "pass": each one did in an early version of the engine."""
import json
import math
import time

import build123d as bd
import numpy as np
import pytest
from synth import box, build, check, cyl, hole, plate

from pac import geom
from pac.core import FAIL, PASS, UNCHECKED
from pac.package import load

GOOD = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


# --- path ------------------------------------------------------------------------------------------
@pytest.mark.usefixtures("alone")
def test_oversized_pin_in_a_tight_hole_is_not_a_press_fit(tmp_path):
    r = check(build(tmp_path, {"top": plate(7, 10, 1.0)}, [hole("a", "top", 10, 7, 1.0, "tight")]))
    assert r["path"].status == FAIL


@pytest.mark.usefixtures("alone")
def test_screw_head_is_checked_on_the_way_and_at_the_end(tmp_path):
    screw = cyl(1.0, -1, 11) + cyl(1.9, 10, 11)
    ring = {**GOOD, "ring": plate(14, 15, 2.6)}
    r = check(build(tmp_path / "ring", ring, [hole("r", "ring", 15, 14, 2.6, "loose"), *HOLES], pin=screw))
    assert r["path"].status == FAIL and r["path"].details["final_position_clear"]
    buried = {"top": plate(7, 10.5), "low": GOOD["low"]}
    r = check(build(tmp_path / "buried", buried, [hole("a", "top", 10.5, 7), HOLES[1]], pin=screw))
    assert r["path"].status == FAIL and not r["path"].details["final_position_clear"]


def test_thin_plate_and_thin_mover_do_not_slip_between_samples(tmp_path):
    parts = {"top": plate(0, 0.2), "film": box(-3, 3, -3, 3, 5.13, 5.23)}
    r = check(build(tmp_path, parts, [hole("a", "top", 0.2, 0)], pin=cyl(1.0, 0, 0.2)))
    assert r["path"].status == FAIL and r["path"].details["first_contact"]["part"] == "film"


@pytest.mark.parametrize("x", [1.5, 5.0])
def test_pin_model_off_its_axis(tmp_path, x):
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, -1, 11, x)))
    assert r["pin"].status == FAIL and r["path"].status == UNCHECKED and r["removal"].status == UNCHECKED


def test_pin_model_of_another_size(tmp_path):
    r = check(build(tmp_path / "d", GOOD, HOLES, diameter={"value": 3.0, "source": "drawing"}))
    assert r["pin"].status == FAIL and "3" in r["pin"].summary and r["path"].status == UNCHECKED
    r = check(build(tmp_path / "l", GOOD, HOLES, length={"value": 8.0, "source": "drawing"}))
    assert r["pin"].status == FAIL and "长度" in r["pin"].summary


def test_pin_with_a_flat_is_not_a_round_pin(tmp_path):
    flat = cyl(1.0, -1, 11) - box(0.5, 2, -2, 2, 0, 11)
    r = check(build(tmp_path, GOOD, HOLES, pin=flat))
    assert r["pin"].status == UNCHECKED and r["path"].status == UNCHECKED


def test_pin_with_a_flat_is_noticed_without_a_described_diameter(tmp_path):
    flat = cyl(1.0, -1, 11) - box(0.5, 2, -2, 2, 0, 11)
    for name, pin, want in (("flat", flat, UNCHECKED), ("round", cyl(1.0, -1, 11), PASS)):
        root = build(tmp_path / name, GOOD, HOLES, pin=pin)
        data = json.loads((root / "assembly.json").read_text())
        del data["standard_parts"]["pin"]["diameter"]
        (root / "assembly.json").write_text(json.dumps(data))
        r = check(root)
        assert r["pin"].status == UNCHECKED and r["path"].status == want


def test_several_screws_in_one_file_are_not_checked_as_one(tmp_path):
    r = check(build(tmp_path, GOOD, HOLES, pin=bd.Compound([cyl(1.0, -1, 11), cyl(1.0, -1, 11, 6)])))
    assert r["pin"].status == FAIL and r["path"].status == UNCHECKED


# --- geometry kernel ---------------------------------------------------------------------------------
def test_blocker_made_of_overlapping_solids_is_seen(tmp_path):
    clip = bd.Compound([box(-3, 3, -3, 3, 14, 15), box(-3, 3, -3, 3, 14.2, 15.2)])
    assert check(build(tmp_path, {**GOOD, "clip": clip}, HOLES))["path"].status == FAIL


def test_part_with_a_loose_surface_is_unusable(tmp_path):
    wall = bd.Compound([box(20, 21, 0, 1, 0, 1), bd.Pos(0, 0, 14) * bd.Face.make_rect(6, 6)])
    r = check(build(tmp_path, {**GOOD, "wall": wall}, HOLES))
    assert r["path"].status == UNCHECKED and "surfaces" in r["path"].summary


def test_kernel_error_makes_one_check_unchecked(tmp_path, monkeypatch):
    from pac.context import StepContext

    def boom(*a, **k):
        raise RuntimeError("kernel")
    monkeypatch.setattr(StepContext, "sweep", boom)
    r = check(build(tmp_path, GOOD, HOLES))
    assert r["path"].status == r["removal"].status == UNCHECKED and "kernel" in r["path"].summary
    assert r["holes"].status == PASS


# --- description leaves something out --------------------------------------------------------------------
def test_hole_missing_from_the_description(tmp_path):
    r = check(build(tmp_path, {**GOOD, "mid": plate(4, 6, 2.0)}, HOLES))
    assert r["holes"].status == UNCHECKED
    assert "mid" in r["holes"].summary


def test_axis_that_misses_the_holes(tmp_path):
    root = build(tmp_path, GOOD, HOLES, pin=cyl(1.0, -1, 11, 0.09), insert={"axis": {"point": [0.09, 0, 10], "dir": [0, 0, -1]}})
    r = check(root)
    assert r["holes"].status == FAIL and "离销轴 0.09" in r["holes"].summary


def test_place_route_is_reported_as_unchecked(tmp_path):
    step = {"id": "2", "action": "place", "part": "low"}
    r = check(build(tmp_path, GOOD, HOLES, before=[step]), "2")
    assert r["final_clear"].status == PASS and r["path"].status == UNCHECKED


# --- loose parts -----------------------------------------------------------------------------------------
def link(tmp_path, slot=None, extra=(), **insert):
    """A loose link between two plates; with `slot` (degrees) two walls let it slide one way only."""
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7)}
    if slot is not None:
        turn = bd.Rot(0, 0, slot)
        parts["link"] = turn * parts["link"]
        parts["walls"] = turn * (box(-8, 8, 2.04, 3, 4, 6) + box(-8, 8, -3, -2.04, 4, 6) + box(-9, -8, -3, 3, 4, 6))
    holes = [HOLES[0], hole("m", "link", 6, 4), HOLES[1]]
    steps = [{"id": "2", "action": "place", "part": "link"}, *extra]
    return build(tmp_path, parts, holes, before=steps, insert=insert)


HOLD = {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}


@pytest.mark.parametrize("angle", [0, 22.5, 41])
def test_slot_is_found_at_any_angle(tmp_path, angle):
    r = check(link(tmp_path, angle, [HOLD], aligned_by="3"), "3")
    assert r["locating"].status == FAIL and r["locating"].details["play"]["unbounded"]


def test_play_is_searched_beyond_what_a_large_hole_allows(tmp_path):
    parts = {"top": plate(7, 10, 7), "link": box(-6, 6, -6, 6, 4, 6) - cyl(3.5, 3, 7)}
    holes = [hole("a", "top", 10, 7, 7, "loose"), hole("m", "link", 6, 4, 7, "loose")]
    root = build(tmp_path, parts, holes, before=[{"id": "2", "action": "place", "part": "link"}, HOLD],
                 insert={"aligned_by": "3"})
    assert check(root, "3")["locating"].status == FAIL


# --- found by the self-review of PR 4 ----------------------------------------------------------------------
@pytest.mark.parametrize("z0, z1, missed", [(40, 52, ["a", "b"]), (12, 24, ["a", "b"]), (-30, -18, ["a", "b"]), (5, 11, ["b"])])
def test_pin_that_ends_up_outside_its_holes(tmp_path, z0, z1, missed):
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, z0, z1)))
    assert r["path"].status == FAIL and r["path"].details["not_reached"] == missed


def test_sweep_refuses_a_negative_travel(tmp_path):
    from pac.context import StepContext
    from pac.package import load
    pkg = load(build(tmp_path, GOOD, HOLES))
    ctx = StepContext(pkg, pkg.steps[-1])
    with pytest.raises(ValueError):
        ctx.sweep(ctx.pin, ctx.installed, -1.0, -20.0)


@pytest.mark.parametrize("up", [0.5, 0.55, 0.6, 0.65, 0.7, 0.75])
def test_thin_square_flange_does_not_slip_through_a_thin_plate(tmp_path, up):
    pin = cyl(1.0, -1, 10.2 + up) + box(-2, 2, -2, 2, 10 + up, 10.2 + up)
    parts = {**GOOD, "sheet": plate(14, 14.1, 4.2)}
    r = check(build(tmp_path, parts, [hole("s", "sheet", 14.1, 14, 4.2, "loose"), *HOLES], pin=pin))
    assert r["path"].status == FAIL and r["path"].details["first_contact"]["part"] == "sheet"


def test_plain_pin_with_chamfers_keeps_the_long_step(tmp_path):
    from pac.context import SWEEP_STEP
    pin = cyl(1.0, -1, 11)
    r = check(build(tmp_path, GOOD, HOLES, pin=bd.chamfer(pin.edges().filter_by(bd.GeomType.CIRCLE), 0.2)))
    assert r["path"].status == PASS and r["path"].details["sample_step_mm"] == SWEEP_STEP


def test_pin_that_is_thicker_at_the_front(tmp_path):
    holes = [hole("a", "top", 10, 7, 3.2), hole("b", "low", 3, 0, 3.2)]
    pin = cyl(1.55, -1, 9) + cyl(1.0, 9, 11)
    r = check(build(tmp_path, {"top": plate(7, 10, 3.2), "low": plate(0, 3, 3.2)}, holes, pin=pin))
    assert r["pin"].status == FAIL and "3.1" in r["pin"].summary and r["path"].status == UNCHECKED


def test_holes_nobody_could_look_for(tmp_path):
    root = build(tmp_path, {**GOOD, "mid": plate(4, 6, 2.0)}, HOLES)
    (root / "mid.step").write_text((root / "low.step").read_text())
    r = check(root)
    assert r["holes"].status == UNCHECKED and "漏写" in r["holes"].summary


def located(tmp_path, x=0.0, d=2.2, gap=0.04, turn=0.0, box_in=True, fit="slip", extra=None, plug=False, hold=HOLD):
    """A link in a pocket `gap` wider than itself on each side; without `box_in` it is open along local X."""
    half = 2 + gap
    ends = box(-9, -half, -3, 3, 4, 6) + box(half, 9, -3, 3, 4, 6)
    walls = box(-8, 8, half, 3, 4, 6) + box(-8, 8, -3, -half, 4, 6)
    body = box(-2, 2, -2, 2, 4, 6) - (extra if extra is not None else cyl(d / 2, 3, 7, x))
    if plug:
        body = body + cyl(d / 2, 4.5, 5)
    rot = bd.Rot(0, 0, turn)
    parts = {**GOOD, "link": rot * body, "walls": rot * (walls + ends if box_in else walls)}
    holes = [HOLES[0], hole("m", "link", 6, 4, d, fit), HOLES[1]]
    return build(tmp_path, parts, holes, before=[{"id": "2", "action": "place", "part": "link"}, hold], insert={"aligned_by": "3"})


def test_well_located_link_passes(tmp_path):
    assert check(located(tmp_path), "3")["locating"].status == PASS


def test_locating_means_nothing_for_a_hole_that_is_wrong_itself(tmp_path):
    assert check(located(tmp_path / "off", x=0.3), "3")["locating"].status == UNCHECKED
    assert check(located(tmp_path / "plug", plug=True), "3")["locating"].status == UNCHECKED


def test_offset_of_the_hole_counts_against_the_play(tmp_path):
    good = check(located(tmp_path / "a"), "3")["locating"].details["holes"][0]["margin_mm"]
    r = check(located(tmp_path / "b", x=0.049), "3")["locating"]
    assert good > 0 and r.status == UNCHECKED and "倒角" in r.summary     # 0.049 + 0.06 is more than the 0.10 allowed


@pytest.mark.parametrize("gap", [0, 0.001, 0.005])
@pytest.mark.parametrize("turn", [0, 3.75, 41])
def test_close_fitting_rail_at_any_angle_is_not_a_locator(tmp_path, gap, turn):
    r = check(located(tmp_path, gap=gap, turn=turn, box_in=False), "3")["locating"]
    assert r.status == FAIL and r.details["play"]["unbounded"]


def test_every_hole_of_the_held_part_counts(tmp_path):
    body = cyl(1.6, 5, 7) + cyl(1.02, 3, 5)
    root = located(tmp_path, d=3.2, gap=0.3, extra=body)
    data = json.loads((root / "assembly.json").read_text())
    data["holes"][1]["to"][2] = 5
    data["holes"].append(hole("m2", "link", 5, 4, 2.04))
    data["steps"][-1]["through"] = ["a", "m", "m2", "b"]
    (root / "assembly.json").write_text(json.dumps(data))
    r = check(root, "3")["locating"]
    assert r.status == FAIL and [h["hole"] for h in r.details["holes"]] == ["m", "m2"]


def test_tight_hole_that_only_needs_the_tip_chamfer_is_not_called_unlocated(tmp_path):
    r = check(located(tmp_path, d=2.0, gap=0.003, fit="tight"), "3")["locating"]
    assert r.status == UNCHECKED and "倒角" in r.summary


def framed(tmp_path, frame_d, fits, base=True):
    """The pocket itself is a separate frame, held by a pin of its own."""
    frame = box(-9, 9, -3, 3, 4, 6) - box(-2.04, 2.04, -2.04, 2.04, 3, 7) - cyl(frame_d / 2, 3, 7, 6)
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7), "frame": frame, "peg": cyl(1.0, -1, 6.5, 6)}
    if base:
        parts["low"] = parts["low"] - cyl(1.0, -1, 4, 6)
    def at6(h):
        return {**h, "from": [6, 0, h["from"][2]], "to": [6, 0, h["to"][2]]}
    holes = [*HOLES, hole("m", "link", 6, 4), at6(hole("f", "frame", 6, 4, frame_d, fits[0]))]
    if base:
        holes.append(at6(hole("g", "low", 3, 0, 2.0, fits[1])))
    before = [{"id": "1a", "action": "place", "part": "frame"},
              {"id": "1b", "action": "insert", "part": "peg", "axis": {"point": [6, 0, 6], "dir": [0, 0, -1]},
               "through": ["f", "g"] if base else ["f"]},
              {"id": "2", "action": "place", "part": "link"}, HOLD]
    root = build(tmp_path, parts, holes, before=before, through=["a", "m", "b"], insert={"aligned_by": "3"})
    return check(root, "3")["locating"]


def test_a_stop_that_can_move_itself_is_not_a_stop(tmp_path):
    assert framed(tmp_path / "tight", 2.0, ("tight", "tight")).status == UNCHECKED
    r = framed(tmp_path / "clearance", 4.0, ("loose", "tight"))
    assert r.status == UNCHECKED and "frame" in r.summary
    assert framed(tmp_path / "alone", 2.0, ("tight",), base=False).status == FAIL


def test_overlapping_solids_do_not_undo_the_relief_of_a_tight_hole(tmp_path):
    bore = cyl(0.975, -1, 11)
    top = bd.Compound([box(-10, 10, -10, 10, 7, 9) - bore, box(-10, 10, -10, 10, 8, 10) - bore])
    r = check(build(tmp_path, {"top": top}, [hole("a", "top", 10, 7, 1.95, "tight")]))
    assert r["path"].status == PASS


def test_pin_with_a_handle_is_tried_as_it_is(tmp_path):
    key = cyl(1.0, -1, 13) + box(-1, 8, -1, 1, 13, 15)
    assert check(build(tmp_path / "free", GOOD, HOLES, pin=key))["path"].status == PASS
    wall = {**GOOD, "wall": box(5, 6, -3, 3, 10, 20)}
    assert check(build(tmp_path / "wall", wall, HOLES, pin=key))["path"].status == FAIL


# --- found by the review of PR 4, round 1 ------------------------------------------------------------------
def test_peg_with_clearance_is_not_a_stop(tmp_path):
    link_ = box(-3, 8, -3, 3, 4, 6) - cyl(1.1, 3, 7) - cyl(1.02, 3, 7, 6)

    def held(where, d, fit):
        parts = {"top": plate(7, 10), "low": plate(0, 3) - cyl(d / 2, -1, 4, 6), "peg": cyl(1, 0, 6, 6), "link": link_}
        g = {**hole("g", "low", 3, 0, d, fit), "from": [6, 0, 3], "to": [6, 0, 0]}
        peg = {"id": "1b", "action": "insert", "part": "peg", "axis": {"point": [6, 0, 3], "dir": [0, 0, -1]}, "through": ["g"]}
        root = build(tmp_path / where, parts, [HOLES[0], hole("m", "link", 6, 4), HOLES[1], g],
                     before=[peg, {"id": "2", "action": "place", "part": "link"}, HOLD],
                     through=["a", "m", "b"], insert={"aligned_by": "3"})
        return check(root, "3")["locating"]
    assert held("clearance", 3.0, "loose").status == UNCHECKED
    assert held("tight", 2.0, "tight").status == UNCHECKED


@pytest.mark.parametrize("turn", [0, 41])
def test_round_rod_in_a_round_channel(tmp_path, turn):
    rot = bd.Rot(0, 0, turn)

    def rod(r, n, x=0):
        return bd.Pos(x, 0, 5) * bd.Rot(0, 90, 0) * bd.Cylinder(r, n)
    parts = {"body": rot * (box(-10, 10, -10, 10, -1, 11) - rod(4.001, 40) - cyl(1.1, -2, 12)),
             "link": rot * (rod(4, 20) - cyl(1.1, -2, 12)), "stop": rot * rod(0.3, 1, 10.5)}
    root = build(tmp_path, parts, [hole("a", "body", 11, 9.1), hole("m", "link", 8.8, 1.2), hole("b", "body", 0.9, -1)],
                 before=[{"id": "2", "action": "place", "part": "link"}, HOLD],
                 insert={"aligned_by": "3", "axis": {"point": [0, 0, 11], "dir": [0, 0, -1]}})
    assert check(root, "3")["locating"].status == FAIL


def test_shaft_thinner_than_described(tmp_path):
    parts = {"top": plate(7, 10, 1.6), "low": plate(0, 3, 1.6)}
    holes = [hole("a", "top", 10, 7, 1.6), hole("b", "low", 3, 0, 1.6)]
    r = check(build(tmp_path / "step", parts, holes, pin=cyl(0.75, -1, 10) + cyl(1.0, 10, 11)))
    assert r["pin"].status == r["path"].status == UNCHECKED and "1.50" in r["pin"].summary
    taper = bd.Pos(0, 0, 4.5) * bd.Cone(0.5, 1.0, 11) + cyl(1.0, 10, 11)
    r = check(build(tmp_path / "taper", GOOD, HOLES, pin=taper))
    assert r["pin"].status == r["path"].status == UNCHECKED


def test_blocked_layer_when_two_parts_touch(tmp_path):
    parts = {"top": plate(5, 10), "low": plate(0, 5, x=0.3)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 5), hole("b", "low", 5, 0)]))
    fc = r["path"].details["first_contact"]
    assert fc["part"] == "low" and fc["layer"].startswith("b")


@pytest.mark.parametrize("z", [0, 10, 30])
def test_depth_is_from_the_entry_wherever_the_axis_point_is(tmp_path, z):
    parts = {"top": plate(7, 10), "low": plate(0, 3, x=0.3)}
    r = check(build(tmp_path, parts, [HOLES[0], HOLES[1]], insert={"axis": {"point": [0, 0, z], "dir": [0, 0, -1]}}))["path"]
    assert abs(r.details["first_contact"]["tip_depth_mm"] - 7) < 0.02 and "入口下 7.0" in r.summary


@pytest.mark.usefixtures("alone")
def test_head_that_hits_names_the_layer_it_hits(tmp_path):
    screw = cyl(1.0, 1, 11) + cyl(1.9, 9.5, 11)
    fc = check(build(tmp_path, GOOD, HOLES, pin=screw))["path"].details["first_contact"]
    assert fc["layer"].startswith("b") and fc["contact_layer"].startswith("a")


def test_hole_the_pin_has_left_is_mentioned(tmp_path):
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, -8, 3)))["path"]
    assert r.status == PASS and r.details["passed_through"] == ["a"] and "路过" in r.summary


def test_wall_relief_that_goes_wrong_is_an_error():
    from pac import geom
    part, ring = plate(0, 3, 1.95), cyl(1.05, -1, 4) - cyl(0.97, -2, 5)
    left = geom.cut_solids(part, ring).volume
    assert abs(part.volume - left - geom.common_volume(part, ring)[0]) < 1e-3


def test_wall_relief_that_returns_nothing_is_an_error(monkeypatch):
    from pac import geom
    monkeypatch.setattr(bd.Solid, "__sub__", lambda self, other: bd.Compound([]))
    with pytest.raises(ValueError):
        geom.cut_solids(box(0, 1, 0, 1, 0, 1), box(5, 6, 5, 6, 5, 6))


@pytest.mark.parametrize("fits, secured, want", [
    (("tight", "tight"), None, "wobbly"),
    (("loose", "self_tap"), None, "wobbly"),
    (("tight", "tight"), "卡扣", "fixed"),
    (None, None, "loose"),                   # the pin goes through the base only
])
def test_only_the_description_makes_a_part_fixed(tmp_path, fits, secured, want):
    from pac.locating import Session
    from pac.package import load
    place = {"id": "2", "action": "place", "part": "one", **({"secured_by": secured} if secured else {})}
    f = fits or ("slip", "tight")
    parts = {"one": plate(4, 6, 2.4 if f[0] == "loose" else 2.0), "base": plate(0, 3, 1.6 if f[1] == "self_tap" else 2.0)}
    holes = [hole("p", "one", 6, 4, 2.4 if f[0] == "loose" else 2.0, f[0]), hole("q", "base", 3, 0, 1.6 if f[1] == "self_tap" else 2.0, f[1])]
    root = build(tmp_path, parts, holes, before=[place], installed=["base"], through=["p", "q"] if fits else ["q"],
                 after=[{"id": "10", "action": "hold", "part": "one", "for_holes": ["p"]}])
    sess = Session(load(root))
    assert [k for k in ("wobbly", "loose") if "one" in sess.not_fixed("10", (k,))] == ([] if want == "fixed" else [want])


def test_peg_across_the_axis_does_not_stop_sliding_along_it(tmp_path):
    def flat(r, y0, y1):
        return bd.Pos(6, (y0 + y1) / 2, 5) * bd.Rot(90, 0, 0) * bd.Cylinder(r, y1 - y0)
    frame = box(-9, 9, -3, 3, 4, 6) - box(-2.03, 2.03, -2.03, 2.03, 3, 7) - flat(0.8, -4, 4)
    parts = {**GOOD, "low": plate(0, 3) + (box(3, 9, 5, 8, 0, 6) - flat(0.8, 4, 9)), "frame": frame,
             "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7), "peg": flat(0.8, -3, 8)}
    holes = [*HOLES, hole("m", "link", 6, 4),
             {**hole("g", "low", 0, 0, 1.6, "tight"), "from": [6, 8, 5], "to": [6, 5, 5]},
             {**hole("f", "frame", 0, 0, 1.6, "tight"), "from": [6, 3, 5], "to": [6, -3, 5]}]
    before = [{"id": "1a", "action": "place", "part": "frame"},
              {"id": "1b", "action": "insert", "part": "peg", "axis": {"point": [6, 8, 5], "dir": [0, -1, 0]}, "through": ["g", "f"]},
              {"id": "2", "action": "place", "part": "link"}, HOLD]
    root = build(tmp_path, parts, holes, before=before, through=["a", "m", "b"], insert={"aligned_by": "3"})
    data = json.loads((root / "assembly.json").read_text())
    data["standard_parts"]["peg"] = {"diameter": {"value": 1.6, "source": "drawing"}, "length": {"value": 11, "source": "drawing"}}
    (root / "assembly.json").write_text(json.dumps(data))
    assert check(root, "1b")["path"].status == PASS          # the peg itself is fine
    assert check(root, "3")["locating"].status == UNCHECKED


def test_part_already_held_by_a_screw_is_not_called_unlocated(tmp_path):
    def at6(h):
        return {**h, "from": [6, 0, h["from"][2]], "to": [6, 0, h["to"][2]]}
    parts = {"top": plate(7, 10) - cyl(1.2, 6, 11, 6), "low": plate(0, 3), "screw": cyl(1.0, 4, 11, 6),
             "link": box(-3, 9, -3, 3, 4, 6) - cyl(1.1, 3, 7) - cyl(0.8, 3, 7, 6)}
    holes = [*HOLES, hole("m", "link", 6, 4), at6(hole("g", "top", 10, 7, 2.4, "loose")), at6(hole("t", "link", 6, 4, 1.6, "self_tap"))]
    before = [{"id": "2", "action": "place", "part": "link"},
              {"id": "2b", "action": "insert", "part": "screw", "axis": {"point": [6, 0, 10], "dir": [0, 0, -1]}, "through": ["g", "t"]}, HOLD]
    root = build(tmp_path, parts, holes, before=before, through=["a", "m", "b"], insert={"aligned_by": "3"})
    assert check(root, "3")["locating"].status == UNCHECKED


# --- found by the closing check of PR 4: a stop on a pin with a little play gives way -----------------------
LINK = box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7)


def at(h, x, y=0):
    return {**h, "from": [x, y, h["from"][2]], "to": [x, y, h["to"][2]]}


def pegged(name, part, x, y, holes, secured):
    return [{"id": "p" + part, "action": "place", "part": part, **({"secured_by": "胶水"} if secured == "glue" else {})},
            {"id": "i" + part, "action": "insert", "part": name, "axis": {"point": [x, y, 6], "dir": [0, 0, -1]}, "through": holes},
            *([{"id": "t" + part, "action": "state", "installed": [part]}] if secured == "state" else [])]


def clear(parts, shifts):
    """Nothing overlaps once the named parts are moved."""
    from pac import geom
    moved = [bd.Pos(*shifts.get(n, (0, 0, 0))) * p for n, p in parts.items()]
    return all(geom.common_volume(p, q)[0] == 0 for i, p in enumerate(moved) for q in moved[i + 1:])


def stop_with_an_offset_hole():
    frame = box(-9, 9, -3, 3, 4, 6) - box(-2.03, 2.03, -2.03, 2.03, 3, 7) - cyl(1.05, 3, 7, 6.045)
    parts = {"top": plate(7, 10), "low": plate(0, 3) - cyl(1, -1, 4, 6), "link": LINK, "frame": frame, "peg": cyl(1, 0, 6, 6)}
    holes = [at(hole("f", "frame", 6, 4, 2.1), 6), at(hole("g", "low", 3, 0, 2.0, "tight"), 6)]
    return parts, {"frame": (-0.094, 0, 0), "link": (-0.123, 0, 0)}, holes, [("peg", "frame", 6, 0, ["f", "g"])]


def stop_that_moves_out_of_the_way():
    low = (plate(0, 3) + box(-8, 2, 2.01, 3, 3, 6) + box(-8, 8, -3, -2.01, 3, 6) + box(-8, -2.01, -3, 3, 3, 6) - cyl(1, -1, 4, 6, 6))
    stop = box(2.01, 8, 1.97, 8, 4, 6) - cyl(1.05, 3, 7, 6, 6)
    parts = {"top": plate(7, 10), "low": low, "link": LINK, "stop": stop, "peg": cyl(1, 0, 6, 6, 6)}
    holes = [at(hole("f", "stop", 6, 4, 2.1), 6, 6), at(hole("g", "low", 3, 0, 2.0, "tight"), 6, 6)]
    return parts, {"stop": (0, 0.045, 0), "link": (2, -0.005, 0)}, holes, [("peg", "stop", 6, 6, ["f", "g"])]


def two_stops_that_move_independently():
    low = (plate(0, 3) + box(-8, -2.025, -8, 3, 3, 6) + box(-3, 8, -8, -2.025, 3, 6) - cyl(1, -1, 4, 6) - cyl(1, -1, 4, 0, 6))
    sx, sy = box(2.025, 8, -1.5, 1.5, 4, 6) - cyl(1.05, 3, 7, 6), box(-1.5, 1.5, 2.025, 8, 4, 6) - cyl(1.05, 3, 7, 0, 6)
    parts = {"top": plate(7, 10), "low": low, "link": LINK, "sx": sx, "sy": sy, "px": cyl(1, 0, 6, 6), "py": cyl(1, 0, 6, 0, 6)}
    holes = [at(hole("fx", "sx", 6, 4, 2.1), 6), at(hole("gx", "low", 3, 0, 2.0, "tight"), 6),
             at(hole("fy", "sy", 6, 4, 2.1), 0, 6), at(hole("gy", "low", 3, 0, 2.0, "tight"), 0, 6)]
    return (parts, {"sx": (0.049, 0, 0), "sy": (0, 0.049, 0), "link": (0.073, 0.073, 0)}, holes,
            [("px", "sx", 6, 0, ["fx", "gx"]), ("py", "sy", 0, 6, ["fy", "gy"])])


@pytest.mark.parametrize("case", [stop_with_an_offset_hole, stop_that_moves_out_of_the_way, two_stops_that_move_independently])
@pytest.mark.parametrize("secured, want", [(None, UNCHECKED), ("glue", UNCHECKED), ("state", PASS)])
def test_stop_on_a_pin_counts_only_when_declared_fixed(tmp_path, case, secured, want):
    parts, shifts, holes, pegs = case()
    assert clear(parts, shifts)          # the stop and the link really can move like this
    before = [s for p in pegs for s in pegged(*p, secured)] + [{"id": "2", "action": "place", "part": "link"}, HOLD]
    root = build(tmp_path, parts, [HOLES[0], hole("m", "link", 6, 4), HOLES[1], *holes], before=before,
                 through=["a", "m", "b"], insert={"aligned_by": "3"})
    r = check(root, "3")["locating"]
    assert r.status == want and (secured == "state" or r.details["fields"] == ["steps[state].installed"])


@pytest.mark.parametrize("rear", ["square", "taper"])
def test_shank_that_is_not_round_behind_the_front(tmp_path, rear):
    back = {"square": box(-0.6, 0.6, -0.6, 0.6, 4, 11), "taper": bd.Pos(0, 0, 7.5) * bd.Cone(1.0, 0.4, 7)}[rear]
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, -1, 4) + back))
    assert r["pin"].status == r["path"].status == UNCHECKED and "a（a）" in r["pin"].summary


def test_point_and_rounded_end_are_still_a_round_pin(tmp_path):
    point = bd.Pos(0, 0, 0.75) * bd.Cone(0.1, 1.0, 1.5) + cyl(1.0, 1.5, 9.5) + bd.Pos(0, 0, 9.5) * bd.Sphere(1.0)
    r = check(build(tmp_path, GOOD, HOLES, pin=point))
    assert r["pin"].status == r["path"].status == PASS


# --- models ----------------------------------------------------------------------------------------
def prism(*points):
    wire = bd.Wire.make_polygon([(*p, 0) for p in points], close=True)
    return bd.Solid.extrude(bd.Face(wire), bd.Vector(0, 0, 5))


BOWTIE = [(0, 0), (6, 4), (6, 0), (0, 2)]


def test_solid_that_runs_through_itself_is_not_used(tmp_path):
    """The kernel calls it valid, but one of its lobes is inside out: nothing has anything in common with it there."""
    lobe = box(0.2, 0.5, 0.8, 1.0, 1, 2)
    bd.export_step(prism(*BOWTIE), str(tmp_path / "b.step"))
    read = bd.import_step(str(tmp_path / "b.step"))
    assert read.solids()[0].is_valid and read.volume > 0 and geom.common_volume(read, lobe)[0] == 0
    with pytest.raises(ValueError, match="runs through itself"):
        geom.load_step(tmp_path / "b.step")
    pkg = load(build(tmp_path / "p", {**GOOD, "bow": prism(*BOWTIE)}, HOLES))
    assert not pkg.parts["bow"].usable and pkg.parts["low"].usable
    r = check(tmp_path / "p")
    assert r["path"].status == UNCHECKED and "runs through itself" in r["path"].reason


@pytest.mark.parametrize("shape", [prism((0, 0), (4, 0), (4, 4), (2, 0.001), (0, 4)), bd.Sphere(3), bd.Torus(5, 1), bd.fillet(bd.Box(5, 5, 5).edges(), 1),
                                   box(0, 1, 0, 1, 0, 1) + box(3, 4, 0, 1, 0, 1), box(-5, 5, -5, 5, 0, 5) - cyl(1, -1, 6) - cyl(1, -1, 6, 2.001)])
def test_sound_solids_are_used(tmp_path, shape):
    bd.export_step(shape, str(tmp_path / "s.step"))
    assert geom.load_step(tmp_path / "s.step").volume == pytest.approx(shape.volume, rel=1e-6)


def bent(turn, tip=0.0):
    """A rod of radius 1 with one round corner at (10, 0, 0)."""
    end = (10 + 10 * math.cos(math.radians(turn)), 10 * math.sin(math.radians(turn)), 0)
    return bd.Rot(0, tip, 0) * bd.sweep(bd.Plane.YZ * bd.Circle(1), path=bd.Polyline((0, 0, 0), (10, 0, 0), end), transition=bd.Transition.ROUND)


@pytest.mark.parametrize("tip", [0, 40])
@pytest.mark.parametrize("turn", [-150, -90, -30, 30, 60, 90, 150])
def test_round_corner_that_is_read_the_wrong_way_round(tmp_path, turn, tip):
    """The kernel takes the rest of the ball at some corners, and what lies there would be in the way of nothing."""
    rod, f = bent(turn, tip), tmp_path / "s.step"
    bd.export_step(rod, str(f))
    read = bd.import_step(str(f))
    if read.volume == pytest.approx(rod.volume, rel=1e-6):
        assert geom.load_step(f).volume == pytest.approx(rod.volume, rel=1e-6)
    else:
        assert read.solids()[0].is_valid and rod.volume - read.volume == pytest.approx(4 / 3 * math.pi, rel=1e-3)
        with pytest.raises(ValueError, match="wrong way round"):
            geom.load_step(f)


def test_round_corner_read_the_wrong_way_round_with_blocks_on_both_sides(tmp_path):
    """The blocks cut into the ball from both sides, and what is read reaches all the way round, like a whole ball."""
    rod = bd.sweep(bd.Plane((0, 0, 0), z_dir=(1, 0, 0)) * bd.Circle(2), path=bd.Polyline((0, 0, 0), (10, 0, 0), (10, 25, 0)), transition=bd.Transition.ROUND)
    rod = rod + bd.Pos(12, 0, 1) * bd.Box(2, 2, 2) + bd.Pos(10, -2, -1) * bd.Box(2, 2, 2)
    f = tmp_path / "s.step"
    bd.export_step(rod, str(f))
    if bd.import_step(str(f)).volume == pytest.approx(rod.volume, rel=1e-6):
        assert geom.load_step(f).volume == pytest.approx(rod.volume, rel=1e-6)
    else:
        assert rod.volume - bd.import_step(str(f)).volume == pytest.approx(4 / 3 * math.pi * 8, rel=1e-3)
        with pytest.raises(ValueError, match="wrong way round"):
            geom.load_step(f)


@pytest.mark.parametrize("arc, used", [(90, True), (180, True), (270, False), (360, True)])
def test_turned_part_with_both_tips(tmp_path, arc, used):
    """An egg, or a slice of it: with more than half a turn it looks like the wrong side of a corner."""
    half = bd.Plane.XZ * (bd.Ellipse(3, 5) & bd.Pos(5, 0) * bd.Rectangle(10, 10))
    bd.export_step(bd.revolve(half, axis=bd.Axis.Z, revolution_arc=arc), str(tmp_path / "s.step"))
    if used:
        assert geom.load_step(tmp_path / "s.step").volume == pytest.approx(60 * math.pi * arc / 360, rel=1e-3)
    else:
        with pytest.raises(ValueError, match="wrong way round"):
            geom.load_step(tmp_path / "s.step")


def thread(turns, pitch=0.5, ridge=0.24):
    path = bd.Helix(pitch, pitch * turns, 1.4)
    tooth = bd.make_face(bd.Plane.XZ * bd.Polyline((1.2, -ridge), (1.5, -0.04), (1.5, 0.04), (1.2, ridge), close=True))
    return cyl(1.25, 0, pitch * turns + 2) + bd.Pos(0, 0, 1) * bd.sweep(tooth, path, is_frenet=True)


def test_thread_that_is_drawn_turn_by_turn_is_read_soon(tmp_path):
    """The kernel's own check for this did not come back within a minute."""
    bd.export_step(thread(10), str(tmp_path / "s.step"))
    began = time.process_time()
    geom.load_step(tmp_path / "s.step")
    assert time.process_time() - began < 20


@pytest.mark.parametrize("d, at", [(0.06, 0.0), (3.0, 0.0), (3.0, 100000.0)])
def test_small_lobe_is_found(tmp_path, d, at):
    shape = prism(*[(x * d / 6, y * d / 6) for x, y in BOWTIE])
    bd.export_step(bd.Pos(at, 0, 0) * shape, str(tmp_path / "s.step"))
    with pytest.raises(ValueError):
        geom.load_step(tmp_path / "s.step")


def test_lobe_next_to_many_holes_is_found(tmp_path):
    """The lobe has a handful of triangles, the holes next to it have fifty thousand."""
    outline = [(100, 30), (108, 34), (108, 30), (100, 34), (100, 60), (0, 60), (0, 0), (100, 0)]
    holes = [bd.Wire.make_circle(0.8, bd.Plane((5 + i % 20 * 2.2, 5 + i // 20 * 2.2, 0))) for i in range(420)]
    face = bd.Face(bd.Wire.make_polygon([(*p, 0) for p in outline], close=True), holes)
    grille = bd.Pos(-107, -32, 3.5) * bd.Solid.extrude(face, bd.Vector(0, 0, 3))
    r = check(build(tmp_path, {**GOOD, "grille": grille}, HOLES))
    assert r["path"].status == UNCHECKED


@pytest.mark.parametrize("rise, crosses", [(0, True), (10, False)])
def test_tube_that_comes_back_through_itself(tmp_path, rise, crosses):
    """No face ends where it crosses, and most of the tube is sound."""
    way = bd.Spline((0, 0, 0), (40, 0, 0), (60, 20, 0), (40, 40, rise), (20, 20, rise), (20, -20, rise))
    bd.export_step(bd.sweep(bd.Plane(way @ 0, z_dir=way % 0) * bd.Circle(1), way), str(tmp_path / "s.step"))
    if crosses:
        with pytest.raises(ValueError, match="runs through itself"):
            geom.load_step(tmp_path / "s.step")
    else:
        geom.load_step(tmp_path / "s.step")


@pytest.mark.parametrize("r", [2.05, 2.3, 3])
def test_elbow_bent_tighter_than_its_radius_is_refused_soon(tmp_path, r):
    way = bd.Edge.make_circle(2, bd.Plane.XZ, 0, 90)
    bd.export_step(bd.sweep(bd.Plane(way @ 0, z_dir=way % 0) * bd.Circle(r), way), str(tmp_path / "s.step"))
    began = time.process_time()
    with pytest.raises(ValueError, match="runs through itself"):
        geom.load_step(tmp_path / "s.step")
    assert time.process_time() - began < 20


@pytest.mark.parametrize("name, value", [("PAIRS", 10), ("TOUCHING", 10), ("CROWD", 1), ("LINES", 10)])
def test_tangle_is_given_up_and_not_called_sound(monkeypatch, name, value):
    monkeypatch.setattr(geom, name, value)
    assert "too tangled" in geom.fault_of(bd.Solid.make_box(4, 4, 4))


def test_ring_that_closes_on_itself_does_not_take_for_ever(tmp_path):
    """Its skin touches itself all the way round at two points, in slivers: no answer is an answer, but it has to come."""
    bd.export_step(bd.Solid.make_torus(1.9, 2), str(tmp_path / "s.step"))
    began = time.process_time()
    try:
        geom.load_step(tmp_path / "s.step")
    except ValueError as exc:
        assert "too tangled" in str(exc)
    assert time.process_time() - began < 60


def test_slit_between_the_triangles_is_not_a_fault(tmp_path):
    """The triangles of two faces of this sound block do not quite meet, and a line that goes through there counts wrong."""
    block = bd.Box(20, 20, 20)
    for at, turn, tool in (((0.6213, -5.8825, -3.8347), (90, 83.9499, 45), bd.Cylinder(2.1068, 30)), ((-8.6137, -1.1346, -7.177), (45, 0, 45), bd.Cylinder(3.1696, 30)),
                           ((-2.0231, -7.3006, -4.2841), (45, 90, 90), bd.Sphere(4.3959))):
        block -= bd.Pos(*at) * bd.Rot(*turn) * tool
    bd.export_step(block, str(tmp_path / "s.step"))
    assert geom.load_step(tmp_path / "s.step").volume == pytest.approx(block.volume, rel=1e-6)


def test_a_count_that_does_not_end_at_nothing_says_nothing():
    """Two plates over each other; without the underside of the upper one, lines go in twice and come out once."""
    lower, upper = (geom.triangles(bd.Pos(0, 0, z) * bd.Box(40, 40, 1), 0.01) for z in (0, 2))
    assert geom.runs_through_itself(lower + upper, 0.01) is False
    open_below = [f for f in upper if not np.allclose(f[:, :, 2], 1.5)]
    assert len(open_below) == 5 and geom.runs_through_itself(lower + open_below, 0.01) is None


def test_island_in_a_hole_drawn_as_one_solid_is_not_used(tmp_path):
    """The kernel does not see the island, and says that the solid is not valid."""
    def square(h):
        return bd.Wire.make_polygon([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], close=True)
    shape = bd.Solid.extrude(bd.Face(square(8), [square(5), square(2)]), bd.Vector(0, 0, 2))
    bd.export_step(shape, str(tmp_path / "s.step"))
    with pytest.raises(ValueError, match="not valid"):
        geom.load_step(tmp_path / "s.step")


def test_two_solids_of_one_file_may_overlap(tmp_path):
    """Two crossed screws drawn into one file: each of them is sound, and is compared by itself."""
    bd.export_step(bd.Compound(children=[cyl(1, 0, 9), bd.Pos(0, 0, 4) * bd.Rot(90, 0, 0) * bd.Cylinder(1, 9)]), str(tmp_path / "s.step"))
    assert len(geom.load_step(tmp_path / "s.step").solids()) == 2


@pytest.mark.parametrize("up, tilt", [(0, 0), (3.3, 0), (0, 30), (3.3, 37)])
def test_the_other_end_of_a_stepped_hole_is_not_passed_over(tmp_path, up, tilt):
    """Written is the narrow end only. Where the two ends meet they may seem to lie over each other by a rounding error, and that depends on where they are."""
    way = bd.Pos(0, 0, up) * bd.Rot(0, tilt, 0)

    def at(z):
        return [*(way * bd.Pos(0, 0, z)).position]
    parts = {"top": plate(7, 10), "low": plate(0, 1.7) + box(-10, 10, -10, 10, 1.7, 3) - cyl(1.3, 1.7, 4)}
    holes = [hole("a", "top", 10, 7) | {"from": at(10), "to": at(7)}, hole("b", "low", 1.7, 0) | {"from": at(1.7), "to": at(0)}]
    a, b = bd.Vector(*at(10)), bd.Vector(*at(9))
    root = build(tmp_path, {n: way * s for n, s in parts.items()}, holes, pin=way * cyl(1, -1, 11), length={"value": 12, "source": "drawing"},
                 insert={"axis": {"point": at(10), "dir": [*(b - a)]}})
    r = check(root)
    assert r["holes"].status == r["press"].status == UNCHECKED and "说明里没写的孔：low" in r["holes"].summary, r["holes"].summary


def bored(root, wide=5.0, head=4.4, fit="self_tap", way=None, aside=0.0, known=True, more=None, meant=None, tail=8.5, under=None, made="bought"):
    """A screw through a hole that goes on wider for its head; only the narrow end is listed."""
    way = way or bd.Pos(0, 0, 0)

    def at(z):
        return [*(way * bd.Pos(0, 0, z)).position]
    low = 1.6 if fit in ("self_tap", "thread") else 2.0
    pin = cyl(1, -1, tail) + (cyl(head / 2, tail, tail + 1.5) if isinstance(head, float) else bd.Pos(0, 0, 9) * bd.Cone(1, 2, 1) if head else cyl(1, 8, 10))
    parts = {"top": box(-10, 10, -10, 10, 7, 11) - cyl(1.1, 6, 8.5) - bd.Pos(aside, 0, 0) * cyl(wide / 2, 8.5, 12), "low": plate(0, 3, low)} | (more or {})
    holes = [hole("a", "top", 8.5, 7) | {"from": at(8.5), "to": at(7)}, hole("b", "low", 3, 0, low, fit) | {"from": at(3), "to": at(0)}]
    if meant:
        holes.append(hole("c", "top", 10.9, 8.6, wide, meant) | {"from": at(10.9), "to": at(8.6)})
    through = ["a", "b"]
    root = build(root, {n: way * s for n, s in (parts | (under or {})).items()}, holes, pin=way * pin, length={"value": round(pin.bounding_box().size.Z, 3), "source": "drawing"},
                 through=through, insert={"axis": {"point": at(12), "dir": [*(bd.Vector(*at(9)) - bd.Vector(*at(10)))]}} | ({"with": list(under)} if under else {}),
                 installed=list(parts))
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["schema"] = "pac.assembly/2"
    for n in ("pin", *(under or {})):
        d["parts"][n]["kind"] = made
    if known and isinstance(head, float):
        d["standard_parts"]["pin"] |= {"head_diameter": {"value": head, "source": "drawing"}, "head_height": {"value": 1.5, "source": "drawing"}}
    f.write_text(json.dumps(d), encoding="utf-8")
    return check(root)


@pytest.mark.parametrize("how, listed", [
    ({}, True), ({"wide": 4.6}, True), ({"known": False}, True), ({"fit": "tight"}, False), ({"wide": 2.6, "head": None}, False), ({"wide": 2.9, "head": None, "fit": "tight"}, True), ({"wide": 2.9, "head": None, "fit": "tight", "made": "printed"}, False),
    ({"wide": 2.9, "head": "taper"}, False), ({"aside": 0.3}, False), ({"more": {"ring": cyl(2.5, 8.5, 9) - cyl(1.2, 8, 10)}, "tail": 9.0}, False),
    ({"wide": 7.0, "under": {"washer": cyl(3.49, 8.5, 9) - cyl(1.1, 8, 10)}, "tail": 9.0}, False), ({"meant": "heat_set"}, False), ({"head": 4.0, "under": {"washer": cyl(2.05, 8.5, 9) - cyl(1.1, 8, 10)}, "tail": 9.0}, True), ({"under": {"washer": cyl(2.45, 8.5, 9) - cyl(1.1, 8, 10)}, "tail": 9.0}, False)],
    ids=["the head of a screw", "too little room for the head", "nobody knows how wide the head is", "the head of a pin", "close round the shank", "no head", "no head, and printed", "a taper", "beside the axis",
         "something else in it", "a wide washer that is close", "a nut is meant to be there", "a washer", "a washer that is close"])
def test_a_hole_that_goes_on_much_wider_is_the_same_hole(tmp_path, how, listed):
    """A counterbore for the head of a screw need not be listed: the shank cannot touch it, and what the room round the head is, is said on its own."""
    r = bored(tmp_path, **how)
    assert ("undeclared" not in r["holes"].details) == listed, r["holes"].summary
    into = how.get("wide", 5.0) >= 4.6 and listed
    assert ("头周围见「螺丝头周围放不放得下」" in r["holes"].summary) == into and ("head" in r or not into)
    if how in ({"wide": 4.6}, {"known": False}):          # which says so itself
        assert r["head"].status == (FAIL if "wide" in how else UNCHECKED)


def test_a_flat_beside_a_round_wall_is_seen(tmp_path):
    """The wide end is round for the most part only: what stands in it comes close to the shank."""
    top = box(-10, 10, -10, 10, 7, 11) - cyl(1.1, 6, 8.5) - (cyl(1.45, 8.5, 12) - box(1.15, 4, -3, 3, 8, 12))
    r = bored(tmp_path, wide=2.9, head=None, fit="tight", more={"top": top})["holes"]
    assert r.status == UNCHECKED and "只有" in r.summary, r.summary


@pytest.mark.parametrize("how", [{}, {"wide": 2.6, "head": None}, {"known": False}], ids=["passed", "close", "not known"])
def test_a_stepped_hole_says_the_same_whichever_way_it_is_turned(tmp_path, how):
    ways = [bd.Pos(0, 0, 0), bd.Pos(1.7, -2.3, 3.3), bd.Rot(0, 30, 0), bd.Rot(0, 90, 0), bd.Rot(17, 0, 41), bd.Pos(3.1, 0, 7.7) * bd.Rot(0, 37, 0), bd.Rot(180, 0, 0), bd.Pos(0, 11.3, 0) * bd.Rot(63, 20, 5)]
    said = [{k: (i.status, i.summary) for k, i in bored(tmp_path / str(n), way=w, **how).items()} for n, w in enumerate(ways)]
    assert all(s == said[0] for s in said), [{k: (v, s[k]) for k, v in said[0].items() if s[k] != v} for s in said]


@pytest.mark.parametrize("slope", [0, 1, -1])
def test_a_step_that_is_not_square_hides_no_tight_end(tmp_path, slope):
    """The two ends lie over each other in height then. Listed is the wide one; the narrow one is as tight as the hole below."""
    step = bd.Pos(0, 0, 9) * bd.Rot(0, slope, 0) * bd.Pos(0, 0, 5) * bd.Box(30, 30, 10)
    parts = {"top": box(-10, 10, -10, 10, 7, 11) - cyl(1, 6, 12) - (cyl(1.3, 6, 12) & step), "low": plate(0, 3, 2.0)}
    r = check(build(tmp_path, parts, [hole("a", "top", 11, 9.05, 2.6, "loose"), hole("b", "low", 3, 0, 2.0, "tight")]))
    assert r["holes"].status == r["press"].status == UNCHECKED and "说明里没写的孔：top Ø2.00" in r["holes"].summary, r["holes"].summary


def test_a_step_that_is_not_square_hides_no_end_beside_the_axis(tmp_path):
    """As wide as the listed one, but off its axis, so that the pin just touches it."""
    step = bd.Pos(0, 0, 9) * bd.Rot(0, 1, 0) * bd.Pos(0, 0, 5) * bd.Box(30, 30, 10)
    parts = {"top": box(-10, 10, -10, 10, 7, 11) - (bd.Pos(0.1, 0, 0) * cyl(1.1, 6, 12) - step) - (cyl(1.1, 6, 12) & step), "low": plate(0, 3, 2.0)}
    r = check(build(tmp_path, parts, [hole("a", "top", 11, 9.1), hole("b", "low", 3, 0, 2.0, "tight")]))
    assert r["holes"].status == r["press"].status == UNCHECKED and "说明里没写的孔：top" in r["holes"].summary, r["holes"].summary
