"""Where the description and the model disagree: what rests on it is set aside, what a printed part does anyhow is not."""
import json

import build123d as bd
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
    assert r["headline"].startswith("说明和模型对不上（孔），先对齐资料") and "装不上" not in r["headline"]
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


def second(root, change):
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["pin"]["kind"] = "standard"
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


@pytest.mark.parametrize("drawn, said, fit", [(1.8, 1.8, "self_tap"), (1.8, 2.4, "self_tap"), (1.92, 1.92, "slip"), (1.8, 2.2, "slip")])
def test_a_clamp_under_a_screw_whose_hole_is_disputed_is_not_said_to_fall_off(tmp_path, drawn, said, fit):
    """It lies in an open slot under the head and no hole of it is written. That the screw is there does not change with the hole."""
    clamp = box(-6, 6, -5, 5, 3, 6) - box(-1.2, 7, -1.2, 1.2, 2, 7)
    root = build(tmp_path, {"low": plate(0, 3, drawn), "clamp": clamp}, [hole("b", "low", 3, 0, said, fit)], pin=cyl(1, 0.2, 6) + cyl(2, 6, 8), installed=["low"],
                 before=[{"id": "8", "action": "place", "part": "clamp", "path": {"dir": [0, 0, -1], "approach_mm": 20}}])
    r = {i.id: i for i in run_checks(load(second(root, lambda d: d["standard_parts"]["pin"]["length"].update(value=7.8))))}
    assert (MISMATCH in (r["9.holes"].category, r["9.fits"].category)) == ((said, fit) != (1.8, "self_tap"))
    assert r["8.held"].status == UNCHECKED and "压着" in r["8.held"].summary


@pytest.mark.parametrize("first", ["disputed wall", "bought"])
def test_a_solid_printed_part_behind_what_is_disputed(tmp_path, first):
    """The pin never gets through `mid`, whatever is done about what it meets before."""
    parts = {**GOOD, "mid": box(-6, 6, -3, 3, 4, 6)}
    if first == "bought":
        root = bought(build(tmp_path, parts | {"top": plate(7, 10, 2.5), "stop": box(0.5, 6, -3, 3, 11, 12)}, HOLES), "stop")
    else:
        root = build(tmp_path, parts | {"top": plate(7, 10, 1.9)}, [hole("a", "top", 10, 7, 1.9, "loose"), HOLES[1]])
    r = check(root)
    assert r["pin"].status == PASS and MISMATCH in (r["fits"].category, r["holes"].category)
    assert r["path"].category == CANNOT and r["path"].evidence.parts == ["mid"]


@pytest.mark.parametrize("solid", [True, False])
def test_a_washer_drawn_aside_says_nothing_about_the_screw(tmp_path, solid):
    parts = GOOD | ({"mid": box(-6, 6, -3, 3, 4, 6)} if solid else {}) | {"w": cyl(2.5, 10, 10.5, 0.3) - cyl(1.4, 9, 11, 0.3)}
    r = check(second(build(tmp_path, parts, HOLES, pin=cyl(1, -1, 10.5) + cyl(1.6, 10.5, 12), installed=[n for n in parts if n != "w"]),
                     lambda d: d["steps"][-1].update({"with": ["w"]})))
    assert r["pin"].category == MISMATCH and r["fits"].status == PASS
    assert ("（垫圈）" in check_assembly(tmp_path, images=False)["headline"]) != solid
    assert r["path"].category == CANNOT and r["path"].evidence.parts == ["mid"] if solid else waits(r["path"], "9.pin")


@pytest.mark.parametrize("said, drawn, fit", [(2.2, 2.2, "slip"), (1.9, 1.9, "loose"), (2.4, 1.9, "slip")])
@pytest.mark.parametrize("ear", [True, False])
def test_the_rest_of_a_part_stands_when_one_hole_of_it_is_disputed(tmp_path, said, drawn, fit, ear):
    """A bracket with two ears, and only the upper one has a hole. The lower one is in the way whatever that hole is meant to be."""
    top = plate(7, 10, drawn) + box(-10, -6, -10, 10, 4, 7) + (box(-10, 10, -10, 10, 4, 5) if ear else box(-10, 0, 5, 10, 4, 5))
    r = check(build(tmp_path, {"top": top, "low": plate(0, 3)}, [hole("a", "top", 10, 7, said, fit), HOLES[1]]))
    assert (MISMATCH in (r["fits"].category, r["holes"].category)) == (drawn == 1.9)
    if ear:
        assert r["path"].category == CANNOT and "a" not in r["path"].evidence.holes or said == 2.4
    elif fit == "loose":
        assert waits(r["path"], "9.fits")


@pytest.mark.parametrize("drawn, aside, inner", [(3.0, 0.0, 1.4), (4.0, 0.0, 1.4), (4.0, 0.3, 1.4), (4.0, 0.0, 0.9)])
def test_a_head_that_is_off_is_seen_beside_a_washer_that_is(tmp_path, drawn, aside, inner):
    """The post is met by the head as it is drawn, not by the one that is described."""
    parts = GOOD | {"post": box(1.6, 4, -1, 1, 11, 14), "w": cyl(1.55, 10, 10.5, aside) - cyl(inner, 9, 11, aside)}

    def change(d):
        d["steps"][-1]["with"] = ["w"]
        d["standard_parts"]["pin"]["head_diameter"] = {"value": 3.0, "source": "drawing"}
    r = check(second(build(tmp_path, parts, HOLES, pin=cyl(1, -1, 10.5) + cyl(drawn / 2, 10.5, 12), installed=["top", "low", "post"]), change))
    assert r["path"].status == PASS if drawn == 3.0 else waits(r["path"], "9.pin")
    assert ("头的直径" in r["pin"].summary) == (drawn == 4.0) and ("离螺丝的轴线" in r["pin"].summary) == (aside > 0)
    if inner < 1:           # too narrow for the screw whatever its head is like
        assert r["pin"].category == CANNOT and "比螺丝细" in r["pin"].summary


@pytest.mark.parametrize("d, fit", [(2.2, "slip"), (1.9, "loose")])
def test_what_is_left_inside_a_disputed_hole_stands(tmp_path, d, fit):
    """Said to go all the way through, and drawn with a floor: deeper than any wall that may give way."""
    top = plate(7, 10, d) + box(-3, 3, -3, 3, 7, 8)
    assert check(build(tmp_path, {"top": top, "low": plate(0, 3)}, [hole("a", "top", 10, 7, d, fit), HOLES[1]]))["path"].category == CANNOT


@pytest.mark.parametrize("fit", ["self_tap", "slip", "loose"])
@pytest.mark.parametrize("end", [7, 8])
def test_what_widens_a_disputed_hole_belongs_to_it(tmp_path, fit, end):
    """A lead-out at the far end, and the description only names the straight wall."""
    top = plate(7, 10, 1.9) - bd.Pos(0, 0, 7.5) * bd.Cone(1.2, 0.95, 1)
    r = check(build(tmp_path, {"top": top, "low": plate(0, 3)}, [hole("a", "top", 10, end, 1.9, fit), HOLES[1]]))
    assert r["path"].status == (PASS if fit == "self_tap" else UNCHECKED)


def test_a_screw_that_is_not_of_the_size_of_the_thread(tmp_path):
    """The model is as described. That the size of the core hole was written for that of the thread is likely, and cannot be told."""
    root = build(tmp_path, {"top": plate(7, 10, 3.4), "low": plate(0, 3, 2.5)}, [hole("a", "top", 10, 7, 3.4, "loose"), hole("b", "low", 3, 0, 2.5, "thread")],
                 pin=cyl(1.5, -1, 10) + cyl(2.75, 10, 12), diameter={"value": 3.0, "source": "drawing"}, length={"value": 13.0, "source": "drawing"})
    r = check_assembly(second(root, lambda d: None), images=False)
    items = {i["id"]: i for i in r["items"]}
    assert r["headline"].startswith("螺丝和螺纹不是一个规格，换螺丝或者改说明") and "说明和模型" not in json.dumps(r["headline"], ensure_ascii=False)
    assert items["9.fits"]["category"] == "data_mismatch" and "底孔" in items["9.fits"]["summary"] and items["9.fits"]["suggestions"][0]["key"] == "fix_size"
    assert items["9.path"]["status"] == UNCHECKED and "不是一个规格" in items["9.path"]["summary"]
