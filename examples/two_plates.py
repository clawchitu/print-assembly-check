"""Write a small assembly package: a pin pressed through two plates.

    uv run python examples/two_plates.py OUT_DIR [--both-tight]
"""
import argparse
import hashlib
import json
from pathlib import Path

import build123d as bd


def plate(z0: float, z1: float, bore: float) -> bd.Part:
    """A 20 x 20 plate from z0 to z1 with a bore on the Z axis."""
    middle = bd.Pos(0, 0, (z0 + z1) / 2)
    return middle * bd.Box(20, 20, z1 - z0) - middle * bd.Cylinder(bore / 2, z1 - z0 + 2)


def write(out: Path, both_tight: bool = False) -> None:
    out.mkdir(parents=True, exist_ok=True)
    upper = 2.02 if both_tight else 2.2
    # every part is drawn where it sits once everything is assembled
    funnel = bd.Pos(0, 0, 2.85) * bd.Cone(1.01, 1.31, 0.3)       # leads the pin into the bore nobody can see
    shapes = {"cover": plate(7, 10, upper), "base": plate(0, 3, 2.02) - funnel, "pin": bd.Pos(0, 0, 4) * bd.Cylinder(1, 12)}
    labels = {"cover": "盖板", "base": "底板", "pin": "Φ2×12 销"}
    parts = {}
    for name, shape in shapes.items():
        path = out / f"{name}.step"
        bd.export_step(shape, str(path))
        parts[name] = {"file": path.name, "label": labels[name], "kind": "printed",
                       "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    parts["pin"] |= {"kind": "standard", "spec": "pin_d2x12"}
    package = {
        "schema": "pac.assembly/1", "name": "两块板一根销", "units": "mm", "parts": parts,
        "standard_parts": {"pin_d2x12": {"diameter": {"value": 2.0, "source": "drawing"},
                                         "length": {"value": 12.0, "source": "drawing"}}},
        "tools": {"rod": {"label": "Φ1.5 顶杆", "diameter": {"value": 1.5, "source": "drawing"},
                          "reach": {"value": 40.0, "source": "drawing"}}},
        "holes": [
            {"id": "cover", "part": "cover", "label": "盖板的孔", "from": [0, 0, 10], "to": [0, 0, 7],
             "diameter": {"value": upper, "source": "model"}, "fit": "tight" if both_tight else "slip"},
            {"id": "base", "part": "base", "label": "底板的孔", "from": [0, 0, 3], "to": [0, 0, 0],
             "diameter": {"value": 2.02, "source": "model"}, "fit": "tight"},
        ],
        "steps": [
            # the two plates are already fixed to each other when this starts
            {"id": "1", "action": "state", "installed": ["cover", "base"]},
            {"id": "2", "action": "insert", "title": "把销压过两块板", "part": "pin",
             "axis": {"point": [0, 0, 10], "dir": [0, 0, -1]}, "through": ["cover", "base"], "removal_tool": "rod"},
        ],
    }
    (out / "assembly.json").write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--both-tight", action="store_true", help="make both bores press fits")
    a = ap.parse_args()
    write(a.out, a.both_tight)
    print(f"wrote {a.out}")
