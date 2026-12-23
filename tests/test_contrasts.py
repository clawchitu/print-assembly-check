"""The five contrast questions of week 1 plus the "fits at the end, blocked on the way" case.

Each variant changes one thing; the assertions check both that the expected finding
appears and that the findings the change should not touch stay as they were.
"""
import pytest
from test_gears import X, involute, pair, put

from pac.core import FAIL, LOW, PASS, UNCHECKED

STEP14 = ["14a.final_clear", "14a.path", "14a.held", "14b.locating", "14c.pin", "14c.holes", "14c.path", "14c.fits", "14c.press", "14c.entry",
          "14c.removal", "14c.sight", "14c.print_fit"]


def status(r):
    return {k: v.status for k, v in r.items()}


def test_original_reports_double_tight_and_blocked_removal(results):
    r = results("original")
    assert list(r) == STEP14
    assert r["14c.press"].status == FAIL
    assert r["14c.press"].details["tight_layers"] == ["palm.A_l.guard", "palm.A_l.deck"]
    assert any("压入力未查" in u for u in r["14c.press"].unknowns)
    rem = r["14c.removal"]
    assert rem.status == FAIL
    blockers = {b["part"] for t in rem.details["direct"] for b in t["blocked_by"]}
    assert blockers == {"servo_gr"}
    tool_gap = next(b for b in rem.details["direct"][0]["blocked_by"] if b["what"] == "工具进不去")
    assert abs(tool_gap["distance_from_pin_end_mm"] - 3.65) < 0.02     # not the 1.85 in README 6.12
    assert any(a["ok"] and a["removed_first"] == ["servo_gr"] for a in rem.details["after_removing"])
    # what the original gets right is reported as right
    assert r["14c.path"].status == PASS and r["14c.holes"].status == PASS and r["14a.final_clear"].status == PASS
    # line of sight and printed fit are explicitly not checked, never passed
    assert r["14c.sight"].status == UNCHECKED and r["14c.print_fit"].status == UNCHECKED


def test_guard_slip_removes_double_tight_only(results):
    base, r = status(results("original")), status(results("guard_slip"))
    assert base["14c.press"] == FAIL and r["14c.press"] == PASS
    layers = {L["hole"]: L["fit"] for L in results("guard_slip")["14c.fits"].details["layers"]}
    assert layers == {"palm.A_l.guard": "slip", "link_a_l.A": "slip", "palm.A_l.deck": "tight"}
    # with the pin loose in the guard there is nothing over the link that is one with the pin
    assert base["14a.held"] == PASS and r["14a.held"] == UNCHECKED
    other = {"14c.press", "14a.held"}
    assert {k: v for k, v in r.items() if k not in other} == {k: v for k, v in base.items() if k not in other}


def test_locating_boss_lowers_find_hole_risk_and_keeps_double_tight(results):
    base, r = results("original"), results("locating_boss")
    assert base["14b.locating"].status == FAIL and r["14b.locating"].status == PASS
    assert base["14c.entry"].status == FAIL and r["14c.entry"].status == PASS
    assert r["14b.locating"].details["play"]["max_free_mm"] <= 0.06
    assert base["14b.locating"].details["play"]["max_free_mm"] >= 2.0
    assert r["14c.press"].status == FAIL and len(r["14c.press"].details["tight_layers"]) == 2
    assert r["14c.removal"].status == FAIL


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
    affected = {"14a.held", "14b.locating", "14c.pin", "14c.fits", "14c.press", "14c.entry", "14c.print_fit"}
    for k in affected - {"14c.print_fit"}:
        assert r[k] == UNCHECKED, k
    for k in set(STEP14) - affected:
        assert r[k] == base[k], k


def test_wrong_pin_version_marks_only_geometry_of_the_pin_unchecked(results):
    base, r = status(results("original")), status(results("wrong_pin_version"))
    # fits and press count only what the pin really engages, so they need its model too
    affected = {"14c.pin", "14c.path", "14c.fits", "14c.press", "14c.removal", "14a.held"}
    for k in affected:
        assert r[k] == UNCHECKED, k
        assert "sha256" in results("wrong_pin_version")[k].summary or k == "14a.held"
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


# two wheels of 20 teeth, module 1. The bore of one is 0.1 wider than its pin: the axes may be 0.05 further apart than drawn
@pytest.mark.parametrize("depth, status", [(1.95, PASS), (1.70, PASS), (1.69, FAIL), (1.60, FAIL)])
def test_gears_that_reach_deep_enough_with_the_play_taken_up(tmp_path, depth, status):
    """1.95 is what is left of a standard pair at its standard distance with ordinary play."""
    apart = 22 - 0.05 - depth

    def change(d):
        for n, x, bore, first in (("one", X, 2.5, 0), ("two", X + apart, 1.05, 189)):
            put(tmp_path, d, n, involute(x, bore, first, 0.1, teeth=20, tip=11.0, root=8.75))
        for k in "ab":
            d["gears"][0][k]["teeth"] = 20
    i = pair(tmp_path, apart=apart, change=change)["gear.g.mesh"]
    assert i.status == status and i.details["worst_depth_mm"] == pytest.approx(depth, abs=0.002) and i.details["needed_mm"] == 1.7
    assert "1.7 是估的，没有实物数据" in i.summary
    if status == FAIL:
        assert i.category == LOW and i.margin["short_by"] == pytest.approx(1.7 - depth, abs=0.002)
