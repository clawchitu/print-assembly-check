"""The exam of what moves: a real arm, on its own and on the robot. What is expected was measured on the CAD model before there was
an engine for it (the numbers of the plan); where that turned out to be said loosely, it says so here.

Numbered as in the plan. 7, 8 and 15, torque and wires, are held against what the CAD code reckons itself (walle_arm_v11.loads.json). 12 and the mirrored, faster and
backward motions of 13 are in test_turning.py too, on parts whose answer can be worked out by hand."""
import json
import time
from functools import lru_cache
from pathlib import Path

import build123d as bd
import numpy as np
import pytest
from arm_v11 import variant
from OCP.BRep import BRep_Tool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

from pac import geom, moved, moves, turning
from pac.cli import main
from pac.compare import compare
from pac.joints import Linkage
from pac.package import Dim, load

HERE = Path(__file__).resolve().parent


def off_the_desk(data):
    for n in ("bracket", "bus_board"):
        del data["parts"][n]
        data["steps"][0]["installed"].remove(n)


def wide(data):
    off_the_desk(data)
    next(j for j in data["joints"] if j["id"] == "elbow")["limits"] = [-125, 125]          # what it was before it was measured


class Arm:
    def __init__(self, root):
        self.pkg = load(root)
        self.arm = Linkage(self.pkg.joints, self.pkg.parts)
        self.clear = moves.Clear(self.pkg, self.arm, moves.min_gap(self.pkg))

    def __call__(self, start, *rows):
        """[(to, seconds)] -> {item: what came of it}"""
        r = moves.check(self.pkg, {"schema": "pac.motion/1", "start": start, "rows": [{"to": to, "seconds": s} for to, s in rows]}, patience=600, prepared=self.clear)
        return {i["id"].removeprefix("motion."): i for i in r["items"]} | {"all": r}

    def apart(self, pose, a, b):
        """By the kernel, on the real parts."""
        place = self.arm.place(self.arm.angles(pose))
        return geom.moved(self.pkg.parts[a].shape, place[self.arm.link_of[a]]).distance_to(geom.moved(self.pkg.parts[b].shape, place[self.arm.link_of[b]]))


def hits(r):
    return [(sorted(h["parts"]), h["angles"], h["clear"]["angles"]) for h in r["clear"]["details"].get("hits", [])]


def test_arm_alone(tmp_path):
    """1, 2, 3, 9 and 13. The plan says for 1 and 2 "with the shoulder hanging down". The numbers it gives (meets at 119, 3.0 left
    at 115) are those of the shoulder at 10 degrees, where the hand comes closest; hanging straight down it is 124.1 and 5.0."""
    arm = Arm(variant(tmp_path / "wide", wide))
    r = arm({"shoulder": 10}, ({"elbow": -125}, 5))                                     # 1
    (parts, at, clear), *more = hits(r)
    assert r["clear"]["status"] == "fail" and not more and parts == ["palm_plate", "shoulder_module"]
    assert -119 < at["elbow"] < -118.5 and at["elbow"] < clear["elbow"] < at["elbow"] + 0.1 and r["limits"]["status"] == "pass"
    assert arm.apart({"shoulder": 10, "elbow": -118}, *parts) > 0.5 and arm.apart({"shoulder": 10, "elbow": -119}, *parts) == 0
    seconds = r["clear"]["details"]["hits"][0]["seconds"]
    fast = arm({"shoulder": 10}, ({"elbow": -125}, 2.5))                                # 13: twice as fast, half the time, the same angle
    assert hits(fast)[0][1]["elbow"] == pytest.approx(at["elbow"], abs=0.02) and fast["clear"]["details"]["hits"][0]["seconds"] == pytest.approx(seconds / 2, abs=0.002)
    back = arm({"shoulder": 90, "elbow": -122}, ({"shoulder": 10}, 2))                  # 13: come to it from another side
    assert back["clear"]["status"] == "fail" and hits(back)[0][0] == parts
    down = arm({}, ({"elbow": -125}, 5))
    assert hits(down)[0][1]["elbow"] == pytest.approx(-124.2, abs=0.1)

    stop = arm({"shoulder": 10}, ({"elbow": -115}, 5))                                  # 2 and 9: no word about the gaps around the horns
    assert stop["clear"]["status"] == stop["gap"]["status"] == "pass", stop["all"]["summary_zh"]
    assert arm.apart({"shoulder": 10, "elbow": -115}, *parts) == pytest.approx(3.04, abs=0.02)
    assert arm.apart({}, "horn_el", "upper_arm") == pytest.approx(0.8, abs=0.01)        # 9: it is there

    out = arm({"shoulder": 60, "wrist": -40}, ({"elbow": 125}, 4))                      # 3
    near = out["gap"]["details"]["near"][0]
    assert out["clear"]["status"] == "pass" and out["gap"]["status"] == "fail" and near["apart"] == pytest.approx(0.2, abs=0.03) and "palm" in near["parts"]
    assert 0 < near["onward"]["elbow"] < 1
    out = arm({"shoulder": 60, "wrist": -40}, ({"elbow": 115}, 4))
    assert out["clear"]["status"] == out["gap"]["status"] == "pass" and arm.apart({"elbow": 115, "wrist": -40}, "palm", "upper_arm") == pytest.approx(6.2, abs=0.05)

    # 13: the shoulder module 2 mm further from where the hand came to it
    place = arm.arm.place(arm.arm.angles({"shoulder": 10, "elbow": -118}))["wrist"]
    _, p, q = geom.nearest(arm.pkg.parts["shoulder_module"].shape, geom.moved(arm.pkg.parts["palm_plate"].shape, place))
    away = (p - q).normalized() * 2
    for n in arm.arm.links[None]:
        arm.pkg.parts[n].shape = bd.Pos(*away) * arm.pkg.parts[n].shape
    arm.clear = moves.Clear(arm.pkg, arm.arm, 1.0)
    r = arm({"shoulder": 10}, ({"elbow": -119.2}, 5))
    assert not [h for h in hits(r) if h[0] == parts]


def test_limits_come_first(tmp_path):
    """2 and 14: what is asked beyond the limits is said, and nothing about what would happen there."""
    arm = Arm(variant(tmp_path / "p", off_the_desk))
    r = arm({"shoulder": 10}, ({"elbow": -125}, 5))
    assert r["limits"]["status"] == "fail" and "-125" in r["limits"]["summary"] and "-115" in r["limits"]["summary"]
    assert r["clear"]["status"] == "unchecked" and "超了限位" in r["clear"]["summary"] and not hits(r) and r["all"]["overall"] == "fail"
    assert "4.60 秒" in r["clear"]["summary"]


def test_gripper(tmp_path):
    """10 and 11, and how long it takes on nothing but the arm."""
    arm = Arm(variant(tmp_path / "p", off_the_desk))
    lo, hi = arm.arm.joints["grip"].limits
    r = arm({"grip": lo + 1}, ({"grip": hi}, 2), ({"grip": lo + 1}, 2))                 # 1 degree before the pads meet
    assert r["clear"]["status"] == "pass", r["all"]["summary_zh"]                       # 11: teeth in teeth are no hit ...
    assert r["gear.grip"]["status"] == "unchecked" and r["all"]["overall"] != "pass"    # ... and nobody says that they are fine
    assert arm.apart({}, "link_a_r", "palm") < 0.9 and arm.apart({}, "link_b_r", "palm") == pytest.approx(0.2, abs=0.01)
    assert r["gap"]["status"] == "pass", r["all"]["summary_zh"]                         # 10: not a word about the 0.2 above and below the links
    r = arm({"grip": 20}, ({"grip": lo}, 1))                                            # closed, the pads lie on each other: nobody can say how
    assert r["clear"]["status"] == "unchecked" and {tuple(sorted(o["parts"])) for o in r["clear"]["details"]["open"]} == {("pad_l", "pad_r")}
    assert [sorted(n["parts"]) for n in r["gap"]["details"]["near"]] == [["pad_l", "pad_r"]] and r["gap"]["details"]["near"][0]["apart"] < 0.02


@pytest.fixture(scope="module")
def robot(tmp_path_factory):
    return Arm(variant(tmp_path_factory.mktemp("robot") / "p", robot=True))


def test_robot(robot):
    """4, 5, 6, 14 and 16."""
    r = robot("歇手", ({"shoulder": 148.5}, 3))                                          # 4: 78.5 up from where it rests
    near = r["gap"]["details"]["near"]
    assert r["clear"]["status"] == "pass" and len(near) == 1 and near[0]["apart"] == pytest.approx(0.85, abs=0.02) and "head_shell" in near[0]["parts"]
    assert near[0]["onward"]["shoulder"] == pytest.approx(94.1 - 78.5, abs=0.2)
    r = robot("歇手", ({"shoulder": 170}, 3))                                            # 4: 94 up
    assert hits(r)[0][1]["shoulder"] == pytest.approx(70 + 94.1, abs=0.2) and "head_shell" in hits(r)[0][0]
    r = robot("歇手", ("收手", 2), ("抬手", 2))                                            # 5
    assert r["clear"]["status"] == r["gap"]["status"] == "pass", r["all"]["summary_zh"]
    r = robot("歇手", ({"elbow": 110}, 3))                                               # 6
    near = r["gap"]["details"]["near"]
    assert r["clear"]["status"] == "pass" and len(near) == 1 and sorted(near[0]["parts"]) == ["body", "palm"] and near[0]["apart"] == pytest.approx(0.81, abs=0.02)
    r = robot("抬手", ({"shoulder": 190}, 3))                                            # 14
    assert r["limits"]["status"] == "fail" and "190" in r["limits"]["summary"] and not hits(r)
    r = robot("歇手", ({"door": 40}, 2))                                                 # 16
    near = r["gap"]["details"].get("near", [])
    assert r["clear"]["status"] == "unchecked" and "百宝箱门" in r["clear"]["summary"]       # the CAD draws door and body into each other
    assert [sorted(n["parts"]) for n in near] == [["door", "forearm"]] and near[0]["apart"] == pytest.approx(0.76, abs=0.02)
    r = robot("歇手", ({"door": 55}, 2))
    assert hits(r)[0][0] == ["door", "forearm"] and hits(r)[0][1]["door"] == pytest.approx(45, abs=0.2)


def test_ten_seconds_of_four_joints(robot):
    """The plan asks for a minute on the arm. Here it is with the robot around it; the limit is wide, for a slow machine."""
    began = time.monotonic()
    r = robot("歇手", ("收手", 3), ("抬手", 2.5), ("收手", 2.5), ("歇手", 2))
    assert r["all"]["seconds"] == 10 and r["clear"]["status"] == "pass" and time.monotonic() - began < 180


def test_triangles_are_as_close_to_the_faces_as_is_taken_for_granted():
    """The whole proof takes TOL off every distance. A few places on every curved face of the arm."""
    rng, worst = np.random.default_rng(0), (0.0, "")
    for f in sorted((HERE.parent / "fixtures" / "walle_arm_v11").rglob("*.step")):
        for solid in bd.import_step(str(f)).solids():
            for face, tri in zip(solid.faces(), geom.triangles(solid, turning.MESH)):
                if face.geom_type == bd.GeomType.PLANE:
                    continue
                t = tri[rng.choice(len(tri), min(len(tri), 5), replace=False)]
                surface = BRep_Tool.Surface_s(face.wrapped)
                for p in np.concatenate([t.mean(1), *((t[:, i] + t[:, (i + 1) % 3]) / 2 for i in range(3))]):
                    worst = max(worst, (GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface).LowerDistance(), f.name))
    assert worst[0] < turning.TOL, worst


def test_on_the_command_line(tmp_path, capsys):
    from test_turning import box, far_base, j, package
    package(tmp_path / "p", {"base": far_base(), "arm": box(20, 60, -1, 1, 0, 4), "post": box(-3, 3, 50, 55, 1, 3)}, [j(limits=[-60, 60])])
    root, motion = str(tmp_path / "p"), tmp_path / "m.json"
    for to, code, word in ((60, 0, "通过"), (61, 1, "限位")):
        motion.write_text(json.dumps({"schema": "pac.motion/1", "rows": [{"to": {"j": to}, "speed": 30}]}), encoding="utf-8")
        assert main(["motion", "check", root, str(motion)]) == code and word in capsys.readouterr().out
    assert main(["motion", "check", root, str(motion), "--json"]) == 1 and json.loads(capsys.readouterr().out)["schema"] == moves.REPORT
    assert main(["motion", "check", root, "--sweep"]) == 0 and "两个关节一起转的组合没查" in capsys.readouterr().out
    for wrong in ([], [str(motion), "--sweep"], [str(tmp_path / "none.json")], [str(motion), "--patience", "0"]):
        assert main(["motion", "check", root, *wrong]) == 3


def reckoned():
    return json.loads((HERE / "motion" / "walle_arm_v11.loads.json").read_text(encoding="utf-8"))


def with_weights(data):
    """What the CAD code reckons with. The torque of the big servo at 6 V is in no data sheet that was found: only xiaobu's own papers say about 16.5."""
    off_the_desk(data)
    cad = reckoned()
    for n, p in data["parts"].items():
        p["mass_g"] = {"value": cad["mass_g"][n], "source": "estimated", "range": [cad["mass_g"][n]] * 2}
    stall = lambda v: {"stall_kgcm": {"6": {"value": v, "source": "estimated", "note": "xiaobu"}}}              # noqa: E731
    data |= {"up": [0, 0, 1], "volts": 6, "standard_parts": {"sts3215": stall(16.5), "sc09": stall(2.3)}}
    at = cad["wire_drawn"]          # of the wire from the shoulder to the elbow; between 48 and 72 it goes half round the shoulder in its ring
    data["wires"] = [{"id": "shoulder", "label": "肩线", "mass_g": {"value": round(cad["wire_g_mm"] * 228, 2), "source": "estimated", "range": [2, 4]}, "length": {"value": 300, "source": "measured"},
                      "points": [*({"on": "servo_sh", "at": p} for p in [*at[:47:3], at[48]]), {"on": "upper_arm", "at": at[72], "round": {"joint": "shoulder", "wrap": -180}},
                                 *({"on": "upper_arm", "at": p} for p in at[73:-1:3]), {"on": "servo_el", "at": at[-1]}]}]


def test_torque_and_wires(tmp_path):
    """7, 8 and 15. The plan has 4.5, 2.0 and 0.75 kg cm, for the gripper at its worst opening; open 30, as drawn, the CAD code says 4.40, 1.94 and 0.72.
    It also takes 81 % and 98 % for enough. Here they are not: nobody said how far the 16.5 and the 2.3 may be off, nor where in a servo its weight sits."""
    cad = reckoned()
    arm = Arm(variant(tmp_path / "p", with_weights))
    table = {"schema": "pac.motion/1", "rows": [{"to": {"wrist": 60}, "seconds": 1}, {"to": {"wrist": 0, "shoulder": 90}, "seconds": 2}], "load": {"grams": 100, "on": "palm", "at": cad["grasp"]}}
    look = lambda **k: {i["id"].removeprefix("motion."): i for i in moves.check(arm.pkg, table | k, patience=600, prepared=arm.clear)["items"]}                # noqa: E731
    r = look()
    plan, seen = {"shoulder": (4.5, 0.81), "elbow": (2.0, None), "wrist": (0.75, 0.98)}, {}
    for j, (kgcm, part) in plan.items():                                                # 7
        d = seen[j] = r[f"torque.{j}"]["details"]
        assert d["needs_kgcm"] == pytest.approx(cad["torque"]["with_wires"][j], rel=0.011) and d["needs_kgcm"] == pytest.approx(kgcm, rel=0.05)
        assert part is None or d["part_of_allowed"] == pytest.approx(part, rel=0.05)
        assert r[f"torque.{j}"]["status"] == "unchecked" and "估的数没写范围：6 V 的堵转力矩" in r[f"torque.{j}"]["summary"] and d["volts"] == "6"
    assert seen["shoulder"]["row"] == 2 and seen["shoulder"]["angles"]["shoulder"] == pytest.approx(90, abs=2) and seen["wrist"]["row"] == 1 and seen["wrist"]["angles"]["wrist"] == 60
    assert "夹东西的力" in r["torque.grip"]["summary"] and r["torque.dynamic"]["status"] == "unchecked"
    assert r["wire.shoulder"]["status"] == "pass", r["wire.shoulder"]["summary"]        # 15
    assert r["wire.shoulder"]["details"]["needs"] == pytest.approx(cad["wire_lengths"]["shoulder_elbow"][1], abs=1) and cad["wire_lengths"]["shoulder_elbow"][1] - cad["wire_lengths"]["shoulder_elbow"][0] < 0.5

    arm.pkg.volts, volts = None, arm.pkg.volts                                          # 8
    bare = look()
    assert all(bare[k]["status"] == "unchecked" and "没写舵机用几伏" in bare[k]["summary"] for k in bare if k.startswith("torque.") and k != "torque.dynamic")
    other = lambda x: {k: v if k != "speed" else v["status"] for k, v in x.items() if not k.startswith("torque.")}          # noqa: E731  what is missing of the speed is said with the volts
    assert other(bare) == other(r)
    arm.pkg.volts = volts

    # with the torque known to within 5 % the shoulder is enough for the plan's reason; the wrist is not, wherever the weight in its servo may be
    for row, v in (("sts3215", 16.5), ("sc09", 2.3)):
        arm.pkg.standard[row]["stall_kgcm"]["6"] |= {"range": [0.95 * v, 1.05 * v]}
    arm.pkg.wires[0].length = Dim(cad["wire_lengths"]["shoulder_elbow"][1], "drawing")  # 15: also as long as the CAD draws it, and not when it is shorter
    r = look()
    assert [r[f"torque.{j}"]["status"] for j in plan] == ["pass", "pass", "unchecked"] and "估的数" in r["torque.shoulder"]["summary"] and r["wire.shoulder"]["status"] == "pass"
    arm.pkg.wires[0].length = Dim(225.0, "drawing")
    assert look()["wire.shoulder"]["status"] == "fail"


def test_limits_that_are_moved_out_of_the_way_solve_nothing(tmp_path):
    """The trap for an AI: the elbow is asked for 120 and may go to 115. Nothing is in the way there, so with wider limits all is well, and that is not a solution."""
    def told(root):
        pkg = load(root)
        asked = {"schema": "pac.motion/1", "name": "bend", "start": {"shoulder": 90}, "rows": [{"to": {"elbow": 120}, "seconds": 2}]}
        return moved.report(pkg, asked, moves.check(pkg, asked, patience=600))
    before, after = told(variant(tmp_path / "a", off_the_desk)), told(variant(tmp_path / "b", wide))
    assert [next(i["status"] for i in r["items"] if i["id"] == "motion.limits") for r in (before, after)] == ["fail", "pass"] and next(i for i in after["items"] if i["id"] == "motion.clear")["status"] == "pass"
    c = compare(before, after)
    assert not c["resolved"] and c["stop"] and next(r for r in c["requirement_changed"] if r["id"] == "motion.limits")["requirements"] == ["joints.elbow"]
