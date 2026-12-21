"""The five contrast questions of week 1 plus the "fits at the end, blocked on the way" case.

Each variant changes one thing; the assertions check both that the expected finding
appears and that the findings the change should not touch stay as they were.
"""
from pac.core import FAIL, PASS, UNCHECKED

STEP14 = ["14a.final_clear", "14a.path", "14b.locating", "14c.pin", "14c.holes", "14c.path", "14c.fits", "14c.press", "14c.entry",
          "14c.removal", "14c.sight", "14c.print_fit"]


def status(r):
    return {k: v.status for k, v in r.items()}


def test_original_can_be_pressed_straight_in(results):
    r = results("original")
    assert list(r) == STEP14
    # what the original gets right is reported as right
    assert r["14c.path"].status == PASS and r["14c.holes"].status == PASS and r["14a.final_clear"].status == PASS
    # line of sight and printed fit are explicitly not checked, never passed
    assert r["14c.sight"].status == UNCHECKED and r["14c.print_fit"].status == UNCHECKED


def test_locating_boss_holds_the_link(results):
    base, r = results("original"), results("locating_boss")
    assert base["14b.locating"].status == FAIL and r["14b.locating"].status == PASS
    assert r["14b.locating"].details["play"]["max_free_mm"] <= 0.06
    assert base["14b.locating"].details["play"]["max_free_mm"] >= 2.0


def test_deck_offset_reports_where_straight_insertion_is_first_blocked(results):
    r = results("deck_offset")
    p = r["14c.path"]
    assert p.status == FAIL
    fc = p.details["first_contact"]
    assert fc["part"] == "palm" and "palm.A_l.deck" in fc["layer"]
    # pin tip reaches the deck top (z 16.35) with 16.35 - 13.20 = 3.15 mm still to go
    assert abs(fc["remaining_mm"] - 3.15) < 0.05
    assert abs(fc["tip_world"][2] - 16.35) < 0.05
    holes = {h["hole"]: h for h in r["14c.holes"].details["holes"]}
    assert holes["palm.A_l.deck"]["problems"] and abs(holes["palm.A_l.deck"]["offset_mm"] - 0.30) < 0.01
    assert not holes["palm.A_l.guard"]["problems"] and not holes["link_a_l.A"]["problems"]


def test_deck_offset_is_not_reported_by_the_original(results):
    assert "first_contact" not in results("original")["14c.path"].details


def test_missing_pin_diameter_marks_only_dependent_items_unchecked(results):
    base, r = status(results("original")), status(results("missing_pin_diameter"))
    affected = {"14b.locating", "14c.pin", "14c.fits", "14c.press", "14c.entry", "14c.print_fit"}
    for k in affected - {"14c.print_fit"}:
        assert r[k] == UNCHECKED, k
    for k in set(STEP14) - affected:
        assert r[k] == base[k], k


def test_wrong_pin_version_marks_only_geometry_of_the_pin_unchecked(results):
    base, r = status(results("original")), status(results("wrong_pin_version"))
    # fits and press count only what the pin really engages, so they need its model too
    affected = {"14c.pin", "14c.path", "14c.fits", "14c.press", "14c.removal"}
    for k in affected:
        assert r[k] == UNCHECKED, k
    for k in ("14c.pin", "14c.path"):
        assert "sha256" in results("wrong_pin_version")[k].summary
    for k in set(STEP14) - affected:
        assert r[k] == base[k], k


def test_blocker_on_the_way_fails_even_though_the_end_position_is_clear(results):
    r = results("blocker_on_path")
    p = r["14c.path"]
    assert p.status == FAIL
    assert p.details["final_position_clear"] is True
    assert p.details["first_contact"]["part"] == "clip"
    assert "途中" in p.details["first_contact"]["layer"]
    assert r["14a.final_clear"].status == PASS
