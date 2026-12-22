"""What the first round of the review of this change found: each of these was a pass, a wrong number or a false alarm."""
import math

import build123d as bd
import numpy as np
import pytest
from synth import box, cyl
from test_gears import wheel
from test_turning import far_base, j, package, run

from pac import geom, moves
from pac.joints import Linkage

ARM = box(20, 60, -1, 1, 0, 4)
POST = bd.Rot(0, 0, 50) * box(50, 55, -3, 3, 1, 3)


def table(pkg, *rows):
    return moves.check(pkg, {"schema": "pac.motion/1", "rows": list(rows)})


# 1
def test_a_row_too_short_for_the_clock(tmp_path, how):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": ARM, "post": POST}, [j()])
    try:
        r = table(pkg, {"to": {"j": 0}, "seconds": 500}, {"to": {"j": 90}, **how})
    except moves.MotionError:
        return              # to refuse it is fine too
    assert r["overall"] != "pass"


test_a_row_too_short_for_the_clock = pytest.mark.parametrize("how", [{"seconds": 1e-15}, {"speed": 1e18}])(test_a_row_too_short_for_the_clock)


# 2
def test_a_joint_that_only_stands_in_its_pose(tmp_path, post, start, item):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": ARM, "other": box(-60, -20, -1, 1, 0, 4), "post": post}, [j("a"), j("b", moves_=["other"])])
    assert run(pkg, {"a": 20}, {"b": start})[item]["status"] != "pass"      # they overlap by 40 mm3 / are 0.23 apart


test_a_joint_that_only_stands_in_its_pose = pytest.mark.parametrize("post, start, item", [(bd.Rot(0, 0, 5) * box(-50, -40, -6, 6, 1, 3), 10, "clear"), (bd.Rot(0, 0, 20) * box(-50, -40, -1, 1, 1, 3), 16.8, "gap")])(test_a_joint_that_only_stands_in_its_pose)


# 3
def test_a_nut_on_a_washer_that_nobody_said_moves(tmp_path):
    parts = {"base": far_base(), "arm": ARM, "washer": box(30, 34, 1.1, 2, 0, 4), "nut": box(30, 34, 2.1, 5, 0, 4)}
    assert run(package(tmp_path / "p", parts, [j()]), {"j": -30})["clear"]["status"] != "pass"


def test_a_screw_drawn_into_its_thread_that_nobody_said_moves(tmp_path):
    parts = {"base": far_base(), "arm": box(20, 60, -3, 3, 0, 4) - cyl(1.2, -1, 5, 40, 0), "screw": cyl(1.4, 0.5, 8, 40, 0)}
    assert run(package(tmp_path / "p", parts, [j()]), {"j": 60}, {"j": 20})["clear"]["status"] != "pass"


# 4
def test_a_sketch_and_a_wider_gap(tmp_path):
    parts = {"base": far_base(), "arm": ARM, "motor": (box(20, 60, -20, -6, 0, 4), "schematic")}
    r = run(package(tmp_path / "p", parts, [j()], rules={"motion_min_gap": 3}), {"j": -math.degrees(3.5 / 60)})
    assert r["gap"]["status"] != "pass"         # 1.5 left, as drawn


def test_a_sketch_that_is_drawn_near_already(tmp_path):
    parts = {"base": far_base(), "arm": ARM, "motor": (box(20, 60, -9, -1.6, 0, 4) + bd.Rot(0, 0, 60) * box(20, 60, 1.6, 9, 0, 4) + box(62, 70, -9, 60, 0, 4) + box(20, 70, -9, -6, 0, 4) + box(-20, 70, 57, 70, 0, 4), "schematic")}
    assert run(package(tmp_path / "p", parts, [j()]), {"j": 60})["clear"]["status"] != "pass"      # 0.6 from another place of it at the end


# 5
def test_an_oval_is_further_from_its_triangles_than_TOL(tmp_path):
    q, n = (-32.16257776, 5.94542152), (-0.32029, 0.94732)
    c = (q[0] - 60 * n[1], q[1] + 60 * n[0])
    at = bd.Pos(q[0] - 0.035 * n[0], q[1] - 0.035 * n[1], 0) * bd.Rot(0, 0, math.degrees(math.atan2(n[1], n[0])))
    pkg = package(tmp_path / "p", {"base": bd.Pos(*c, 0) * far_base(), "arm": bd.extrude(bd.Ellipse(40, 10).face(), 10), "pin": at * box(0, 5, -.2, .2, 2.8, 3.2), "stand": at * box(5, 9, -3, 3, 0, 6)},
                  [j(axis={"point": [*c, 0], "dir": [0, 0, 1]})], fixed=["pin", "stand"])
    assert geom.common_volume(pkg.parts["arm"].shape, pkg.parts["pin"].shape)[0] > 1e-3         # at j = 0, where the motion ends
    assert run(pkg, {"j": 0}, {"j": -3})["clear"]["status"] == "fail"


# 6
def test_sweep_from_a_pose_beyond_the_limits(tmp_path):
    parts = {"base": far_base(), "upper": box(5, 30, -2, 2, 0, 4), "fore": box(34, 60, -2, 2, 0, 4)}
    joints = [j("s", moves_=["upper"], limits=[-30, 30]), j("e", "upper", ["fore"], {"point": [32, 0, 0], "dir": [0, 0, 1]}, limits=[-20, 20])]
    assert moves.sweep(package(tmp_path / "p", parts, joints, poses={"歪": {"e": 60}}))["items"][0]["status"] != "pass"
    joints[1]["follows"] = {"joint": "s", "ratio": -1}
    assert moves.sweep(package(tmp_path / "q", parts, joints))["items"][0]["status"] != "pass"


# 7
def test_a_way_of_the_sweep_with_something_left_out_is_no_pass(tmp_path):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(0, 30, -2, 2, 0, 4), "core": cyl(1.5, -5, 9)}, [j(limits=[-20, 20])])
    r = moves.sweep(pkg)
    assert r["overall"] == "unchecked" and [w["status"] for w in r["ways"]] == ["unchecked"] * 2


# 8
def test_how_much_further_with_a_drawn_overlap_beside_it(tmp_path):
    parts = {"base": far_base(), "arm": box(0, 30, -2, 2, 0, 4), "wall": bd.Rot(0, 0, 40) * box(10, 30, 2.5, 9, 0, 4)}
    a, b = (run(package(tmp_path / n, parts | more, [j()]), {"j": 40})["gap"]["details"]["near"][0]["onward"]["j"] for n, more in (("p", {}), ("q", {"core": cyl(1.5, -5, 9)})))
    assert a == pytest.approx(b, abs=0.05)


# 9
def test_a_wheel_between_two_others(tmp_path):
    ax = lambda x: {"point": [x, 0, 0], "dir": [0, 0, 1]}       # noqa: E731
    gear = lambda i, a, b, x: {"id": i, "module": 1.0, "pressure_angle": 20, "addendum_coef": 1.0, "a": {"part": a, "teeth": 12, "axis": ax(x)}, "b": {"part": b, "teeth": 12, "axis": ax(x + 12)}}      # noqa: E731
    parts = {"base": far_base(), "one": wheel(0, 7, 0, 5, 2.1, 0), "two": wheel(12, 7, 0, 5, 2.1, 15), "three": wheel(24, 7, 0, 5, 2.1, 0)}
    joints = [j("a", moves_=["one"], axis=ax(0)), j("b", moves_=["two"], axis=ax(12), follows={"joint": "a", "ratio": -1}), j("c", moves_=["three"], axis=ax(24), follows={"joint": "a", "ratio": 1})]
    r = run(package(tmp_path / "p", parts, joints, gears=[gear("g1", "one", "two", 0), gear("g2", "two", "three", 12)]), {"a": 40})
    assert r["gap"]["status"] != "fail"


def _ways(r):
    clear = next(i for i in r["items"] if i["id"] == "motion.clear")
    return clear["status"], [w["status"] for w in r["ways"]]


def test_a_way_is_not_clear_while_the_whole_is_open(tmp_path):
    parts = {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": box(-9, -5, 0, 4, 0, 4)}
    pkg = package(tmp_path / "a", parts, [j(limits=[0, 30])])
    pkg.parts["post"].shape, pkg.parts["post"].problem = None, "缺文件"            # 读不了的件
    through = package(tmp_path / "b", {"base": far_base(), "arm": box(0, 30, -2, 2, 0, 4), "core": cyl(1.5, -5, 9)}, [j(limits=[0, 30])])    # 画的样子就叠着
    post = bd.Rot(0, 0, 50) * box(50, 55, -3, 3, 1, 3)
    aside = 50 - math.degrees(math.asin(1 / 50) + math.asin(3 / 50)) - math.degrees(0.6 / 50)
    sketch = package(tmp_path / "c", {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": (post, "schematic")}, [j(limits=[0, aside])])   # 离示意件 0.6
    for p in (pkg, through, sketch):
        status, ways = _ways(moves.sweep(p))
        assert status == "unchecked" and "pass" not in ways, ways


def test_a_gap_that_was_not_measured_is_not_enough(tmp_path):
    aside = 50 - math.degrees(math.asin(1 / 50) + math.asin(3 / 50)) - math.degrees(2.0 / 50)
    said = {}
    for model in ("exact", "schematic"):
        parts = {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": (bd.Rot(0, 0, 50) * box(50, 55, -3, 3, 1, 3), model)}
        said[model] = run(package(tmp_path / model, parts, [j()], rules={"motion_min_gap": 3.0}), {"j": aside})["gap"]
    assert said["exact"]["status"] == "fail"
    assert said["schematic"]["status"] != "pass", said["schematic"]["summary"]


def test_the_gap_of_what_stands_still_in_the_start_pose(tmp_path):
    parts = {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": bd.Rot(0, 0, 50) * box(50, 55, -3, 3, 1, 3), "other": box(-60, -20, -1, 1, 0, 4)}
    aside = 50 - math.degrees(math.asin(1 / 50) + math.asin(3 / 50)) - math.degrees(0.3 / 50)
    pkg = package(tmp_path / "p", parts, [j(), j("k", moves_=["other"])])
    assert run(pkg, {"j": aside})["gap"]["status"] == "fail"                    # 转过去：报余量小，对
    still = run(pkg, {"k": 10}, {"j": aside})                                   # 从那里开始、只转别的关节
    assert still["gap"]["status"] != "pass", still["gap"]["summary"]


def test_where_they_meet_is_where_the_arm_stands_then(tmp_path):
    parts = {"base": far_base(), "upper": box(5, 30, -2, 2, 0, 4), "stop": box(40, 44, 10, 14, 0, 4), "fore": box(34, 60, -2, 2, 0, 4)}
    joints = [j("s", moves_=["upper", "stop"], limits=[-30, 90]), j("e", "upper", ["fore"], {"point": [32, 0, 0], "dir": [0, 0, 1]}, limits=[0, 90])]
    r = moves.sweep(package(tmp_path / "p", parts, joints, poses={"抬着": {"s": 60}}))
    hits = {h["from"]: h for i in r["items"] if i["id"] == "motion.clear" for h in i["details"]["hits"] if h["joint"] == "e"}
    a, b = hits["画的样子"], hits["抬着"]
    c, s = math.cos(math.radians(60)), math.sin(math.radians(60))           # 肩抬了 60 度，碰的那一点也跟着转 60 度
    want = [c * a["point"][0] - s * a["point"][1], s * a["point"][0] + c * a["point"][1], a["point"][2]]
    assert np.abs(np.array(b["point"]) - want).max() < 0.01, (b["point"], want)


# the second round
# 1
def test_what_the_sweep_never_looked_at_is_no_pass(tmp_path):
    parts = {"base": far_base(), "upper": box(5, 30, -2, 2, 0, 4), "fore": box(34.5, 60, -2, 2, 0, 4)}
    joints = [j("s", moves_=["upper"], limits=[-5, 5]), j("e", "upper", ["fore"], {"point": [32, 0, 0], "dir": [0, 0, 1]}, limits=[-20, 20])]
    r = moves.sweep(package(tmp_path / "p", parts, joints, poses={"歪": {"e": 60}}))
    assert [w["status"] for w in r["ways"]].count("unchecked") == 4
    assert {i["id"]: i["status"] for i in r["items"]}["motion.clear"] != "pass"


# 2
def cogs(n, x, y, z0, z1, first):
    tip = math.sqrt((n / 2 + 1) ** 2 - 0.25)
    out = cyl(n / 2 - 1.4, z0, z1)
    for k in range(n):
        out += bd.Rot(0, 0, first + 360 / n * k) * box(n / 2 - 2, tip, -0.5, 0.5, z0, z1)
    return bd.Pos(x, y, 0) * (out - cyl(2.1, z0 - 1, z1 + 1))


def test_a_stepped_cogs(tmp_path):
    """`two` has 12 teeth below for `one` and 10 above for `three`; `one` is so long that it reaches the upper ones as well."""
    ax = lambda x, y=0: {"point": [x, y, 0], "dir": [0, 0, 1]}          # noqa: E731
    gear = lambda i, a, b, n, p, q: {"id": i, "module": 1.0, "pressure_angle": 20, "addendum_coef": 1.0, "a": {"part": a, "teeth": n, "axis": p}, "b": {"part": b, "teeth": n, "axis": q}}       # noqa: E731
    two = cogs(12, 12, 0, 0, 4, 15) + (cyl(3.6, 3.9, 4.7, 12, 0) - cyl(2.1, 3, 5, 12, 0)) + cogs(10, 12, 0, 4.6, 8, 18)
    parts = {"base": far_base(), "one": cogs(12, 0, 0, 0, 8, 0), "two": two, "three": cogs(10, 12, 10, 5, 8, 0)}
    joints = [j("a", moves_=["one"], axis=ax(0)), j("b", moves_=["two"], axis=ax(12), follows={"joint": "a", "ratio": -1}), j("c", moves_=["three"], axis=ax(12, 10), follows={"joint": "a", "ratio": 1})]
    pkg = package(tmp_path / "p", parts, joints, gears=[gear("g1", "one", "two", 12, ax(0), ax(12)), gear("g2", "two", "three", 10, ax(12), ax(12, 10))])
    arm = Linkage(pkg.joints, pkg.parts)
    place = arm.place(arm.angles({"a": 90}))
    upper = geom.moved(pkg.parts["one"].shape, place["a"]) & box(-30, 40, -30, 30, 5, 8)
    assert geom.common_volume(upper, geom.moved(pkg.parts["two"].shape, place["b"]))[0] > 2         # in the teeth that are not for `one`
    assert run(pkg, {"a": 90})["clear"]["status"] != "pass"


def test_the_key_changes_when_a_part_is_said_to_stand_still(tmp_path):
    parts = {"base": far_base(), "arm": ARM, "nut": box(30, 34, 1.1, 4, 0, 4)}
    a, b = package(tmp_path / "a", parts, [j()]), package(tmp_path / "b", parts, [j()], fixed=["nut"])
    for n in parts:
        b.parts[n].sha256_found = a.parts[n].sha256_found
    ra, rb = run(a, {"j": -30})["all"], run(b, {"j": -30})["all"]
    assert ra["overall"] != rb["overall"] and ra["key"] != rb["key"]


def test_the_shortest_row_there_may_be_is_taken_late_in_the_motion(tmp_path):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": ARM}, [j()])
    assert table(pkg, {"to": {"j": 0}, "seconds": 500}, {"to": {"j": 5}, "seconds": 0.001})["overall"] == "pass"
