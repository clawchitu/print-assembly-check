"""Run the engine on the step-14 fixture and its variants, and write one folder per version.

Each folder has the layout `add-report.mjs` reads: `report.json`, `assembly.json`,
`meshes/<first 12 of the STEP sha256>.glb` and the section image.
The GLB files are plain (no compression); `add-report.mjs` compresses them.

    uv run python web/tools/export_samples.py /tmp/pac-samples
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from pac.engine import check_assembly  # noqa: E402
from pac.package import load  # noqa: E402
from pac.requirements import NAME, accept  # noqa: E402
from tests import variants as V  # noqa: E402
from web.tools.export_meshes import export_meshes  # noqa: E402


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


def export(name: str, out: Path) -> str:
    dst = out / name
    root = BUILDS[name](out / ".packages" / name)
    report = check_assembly(root, step="14", out_dir=dst, images=True)
    export_meshes(root, dst)
    return f"{name} {report['counts']}"


def main(out: Path) -> None:
    # one version needs about 400 MB, so a few at a time
    with ProcessPoolExecutor(max_workers=4) as pool:
        for line in pool.map(export, BUILDS, [out] * len(BUILDS)):
            print(line, flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
