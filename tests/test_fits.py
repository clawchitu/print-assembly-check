"""Fits, press and entry: uncertain or missing sizes must not come out as "pass"."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac import geom
from pac.core import FAIL, PASS, UNCHECKED

GOOD = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def test_a_sound_assembly_passes(tmp_path):
    r = check(build(tmp_path, GOOD, HOLES))
    assert {k for k, i in r.items() if i.status != PASS} == {"sight", "print_fit", "held"}         # nothing keeps this pin in
    assert r["press"].details["tight_layers"] == []


@pytest.mark.usefixtures("alone")
def test_self_tapping_screw_may_bite_but_a_pin_may_not(tmp_path):
    parts = {"top": plate(7, 10), "low": plate(0, 3, 1.6)}
    r = check(build(tmp_path / "tap", parts, [HOLES[0], hole("b", "low", 3, 0, 1.6, "self_tap")]))
    assert r["path"].status == r["fits"].status == r["press"].status == PASS
    r = check(build(tmp_path / "pin", parts, [HOLES[0], hole("b", "low", 3, 0, 1.6, "tight")]))
    assert r["path"].status == r["fits"].status == FAIL


def test_pin_that_does_not_reach_a_hole(tmp_path):
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, 6, 11)))
    assert r["fits"].status == FAIL and "没插进 b" in r["fits"].summary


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
    assert check(build(tmp_path / "a", off, holes))["entry"].status == UNCHECKED
    wide = check(build(tmp_path / "b", off, holes, diameter={"value": 2.0, "source": "measured", "range": [2.0, 2.1]}))
    assert wide["entry"].status == FAIL


def test_interference_beyond_the_allowance_is_a_clash(tmp_path):
    r = check(build(tmp_path, {"top": plate(7, 10, 1.0)}, [hole("a", "top", 10, 7, 1.0, "tight")]))
    assert r["fits"].status == r["press"].status == FAIL


def test_hole_missing_from_the_description_leaves_press_and_entry_open(tmp_path):
    r = check(build(tmp_path, {**GOOD, "mid": plate(4, 6, 2.0)}, HOLES))
    assert r["press"].status == r["entry"].status == UNCHECKED


def test_loose_part_without_a_hold_step_is_not_treated_as_fixed(tmp_path):
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7)}
    root = build(tmp_path, parts, [HOLES[0], hole("m", "link", 6, 4), HOLES[1]],
                 before=[{"id": "2", "action": "place", "part": "link"}])
    assert check(root)["entry"].status == UNCHECKED


def test_holding_the_fixed_part_does_not_align_the_loose_one(tmp_path):
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7)}
    root = build(tmp_path, parts, [HOLES[0], hole("m", "link", 6, 4), HOLES[1]], insert={"aligned_by": "3"},
                 before=[{"id": "2", "action": "place", "part": "link"},
                         {"id": "3", "action": "hold", "part": "top", "for_holes": ["a"]}])
    assert check(root)["entry"].status == UNCHECKED


def test_wide_pin_and_narrow_hole_at_the_ends_of_their_ranges(tmp_path):
    parts = {"top": plate(7, 10, 2.1), "low": plate(0, 3, 2.1)}
    holes = [hole("a", "top", 10, 7, 2.1), hole("b", "low", 3, 0, 2.1)]
    r = check(build(tmp_path, parts, holes, diameter={"value": 2.0, "source": "measured", "range": [2.0, 2.18]}))
    assert r["fits"].status == UNCHECKED and r["press"].status != PASS


def test_ring_on_the_way_is_passed_but_counts_when_tight(tmp_path):
    def ring(where, d, fit):
        return check(build(tmp_path / where, {**GOOD, "ring": plate(14, 15, d), "low": plate(0, 3, 2.0)},
                           [hole("r", "ring", 15, 14, d, fit), HOLES[0], hole("b", "low", 3, 0, 2.0, "tight")]))
    r = ring("slip", 2.2, "slip")
    assert r["fits"].status == r["press"].status == PASS and "路过" in r["fits"].summary
    assert ring("tight", 2.0, "tight")["press"].status == FAIL


def linked(tmp_path, x):
    """A loose link in a close pocket, its hole `x` off the pin axis."""
    walls = box(-3, 3, -3, 3, 4, 6) - box(-2.04, 2.04, -2.04, 2.04, 3, 7)
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7, x), "walls": walls}
    return build(tmp_path, parts, [HOLES[0], hole("m", "link", 6, 4), HOLES[1]], insert={"aligned_by": "3"},
                 before=[{"id": "2", "action": "place", "part": "link"},
                         {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}])


def test_entry_agrees_with_the_hold_step(tmp_path):
    """It is never better; what the pin can sway comes on top of it."""
    for x, want in ((0.0, PASS), (0.049, UNCHECKED)):
        root = linked(tmp_path / str(x), x)
        assert check(root, "3")["locating"].status == want and check(root)["entry"].status == UNCHECKED


@pytest.mark.parametrize("collar", [2.17, 2.2])
@pytest.mark.usefixtures("alone")
def test_thicker_part_of_the_pin_sets_the_fit_of_its_hole(tmp_path, collar):
    parts = {"top": plate(7, 10), "low": plate(0, 3, 2.0)}
    pin = cyl(1.0, -1, 7) + cyl(collar / 2, 7, 11)
    r = check(build(tmp_path, parts, [HOLES[0], hole("b", "low", 3, 0, 2.0, "tight")], pin=pin))
    assert r["fits"].status == FAIL and r["press"].status == FAIL and "2 处" in r["press"].summary


def test_entry_uses_the_worst_hole_of_the_range(tmp_path):
    parts = {"top": plate(7, 10), "low": plate(0, 3, x=0.045)}
    r = check(build(tmp_path, parts, [HOLES[0], hole("b", "low", 3, 0, range=[2.06, 2.2])]))
    assert r["entry"].status == FAIL


@pytest.mark.parametrize("d, lo, fit", [(1.95, 1.85, "tight"), (1.4, 1.28, "self_tap")])
def test_hole_that_may_turn_out_too_small_is_not_a_good_press(tmp_path, d, lo, fit):
    parts = {"top": plate(7, 10), "low": plate(0, 3, d)}
    r = check(build(tmp_path, parts, [HOLES[0], hole("b", "low", 3, 0, d, fit, range=[lo, d])]))
    assert r["press"].status == UNCHECKED and r["fits"].status == UNCHECKED


@pytest.mark.parametrize("bore", [3.2, 6.0, None])
def test_loose_part_near_the_path_leaves_entry_open(tmp_path, bore):
    link = box(1.5, 5, -2, 2, 4, 6) if bore is None else plate(4, 6, bore, 5)
    root = build(tmp_path, {**GOOD, "link": link}, HOLES, before=[{"id": "2", "action": "place", "part": "link"}])
    assert check(root)["entry"].status == (PASS if bore == 6.0 else UNCHECKED)


def test_two_pins_that_share_a_hold_are_judged_one_by_one(tmp_path):
    walls = box(-3, 3, -3, 3, 4, 6) - box(-2.15, 2.15, -2.15, 2.15, 3, 7)
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7), "walls": walls, "first": cyl(0.8, 20, 32)}
    holes = [HOLES[0], hole("m", "link", 6, 4), HOLES[1]]
    first = {"id": "4", "action": "insert", "part": "first", "axis": {"point": [0, 0, 10], "dir": [0, 0, -1]},
             "through": ["a", "m", "b"], "aligned_by": "3"}
    root = build(tmp_path, parts, holes, insert={"aligned_by": "3"},
                 before=[{"id": "2", "action": "place", "part": "link"},
                         {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}, first])
    data = json.loads((root / "assembly.json").read_text())
    data["standard_parts"]["first"]["diameter"]["value"] = 1.6
    (root / "assembly.json").write_text(json.dumps(data))
    assert check(root, "4")["entry"].status == UNCHECKED        # not off by itself, but with what the pin can sway
    assert check(root)["entry"].status == FAIL and check(root, "3")["locating"].status == FAIL


def test_entry_without_the_pin_model_cannot_rule_out_more_holes(tmp_path):
    root = build(tmp_path, {**GOOD, "mid": plate(4, 6, 2.0)}, HOLES)
    (root / "pin.step").write_text((root / "low.step").read_text())
    assert check(root)["entry"].status == UNCHECKED


@pytest.mark.parametrize("pin, d, fit", [(4, 4.4, "slip"), (5, 5.4, "slip"), (3, 2.3, "self_tap"), (3, 2.9, "tight"), (4, 3.9, "tight")])
def test_sizes_right_at_a_limit(tmp_path, pin, d, fit):
    r = check(build(tmp_path, {"top": plate(7, 10, d)}, [hole("a", "top", 10, 7, d, fit)], pin=cyl(pin / 2, -1, 11),
                    diameter={"value": pin, "source": "drawing"}))
    assert r["fits"].status == r["press"].status == PASS


@pytest.mark.parametrize("d, fit, rng", [(2.0, "tight", [1.88, 2.08]), (2.2, "slip", [2.03, 2.45])])
def test_wide_range_around_the_wanted_fit_is_unchecked(tmp_path, d, fit, rng):
    r = check(build(tmp_path, {"top": plate(7, 10, d)}, [hole("a", "top", 10, 7, d, fit, range=rng)]))
    assert r["fits"].status == UNCHECKED


def test_two_tight_holes_the_pin_is_never_in_at_once(tmp_path):
    parts = {"ring": plate(30, 31, 2.0), "low": plate(0, 3, 2.0)}
    r = check(build(tmp_path, parts, [hole("r", "ring", 31, 30, 2.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]))
    assert r["press"].status == PASS and "不会同时" in r["press"].summary


def test_shortest_pin_may_miss_the_last_hole(tmp_path):
    r = check(build(tmp_path, GOOD, HOLES, pin=cyl(1.0, 2.85, 11), length={"value": 8.15, "source": "drawing", "range": [7.9, 8.15]}))
    assert r["fits"].status == UNCHECKED and "短" in r["fits"].summary


def test_press_is_open_when_the_pin_misses_a_tight_hole(tmp_path):
    parts = {"top": plate(7, 10, 2.0), "low": plate(0, 3, 2.0)}
    holes = [hole("a", "top", 10, 7, 2.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]
    assert check(build(tmp_path, parts, holes, pin=cyl(1.0, 5, 11)))["press"].status == UNCHECKED


def test_square_clip_around_the_pin_is_not_silent(tmp_path):
    clip = {"clip": box(-3, 3, -3, 3, 4, 6) - box(-1, 1, -1, 1, 3, 7)}
    r = check(build(tmp_path, {**GOOD, **clip}, HOLES))
    assert r["press"].status == UNCHECKED and "clip" in r["press"].summary


def test_flat_cone_is_no_guide(tmp_path):
    low = plate(0, 3) - bd.Pos(0, 0, 2.975) * bd.Cone(1.1, 3.1, 0.05)
    r = check(build(tmp_path, {"top": plate(7, 10), "low": low}, HOLES))["entry"]
    assert r.details["layers"][1]["guide_chamfer_mm"] == 0


@pytest.mark.parametrize("secured, want", [({}, UNCHECKED), ({"secured_by": "胶水"}, PASS)])
def test_pinned_part_is_not_a_fixed_part_for_the_entry(tmp_path, secured, want):
    """The arm hangs on a tight peg of its own."""
    d = 2.0
    parts = {"top": plate(7, 10), "low": plate(0, 3) - cyl(d / 2, -1, 4, 6), "peg": cyl(1.0, -1, 6, 6),
             "arm": box(-3, 9, -3, 3, 4, 6) - cyl(1.1, 3, 7) - cyl(d / 2, 3, 7, 6)}

    def at6(h):
        return {**h, "from": [6, 0, h["from"][2]], "to": [6, 0, h["to"][2]]}
    holes = [*HOLES, hole("m", "arm", 6, 4), at6(hole("f", "arm", 6, 4, d, "tight")), at6(hole("g", "low", 3, 0, d, "tight"))]
    before = [{"id": "1a", "action": "place", "part": "arm", **secured},
              {"id": "1b", "action": "insert", "part": "peg", "axis": {"point": [6, 0, 6], "dir": [0, 0, -1]}, "through": ["f", "g"]}]
    assert check(build(tmp_path, parts, holes, before=before, through=["a", "m", "b"]))["entry"].status == want


# --- found by the second self-review of PR 5 ----------------------------------------------------------------
def test_barb_on_the_pin_is_not_measured_as_a_cylinder(tmp_path):
    parts = {"top": plate(7, 10), "low": plate(0, 3, 2.0)}
    barb = cyl(1.0, -1, 7) + bd.Pos(0, 0, 8) * bd.Cone(1.0, 1.085, 2) + bd.Pos(0, 0, 10) * bd.Cone(1.085, 1.0, 2)
    r = check(build(tmp_path, parts, [HOLES[0], hole("b", "low", 3, 0, 2.0, "tight")], pin=barb))
    assert r["fits"].status == r["press"].status == UNCHECKED


@pytest.mark.parametrize("where", ["above", "in the part", "between"])
def test_snug_opening_that_is_not_round_is_never_silent(tmp_path, where):
    window = box(-1, 1, -1, 1, -1, 20)
    parts = {"top": plate(7, 10), "low": plate(0, 3, 2.0)}
    if where == "in the part":
        parts["low"] = parts["low"] + (box(-3, 3, -3, 3, 3, 4) - window)
    else:
        z = 14 if where == "above" else 4
        parts["clip"] = box(-3, 3, -3, 3, z, z + 2) - window
    r = check(build(tmp_path, parts, [HOLES[0], hole("b", "low", 3, 0, 2.0, "tight")]))
    assert r["press"].status == r["entry"].status == UNCHECKED


@pytest.mark.parametrize("length", [{"value": 12.0, "source": "estimated"}, {"value": 12.0, "source": "drawing", "range": [12.0, 12.8]}])
def test_length_that_is_a_guess_or_may_be_too_long(tmp_path, length):
    parts = {**GOOD, "floor": box(-5, 5, -5, 5, -3, -1.5)}
    r = check(build(tmp_path, parts, HOLES, length=length))
    assert r["fits"].status == UNCHECKED and "长" in r["fits"].summary


def test_longest_pin_may_be_in_two_tight_holes_at_once(tmp_path):
    parts = {"ring": plate(15.1, 16, 2.0), "low": plate(0, 3, 2.0)}
    holes = [hole("r", "ring", 16, 15.1, 2.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]
    r = check(build(tmp_path, parts, holes, length={"value": 12.0, "source": "drawing", "range": [12.0, 12.4]}))
    assert r["press"].status == UNCHECKED


def test_the_last_hold_of_a_part_counts(tmp_path):
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.2, 3, 7),
             "walls": box(-3, 3, -3, 3, 4, 6) - box(-2.04, 2.04, -2.04, 2.04, 3, 7)}
    before = [{"id": "2", "action": "place", "part": "link"}, {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]},
              {"id": "4", "action": "place", "part": "walls", "secured_by": "胶水"}, {"id": "5", "action": "hold", "part": "link", "for_holes": ["m"]}]
    for ids in (["3", "5"], ["5", "3"]):
        root = build(tmp_path / ids[0], parts, [HOLES[0], hole("m", "link", 6, 4, 2.4), HOLES[1]], before=before, insert={"aligned_by": ids})
        assert check(root)["entry"].status == PASS


def test_only_the_hole_that_fails_is_named(tmp_path):
    parts = {**GOOD, "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.6, 5, 7) - cyl(1.1, 3, 5),
             "walls": box(-3, 3, -3, 3, 4, 6) - box(-2.3, 2.3, -2.3, 2.3, 3, 7)}
    holes = [HOLES[0], hole("wide", "link", 6, 5, 3.2, "loose"), hole("narrow", "link", 5, 4), HOLES[1]]
    before = [{"id": "2", "action": "place", "part": "link"}, {"id": "3", "action": "hold", "part": "link", "for_holes": ["narrow"]}]
    r = check(build(tmp_path, parts, holes, before=before, insert={"aligned_by": "3"}))["entry"]
    assert r.status == FAIL and "narrow" in r.summary and "wide" not in r.summary.split("；看不见")[0]


@pytest.mark.usefixtures("alone")
def test_pressed_length_is_that_of_the_thick_part_or_of_the_ring(tmp_path):
    parts = {"top": plate(7, 10), "low": plate(0, 3, 2.0)}
    collar = cyl(1.0, -1, 9.5) + cyl(1.085, 9.5, 11)
    r = check(build(tmp_path / "collar", parts, [HOLES[0], hole("b", "low", 3, 0, 2.0, "tight")], pin=collar))["press"]
    assert r.status == FAIL and "共 3.50 mm" in r.summary
    parts = {"ring": plate(12, 13.5, 2.0), "low": plate(0, 3, 2.0)}
    r = check(build(tmp_path / "ring", parts, [hole("r", "ring", 13.5, 12, 2.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]))["press"]
    assert r.status == FAIL and "r 1.50" in r.summary


def test_pin_that_ends_in_the_chamfer_is_not_in_the_hole(tmp_path):
    low = plate(0, 3) - bd.Pos(0, 0, 2.5) * bd.Cone(1.1, 2.1, 1.0)
    r = check(build(tmp_path, {"top": plate(7, 10), "low": low}, HOLES, pin=cyl(1.0, 2.2, 11)))
    assert r["fits"].status == FAIL and r["press"].status == UNCHECKED


def test_wide_hole_above_does_not_guide_the_pin_into_a_close_one(tmp_path):
    parts = {"top": plate(7, 10, 3.4), "low": plate(0, 3, 2.05)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, 3.4, "loose"), hole("b", "low", 3, 0, 2.05, "tight")]))
    assert r["entry"].status == UNCHECKED and "晃" in r["entry"].summary


# --- a pin that is not the same all the way: what counts is the part that is there at that moment ---
LOW_TIGHT = hole("b", "low", 3, 0, 2.05, "tight")


def test_shoulder_is_not_in_the_hole_yet_when_the_tip_arrives(tmp_path):
    parts = {"top": plate(7, 10, 3.4), "low": plate(0, 3, 2.05)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, 3.4), LOW_TIGHT], pin=cyl(1, -1, 7) + cyl(1.65, 7, 11)))
    assert r["entry"].status == UNCHECKED and r["entry"].details["layers"][1]["sway_mm"] == pytest.approx(0.7)


def test_ring_the_pin_has_left_does_not_guide(tmp_path):
    parts = {"ring": plate(30, 31, 2.05), "top": plate(7, 10, 3.4), "low": plate(0, 3, 2.05)}
    holes = [hole("r", "ring", 31, 30, 2.05, "tight"), hole("a", "top", 10, 7, 3.4, "loose"), LOW_TIGHT]
    assert check(build(tmp_path, parts, holes))["entry"].status == UNCHECKED


def test_pin_that_no_hole_holds_any_more_is_not_centred(tmp_path):
    parts = {"ring": plate(30, 31, 2.05), "low": plate(0, 3, 2.05)}
    r = check(build(tmp_path, parts, [hole("r", "ring", 31, 30, 2.05, "tight"), LOW_TIGHT]))
    assert r["entry"].status == UNCHECKED and r["entry"].details["layers"][1]["sway_mm"] is None


def test_loose_link_does_not_centre_the_pin(tmp_path):
    link = box(-2, 2, -2, 2, 4, 6) - cyl(1.025, 3, 7) - bd.Pos(0, 0, 5.75) * bd.Cone(1.025, 1.525, 0.5)
    parts = {"top": plate(7, 10, 2.9), "link": link, "low": plate(0, 3, 2.1),
             "walls": box(-3, 3, -3, 3, 4, 6) - box(-2.3, 2.3, -2.3, 2.3, 3, 7)}
    holes = [hole("a", "top", 10, 7, 2.9, "loose"), hole("m", "link", 6, 4, 2.05, "tight"), hole("b", "low", 3, 0, 2.1)]
    r = check(build(tmp_path, parts, holes, insert={"aligned_by": "3"},
                    before=[{"id": "2", "action": "place", "part": "link"},
                            {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}]))
    assert r["entry"].status == UNCHECKED


def test_collar_in_a_snug_square_opening(tmp_path):
    clip = box(-4, 4, -4, 4, 11, 13) - box(-1.5, 1.5, -1.5, 1.5, 10, 14)
    r = check(build(tmp_path, {"top": plate(7, 10), "low": plate(0, 3), "clip": clip}, HOLES,
                    pin=cyl(1, -1, 11) + cyl(1.5, 11, 13)))
    assert r["press"].status == r["entry"].status == UNCHECKED


def test_thickest_pin_in_a_square_opening(tmp_path):
    clip = box(-4, 4, -4, 4, 4, 6) - box(-1.03, 1.03, -1.03, 1.03, 3, 7)
    r = check(build(tmp_path, {"top": plate(7, 10), "low": plate(0, 3), "clip": clip}, HOLES,
                    diameter={"value": 2.0, "source": "measured", "range": [2.0, 2.05]}))
    assert r["press"].status == UNCHECKED


def test_part_with_two_bores_above_the_pin_does_not_break_the_checks(tmp_path):
    arms = box(-10, 10, -10, 10, 25, 27) + box(-10, 10, -10, 10, 30, 32) + box(8, 10, -10, 10, 25, 32) - cyl(1.1, 24, 33)
    r = check(build(tmp_path, {"top": plate(7, 10), "low": plate(0, 3), "arms": arms}, HOLES, insert={"approach_mm": 1}))
    assert not [k for k, i in r.items() if "几何运算出错" in i.summary]
    assert r["removal"].status == PASS


@pytest.mark.parametrize("collar,want", [(1, PASS), (5, FAIL)])
def test_collar_is_in_two_tight_holes_only_when_it_is_long_enough(tmp_path, collar, want):
    parts = {"ring": plate(14, 15), "top": plate(8, 10), "low": plate(0, 3, 2.3)}
    holes = [hole("r", "ring", 15, 14, 2.2, "tight"), hole("a", "top", 10, 8, 2.2, "tight"), hole("b", "low", 3, 0, 2.3)]
    pin = cyl(1, -1, 5) + cyl(1.1, 5, 5 + collar) + cyl(1, 5 + collar, 11)
    assert check(build(tmp_path, parts, holes, pin=pin))["press"].status == want


def test_thin_part_that_is_tight_too_counts_in_the_length(tmp_path):
    parts = {"top": plate(7, 10, 2.4), "low": plate(0, 3, 2.04)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, 2.4), hole("b", "low", 3, 0, 2.04, "tight")],
                    pin=cyl(1, -1, 2) + cyl(1.015, 2, 11)))
    assert r["press"].details["tight_length_mm"] == pytest.approx(3.0)


@pytest.mark.parametrize("x,want", [(0.8, UNCHECKED), (1.1, PASS)])
def test_edge_of_the_longest_pin_counts_too(tmp_path, x, want):
    parts = {"top": plate(7, 10), "low": plate(0, 3), "floor": box(x, 2.5, -0.2, 0.2, -1.8, -1.4)}
    r = check(build(tmp_path, parts, HOLES, length={"value": 12.0, "source": "drawing", "range": [12.0, 12.8]}))
    assert r["fits"].status == want


@pytest.mark.parametrize("x,want", [(1.04, UNCHECKED), (1.15, PASS)])
def test_edge_of_the_longest_and_thickest_pin_counts_too(tmp_path, x, want):
    parts = {"top": plate(7, 10, 2.4), "low": plate(0, 3, 2.4), "floor": box(x, 2.5, -0.1, 0.1, -1.8, -1.4)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, 2.4), hole("b", "low", 3, 0, 2.4)],
                    diameter={"value": 2.0, "source": "drawing", "range": [2.0, 2.2]},
                    length={"value": 12.0, "source": "drawing", "range": [12.0, 12.8]}))
    assert r["fits"].status == want


@pytest.mark.parametrize("d", [1.0, 1.5, 2.0])
def test_two_tight_holes_right_at_the_limit(tmp_path, d):
    h = round(d + 0.05, 3)
    parts = {"top": plate(7, 10, h), "low": plate(0, 3, h)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, h, "tight"), hole("b", "low", 3, 0, h, "tight")],
                    pin=cyl(d / 2, -1, 11), diameter={"value": d, "source": "drawing"}))
    assert r["press"].status == FAIL


def _cone(r0, r1, z0, z1):
    return bd.Pos(0, 0, (z0 + z1) / 2) * bd.Cone(r0, r1, z1 - z0)


@pytest.mark.parametrize("what", ["point", "funnel"])
def test_shoulder_that_comes_in_after_the_tip_has_arrived(tmp_path, what):
    """What counts is the lowest point of the pin and the real height of the mouth, not where the
    straight pin and the straight bore begin."""
    top, low = plate(7, 10, 3.4), plate(0, 3, 2.05)
    if what == "point":
        pin, off, up = _cone(0.8, 1, -1, 1) + cyl(1, 1, 7) + cyl(1.65, 7, 11), 0.5, 3.5
    else:
        pin, off, up = cyl(1, -1, 7.5) + cyl(1.65, 7.5, 11), 0.65, 3.9
        low -= _cone(1.025, 1.325, 1, 3)
    at = bd.Pos(off, 0, up) * pin           # the shoulder is still outside and the tip is already on the edge
    assert geom.common_volume(top, at)[0] == 0 and geom.common_volume(low, at)[0] > 0
    r = check(build(tmp_path, {"top": top, "low": low}, [hole("a", "top", 10, 7, 3.4), LOW_TIGHT], pin=pin))
    assert r["entry"].status == UNCHECKED
