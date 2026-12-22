"""Joints: what is read, what is refused and in which words, and where the parts are."""
import json
from pathlib import Path

import build123d as bd
import numpy as np
import pytest
from arm_v11 import ARM, desk, variant
from synth import box

from pac import joints, requirements
from pac.cli import main
from pac.joints import Joint, JointError, Linkage, read, read_poses
from pac.package import PackageError, load

HERE = Path(__file__).resolve().parent
EXPECTED = json.loads((HERE / "motion" / "walle_arm_v11.expected.json").read_text(encoding="utf-8"))


def moved(m, points):
    return np.asarray(points) @ m[:3, :3].T + m[:3, 3]


@pytest.mark.parametrize("name", EXPECTED["poses"])
def test_every_part_is_where_the_cad_puts_it(name):
    """Seven poses of the arm, against vertices the CAD code worked out by itself."""
    pkg, pose = desk(), EXPECTED["poses"][name]
    arm = Linkage(pkg.joints, pkg.parts)
    place = arm.place(arm.angles(pose["angles"]))
    assert pose["parts"].keys() == pkg.parts.keys()
    off = {n: np.abs(moved(place[arm.link_of[n]], EXPECTED["drawn"][n]) - at).max() for n, at in pose["parts"].items()}
    assert max(off.values()) < 1e-6, max(off, key=off.get)


def test_the_poses_file_is_what_the_engine_says():
    from motion.make_poses import poses
    kept, now = json.loads((HERE / "motion" / "poses.json").read_text(encoding="utf-8")), poses()
    assert kept["poses"].keys() == now["poses"].keys()
    for name, p in now["poses"].items():
        for link, m in p["links"].items():
            assert np.abs(np.array(m) - kept["poses"][name]["links"][link]).max() < 1e-9, (name, link)
    assert kept["motion"]["table"] == now["motion"]["table"] and len(kept["motion"]["moments"]) == len(now["motion"]["moments"])
    for a, b in zip(kept["motion"]["moments"], now["motion"]["moments"]):
        assert a["t"] == b["t"] and all(abs(a["angles"][k] - v) < 1e-9 for k, v in b["angles"].items())
        assert all(np.abs(np.array(a["links"][k]) - m).max() < 1e-9 for k, m in b["links"].items())


def test_the_links_of_the_gripper_stay_together():
    """The far end of the outer frame, which no joint says is tied to the jaw, stays on the pin of the jaw all the way."""
    pkg = desk()
    arm = Linkage(pkg.joints, pkg.parts)
    grip = arm.joints["grip"]
    for side in "rl":
        frame, jaw, link = arm.joints[f"frame_{side}"], arm.joints[f"jaw_{side}"], arm.joints["grip" if side == "r" else "grip_l"]
        pin = np.array(jaw.point) + np.array(frame.point) - np.array(link.point)           # a parallelogram
        for angle in np.linspace(*grip.limits, 41):
            place = arm.place(arm.angles({"grip": float(angle)}))
            assert np.abs(moved(place[frame.id], [pin]) - moved(place[jaw.id], [pin])).max() < 1e-6
            assert np.abs(place[jaw.id][:3, :3] - np.eye(3)).max() < 1e-9


def test_angles_are_right_handed_and_count_from_where_it_is_drawn():
    arm = Linkage([Joint("a", "a", (0, 0, 0), (0, 0, 1), "x", ["y"], drawn=30)], ["x", "y"])
    assert np.allclose(moved(arm.place(arm.angles({}))["a"], [[1, 0, 0]]), [[1, 0, 0]])
    assert np.allclose(moved(arm.place(arm.angles({"a": 120}))["a"], [[1, 0, 0]]), [[0, 1, 0]])


def test_what_follows_counts_from_where_both_are_drawn():
    js = read([one(id="a", drawn=10), one(id="b", moves=["z"], drawn=5, limits=[-20, 20], follows={"joint": "a", "ratio": -2})], "xyz", [])
    arm = Linkage(js, "xyz")
    angles = arm.angles({"a": 30})
    assert angles == {"a": 30, "b": -35} and [(j.id, v) for j, v in arm.beyond(angles)] == [("b", -35)]
    assert np.allclose(arm.place(angles)["b"], joints.turn((0, 0, 0), (0, 0, 1), -40))


def test_an_axis_is_written_where_it_is_drawn_whatever_turned_before():
    js = read([{"id": "b", "axis": {"point": [1, 0, 0], "dir": [0, 0, 2]}, "base": "y", "moves": ["z"]},
               {"id": "a", "axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}, "base": "x", "moves": ["y"]}], "xyz", [])
    assert [j.id for j in js] == ["a", "b"]             # the one at the base first, however they are written
    arm = Linkage(js, "xyz")
    assert np.allclose(moved(arm.place({"a": 90, "b": 90})["b"], [[2, 0, 0]]), [[-1, 1, 0]])
    assert arm.chain("b") == ["a", "b"] and arm.links == {None: ["x"], "a": ["y"], "b": ["z"]}


def one(**more):
    return {"id": "j", "axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}, "base": "x", "moves": ["y"], **more}


@pytest.mark.parametrize("raw, words", [
    ({}, "写成一列"),
    ([one()] * 33, "最多 32 个"),
    ([one(id="a b")], "编号 id"),
    ([one(), one(id="J", moves=["z"])], "都叫 J"),
    ([one(limit=[0, 1])], "不认识的字段 'limit'"),
    ([{"id": "j", "base": "x", "moves": ["y"]}], "没写 axis"),
    ([one(axis={"point": [0, 0, 0], "dir": [0, 0, 0]})], "看不出朝哪边"),
    ([one(axis={"point": [0, 0], "dir": [0, 0, 1]})], "三个数"),
    ([one(axis={"point": [0, 0, float("nan")], "dir": [0, 0, 1]})], "三个数"),
    ([one(base="w")], "没有这个件"),
    ([one(moves=[])], "至少写一个件"),
    ([one(moves=["y", "w"])], "'w'，可是没有这个件"),
    ([one(moves=["y", "y"])], "写了两遍"),
    ([one(moves=["x", "y"])], "两边是同一个件"),
    ([one(), one(id="k")], "y 写进了两个关节（j 和 k）"),
    ([one(base="z"), one(id="k", base="y", moves=["z"])], "关节成了一个圈：j 装在 k 装在 j 上"),
    ([one(limits=[10, -10])], "最小, 最大"),
    ([one(limits=[0])], "最小, 最大"),
    ([one(drawn="0")], "drawn"),
    ([one(servo="sg90")], "不在 standard_parts 里"),
    ([one(follows={"joint": "k", "ratio": 1})], "没有这个关节"),
    ([one(follows={"joint": "j", "ratio": 1})], "就是它自己"),
    ([one(follows={"joint": "k", "ratio": 0}), one(id="k", moves=["z"])], "不为零"),
    ([one(follows={"joint": "k", "ratio": 1}, servo="s"), one(id="k", moves=["z"])], "不能再有自己的舵机"),
    ([one(), one(id="k", moves=["z"], follows={"joint": "j", "ratio": 1}), one(id="m", moves=["w2"], follows={"joint": "k", "ratio": 1})], "直接写成跟着 j"),
    ([one(**{"from": {"axis": "me"}})], "from"),
])
def test_a_wrong_joint_is_refused_and_says_why(raw, words):
    with pytest.raises(JointError, match="^.*" + words.replace("(", r"\(").replace("[", r"\[")):
        read(raw, ["x", "y", "z", "w2"], ["s"])


@pytest.mark.parametrize("raw, words", [([], "姿势名"), ({"a": 3}, "关节: 度数"), ({" ": {}}, "没有名字"), ({"a": {"k": 1}}, "没有这个关节"),
                                        ({"a": {"j": "1"}}, "单位是度"), ({"a": {"j": float("inf")}}, "单位是度"), ({"a": {"f": 1}}, "跟着 j 转的，不能单独定")])
def test_a_wrong_pose_is_refused_and_says_why(raw, words):
    js = read([one(), one(id="f", moves=["z"], follows={"joint": "j", "ratio": 1})], "xyz", [])
    with pytest.raises(JointError, match=words):
        read_poses(raw, js)


def test_parts_that_are_said_to_stand_still(tmp_path):
    pkg = load(two_boxes(tmp_path / "a", joints=[one()], fixed=["x"]))
    assert pkg.fixed == ["x"] and requirements.requirements(pkg)["fixed"] == ["x"]
    for n, (raw, words) in enumerate([("x", "一列"), (["w"], "没有这个件"), (["y"], "又写成跟着关节 j 转")]):
        with pytest.raises(PackageError, match=words):
            load(two_boxes(tmp_path / f"b{n}", joints=[one()], fixed=raw))


def two_boxes(root, schema="pac.assembly/2", **more):
    import hashlib
    root.mkdir()
    parts = {}
    for n, s in {"x": box(-5, 5, -5, 5, 0, 5), "y": box(-5, 5, -5, 5, 6, 11)}.items():
        bd.export_step(s, str(root / f"{n}.step"))
        parts[n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest()}
    (root / "assembly.json").write_text(json.dumps({"schema": schema, "units": "mm", "parts": parts, "steps": [{"id": "1", "action": "state", "installed": ["x", "y"]}], **more}), encoding="utf-8")
    return root


def test_joints_are_read_with_the_package_and_belong_to_what_is_agreed_on(tmp_path):
    pkg = load(two_boxes(tmp_path / "a", joints=[one(limits=[0, 90])], poses={"开": {"j": 90}}))
    assert pkg.joints[0].limits == (0, 90) and pkg.poses == {"开": {"j": 90}}
    assert requirements.requirements(pkg)["joints.j"]["limits"] == [0, 90]
    same = one(limits=[0, 90], label="门", drawn=0, axis={"point": [0, 0, 0], "dir": [0, 0, 3]}, **{"from": {"axis": "guess"}})
    assert requirements.requirements(load(two_boxes(tmp_path / "e", joints=[same])))["joints.j"] == requirements.requirements(pkg)["joints.j"]
    assert requirements.requirements(load(two_boxes(tmp_path / "f", joints=[one(limits=[0, 91])])))["joints.j"] != requirements.requirements(pkg)["joints.j"]
    plain = load(two_boxes(tmp_path / "b"))
    assert plain.joints == [] and plain.poses == {} and requirements.requirements(plain) == requirements.requirements(load(two_boxes(tmp_path / "g", joints=[])))
    turned = [read([one(moves=m)], "xyz", []) for m in (["y", "z"], ["z", "y"])]
    asked = []
    for pkg.joints in turned:
        asked.append(requirements.requirements(pkg)["joints.j"])
    assert asked[0] == asked[1]             # nor the order in which they are listed
    with pytest.raises(PackageError, match="两边是同一个件"):
        load(two_boxes(tmp_path / "c", joints=[one(moves=["x"])]))
    with pytest.raises(PackageError, match="joints"):
        load(two_boxes(tmp_path / "d", schema="pac.assembly/1", joints=[one()]))


def test_pose_on_the_command_line(tmp_path, capsys):
    root = two_boxes(tmp_path / "a", joints=[one(limits=[0, 90])], poses={"开": {"j": 90}})
    assert main(["pose", str(root), "开"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["angles"] == {"j": 90} and np.allclose(said["parts"]["y"], [[0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0]]) and np.allclose(said["parts"]["x"], np.eye(4)[:3])
    out = tmp_path / "o.step"
    assert main(["pose", str(root), "j=45", "--out", str(out)]) == 0
    assert bd.import_step(str(out)).bounding_box().max.X == pytest.approx(5 * 2 ** 0.5, abs=1e-6)
    capsys.readouterr()
    assert main(["pose", str(root), "j=100"]) == 0 and "限位是 0 到 90" in capsys.readouterr().err
    for wrong in ("关", "j=", "j=1,j=2", "k=1", "j=1_0", "j=nan", "j=１"):
        assert main(["pose", str(root), wrong]) == 3
    capsys.readouterr()
    assert main(["pose", str(root), "开", "--out", str(tmp_path / "nowhere" / "o.step")]) == 3
    assert "写不了" in (err := capsys.readouterr().err) and "Traceback" not in err
    (root / "y.step").write_text("nothing", encoding="utf-8")
    capsys.readouterr()
    assert main(["pose", str(root), "开"]) == 0 and list(json.loads(capsys.readouterr().out)["unusable"]) == ["y"]
    assert main(["pose", str(root), "开", "--out", str(out)]) == 0 and "没有摆上：y" in capsys.readouterr().err
    assert main(["pose", str(two_boxes(tmp_path / "b")), "开"]) == 3 and "没有写关节" in capsys.readouterr().err


def test_the_robot_package_adds_the_door(tmp_path):
    pkg = load(variant(tmp_path / "robot", robot=True))
    arm = Linkage(pkg.joints, pkg.parts)
    assert not [p.problem for p in pkg.parts.values() if p.problem] and arm.chain("door") == ["door"] and "bracket" not in pkg.parts
    place = arm.place(arm.angles({"door": 55}))["door"]
    box_ = pkg.parts["door"].shape.bounding_box()
    top = moved(place, [[*(box_.min + box_.max) / 2][:2] + [box_.max.Z]])[0]
    assert top[2] < box_.max.Z - 20                     # it opens downwards ...
    assert np.linalg.norm(top[:2]) > np.linalg.norm([*(box_.min + box_.max) / 2][:2])       # ... and out


def test_no_path_or_name_of_this_computer_is_in_the_files():
    for f in (*ARM.rglob("*.step"), *ARM.rglob("*.json"), *(HERE / "motion").glob("*.json")):
        assert b"/Users/" not in f.read_bytes() and b"/home/" not in f.read_bytes(), f.name


def test_most_is_what_the_format_says():
    assert f"最多 {joints.MOST} 个关节" in (HERE.parent / "docs" / "motion-format.md").read_text(encoding="utf-8")
