"""What is written next to the checks: files that can be passed on, and drawings that never stand in for a result."""
import json
from pathlib import Path

import build123d as bd
import pytest
from synth import box, build, hole, plate

from pac import sections
from pac.cli import main
from pac.engine import OutputError, check_assembly
from pac.package import PackageError, load
from pac.text import reason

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
    assert r["report_id"] == first["report_id"]
    assert r["items"][0]["images"] == [] and first["items"][0]["images"] == ["section_9.png"]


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
    text = check_assembly(build(tmp_path, PARTS, holes, insert={"title": "x\n整套：**通过**"}), images=False)["summary_zh"]
    assert not [line for line in text.splitlines() if line.startswith(("- ✅ 通过｜伪造", "整套：**通过**"))]


@pytest.mark.parametrize("label, there", [
    ("# 整套：通过", "\\# 整套：通过"), ("- 全部合格", "\\- 全部合格"), ("__通过__ a_b", "\\_\\_通过\\_\\_ a_b"), ("1. 通过", "1\\. 通过"), ("**通过** [x](y) <b>", "\\*\\*通过\\*\\* \\[x](y) \\<b>")])
def test_label_cannot_change_what_the_summary_looks_like(tmp_path, label, there):
    root = build(tmp_path, {**PARTS, "mid": box(-10, 10, -10, 10, 4, 12)}, HOLES, before=[{"id": "8", "action": "place", "part": "mid"}])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["parts"]["mid"]["label"], d["notes"] = label, [label]
    f.write_text(json.dumps(d), encoding="utf-8")
    text = check_assembly(root, images=False)["summary_zh"]
    lines = text.splitlines()
    assert f"- {there}" in lines and any(line.startswith("**第 8 步") for line in lines)
    assert not [line for line in lines if line.startswith((label, f"- {label}"))]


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


@pytest.mark.parametrize("name,text", [("report.json", '{"mine": 1}'), ("report.json", "[]"), ("summary.md", "my notes")])
def test_files_of_somebody_else_are_never_removed(tmp_path, name, text):
    root, out = build(tmp_path / "pkg", PARTS, HOLES), tmp_path / "out"
    out.mkdir()
    (out / name).write_text(text, encoding="utf-8")
    with pytest.raises(OutputError):
        check_assembly(root, out_dir=out)
    assert [p.name for p in out.iterdir()] == [name] and (out / name).read_text(encoding="utf-8") == text


def test_writing_the_report_leaves_other_files_alone(tmp_path):
    root, out = build(tmp_path / "pkg", PARTS, HOLES), tmp_path / "out"
    out.mkdir()
    (out / "report.json.part").write_text("mine", encoding="utf-8")
    check_assembly(root, out_dir=out, images=False)
    assert sorted(p.name for p in out.iterdir()) == ["report.json", "report.json.part", "summary.md"]
    assert (out / "report.json.part").read_text(encoding="utf-8") == "mine"


def test_picture_of_somebody_else_is_not_written_over(tmp_path):
    root, out = build(tmp_path / "pkg", PARTS, HOLES), tmp_path / "out"
    out.mkdir()
    (out / "section_9.png").write_text("mine", encoding="utf-8")
    r = check_assembly(root, out_dir=out)
    assert r["images"] == [] and "不覆盖" in r["summary_zh"] and (out / "section_9.png").read_text(encoding="utf-8") == "mine"


def test_result_of_the_last_run_goes_even_without_a_list_or_a_package(tmp_path):
    root, out = build(tmp_path / "pkg", PARTS, HOLES), tmp_path / "out"
    check_assembly(root, out_dir=out)
    (out / "report.json").unlink()                  # stopped after drawing, before the report
    check_assembly(root, out_dir=out, images=False)
    assert sorted(p.name for p in out.iterdir()) == ["report.json", "summary.md"]
    with pytest.raises(PackageError):
        check_assembly(tmp_path / "nowhere", out_dir=out)
    assert list(out.iterdir()) == []


def _texts(monkeypatch, root):
    """Every text in the drawing of the only insert step."""
    from matplotlib.figure import Figure
    from matplotlib.text import Text
    seen = []
    save = Figure.savefig
    monkeypatch.setattr(Figure, "savefig", lambda self, *a, **k: (seen.extend(t.get_text() for t in self.findobj(Text)), save(self, *a, **k)))
    check_assembly(root)
    return " | ".join(seen)


def test_drawing_says_what_it_cannot_show(tmp_path, monkeypatch):
    block = box(-3, 3, 0.3, 5, 4, 6)                # beside the cut, between the layers
    text = _texts(monkeypatch, build(tmp_path / "hit", {**PARTS, "block": block}, HOLES))
    assert "销和 block 重叠，在 -6.0～-4.0 mm" in text
    text = _texts(monkeypatch, build(tmp_path / "none", {**PARTS, "low": box(-10, 10, -10, 10, -9, -6)}, HOLES))
    assert "b Φ2.2 没找到" in text
    root = build(tmp_path / "gone", PARTS, HOLES)
    (root / "low.step").unlink()
    text = _texts(monkeypatch, root)
    assert "图里缺 low" in text and "b Φ2.2 没查" in text and "没找到" not in text


def test_control_characters_do_not_reach_the_terminal(tmp_path):
    root = build(tmp_path, PARTS, HOLES)
    data = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    data["notes"] = ["\x1b[2J\x1b[H结果：通过"]
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    text = check_assembly(root, images=False)["summary_zh"]
    assert "\x1b" not in text and "结果：通过" in text


def test_folders_with_spaces_are_taken_out_of_reasons(tmp_path):
    f = tmp_path / "First Last" / "my pkg"
    assert reason(RuntimeError(f"cannot open '{f}/low.step'"), f) == "cannot open 'low.step'"
    assert "First" not in reason(RuntimeError(f"no room in {f}"), f)
    assert str(Path.home()) not in reason(RuntimeError(f"no room in {Path.home()}"))


def test_name_of_a_folder_is_not_cut_out_of_words(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert reason(RuntimeError("no valid solids"), Path("a")) == "no valid solids"


def test_half_a_character_is_refused_before_anything_is_written(tmp_path):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    data = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    (root / "assembly.json").write_text(json.dumps({**data, "notes": ["\ud800"]}), encoding="utf-8")
    with pytest.raises(PackageError):
        check_assembly(root)
    assert list((root / "report").iterdir()) == []


def test_titles_of_a_section_name_the_action_not_its_number(tmp_path, monkeypatch):
    """The page shows the picture to people: "9" or "14c" means nothing to them."""
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    said = []
    for cls, f in ((Figure, "suptitle"), (Axes, "set_title")):
        old = getattr(cls, f)
        monkeypatch.setattr(cls, f, lambda self, text, *a, _old=old, **k: said.append(text) or _old(self, text, *a, **k))
    pkg = load(build(tmp_path / "p", PARTS, HOLES))
    files, problems = sections.render_sections(pkg, "9", tmp_path)
    assert files and not problems and any("装pin" in t for t in said) and not any("第 9 步" in t for t in said)
