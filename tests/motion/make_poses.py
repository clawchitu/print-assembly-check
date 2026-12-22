"""Write tests/motion/poses.json: where the engine puts every link of the arm. The web page is tested against the same file."""
import json
from pathlib import Path

from pac import moves
from pac.joints import Linkage
from pac.package import load

HERE = Path(__file__).resolve().parent
PACKAGE = "fixtures/walle_arm_v11"


MOTION = {"schema": "pac.motion/1", "name": "抬手", "start": "歇手", "rows": [{"to": "收手", "speed": 40, "hold": 0.5}, {"to": {"shoulder": 95, "grip": 40}, "seconds": 1.5}, {"to": "抬手", "speed": 25}]}


def poses() -> dict:
    pkg = load(HERE.parents[1] / PACKAGE)
    arm = Linkage(pkg.joints, pkg.parts)
    asked = pkg.poses | {"画的样子": {}, "肘往后折": {"elbow": -115}, "夹爪张到头": {"shoulder": 33.3, "elbow": -47.1, "wrist": 21.7, "grip": 58.5}}
    out = {}
    for name, pose in asked.items():
        angles = arm.angles(pose)
        out[name] = {"pose": pose, "angles": angles, "links": {link: m[:3].tolist() for link, m in arm.place(angles).items() if link}}
    motion = moves.read(MOTION, pkg, arm)
    moments = []
    for t in (0.0, 1.0, motion.rows[0].end, motion.rows[0].end + 0.25, motion.rows[1].start + 0.4, motion.rows[1].end, motion.rows[2].start + 0.1, motion.seconds):
        angles = motion.at(t)
        moments.append({"t": t, "angles": angles, "links": {link: m[:3].tolist() for link, m in arm.place(angles).items() if link}})
    return {"package": PACKAGE, "what": "links: {joint: 3 x 4 matrix of the parts it moves}, by tests/motion/make_poses.py", "poses": out, "motion": {"table": MOTION, "seconds": motion.seconds, "moments": moments}}


if __name__ == "__main__":
    (HERE / "poses.json").write_text(json.dumps(poses(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
