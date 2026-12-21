"""Run the engine on the step-14 fixture and its variants, and write one folder per version.

Each folder has the layout `add-report.mjs` reads: `report.json`, `assembly.json`,
`meshes/<first 12 of the STEP sha256>.glb` and the section image.
The GLB files are plain (no compression); `add-report.mjs` compresses them.

    uv run python web/tools/export_samples.py /tmp/pac-samples
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import build123d as bd
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from pac.engine import check_assembly  # noqa: E402
from pac.package import load  # noqa: E402
from pac.requirements import NAME, accept  # noqa: E402
from tests import variants as V  # noqa: E402

TOL_MM, TOL_RAD = 0.03, 0.2


def combo(dst: Path, *steps):
    """Apply several variant edits to the same copy (each one normally starts from a fresh copy)."""
    root, copy = V._copy(dst), V._copy
    V._copy = lambda _dst: root
    try:
        for step in steps:
            step(dst)
    finally:
        V._copy = copy
    return root


BUILDS = dict(V.VARIANTS)
BUILDS["fix_slip_boss"] = lambda d: combo(d, V.guard_slip, V.locating_boss)
BUILDS["fix_slip_boss_clip"] = lambda d: combo(d, V.guard_slip, V.locating_boss, V.blocker_on_path)


def agreed(root: Path) -> Path:
    """The requirements of this package confirmed, as `pac baseline accept` writes them."""
    (root / NAME).write_text(json.dumps(accept(load(root), "测试"), ensure_ascii=False, indent=1))
    return root


def broken_record(dst: Path) -> Path:
    root = agreed(V._copy(dst))
    (root / NAME).write_text((root / NAME).read_text().replace('"slip"', '"loose"'))
    return root


# What a report says once somebody confirmed the requirements: still the same, changed since, record not usable
BUILDS["agreed"] = lambda d: agreed(V._copy(d))
BUILDS["agreed_then_fix_slip_boss"] = lambda d: combo(d, lambda c: agreed(V._copy(c)), V.guard_slip, V.locating_boss)
BUILDS["agreed_record_broken"] = broken_record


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


def export(name: str, out: Path) -> str:
    dst = out / name
    (dst / "meshes").mkdir(parents=True, exist_ok=True)
    root = BUILDS[name](out / ".packages" / name)
    report = check_assembly(root, step="14", out_dir=dst, images=True)
    text = (root / "assembly.json").read_text()
    (dst / "assembly.json").write_text(text)
    for part in json.loads(text)["parts"].values():
        step = root / part["file"]
        glb = dst / "meshes" / f"{hashlib.sha256(step.read_bytes()).hexdigest()[:12]}.glb"
        if not glb.exists():
            write_glb(step, glb)
    return f"{name} {report['counts']}"


def main(out: Path) -> None:
    # one version needs about 400 MB, so a few at a time
    with ProcessPoolExecutor(max_workers=4) as pool:
        for line in pool.map(export, BUILDS, [out] * len(BUILDS)):
            print(line, flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
