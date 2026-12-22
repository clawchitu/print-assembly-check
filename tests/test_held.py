"""Whether every part stays: what holds nothing, or is not looked at, must never come out as "pass"."""
import hashlib
import json

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate

from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import run_checks
from pac.package import load


def put(root, parts, *, path=(0, 0, -1), change=None, model=None):
    """The first part is what all stands on, the others are put in one after the other: {part: its item}."""
    root.mkdir(parents=True)
    first, *others = parts
    data = {"schema": "pac.assembly/2", "name": "held", "units": "mm", "parts": {}, "plan": [{"id": "1", "name": "装"}],
            "steps": [{"id": "1a", "action": "state", "installed": [first]},
                      *({"id": f"1{'bcdefg'[k]}", "action": "place", "part": n, "path": {"dir": list(path), "approach_mm": 30}} for k, n in enumerate(others))]}
    for n, shape in parts.items():
        bd.export_step(shape, str(root / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest()} | (model or {}).get(n, {})
    if change:
        change(data)
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    items = {i.id: i for i in run_checks(load(root))}
    return {s["part"]: items[f"{s['id']}.held"] for s in data["steps"] if s["action"] == "place"}


SCREW = cyl(1.0, -1, 10) + cyl(1.9, 10, 11.5)
LOW, TOP = plate(0, 7, 1.7), plate(7, 10)
BITE = hole("b", "low", 7, 0, 1.7, "self_tap")


def screwed(root, *, screw=SCREW, low=LOW, top=TOP, holes=None, change=None):
    """A cover put on a base, and a screw through it: the cover's item."""
    build(root, {"low": low, "top": top}, holes or [hole("a", "top", 10, 7), BITE], pin=screw, installed=["low"],
          before=[{"id": "2", "action": "place", "part": "top"}])
    data = json.loads((root / "assembly.json").read_text())
    if change:
        change(data)
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    return {i.id: i for i in run_checks(load(root))}


# --- what is kept by nothing -----------------------------------------------------------------------
SEAT = {d: box(-8, 8, -8, 8, 0, 4) - cyl(d / 2, 2, 5) for d in (6.0, 6.4)}


@pytest.mark.parametrize("d", SEAT)
def test_a_magnet_in_an_open_pocket_can_be_taken_out(tmp_path, d):
    it = put(tmp_path / "p", {"base": SEAT[d], "magnet": cyl(3, 2, 4)})["magnet"]
    assert it.status == UNCHECKED and "拿得出来" in it.summary
    assert it.details["pulled"]["way_out"] == [{"dir": [0, 0, 1], "mm": None}]


def test_a_cap_whose_thread_was_not_drawn_can_be_taken_off(tmp_path):
    it = put(tmp_path / "p", {"neck": cyl(8, 0, 20) - cyl(6, 1, 21), "cap": cyl(11, 10, 22) - cyl(8.2, 9, 20)})["cap"]
    assert it.status == UNCHECKED and "拿得出来" in it.summary


def test_a_part_in_the_air_fails(tmp_path):
    it = put(tmp_path / "p", {"base": box(-10, 10, -10, 10, -2, 0), "piece": box(-3, 3, -3, 3, 5, 9)})["piece"]
    assert it.status == FAIL and it.failure == "adrift" and it.details["gap_mm"] == 5.0


def test_a_part_in_the_air_all_boxed_in_fails_too(tmp_path):
    shell = box(-20, 20, -20, 20, 0, 40) - box(-15, 15, -15, 15, 5, 35)
    it = put(tmp_path / "p", {"shell": shell, "piece": box(-5, 5, -5, 5, 15, 25)})["piece"]
    assert it.status == FAIL and it.failure == "adrift"


def test_two_loose_parts_do_not_keep_each_other(tmp_path):
    """Each blocks the other's only way; pulled together they come off."""
    hook = box(-4, 4, -2, 2, 0, 10) + box(-8, 8, -2, 2, 6, 8)
    ring = box(-9, 9, -9, 9, 0, 6) - box(-4.1, 4.1, -2.1, 2.1, -1, 7)
    r = put(tmp_path / "p", {"base": box(-20, 20, -20, 20, -5, 0), "hook": hook, "ring": ring})
    assert {i.status for i in r.values()} == {UNCHECKED}


def test_a_part_that_comes_out_round_a_corner_is_not_kept(tmp_path):
    """No straight way leads out of it: up a little, then aside."""
    base = box(-10, 30, -10, 10, 0, 20) - box(-5, 5, -5, 5, 2, 12) - box(-5, 31, -5, 5, 8, 18.2)
    it = put(tmp_path / "p", {"base": base, "piece": box(-4.9, 4.9, -4.9, 4.9, 2, 12)}, path=(0, 0, -1))["piece"]
    assert it.status == UNCHECKED and "，再往" in it.summary and len(it.details["pulled"]["way_out"]) == 2


def test_what_was_only_seen_roughly_cannot_block_the_way(tmp_path):
    it = put(tmp_path / "p", BLOCKED, path=(0, 1, 0), model={"rail": {"model": "schematic", "kind": "bought"}})["tail"]
    assert it.status == UNCHECKED


# --- what is kept ----------------------------------------------------------------------------------
TAIL = bd.extrude(bd.Plane.XZ * bd.Polygon((-3, 0), (3, 0), (5, 4), (-5, 4), align=None), -20)
BLOCKED = {"rail": box(-10, 10, -2, 22, -2, 6) - TAIL, "tail": TAIL}
RAIL = {"rail": box(-10, 10, -2, 20, -2, 4) - TAIL, "tail": TAIL}


def test_a_dovetail_slides_out_the_way_it_came(tmp_path):
    it = put(tmp_path / "p", RAIL, path=(0, -1, 0))["tail"]
    assert it.status == UNCHECKED and it.details["pulled"]["way_out"] == [{"dir": [0, 1, 0], "mm": None}]


def test_shut_in_on_all_sides_is_blocked_and_says_what_was_tried(tmp_path):
    it = put(tmp_path / "p", BLOCKED, path=(0, -1, 0))["tail"]
    assert it.status == PASS and "都被挡住" in it.summary and "证明" not in it.summary and "转" in it.title
    assert it.details["pulled"]["stopped_by"] == ["rail"] and it.details["pulled"]["ways"] >= 26


def test_a_screw_keeps_what_its_head_sits_on(tmp_path):
    it = screwed(tmp_path / "p")["2.held"]
    assert it.status == PASS and "头把它压在" in it.summary and it.evidence.measurements


# --- the same with what keeps it taken away --------------------------------------------------------
def test_without_the_screw_the_cover_is_not_kept(tmp_path):
    def gone(data):
        data["steps"] = [s for s in data["steps"] if s["action"] != "insert"]
        data["holes"] = []
        del data["parts"]["pin"], data["standard_parts"], data["tools"]
    it = screwed(tmp_path / "p", change=gone)["2.held"]
    assert it.status == UNCHECKED and "拿得出来" in it.summary


def test_a_kept_part_moved_into_the_air_fails(tmp_path):
    it = put(tmp_path / "p", {"rail": BLOCKED["rail"], "tail": bd.Pos(0, 0, 30) * TAIL}, path=(0, -1, 0))["tail"]
    assert it.status == FAIL and it.failure == "adrift"


def test_a_head_that_falls_through_keeps_nothing(tmp_path):
    r = screwed(tmp_path / "p", top=plate(7, 10, 4.2), holes=[hole("a", "top", 10, 7, 4.2, "loose"), BITE])
    assert r["2.held"].status == UNCHECKED


def test_a_head_that_only_just_catches_keeps_nothing(tmp_path):
    r = screwed(tmp_path / "p", top=plate(7, 10, 3.6), holes=[hole("a", "top", 10, 7, 3.6, "loose"), BITE])
    assert r["2.held"].status == UNCHECKED


def test_a_cover_with_play_under_the_head_is_not_called_pressed(tmp_path):
    """It cannot come out from under the head, but it is loose, and that is said."""
    it = screwed(tmp_path / "p", low=plate(0, 5, 1.7), holes=[hole("a", "top", 10, 7), hole("b", "low", 5, 0, 1.7, "self_tap")])["2.held"]
    assert it.status == PASS and "压在" not in it.summary and "都被挡住" in it.summary and "能挪 2 mm" in it.summary


def test_a_screw_that_was_not_shown_to_bite_keeps_nothing(tmp_path):
    r = screwed(tmp_path / "p", low=plate(0, 7, 2.2), holes=[hole("a", "top", 10, 7), hole("b", "low", 7, 0, 2.2, "self_tap")])
    assert r["2.held"].status != PASS


@pytest.mark.parametrize("d, kept", [(1.9, True), (2.0, False)])
def test_a_pin_keeps_only_when_it_is_tight_at_its_loosest(tmp_path, d, kept):
    pin = cyl(1.0, 0, 10)
    r = screwed(tmp_path / "p", screw=pin, low=plate(0, 7, d), top=plate(7, 10, d),
                holes=[hole("a", "top", 10, 7, d, "tight"), hole("b", "low", 7, 0, d, "tight")])
    assert (r["2.held"].status == PASS) is kept


def test_one_step_alone_does_not_count_screws_that_were_not_looked_at(tmp_path):
    root = tmp_path / "p"
    screwed(root)
    it = {i.id: i for i in run_checks(load(root), "2")}["2.held"]
    assert it.status == UNCHECKED and "这次没查" in it.summary


@pytest.mark.parametrize("words", ["卡扣", "胶", "snap"])
def test_words_do_not_keep_a_part(tmp_path, words):
    it = put(tmp_path / "p", {"base": SEAT[6.4], "magnet": cyl(3, 2, 4)}, change=lambda d: d["steps"][1].update(secured_by=words))["magnet"]
    assert it.status == UNCHECKED and words in it.summary
