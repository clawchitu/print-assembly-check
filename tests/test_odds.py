"""Where the description and the model disagree: what rests on it is set aside, what a printed part does anyhow is not."""
import json

import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import CANNOT, FAIL, MISMATCH, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.package import load

GOOD = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def bought(root, *names):
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    for n in names:
        d["parts"][n]["kind"] = "bought"
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


def waits(i, on):
    return i.status == UNCHECKED and i.details["waits_on"] == on and on in i.summary and "对不上" in i.summary


def test_nothing_passes_on_a_hole_that_is_not_as_described(tmp_path):
    r = check(build(tmp_path, GOOD, [HOLES[0], hole("b", "low", 3, 0, 2.5)]))
    assert r["holes"].category == MISMATCH and r["holes"].details["at_odds"] == ["b"] and r["pin"].status == PASS
    assert all(waits(r[k], "9.holes") for k in ("path", "fits", "press", "entry", "removal"))
    assert r["held"].status == UNCHECKED


def test_other_steps_with_the_same_hole_wait_too_and_the_rest_do_not(tmp_path):
    parts = {**GOOD, "side": plate(0, 3), "two": cyl(1.0, 13, 20)}
    holes = [HOLES[0], hole("b", "low", 3, 0, 2.5)]
    again = {"id": "10", "action": "insert", "part": "two", "axis": {"point": [0, 0, 20], "dir": [0, 0, -1]}, "approach_mm": 5, "through": ["a"]}
    del parts["side"]
    r = check(build(tmp_path, parts, holes, after=[again]), "10")
    assert not any("waits_on" in i.details for i in r.values() if i.check != "held")


@pytest.mark.parametrize("kind", ["printed", "bought"])
def test_hole_that_was_never_drawn(tmp_path, kind):
    """The pin runs into a part that will be printed so: that stands. A bought one may well be drawn wrong."""
    root = build(tmp_path, {**GOOD, "low": box(-10, 10, -10, 10, 0, 3)}, HOLES)
    r = check(bought(root, "low") if kind == "bought" else root)
    assert r["holes"].category == MISMATCH
    if kind == "printed":
        assert r["path"].category == r["fits"].category == r["entry"].category == CANNOT and r["path"].failure == "blocked"
    else:
        assert all(waits(r[k], "9.holes") for k in ("path", "fits", "entry"))


@pytest.mark.parametrize("kind", ["printed", "bought"])
def test_wall_whose_fit_is_disputed(tmp_path, kind):
    """Said to be loose, drawn a little tighter than the pin: it may be meant to bite."""
    root = build(tmp_path, {**GOOD, "low": plate(0, 3, 1.9)}, [HOLES[0], hole("b", "low", 3, 0, 1.9, "loose")])
    r = check(bought(root, "low") if kind == "bought" else root)
    assert r["holes"].status == PASS and r["fits"].category == MISMATCH and r["fits"].details["at_odds"] == ["b"]
    assert waits(r["path"], "9.fits") and waits(r["press"], "9.fits")


def test_far_too_tight_is_too_tight_whatever_was_meant(tmp_path):
    r = check(build(tmp_path, {**GOOD, "low": plate(0, 3, 1.5)}, [HOLES[0], hole("b", "low", 3, 0, 2.0, "tight")]))
    assert r["holes"].category == MISMATCH and r["press"].category == CANNOT and r["press"].failure == "clash" and r["path"].status == UNCHECKED


@pytest.mark.parametrize("kind", ["printed", "bought"])
def test_something_else_in_the_way(tmp_path, kind):
    root = build(tmp_path, {**GOOD, "rib": box(0.5, 6, -3, 3, 4, 6)}, [HOLES[0], hole("b", "low", 3, 0, 2.5)])
    r = check(bought(root, "rib") if kind == "bought" else root)
    assert r["holes"].category == MISMATCH
    assert r["path"].category == CANNOT if kind == "printed" else waits(r["path"], "9.holes")


def test_pin_that_is_not_as_described_leaves_nothing(tmp_path):
    r = check(build(tmp_path, {**GOOD, "rib": box(0.5, 6, -3, 3, 4, 6)}, HOLES, length={"value": 8.0, "source": "drawing"}))
    assert r["pin"].category == MISMATCH and r["holes"].status == PASS
    assert all(r[k].status == UNCHECKED for k in ("path", "fits", "press", "entry", "removal"))


def test_report_names_what_does_not_agree(tmp_path):
    r = check_assembly(build(tmp_path, GOOD, [HOLES[0], hole("b", "low", 3, 0, 2.5)]), images=False)
    assert r["headline"].startswith("说明和模型对不上（孔的位置），先对齐资料") and "装不上" not in r["headline"]
    assert r["counts_by_category"]["data_mismatch"] == r["counts"]["fail"] == 1 and "资料对不上 1" in r["verdict"]["first_line"]


def test_part_that_is_held_waits_for_the_pin(tmp_path):
    """How far it may be off is what the hole is wider than the pin."""
    parts = {**GOOD, "walls": box(-14, 14, -14, 14, 0, 3) - box(-10.12, 10.12, -10.12, 10.12, -1, 4)}
    root = build(tmp_path, parts, HOLES, pin=cyl(1.05, -1, 11), diameter={"value": 1.8, "source": "drawing"}, installed=["top", "walls"],
                 before=[{"id": "8", "action": "place", "part": "low"}, {"id": "8b", "action": "hold", "part": "low", "for_holes": ["b"]}], insert={"aligned_by": "8b"})
    r = {i.id: i for i in run_checks(load(root))}
    assert r["9.pin"].category == MISMATCH and waits(r["8b.locating"], "9.pin")


def test_rib_that_sticks_into_a_disputed_hole(tmp_path):
    """It is not the wall of the hole that is hit."""
    parts = {**GOOD, "top": plate(7, 10, 3), "rib": box(0.5, 1.4, -0.3, 0.3, 7.5, 9)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, 3, "slip"), HOLES[1]]))
    assert r["fits"].category == MISMATCH and r["path"].category == CANNOT and r["path"].evidence.parts == ["rib"]


def test_one_hole_that_is_wrong_does_not_hide_a_pin_that_ends_before_another(tmp_path):
    """Whatever hole a is put right to, the pin does not get to b."""
    r = check(build(tmp_path, GOOD, [hole("a", "top", 10, 7, 2.5), HOLES[1]], pin=cyl(1, 4, 14)))
    assert r["holes"].details["at_odds"] == ["a"] and r["path"].category == CANNOT and r["path"].failure == "not_reached"


def test_a_pin_that_ends_before_the_hole_that_is_disputed_waits(tmp_path):
    r = check(build(tmp_path, GOOD, [HOLES[0], hole("b", "low", 3, 0, 2.5)], pin=cyl(1, 4, 14)))
    assert r["holes"].details["at_odds"] == ["b"] and waits(r["path"], "9.holes")


def test_one_printed_part_in_the_way_is_enough(tmp_path):
    """The pin is too thick for a printed part and for a bought one, and a third hole is not as described."""
    parts = {**GOOD, "mid": plate(4, 6, 1.0), "low": plate(0, 3, 1.0)}
    root = build(tmp_path, parts, [hole("a", "top", 10, 7, 2.5), hole("m", "mid", 6, 4, 1.0), hole("b", "low", 3, 0, 1.0)])
    r = check(bought(root, "mid"))
    assert r["holes"].details["at_odds"] == ["a"] and r["press"].category == CANNOT


def test_a_clamp_under_a_screw_whose_hole_is_disputed_is_not_said_to_fall_off(tmp_path):
    """It lies in an open slot under the head and no hole of it is written. That the screw is there does not change with the hole."""
    clamp = box(-6, 6, -5, 5, 3, 6) - box(-1.2, 7, -1.2, 1.2, 2, 7)
    for said in (1.8, 2.4):
        root = build(tmp_path / str(said), {"low": plate(0, 3, 1.8), "clamp": clamp}, [hole("b", "low", 3, 0, said, "self_tap")], pin=cyl(1, 0.2, 6) + cyl(2, 6, 8), installed=["low"],
                     before=[{"id": "8", "action": "place", "part": "clamp", "path": {"dir": [0, 0, -1], "approach_mm": 20}}])
        f = root / "assembly.json"
        d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
        d["parts"]["pin"]["kind"] = "standard"
        d["standard_parts"]["pin"]["length"]["value"] = 7.8
        f.write_text(json.dumps(d), encoding="utf-8")
        r = {i.id: i for i in run_checks(load(root))}
        assert (r["9.holes"].category == MISMATCH) == (said == 2.4) and r["8.held"].status == UNCHECKED and "压着" in r["8.held"].summary
