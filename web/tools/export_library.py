"""Write what the page needs of the library of bought parts: sizes and where they are from, `pac features` and a mesh of each.

    uv run python web/tools/export_library.py /tmp/library
    cd web && npm run add-library -- /tmp/library

The first writes library.json and meshes/<part>.glb; add-library.mjs compresses the meshes and puts both into public/.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from export_meshes import write_glb

from pac.features import features
from pac.library import items, table
from pac.package import BY_VOLTAGE

NAMES = {"diameter": ("粗细", "mm"), "head_diameter": ("头的直径", "mm"), "head_height": ("头高", "mm"), "length": ("长", "mm"),
         "mass_g": ("重", "g"), "travel_deg": ("能转", "°"), "stall_kgcm": ("堵转扭力", "kg·cm"), "speed_dps": ("转速", "°/s")}


def sizes(item) -> list[dict]:
    rows = []
    for k, v in item.size.items():
        if k in ("label", "note"):
            continue
        name, unit = NAMES[k]
        if k == "length" and "head_height" in item.size:
            name = "长，连头"
        if k == "diameter" and item.family == "insert":
            name = "外径"
        rows += [(f"{name}（{volt} V）", unit, x) for volt, x in v.items()] if k in BY_VOLTAGE else [(name, unit, v)]
    rows += [(k, "mm", v) for k, v in item.about.items()]
    return [{"name": n, "unit": u} | d for n, u, d in rows]


def library() -> dict:
    """As in library.json, but for the meshes: `mesh` is added by add-library.mjs."""
    all_, out = items(), []
    for g in table()["groups"]:
        mine = [all_[f"{g['id']}x{n}"] for n in g["lengths"]] if "lengths" in g else [all_[g["id"]]]
        out.append({"id": g["id"], "family": g["family"], "name": g["label"].replace("×{l}", ""), "note": g["note"], "items": [
            {"id": i.id, "label": i.label, "kind": i.kind, "model": i.model, "sha256": i.sha256, "sizes": sizes(i)}
            | ({"length": n} if "lengths" in g else {})
            | ({"servo": {k: i.size[k] for k in ("travel_deg", "stall_kgcm", "speed_dps") if k in i.size}} if i.family == "servo" else {}) for i, n in zip(mine, g.get("lengths", [None]))]})
    return {"schema": "pac.web-library/1", "groups": out}


def main(folder: Path) -> None:
    (folder / "meshes").mkdir(parents=True, exist_ok=True)
    data = library()
    for i in (i for g in data["groups"] for i in g["items"]):
        file = items()[i["id"]].file
        i["features"] = features(file)
        write_glb(file, folder / "meshes" / f"{i['id']}.glb")
    (folder / "library.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
