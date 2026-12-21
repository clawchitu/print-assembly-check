"""Tiny synthetic assembly packages: a Φ2 pin pressed down (-Z) through plates with bores on the Z axis."""
import hashlib
import json

import build123d as bd

from pac.engine import run_checks
from pac.package import load


def cyl(r, z0, z1, x=0.0, y=0.0):
    return bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)


def box(x0, x1, y0, y1, z0, z1):
    return bd.Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * bd.Box(x1 - x0, y1 - y0, z1 - z0)


def plate(z0, z1, d=2.2, half=10.0, x=0.0):
    return box(-half, half, -half, half, z0, z1) - cyl(d / 2, z0 - 1, z1 + 1, x)


def hole(hid, part, top, bottom, d=2.2, fit="slip", **dim):
    return {"id": hid, "part": part, "label": hid, "from": [0, 0, top], "to": [0, 0, bottom],
            "diameter": {"value": d, "source": "model", **dim}, "fit": fit}


def build(root, parts, holes, *, through=None, installed=None, before=(), after=(), pin=None, insert=None,
          diameter=None, length=None, tool_reach=60.0):
    """`parts` are {name: shape}; the pin defaults to Φ2, z -1..11. `before` / `after` are extra steps."""
    root.mkdir(parents=True, exist_ok=True)
    pin = pin if pin is not None else cyl(1.0, -1, 11)
    size = pin.bounding_box().size.Z
    placed = {s["part"] for s in (*before, *after) if s["action"] in ("place", "insert")}
    data = {
        "schema": "pac.assembly/1", "name": "synthetic", "units": "mm", "parts": {},
        "standard_parts": {"pin": {"diameter": diameter or {"value": 2.0, "source": "drawing"},
                                   "length": length or {"value": round(size, 3), "source": "drawing"}}},
        "tools": {"rod": {"label": "顶杆", "diameter": {"value": 1.7, "source": "measured"},
                          "reach": {"value": tool_reach, "source": "measured"}}},
        "holes": holes,
        "steps": [{"id": "1", "action": "state",
                   "installed": installed if installed is not None else [n for n in parts if n not in placed]},
                  *before,
                  {"id": "9", "action": "insert", "part": "pin", "axis": {"point": [0, 0, 10], "dir": [0, 0, -1]},
                   "approach_mm": 10, "through": through or [h["id"] for h in holes], "removal_tool": "rod",
                   **(insert or {})},
                  *after],
    }
    for n, shape in {**parts, "pin": pin}.items():
        bd.export_step(shape, str(root / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest()}
    data["parts"]["pin"]["spec"] = "pin"
    for n in {s["part"] for s in (*before, *after) if s["action"] == "insert"}:      # further Φ2 pins
        data["parts"][n]["spec"] = n
        data["standard_parts"][n] = {"diameter": {"value": 2.0, "source": "drawing"},
                                     "length": {"value": round(parts[n].bounding_box().size.Z, 3), "source": "drawing"}}
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    return root


def check(root, step="9"):
    """{check name without the step id: Item}"""
    return {i.id.split(".", 1)[1]: i for i in run_checks(load(root), step)}
