"""Situations that must never come out as "pass": each one did in an early version of the engine."""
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
    import json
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
