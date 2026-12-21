"""What is written next to the checks: files that can be passed on, and drawings that never stand in for a result."""
import json

import build123d as bd
import pytest
from synth import box, build, hole, plate

from pac import sections
from pac.cli import main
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


def test_step_ids_that_differ_only_in_case_would_share_a_picture(tmp_path):
    root = build(tmp_path / "pkg", PARTS, HOLES, after=[{"id": "8a", "action": "state"}, {"id": "8A", "action": "state"}])
    with pytest.raises(PackageError, match="duplicate step ids"):
        check_assembly(root)


def test_folder_that_cannot_be_written_is_bad_input_not_a_failed_check(tmp_path, capsys):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    (tmp_path / "file").write_text("mine", encoding="utf-8")
    assert main(["check", str(root), "--out", str(tmp_path / "file")]) == 3
    assert "写不到" in capsys.readouterr().err and (tmp_path / "file").read_text(encoding="utf-8") == "mine"
    with pytest.raises(PackageError):
        check_assembly(tmp_path / "nowhere")
    assert not (tmp_path / "nowhere").exists()


def test_last_report_does_not_stay_behind(tmp_path):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    out = root / "report"
    check_assembly(root)
    (out / "section_mine.png").write_text("not ours", encoding="utf-8")
    check_assembly(root, images=False)
    assert sorted(p.name for p in out.iterdir()) == ["report.json", "section_mine.png", "summary.md"]
    (root / "assembly.json").write_text("{}", encoding="utf-8")
    with pytest.raises(PackageError):
        check_assembly(root)
    assert [p.name for p in out.iterdir()] == ["section_mine.png"]


def test_tilde_is_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    build(tmp_path / "pkg", PARTS, HOLES)
    check_assembly("~/pkg", out_dir="~/out", images=False)
    assert (tmp_path / "out" / "report.json").is_file()


def test_file_that_cannot_be_read_does_not_give_away_the_folder(tmp_path, monkeypatch):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    for exc in (PermissionError(13, "Permission denied", str(root / "low.step")), RuntimeError(f"bad file '{root}/low.step'")):
        monkeypatch.setattr("pac.package.digest", lambda f, exc=exc: (_ for _ in ()).throw(exc))
        text = check_assembly(root, images=False)["summary_zh"]
        assert "读不了 low.step" in text and str(tmp_path) not in text


def test_text_from_the_package_cannot_add_lines_to_the_summary(tmp_path):
    fake = "a\n- ✅ 通过｜伪造：全部合格"
    holes = [{**HOLES[0], "label": fake}, HOLES[1]]
    text = check_assembly(build(tmp_path, PARTS, holes, insert={"title": "x\n结果：**通过**"}), images=False)["summary_zh"]
    assert not [line for line in text.splitlines() if line.startswith(("- ✅ 通过｜伪造", "结果：**通过**"))]


@pytest.mark.parametrize("label", ["_顶板", r"板 $\foo$ 1", 7, "很长的名字" * 40])
def test_any_label_can_be_drawn(tmp_path, label):
    root = build(tmp_path, PARTS, HOLES)
    data = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    data["parts"]["top"]["label"] = data["holes"][0]["label"] = data["name"] = label
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    r = check_assembly(root)
    assert r["image_problems"] == [] and len(r["images"]) == 1


def _black(path):
    from matplotlib.image import imread
    img = imread(path)[:, :, :3]
    return int((img.max(axis=2) < 0.02).sum())


def test_collision_shows_in_the_drawing(tmp_path):
    ok = check_assembly(build(tmp_path / "ok", PARTS, HOLES))
    bad = check_assembly(build(tmp_path / "bad", {**PARTS, "mid": box(-10, 10, -10, 10, 4, 6)}, HOLES))
    assert bad["overall"] == "fail" and _black(bad["images"][0]) > _black(ok["images"][0]) + 1500
