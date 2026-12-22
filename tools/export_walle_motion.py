"""Export the right arm v1.1 of xiaobu-robot (walle) with its joints, and the outside of the robot it hangs on.

Read-only use of walle: the commit is unpacked into a temporary folder and imported from there.

    python tools/export_walle_motion.py <walle folder> <commit> fixtures/walle_arm_v11 tests/motion/walle_arm_v11.expected.json

The arm as it stands on a desk is the package. `robot/` in it holds the head, the body, the door and the fender next to the arm, in the
frame of the arm, and robot.json what they add to the description: tests/arm_v11.py makes the package of the whole robot of the two.
The expected places are vertices of the parts as the CAD code itself puts them together in each pose; this engine has no part in them.

Frame: as in tools/export_walle_arm.py. As drawn the upper arm hangs down, elbow and wrist are straight, the gripper is open 30 mm.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

DRAWN = (0.0, 0.0, 0.0, 30.0)                   # shoulder, forearm against the ground, wrist (degrees), opening of the gripper (mm)
POSES = {"垂下": (0, 0, 0, 30), "桌面收起": (60, 305, 0, 3), "举平": (90, 90, 0, 30), "够桌面": (106, 2, 0, 30),
         "放进百宝箱": (120, 60, 42, 26), "举高": (150, 115, -30, 40), "肩到头": (170, 170, 0, 62)}        # those of arm_v2_check.py
NAMED = {"举平": (90, 90, 0, 30), "歇手": (70, 90, -15, 8), "收手": (70, 175, -10, 20), "抬手": (100, 185, -20, 20)}      # CALM, STOW, LIFT of robot_v2.py
LABEL = {
    "shoulder_module": "肩模块", "shoulder_ring": "肩线盒", "servo_sh": "肩舵机", "bracket": "桌面支架", "bus_board": "总线转接板",
    "upper_arm": "大臂", "arm_cover": "大臂线槽盖", "pod": "肘舱", "end_cover": "肘舱端盖", "elbow_cap": "肘盖", "fairing": "大臂外盖", "horn_sh": "肩舵盘",
    "servo_el": "肘舵机", "hub_pcb": "三口板", "hub_plugs": "三口板的插头", "forearm": "小臂", "fore_cover": "小臂槽盖", "horn_el": "肘舵盘", "servo_wr": "手腕舵机",
    "palm": "手掌", "palm_plate": "手掌底板", "wrist_cap": "手腕盖", "link_a_r": "右内连杆", "link_a_l": "左内连杆", "link_b_r": "右外连杆框", "link_b_l": "左外连杆框",
    "jaw_r": "右夹板", "jaw_l": "左夹板", "pad_r": "右硅胶垫", "pad_l": "左硅胶垫", "la_cap": "左连杆压盖", "la_plate": "右连杆垫板", "servo_gr": "夹爪舵机",
    "horn_gr": "夹爪舵盘", "horn_wr": "手腕舵盘", "ring_screw": "肩线盒 M2×6", "mod_screw": "肩模块 M3×8", "fair_screw": "外盖 M2×8", "sh_m3x30": "肩 M3×30",
    "ac_screw": "线槽盖 M2×6", "pod_screw": "肘舱 M3×10", "pod_insert": "肘舱铜螺母", "el_pa2": "肘舵机小自攻", "end_screw": "端盖 M2×8", "el_m3x20": "肘 M3×20",
    "fc_screw": "小臂槽盖 M2×8", "wr_screw": "手腕舵机 M2×8", "plate_screw": "底板 M2×10", "la_cap_screw": "压盖 M2×6", "pin_ja": "夹板 A 销", "pin_jb": "夹板 B 销",
    "pin_bt": "外连杆上销", "pin_bb": "外连杆下销",
    "body": "车身", "door": "百宝箱门", "door_handle": "门把手", "door_cheek_m1": "门左侧板", "door_cheek_1": "门右侧板", "fender_1": "右护板", "head_shell": "头壳",
    "head_ear_1": "右耳", "head_visor": "护目镜"}
ROBOT = [n for n in ("body", "door", "door_handle", "door_cheek_m1", "door_cheek_1", "fender_1", "head_shell", "head_ear_1", "head_visor")]
MODEL = {"servo_sh": "envelope", "servo_el": "envelope", "servo_wr": "envelope", "servo_gr": "envelope", "horn_gr": "envelope",
         "horn_wr": "schematic", "horn_sh": "schematic", "horn_el": "schematic", "hub_pcb": "schematic", "hub_plugs": "schematic", "bus_board": "schematic"}


def plain(name: str) -> str:
    return name.replace("-", "m")


def label(name: str) -> str:
    if name in LABEL:
        return LABEL[name]
    stem = max((k for k in LABEL if name.startswith(k + "_")), key=len)
    return f"{LABEL[stem]} {name[len(stem) + 1:]}"


def corners(shape) -> list[list[float]]:
    """Up to four vertices, far from each other: enough to see any turn of the part."""
    at = [tuple(v.center()) for v in shape.vertices()]
    out = [min(at)]
    while len(out) < min(4, len(at)):
        out.append(max(at, key=lambda p: min(math.dist(p, q) for q in out)))
    return [at.index(p) for p in out]


def main(walle: str, commit: str, dest: str, expected: str) -> None:
    dest = Path(dest)
    with tempfile.TemporaryDirectory(prefix="walle-") as tmp:
        tarfile.open(fileobj=io.BytesIO(subprocess.run(["git", "-C", walle, "archive", commit, "cad"], check=True, capture_output=True).stdout)).extractall(tmp, filter="data")
        sys.dont_write_bytecode = True
        sys.path[:0] = [f"{tmp}/cad/stage2", f"{tmp}/cad/stage1", f"{tmp}/cad"]
        import arm_v2 as V
        import build123d as bd
        import robot_v2 as T
        A, L = V.A, V.L

        def solid(s):
            return s.solids()[0] if len(s.solids()) == 1 else bd.Compound(children=list(s.solids()))

        def save(shape, file: Path) -> dict:
            file.parent.mkdir(parents=True, exist_ok=True)
            bd.export_step(solid(shape), str(file), timestamp="2026-12-22T00:00:00")
            return {"file": file.relative_to(dest).as_posix(), "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}

        def row(name, role) -> dict:
            kind = "standard" if role == "metal" and not name.startswith("horn") else "bought" if role in ("metal", "servo", "board", "plug") else "printed"
            return {"kind": kind, "label": label(name), **({"model": MODEL[name]} if name in MODEL else {})}

        groups = V.groups(DRAWN, True)
        parts, home = {}, {}
        for g in "AUFH":
            for n, role, s in groups[g]:
                n = plain(n)
                parts[n] = save(s, dest / f"{n}.step") | row(n, role)
                home[n] = g
        hand = A.frames(0.0, 0.0, 0.0)[2]
        opened = {k: A.grip_angle(k) for k in {p[3] for p in (*POSES.values(), *NAMED.values(), DRAWN)} | {0, 62}}
        a0 = opened[30]

        def at(x, y):
            p = (hand * bd.Pos(x, y, 0)).position
            return [round(v, 9) + 0.0 for v in p]
        z = hand.to_axis().direction if hasattr(hand, "to_axis") else bd.Plane(hand).z_dir
        out_of = [round(-v, 9) + 0.0 for v in z]                      # the right link swings outwards around this
        said = {"axis": "person", "moves": "person", "limits": "person"}
        turning = {"grip": {"link_a_r", "la_plate", "horn_gr"}, "grip_l": {"link_a_l"}, "frame_r": {"link_b_r"}, "frame_l": {"link_b_l"},
                   "jaw_r": {"jaw_r", "pad_r", "pin_ja_r", "pin_jb_r"}, "jaw_l": {"jaw_l", "pad_l", "pin_ja_l", "pin_jb_l"}}
        fingers = set().union(*turning.values())
        of = lambda g: [n for n, k in home.items() if k == g and n not in fingers]          # noqa: E731
        bxv, bh = L.ab
        s, c = math.sin(math.radians(a0)), math.cos(math.radians(a0))
        ll = A.ap.link_len
        elbow = -A.ap.upper_len
        joints = [
            {"id": "shoulder", "label": "肩", "axis": {"point": [0, 0, 0], "dir": [1, 0, 0]}, "base": "shoulder_module", "moves": of("U"), "drawn": 0, "limits": [0, 170], "servo": "sts3215", "from": said},
            {"id": "elbow", "label": "肘", "axis": {"point": [0, 0, elbow], "dir": [1, 0, 0]}, "base": "upper_arm", "moves": of("F"), "drawn": 0, "limits": [-V.EL_RANGE, V.EL_RANGE], "servo": "sts3215", "from": said},
            {"id": "wrist", "label": "手腕", "axis": {"point": [L.uf, 0, elbow - A.ap.fore_len], "dir": [0, 1, 0]}, "base": "forearm", "moves": of("H"), "drawn": 0, "limits": list(V.WRIST), "servo": "sc09", "from": said},
            {"id": "grip", "label": "夹爪", "axis": {"point": at(L.a_x, L.hs), "dir": out_of}, "base": "palm", "moves": sorted(turning["grip"]), "drawn": round(a0, 9),
             "limits": [round(opened[0], 6), round(opened[62], 6)], "servo": "sc09", "from": said}]
        for jid, zh, x, y, base, ratio in (
                ("grip_l", "左内连杆", -L.a_x, L.hs, "palm", -1), ("frame_r", "右外连杆框", L.a_x + bxv, L.hs + bh, "palm", 1), ("frame_l", "左外连杆框", -L.a_x - bxv, L.hs + bh, "palm", -1),
                ("jaw_r", "右夹板", L.a_x + ll * s, L.hs + ll * c, "link_a_r", -1), ("jaw_l", "左夹板", -L.a_x - ll * s, L.hs + ll * c, "link_a_l", 1)):
            joints.append({"id": jid, "label": zh, "axis": {"point": at(x, y), "dir": out_of}, "base": base, "moves": sorted(turning[jid]), "drawn": round(ratio * a0, 9),
                           "follows": {"joint": "grip", "ratio": ratio}, "from": {"axis": "person", "moves": "person"}})
        angles = lambda p: {"shoulder": p[0], "elbow": p[1] - p[0], "wrist": p[2], "grip": round(opened[p[3]], 9)}        # noqa: E731
        source = {"project": "小布同学 xiaobu-robot（https://github.com/clawchitu/xiaobu-robot）", "walle_commit": commit, "exported_by": "tools/export_walle_motion.py"}
        (dest / "assembly.json").write_text(json.dumps({
            "schema": "pac.assembly/2", "name": "小布右手臂 v1.1（会动的）", "units": "mm", "version": {"name": "v1.1（2026-12-21）"},
            "frame": "原点在肩轴和安装面的交点，X 向外，Y 向前，Z 向上；大臂朝下、肘伸直、手腕正、夹爪张开 30", "source": source, "parts": parts,
            "standard_parts": {"sts3215": {"label": "STS3215"}, "sc09": {"label": "SC09"}},
            "gears": [{"id": "grip", "module": 1.0, "pressure_angle": 20, "addendum_coef": 1.0, "a": {"part": "link_a_r", "teeth": 12, "axis": {"point": at(L.a_x, L.hs), "dir": out_of}},
                       "b": {"part": "link_a_l", "teeth": 12, "axis": {"point": at(-L.a_x, L.hs), "dir": out_of}}}],
            "joints": joints, "poses": {n: angles(p) for n, p in NAMED.items()},
            "steps": [{"id": "1", "title": "装好的样子", "action": "state", "installed": list(parts)}],
            "notes": ["这一份只用来查动起来碰不碰，没写装配步骤和孔。舵机、舵盘、板子是示意件。"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        here = T.FRAME.inverse()
        outside = {plain(n): (role, s) for n, role, s in T.base(T.POSES["rest"]) if plain(n) in ROBOT}
        extra = {n: save(here * outside[n][1], dest / "robot" / f"{n}.step") | row(n, outside[n][0]) for n in ROBOT}
        hinge = here * bd.Pos(0, T.P.front_y + T.P.door_t / 2 - 0.5, T.P.hinge_z) * bd.Rot(0, 0, 0)
        way = bd.Plane(hinge).x_dir
        (dest / "robot" / "robot.json").write_text(json.dumps({
            "parts": extra, "joints": [{"id": "door", "label": "门", "axis": {"point": [round(v, 9) for v in hinge.position], "dir": [round(-v, 9) + 0.0 for v in way]},
                                        "base": "body", "moves": [n for n in ROBOT if n.startswith("door")], "drawn": 0, "limits": [0, 55], "from": said}],
            "fixed": ["fender_1"], "without": ["bracket", "bus_board"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

        drawn = {plain(n): solid(s) for g in "AUFH" for n, _, s in groups[g]}
        which = {n: corners(s) for n, s in drawn.items()}
        spots = lambda s, n: [[round(v, 8) + 0.0 for v in s.vertices()[k].center()] for k in which[n]]         # noqa: E731
        posed = {}
        for name, p in POSES.items():
            g = V.groups(tuple(map(float, p)), True)
            posed[name] = {"angles": angles(p), "parts": {plain(n): spots(solid(s), plain(n)) for k in "AUFH" for n, _, s in g[k]}}
        Path(expected).parent.mkdir(parents=True, exist_ok=True)
        Path(expected).write_text(json.dumps({"what": "Vertices of the parts as the CAD code of the arm places them, by " + source["exported_by"], "walle_commit": commit,
                                              "drawn": {n: spots(s, n) for n, s in drawn.items()}, "poses": posed}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        print(len(parts), "parts of the arm,", len(extra), "of the robot")


if __name__ == "__main__":
    main(*sys.argv[1:])
