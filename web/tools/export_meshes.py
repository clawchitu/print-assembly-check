"""Give a folder the engine wrote what the page needs for 3D: `assembly.json` and one mesh per part.

    uv run pac check <package> --out <folder>
    uv run python web/tools/export_meshes.py <package> <folder>
    cd web && npm run add-report -- <folder>

The GLB files are plain (no compression); `add-report.mjs` compresses them.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import build123d as bd

from pac.reading import mesh


def write_glb(step_file: Path, out: Path) -> None:
    out.write_bytes(mesh(bd.import_step(str(step_file)))[0])       # as `pac serve` draws it: a face that cannot be drawn stops it, and leaves no hole


def export_meshes(package: Path, folder: Path) -> int:
    (folder / "meshes").mkdir(parents=True, exist_ok=True)
    text = (package / "assembly.json").read_text()
    (folder / "assembly.json").write_text(text)
    parts = json.loads(text)["parts"]
    for part in parts.values():
        step = package / part["file"]
        if not step.exists():           # the report says it is missing; the page does not draw it
            continue
        glb = folder / "meshes" / f"{hashlib.sha256(step.read_bytes()).hexdigest()[:12]}.glb"
        if not glb.exists():
            write_glb(step, glb)
    return len(parts)


if __name__ == "__main__":
    print(export_meshes(Path(sys.argv[1]), Path(sys.argv[2])), "parts")
