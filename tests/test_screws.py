"""Screws: threads, brass inserts, holes nobody drew, washers, and screws that are too long."""
import hashlib
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import FAIL, LOW, PASS, UNCHECKED
from pac.engine import run_checks
from pac.package import PackageError, load

TIP = -1.0
SCREW = cyl(1.0, TIP, 10) + cyl(1.9, 10, 11.4)
PARTS = {"cover": plate(7, 10, 2.4), "base": plate(0, 3, 1.6)}


def holes(fit="thread", d=2.0, base=(3, 0)):
    return [hole("a", "cover", 10, 7, 2.4, "loose"), hole("b", "base", *base, d, fit)]


def screwed(root, parts=PARTS, wanted=None, change=None, models=None, **kw):
    """An M2 screw through a cover into a base; its tip comes 1 mm out of the base."""
    build(root, parts, wanted or holes(), **{"pin": SCREW, **kw})
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    for n, m in (models or {}).items():
        d["parts"][n].update(kind="bought", model=m)
    if change:
        change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return check(root)


def ahead(gap, x=0.0, half=3.0):
    return box(x - half, x + half, -3, 3, TIP - gap - 2, TIP - gap)


# threads and inserts

def test_screw_in_a_thread(tmp_path):
    r = screwed(tmp_path)
    assert {r[k].status for k in ("pin", "holes", "path", "fits", "press", "overrun")} == {PASS}
    assert "螺纹" in r["fits"].summary and r["overrun"].details["at_least"]
    assert r["removal"].status == r["head"].status == r["tool"].status == UNCHECKED and "拧出来" in r["removal"].summary


@pytest.mark.parametrize("drawn, ok", [(1.5, True), (2.0, True), (1.4, False), (2.1, False)])
@pytest.mark.usefixtures("alone")
def test_thread_is_drawn_between_its_core_and_its_size(tmp_path, drawn, ok):
    r = screwed(tmp_path, {**PARTS, "base": plate(0, 3, drawn)})
    assert r["holes"].status == (PASS if ok else FAIL)
    assert r["path"].status == (PASS if ok or drawn > 2 else r["path"].status)


@pytest.mark.usefixtures("alone")
def test_screw_that_does_not_belong_to_the_thread(tmp_path):
    """An M2 screw falls through an M2.5 thread, and an M2.5 one does not go into M2."""
    wide = screwed(tmp_path / "wide", {**PARTS, "base": plate(0, 3, 2.5)}, holes(d=2.5))
    assert wide["fits"].status == FAIL and wide["fits"].failure == "size_mismatch"
    thick = cyl(1.25, TIP, 10) + cyl(2.3, 10, 11.4)
    r = screwed(tmp_path / "thick", {"cover": plate(7, 10, 2.9), "base": PARTS["base"]},
                [hole("a", "cover", 10, 7, 2.9, "loose"), hole("b", "base", 3, 0, 2.0, "thread")], pin=thick, diameter={"value": 2.5, "source": "drawing"})
    assert r["fits"].status == FAIL and r["path"].status == FAIL


@pytest.mark.usefixtures("alone")
def test_thread_gives_way_only_in_its_own_hole(tmp_path):
    """Something else in the bore still stops the screw."""
    base = PARTS["base"] + cyl(0.8, 0, 0.5)
    assert screwed(tmp_path, {**PARTS, "base": base})["path"].status == FAIL


@pytest.mark.parametrize("d, want", [(3.8, "pass"), (3.5, "fail"), (4.1, "fail")])
def test_insert_melted_into_its_hole(tmp_path, d, want):
    """Up to 0.4 mm of plastic is pushed aside; more is too much, and nothing at all does not hold."""
    nut = cyl(2.0, 0, 3) - cyl(0.8, -1, 4)
    r = screwed(tmp_path, {"base": plate(0, 5, d)}, [hole("b", "base", 5, 0, d, "heat_set")], pin=nut, diameter={"value": 4.0, "source": "drawing"},
                insert={"axis": {"point": [0, 0, 5], "dir": [0, 0, -1]}})
    assert r["fits"].status == want and "overrun" not in r
    assert r["removal"].status == UNCHECKED
    if want == PASS:
        assert r["press"].status == PASS and r["path"].status == PASS and "热熔" in r["fits"].summary


# a hole nobody drew

def test_hole_that_is_not_in_the_model(tmp_path):
    """It is taken as it is said, never found right."""
    parts = {**PARTS, "base": box(-10, 10, -10, 10, -6, 3)}
    said = [holes()[0], holes(base=(3, -5))[1] | {"modelled": False}]
    r = screwed(tmp_path / "a", parts, said, models={"base": "envelope"})
    assert r["path"].status == PASS and r["overrun"].status == PASS and r["holes"].status == UNCHECKED and "没有东西可对" in r["holes"].summary
    drawn = screwed(tmp_path / "b", parts, [holes()[0], holes(base=(3, -5))[1]])
    assert drawn["holes"].status == FAIL


def test_hole_that_is_not_in_the_model_has_to_be_in_the_part(tmp_path):
    parts = {**PARTS, "base": box(-10, 10, -10, 10, 1.5, 3)}
    r = screwed(tmp_path, parts, [holes()[0], holes(base=(3, -5))[1] | {"modelled": False}], models={"base": "envelope"})
    assert r["holes"].status == FAIL and "不在这个件里面" in r["holes"].summary


def test_undrawn_bottom_at_the_tip_is_not_judged(tmp_path):
    """Whoever wrote the hole may only have written how deep the screw goes."""
    parts = {**PARTS, "base": box(-10, 10, -10, 10, -6, 3)}
    r = screwed(tmp_path, parts, [holes()[0], holes(base=(3, TIP))[1] | {"modelled": False}], models={"base": "envelope"})
    assert r["overrun"].status == UNCHECKED and "孔底" in r["overrun"].summary


# too long

@pytest.mark.parametrize("gap, want", [(0.0, FAIL), (0.5, FAIL), (0.95, FAIL), (1.05, PASS), (1.6, PASS)])
def test_room_ahead_of_the_tip(tmp_path, gap, want):
    i = screwed(tmp_path, {**PARTS, "x": ahead(gap)})["overrun"]
    assert i.status == want and i.details["room_mm"] == pytest.approx(gap, abs=0.02) and i.details["ahead"] == "x"
    if want == FAIL:
        assert (i.category, i.failure) == (LOW, "tip_too_close") and i.margin["short_by"] == pytest.approx(1 - gap, abs=0.02) and "x" in i.summary


def test_what_is_beside_the_axis_is_not_ahead(tmp_path):
    assert screwed(tmp_path, {**PARTS, "x": ahead(0.2, x=4.2)})["overrun"].details["at_least"]


def test_only_the_edge_of_the_tip_meets_it(tmp_path):
    assert screwed(tmp_path, {**PARTS, "x": ahead(0.4, x=3.9)})["overrun"].status == FAIL


def test_package_may_ask_for_more_or_less(tmp_path):
    parts = {**PARTS, "x": ahead(1.5)}
    more = screwed(tmp_path / "more", parts, change=lambda d: d.update(rules={"tip_min_gap": 2}))["overrun"]
    assert more.status == FAIL and more.evidence.limits[0]["source"] == "package"
    less = screwed(tmp_path / "less", {**PARTS, "x": ahead(0.5)}, change=lambda d: d.update(rules={"tip_min_gap": 0.6}))["overrun"]
    assert less.status == FAIL and less.evidence.limits[0]["looser_than_default"]


def test_screw_may_be_longer_than_drawn(tmp_path):
    """0.3 longer at most: 1.2 ahead of the tip may be 0.9."""
    long_ = {"value": 12.4, "source": "drawing", "range": [12.2, 12.7]}
    r = screwed(tmp_path / "a", {**PARTS, "x": ahead(1.2)}, length=long_)["overrun"]
    assert r.status == UNCHECKED and "量螺丝长度" in r.summary and r.details["longest_adds_mm"] == pytest.approx(0.3, abs=0.01)
    assert screwed(tmp_path / "b", {**PARTS, "x": ahead(1.4)}, length=long_)["overrun"].status == PASS
    assert screwed(tmp_path / "c", {**PARTS, "x": ahead(0.8)}, length=long_)["overrun"].status == FAIL


def test_guessed_length_decides_nothing(tmp_path):
    assert screwed(tmp_path, {**PARTS, "x": ahead(0.2)}, length={"value": 12.4, "source": "estimated"})["overrun"].status == UNCHECKED


def test_hull_ahead_counts_and_sketch_does_not(tmp_path):
    """The distance to a hull is what the exam asks for, and it is said; a sketch is no measure."""
    hull = screwed(tmp_path / "hull", {**PARTS, "x": ahead(0.5)}, models={"x": "envelope"})["overrun"]
    assert hull.status == FAIL and "按包络模型量" in hull.summary and hull.unknowns
    for gap in (0.5, 1.5):
        r = screwed(tmp_path / f"sketch{gap}", {**PARTS, "x": ahead(gap)}, models={"x": "schematic"})["overrun"]
        assert r.status == UNCHECKED and "对实物" in r.summary


def test_real_part_behind_a_sketch_is_still_found(tmp_path):
    r = screwed(tmp_path, {**PARTS, "s": ahead(0.2) & box(-3, 3, -3, 3, -1.6, -1.2), "x": ahead(0.7)}, models={"s": "schematic"})["overrun"]
    assert r.status == FAIL and r.details["ahead"] == "x"


BLIND = {**PARTS, "base": box(-10, 10, -10, 10, -4, 3) - cyl(0.8, TIP, 4)}


def test_screw_that_stands_on_the_bottom(tmp_path):
    r = screwed(tmp_path / "a", BLIND, holes(base=(3, TIP)))["overrun"]
    assert (r.status, r.failure, r.category) == (FAIL, "bottoms_out", "cannot_assemble")
    near = {**PARTS, "base": box(-10, 10, -10, 10, -4, 3) - cyl(0.8, TIP - 0.2, 4)}
    assert screwed(tmp_path / "b", near, holes(base=(3, TIP - 0.2)))["overrun"].status == PASS          # close to its own bottom is no harm
    long_ = {"value": 12.4, "source": "drawing", "range": [12.2, 12.7]}
    assert screwed(tmp_path / "c", near, holes(base=(3, TIP - 0.2)), length=long_)["overrun"].status == UNCHECKED


@pytest.mark.usefixtures("alone")
def test_a_screw_too_thick_for_its_hole_does_not_stand_on_the_bottom(tmp_path):
    """The screw is 2 wide. Self-tapping gives way by 0.7: into 1.2 it does not go, and the hole is open at the other end."""
    def at(size, low=-5):
        return {**PARTS, "base": box(-10, 10, -10, 10, -4, 3) - cyl(size / 2, low, 4)}
    r = screwed(tmp_path / "through", at(1.2), holes("self_tap", 1.2, (3, -4)))
    assert r["overrun"].status == UNCHECKED and "孔壁" in r["overrun"].summary and "底了" not in r["overrun"].summary
    assert r["fits"].status == r["press"].status == FAIL and "比孔粗 0.80 mm" in r["press"].summary and "最多粗 0.70 mm" in r["press"].summary and "拧不进" in r["fits"].summary
    # as thick as it may be, right through; and with a real bottom under the tip
    r = screwed(tmp_path / "fits", at(1.4), holes("self_tap", 1.4, (3, -4)))
    assert r["overrun"].status == r["fits"].status == PASS
    r = screwed(tmp_path / "bottom", at(1.4, TIP), holes("self_tap", 1.4, (3, TIP)))
    assert r["overrun"].failure == "bottoms_out"
    # too thick, and on the bottom as well: both are so
    r = screwed(tmp_path / "both", at(1.2, TIP), holes("self_tap", 1.2, (3, TIP)))
    assert r["overrun"].failure == "bottoms_out" and r["press"].status == FAIL


# washers

def with_washer(root, ring, **kw):
    """The cover is 1 mm lower: there is room for a washer under the head."""
    parts = {"cover": plate(6, 9, 2.4), "base": PARTS["base"], "ring": ring, **kw.pop("more", {})}

    def change(d):
        d["steps"][0]["installed"].remove("ring")
        d["steps"][1]["with"] = ["ring"]
    return screwed(root, parts, [hole("a", "cover", 9, 6, 2.4, "loose"), holes()[1]], change, **kw)


def ring(z0=9, z1=10, d=2.2, x=0.0, outer=2.5):
    return cyl(outer, z0, z1, x) - cyl(d / 2, z0 - 1, z1 + 1, x)


def test_washer_under_the_head(tmp_path):
    r = with_washer(tmp_path, ring())
    assert r["pin"].status == r["path"].status == PASS


@pytest.mark.parametrize("washer, word", [(ring(x=0.3), "轴线"), (ring(d=1.8), "比螺丝细"), (ring(2, 3, outer=2.5), "不在螺丝头和第一层孔之间"), (cyl(2.5, 9, 10, 0), "和 螺丝 重叠"), (ring(d=3.9), "套不住")])
def test_washer_that_does_not_sit_there(tmp_path, washer, word):
    r = with_washer(tmp_path, washer)["pin"]
    assert r.status == FAIL and word in r.summary
    assert r.failure == ("pin_mismatch" if word == "不在螺丝头和第一层孔之间" else "washer_misfit")       # drawn elsewhere, or no good at all


@pytest.mark.usefixtures("as_drawn")
def test_washer_that_does_not_fit_beside_something(tmp_path):
    r = with_washer(tmp_path, ring(), more={"rib": box(2.3, 6, -3, 3, 9, 12)})["path"]
    assert r.status == FAIL and "ring 放不到位" in r.summary and r.details["first_contact"]["of"] == "ring"


def test_changed_washer_file_is_not_judged(tmp_path):
    root = tmp_path / "p"
    with_washer(root, ring())
    bd.export_step(ring(x=1), str(root / "ring.step"))
    assert hashlib.sha256((root / "ring.step").read_bytes()).hexdigest() not in (root / "assembly.json").read_text(encoding="utf-8")
    r = check(root)
    assert r["pin"].status == UNCHECKED and r["path"].status == UNCHECKED


def test_washers_of_one_screw_are_not_in_each_other(tmp_path):
    def both(d):
        d["steps"][0]["installed"] = [n for n in d["steps"][0]["installed"] if n != "two"]
        d["steps"][1]["with"] = ["ring", "two"]
    for name, rings, want in (("same", (ring(9, 10), ring(9, 10)), FAIL), ("stacked", (ring(9, 9.5), ring(9.5, 10)), PASS)):
        root = tmp_path / name
        with_washer(root, rings[0], more={"two": rings[1]})
        f = root / "assembly.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        both(d)
        f.write_text(json.dumps(d), encoding="utf-8")
        r = check(root)
        assert r["pin"].status == want and (want == PASS or "重叠" in r["pin"].summary)


def test_washer_that_is_not_drawn_closely_leaves_it_open(tmp_path):
    assert with_washer(tmp_path, ring(), models={"ring": "schematic"})["not_yet"].status == UNCHECKED


def test_split_washer_is_not_judged(tmp_path):
    r = with_washer(tmp_path, ring() - box(0, 3, -0.3, 0.3, 8, 11))["pin"]
    assert r.status == UNCHECKED and "整圈" in r.summary


@pytest.mark.parametrize("z", [12.0, 12.15, 12.3, 12.37])
def test_thin_washer_does_not_jump_over_a_thin_lip(tmp_path, z):
    lip = plate(z, z + 0.1, 4.4, half=3)
    assert with_washer(tmp_path, ring(9.7, 10), more={"lip": lip})["path"].status == FAIL


@pytest.mark.parametrize("change", [["ring", "ring"], ["ring", "pin"]])
def test_part_that_is_listed_twice(tmp_path, change):
    with_washer(tmp_path, ring())
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["steps"][1]["with"] = change
    f.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(PackageError, match="twice"):
        load(tmp_path)


SHOULDER = cyl(1.0, TIP, 5) + cyl(1.5, 5, 10) + cyl(2.5, 10, 11.4)
DOG = cyl(0.6, TIP, 0) + cyl(1.0, 0, 10) + cyl(1.9, 10, 11.4)


def test_washer_of_a_screw_with_a_shoulder_or_a_thin_tip(tmp_path):
    for name, screw, d in (("shoulder", SHOULDER, 3.2), ("dog", DOG, 2.2)):
        r = with_washer(tmp_path / name, ring(d=d, outer=3), pin=screw)["pin"]
        assert r.status == PASS, r.summary


def test_shoulder_behind_a_thin_tip_counts(tmp_path):
    near = box(0.8, 4, -3, 3, -2, -0.4)          # beside the thin tip, 0.4 below the full thread
    r = screwed(tmp_path, {**PARTS, "x": near}, pin=DOG)["overrun"]
    assert r.status == FAIL and r.details["ahead"] == "x"


def test_sketch_beside_the_way_of_the_tip(tmp_path):
    near = box(1.3, 4, -3, 3, TIP - 2, TIP - 0.2)
    assert screwed(tmp_path / "exact", {**PARTS, "x": near})["overrun"].status == PASS
    assert screwed(tmp_path / "sketch", {**PARTS, "x": near}, models={"x": "schematic"})["overrun"].status == UNCHECKED


def test_bore_that_goes_on_below_its_thread(tmp_path):
    parts = {**PARTS, "base": plate(-3, 3, 1.6)}
    r = screwed(tmp_path / "a", parts, holes(base=(3, 1)))["fits"]
    assert r.status == UNCHECKED and "没攻螺纹" in r.summary
    assert screwed(tmp_path / "b", parts, holes(base=(3, -3)))["fits"].status == PASS


@pytest.mark.parametrize("rib, want", [(None, PASS), (2.2, UNCHECKED), (3.2, PASS)])
def test_sketch_with_the_hole_may_still_be_close_to_the_head(tmp_path, rib, want):
    """How close its hole comes is said. How close the rest of it comes is not."""
    base = PARTS["base"] if rib is None else PARTS["base"] + box(rib, 12, -3, 3, 10.2, 12) + box(10.5, 12, -3, 3, 2, 12)
    r = screwed(tmp_path, {**PARTS, "base": base}, [holes()[0], holes()[1] | {"modelled": False}], models={"base": "schematic"})
    assert r["path"].status == want, r["path"].summary


def test_hull_over_the_mouth_of_a_hole_nobody_drew(tmp_path):
    parts = {**PARTS, "base": box(-10, 10, -10, 10, -6, 6)}
    r = screwed(tmp_path, parts, [holes()[0], holes(base=(3, -5))[1] | {"modelled": False}], models={"base": "envelope"})
    assert r["path"].status == UNCHECKED


def test_sketch_that_is_a_little_thin_for_its_hole(tmp_path):
    parts = {**PARTS, "base": box(-10, 10, -10, 10, 0.5, 3)}
    said = [holes()[0], holes(base=(3, 0))[1] | {"modelled": False}]
    assert screwed(tmp_path / "a", parts, said, models={"base": "schematic"})["holes"].status == UNCHECKED
    assert screwed(tmp_path / "b", parts, said, models={"base": "envelope"})["holes"].status == FAIL


def test_held_nut_only_has_to_stand_on_the_axis(tmp_path):
    parts = {"cover": PARTS["cover"], "tray": box(-10, 10, -10, 10, -4, 3) - box(-3.01, 3.01, -3.01, 3.01, 0, 4) - cyl(1.5, -5, 1),
             "nut": box(-3, 3, -3, 3, 0, 3) - cyl(0.8, -1, 4)}
    before = [{"id": "5", "action": "place", "part": "nut"}, {"id": "6", "action": "hold", "part": "nut", "for_holes": ["b"]}]
    said = [holes()[0], hole("b", "nut", 3, 0, 2.0, "thread")]
    build(tmp_path, parts, said, before=before, pin=SCREW, insert={"aligned_by": "6"})
    f = tmp_path / "assembly.json"
    f.write_text(f.read_text(encoding="utf-8").replace("pac.assembly/1", "pac.assembly/2"), encoding="utf-8")
    assert {i.id: i.status for i in run_checks(load(tmp_path))}["6.locating"] == PASS


def test_limit_of_an_insert_that_is_too_wide_for_its_hole(tmp_path):
    parts = {**PARTS, "base": plate(0, 3, 1.2)}
    r = screwed(tmp_path, parts, holes("heat_set", 1.2))["press"]
    assert r.status == FAIL and r.evidence.limits[0]["key"].startswith("heat_set_max_interference")


def test_shoulder_that_sits_on_a_part_is_no_tip(tmp_path):
    pin = cyl(1.0, TIP, 5) + cyl(1.5, 5, 10) + cyl(2.5, 10, 11.4)
    parts = {"arm": plate(5.1, 9.9, 3.2), "base": plate(0, 5, 1.6)}
    said = [hole("a", "arm", 9.9, 5.1, 3.2, "loose"), hole("b", "base", 5, 0, 2.0, "thread")]
    assert screwed(tmp_path / "a", parts, said, pin=pin)["overrun"].status == PASS
    assert screwed(tmp_path / "b", {**parts, "x": ahead(0.4)}, said, pin=pin)["overrun"].status == FAIL


def test_washer_that_falls_into_the_first_hole(tmp_path):
    parts = {"cover": plate(6, 9, 5.4)}
    r = with_washer(tmp_path, ring(), more=parts)
    assert r["pin"].status == FAIL and "掉进孔里" in r["pin"].summary


def test_thread_that_starts_deeper_than_its_bore(tmp_path):
    assert screwed(tmp_path, wanted=holes(base=(1, 0)))["fits"].status == UNCHECKED


def test_tool_that_is_named_is_never_passed_over(tmp_path):
    def change(d):
        d["steps"][1]["tool"] = "rod"
    r = screwed(tmp_path, wanted=[holes()[0], holes("loose", 2.4)[1]], parts={**PARTS, "base": plate(0, 3, 2.4)}, change=change)
    assert "tool" in r and "overrun" not in r
