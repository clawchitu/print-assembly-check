"""Situations that must never come out as "pass": each one did in an early version of the engine."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import FAIL, PASS, UNCHECKED

GOOD = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


# --- path ------------------------------------------------------------------------------------------
def test_oversized_pin_in_a_tight_hole_is_not_a_press_fit(tmp_path):
    r = check(build(tmp_path, {"top": plate(7, 10, 1.0)}, [hole("a", "top", 10, 7, 1.0, "tight")]))
    assert r["path"].status == FAIL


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
    assert framed(tmp_path / "tight", 2.0, ("tight", "tight")).status == PASS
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
    assert held("tight", 2.0, "tight").status == PASS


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


def held_by(root):
    """{part: fixed / wobbly / loose} when step 10 starts, seen along the default pin."""
    from pac.locating import Session
    from pac.package import load
    pkg = load(root)
    sess, along = Session(pkg), next(s for s in pkg.steps if s.id == "9")
    wobbly, loose = (sess.not_fixed("10", along, (k,)) for k in ("wobbly", "loose"))
    seen = [s.part for s in pkg.steps if s.action in ("place", "insert")]
    return {n: "wobbly" if n in wobbly else "loose" if n in loose else "fixed" for n in seen}


@pytest.mark.parametrize("name, d, fit, want", [
    ("grip", (2.0, 2.0), ("tight", "tight"), "fixed"),
    ("tap", (1.6, 1.6), ("self_tap", "self_tap"), "fixed"),
    ("slip", (2.2, 2.0), ("slip", "tight"), "wobbly"),
    ("slip in the base", (2.0, 2.2), ("tight", "slip"), "wobbly"),
    ("under a head", (2.4, 1.6), ("loose", "self_tap"), "wobbly"),
    ("only called tight", (3.0, 2.0), ("tight", "tight"), "wobbly"),
])
def test_what_holds_a_part_is_measured(tmp_path, name, d, fit, want):
    parts = {"one": plate(4, 6, d[0]), "base": plate(0, 3, d[1])}
    root = build(tmp_path, parts, [hole("p", "one", 6, 4, d[0], fit[0]), hole("q", "base", 3, 0, d[1], fit[1])],
                 before=[{"id": "2", "action": "place", "part": "one"}], installed=["base"],
                 after=[{"id": "10", "action": "hold", "part": "one", "for_holes": ["p"]}])
    assert held_by(root)["one"] == want


def test_part_between_two_threads_is_not_clamped(tmp_path):
    base = plate(7, 10, 1.6) + plate(0, 3, 1.6)
    parts = {"base": base + box(-12, -10, -10, 10, 0, 10), "frame": plate(4, 6, 4.0)}
    holes = [hole("g", "base", 10, 7, 1.6, "self_tap"), hole("f", "frame", 6, 4, 4.0, "loose"), hole("d", "base", 3, 0, 1.6, "self_tap")]
    root = build(tmp_path, parts, holes, before=[{"id": "2", "action": "place", "part": "frame"}], installed=["base"],
                 after=[{"id": "10", "action": "hold", "part": "frame", "for_holes": ["f"]}])
    assert held_by(root) == {"frame": "wobbly", "pin": "fixed"}


@pytest.mark.parametrize("wrong", ["file", "range", "position"])
def test_grip_that_cannot_be_measured_holds_nothing_firmly(tmp_path, wrong):
    dim = {"range": [1.95, 2.15]} if wrong == "range" else {}
    pin = cyl(1.0, 3.5, 11) if wrong == "position" else None      # does not reach the base
    root = build(tmp_path, {"one": plate(4, 6, 2.0), "base": plate(0, 3, 2.0)},
                 [hole("p", "one", 6, 4, 2.0, "tight"), hole("q", "base", 3, 0, 2.0, "tight", **dim)], pin=pin,
                 before=[{"id": "2", "action": "place", "part": "one"}], installed=["base"],
                 after=[{"id": "10", "action": "hold", "part": "one", "for_holes": ["p"]}])
    if wrong == "file":
        (root / "pin.step").write_text((root / "one.step").read_text())
    assert held_by(root)["one"] == "wobbly"


def pocketed(tmp_path, d=2.0, peg=None, chain=1, lay=False, gap=0.03):
    """A link in the pocket of a frame that pegs hold: straight to the base, or through a second part."""
    peg = peg if peg is not None else cyl(1.0, -1, 6.5, 6)
    frame = box(-9, 9, -3, 3, 4, 6) - box(-2 - gap, 2 + gap, -2 - gap, 2 + gap, 3, 7) - cyl(d / 2, 3, 7, 6)
    parts = {**GOOD, "low": plate(0, 3) - cyl(d / 2, -1, 4, 6), "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7),
             "frame": frame, "peg": peg}

    def at(h, x):
        return {**h, "from": [x, 0, h["from"][2]], "to": [x, 0, h["to"][2]]}
    holes = [*HOLES, hole("m", "link", 6, 4), at(hole("f", "frame", 6, 4, d, "tight"), 6), at(hole("g", "low", 3, 0, d, "tight"), 6)]
    before = [{"id": "1a", "action": "place", "part": "frame"},
              {"id": "1b", "action": "insert", "part": "peg", "axis": {"point": [6, 0, 6], "dir": [0, 0, -1]}, "through": ["f", "g"]}]
    if chain == 2:       # base - peg - arm - peg2 - frame
        parts["low"] = plate(0, 3) - cyl(d / 2, -1, 4, 20)
        parts["low"] = parts["low"] + (box(9, 24, -3, 3, 0, 3) - cyl(d / 2, -1, 4, 20))
        parts["arm"] = box(3, 24, -3, 3, 6.2, 9) - cyl(d / 2, 6, 10, 20) - cyl(d / 2, 6, 10, 6)
        parts["top"] = plate(12, 15)
        parts["peg"], parts["peg2"] = cyl(1.0, -1, 9, 20), cyl(1.0, 4, 9, 6)
        holes = [hole("a", "top", 15, 12), *holes[1:4], at(hole("g", "low", 3, 0, d, "tight"), 20),
                 at(hole("h", "arm", 9, 6.2, d, "tight"), 20), at(hole("k", "arm", 9, 6.2, d, "tight"), 6)]
        before = [{"id": "0a", "action": "place", "part": "arm"},
                  {"id": "0b", "action": "insert", "part": "peg", "axis": {"point": [20, 0, 9], "dir": [0, 0, -1]}, "through": ["h", "g"]},
                  {"id": "1a", "action": "place", "part": "frame"},
                  {"id": "1b", "action": "insert", "part": "peg2", "axis": {"point": [6, 0, 9], "dir": [0, 0, -1]}, "through": ["k", "f"]}]
    root = build(tmp_path, parts, holes, before=[*before, {"id": "2", "action": "place", "part": "link"}, HOLD],
                 through=["a", "m", "b"], insert={"aligned_by": "3"})
    return check(root, "3")["locating"]


def test_play_of_the_stop_itself_counts(tmp_path):
    assert pocketed(tmp_path / "exact").status == PASS
    assert pocketed(tmp_path / "room", 2.05).details["holes"][0]["stop_play_mm"] == 0.05
    assert pocketed(tmp_path / "used up", 2.05, gap=0.06).status != PASS


def test_play_adds_up_along_a_chain_of_pins(tmp_path):
    assert pocketed(tmp_path / "exact", chain=2).status == PASS
    assert pocketed(tmp_path / "play", 2.05, chain=2).status == UNCHECKED


@pytest.mark.parametrize("name", ["cone in the frame", "short", "two pieces"])
def test_peg_whose_shank_is_not_in_both_bores_is_no_grip(tmp_path, name):
    peg = {"cone in the frame": cyl(1.0, -1, 4.05, 6) + bd.Pos(6, 0, 5.05) * bd.Cone(1.0, 0.3, 2),
           "short": cyl(1.0, -1, 4.02, 6),
           "two pieces": bd.Compound([cyl(1.0, -1, 3.4, 6), cyl(1.0, 3.6, 6.5, 6)])}[name]
    assert pocketed(tmp_path, peg=peg).status != PASS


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


@pytest.mark.parametrize("rear", ["square", "taper"])
def test_shank_that_is_not_round_behind_the_front(tmp_path, rear):
    back = {"square": box(-0.6, 0.6, -0.6, 0.6, 4, 11), "taper": bd.Pos(0, 0, 7.5) * bd.Cone(1.0, 0.4, 7)}[rear]
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, -1, 4) + back))
    assert r["pin"].status == r["path"].status == UNCHECKED and "a（a）" in r["pin"].summary


def test_point_and_rounded_end_are_still_a_round_pin(tmp_path):
    point = bd.Pos(0, 0, 0.75) * bd.Cone(0.1, 1.0, 1.5) + cyl(1.0, 1.5, 9.5) + bd.Pos(0, 0, 9.5) * bd.Sphere(1.0)
    r = check(build(tmp_path, GOOD, HOLES, pin=point))
    assert r["pin"].status == r["path"].status == PASS
