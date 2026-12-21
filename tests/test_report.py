"""What is written next to the checks: files that can be passed on, and drawings that never stand in for a result."""
import json

import build123d as bd
import pytest
from synth import build, hole, plate

from pac import sections
from pac.engine import check_assembly
from pac.package import PackageError

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def test_written_files_carry_no_local_paths(tmp_path):
    r = check_assembly(build(tmp_path / "pkg", PARTS, HOLES), out_dir=tmp_path / "out")
    assert [p.name for p in (tmp_path / "out").glob("*.png")] == ["section_9.png"] and r["image_problems"] == []
    for name in ("report.json", "summary.md"):
        assert str(tmp_path) not in (tmp_path / "out" / name).read_text(encoding="utf-8")
    assert json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))["images"] == ["section_9.png"]


def test_partial_check_says_so(tmp_path):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    assert "只查了第 9 步" in check_assembly(root, step="9", images=False)["summary_zh"]
    assert "只查了" not in check_assembly(root, images=False)["summary_zh"]


def test_failed_drawing_is_reported_and_leaves_no_old_picture(tmp_path, monkeypatch):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    first = check_assembly(root)
    monkeypatch.setattr(sections, "_draw", lambda *a: 1 / 0)
    r = check_assembly(root)
    assert r["images"] == [] and "没画出来" in r["summary_zh"] and not (root / "report" / "section_9.png").exists()
    assert r["items"] == first["items"]


@pytest.mark.parametrize("name", ["low", "pin"])
def test_part_missing_from_the_drawing_is_named(tmp_path, name):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    bd.export_step(plate(0, 4), str(root / f"{name}.step"))         # no longer the file that was described
    r = check_assembly(root)
    assert len(r["image_problems"]) == 1 and r["overall"] != "pass"


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "x" * 65])
def test_step_id_cannot_name_a_file_elsewhere(tmp_path, bad):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    text = (root / "assembly.json").read_text(encoding="utf-8")
    (root / "assembly.json").write_text(text.replace('"id": "9"', f'"id": "{bad}"'), encoding="utf-8")
    with pytest.raises(PackageError):
        check_assembly(root)
