"""Pushing the pin back out."""
from synth import box, build, check, cyl, hole, plate

from pac.core import FAIL, PASS

GOOD = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def test_open_on_both_sides(tmp_path):
    assert check(build(tmp_path, GOOD, HOLES))["removal"].status == PASS


def test_far_away_part_does_not_make_the_tool_too_short(tmp_path):
    tower = box(100, 105, 0, 5, -80, 80)
    assert check(build(tmp_path, {**GOOD, "tower": tower}, HOLES, tool_reach=30.0))["removal"].status == PASS


def test_blocking_parts_are_taken_off_layer_by_layer(tmp_path):
    lids = {"under1": box(-3, 3, -3, 3, -4, -3), "under2": box(-3, 3, -3, 3, -7, -6), "over": box(-3, 3, -3, 3, 40, 41)}
    r = check(build(tmp_path, {**GOOD, **lids}, HOLES))["removal"]
    assert r.status == FAIL
    assert any(a["ok"] for a in r.details["after_removing"])


def test_the_part_that_holds_the_pin_is_never_suggested_for_removal(tmp_path):
    cup = {"cup": box(-10, 10, -10, 10, -5, 10) - cyl(1.1, -1, 11)}
    r = check(build(tmp_path, cup, [hole("a", "cup", 10, -1)], pin=cyl(1.0, -1, 10)))["removal"]
    assert r.status == FAIL and "先拆" not in r.summary


def test_parts_added_later_are_named(tmp_path):
    lid = {"lid": box(-5, 5, -5, 5, 12, 13)}
    r = check(build(tmp_path, {**GOOD, **lid}, HOLES, after=[{"id": "10", "action": "place", "part": "lid"}]))["removal"]
    assert r.status == PASS and "lid" in r.summary and r.details["installed_later"] == ["lid"]
