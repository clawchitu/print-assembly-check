"""The skill for an AI: what it tells to write has to be read, and to come out as it says."""
import hashlib
import json
import re
from pathlib import Path

import build123d as bd
from synth import box, cyl

from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import run_checks
from pac.package import load

SKILL = Path(__file__).parents[1] / "skills" / "print-assembly-check" / "SKILL.md"


def test_the_package_in_the_skill_works(tmp_path):
    data = json.loads(re.search(r"```json\n(.*?)```", SKILL.read_text(encoding="utf-8"), re.S)[1])
    shapes = {"base": box(-10, 10, -10, 10, 0, 10) - cyl(1.3, -1, 11), "lid": box(-10, 10, -10, 10, 10, 13) - cyl(1.7, 9, 14), "screw": cyl(1.5, 5, 13) + cyl(2.75, 13, 16)}
    assert set(shapes) == set(data["parts"])
    for name, shape in shapes.items():
        file = tmp_path / data["parts"][name]["file"]
        bd.export_step(shape, str(file))
        data["parts"][name]["sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
    (tmp_path / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    items = {i.id: i for i in run_checks(load(tmp_path))}
    assert not [i.summary for i in items.values() if i.status == FAIL]
    assert all(items[f"3.{k}"].status == PASS for k in ("pin", "holes", "path", "fits", "head")) and items["2.path"].status == PASS
    assert items["3.tool"].status == UNCHECKED          # nobody has measured the screwdriver
