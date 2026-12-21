"""Fits, press and entry: uncertain or missing sizes must not come out as "pass"."""
import json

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
    assert check(build(tmp_path / "a", off, holes))["entry"].status == PASS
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
    for x, want in ((0.0, PASS), (0.049, UNCHECKED)):
        root = linked(tmp_path / str(x), x)
        assert check(root, "3")["locating"].status == check(root)["entry"].status == want


@pytest.mark.parametrize("collar", [2.17, 2.2])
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
    assert check(root, "4")["entry"].status == PASS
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
             "arm": box(-3, 9, -3, 3, 4, 6) - cyl(1.03, 3, 7) - cyl(d / 2, 3, 7, 6)}

    def at6(h):
        return {**h, "from": [6, 0, h["from"][2]], "to": [6, 0, h["to"][2]]}
    holes = [*HOLES, hole("m", "arm", 6, 4, 2.06), at6(hole("f", "arm", 6, 4, d, "tight")), at6(hole("g", "low", 3, 0, d, "tight"))]
    before = [{"id": "1a", "action": "place", "part": "arm", **secured},
              {"id": "1b", "action": "insert", "part": "peg", "axis": {"point": [6, 0, 6], "dir": [0, 0, -1]}, "through": ["f", "g"]}]
    assert check(build(tmp_path, parts, holes, before=before, through=["a", "m", "b"]))["entry"].status == want
