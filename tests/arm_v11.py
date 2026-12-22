"""The right arm v1.1 with its joints: on the desk, and on the robot."""
import json
import shutil
from functools import lru_cache
from pathlib import Path

from pac.package import load

ARM = Path(__file__).resolve().parents[1] / "fixtures" / "walle_arm_v11"


@lru_cache
def desk():
    return load(ARM)


def variant(root, change=None, robot=False):
    """A copy of the package. `robot`: hung on the robot instead of the desk. `change(data)` alters the description."""
    root.mkdir(parents=True)
    data = json.loads((ARM / "assembly.json").read_text(encoding="utf-8"))
    if robot:
        more = json.loads((ARM / "robot" / "robot.json").read_text(encoding="utf-8"))
        for n in more["without"]:
            del data["parts"][n]
        data["parts"] |= more["parts"]
        data["joints"] += more["joints"]
        data["fixed"] = more["fixed"]
        data["steps"][0]["installed"] = list(data["parts"])
    if change:
        change(data)
    for p in data["parts"].values():
        to = root / p["file"]
        to.parent.mkdir(exist_ok=True)
        if not to.exists():
            shutil.copyfile(ARM / p["file"], to)
    (root / "assembly.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return root
