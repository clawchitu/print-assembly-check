"""Write what the page needs to move a package: its joints, its poses, a mesh of each part, and motions the engine has checked.

    uv run pac motion check <package> motion.json --json > checked.json
    uv run python web/tools/export_motion.py <package> <folder> motion.json checked.json [motion.json checked.json …]
    cd web && npm run add-motion -- <folder> <name>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from export_meshes import export_meshes


def main(package: Path, folder: Path, files: list[Path]) -> None:
    export_meshes(package, folder)
    d = json.loads((folder / "assembly.json").read_text(encoding="utf-8"))
    motions = []
    for table, checked in zip(files[::2], files[1::2], strict=True):
        motions.append({"motion": json.loads(table.read_text(encoding="utf-8")), "checked": json.loads(checked.read_text(encoding="utf-8"))})
    (folder / "motion.json").write_text(json.dumps({
        "schema": "pac.web-motion/1", "name": d["name"],
        "parts": {k: {"label": p.get("label", k), "kind": p.get("kind"), "sha256": p["sha256"]} for k, p in d["parts"].items()},
        "joints": d["joints"], "poses": d.get("poses", {}), "motions": motions}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), [Path(p) for p in sys.argv[3:]])
