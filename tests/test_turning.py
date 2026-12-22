"""The proof that what turns stays clear, on parts small enough to know the answer by hand."""
import hashlib
import itertools
import json
import math
import time

import build123d as bd
import numpy as np
import pytest
from synth import box, cyl

from pac import moves, turning
from pac.joints import Joint, Linkage
from pac.package import load

Z = {"point": [0, 0, 0], "dir": [0, 0, 1]}


def package(root, parts, joints, **more):
    """`parts`: {name: shape or (shape, model)}."""
    root.mkdir(parents=True)
    data = {"schema": "pac.assembly/2", "units": "mm", "parts": {}, "joints": joints, "steps": [{"id": "1", "action": "state", "installed": list(parts)}], **more}
    for n, s in parts.items():
        s, model = s if isinstance(s, tuple) else (s, "exact")
        bd.export_step(s, str(root / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest(), "kind": "printed" if model == "exact" else "bought", "model": model}
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    return load(root)


def j(id="j", base="base", moves_=("arm",), axis=Z, **more):
    return {"id": id, "axis": axis, "base": base, "moves": list(moves_), "limits": [-180, 180], **more}


def run(pkg, to, start=None, seconds=1.0, **k):
    r = moves.check(pkg, {"schema": "pac.motion/1", "start": start or {}, "rows": [{"to": to, "seconds": seconds}]}, **k)
    return {i["id"].removeprefix("motion."): i for i in r["items"]} | {"all": r}


def far_base():
    return box(-3, 3, -3, 3, -20, -10)


# ---------------------------------------------------------------- triangles

def test_distance_of_triangles_against_a_search():
    rng = np.random.default_rng(3)
    a, b = rng.normal(size=(300, 3, 3)), rng.normal(size=(300, 3, 3)) + rng.normal(size=(300, 1, 3)) * 1.5
    grid = np.array([(x, y, 1 - x - y) for x, y in itertools.product(np.linspace(0, 1, 41), repeat=2) if x + y <= 1 + 1e-9])
    tried = np.array([np.sqrt((((grid @ p)[:, None] - (grid @ q)[None]) ** 2).sum(-1)).min() for p, q in zip(a, b)])
    d = turning.apart(a, b)
    assert (d <= tried + 1e-9).all() and (tried - d < 0.12).all()
    assert (d == 0).sum() > 10 and (d > 0).sum() > 100          # some of them cross


@pytest.mark.parametrize("a, b, d", [
    ([[0, 0, 0], [4, 0, 0], [0, 4, 0]], [[1, 1, 3], [1, 1, 5], [2, 1, 5]], 3), ([[0, 0, 0], [4, 0, 0], [0, 4, 0]], [[1, 1, -1], [1, 1, 5], [2, 1, 5]], 0),
    ([[0, 0, 0], [4, 0, 0], [0, 4, 0]], [[0, 0, 0], [4, 0, 0], [0, 4, 0]], 0), ([[0, 0, 0], [4, 0, 0], [0, 4, 0]], [[0, 0, 2], [4, 0, 2], [0, 4, 2]], 2),
    ([[0, 0, 0], [4, 0, 0], [8, 0, 0]], [[0, 3, 0], [4, 3, 0], [8, 3, 0]], 3), ([[0, 0, 0]] * 3, [[3, 4, 0]] * 3, 5)])
def test_distance_of_special_triangles(a, b, d):
    assert turning.apart(np.array([a], float), np.array([b], float))[0] == pytest.approx(d, abs=1e-9)


def test_nothing_goes_further_than_the_bound():
    """Three joints, one of them following: no point of a ball leaves by more than `_shift` says, from the middle to either end."""
    rng = np.random.default_rng(5)
    shape = box(20, 26, -3, 3, 0, 4)
    for turn_a, turn_b in [(9, 5)] * 20 + [(60, 70)] * 60:
        js = []
        for n, base in (("a", "x"), ("b", "pa"), ("c", "pb")):
            way = rng.normal(size=3)
            js.append(Joint(n, n, tuple(rng.normal(size=3) * 10), tuple(way / np.linalg.norm(way)), base, [f"p{n}"], follows=("a", -2.0) if n == "c" else None))
        arm = Linkage(js, ["x", "pa", "pb", "pc"])
        s = {"p": shape}
        pair = turning.Pair(arm, turning.between(arm, None, "c"), s, {"q": shape}, (turning.skin(s), turning.skin({"q": shape})), 0.0)
        middle, half = arm.angles({"a": 20, "b": -35}), {"a": math.radians(turn_a), "b": math.radians(turn_b), "c": math.radians(2 * turn_a)}
        place = arm.place(middle)
        bound = pair._shift(half, place, "b", turning.apply(place["c"], pair.b.mid), pair.b.rad)
        for k in np.linspace(-1, 1, 9):
            now = arm.place(arm.angles({"a": 20 + turn_a * k, "b": -35 + turn_b * k}))
            gone = np.linalg.norm(turning.apply(now["c"], pair.b.tri) - turning.apply(place["c"], pair.b.tri), axis=2).max(1)
            assert (gone <= bound[:len(gone)] + 1e-9).all()


def test_the_reach_of_a_joint_grows_by_what_turns_outside_it():
    """The arm is on the first axis as it stands: only because the second one swings it out does the first one move it at all."""
    s = {"p": box(-1, 1, -1, 1, 0, 1)}
    js = [Joint("a", "a", (0, 0, 0), (0, 0, 1), "x", ["m"]), Joint("b", "b", (40, 0, 0), (0, 1, 0), "m", ["p"])]
    pair = turning.Pair(Linkage(js, ["x", "m", "p"]), turning.between(Linkage(js, ["x", "m", "p"]), None, "b"), s, {"q": s["p"]}, (turning.skin(s), turning.skin({"q": s["p"]})), 0.0)
    place, arm = pair.arm.place({"a": 0.0, "b": 0.0}), pair.arm
    alone = pair._shift({"a": 0.0, "b": 0.5}, place, "b", pair.b.mid, pair.b.rad)
    assert (pair._shift({"a": 0.5, "b": 0.5}, place, "b", pair.b.mid, pair.b.rad) > 1.45 * alone).all() and arm is pair.arm


def test_balls_hold_what_is_below_them():
    s = turning.skin({"p": box(0, 50, 0, 3, 0, 40) - cyl(1, -1, 41, 5, 1.5)})
    n = len(s.tri)
    for f, top in enumerate(s.top):
        leaves, todo = [], [top]
        while todo:
            k = todo.pop()
            if s.below[k, 0] < 0:
                leaves.append(k)
                continue
            for c in s.below[k]:
                assert np.linalg.norm(s.mid[c] - s.mid[k]) + s.rad[c] <= s.rad[k] + 1e-9
                todo.append(c)
        assert sorted(leaves) == np.nonzero(s.face == f)[0].tolist()
    assert (np.linalg.norm(s.tri - s.mid[:n, None], axis=2) <= s.rad[:n, None] + 1e-9).all() and s.rad[:n].max() <= turning.LEAF * 1.2


# ---------------------------------------------------------------- what is a hit, and when

def test_a_thin_plate_that_the_arm_sweeps_through_is_found(tmp_path):
    """Half a millimetre thick, passed at 90 degrees a second: looking every 5 degrees would miss it."""
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(20, 60, -0.25, 0.25, 0, 4), "leaf": bd.Rot(0, 0, 47.3) * box(50, 55, -0.25, 0.25, 1, 3)}, [j()])
    r = run(pkg, {"j": 90})
    hit = r["clear"]["details"]["hits"][0]
    # both are 0.5 thick: at 50 from the axis the corners meet when the angle is 47.3 less asin(0.25 / 50) twice, further out later
    first = 47.3 - 2 * math.degrees(math.asin(0.25 / 50))
    assert r["clear"]["status"] == "fail" and sorted(hit["parts"]) == ["arm", "leaf"]
    assert hit["angles"]["j"] == pytest.approx(first, abs=0.05) and hit["seconds"] == pytest.approx(first / 90, abs=0.001)
    assert first - 0.1 < hit["clear"]["angles"]["j"] <= first and 50 <= math.hypot(*hit["point"][:2]) <= 55.1
    for angle in (45, 50):          # and really not where one would have looked
        arm = Linkage(pkg.joints, pkg.parts)
        from pac import geom
        assert not geom.common_pieces(geom.moved(pkg.parts["arm"].shape, arm.place(arm.angles({"j": angle}))["j"]), pkg.parts["leaf"].shape)


def test_backwards_it_is_the_other_side_and_twice_as_fast_the_same_angle(tmp_path):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(20, 60, -0.25, 0.25, 0, 4), "post": bd.Rot(0, 0, 50) * box(50, 55, -3, 3, 1, 3)}, [j()])
    there, fast, back = run(pkg, {"j": 90}), run(pkg, {"j": 90}, seconds=0.5), run(pkg, {"j": 0}, {"j": 90})
    a, b, c = (r["clear"]["details"]["hits"][0] for r in (there, fast, back))
    assert a["angles"]["j"] == pytest.approx(b["angles"]["j"], abs=0.05) and a["seconds"] == pytest.approx(2 * b["seconds"], abs=0.001)
    assert a["angles"]["j"] + c["angles"]["j"] == pytest.approx(100, abs=0.1)
    clear = run(pkg, {"j": 40})
    assert clear["clear"]["status"] == "pass" and clear["gap"]["status"] == "pass"


def test_something_inside_a_closed_box_is_a_hit_though_no_skins_meet(tmp_path):
    """At the start the arm is deep in the block: not even near its skin."""
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(20, 24, -2, 2, 0, 4), "block": bd.Rot(0, 0, 90) * box(5, 40, -15, 15, -8, 12)}, [j()])
    r = run(pkg, {"j": 92}, {"j": 88})
    assert r["clear"]["status"] == "fail" and r["clear"]["details"]["hits"][0]["seconds"] == 0 and "一开始就碰着" in r["clear"]["summary"]


def test_two_joints_at_once_against_small_steps(tmp_path):
    """An elbow and a shoulder turning together: the first hit is where a fine search with the real solids finds it."""
    from pac import geom
    pkg = package(tmp_path / "p", {"base": far_base(), "upper": box(5, 30, -2, 2, 0, 4), "fore": box(34, 60, -2, 2, 0, 4), "wall": box(20, 40, 38, 44, -2, 6)},
                  [j("s", moves_=["upper"]), j("e", "upper", ["fore"], {"point": [32, 0, 0], "dir": [0, 0, 1]})])
    r = run(pkg, {"s": 40, "e": 60})
    hit = r["clear"]["details"]["hits"][0]
    arm = Linkage(pkg.joints, pkg.parts)

    def meets(k):
        place = arm.place(arm.angles({"s": 40 * k, "e": 60 * k}))
        return bool(geom.common_pieces(geom.moved(pkg.parts["fore"].shape, place["e"]), pkg.parts["wall"].shape))
    low, high = 0.0, next(k / 200 for k in range(201) if meets(k / 200))
    low = high - 1 / 200
    while high - low > 1e-5:
        mid = (low + high) / 2
        low, high = (low, mid) if meets(mid) else (mid, high)
    assert r["clear"]["status"] == "fail" and hit["parts"] == ["wall", "fore"] and hit["seconds"] == pytest.approx(high, abs=0.002)


# ---------------------------------------------------------------- how near

def test_the_narrowest_place_and_how_much_further_it_would_meet(tmp_path):
    """A corner that passes a wall at 0.4, in the middle of the way."""
    corner = math.hypot(30, 2)
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(10, 30, -2, 2, 0, 4), "wall": box(-20, 20, corner + 0.4, corner + 6, 0, 4)}, [j()])
    r = run(pkg, {"j": 180})
    near = r["gap"]["details"]["near"][0]
    assert r["clear"]["status"] == "pass" and r["gap"]["status"] == "fail" and r["gap"]["category_zh"] == "余量小"
    assert near["apart"] == pytest.approx(0.4, abs=0.01) and near["onward"] == {"j": None}
    stop = package(tmp_path / "q", {"base": far_base(), "arm": box(10, 30, -2, 2, 0, 4), "wall": box(10, 30, -40, -2 - 0.7, 0, 4)}, [j(drawn=5)])
    near = run(stop, {"j": 5}, {"j": 60})["gap"]
    assert near["status"] == "pass"         # it ends exactly as it is drawn: a small gap that the assembly has anyway
    near = run(stop, {"j": 4.5}, {"j": 60})["gap"]["details"]["near"][0]
    assert near["apart"] == pytest.approx(0.7 - 30 * math.sin(math.radians(0.5)), abs=0.02) and near["onward"]["j"] == pytest.approx(math.degrees(0.7 / 30) - 0.5, abs=0.05)


def test_the_gap_is_what_the_package_says(tmp_path):
    parts = {"base": far_base(), "arm": box(10, 30, -2, 2, 0, 4), "wall": box(-20, 20, math.hypot(30, 2) + 1.5, 40, 0, 4)}
    assert run(package(tmp_path / "a", parts, [j()]), {"j": 180})["gap"]["status"] == "pass"
    two = package(tmp_path / "b", parts, [j()], rules={"motion_min_gap": 2})
    r = run(two, {"j": 180})
    assert r["gap"]["status"] == "fail" and r["gap"]["details"]["near"][0]["apart"] == pytest.approx(1.5, abs=0.01)
    from pac.requirements import requirements
    assert requirements(two)["rules"] == {"motion_min_gap": 2}


# ---------------------------------------------------------------- faces that turn into themselves

def hinge(slot=0.2, bore=2.1):
    """A link on a pin between two plates, `slot` above and below it."""
    fork = box(-6, 6, -6, 6, -8, -slot) + box(-6, 6, -6, 6, 4 + slot, 8) + box(-6, -4.5, -6, 6, -8, 8)
    pin = cyl(2, -8, 8)
    return {"base": fork - pin, "pin": pin, "arm": box(0, 30, -3, 3, 0, 4) + cyl(3.5, 0, 4) - cyl(bore, -1, 5)}


@pytest.mark.parametrize("slot, bore", [(0.2, 2.1), (0.0, 2.0), (0.0, 2.1), (0.2, 2.0)])
def test_a_link_on_its_pin_is_no_hit_and_no_small_gap(tmp_path, slot, bore):
    """Above and below 0.2 or nothing at all, around the pin 0.1 or nothing: it is so at every angle. Told by shape: the names say nothing."""
    r = run(package(tmp_path / "p", hinge(slot, bore), [j()]), {"j": 80}, {"j": -80})
    assert r["clear"]["status"] == "pass" and r["gap"]["status"] == "pass", r["all"]["summary_zh"]


def test_the_same_link_still_hits_the_back_of_its_fork(tmp_path):
    r = run(package(tmp_path / "p", hinge(), [j()]), {"j": 170})
    assert r["clear"]["status"] == "fail" and sorted(r["clear"]["details"]["hits"][0]["parts"]) == ["arm", "base"]


def test_a_bump_on_a_face_that_slides_is_not_taken_for_the_face(tmp_path):
    parts = hinge()
    parts["base"] = parts["base"] + box(4, 5.5, 4, 5.5, -1, 0.1)        # sticks up into the way of the arm by 0.1
    r = run(package(tmp_path / "p", parts, [j()]), {"j": 80})
    assert r["clear"]["status"] == "fail"
    parts["base"] = parts["base"] - box(4, 5.5, 4, 5.5, -0.1, 1)        # now 0.1 below it
    r = run(package(tmp_path / "q", parts, [j()]), {"j": 80})
    assert r["clear"]["status"] == "pass"


def test_a_cam_that_is_not_round_about_the_axis_meets_the_wall(tmp_path):
    parts = {"base": far_base(), "arm": cyl(10, 0, 4, 1.0), "wall": box(-20, 20, 10.6, 14, 0, 4)}        # its axis is 1 beside that of the joint
    r = run(package(tmp_path / "p", parts, [j()]), {"j": 90})
    assert r["clear"]["status"] == "fail"
    parts["arm"] = cyl(10, 0, 4)
    r = run(package(tmp_path / "q", parts, [j()]), {"j": 90})
    assert r["clear"]["status"] == "pass" and r["gap"]["status"] == "pass"


def test_faces_that_touch_and_are_not_told_are_left_open_not_called_a_hit(tmp_path):
    """A ball rolling along a plate it touches: nobody can say, so nobody does."""
    ball = bd.Pos(20, 0, 5) * bd.Sphere(5)
    r = run(package(tmp_path / "p", {"base": far_base(), "arm": ball, "floor": box(-30, 30, -30, 30, -4, 0.0)}, [j(axis={"point": [0, 0, 5], "dir": [0, 0, 1]})]), {"j": 20})
    assert r["clear"]["status"] in ("pass", "unchecked")            # the floor is square to the axis: a pass here is proven
    tilted = {"point": [20, 0, 5], "dir": [0.6, 0, 0.8]}
    r = run(package(tmp_path / "q", {"base": far_base(), "arm": bd.Pos(20, 0, 5) * bd.Sphere(5) & box(0, 40, -9, 9, 0, 6), "floor": box(-30, 30, -30, 30, -4, 0.0)}, [j(axis=tilted)]), {"j": 20})
    assert r["clear"]["status"] != "fail"


# ---------------------------------------------------------------- what is not known is not a pass

def test_models_that_are_not_exact(tmp_path):
    parts = {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": bd.Rot(0, 0, 50) * box(50, 55, -3, 3, 1, 3)}
    for model in ("envelope", "schematic"):
        r = run(package(tmp_path / model, parts | {"post": (parts["post"], model)}, [j()]), {"j": 90})
        assert r["clear"]["status"] == "unchecked" and "模型不准" in r["clear"]["summary"] and r["gap"]["status"] != "pass"
    aside = 50 - math.degrees(math.asin(1 / 50) + math.asin(3 / 50)) - math.degrees(0.6 / 50)          # stops about 0.6 before it
    env, sch = (run(package(tmp_path / f"{m}2", parts | {"post": (parts["post"], m)}, [j()]), {"j": aside}) for m in ("envelope", "schematic"))
    assert env["clear"]["status"] == "pass" and env["gap"]["status"] == "unchecked"         # an envelope that is not reached is not reached
    assert sch["clear"]["status"] == sch["gap"]["status"] == "unchecked"                    # a sketch may be off by 1


def test_a_part_that_cannot_be_read_leaves_it_open(tmp_path):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": box(-9, -5, 0, 4, 0, 4)}, [j()])
    pkg.parts["post"].shape, pkg.parts["post"].problem = None, "缺文件"
    r = run(pkg, {"j": 30})
    assert r["clear"]["status"] == r["gap"]["status"] == "unchecked" and "post" in r["clear"]["summary"]


def test_a_part_nobody_said_moves(tmp_path):
    parts = {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "nut": box(30, 34, 1, 4, 0, 4)}
    r = run(package(tmp_path / "p", parts, [j()]), {"j": -30})
    assert r["clear"]["status"] == "unchecked" and "不知道跟谁走" in r["clear"]["summary"] and "nut" in r["clear"]["summary"]
    assert r["clear"]["details"]["lost"] == ["nut"] and not {"torn", "until"} & r["clear"]["details"].keys()
    assert run(package(tmp_path / "q", parts, [j(moves_=["arm", "nut"])]), {"j": -30})["clear"]["status"] == "pass"


def test_parts_drawn_through_each_other_are_left_open_until_they_come_apart(tmp_path):
    parts = {"base": far_base(), "arm": box(0, 30, -2, 2, 0, 4), "core": cyl(1.5, -5, 9)}
    r = run(package(tmp_path / "p", parts, [j()]), {"j": 30})
    assert r["clear"]["status"] == "unchecked" and "画的样子就叠在一起" in r["clear"]["summary"]
    # as drawn the arm lies in the wall; in the motion it comes from outside and hits it all the same, and is judged by its gap
    parts = {"base": far_base(), "arm": box(10, 30, -2, 2, 0, 4), "wall": box(15, 25, -5, 5, 1, 3)}
    assert "不知道跟谁走" in run(package(tmp_path / "r", parts, [j()]), {"j": 40}, {"j": 90})["clear"]["summary"]
    pkg = package(tmp_path / "q", parts, [j()], fixed=["wall"])
    assert run(pkg, {"j": 10}, {"j": 90})["clear"]["status"] == "fail"
    assert run(pkg, {"j": 40}, {"j": 90})["clear"]["status"] == "pass"
    edge = next(a for a in np.arange(40, 5, -0.05) if run_distance(pkg, a) < 0.5)
    assert run(pkg, {"j": float(edge)}, {"j": 90})["gap"]["status"] == "fail"


def run_distance(pkg, angle):
    from pac import geom
    arm = Linkage(pkg.joints, pkg.parts)
    return geom.moved(pkg.parts["arm"].shape, arm.place(arm.angles({"j": float(angle)}))["j"]).distance_to(pkg.parts["wall"].shape)


def test_what_only_touches_stays_open(tmp_path):
    """It ends with one face exactly on another; and a round pin that nobody can tell is round fills its hole all the way."""
    wall = box(20, 40, -9, -1, 0, 4)
    r = run(package(tmp_path / "p", {"base": far_base(), "arm": box(20, 40, -1, 1, 0, 4), "wall": wall}, [j()], fixed=["wall"]), {"j": 0}, {"j": 30})
    assert r["clear"]["status"] == "unchecked" and "分不清" in r["clear"]["summary"]
    pin, eye = cyl(4, -5, 9).to_splines(tolerance=1e-7), box(-8, 8, -8, 8, 0, 4) - cyl(4, -1, 5)
    eye = eye.to_splines(tolerance=1e-7)
    r = run(package(tmp_path / "q", {"base": far_base(), "arm": eye, "pin": pin}, [j()], fixed=["pin"]), {"j": 40})
    assert r["clear"]["status"] == "unchecked", r["all"]["summary_zh"]


def test_what_is_given_up_is_said(tmp_path):
    """The same pin: after a while the rest of the way is given up, and that is not the same as clear."""
    pin, eye = cyl(4, -5, 9).to_splines(tolerance=1e-7), (box(-8, 8, -8, 8, 0, 4) - cyl(4, -1, 5)).to_splines(tolerance=1e-7)
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": eye, "pin": pin}, [j()], fixed=["pin"])
    clear = moves.Clear(pkg, Linkage(pkg.joints, pkg.parts), 0.0)
    pair = next(x.pair for x in clear.looks if "pin" in x.pair.shapes)
    seen = turning.follow(pair, turning.Stretch(1, 0.0, 1.0, {"j": 0.0}, {"j": 40.0}), time.monotonic() + 100, 0.0)
    spans = sorted((lo, hi) for lo, hi, _ in seen.open)
    assert spans[0][0] == 0 and spans[-1][1] == 1 and all(a[1] >= b[0] - 1e-9 for a, b in zip(spans, spans[1:]))


def test_a_turn_that_is_not_about_one_line_is_not_taken_for_one():
    def rel(ratio, base="b"):
        js = [Joint("a", "a", (0, 0, 0), (0, 0, 1), "x", ["b"]), Joint("c", "c", (0, 30, 0), (0, 0, 1), base, ["d"], follows=("a", ratio))]
        return turning.between(Linkage(js, ["x", "b", "d"]), None, "c")
    assert rel(2.0).point is None and rel(1.0).point is None and rel(-0.5).point is None and rel(-1.0).point is None
    assert rel(2.0).way is not None
    assert rel(1.0, "x").point is not None          # a joint by itself


def test_a_window_in_a_ring_can_take_a_pin(tmp_path):
    """A wall round the axis with a gap in it does not look the same at every angle."""
    ring = cyl(12, 0, 4) - cyl(10, -1, 5) - bd.Rot(0, 0, 40) * box(8, 14, -3, 3, -1, 5)
    peg = box(10.5, 11.5, -0.5, 0.5, 1, 3)
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": bd.Rot(0, 0, -40) * ring, "peg": peg}, [j()], fixed=["peg"])
    assert run(pkg, {"j": 5}, {"j": -5})["clear"]["status"] == "pass" and run(pkg, {"j": 30})["clear"]["status"] == "fail"


def test_when_the_time_is_up_the_rest_is_open(tmp_path):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": bd.Rot(0, 0, 50) * box(50, 55, -3, 3, 1, 3)}, [j()])
    r = moves.check(pkg, {"schema": "pac.motion/1", "rows": [{"to": {"j": 20}, "seconds": 1}, {"to": {"j": 90}, "seconds": 1}]}, patience=0.0)
    assert r["overall"] == "unchecked" and "时间到了没查完" in r["summary_zh"]
    assert next(i for i in r["items"] if i["id"] == "motion.clear")["details"]["until"] == 0
    pair = moves.Clear(pkg, Linkage(pkg.joints, pkg.parts), 1.0).looks[0].pair
    with pytest.raises(turning.Late):
        turning.follow(pair, turning.Stretch(1, 0, 1, {"j": 0.0}, {"j": 90.0}), time.monotonic() - 1, 1.0)


# ---------------------------------------------------------------- links that close a ring

def ring(ratio=-1.0):
    """A parallelogram: the coupler hangs on the first link, and a pin of it sits in a hole of the second."""
    a, b = (0, 0), (20, 0)
    link = lambda p, bore: bd.Pos(p[0], p[1], 0) * (box(-3, 3, -3, 33, 0, 3) - cyl(1.05, -1, 4) - cyl(bore, -1, 4, 0, 30))      # noqa: E731
    posts = {f"post{k}": cyl(1, -8, 3, *p) for k, p in enumerate((a, b))}
    base = box(-6, 26, -6, 6, -8, -1) - posts["post0"] - posts["post1"]
    coupler = box(-3, 23, 27, 33, 4, 7) + cyl(1, -0.5, 5, 0, 30) + cyl(1, -0.5, 5, 20, 30)
    axis = lambda x, y: {"point": [x, y, 0], "dir": [0, 0, 1]}          # noqa: E731
    return {"base": base, **posts, "first": link(a, 1.05), "second": link(b, 1.05), "bar": coupler}, [
        j("a", moves_=["first"], axis=axis(0, 0)), j("b", moves_=["second"], axis=axis(20, 0), follows={"joint": "a", "ratio": 1}), j("c", "first", ["bar"], axis(0, 30), follows={"joint": "a", "ratio": ratio})]


def test_the_far_pin_of_a_parallelogram_is_no_hit(tmp_path):
    parts, joints = ring()
    pkg = package(tmp_path / "p", parts, joints)
    rel = turning.between(Linkage(pkg.joints, pkg.parts), "b", "c")
    assert rel.point is not None and np.allclose(rel.point[:2], [20, 30])          # found from how they turn, nobody says so
    r = run(pkg, {"a": 50}, {"a": -50})
    assert r["clear"]["status"] == "pass" and r["gap"]["status"] == "pass", r["all"]["summary_zh"]


def test_a_ring_that_does_not_close_is_said_to_be_described_wrong(tmp_path):
    parts, joints = ring(ratio=1.0)
    r = run(package(tmp_path / "p", parts, joints), {"a": 20})
    assert r["clear"]["status"] == "unchecked" and "follows" in r["clear"]["summary"] and "bar" in r["clear"]["summary"]
    assert all("bar" in x for x in r["clear"]["details"]["torn"]) and "lost" not in r["clear"]["details"]


# ---------------------------------------------------------------- the table, and what goes with it

@pytest.mark.parametrize("change, words", [
    (dict(schema="pac.motion/2"), "schema"), (dict(cargo={}), "不认识的字段 'cargo'"), (dict(rows=[]), "一行都没有"), (dict(rows=[{}]), "没写到哪里"),
    (dict(rows=[{"to": {"j": 1}}]), "写一样"), (dict(rows=[{"to": {"j": 1}, "seconds": 1, "speed": 1}]), "写一样"), (dict(rows=[{"to": {"j": 1}, "seconds": 0}]), "大于零"),
    (dict(rows=[{"to": {"j": 1}, "seconds": float("nan")}]), "大于零"), (dict(rows=[{"to": {"j": 1}, "seconds": 1, "hold": -1}]), "大于零"), (dict(rows=[{"to": {"k": 1}, "seconds": 1}]), "没有这个关节"),
    (dict(rows=[{"to": "高", "seconds": 1}]), "没有这个姿势"), (dict(rows=[{"to": {"j": 1}, "seconds": 1, "run": "x"}]), "不认识的字段 'run'"), (dict(start=3), "姿势的名字"),
    (dict(rows=[{"to": {"j": 1}, "seconds": 601}]), "最多 600 秒"), (dict(rows=[{"to": {"j": 1}, "seconds": 0.1}] * 2001), "最多 2000 行"), (dict(name=3), "名字")])
def test_a_wrong_table_is_refused_and_says_why(tmp_path_factory, change, words):
    pkg = small(tmp_path_factory)
    with pytest.raises(moves.MotionError, match=words):
        moves.check(pkg, {"schema": "pac.motion/1", "rows": [{"to": {"j": 1}, "seconds": 1}], **change})


_SMALL = {}


def small(factory):
    if not _SMALL:
        _SMALL["p"] = package(factory.mktemp("small") / "p", {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4)}, [j()], poses={"开": {"j": 60}})
    return _SMALL["p"]


def test_time_goes_by_the_joint_that_turns_most(tmp_path_factory):
    pkg = small(tmp_path_factory)
    m = moves.read({"schema": "pac.motion/1", "start": "开", "rows": [{"to": {"j": 0}, "speed": 30, "hold": 0.5}, {"to": "开", "seconds": 1}]}, pkg, Linkage(pkg.joints, pkg.parts))
    assert [(r.start, r.end, r.until) for r in m.rows] == [(0, 2, 2.5), (2.5, 3.5, 3.5)] and m.rows[0].angles == {"j": 60} and m.rows[1].to == {"j": 60} and m.seconds == 3.5


def test_limits_and_servos(tmp_path):
    parts = {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4)}
    num = lambda v, *r: {"value": v, "source": "drawing", **({"range": list(r)} if r else {})}         # noqa: E731
    pkg = package(tmp_path / "p", parts, [j(limits=[-20, 40], servo="s")], standard_parts={"s": {"travel_deg": num(90), "speed_dps": {"6": num(200), "7.4": num(300)}}})
    assert run(pkg, {"j": 40})["limits"]["status"] == "pass"
    r = run(pkg, {"j": 41})
    assert r["limits"]["status"] == "fail" and r["limits"]["details"]["over"] == [{"row": 1, "joint": "j", "label": "j", "asked": 41, "limits": [-20, 40]}] and r["travel"]["status"] == "pass"
    assert run(pkg, {"j": 0}, {"j": -21})["limits"]["details"]["over"][0]["row"] == 0
    assert run(pkg, {"j": 40}, {"j": -60})["travel"]["status"] == "fail"
    assert [run(pkg, {"j": 40}, seconds=40 / v)["speed"]["status"] for v in (199, 250, 301)] == ["pass", "unchecked", "fail"]       # nobody said how many volts
    bare = package(tmp_path / "q", parts, [{k: v for k, v in j(servo="s").items() if k != "limits"}], standard_parts={"s": {}})
    r = run(bare, {"j": 40})
    assert [r[k]["status"] for k in ("limits", "travel", "speed")] == ["unchecked"] * 3 and r["clear"]["status"] == "pass" and r["all"]["overall"] == "unchecked"


def test_every_joint_to_both_ends(tmp_path):
    parts = {"base": far_base(), "upper": box(5, 30, -2, 2, 0, 4), "fore": box(34.5, 60, -2, 2, 0, 4), "wall": bd.Rot(0, 0, 70) * box(20, 40, -3, 3, -2, 6)}
    joints = [j("s", moves_=["upper"], limits=[-30, 90]), j("e", "upper", ["fore"], {"point": [32, 0, 0], "dir": [0, 0, 1]}, limits=[-90, 90])]
    r = moves.sweep(package(tmp_path / "p", parts, joints, poses={"折着": {"s": 20, "e": 45}}))
    ways = {(w["pose"], w["joint"], w["to"]): w for w in r["ways"]}
    assert len(ways) == 8 and "两个关节一起转的组合没查" in r["summary_zh"].splitlines()[0]
    assert ways["画的样子", "s", -30]["status"] == "pass" and ways["画的样子", "s", 90]["status"] == "fail" and 50 < ways["画的样子", "s", 90]["clear_to"] < 70
    assert ways["画的样子", "e", 90]["clear_to"] == 90
    late = moves.sweep(package(tmp_path / "q", parts, joints), patience=0.0)
    assert late["overall"] == "unchecked" and all(w["status"] == "unchecked" for w in late["ways"])


def test_the_key_changes_with_the_motion_and_with_the_joints(tmp_path):
    parts = {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4)}
    a, b = package(tmp_path / "a", parts, [j()]), package(tmp_path / "b", parts, [j(limits=[-90, 90])])
    b.parts["arm"].sha256_found, b.parts["base"].sha256_found = a.parts["arm"].sha256_found, a.parts["base"].sha256_found
    keys = [run(a, {"j": 10})["all"]["key"], run(a, {"j": 10})["all"]["key"], run(a, {"j": 11})["all"]["key"], run(b, {"j": 10})["all"]["key"]]
    assert keys[0] == keys[1] and len(set(keys)) == 3
