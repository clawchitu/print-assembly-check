"""Finding the holes, shafts and flat faces of a part (docs/features-format.md)."""
import copy
import json
import math
import re
import time
from pathlib import Path

import build123d as bd
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

from pac import geom
from pac.cli import main
from pac.features import DOUBTS, SCHEMA, SKIPPED, features, find
from pac.package import load
from synth import box, cyl

ROOT = Path(__file__).parent.parent
ARMS = ["walle_arm_new", "walle_arm_old", "walle_step14"]


def of(shape, kind):
    return [f for f in find(shape)["features"] if f["kind"] == kind]


def codes(f):
    return [d["code"] for d in f["doubts"]]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def mine(hole, found):
    """The hole that was found where one is declared: on its axis, and over nearly all of its length."""
    a, b = hole.start, hole.end
    length = math.dist(a, b)
    d = [(q - p) / length for p, q in zip(a, b)]
    out = []
    for f in found:
        if f["kind"] != "hole" or abs(dot(d, f["axis"]["dir"])) < 1 - 1e-9:
            continue
        w = [q - p for p, q in zip(a, f["axis"]["point"])]
        off = math.sqrt(max(0.0, dot(w, w) - dot(w, d) ** 2))
        lo, hi = sorted(dot([q - p for p, q in zip(a, e["mouth"])], d) for e in f["ends"])
        if off <= 0.01 and min(hi, length) - max(lo, 0) >= length - 0.06:
            out.append(f)
    return out


@pytest.mark.parametrize("arm", ARMS)
def test_every_drawn_hole_of_the_arm_is_found(arm):
    """What was written by hand is found again: in its place, all of its length, its diameter within 0.01 mm. Not those with
    `modelled: false`: they are not in the STEP file."""
    pkg = load(ROOT / "fixtures" / arm)
    drawn = [h for h in pkg.holes.values() if h.modelled]
    assert len(drawn) == {"walle_arm_new": 92, "walle_arm_old": 89, "walle_step14": 3}[arm]
    found = {n: features(pkg.root / pkg.parts[n].file)["features"] for n in {h.part for h in drawn}}
    for h in drawn:
        # an insert says M3; "模型画的是小径 2.5"
        d = 2.5 if h.fit == "thread" else h.diameter.value
        hits = [f for f in mine(h, found[h.part]) if abs(f["drawn_diameter"] - d) <= 0.01]
        assert len(hits) == 1, (h.id, hits)
        assert hits[0]["certain"], (h.id, hits[0]["doubts"])
        assert hits[0]["nominal_diameter"] is None


def test_each_part_of_the_arm_takes_less_than_two_seconds():
    pkg = load(ROOT / "fixtures" / "walle_arm_new")
    for name in ("upper_arm", "forearm", "palm", "bracket", "link_a_r"):       # the slowest ones
        took = []
        for _ in range(3):                      # other tests run beside it
            geom._FAULTS.clear()                # as for a file that was never read
            t = time.perf_counter()
            features(pkg.root / pkg.parts[name].file)
            took.append(time.perf_counter() - t)
            if took[-1] < 2:
                break
        assert min(took) < 2, (name, took)


def test_a_counterbore_and_its_hole():
    part = box(-10, 10, -10, 10, 0, 10) - cyl(2.2, 4, 11) - cyl(1.2, -1, 11)
    r = find(part)
    big, small = [f for f in r["features"] if f["kind"] == "hole"]
    assert big["axis"] == {"point": [0, 0, 10], "dir": [0, 0, -1]} and not big["either_way"]
    assert [e["kind"] for e in big["ends"]] == ["open", "narrows"]
    assert (big["drawn_diameter"], big["length"]) == (pytest.approx(4.4), pytest.approx(6))
    assert [e["kind"] for e in small["ends"]] == ["open", "open"] and small["either_way"]
    assert big["line"] == small["line"] and r["lines"][0]["features"] == [big["id"], small["id"]]
    assert big["certain"] and small["certain"]


def test_a_blind_hole_goes_in_at_its_open_end_whatever_way_it_looks():
    for up in (1, -1):
        part = box(-10, 10, -10, 10, -5, 5) - (cyl(1, 0, 9) if up > 0 else cyl(1, -9, 0))
        h, = of(part, "hole")
        assert h["axis"]["dir"] == [0, 0, -up] and h["axis"]["point"] == pytest.approx([0, 0, 5 * up])
        assert [e["kind"] for e in h["ends"]] == ["open", "bottom"] and not h["either_way"]


def test_the_tip_of_a_drill_is_a_bottom_and_a_countersink_is_a_chamfer():
    tip = bd.Pos(0, 0, 1) * bd.Rot(180, 0, 0) * bd.Cone(1, 0, 1)
    sink = bd.Pos(0, 0, 9.5) * bd.Cone(1, 2, 1)
    h, = of(box(-10, 10, -10, 10, 0, 10) - cyl(1, 1.5, 12) - tip - sink, "hole")
    top, bottom = h["ends"]
    assert top["kind"] == "open" and top["chamfer"] == {"diameter": pytest.approx(4), "depth": pytest.approx(1)}
    assert top["at"] == pytest.approx([0, 0, 9]) and top["mouth"] == pytest.approx([0, 0, 10])
    assert bottom["kind"] == "bottom" and bottom["chamfer"] is None
    assert h["certain"]


def test_a_screw_points_from_its_head_to_its_tip():
    screw = cyl(2.5, 0, 3) + cyl(1.5, 3, 13)
    head, shank = of(screw, "shaft")
    assert shank["drawn_diameter"] == pytest.approx(3) and shank["axis"]["dir"] == [0, 0, 1]
    assert [e["kind"] for e in shank["ends"]] == ["shoulder", "open"] and not shank["either_way"]
    assert head["drawn_diameter"] == pytest.approx(5)


def rounded(shape, z, r, by):
    return bd.fillet([e for e in shape.edges().filter_by(bd.GeomType.CIRCLE) if abs(e.arc_center.Z - z) < 1e-6 and abs(e.radius - r) < 1e-6], by)


BLOCK = box(-10, 10, -10, 10, 0, 10)


@pytest.mark.parametrize("part,inner", [
    (rounded(BLOCK - cyl(2, -1, 5), 5, 2, 0.5), "bottom"),                              # a rounded bottom
    (BLOCK - cyl(2, -1, 5) - bd.Pos(0, 0, 5) * bd.Sphere(2), "bottom"),                 # the end of a ball cutter
    (BLOCK - cyl(2, -1, 6) - cyl(2.5, 6, 8), "open"),                                   # a relief at the bottom
    (bd.Compound(children=[*(BLOCK - cyl(2, -1, 11)).solids(), *box(-10, 10, -10, 10, 10, 12).solids()]), "bottom"),     # a lid
])
def test_a_hole_that_is_closed_on_one_side_goes_in_at_the_other(part, inner):
    h = min(of(part, "hole"), key=lambda f: f["drawn_diameter"])
    assert h["axis"]["dir"] == [0, 0, 1] and h["axis"]["point"] == pytest.approx([0, 0, 0]) and not h["either_way"] and h["certain"]
    assert [e["kind"] for e in h["ends"]] == ["open", inner]


@pytest.mark.parametrize("part,head", [
    (rounded(cyl(3, 0, 3) + cyl(1.5, 3, 13), 3, 1.5, 0.2), "shoulder"),                 # rounded under the head
    (cyl(4, 0, 3) + cyl(1.2, 3, 4) + cyl(1.5, 4, 13), "open"),                          # a relief under the head
    (bd.Compound(children=[*box(-10, 10, -10, 10, 0, 3).solids(), *cyl(1.5, 3, 13).solids()]), "shoulder"),     # a stud on a plate
])
def test_a_shank_points_away_from_what_is_thicker(part, head):
    s = next(f for f in of(part, "shaft") if abs(f["drawn_diameter"] - 3) < 1e-9)
    assert s["axis"]["dir"] == [0, 0, 1] and not s["either_way"] and s["certain"]
    assert [e["kind"] for e in s["ends"]] == [head, "open"]


@pytest.mark.parametrize("part", [BLOCK + cyl(3, 10, 20) + box(-10, 0, -10, 10, 10, 19), cyl(3, 0, 20) + box(0, 15, -1.5, 1.5, 5, 15),
                                  BLOCK + cyl(3, 10, 20) + box(-5, 5, -0.2, 0.2, 10, 11)])      # small ribs at the foot
def test_a_shaft_that_is_fused_to_something_is_not_certain(part):
    s = max(of(part, "shaft"), key=lambda f: f["length"])
    assert s["drawn_diameter"] == pytest.approx(6) and codes(s) == ["attached"]


def cone(r0, r1, z0, z1):
    return bd.Pos(0, 0, (z0 + z1) / 2) * bd.Cone(r0, r1, z1 - z0)


@pytest.mark.parametrize("part,kind", [
    (BLOCK - cyl(2, -1, 5) - cone(2, 3, 5, 6), "hole"),                                 # it widens inside, and ends
    (BLOCK - cyl(1.6, -1, 4) - box(-3, 20, -3, 3, 4, 7), "hole"),                       # a slot for a nut
    (cyl(4, 0, 3) + cone(1.5, 1, 3, 3.5) + cone(1, 1.5, 3.5, 4) + cyl(1.5, 4, 13), "shaft"),   # a V under the head
    (bd.Compound(children=[*(BLOCK - cyl(2, -1, 11)).solids(), *box(-10, 10, -10, 10, 10.03, 12).solids()]), "hole"),     # a lid, not quite on
])
def test_a_way_that_ends_inside_is_not_free(part, kind):
    f = min(of(part, kind), key=lambda f: f["drawn_diameter"])
    assert f["axis"]["dir"] == [0, 0, 1] and not f["either_way"] and f["certain"]


@pytest.mark.parametrize("plate", [BLOCK, BLOCK - cyl(3, -1, 11), BLOCK - cyl(3.1, -1, 11)])
def test_a_pin_inside_another_solid_is_not_certain(plate):
    s, = of(bd.Compound(children=[*plate.solids(), *cyl(3, -5, 15).solids()]), "shaft")
    assert codes(s) == ["beside_another"]


@pytest.mark.parametrize("r,thick", [(0.05, 10), (3, 0.015)])
def test_a_very_thin_pin_or_plate_is_looked_at_too(r, thick):
    part = bd.Compound(children=[*box(-10, 10, -10, 10, 0, 10).solids(), *cyl(r, 10 - thick, 10).solids()])
    s, = of(part, "shaft")
    assert "beside_another" in codes(s)


@pytest.mark.parametrize("r,hole", [(1, 1.1), (1, 1.2), (1.5, 1.7), (3, 3.1), (4, 4.5), (5, 5.5), (6, 6.75), (2, 9)])       # M8 in 9, M10 in 11 ...
def test_a_pin_in_a_clearance_hole_is_not_certain(r, hole):
    s, = of(bd.Compound(children=[*(BLOCK - cyl(hole, -1, 11)).solids(), *cyl(r, -5, 15).solids()]), "shaft")
    assert codes(s) == ["beside_another"]


@pytest.mark.parametrize("top", [10, 15])
def test_a_pin_in_a_plate_with_a_boss_of_its_size_is_not_certain(top):
    part = bd.Compound(children=[*(BLOCK + cyl(3, 10, 15)).solids(), *cyl(3, -5, top).solids()])
    s, = of(part, "shaft")
    assert codes(s) == ["beside_another"]


def test_a_shaft_in_a_file_of_several_solids_can_be_certain():
    s, = of(bd.Compound(children=[*BLOCK.solids(), *cyl(3, 0, 10, 20).solids()]), "shaft")
    assert s["certain"]


@pytest.mark.parametrize("part", [
    cyl(4, 0, 3) + cyl(2, 3, 6) + cyl(1.5, 6, 10) + cyl(4, 10, 12),
    cyl(4, 0, 3) + cyl(1.5, 3, 7) + cyl(2, 7, 10) + cyl(1.5, 10, 14) + cyl(4, 14, 17),
    cyl(5, 0, 3) + cyl(2, 3, 10) + bd.Pos(0, 0, 13) * bd.Sphere(4),                                 # a ball
    cyl(5, 0, 3) + cyl(2, 3, 10) + cyl(1.5, 10, 14) + bd.Pos(0, 0, 17) * bd.Sphere(4),
    cyl(5, 0, 3) + cyl(2, 3, 10) + box(-1.7, 1.7, -1.7, 1.7, 10, 13),                               # only its corners are further out
    cyl(5, 0, 3) + cyl(2, 3, 10) + cyl(2.5, 10, 13, 1.5),
    cyl(5, 0, 3) + cyl(2, 3, 10) + box(-6, 6, -1, 1, 10, 12),
])
def test_a_neck_between_two_collars_is_closed(part):
    f, = [f for f in of(part, "shaft") if f["drawn_diameter"] == pytest.approx(4)]
    assert codes(f) == ["closed"]


def test_a_small_lug_beside_a_big_shaft_is_seen():
    part = cyl(55, 0, 3) + cyl(50, 3, 20) + cyl(49, 20, 30) + box(48, 55, -0.5, 0.5, 25, 27)
    f, = [f for f in of(part, "shaft") if f["drawn_diameter"] == pytest.approx(100)]
    assert codes(f) == ["closed"]


@pytest.mark.parametrize("part,kind", [
    (BLOCK - cyl(2, 2, 5) - cyl(4, 5, 8), "hole"),                                                 # a hollow with a step
    (cyl(4, 0, 3) + cyl(1.5, 3, 4) + cyl(2, 4, 7) + cyl(1.5, 7, 8) + cyl(4, 8, 10), "shaft"),      # between two collars
    (cyl(4, 0, 3) + cyl(2, 3, 6) + cyl(1.5, 6, 7) + cyl(4, 7, 9), "shaft"),                        # a relief on one side only
])
def test_shut_in_behind_a_wider_room_is_closed(part, kind):
    f, = [f for f in of(part, kind) if f["drawn_diameter"] == pytest.approx(4)]
    assert codes(f) == ["closed"]


def test_a_hole_inside_a_fork_is_not_closed():
    fork = box(-10, 10, -10, 10, 0, 30) - box(-20, 5, -20, 20, 6, 24) - cyl(1, 2, 7)
    h, = of(fork, "hole")
    assert h["certain"] and h["axis"]["dir"] == [0, 0, -1] and not h["either_way"]


def test_a_collar_that_is_hardly_thicker_is_seen():
    s = next(f for f in of(cyl(10.09, 0, 9) + cyl(9.5, 9, 10) + cyl(10, 10, 20), "shaft") if f["drawn_diameter"] == pytest.approx(20))
    assert s["axis"]["dir"] == [0, 0, 1] and not s["either_way"]


def test_a_narrow_gap_still_makes_two_holes():
    holes = of(BLOCK - cyl(1, -1, 11) - box(-20, 5, -20, 20, 4, 4.04), "hole")
    assert sorted(h["length"] for h in holes) == pytest.approx([4, 5.96])


def test_a_hollow_and_a_neck_are_closed():
    assert codes(of(BLOCK - cyl(2, 3, 6), "hole")[0]) == ["closed"]
    neck = min(of(cyl(3, 0, 3) + cyl(2, 3, 6) + cyl(3, 6, 9), "shaft"), key=lambda f: f["drawn_diameter"])
    assert codes(neck) == ["closed"]


def test_a_rounded_mouth_counts_like_a_chamfer():
    h, = of(rounded(BLOCK - cyl(2, -1, 11), 10, 2, 0.5), "hole")
    top = max(h["ends"], key=lambda e: e["mouth"][2])
    assert top["mouth"][2] == pytest.approx(10) and top["at"][2] == pytest.approx(9.5)
    assert top["chamfer"] == {"diameter": pytest.approx(5), "depth": pytest.approx(0.5)}


def test_the_same_solid_twice_does_not_hide_a_slot():
    part = BLOCK - cyl(2, -1, 11) - box(0, 20, -0.8, 0.8, 5, 11)
    both = bd.Compound(children=[*part.solids(), *copy.deepcopy(part).solids()])
    assert all("wall_missing" in codes(h) for h in of(both, "hole"))


def test_the_ends_of_a_thin_disc():
    s, = of(cyl(5, 0, 0.04), "shaft")
    assert [e["kind"] for e in s["ends"]] == ["open", "open"]


def test_a_pin_can_go_either_way_and_need_not_be_turned():
    r = find(whole := geom.load_step(ROOT / "fixtures/walle_step14/pin_al.step"))
    pin, = [f for f in r["features"] if f["kind"] == "shaft"]
    assert pin["either_way"] and pin["certain"] and r["lines"][0]["turned_part"]
    flat = whole - bd.Pos(*pin["axis"]["point"]) * bd.Pos(5, 0, 0) * bd.Box(8.6, 20, 40)
    r = find(flat)
    assert not any(line["turned_part"] for line in r["lines"])


def test_a_square_end_is_not_a_turned_part():
    part = cyl(2, 0, 10) + box(-3, 3, -3, 3, 10, 12)
    assert [line["turned_part"] for line in find(part)["lines"]] == [False]


def test_a_wall_in_two_halves_is_one_hole():
    part = box(-10, 0, -10, 10, 0, 5) - cyl(2, -1, 6)
    other = box(0, 10, -10, 10, 0, 5) - cyl(2, -1, 6)
    both = bd.Compound(children=[*part.solids(), *other.solids()])
    h, = of(both, "hole")
    assert h["round_deg"] == 360 and h["certain"] and len(h["faces"]) == 2


def test_two_walls_with_a_gap_between_are_two_holes_on_one_line():
    part = box(-10, 10, -10, 10, 0, 10) - cyl(1, -1, 11) - box(-20, 5, -20, 20, 4, 6)
    r = find(part)
    holes = [f for f in r["features"] if f["kind"] == "hole"]
    assert sorted(h["length"] for h in holes) == pytest.approx([4, 4]) and len({h["line"] for h in holes}) == 1


def test_the_ends_of_a_slot_are_not_certain_and_rounded_edges_are_only_counted():
    slot = box(-3, 3, -2, 2, -1, 6) + cyl(2, -1, 6, 3) + cyl(2, -1, 6, -3)
    r = find(bd.fillet(box(-10, 10, -10, 10, 0, 5).edges().filter_by(bd.Axis.Z), 2) - slot)
    ends = [f for f in r["features"] if f["kind"] in ("hole", "shaft")]
    assert [f["round_deg"] for f in ends] == pytest.approx([180, 180]) and all(codes(f) == ["part_round"] and not f["certain"] for f in ends)
    assert {s["code"]: s["count"] for s in r["skipped"]} == {"small_arc": 4}


def test_a_wall_with_a_slot_in_it_is_not_certain():
    h, = of(box(-10, 10, -10, 10, 0, 10) - cyl(2, -1, 11) - box(0, 20, -0.8, 0.8, 5, 11), "hole")
    assert codes(h) == ["wall_missing"] and not h["certain"]
    assert h["length"] == pytest.approx(10)


def test_a_flat_on_a_shaft_is_not_certain():
    f, = of(cyl(2, 0, 10) - box(1.4, 5, -5, 5, 2, 20), "shaft")
    assert not f["certain"]


def test_a_hole_with_something_in_it_is_not_certain():
    plate = box(-10, 10, -10, 10, 0, 10) - cyl(1, -1, 11)
    assert codes(of(plate, "hole")[0]) == []
    filled = bd.Compound(children=[*plate.solids(), *cyl(0.8, 2, 3).solids()])
    assert codes(of(filled, "hole")[0]) == ["filled"]


def test_the_ends_of_a_hole_in_a_slanted_face_are_exact():
    h, = of(box(-10, 10, -10, 10, -2.5, 2.5) - bd.Rot(20, 0, 0) * cyl(2, -20, 20), "hole")
    a = math.radians(20)
    assert h["length"] == pytest.approx(5 / math.cos(a) + 4 * math.tan(a), abs=1e-6)
    assert [e["kind"] for e in h["ends"]] == ["open", "open"] and codes(h) == ["wall_missing"]


def test_places_are_exact_and_the_part_can_lie_anywhere():
    move = bd.Location((12.345678901, -7.1, 3.3), (31, 47, 11))
    h, = of(move * (box(-10, 10, -10, 10, 0, 10) - cyl(1.05, 3, 11, 2.5)), "hole")
    want = move * bd.Location((2.5, 0, 10))
    assert math.dist(h["axis"]["point"], tuple(want.position)) < 1e-9
    down = (move * bd.Location((2.5, 0, 9))).position - want.position
    assert math.dist(h["axis"]["dir"], tuple(down)) < 1e-9
    assert h["drawn_diameter"] == pytest.approx(2.1, abs=1e-9) and h["length"] == pytest.approx(7, abs=1e-9)


def test_flat_faces_look_outwards():
    planes = of(box(-1, 1, -2, 2, -3, 3), "plane")
    assert len(planes) == 6 and planes[0]["area"] == pytest.approx(24)
    for p in planes:
        assert dot(p["point"], p["normal"]) > 0.9 and math.hypot(*p["normal"]) == pytest.approx(1)


def test_a_free_form_cylinder_is_listed_with_a_doubt():
    solid, = (box(-10, 10, -10, 10, 0, 5) - cyl(2, -1, 6)).solids()
    part = bd.Solid(BRepBuilderAPI_NurbsConvert(solid.wrapped, True).Shape())
    r = find(part)
    h, = [f for f in r["features"] if f["kind"] == "hole"]
    assert codes(h) == ["free_form"] and not h["certain"]
    assert h["drawn_diameter"] == pytest.approx(4, abs=1e-3) and h["length"] == pytest.approx(5)
    assert all(codes(p) == ["free_form"] for p in r["features"] if p["kind"] == "plane")


def test_an_elliptic_hole_is_counted_and_not_called_a_hole():
    part = box(-10, 10, -10, 10, 0, 5) - bd.extrude(bd.Ellipse(3, 2), 5)
    r = find(part)
    assert not [f for f in r["features"] if f["kind"] == "hole"]
    assert {s["code"]: s["count"] for s in r["skipped"]} == {"free_form": 1}


def test_the_command(capfd, tmp_path):
    file = ROOT / "fixtures/walle_step14/pin_al.step"
    assert main(["features", str(file)]) == 0
    out = json.loads(capfd.readouterr().out)
    assert out["schema"] == SCHEMA and out["sha256"] == geom.digest(file)
    bad = tmp_path / "bad.step"
    bad.write_text("nothing")
    assert main(["features", str(bad)]) == 3
    said = capfd.readouterr()
    assert said.out == "" and "输入有问题" in said.err


def test_the_document_names_every_field_and_code():
    text = re.sub(r"```.*?```", "", (ROOT / "docs/features-format.md").read_text(encoding="utf-8"), flags=re.S)
    named = set(re.findall(r"[a-z_0-9]+", " ".join(re.findall(r"`([^`]+)`", text))))

    def keys(x):
        if isinstance(x, dict):
            return set(x) | {k for v in x.values() for k in keys(v)}
        return {k for v in x for k in keys(v)} if isinstance(x, list) else set()
    out = features(ROOT / "fixtures/walle_arm_new/bracket.step")
    assert keys(out) <= named
    assert set(DOUBTS) | set(SKIPPED) <= named
