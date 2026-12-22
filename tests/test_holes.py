"""Segment-by-segment hole matching (the change against physical-engineering's XY-unique matcher)."""
import build123d as bd
import pytest

from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
from pac import geom
from pac.core import FAIL, UNCHECKED
from pac.features import find
from pac.holes import match
from synth import box, build, check, cyl, hole, plate


def plate_pair(offset_lower=0.0, membrane=False):
    """One part, two plates on the same axis with Φ2 bores: z 10–13 and 0–3 (a gap between)."""
    top = bd.Pos(0, 0, 11.5) * bd.Box(10, 10, 3)
    bot = bd.Pos(0, 0, 1.5) * bd.Box(10, 10, 3)
    post = bd.Pos(4, 4, 6.5) * bd.Box(2, 2, 13)
    s = top + bot + post
    s -= bd.Pos(0, 0, 11.5) * bd.Cylinder(1.0, 3)
    if membrane:
        s -= bd.Pos(offset_lower, 0, 1.0) * bd.Cylinder(1.0, 2.0)   # stops 1 mm short of the top face
    else:
        s -= bd.Pos(offset_lower, 0, 1.5) * bd.Cylinder(1.0, 3)
    return s


def test_two_coaxial_segments_of_one_part_match_independently():
    s = plate_pair()
    up = match("top", s, (0, 0), (13, 10), 2.0)
    low = match("low", s, (0, 0), (3, 0), 2.0)
    assert up.ok and low.ok
    assert (round(up.z0, 2), round(up.z1, 2)) == (10.0, 13.0)
    assert (round(low.z0, 2), round(low.z1, 2)) == (0.0, 3.0)


def test_offset_segment_is_found_and_reported_with_its_offset():
    low = match("low", plate_pair(offset_lower=0.3), (0, 0), (3, 0), 2.0)
    assert low.found and not low.ok
    assert abs(low.offset - 0.3) < 1e-6
    assert any("0.30" in p for p in low.problems)


def test_blind_segment_is_not_open():
    low = match("low", plate_pair(membrane=True), (0, 0), (3, 0), 2.0)
    assert not low.ok
    assert any("只到" in p or "有料" in p for p in low.problems)


def test_thin_membrane_inside_the_bore_is_found():
    s = plate_pair() + bd.Pos(0, 0, 1.5) * bd.Cylinder(1.0, 0.1)
    low = match("low", s, (0, 0), (3, 0), 2.0)
    assert not low.ok


def test_entry_chamfer_is_measured_and_may_be_part_of_the_declared_span():
    s = bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3) - bd.Pos(0, 0, 1.25) * bd.Cone(1.0, 1.5, 0.5)
    m = match("a", s, (0, 0), (1.5, -1.5), 2.0)
    assert m.ok and abs(m.entry_chamfer - 0.5) < 0.01


def test_wall_split_into_two_half_cylinders_is_one_bore():
    whole = bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3)
    left = whole & (bd.Pos(-5, 0, 0) * bd.Box(10, 20, 10))
    right = whole & (bd.Pos(5, 0, 0) * bd.Box(10, 20, 10))
    m = match("a", bd.Compound([*left.solids(), *right.solids()]), (0, 0), (1.5, -1.5), 2.0)
    assert m.ok and (round(m.z0, 2), round(m.z1, 2)) == (-1.5, 1.5)


def test_half_a_wall_is_not_a_hole():
    half = (bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3)) & (bd.Pos(5, 0, 0) * bd.Box(10, 20, 10))
    m = match("a", half, (0, 0), (1.5, -1.5), 2.0)
    assert not m.ok and m.gap


def test_a_hole_with_a_slot_down_its_side_is_there_but_not_round():
    slot, keyways = bd.Pos(5, 0, 0) * bd.Box(10, 0.5, 5), [bd.Rot(0, 0, a) * (bd.Pos(1, 0, 0) * bd.Box(1, 0.5, 5)) for a in (0, 120, 240)]
    for cut in (slot, keyways):
        m = match("a", bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3) - cut, (0, 0), (1.5, -1.5), 2.0)
        assert not m.ok and not m.faults and "这个孔有缺口，没法按整圆判" in m.gap and m.diameter == pytest.approx(2)


def test_what_is_plainly_wrong_with_a_slotted_hole_is_still_said():
    """Too short, closed at an end, or of another size: that does not take a full circle to see."""
    slot = bd.Pos(5, 0, 0) * bd.Box(10, 0.5, 3)
    m = match("a", bd.Box(10, 10, 10) - bd.Cylinder(1.0, 3) - slot, (0, 0), (5, -5), 2.0)
    assert m.gap and [f.key for f in m.faults] == ["too_short", "filled"]
    m = match("a", bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3) - slot, (0, 0), (1.5, -1.5), 3.0)
    assert m.gap and m.faults[0].key == "diameter_off"


def test_partly_slotted_with_a_chamfer_is_not_called_too_short():
    low = bd.Pos(0, 0, 1) * bd.Box(10, 10, 2) - bd.Cylinder(1, 20)
    high = bd.Pos(0, 0, 3.5) * bd.Box(10, 10, 3) - bd.Cylinder(1, 20) - bd.Pos(0, 0, 4.75) * bd.Cone(1, 1.5, 0.5) - bd.Pos(5, 0, 3.5) * bd.Box(10, 0.4, 3)
    m = match("a", bd.Compound([low.solid(), high.solid()]), (0, 0), (5, 0), 2.0)
    assert m.gap and not m.faults


def free(shape):
    return bd.Solid(BRepBuilderAPI_NurbsConvert(shape.solid().wrapped, True).Shape())


@pytest.mark.parametrize("tilt", [0, 45, 60])
def test_a_free_form_hole_in_a_slanted_plate_goes_all_the_way_round(tilt):
    s = bd.Rot(0, tilt, 0) * bd.Box(30, 30, 3) - bd.Cylinder(1, 40)
    slot = bd.Pos(5, 0, 0) * bd.Box(10, 0.5, 60)
    assert [round(b.degrees) for b in geom.open_bores(free(s), 1.5)] == [360]
    assert [round(b.degrees) for b in geom.open_bores(free(s - slot), 1.5)] == [331]
    assert [f["round_deg"] for f in find(free(s))["features"] if f["kind"] == "hole"] == [pytest.approx(360)]


@pytest.mark.usefixtures("alone")
def test_a_gap_in_one_hole_does_not_hide_what_is_wrong_with_another(tmp_path):
    cut = plate(0, 3) - box(0, 11, -0.6, 0.6, 1, 2)
    loose = check(build(tmp_path / "loose", {"a": plate(5, 8, 2.6), "b": cut}, [hole("a", "a", 8, 5, 2.6, "tight"), hole("b", "b", 3, 0)]))
    assert loose["fits"].status == FAIL and "没法按整圆判" in loose["fits"].unknowns[-1]
    two = check(build(tmp_path / "two", {"a": plate(5, 8, 2.0), "c": plate(3.5, 4.5, 2.0), "b": cut},
                      [hole("a", "a", 8, 5, 2.0, "tight"), hole("c", "c", 4.5, 3.5, 2.0, "tight"), hole("b", "b", 3, 0)]))
    assert two["press"].status == FAIL
    fine = check(build(tmp_path / "fine", {"a": plate(5, 8, 2.0), "b": cut}, [hole("a", "a", 8, 5, 2.0, "tight"), hole("b", "b", 3, 0)]))
    assert [fine[k].status for k in ("holes", "fits", "press", "entry", "removal")] == [UNCHECKED] * 5
    assert all("没法按整圆判" in fine[k].reason for k in ("holes", "fits", "press", "entry", "removal"))
    thin = check(build(tmp_path / "thin", {"a": plate(5, 8, 1.2), "b": cut}, [hole("a", "a", 8, 5, 1.2, "tight"), hole("b", "b", 3, 0)]))
    assert thin["removal"].status == FAIL and thin["removal"].failure == "tool_too_thick"


def test_a_gap_in_a_hole_does_not_hide_that_the_pin_cannot_be_pushed_out(tmp_path):
    cut = plate(0, 3) - box(0, 11, -0.6, 0.6, 1, 2)
    for n, b in (("whole", plate(0, 3)), ("cut", cut)):
        r = check(build(tmp_path / n, {"b": b, "wall": box(-10, 10, -10, 10, -12, -2)}, [hole("b", "b", 3, 0)], pin=cyl(1, -1, 2.5)))
        assert r["removal"].status == FAIL and bool(r["removal"].unknowns and "没法按整圆判" in r["removal"].unknowns[-1]) == (n == "cut")


@pytest.mark.parametrize("tip", [-0.3, -0.8])
def test_a_short_slotted_end_is_asked_about_when_the_pin_stops_in_it(tmp_path, tip):
    """The round part below it is not asked about: the pin does not get there."""
    low = box(-10, 10, -10, 10, -4, -0.5) - cyl(1.1, -5, 1)
    high = box(-10, 10, -10, 10, -0.5, 0.5) - cyl(1.1, -5, 1) - box(0, 11, -0.3, 0.3, -0.5, 1)
    r = check(build(tmp_path / "p", {"a": plate(5, 8, 2.2), "b": bd.Compound([low.solid(), high.solid()])}, [hole("a", "a", 8, 5)], pin=cyl(1, tip, 11)))
    assert r["holes"].status == UNCHECKED


def test_a_free_form_hole_with_a_chamfer_is_not_called_too_short():
    s = (bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3) - bd.Pos(0, 0, 1.25) * bd.Cone(1.0, 1.5, 0.5)).solid()
    m = match("a", free(s), (0, 0), (1.5, -1.5), 2.0)
    assert "自由曲面" in m.gap and not m.faults


def test_a_hole_that_is_only_round_part_of_the_way_is_there_but_not_round():
    left, right = (bd.Pos(x, 0, 0) * bd.Box(10, 20, 10) for x in (-5, 5))
    whole = bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3)
    s = bd.Compound([*(whole & left).solids(), *((whole & right) - bd.Pos(5, 0, 0.5) * bd.Box(10, 0.5, 2)).solids()])
    m = match("a", s, (0, 0), (1.5, -1.5), 2.0)
    assert not m.faults and "没法按整圆判" in m.gap


def test_overlapping_half_walls_do_not_add_up_to_a_hole():
    half = (bd.Box(10, 10, 3) - bd.Cylinder(1.0, 3)) & (bd.Pos(5, 0, 0) * bd.Box(10, 20, 10))
    twice = bd.Compound([*half.solids(), *(bd.Pos(0, 0, 0.00001) * half).solids()])
    assert "只有 180°" in match("a", twice, (0, 0), (1.49, -1.49), 2.0).gap


def test_two_segments_declared_as_one_hole_are_reported():
    m = match("both", plate_pair(), (0, 0), (13, 0), 2.0)
    assert not m.ok and any("断开" in p for p in m.problems)


def drilled(h=10.0):
    return bd.Pos(0, 0, h / 2) * bd.Box(10, 10, h) - bd.Pos(0, 0, h / 2) * bd.Cylinder(1, h)


def test_wall_cut_away_over_most_of_its_length_is_reported():
    s = drilled() - bd.Pos(5, 0, 5.5) * bd.Box(10, 20, 9)      # a full circle only at z 0-1
    m = match("a", s, (0, 0), (10, 0), 2.0)
    assert not m.ok and any("孔壁不完整" in p for p in m.problems)


@pytest.mark.parametrize("bore, declared, cut", [(40, 3, 3), (30, 10, 2.9), (40, 40, 1.9), (40, 3, 0.9),
                                                 (1000, 1, 1), (1000, 1000, 1)])
def test_good_wall_elsewhere_does_not_hide_a_gap(bore, declared, cut):
    s = drilled(bore) - bd.Pos(5, 0, cut / 2) * bd.Box(10, 20, cut)
    assert not match("a", s, (0, 0), (declared, 0), 2.0).ok


@pytest.mark.parametrize("z", [20.0, 20.25, 20.5, 21.0])
def test_gap_in_the_middle_of_a_long_wall_is_reported(z):
    s = drilled(40) - bd.Pos(5, 0, z + 0.5) * bd.Box(10, 20, 1.0)
    assert not match("a", s, (0, 0), (40, 0), 2.0).ok


@pytest.mark.parametrize("bore", [3, 10, 60, 1000])
@pytest.mark.parametrize("gap", [0.2, 1.0, 3.0])
@pytest.mark.parametrize("at", [0.0, 0.37, 0.5, 1.0])          # where the gap sits, as a share of the free length
@pytest.mark.parametrize("span", ["all", "at the gap", "elsewhere"])
def test_wall_rule_against_the_same_rule_worked_out_by_hand(bore, gap, at, span):
    """Half of the wall is gone over `gap` mm. The answer may depend on the rule only: not on how long the
    bore is, where the gap sits, or how much of the bore is declared."""
    gap = min(gap, bore)
    z0 = at * (bore - gap)
    s = drilled(bore) - bd.Pos(5, 0, z0 + gap / 2) * bd.Box(10, 20, gap)
    lo, hi = {"all": (0, bore), "at the gap": (z0, z0 + gap),
              "elsewhere": (0, 1) if at >= 0.5 else (bore - 1, bore)}[span]
    in_span = max(0.0, min(hi, z0 + gap) - max(lo, z0))
    slice_ = 0.5 * min(gap, 1.0)                                # worst 1 mm of the bore
    bad = 0.5 * gap / bore > 0.05 or 0.5 * in_span / (hi - lo) > 0.05 or slice_ > 0.35
    m = match("a", s, (0, 0), (hi, lo), 2.0)
    assert m.ok is not bad, m.problems


def sector(a0, width, z0, z1):
    """A wedge of `width` degrees from angle a0, cut out of the wall between z0 and z1."""
    cut = bd.Cylinder(4, z1 - z0, arc_size=width, align=(bd.Align.NONE, bd.Align.NONE, bd.Align.MIN))
    return bd.Pos(0, 0, z0) * bd.Rot(0, 0, a0) * cut


@pytest.mark.parametrize("bore, cuts", [
    (60, [(0, 10, 10, 16), (10, 145, 12.25, 13.25)]),       # a slot beside a wide gap
    (40, [(0, 40, 10, 10.6), (180, 200, 10.6, 11.2)]),      # two gaps that share the worst millimetre
])
def test_worst_millimetre_is_found_wherever_it_starts(bore, cuts):
    s = drilled(bore)
    for c in cuts:
        s -= sector(*c)
    m = match("a", s, (0, 0), (bore, 0), 2.0)
    assert not m.ok and any("最差" in p for p in m.problems)


@pytest.mark.parametrize("bore", [40, 1000])
def test_boolean_that_comes_back_empty_is_an_error_not_a_complete_wall(monkeypatch, bore):
    from pac import geom
    s = drilled(bore) - bd.Pos(5, 0, 20) * bd.Box(10, 20, 1.0)
    monkeypatch.setattr(geom, "_solids", lambda shape: [])
    with pytest.raises(ValueError, match="inconsistent"):
        geom.wall_missing(s, 1.0, 0, bore)


def test_slightly_slanted_entry_is_accepted():
    s = drilled(8) - bd.Pos(0, 0, 13) * bd.Rot(5, 0, 0) * bd.Box(20, 20, 10.4)
    assert match("a", s, (0, 0), (7.8, 0), 2.0).ok


def test_narrow_slot_along_the_wall_is_reported():
    assert not match("a", drilled() - bd.Pos(3, 0, 5.5) * bd.Box(6, 1, 9), (0, 0), (10, 0), 2.0).ok


def test_small_cross_hole_is_accepted():
    s = drilled() - bd.Pos(3, 0, 5) * bd.Rot(0, 90, 0) * bd.Cylinder(0.4, 6)
    assert match("a", s, (0, 0), (10, 0), 2.0).ok


def test_same_half_wall_in_two_solids_is_not_a_hole():
    def half(w):
        return (bd.Box(w, w, 3) - bd.Cylinder(1, 3)) & (bd.Pos(5, 0, 0) * bd.Box(10, 20, 10))
    s = bd.Compound([*half(10).solids(), *half(8).solids()])
    assert "只有 180°" in match("a", s, (0, 0), (1.5, -1.5), 2.0).gap


def test_film_at_the_end_of_the_bore_is_found():
    s = bd.Box(10, 10, 3) - bd.Cylinder(1, 3) + bd.Pos(0, 0, -1.48) * bd.Cylinder(1, 0.04)
    assert not match("a", s, (0, 0), (1.5, -1.5), 2.0).ok


def test_plug_inside_the_entry_chamfer_is_found():
    s = bd.Box(10, 10, 3) - bd.Cylinder(1, 3) - bd.Pos(0, 0, 1.25) * bd.Cone(1, 1.5, 0.5)
    lid = bd.Pos(0, 0, 1.25) * bd.Cylinder(1.2, 0.2)
    assert not match("a", bd.Compound([*s.solids(), lid]), (0, 0), (1.5, -1.5), 2.0).ok


def test_tilted_hole_is_called_tilted():
    s = bd.Box(10, 10, 3) - bd.Rot(2, 0, 0) * bd.Cylinder(1, 10)
    m = match("a", s, (0, 0), (1.5, -1.5), 2.0)
    assert not m.found and "斜" in m.problems[0]


def test_wrong_diameter_is_reported():
    up = match("top", plate_pair(), (0, 0), (13, 10), 2.2)
    assert any("孔径" in p for p in up.problems)


def test_missing_hole_is_reported():
    m = match("none", plate_pair(), (3.0, -3.0), (13, 10), 2.0)
    assert not m.found
