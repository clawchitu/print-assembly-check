"""Pushing the pin back out."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import FAIL, PASS, UNCHECKED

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
    assert r.status == FAIL and r.failure == "blocked" and "remove_first" not in ways(r)


def test_many_parts_added_later_are_only_listed_in_the_details(tmp_path):
    more = {f"lid{k}": plate(20 + 3 * k, 22 + 3 * k) for k in range(4)}
    r = check(build(tmp_path, {**GOOD, **more}, HOLES, after=[{"id": f"1{k}", "action": "place", "part": n} for k, n in enumerate(more)]))["removal"]
    assert r.status == PASS and "后面还有件要装" in r.summary and "lid0" not in r.summary and r.details["installed_later"] == list(more)


def test_parts_added_later_are_named(tmp_path):
    lid = {"lid": box(-5, 5, -5, 5, 12, 13)}
    r = check(build(tmp_path, {**GOOD, **lid}, HOLES, after=[{"id": "10", "action": "place", "part": "lid"}]))["removal"]
    assert r.status == PASS and "lid" in r.summary and r.details["installed_later"] == ["lid"]


def ways(r):
    return {s["key"]: s["text"] for s in r.suggestions}


def removal(tmp_path, parts, holes=None, **kw):
    return check(build(tmp_path, parts, holes or HOLES, **kw))["removal"]


@pytest.mark.parametrize("name", ["pocket", "cavity", "ceiling"])
def test_out_of_the_holes_is_not_out_of_the_assembly(tmp_path, name):
    lid = box(-10, 10, -10, 10, 11.5, 40)
    if name == "pocket":        # a blind pocket under the plates, and nothing above can be reached
        extra = {"base": box(-10, 10, -10, 10, -20, -3) - cyl(1.1, -15, -2), "lid": lid}
    elif name == "cavity":
        extra = {"base": box(-10, 10, -10, 10, -20, 0) - box(-5, 5, -5, 5, -14, 1), "lid": lid}
    else:
        extra = {"roof": box(-10, 10, -10, 10, 10, 30) - box(-5, 5, -5, 5, 9, 24), "floor": box(-10, 10, -10, 10, -3, -2)}
    assert removal(tmp_path, {**GOOD, **extra}).status != PASS


def test_the_real_bore_counts_not_the_written_ends(tmp_path):
    long_ = {"low": box(-10, 10, -10, 10, -20, 10) - cyl(1.1, -21, 11)}
    short = removal(tmp_path / "a", long_, [hole("a", "low", 10, 8)], tool_reach=14.0)
    full = removal(tmp_path / "b", long_, [hole("a", "low", 10, -20)], tool_reach=14.0)
    assert short.status == full.status == FAIL
    assert min(t["tool_length_needed_mm"] for t in short.details["direct"]) == min(
        t["tool_length_needed_mm"] for t in full.details["direct"]) > 14


def test_an_unlisted_ring_on_the_way_out_lengthens_the_stroke(tmp_path):
    parts = {**GOOD, "ring": plate(14, 30)}
    up = removal(tmp_path, parts).details["direct"][0]
    assert up["stroke_mm"] == pytest.approx(31.5)


def test_a_screw_is_not_pushed_out(tmp_path):
    parts = {"top": plate(7, 10), "low": plate(0, 3, 1.6)}
    r = removal(tmp_path, parts, [HOLES[0], hole("b", "low", 3, 0, 1.6, "self_tap")])
    assert r.status == UNCHECKED and "拧" in r.summary


@pytest.mark.parametrize("d, dim, want", [(1.7, {}, FAIL), (1.8, {"range": [1.68, 1.85]}, UNCHECKED), (1.8, {}, PASS)])
def test_tool_against_the_hole_and_its_range(tmp_path, d, dim, want):
    pin, thin = cyl(d / 2, -1, 11), {"top": plate(7, 10, d)}
    r = removal(tmp_path, thin, [hole("a", "top", 10, 7, d, "tight", **dim)], pin=pin,
                diameter={"value": d, "source": "drawing"})
    assert r.status == want


def test_a_part_the_pin_runs_through_is_not_taken_off_first(tmp_path):
    r = removal(tmp_path, {**GOOD, "mid": plate(4, 6, 1.9)})
    assert r.status == FAIL and "mid" not in ways(r).get("remove_first", "")


def test_tool_slides_through_a_hollow_pin(tmp_path):
    r = removal(tmp_path, GOOD, pin=cyl(1.0, -1, 11) - cyl(0.9, -2, 12))
    assert r.status == UNCHECKED


@pytest.mark.parametrize("bore, reach", [(0.9, 13), (0.9, 60)])
def test_blind_hollow_pin_is_not_a_solid_one(tmp_path, bore, reach):
    pin = cyl(1.0, -1, 11) - cyl(bore, -2, 10)
    wall = box(2, 6, -5, 5, 10, 60)
    assert removal(tmp_path, {**GOOD, "wall": wall}, pin=pin, tool_reach=reach).status != PASS


def test_square_tube_the_pin_ends_up_in(tmp_path):
    tube = box(-4, 4, -4, 4, 10, 45) - box(-1.005, 1.005, -1.005, 1.005, 9, 46)
    floor = box(-3, 3, -3, 3, -30, -29)
    r = removal(tmp_path, {**GOOD, "tube": tube, "floor": floor}, tool_reach=16.0)
    assert r.status != PASS


def test_guessed_hole_size_is_not_used_for_the_tool(tmp_path):
    assert removal(tmp_path, GOOD, [HOLES[0], hole("b", "low", 3, 0, source="estimated")]).status == UNCHECKED


def test_part_that_makes_the_tool_too_short_is_taken_off(tmp_path):
    r = removal(tmp_path, {**GOOD, "wall": box(5, 7, -3, 3, -60, 60)}, tool_reach=30.0)
    assert r.status == FAIL and "先拆 wall" in ways(r)["remove_first"] and "，，" not in r.summary


def test_two_bores_above_the_pin(tmp_path):
    arms = box(-10, 10, -10, 10, 14, 16) + box(-10, 10, -10, 10, 18, 20) + box(8, 10, -10, 10, 14, 20) - cyl(1.1, 13, 21)
    r = check(build(tmp_path, {"top": plate(7, 10), "low": plate(0, 3), "arms": arms},
                    [hole("p", "arms", 20, 18), hole("q", "arms", 16, 14), hole("a", "top", 10, 7), hole("b", "low", 3, 0)]))
    assert r["removal"].status == PASS


def test_collar_in_a_long_unlisted_bore(tmp_path):
    parts = {"top": plate(7, 10), "low": plate(0, 3), "tube": plate(10, 45, 4.1)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7), hole("b", "low", 3, 0)],
                    pin=cyl(1, -1, 11) + cyl(2, 11, 13), tool_reach=25.0))
    assert r["removal"].status == FAIL


@pytest.mark.parametrize("up", [True, False])
def test_pointed_end_has_to_leave_the_bore_too(tmp_path, up):
    parts = {"top": plate(7, 10), "low": plate(0, 3), "ring": plate(14, 30) if up else plate(-30, -5)}
    pin = (bd.Pos(0, 0, 0) * bd.Cone(0.5, 1, 2) + cyl(1, 1, 11)) if up else cyl(1, -1, 10) + bd.Pos(0, 0, 10.5) * bd.Cone(1, 0.5, 1)
    r = check(build(tmp_path, parts, HOLES, pin=pin, tool_reach=31.0 if up else 60.0))["removal"]
    assert r.details["direct"][0 if up else 1]["stroke_mm"] == pytest.approx(31.5 if up else 41.5)
    assert r.status == (FAIL if up else PASS)


@pytest.mark.parametrize("straight, want", [(True, PASS), (False, UNCHECKED)])
def test_tool_that_is_not_straight(tmp_path, straight, want):
    root = build(tmp_path, GOOD, HOLES)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["tools"]["rod"]["straight"] = straight
    f.write_text(json.dumps(d), encoding="utf-8")
    assert check(root)["removal"].status == want


def size(v, lo, hi):
    return {"value": v, "source": "drawing", "range": [lo, hi]}


def push(root, extra, reach=60.0, **tool):
    build(root, {**GOOD, **extra}, HOLES, tool_reach=reach)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["tools"]["rod"].update(tool)
    f.write_text(json.dumps(d), encoding="utf-8")
    return check(root)["removal"]


def both(x0, x1, a, b):
    """The same block over the top of the pin and under its other end."""
    return {"dn": box(x0, x1, -2, 2, -b, -a), "up": box(x0, x1, -2, 2, a + 10, b + 10)}


def tube(long_):
    return {"dn": plate(-long_, -1.5, 20), "up": plate(11.5, 10 + long_, 20)}


@pytest.mark.parametrize("x, want", [(6, UNCHECKED), (0, FAIL), (16, PASS)])
def test_a_part_further_out_than_the_tool(tmp_path, x, want):
    """The hand never gets there. Whether the handle passes it on the way in depends on the handle."""
    i = push(tmp_path, both(x, x + 2, 150, 155))
    assert i.status == want and ("从侧面拿进来没查" in i.summary) == (want == UNCHECKED)


@pytest.mark.parametrize("handle, x, want", [(18, 8.5, FAIL), (16, 8.5, UNCHECKED), (16, 14, PASS), (32, 14, FAIL)])
def test_beside_the_handle(tmp_path, handle, x, want):
    assert push(tmp_path, both(x, x + 3, 80, 85), handle_diameter=handle).status == want


def test_a_thick_handle_and_a_part_far_out(tmp_path):
    assert push(tmp_path, both(14, 16, 300, 305), handle_diameter=32).status == UNCHECKED


@pytest.mark.parametrize("handle", [{}, {"handle_diameter": 18}])
def test_a_tool_that_vanishes_in_the_bore(tmp_path, handle):
    """How long it has to be does not depend on how long it is."""
    said = [push(tmp_path / str(r), tube(200), reach=r, **handle) for r in (60, 133)]
    assert [i.status for i in said] == [FAIL, FAIL] and all("211.5" in i.summary for i in said)


def test_a_square_hole_far_out_that_the_pin_just_fits(tmp_path):
    ring = box(-9, 9, -9, 9, 150, 160) - box(-1.005, 1.005, -1.005, 1.005, 149, 161)
    assert push(tmp_path, {"ring": ring}).status == UNCHECKED


def test_what_a_range_or_a_guess_does_not_excuse(tmp_path):
    guess = {"value": 18, "source": "estimated"}
    assert push(tmp_path / "a", both(4, 8, 50, 55), reach=20, handle_diameter=size(18, 17.9, 18.1)).status == FAIL
    assert push(tmp_path / "b", both(-2, 2, 20, 25), handle_diameter=guess).status == FAIL
    assert push(tmp_path / "c", {}, handle_diameter=guess, diameter=2.6).status == FAIL
    i = push(tmp_path / "e", {}, handle_diameter=guess)
    assert i.status == UNCHECKED and "手柄多粗是估的" in i.summary and "没写手柄多粗" not in i.summary


@pytest.mark.parametrize("long_, neck, handle", [(130, 5, 18), (130, 5, None), (130, 9.5, 18), (100, 5, 18)])
def test_a_closed_can_around_all_of_it(tmp_path, long_, neck, handle):
    """Only small holes on the axis: no hand gets in, however much room there is inside."""
    can = cyl(33, -4 - long_, 14 + long_) - cyl(30, -1 - long_, 11 + long_) - cyl(neck, -9 - long_, 19 + long_)
    i = push(tmp_path, {"can": can}, **({"handle_diameter": handle} if handle else {}))
    assert i.status == FAIL, i.summary


def test_a_can_with_a_window(tmp_path):
    can = cyl(33, -134, 144) - cyl(30, -131, 141) - cyl(5, -139, 149) - box(20, 40, -25, 25, -60, 70)
    i = push(tmp_path, {"can": can})
    assert i.status == UNCHECKED and "从侧面拿进来没查" in i.summary


def cellar(depth, window=False, up=False):
    """The pin goes through the wall of a closed space, with a lid over its other end."""
    low = cyl(33, -4 - depth, 3) - cyl(30, -1 - depth, 0) - cyl(5, -10 - depth, -depth) - cyl(1.1, -1, 4)
    if window:
        low = low - box(20, 40, -25, 25, -60, -30)
    lid = box(-3, 3, -3, 3, 40, 41)
    if not up:
        return {"low": low, "lid": lid}
    top, lid = (bd.Pos(0, 0, 10) * bd.Rot(180, 0, 0) * s for s in (low, lid))
    return {"top": top, "lid": lid}


@pytest.mark.parametrize("up", [False, True])
@pytest.mark.parametrize("depth, window, handle, want", [(130, False, 18, FAIL), (130, False, None, FAIL), (130, True, 18, UNCHECKED), (100, False, 18, FAIL)])
def test_a_pin_through_the_wall_of_a_closed_space(tmp_path, up, depth, window, handle, want):
    """The gap around the pin is no way in for a hand."""
    i = push(tmp_path, cellar(depth, window, up), **({"handle_diameter": handle} if handle else {}))
    assert i.status == want, i.summary


@pytest.mark.parametrize("bore", [2.0, 2.2])
def test_an_open_bore_the_handle_sticks_out_of(tmp_path, bore):
    """However tightly the pin fits."""
    parts = {"top": plate(7, 45, 20) + plate(7, 10, bore), "low": plate(-35, 3, 20) + plate(0, 3, bore)}
    build(tmp_path, parts, [{**h, "diameter": {"value": bore, "source": "drawing"}, "fit": "tight" if bore == 2 else "slip"} for h in HOLES], tool_reach=20)
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["tools"]["rod"].update(handle_diameter=18, diameter=1.5)
    f.write_text(json.dumps(d), encoding="utf-8")
    i = check(tmp_path)["removal"]
    assert i.status == UNCHECKED and "手柄按尺寸放得下" in i.summary, i.summary
