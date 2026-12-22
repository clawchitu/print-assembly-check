"""Write tests/motion/poses.json: where the engine puts every link of the arm. The web page is tested against the same file."""
import json
from pathlib import Path

from pac.joints import Linkage
from pac.package import load

HERE = Path(__file__).resolve().parent
PACKAGE = "fixtures/walle_arm_v11"


def poses() -> dict:
    pkg = load(HERE.parents[1] / PACKAGE)
    arm = Linkage(pkg.joints, pkg.parts)
    asked = pkg.poses | {"画的样子": {}, "肘往后折": {"elbow": -115}, "夹爪张到头": {"shoulder": 33.3, "elbow": -47.1, "wrist": 21.7, "grip": 58.5}}
    out = {}
    for name, pose in asked.items():
        angles = arm.angles(pose)
        out[name] = {"pose": pose, "angles": angles, "links": {link: m[:3].tolist() for link, m in arm.place(angles).items() if link}}
    return {"package": PACKAGE, "what": "links: {joint: 3 x 4 matrix of the parts it moves}, by tests/motion/make_poses.py", "poses": out}


if __name__ == "__main__":
    (HERE / "poses.json").write_text(json.dumps(poses(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
