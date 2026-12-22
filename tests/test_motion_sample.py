"""The answers the web site shows for the arm that moves were given by this engine, for this arm (web/public/moves/walle_arm.json)."""
import json
import sys
from pathlib import Path

from pac import moves
from pac.package import load

ROOT = Path(__file__).parent.parent


def test_the_kept_motions_are_of_this_arm_and_this_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", [str(ROOT / "web" / "tools"), *sys.path])
    import export_motion
    d = export_motion.arm(tmp_path / "package")
    kept, pkg = json.loads((ROOT / "web" / "public" / "moves" / "walle_arm.json").read_text(encoding="utf-8")), load(tmp_path / "package")
    assert [m["motion"] for m in kept["motions"]] == list(export_motion.MOTIONS)
    for m in kept["motions"]:
        assert m["checked"]["key"] == moves.fingerprint(pkg, m["motion"]), "run web/tools/export_motion.py again"
        assert m["checked"]["complete"]
    assert (kept["name"], kept["joints"], kept["poses"], set(kept["parts"])) == (d["name"], d["joints"], d["poses"], set(d["parts"]))
