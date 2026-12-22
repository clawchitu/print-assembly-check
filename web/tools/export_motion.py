"""The moving sample of the site: Xiaobu's right arm with the elbow limits it had before they were measured, and what the engine says of two motions.

    uv run python web/tools/export_motion.py <new folder>
    cd web && npm run add-motion -- <the same folder, from the root of the disk on> walle_arm

The engine is run here, on the very motions that are written down, so a motion cannot end up with the result of another one.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from export_meshes import export_meshes
from pac import moves
from pac.package import load

ARM = Path(__file__).resolve().parents[2] / "fixtures" / "walle_arm_v11"
NAME = "小布右手臂 v1.1（旧限位，不含桌面支架和总线板）"
WITHOUT = ("bracket", "bus_board")         # the desk stand and the bus board: named in NAME
ELBOW = [-125, 125]                        # before it was measured; ±115 is what it is now


def motion(elbow: float) -> dict:
    return {"schema": "pac.motion/1", "name": "往后收", "start": "举平", "rows": [
        {"to": {"shoulder": 10, "elbow": 0}, "seconds": 2, "hold": 0.5}, {"to": {"elbow": elbow}, "seconds": 4}, {"to": "歇手", "seconds": 3}]}


MOTIONS = motion(-125), motion(-115)


def arm(root: Path) -> dict:
    """The package of the sample, written to `root`. Returns what is in its assembly.json."""
    shutil.copytree(ARM, root)
    d = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    d["name"] = NAME
    for n in WITHOUT:
        del d["parts"][n]
        d["steps"][0]["installed"].remove(n)
    next(j for j in d["joints"] if j["id"] == "elbow")["limits"] = ELBOW
    (root / "assembly.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def main(out: Path) -> None:
    package = out / "package"
    d = arm(package)
    export_meshes(package, out)
    hashes = {k: p["sha256"] for k, p in json.loads((out / "assembly.json").read_text(encoding="utf-8"))["parts"].items()}
    pkg, motions = load(package), []
    for m in MOTIONS:
        checked = moves.check(pkg, m, patience=1800)
        print(checked["summary_zh"])
        motions.append({"motion": m, "checked": checked})
    (out / "motion.json").write_text(json.dumps({
        "schema": "pac.web-motion/1", "name": NAME,
        "parts": {k: {"label": p.get("label", k), "kind": p.get("kind"), "sha256": hashes[k]} for k, p in d["parts"].items()},
        "joints": d["joints"], "poses": d.get("poses", {}), "motions": motions}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
