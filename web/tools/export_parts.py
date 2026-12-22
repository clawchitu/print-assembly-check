"""Write the parts the assembly page starts with: `pac features` of every part of a package, and its mesh.

    uv run python web/tools/export_parts.py fixtures/walle_step14 web/public/reports/<report id> > web/public/parts/walle_step14.json

The meshes are the ones `add-report.mjs` already put in the site for that report.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def main(package: Path, report: Path) -> None:
    assembly = json.loads((package / "assembly.json").read_text())
    meshes = json.loads((report / "meshes.json").read_text())
    parts = []
    for name, p in assembly["parts"].items():
        run = subprocess.run(["pac", "features", str(package / p["file"])], capture_output=True, text=True, check=True)
        features = json.loads(run.stdout)
        if not features["sha256"].startswith(meshes[name]["step"]):
            raise SystemExit(f"{name}: the mesh in {report.name} is of another file")
        parts.append({"name": p.get("label", name), "kind": p.get("kind"), "mesh": meshes[name]["file"], "features": features})
    print(json.dumps({"parts": parts}, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
