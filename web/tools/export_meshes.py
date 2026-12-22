"""Give a folder the engine wrote what the page needs for 3D: `assembly.json` and one mesh per part.

    uv run pac check <package> --out <folder>
    uv run python web/tools/export_meshes.py <package> <folder>
    cd web && npm run add-report -- <folder>

The GLB files are plain (no compression); `add-report.mjs` compresses them.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

import build123d as bd
import numpy as np

# how far a mesh may be from the surface, mm and radians
TOL_MM, TOL_RAD = 0.03, 0.2


def write_glb(step_file: Path, out: Path) -> None:
    points, faces = bd.import_step(str(step_file)).tessellate(TOL_MM, TOL_RAD)
    raw = np.array([(p.X, p.Y, p.Z) for p in points], dtype=np.float32)
    # weld corners that several B-rep faces share, so the mesh is closed and normals are smooth
    pos, remap = np.unique(np.round(raw, 5), axis=0, return_inverse=True)
    idx = remap.reshape(-1)[np.array(faces, dtype=np.int64)].astype(np.uint32)
    idx = idx[(idx[:, 0] != idx[:, 1]) & (idx[:, 1] != idx[:, 2]) & (idx[:, 2] != idx[:, 0])]
    pos = pos.astype("<f4")
    blob = pos.tobytes() + idx.astype("<u4").tobytes()
    doc = {
        "asset": {"version": "2.0", "generator": "print-assembly-check"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(pos), "type": "VEC3",
             "min": pos.min(axis=0).tolist(), "max": pos.max(axis=0).tolist()},
            {"bufferView": 1, "componentType": 5125, "count": int(idx.size), "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": pos.nbytes, "target": 34962},
            {"buffer": 0, "byteOffset": pos.nbytes, "byteLength": idx.nbytes, "target": 34963},
        ],
        "buffers": [{"byteLength": len(blob)}],
    }
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    out.write_bytes(
        struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob))
        + struct.pack("<I4s", len(text), b"JSON") + text
        + struct.pack("<I4s", len(blob), b"BIN\0") + blob
    )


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
