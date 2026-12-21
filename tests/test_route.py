"""Putting a part, or a sub-assembly, in place: overlap, the way in, the room beside it."""
import json

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate

from pac.core import CANNOT, FAIL, LOW, PASS, UNCHECKED
from pac.engine import run_checks
from pac.package import PackageError, load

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


def test_blocked_half_way(tmp_path):
    r = put(tmp_path, {"bar": box(AT + 3, AT + 12, -2, 2, 14, 15)}, block())
    i = r["path"]
    assert r["final_clear"].status == PASS and i.status == FAIL and i.category == CANNOT and i.evidence.parts == ["bar"]
    assert i.details["blocked_by"]["remaining_mm"] == pytest.approx(15, abs=0.02) and i.unknowns
    assert r["passage"].status == UNCHECKED


def test_way_that_starts_inside(tmp_path):
    """It would start past the bar: the check goes out to where it is free of everything."""
    r = put(tmp_path, {"bar": box(AT + 3, AT + 12, -2, 2, 18, 22)}, block())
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
