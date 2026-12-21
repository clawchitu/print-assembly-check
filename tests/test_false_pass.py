"""Situations that must never come out as "pass": each one did in an early version of the engine."""
import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import FAIL, PASS, UNCHECKED

GOOD = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def test_a_sound_assembly_passes(tmp_path):
    r = check(build(tmp_path, GOOD, HOLES))
    assert {k for k, i in r.items() if i.status != PASS} == {"sight", "print_fit"}
    assert r["press"].details["tight_layers"] == []


# --- path ------------------------------------------------------------------------------------------
def test_oversized_pin_in_a_tight_hole_is_not_a_press_fit(tmp_path):
    r = check(build(tmp_path, {"top": plate(7, 10, 1.0)}, [hole("a", "top", 10, 7, 1.0, "tight")]))
    assert r["path"].status == r["fits"].status == r["press"].status == FAIL


def test_screw_head_is_checked_on_the_way_and_at_the_end(tmp_path):
    screw = cyl(1.0, -1, 11) + cyl(1.9, 10, 11)
    ring = {**GOOD, "ring": plate(14, 15, 2.6)}
    r = check(build(tmp_path / "ring", ring, [hole("r", "ring", 15, 14, 2.6, "loose"), *HOLES], pin=screw))
    assert r["path"].status == FAIL and r["path"].details["final_position_clear"]
    buried = {"top": plate(7, 10.5), "low": GOOD["low"]}
    r = check(build(tmp_path / "buried", buried, [hole("a", "top", 10.5, 7), HOLES[1]], pin=screw))
    assert r["path"].status == FAIL and not r["path"].details["final_position_clear"]


def test_self_tapping_screw_may_bite_but_a_pin_may_not(tmp_path):
    parts = {"top": plate(7, 10), "low": plate(0, 3, 1.6)}
    r = check(build(tmp_path / "tap", parts, [HOLES[0], hole("b", "low", 3, 0, 1.6, "self_tap")]))
    assert r["path"].status == r["fits"].status == r["press"].status == PASS
    r = check(build(tmp_path / "pin", parts, [HOLES[0], hole("b", "low", 3, 0, 1.6, "tight")]))
    assert r["path"].status == r["fits"].status == FAIL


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
    assert r["holes"].status == r["fits"].status == PASS


# --- description leaves something out --------------------------------------------------------------------
def test_hole_missing_from_the_description(tmp_path):
    r = check(build(tmp_path, {**GOOD, "mid": plate(4, 6, 2.0)}, HOLES))
    assert r["holes"].status == r["press"].status == r["entry"].status == UNCHECKED
    assert "mid" in r["holes"].summary


def test_pin_that_does_not_reach_a_hole(tmp_path):
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, 6, 11)))
    assert r["fits"].status == FAIL and "没插进 b" in r["fits"].summary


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


def test_loose_part_without_a_hold_step_is_not_treated_as_fixed(tmp_path):
    assert check(link(tmp_path))["entry"].status == UNCHECKED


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


# --- estimated and uncertain sizes ---------------------------------------------------------------------------
def test_estimate_without_a_range_is_not_used(tmp_path):
    r = check(build(tmp_path / "pin", GOOD, HOLES, diameter={"value": 2.0, "source": "estimated"}))
    assert r["fits"].status == r["press"].status == r["entry"].status == UNCHECKED
    r = check(build(tmp_path / "hole", GOOD, [HOLES[0], hole("b", "low", 3, 0, source="estimated")]))
    assert r["fits"].status == UNCHECKED


def test_range_that_spans_two_fits_is_unchecked(tmp_path):
    parts = {"top": plate(7, 10, 2.0), "low": plate(0, 3, 2.0)}
    holes = [hole("a", "top", 10, 7, 2.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]
    r = check(build(tmp_path / "pin", parts, holes, diameter={"value": 2.0, "source": "measured", "range": [1.8, 2.0]}))
    assert r["fits"].status == r["press"].status == UNCHECKED
    r = check(build(tmp_path / "hole", GOOD, [HOLES[0], hole("b", "low", 3, 0, range=[1.95, 2.2])]))
    assert r["fits"].status == UNCHECKED


def test_worst_end_of_the_range_decides_the_entry(tmp_path):
    off = {"top": plate(7, 10), "low": plate(0, 3, 2.2, x=0.08)}
    holes = [HOLES[0], {**HOLES[1], "from": [0.08, 0, 3], "to": [0.08, 0, 0]}]
    assert check(build(tmp_path / "a", off, holes))["entry"].status == PASS
    wide = check(build(tmp_path / "b", off, holes, diameter={"value": 2.0, "source": "measured", "range": [2.0, 2.1]}))
    assert wide["entry"].status == FAIL
