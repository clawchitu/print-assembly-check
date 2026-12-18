"""Export the step-14 fixture (left A pin) from the xiaobu-robot (walle) CAD code.

Read-only use of walle: we import its modules and never write into that tree.
Run with a Python that has build123d (walle's CAD venv works):

    ~/.tomo/workspace/.venvs/cad/bin/python tools/export_walle_step14.py ~/code/walle fixtures/walle_step14

Exports, in the hand design frame of walle `cad/stage1/arm.py` (X = jaw opening, Y = forward,
Z = along the wrist axis, up = back of the hand), gripper opened 30 mm, palm v3 (2026-12-13):
the parts present at the end of step 13 plus the two parts of step 14. Also writes
`geometry.json` with the source numbers the assembly description cites.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

GRIP = 30.0
# step 13 end state + step 14 parts (names as in walle cad/manual/arm_parts.py grp_h)
PARTS = ["palm", "servo_gr", "horn_gr", "horn_gr_screw", "gr_screws", "link_a_r", "la_screws", "link_a_l", "pin_al"]


def main(walle: Path, out: Path) -> None:
    walle = walle.expanduser().resolve()
    sys.path[:0] = [str(walle / "cad" / "stage1"), str(walle / "cad" / "manual")]
    sys.dont_write_bytecode = True
    import build123d as bd
    import arm as A  # noqa: E402  (walle)
    import arm_parts as AP  # noqa: E402  (walle)

    out.mkdir(parents=True, exist_ok=True)
    H = AP.local("H", GRIP)
    files = {}
    for name in PARTS:
        shape = H[name]
        if isinstance(shape, list):
            shape = bd.Compound(children=list(shape))
        path = out / f"{name}.step"
        if not bd.export_step(shape, str(path)):
            raise SystemExit(f"export failed: {name}")
        files[name] = path.name
    L = A.lay
    commit = subprocess.run(["git", "-C", str(walle), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    geo = {
        "source": {"repo": "xiaobu-robot (local walle)", "commit": commit, "file": "cad/stage1/arm.py",
                   "grip_mm": GRIP, "palm_version": "v3 (2026-12-13)"},
        "pin_axis_xy": [-L.a_x, L.hs],
        "z": {"guard_top": L.y_guard1, "guard_bottom": L.y_guard0, "link_top": L.y_link1, "link_bottom": L.y_link0,
              "deck_top": L.y_deck, "servo_top": L.y_gst, "pin_bottom": L.y_guard1 - 12.0},
        "pin_tight": A.tol.pin_tight, "pin_loose": A.tol.pin_loose,
        "files": files,
        "sha256": {n: hashlib.sha256((out / f).read_bytes()).hexdigest() for n, f in files.items()},
    }
    (out / "geometry.json").write_text(json.dumps(geo, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(geo["z"], indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
