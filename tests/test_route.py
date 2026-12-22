"""Putting a part, or a sub-assembly, in place: overlap, the way in, the room beside it."""
import json
import math
from pathlib import Path

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate
from test_gears import wheel

from pac.compare import compare
from pac.core import CANNOT, FAIL, LOW, MISMATCH, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.onestep import _way_in
from pac.package import PackageError, load
from pac.report import read_report
from pac.route import Route

BASE = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
WAY = {"dir": [0, 0, -1], "approach_mm": 20}
AT = 40                                    # far off the pin, where the parts below are


def block(half=5.0, z0=0.0, z1=10.0, x=0.0):
    return box(AT + x - half, AT + x + half, -half, half, z0, z1)


def frame(gap, z0=2.0, z1=6.0, right=None):
    """A plate with a square opening around `block`, `gap` on every side."""
    return box(AT - 15, AT + 15, -15, 15, z0, z1) - box(AT - 5 - gap, AT + 5 + (gap if right is None else right), -5 - gap, 5 + gap, z0 - 1, z1 + 1)


def put(root, there, part, change=None, models=None, action="place", **step):
    build(root, {**BASE, **there, "me": part}, HOLES, installed=[*BASE, *there])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["steps"].append({"id": "20", "action": "place", "part": "me", "path": WAY} | step)
    for n, m in (models or {}).items():
        d["parts"][n].update(kind="bought", model=m)
    if action == "join":
        d["steps"][-1] = {"id": "20", "action": "join", "sub": "s", "path": WAY} | step
        d["steps"].insert(0, {"id": "0", "action": "state", "in": "s", "installed": ["me"]})
    if change:
        change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return {i.check: i for i in run_checks(load(root), "20")}


@pytest.mark.parametrize("gap, status", [(0.3, FAIL), (0.98, FAIL), (1.0, PASS), (3.0, PASS)])
@pytest.mark.parametrize("action", ["place", "join"])
def test_through_an_opening(tmp_path, gap, status, action):
    r = put(tmp_path, {"fr": frame(gap)}, block(), action=action)
    assert r["final_clear"].status == r["path"].status == PASS and r["passage"].status == status
    if status == FAIL:
        i = r["passage"]
        assert i.category == LOW and i.margin["value"] == pytest.approx(gap, abs=0.01) and i.evidence.parts == ["fr"] and i.evidence.anchors


def test_the_nearest_side_counts_and_only_on_the_way(tmp_path):
    """The opening is passed half way, and is wide again where the part ends up."""
    neck = box(AT - 4, AT + 4, -4, 4, -6, 0)
    r = put(tmp_path, {"fr": frame(2.0, 5, 8, right=0.4)}, block(z0=-6, z1=0) + neck)
    assert r["passage"].status == FAIL and r["passage"].margin["value"] == pytest.approx(0.4, abs=0.01)
    assert r["passage"].details["direction"] == pytest.approx([1, 0, 0], abs=1e-6)


def test_room_asked_for_is_a_rule(tmp_path):
    r = put(tmp_path, {"fr": frame(0.5)}, block(), lambda d: d.update(rules={"passage_min": 0.4}))
    assert r["passage"].status == PASS


@pytest.mark.parametrize("by, words", [(["fr"], "缝 0.30"), (["low"], "没起作用")])
def test_located_by(tmp_path, by, words):
    r = put(tmp_path, {"fr": frame(0.3)}, block(), located_by=by)["passage"]
    assert words in r.summary and r.status == (PASS if by == ["fr"] else FAIL)


def test_located_by_what_it_stands_on(tmp_path):
    r = put(tmp_path, {"floor": block(8, -3, 0)}, block(), located_by=["floor"])
    assert r["path"].status == r["passage"].status == PASS and "顶在放入的方向上" in r["passage"].summary


# walls all round and a floor, 1.5 off the block: there is no way but from above
CUP = box(AT - 9, AT + 9, -9, 9, -3, 5) - box(AT - 6.5, AT + 6.5, -6.5, 6.5, -1.5, 6)


def test_blocked_half_way(tmp_path):
    r = put(tmp_path, {"bar": box(AT + 3, AT + 12, -2, 2, 14, 15), "cup": CUP}, block())
    i = r["path"]
    assert r["final_clear"].status == PASS and i.status == FAIL and i.category == CANNOT and i.evidence.parts == ["bar"]
    assert i.details["blocked_by"]["remaining_mm"] == pytest.approx(15, abs=0.02) and i.unknowns
    assert r["passage"].status == UNCHECKED


def test_another_way_is_clear(tmp_path):
    """The way that is written is shut, the part goes in from the side: it is the description that is wrong."""
    side = CUP - box(AT - 7, AT + 7, -10, 0, -1.5, 6)
    r = put(tmp_path / "a", {"bar": box(AT + 3, AT + 12, -2, 2, 14, 15), "cup": side}, block())
    i = r["path"]
    assert i.category == MISMATCH and i.failure == "direction_blocked" and i.details["clear_dir"] == [0, 1, 0] and "+Y" in i.summary
    assert i.suggestions[0]["key"] == "change_direction" and i.suggestions[0]["verified"] and i.suggestions[0]["text"].endswith("改成往 +Y") and i.details["fields"] == ["steps.20.path.dir"]
    assert i.evidence.parts == ["bar"] and r["passage"].status == UNCHECKED
    r = put(tmp_path / "b", {"bar": box(AT + 3, AT + 12, -2, 2, 14, 15), "cup": side}, block(), path={"dir": [0, 1, 0], "approach_mm": 20})
    assert r["path"].status == PASS           # and what it says does work
    r = put(tmp_path / "c", {"bar": box(AT + 3, AT + 12, -2, 2, 14, 15), "cup": side, "sketch": box(AT - 3, AT + 3, -40, -34, 0, 6)}, block(), models={"sketch": "envelope"})
    assert r["path"].category == CANNOT       # not when something is drawn roughly in that way


def test_a_trial_spends_no_time_on_other_ways(tmp_path, monkeypatch):
    """Only whether it gets in was asked. The rest takes longer than the trial, and the other trials would not get their turn."""
    put(tmp_path, {"bar": box(AT + 3, AT + 12, -2, 2, 14, 15), "cup": CUP - box(AT - 7, AT + 7, -10, 0, -1.5, 6)}, block())
    for name in ("other_way", "too_shallow"):
        monkeypatch.setattr(Route, name, lambda *a: pytest.fail("asked for more"))
    assert _way_in(load(tmp_path), {"20"}).status == FAIL


def test_sketch_far_out_beside_the_other_way(tmp_path):
    """It is past where the check is asked to start, and too close to tell: that way is not shown to be clear."""
    side = CUP - box(AT - 7, AT + 7, -10, 0, -1.5, 6)
    there = {"bar": box(AT + 3, AT + 12, -2, 2, 14, 15), "cup": side, "sketch": box(AT + 5.4, AT + 8, -34, -28, 0, 6)}
    r = put(tmp_path, there, block(), models={"sketch": "schematic"})
    assert r["path"].category == CANNOT and "clear_dir" not in r["path"].details


def test_other_way_at_an_angle_can_be_copied(tmp_path):
    """No room to spare in the slot: with fewer digits it would be shut."""
    turn = bd.Pos(AT, 0, 0) * bd.Rot(0, 0, 25)
    slot = turn * (box(-12, 12, -10, 10, -3, 11) - box(-5, 17, -3, 3, 0, 10))
    there, me = {"slot": slot, "lid": turn * box(-3, 3, -3, 3, 15.5, 16.5)}, turn * box(-5, 5, -3, 3, 0, 10)
    r = put(tmp_path / "a", there, me, path={"dir": [0, 0, -1], "approach_mm": 30})
    way = r["path"].details["clear_dir"]
    assert r["path"].category == MISMATCH and "path.dir" not in r["path"].suggestions[0]["text"]
    assert put(tmp_path / "b", there, me, path={"dir": way, "approach_mm": 30})["path"].status == PASS


def test_no_other_way_when_it_overlaps_at_home(tmp_path):
    r = put(tmp_path, {"b": block(x=9), "bar": box(AT - 3, AT + 3, -2, 2, 14, 15)}, block())
    assert r["path"].category == CANNOT and "clear_dir" not in r["path"].details


def test_way_that_starts_inside(tmp_path):
    """It would start past the bar: the check goes out to where it is free of everything."""
    r = put(tmp_path, {"bar": box(AT + 3, AT + 12, -2, 2, 18, 22), "cup": CUP}, block())
    assert r["path"].status == FAIL and r["path"].details["blocked_by"]["remaining_mm"] == pytest.approx(22, abs=0.02) and "20 mm 外开始" in r["path"].summary


def test_way_in_at_an_angle(tmp_path):
    turn = bd.Pos(0, 100, 0) * bd.Rot(30, 40, 0)
    d = (bd.Rot(30, 40, 0) * bd.Pos(0, 0, -1)).position
    r = put(tmp_path, {"fr": turn * frame(0.3)}, turn * block(), path={"dir": list(d), "approach_mm": 20})
    assert r["path"].status == PASS and r["passage"].margin["value"] == pytest.approx(0.3, abs=0.01)


def test_overlap_at_home(tmp_path):
    r = put(tmp_path, {"b": block(x=9)}, block())
    assert r["final_clear"].status == r["path"].status == FAIL and r["final_clear"].failure == "overlap"
    assert r["final_clear"].details["overlaps"][0]["volume_mm3"] == pytest.approx(100, rel=0.01)


@pytest.mark.parametrize("model, other, want", [
    ("envelope", block(x=20), PASS), ("schematic", block(x=20), PASS),
    ("envelope", block(x=10.5), PASS), ("schematic", block(x=10.5), UNCHECKED),        # a bigger one might touch
    ("envelope", block(x=9.5), UNCHECKED), ("schematic", block(x=9.5), UNCHECKED),     # a smaller one might not
    ("envelope", block(x=5), FAIL), ("schematic", block(x=5), FAIL)])                  # deep inside
def test_neighbour_that_is_not_exact(tmp_path, model, other, want):
    r = put(tmp_path, {"b": other}, block(), models={"b": model})
    assert r["final_clear"].status == r["path"].status == want


@pytest.mark.parametrize("model", ["envelope", "schematic"])
def test_part_that_is_not_exact_itself(tmp_path, model):
    r = put(tmp_path, {"fr": frame(0.5)}, block(), models={"me": model})
    assert r["passage"].status == UNCHECKED and r["path"].status == (PASS if model == "envelope" else UNCHECKED)


def test_sketch_it_ends_up_against_does_not_leave_the_way_open(tmp_path):
    r = put(tmp_path, {"floor": block(8, -3, 0)}, block(), models={"floor": "schematic"}, located_by=["floor"])
    assert r["path"].status == PASS and r["final_clear"].status == UNCHECKED


@pytest.mark.parametrize("cut, status", [(cyl(1.5, 6, 20), PASS), (cyl(1.5, 6, 20) + box(1, 9, -9, 9, 6, 20), PASS), (box(-20, 1.3, -20, 20, 6, 20), FAIL)])
def test_pocket_over_a_pin_is_not_an_opening(tmp_path, cut, status):
    """Around the pin, or a slot over it: said and not judged. The edge of a part that comes by at one side is."""
    r = put(tmp_path, {}, box(-8, 8, -8, 8, 10, 14) - (cut if status == PASS else bd.Pos(0, 0, 0) * cut))
    assert r["path"].status == PASS and r["passage"].status == status, r["passage"].summary


def test_without_a_way_it_stays_open(tmp_path):
    r = put(tmp_path, {"fr": frame(0.3)}, block(), lambda d: d["steps"][-1].pop("path"))
    assert r["path"].status == UNCHECKED and "passage" not in r


@pytest.mark.parametrize("change, why", [
    ({"path": {"dir": [0, 0, 1]}}, "needs dir and approach_mm"), ({"path": {"dir": [0, 0, 0], "approach_mm": 5}}, "must not be zero"),
    ({"path": {"dir": [0, 0, 1], "approach_mm": 0}}, "positive"), ({"path": WAY | {"x": 1}}, "unknown field"),
    ({"located_by": []}, "each once"), ({"located_by": "low"}, "each once"), ({"located_by": ["nix"]}, "unknown part"), ({"located_by": ["me"]}, "not there yet")])
def test_written_wrong(tmp_path, change, why):
    with pytest.raises(PackageError, match=why):
        put(tmp_path, {}, block(), **change)


def rel(x0, x1, *rest):
    return box(AT + x0, AT + x1, *rest)


@pytest.mark.parametrize("low", [9.6, 9.7, 9.83])
def test_thin_things_that_meet_on_the_way(tmp_path, low):
    """A sheet through a shelf, each 0.2 thick: they meet over less than a step."""
    i = put(tmp_path, {"shelf": rel(0, 20, -5, 5, low, low + 0.2)}, rel(-5, 5, -5, 5, 0, 0.2))["path"]
    assert i.status == FAIL and i.details["blocked_by"]["remaining_mm"] == pytest.approx(low + 0.2, abs=0.02)


def corner(over, along):
    """A block whose upper right corner is `over` in the way of the lower left one of `block(x=5)`, coming in at 45 degrees."""
    x, z = (over - along) / 2 ** 0.5, (over + along) / 2 ** 0.5
    return rel(x - 6, x, -5, 5, z - 6, z)


@pytest.mark.parametrize("along", [10.25, 10.4, 10.5])
@pytest.mark.parametrize("over, path, gap", [(0.2, FAIL, None), (0.12, FAIL, None), (-0.6, PASS, 0.6), (-1.05, PASS, None)])
@pytest.mark.usefixtures("as_drawn")
def test_corner_past_corner(tmp_path, over, path, gap, along):
    r = put(tmp_path, {"c": corner(over, along)}, rel(0, 10, -5, 5, 0, 10), path={"dir": [1, 0, -1], "approach_mm": 20})
    assert r["path"].status == path and r["passage"].status == (UNCHECKED if path == FAIL else FAIL if gap else PASS)
    if gap:
        assert r["passage"].margin["value"] == pytest.approx(gap, abs=0.01)


def test_thin_rim_through_a_thin_frame(tmp_path):
    r = put(tmp_path, {"fr": frame(0.1, 9.5, 9.9)}, block(z1=0.4))
    assert r["path"].status == PASS and r["passage"].margin["value"] == pytest.approx(0.1, abs=0.01)


@pytest.mark.parametrize("d, asked", [(0.4, 1), (1.2, 3), (2.0, 5)])
def test_thin_posts_side_by_side(tmp_path, d, asked):
    """Moved over by all that is asked for, the one would be on the other side of the other."""
    posts = {"p": cyl(d / 2, 0, 10, AT, 0)}, cyl(d / 2, 0, 10, AT + d + 0.1, 0)
    r = put(tmp_path, *posts, lambda x: x.update(rules={"passage_min": asked}))
    assert r["passage"].status == FAIL and r["passage"].margin["value"] == pytest.approx(0.1, abs=0.01)
    assert "缝 0.10" in put(tmp_path / "by", *posts, located_by=["p"])["passage"].summary


def test_start_that_is_shut_in(tmp_path):
    there = box(AT - 20, AT + 20, -20, 20, -2, 40) - box(AT - 15, AT + 15, -15, 15, -1, 39)
    i = put(tmp_path, {"box": there}, block())["path"]
    assert i.status == UNCHECKED and "没找到能直着进来的路" in i.reason


def test_start_below_an_open_roof(tmp_path):
    i = put(tmp_path, {"roof": box(AT - 20, AT + 20, -20, 20, 40, 43)}, block())["path"]
    assert i.status == PASS and "从侧面进" in i.summary and i.details["approach_mm"] == 20


@pytest.mark.parametrize("names", ["ab", "ba"])
def test_the_first_of_two_contacts_close_together(tmp_path, names):
    bars = {names[0]: rel(3, 12, -2, 2, 14, 14.8), names[1]: rel(-12, -3, -2, 2, 14, 14.95)}
    i = put(tmp_path, bars, block())["path"]
    assert i.evidence.parts == [names[1]] and i.details["blocked_by"]["remaining_mm"] == pytest.approx(14.95, abs=0.02)


def test_rough_part_beside_an_exact_one(tmp_path):
    """The hull touches the wall; the exact part in the same lot is still too near to it."""
    def both(d):
        d["steps"][0]["installed"].append("hull")
        d["steps"][1]["installed"].remove("hull")
    r = put(tmp_path, {"wall": rel(5, 8, -20, 20, 0, 10), "hull": rel(0, 5.3, -5, 5, 5, 9)}, rel(0, 4.8, -5, 5, 0, 4), both, {"hull": "envelope"}, action="join")
    assert r["passage"].status == FAIL and r["passage"].margin["value"] == pytest.approx(0.2, abs=0.01)


def test_pin_that_comes_with_the_lot_into_a_bore(tmp_path):
    """The other way round than a pocket over a pin: neither is an opening."""
    def pinned(d):
        d["steps"][0]["installed"] = ["me"]
        d["steps"][1]["installed"].remove("pin2")
        d["steps"].insert(1, {"id": "0b", "action": "insert", "in": "s", "part": "pin2", "axis": {"point": [AT, 0, 12], "dir": [0, 0, -1]}, "through": ["c"]})
        d["holes"].append({"id": "c", "part": "me", "label": "c", "from": [AT, 0, 12], "to": [AT, 0, 10], "diameter": 2.2, "fit": "slip"})
    r = put(tmp_path, {"base": rel(-10, 10, -10, 10, 0, 5) - cyl(1.2, -1, 6, AT, 0), "pin2": cyl(1, 0, 12, AT, 0)}, rel(-3, 3, -3, 3, 10, 12) - cyl(1.1, 9, 13, AT, 0), pinned, action="join")
    assert r["passage"].status == PASS and "不判" in r["passage"].summary


def test_located_by_without_a_way_is_said(tmp_path):
    r = put(tmp_path, {"fr": frame(0.3)}, block(), lambda d: d["steps"][-1].pop("path"), located_by=["fr"])
    assert "用不上" in r["path"].reason


def test_asking_for_less_room_solves_nothing(tmp_path):
    """Too close at 1.5, fine at 1.0: only what is asked has changed."""
    def go(limit):
        put(tmp_path / str(limit), {"frame": frame(1.2)}, block(), lambda d: d.update(rules={"passage_min": limit}))
        check_assembly(tmp_path / str(limit), images=False, store=False)
        return json.loads(json.dumps(read_report(tmp_path / str(limit) / "report")))
    c = compare(go(1.5), go(1.0))
    assert not [r for r in c["resolved"]]
    r = next(r for r in c["requirement_changed"] if r["id"] == "20.passage")
    assert r["requirements"] == ["limits"]


# what it rests on once it is home

def wall(x0, x1, z0=-5.0, z1=20.0, y0=-15.0, y1=15.0):
    return box(AT + x0, AT + x1, y0, y1, z0, z1)


@pytest.mark.parametrize("name, there, gap", [
    ("along one wall", {"w": wall(5, 9)}, None),
    ("into a corner", {"w": wall(5, 9), "v": box(AT - 9, AT + 9, 5, 9, -5, 20)}, None),
    ("between two walls that both touch it", {"w": wall(5, 9), "v": wall(-9, -5)}, 0),
    ("the same, of one part", {"w": wall(5, 9) + wall(-9, -5) + wall(-9, 9, -9, -4)}, 0),
    ("another part close on the other side", {"w": wall(5, 9), "v": wall(-9, -5.3)}, 0.3),
    ("the same part close on the other side", {"w": wall(5, 9) + wall(-9, -5.4) + wall(-9, 9, -9, -4)}, 0.4),
    ("the same part close beside the face", {"w": wall(5, 9) + box(AT - 5, AT + 5, 5.2, 9, 0, 9)}, 0.2),
    ("touched on the way only", {"w": wall(5, 9, 12, 20)}, 0),
    ("near, not touching", {"w": wall(5.05, 9)}, 0.05),
    ("a corner that touches", {"w": wall(5, 9, 9.95, 20, 4.9, 9)}, 0)])
def test_a_face_it_ends_up_resting_on_is_not_beside_the_way(tmp_path, name, there, gap):
    r = put(tmp_path, there, block())
    assert r["path"].status == PASS
    i = r["passage"]
    if gap is None:
        assert i.status == PASS and "贴着" in i.summary and i.details["rests_on"], i.summary
    else:
        assert i.status == FAIL and i.margin["value"] == pytest.approx(gap, abs=0.011), i.summary


def test_resting_at_an_angle(tmp_path):
    turn = bd.Pos(0, 100, 0) * bd.Rot(30, 40, 0)
    d = (bd.Rot(30, 40, 0) * bd.Pos(0, 0, -1)).position
    r = put(tmp_path, {"w": turn * wall(5, 9)}, turn * block(), path={"dir": list(d), "approach_mm": 20})
    assert r["path"].status == r["passage"].status == PASS and "贴着" in r["passage"].summary


def test_resting_on_a_part_that_is_not_drawn_as_it_is(tmp_path):
    r = put(tmp_path, {"w": wall(5, 9)}, block(), models={"w": "envelope"})
    assert r["passage"].status == UNCHECKED and r["passage"].details["rests_on"] == []


def test_teeth_that_work_together_are_not_beside_the_way(tmp_path):
    """The two wheels of test_gears, 0.4 mm between the teeth. Said to be a pair, that is for the checks of the gears; what else is near still counts."""
    one, two = wheel(AT, 7, 0, 8, 2.5, 0), wheel(AT + 12, 7, 0, 8, 1.05, 15)

    def said(d):
        d["gears"] = [{"id": "g", "module": 1.0, "pressure_angle": 20, "addendum_coef": 1.0, "a": {"part": "one", "teeth": 12, "axis": {"point": [AT, 0, 0], "dir": [0, 0, 1]}},
                       "b": {"part": "me", "teeth": 12, "axis": {"point": [AT + 12, 0, 0], "dir": [0, 0, -1]}}}]
    r = put(tmp_path / "unsaid", {"one": one}, two)
    assert r["path"].status == PASS and r["passage"].status == FAIL and any("齿轮" in s["text"] for s in r["passage"].suggestions)
    gap = r["passage"].margin["value"]
    i = put(tmp_path / "said", {"one": one}, two, said)["passage"]
    assert gap < 1 and i.status == PASS and "一对齿轮" in i.summary and i.details["teeth_of"] == [{"part": "one", "of": "me"}]
    # an arm of what moves beside the wheel that stands there
    arm = two + box(AT - 2, AT + 13, -12, -7.3, 0, 8) + box(AT + 10, AT + 14, -12, 0, 8, 10)
    assert put(tmp_path / "moving arm", {"one": one}, arm, said)["passage"].margin["value"] == pytest.approx(0.32, abs=0.02)
    # an arm of the same part beside the other wheel, and a cap on it over the teeth: neither is a tooth
    arm = one + box(AT - 2, AT + 23, -12, -7.3, 0, 8) + box(AT - 2, AT + 2, -12, 0, 0, 4)
    assert put(tmp_path / "arm", {"one": arm}, two, said)["passage"].margin["value"] == pytest.approx(0.43, abs=0.02)
    boss = one + cyl(4.8, 8, 12, AT, 0)
    i = put(tmp_path / "boss", {"one": boss}, two, said)["passage"]
    assert i.status == FAIL and i.margin["value"] == pytest.approx(0.5, abs=0.02)


def test_a_hub_beside_a_disc_is_not_the_teeth_of_two_gears(tmp_path):
    one = wheel(AT, 7, 0, 8, 2.5, 0) + cyl(4.8, 8, 12, AT, 0)
    two = wheel(AT + 12, 7, 0, 8, 1.05, 15) + ring(1.05, 3, 7, 9, 12) + ring(1.05, 7.1, 8.5, 12, 12)
    gears = [{"id": "g", "module": 1.0, "pressure_angle": 20, "addendum_coef": 1.0, "a": {"part": "one", "teeth": 12, "axis": {"point": [AT, 0, 0], "dir": [0, 0, 1]}},
              "b": {"part": "me", "teeth": 12, "axis": {"point": [AT + 12, 0, 0], "dir": [0, 0, -1]}}}]
    i = put(tmp_path, {"one": one}, two, lambda d: d.update(gears=gears))["passage"]
    assert i.status == FAIL and i.margin["value"] == pytest.approx(0.1, abs=0.011)


def test_the_room_of_a_fit_is_that_on_its_nearer_side(tmp_path):
    i = put(tmp_path, {"f": ring(4.1, 12, 0, 6, 0.045)}, FLANGED)["passage"]
    assert i.status == PASS and i.details["fits_in"][0]["gap_mm"] == pytest.approx(0.055, abs=0.002) and "其余各边" in i.summary


@pytest.mark.parametrize("tilt", [0, 1, 5, 22.5])
def test_a_wedge_between_two_faces_does_not_rest_on_either(tmp_path, tilt):
    def prism(a, b, z0, z1):
        x, y = (4 + math.tan(math.radians(tilt)) * (v + 5) for v in (a, b))
        return bd.extrude(bd.Pos(AT, 0, z0) * bd.make_face(bd.Polyline((-x, a), (x, a), (y, b), (-y, b), close=True)), z1 - z0, dir=(0, 0, 1))
    i = put(tmp_path, {"f": box(AT - 12, AT + 12, -12, 9, -5, 20) - prism(-7, 9, -6, 21)}, prism(-5, 5, 0, 10))["passage"]
    assert i.status == FAIL and i.margin["value"] == pytest.approx(0, abs=0.011)


def test_what_is_only_said_to_be_a_pair_of_gears_still_counts(tmp_path):
    """Two blocks, and two wheels with another number of teeth than is said: the models do not bear it out."""
    def said(teeth, x):
        def change(d):
            d["gears"] = [{"id": "g", "module": 1.0, "pressure_angle": 20, "addendum_coef": 1.0, "a": {"part": "w", "teeth": teeth, "axis": {"point": [x, 0, 0], "dir": [0, 0, 1]}},
                           "b": {"part": "me", "teeth": 12, "axis": {"point": [x + 12 if teeth != 12 else x - 10, 0, 0], "dir": [0, 0, 1]}}}]
        return change
    for name, change in (("plain", None), ("said", said(12, AT + 10))):
        i = put(tmp_path / name, {"w": wall(5.3, 9, z0=0, z1=10, y0=-2, y1=2)}, block(), change)["passage"]
        assert i.status == FAIL and i.margin["value"] == pytest.approx(0.3, abs=0.01) and not i.details["teeth_of"]
    i = put(tmp_path / "teeth", {"w": wheel(AT, 7, 0, 8, 2.5, 0)}, wheel(AT + 12, 7, 0, 8, 1.05, 15), said(11, AT))["passage"]
    assert i.status == FAIL and not i.details["teeth_of"]


@pytest.mark.parametrize("way, drops", [([0, -1, 0], (-0.2, 0)), ([1, 0, 0], (-0.2,)), ([-1, 0, 0], (-0.2,))])
def test_the_link_of_the_sample_slides_over_the_palm(tmp_path, way, drops):
    """The left inner link, 0.2 mm lower than it is drawn, so that it rests on the palm: all that is near it on the way is the face it ends up on."""
    here = Path(__file__).parent.parent / "fixtures" / "walle_step14"
    files = {n: p["file"] for n, p in json.loads((here / "assembly.json").read_text(encoding="utf-8"))["parts"].items()}
    palm, link = (bd.import_step(str(here / files[n])) for n in ("palm", "link_a_l"))
    for drop in drops:
        r = put(tmp_path / str(drop), {"palm": bd.Pos(300, 0, 0) * palm}, bd.Pos(300, 0, drop) * link, path={"dir": way, "approach_mm": 20})
        assert r["final_clear"].status == r["path"].status == PASS and r["passage"].status == (PASS if drop else FAIL)


# round, and round what it is on

def ring(r_in, r_out, z0, z1, x=0.0):
    return cyl(r_out, z0, z1, AT + x, 0) - cyl(r_in, z0 - 1, z1 + 1, AT + x, 0)


FLANGED = cyl(4, 0, 10, AT, 0) + cyl(7, 10, 12, AT, 0)            # a boss under a flange

@pytest.mark.parametrize("name, there, part, gap", [
    ("a boss in its hole", {"f": ring(4.2, 12, 0, 6)}, FLANGED, None),
    ("a hole over a boss", {"f": cyl(4, 0, 10, AT, 0)}, ring(4.1, 8, 2, 8), None),
    ("with a chamfer at the mouth", {"f": ring(4.2, 12, 0, 6) - bd.Pos(AT, 0, 5.75) * bd.Cone(4.2, 4.7, 0.5)}, FLANGED, None),
    ("a slot runs into the hole", {"f": ring(4.2, 12, 0, 6) - box(AT, AT + 13, -1.2, 1.2, -1, 7)}, FLANGED, None),
    ("half a hole", {"f": ring(4.2, 12, 0, 6) - box(AT, AT + 13, -13, 13, -1, 7)}, FLANGED, 0.2),
    ("a boss in its hole, and a post beside the flange", {"f": ring(4.2, 12, 0, 6) + box(AT + 7.3, AT + 10, -2, 2, 6, 14)}, FLANGED, 0.3),
    ("the same on another part", {"f": ring(4.2, 12, 0, 6), "p": box(AT + 7.3, AT + 10, -2, 2, 6, 14)}, FLANGED, 0.3),
    ("past a hole on the way that it does not end up in", {"f": ring(4.2, 12, 14, 18)}, cyl(4, 0, 10, AT, 0), 0.2),
    ("past one hole into another of the same part", {"f": ring(4.2, 12, 0, 6) + ring(4.15, 12, 14, 18) + box(AT + 10, AT + 12, -1, 1, 5, 15)}, cyl(4, 0, 10, AT, 0), 0.15),
    ("as loose as a sliding fit may be, 0.40 wider", {"f": ring(4.2, 12, 0, 6)}, cyl(4, 0, 10, AT, 0), None),
    ("a hair looser, 0.41 wider", {"f": ring(4.205, 12, 0, 6)}, cyl(4, 0, 10, AT, 0), 0.205),
    ("no room at all", {"f": ring(4.0, 12, 0, 6)}, FLANGED, 0.0),
    ("as little as a tight fit", {"f": ring(4.02, 12, 0, 6)}, FLANGED, 0.02),
    ("nearly touching on one side", {"f": ring(4.05, 12, 0, 6, 0.045)}, FLANGED, 0.0),
    ("looser than a fit", {"f": ring(4.3, 12, 0, 6)}, FLANGED, 0.3),
    ("off its axis", {"f": ring(4.2, 12, 0, 6, 0.1)}, FLANGED, 0.1),
    ("hardly in it", {"f": ring(4.2, 12, -6, 0.3)}, cyl(4, 0, 10, AT, 0), 0.2),
    ("a skirt round the outside of a thin ring", {"f": ring(4.2, 4.6, 0, 6)}, FLANGED + ring(5.1, 7, 0, 10), 0.5),
    ("a square opening", {"f": frame(0.2)}, block(), 0.2)])
def test_a_fit_on_one_axis_is_not_beside_the_way(tmp_path, name, there, part, gap):
    r = put(tmp_path, there, part)
    i = r["passage"]
    assert r["path"].status == PASS
    if gap is None:
        assert i.status == PASS and "配合" in i.summary and i.details["fits_in"], i.summary
    else:
        assert i.status == FAIL and i.margin["value"] == pytest.approx(gap, abs=0.011), i.summary


def test_how_loose_a_fit_may_be_is_what_the_package_says(tmp_path):
    for slip, status in ((0.4, FAIL), (0.45, PASS)):
        r = put(tmp_path / str(slip), {"f": ring(4.21, 12, 0, 6)}, FLANGED, lambda d: d.update(fit_rules={"slip_max_clearance": slip}))
        assert r["passage"].status == status


def test_two_fits_at_once(tmp_path):
    two = cyl(3, 0, 10, AT - 8, 0) + cyl(3, 0, 10, AT + 8, 0) + box(AT - 12, AT + 12, -4, 4, 10, 12)
    base = box(AT - 16, AT + 16, -10, 10, 0, 6) - cyl(3.1, -1, 7, AT - 8, 0) - cyl(3.2, -1, 7, AT + 8, 0)
    i = put(tmp_path / "a", {"f": base}, two)["passage"]
    assert i.status == PASS and i.details["fits_in"] == [{"part": "f", "of": "me", "gap_mm": 0.1}]
    i = put(tmp_path / "b", {"f": base + box(AT - 2, AT + 2, 4.25, 8, 6, 14)}, two)["passage"]
    assert i.status == FAIL and i.margin["value"] == pytest.approx(0.25, abs=0.011)


def test_a_fit_with_a_part_that_is_not_drawn_as_it_is(tmp_path):
    assert put(tmp_path, {"f": ring(4.2, 12, 0, 6)}, FLANGED, models={"f": "envelope"})["passage"].status == UNCHECKED
