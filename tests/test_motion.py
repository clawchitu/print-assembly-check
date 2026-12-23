"""Straight entry: a witness of overlap is enough to block, a few clear poses never suffice."""
import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate
from test_route import block, frame, put, rel

from pac import motion
from pac.core import FAIL, PASS, UNCHECKED
from pac.geom import common_volume


def _collision_at(fixed, moving, z):
    """用指定位置单次求交，独立于引擎的路线选点。"""
    volume, _ = common_volume(fixed, bd.Pos(0, 0, z) * moving)
    print(f"z={z:g} mm, 交叠 {volume:.6f} mm³")
    assert volume > 0


@pytest.mark.usefixtures("alone")
def test_touch_is_not_penetration(tmp_path):
    r = check(build(tmp_path / "bore", {"p": plate(0, 10, 2)}, [hole("a", "p", 10, 0, 2)]))
    assert r["path"].status == PASS
    assert put(tmp_path / "slot", {"slot": frame(0)}, block())["path"].status == PASS
    assert put(tmp_path / "seat", {"seat": block(8, -3, 0)}, block())["path"].status == PASS


def test_inclined_wall(tmp_path):
    # Contact just as it gets home. An overlap could not have disappeared.
    wall = bd.Pos(45, 0, 0) * bd.Rot(0, 1, 0) * box(0, 4, -10, 10, -2, 32)
    item = put(tmp_path / "angled", {"wall": wall}, block())["path"]
    assert item.status == PASS and item.details["resolution_mm"] == .005


@pytest.mark.parametrize("gap,want", [(0.998, FAIL), (1., PASS), (1.002, PASS)])
def test_two_thin_rims(tmp_path, gap, want):
    i = put(tmp_path, {"rim": frame(gap, 9.831, 9.851)}, block(z1=0.02))["passage"]
    assert i.status == want


def test_no_budget_is_not_clear(monkeypatch, tmp_path):
    monkeypatch.setattr(motion, "BUDGET", 0)
    i = put(tmp_path, {"rim": frame(1)}, block())["path"]
    assert i.status == UNCHECKED and "次数" in i.reason


@pytest.mark.parametrize("shift,want", [(0, PASS), (1.1, FAIL)])
@pytest.mark.usefixtures("as_drawn")
def test_inclined_entry(tmp_path, shift, want):
    turn = bd.Rot(17, 31, 0)
    axis = (turn * bd.Pos(0, 0, -1)).position
    i = put(tmp_path, {"rim": turn * frame(1, 11, 12)}, turn * block(x=shift), path={"dir": list(axis), "approach_mm": 20})
    assert i["path"].status == want


@pytest.mark.parametrize("window,want", [(True, PASS), (False, UNCHECKED)])
def test_only_side_entry(tmp_path, window, want):
    shell = rel(-6, 6, -6, 6, -1, 30) - rel(-5, 5, -5, 5, 0, 29)
    if window:
        shell -= rel(4, 7, -4, 4, 19, 25)
    i = put(tmp_path, {"wall": shell}, block(3, 0, 4))["path"]
    assert i.status == want and ("从侧面进" in i.summary) == window


@pytest.mark.parametrize("both_open,want", [(True, PASS), (False, UNCHECKED)])
def test_two_pieces_must_enter_together(tmp_path, both_open, want):
    # Two cells. The second opens either on the same or on the opposite side.
    def carry(d):
        d["steps"][0]["installed"].append("other")
        d["steps"][1]["installed"].remove("other")

    shell = rel(-6, 6, -6, 6, -1, 30) - rel(-5, 5, -5, 5, 0, 29)
    right = shell - rel(4, 7, -4, 4, 19, 25)
    second = right if both_open else shell - rel(-7, -4, -4, 4, 19, 25)
    move = bd.Pos(0, 16, 0)
    one = block(3, 0, 4)
    i = put(tmp_path, {"cells": bd.Compound([right, move * second]), "other": move * one}, one, carry, action="join")
    assert i["path"].status == want


def test_loose_face_and_uncertain_wall(tmp_path):
    wall = rel(5.5, 8, -5, 5, 12, 17)
    broken = bd.Compound([wall, bd.Pos(40, 0, 16) * bd.Face.make_rect(6, 6)])
    assert put(tmp_path / "broken", {"w": broken}, block())["path"].status == UNCHECKED
    for model, want in (("exact", PASS), ("schematic", UNCHECKED)):
        assert put(tmp_path / model, {"w": wall}, block(), models={} if model == "exact" else {"w": model})["path"].status == want


def test_peak_overlap_above_noise_between_two_quiet_intervals():
    # At the midpoint of either interval half the sheet is in the way, below
    # VOLUME_EPS. At the crossing itself the whole sheet is in the way.
    sheet = bd.Box(.3, .3, .0015)
    fixed = bd.Pos(0, 0, 7.013) * sheet
    for t in (7.010, 7.015):
        assert common_volume(fixed, bd.Pos(0, 0, t) * sheet)[0] == 0
    _collision_at(fixed, sheet, 7.013)
    got = motion.travel(motion.Part(sheet), motion.Part(fixed), "sheet", 20, 0)
    assert got.status == FAIL and got.at == pytest.approx(7.013, abs=.002)


@pytest.mark.parametrize("gap,want", [(.999, FAIL), (1., PASS), (1.001, PASS)])
def test_gap_to_a_rail_off_both_axes(tmp_path, gap, want):
    def rail(x, z, r):
        return bd.Pos(40, 0, 0) * bd.Rot(0, 0, 37) * bd.Pos(x, 0, z) * bd.Rot(90, 0, 0) * bd.Cylinder(r, 8)

    items = put(tmp_path, {"rail": rail(1.2 + gap, 2.25, .8)}, rail(0, 0, .4))
    assert items["path"].status == PASS and items["passage"].status == want


def test_sideways_past_a_tall_back_wall(tmp_path):
    base = rel(-10, 10, -10, 10, -2, 0) + rel(-10, -4, -10, 10, 0, 30) + rel(-4, 4, -10, 10, 8, 10)
    i = put(tmp_path, {"base": base}, block(3, 1, 7), path={"dir": [-1, 0, 0], "approach_mm": 8})
    assert i["path"].status == PASS and i["path"].details["travel_mm"] > 8


@pytest.mark.parametrize("extra,want", [(0., PASS), (.01, FAIL)])
def test_countersink_is_clear_only_to_its_seat(extra, want):
    cone = bd.Cone(2 + extra, 4 + extra, 4)
    seat = box(-8, 8, -8, 8, -4, 2) - bd.Cone(2, 4, 4)
    for a, b in [(cone, seat), (bd.Rot(180, 0, 0) * cone, bd.Rot(180, 0, 0) * seat)]:
        t = 10 if a is cone else -10
        assert motion.travel(motion.Part(a), motion.Part(b), "seat", t, 0).status == want


def test_v_seat():
    groove = box(-8, 8, -8, 8, -6, 0) - bd.Rot(0, 45, 0) * bd.Box(6, 20, 6)
    rod = bd.Pos(0, 0, -(2 ** .5)) * bd.Rot(90, 0, 0) * bd.Cylinder(2, 8)
    assert motion.travel(motion.Part(rod), motion.Part(groove), "groove", 10, 0).status == PASS


def test_draft_walls():
    def taper(a):
        b = a + 6 * 0.03492077   # tan(2 degrees)
        return bd.loft([bd.Rectangle(2 * a, 2 * a), bd.Pos(0, 0, 6) * bd.Rectangle(2 * b, 2 * b)])
    mold = box(-8, 8, -8, 8, -2, 6) - taper(3.2)
    assert motion.travel(motion.Part(taper(3)), motion.Part(mold), "mold", 10, 0).status == PASS


def test_bulge_above_a_clean_seat():
    # Both ends clear. A small sloping rib catches the part for a fraction of the way.
    wall = bd.Pos(3, 0, 0) * bd.Rot(0, 1, 0) * box(0, 4, -6, 6, -2, 18)
    rib = bd.Pos(3.1, 0, 3.17) * bd.Rot(0, 40, 0) * bd.Box(.3, 5, .15)
    piece = box(-3, 3, -2, 2, 0, .12)
    assert common_volume(piece, wall + rib)[0] == 0
    _collision_at(wall + rib, piece, 3.11)
    assert motion.travel(motion.Part(piece), motion.Part(wall + rib), "wall", 10, 0).status == FAIL


def test_last_rim_may_be_the_exit():
    # A sloping leading face crosses the slab. The flat rear face leaves it exactly at home.
    wedge = bd.extrude(bd.Plane.XZ * bd.Polygon((0, 0), (2, 0), (0, -.1), align=None), 1, both=True)
    shelf = box(-1, 3, -1, 1, 0, .05)
    assert motion.travel(motion.Part(wedge), motion.Part(shelf), "shelf", 12, 0).status == FAIL


def test_only_flat_event_is_the_final_exit():
    # Both leading faces slope. The initial, middle and final poses are all
    # clear, and there is no intermediate flat event to prompt another probe.
    def wedge(height):
        profile = bd.Polygon((0, 0), (2, 0), (0, height), align=None)
        return bd.extrude(bd.Plane.XZ * profile, 1, both=True)

    for direction in (1, -1):
        moving, fixed = wedge(-.1 * direction), wedge(.05 * direction)
        for t in (12, 6, 0):
            assert common_volume(fixed, bd.Pos(0, 0, t * direction) * moving)[0] == 0
        _collision_at(fixed, moving, .025 * direction)
        r = motion.travel(motion.Part(moving), motion.Part(fixed), "wedge", 12 * direction, 0)
        assert r.status == FAIL and 0 < r.at * direction < .15


@pytest.mark.parametrize("top,radius,want", [(0, 3, PASS), (0, 2.99, FAIL), (1, 3, FAIL)])
def test_only_a_hemisphere_is_an_open_seat(top, radius, want):
    cup = box(-5, 5, -5, 5, -5, top) - bd.Sphere(radius)
    ball = motion.Part(bd.Sphere(3))
    assert motion.travel(ball, motion.Part(cup), "cup", 10, 0).status == want


def test_overlap_below_the_volume_threshold_stays_open():
    thin = motion.Part(bd.Box(.3, .3, .0008))
    shelf = motion.Part(bd.Pos(0, 0, 3) * thin.shape)
    assert motion.travel(thin, shelf, "shelf", 10, 0).status == UNCHECKED


def test_reversed_faces_and_unclassified_curves():
    # Same surface used as an outside wall and as the wall of a hole.
    blank = box(-8, 8, -8, 8, -2, 2)
    cone = bd.Cone(2, 4, 4)

    def normals(s, kind):
        return [nz for face, _, _, nz in motion.Part(s).ends if face.geom_type == kind]

    assert normals(cone, bd.GeomType.CONE)[0] < 0 < normals(blank - cone, bd.GeomType.CONE)[0]
    assert sorted(normals(blank, bd.GeomType.PLANE)) == [-1., 1.]
    assert not normals(cyl(1, 0, 4), bd.GeomType.CYLINDER)
    assert normals(bd.Rot(0, 15, 0) * cone, bd.GeomType.CONE) == [0.]
    assert normals(blank - bd.Sphere(3), bd.GeomType.SPHERE) == [0.]
    cup = box(-5, 5, -5, 5, -5, 0) - bd.Sphere(3)
    assert normals(cup, bd.GeomType.SPHERE) == [0.]


def test_exit_bound_includes_corner_and_margin():
    # In XY the two closed faces meet at a single corner. Z=0 at the destination.
    a = ((0., 0., 0.), (1., 1., 0.))
    for offset in (0., .004, .005):
        b = ((1. + offset, 1., 0.), (2., 2., 0.))
        assert motion._exit_bound(a, b, 1, 0., 5.) < 0
    b = ((1.006, 1., 0.), (2., 2., 0.))
    assert motion._exit_bound(a, b, 1, 0., 5.) == float("inf")
    assert motion._exit_bound(a, a, -1, -5., 0.) < 0


@pytest.mark.parametrize("error", [True, False])
def test_uncertain_final_pose_cannot_clear_a_tail(monkeypatch, error):
    moving = motion.Part(box(0, 1, 0, 1, 0, 1))
    fixed = motion.Part(box(0, 1, 0, 1, -1, .00005))
    if error:
        common = motion.geom.common_pieces

        def fail_at_end(f, m, **kw):
            if m.box[0][2] == 0:
                raise ValueError("end boolean failed")
            return common(f, m, **kw)
        monkeypatch.setattr(motion.geom, "common_pieces", fail_at_end)
    result = motion.travel(moving, fixed, "f", 2, 0)
    assert result.status == UNCHECKED
    assert ("end boolean failed" if error else "微小交叠") in result.reason


def test_unknown_start_is_not_cleared_by_a_later_clean_segment():
    sheet = motion.Part(bd.Box(.3, .3, .0008))
    # The piece starts in the upper foil and later rests on a clean seat.
    obstacle = bd.Compound([bd.Pos(0, 0, 5) * sheet.shape, box(-1, 1, -1, 1, -1, -.0004)])
    fixed = motion.Part(obstacle)
    assert motion.travel(sheet, fixed, "foil", 5, 0).status == UNCHECKED
    assert motion.travel(sheet, fixed, "foil", 4, 0).status == PASS


def test_kernel_that_gives_up_on_a_distance_shows_nothing(monkeypatch):
    def rail(x, z, r):
        return motion.Part(bd.Rot(0, 0, 37) * bd.Pos(x, 0, z) * bd.Rot(90, 0, 0) * bd.Cylinder(r, 8))

    def gives_up(*_):
        raise RuntimeError("no distance")
    assert motion.travel(rail(0, 0, .4), rail(1.4, 2.25, .8), "rail", 10, 0).status == PASS
    monkeypatch.setattr(bd.Face, "distance_to_with_closest_points", gives_up)
    assert motion.travel(rail(0, 0, .4), rail(1.4, 2.25, .8), "rail", 10, 0).status == UNCHECKED
    assert motion.travel(rail(0, 0, .4), rail(1.0, 2.25, .8), "rail", 10, 0).status == FAIL


def test_overlap_at_home_counts_when_the_budget_is_gone(monkeypatch):
    monkeypatch.setattr(motion, "BUDGET", 1)
    steps = bd.Compound([box(-3, 3, -3, 3, z, z + 0.5) for z in (0, 2, 4)])
    assert motion.travel(motion.Part(box(-1, 1, -1, 1, 0, 3)), motion.Part(bd.Pos(3.5, 0, 0) * steps), "steps", 9, 0).status in (FAIL, UNCHECKED)
    assert motion.travel(motion.Part(box(-1, 1, -1, 1, 0, 3)), motion.Part(steps), "steps", 9, 0).status == FAIL
