"""Fits, press and entry: uncertain or missing sizes must not come out as "pass"."""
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
