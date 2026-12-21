"""report.json: the id is the result, and nothing about where or when it was run is in it."""
import json

import pytest
from synth import box, build, check, hole, plate

from pac.engine import OutputError, check_assembly
from pac.package import PackageError
from pac.report import ReportError, read_report

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
HOLD = {"before": [{"id": "8", "action": "place", "part": "low"}, {"id": "8b", "action": "hold", "part": "low", "for_holes": ["b"]}],
        "insert": {"aligned_by": "8b"}}


def _edit(root, change):
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")


def _report(root, **kw):
    check_assembly(root, **kw)
    return json.loads((kw.get("out_dir", root / "report") / "report.json").read_text(encoding="utf-8"))


def test_same_result_same_id(tmp_path, monkeypatch):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    monkeypatch.setattr("pac.engine.run_info", lambda *a: {"checked_at": "first"})
    one = _report(root, out_dir=tmp_path / "1")
    monkeypatch.setattr("pac.engine.run_info", lambda *a: {"checked_at": "second"})
    two = _report(root, out_dir=tmp_path / "2", images=False)
    assert one["report_id"] == two["report_id"] and one["run"] != two["run"] and one["images"] != two["images"]
    assert one["fingerprints"] == two["fingerprints"]


def test_any_changed_input_changes_the_id(tmp_path):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    first = _report(root, images=False)
    f = root / "low.step"
    f.write_bytes(f.read_bytes() + b"\n")
    second = _report(root, images=False)
    assert second["inputs"]["low"]["sha256"] != second["inputs"]["low"]["sha256_expected"] == first["inputs"]["low"]["sha256"]
    f.unlink()
    third = _report(root, images=False)
    assert third["inputs"]["low"]["sha256"] is None
    (root / "assembly.json").write_text((root / "assembly.json").read_text(encoding="utf-8") + " ", encoding="utf-8")
    fourth = _report(root, images=False)
    assert len({r["report_id"] for r in (first, second, third, fourth)}) == 4
    assert len({r["fingerprints"]["package"] for r in (first, second, third, fourth)}) == 4


def test_report_that_was_changed_is_refused(tmp_path):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    report = _report(root)
    path = root / "report" / "report.json"
    assert read_report(root / "report") == read_report(path) == report
    text = path.read_text(encoding="utf-8")
    for bad in (text.replace('"unchecked": 2', '"unchecked": 0', 1), text.replace("pac.report/2", "pac.report/1"), "[]", "{", ""):
        assert bad != text
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(ReportError):
            read_report(path)
    with pytest.raises(ReportError):
        read_report(tmp_path / "nothing")


def test_picture_belongs_to_the_report(tmp_path):
    import hashlib
    root = build(tmp_path, PARTS, HOLES)
    r = _report(root)
    assert r["image_sha256"] == {"section_9.png": hashlib.sha256((root / "report" / "section_9.png").read_bytes()).hexdigest()}


def test_every_unchecked_item_says_why_and_no_other_does(tmp_path):
    r = _report(build(tmp_path, PARTS, HOLES, **HOLD), images=False)
    assert {i["status"] for i in r["items"]} >= {"pass", "unchecked"}
    for i in r["items"]:
        assert bool(i["reason"]) == (i["status"] == "unchecked"), i["id"]
        assert not (i["reason"] or "").startswith("未查")


def test_items_say_what_they_are_about_and_depend_on(tmp_path):
    r = _report(build(tmp_path, PARTS, HOLES, **HOLD), images=False)
    items = {i["id"]: i for i in r["items"]}
    assert items["9.press"]["check"] == "press" and items["9.press"]["subject"] == {"part": "pin", "holes": ["a", "b"]}
    assert set(items["9.removal"]["depends_on"]) == {"parts.pin", "parts.top", "parts.low", "tools.rod", "steps.9",
                                                      "before.9", "holes.a", "holes.b", "limits", "standard_parts.pin"}
    assert {"steps.8b", "before.8b", "before.9"} <= set(items["9.entry"]["depends_on"])
    assert {"steps.8b", "before.8b", "steps.9", "holes.b", "parts.pin", "standard_parts.pin"} <= set(items["8b.locating"]["depends_on"])
    assert items["8.final_clear"]["depends_on"] == ["parts.low", "parts.top", "steps.8", "before.8"]


def test_nothing_is_looked_up_about_who_asked(tmp_path):
    root = build(tmp_path, PARTS, HOLES)
    assert {k: v for k, v in _report(root, images=False)["run"].items() if k != "checked_at"} == {
        "via": "python", "client": None, "by": None}
    assert _report(root, images=False, by="a\nb")["run"]["by"] == "a b"


def test_check_results_are_what_goes_into_the_report(tmp_path):
    root = build(tmp_path, PARTS, HOLES)
    want = {k: (i.status, i.summary) for k, i in check(root).items()}
    assert {i["check"]: (i["status"], i["summary"]) for i in _report(root, images=False)["items"]} == want


def test_folder_name_is_not_part_of_the_result(tmp_path):
    root = build(tmp_path / "one", PARTS, HOLES)
    _edit(root, lambda d: d.pop("name"))
    one = _report(root, images=False)
    two = _report(root.rename(tmp_path / "two"), images=False)
    assert (one["package"]["folder"], two["package"]["folder"]) == ("one", "two")
    assert one["report_id"] == two["report_id"]


def test_last_digits_are_not_part_of_the_result(tmp_path, monkeypatch):
    from pac import context
    root = build(tmp_path, PARTS, HOLES)
    one = _report(root, images=False)
    real = context.match

    def noisy(*a, **kw):
        m = real(*a, **kw)
        m.z0, m.diameter = m.z0 + 1e-11, m.diameter - 1e-11
        return m
    monkeypatch.setattr(context, "match", noisy)
    assert _report(root, images=False)["report_id"] == one["report_id"]


def test_fingerprint_is_of_the_file_that_was_checked(tmp_path, monkeypatch):
    """CAD writes the part again between the fingerprint and the check."""
    from pac import package
    root = build(tmp_path / "pkg", PARTS, HOLES)
    other = build(tmp_path / "other", {**PARTS, "low": plate(0, 3, d=1.5)}, HOLES)
    want = _report(root, images=False)
    real = package.digest

    def digest(path):
        out = real(path)
        if out == want["inputs"]["low"]["sha256"]:
            (root / "low.step").write_bytes((other / "low.step").read_bytes())
        return out
    monkeypatch.setattr(package, "digest", digest)
    assert _report(root, images=False)["report_id"] == want["report_id"]
    assert (root / "low.step").read_bytes() == (other / "low.step").read_bytes()


@pytest.mark.parametrize("name", ["{root}/low.step", "../pkg/low.step", "C:\\cad\\low.step", "\\\\server\\low.step"])
def test_folders_of_this_computer_are_refused_in_the_description(tmp_path, name):
    root = build(tmp_path / "pkg", PARTS, HOLES)
    _edit(root, lambda d: d["parts"]["low"].update(file=name.format(root=root)))
    with pytest.raises(PackageError, match="relative"):
        check_assembly(root, images=False)


def test_unreadable_report_is_refused_and_never_written_over(tmp_path):
    root = build(tmp_path, PARTS, HOLES)
    text = (_report(root, images=False), (root / "report" / "report.json").read_text(encoding="utf-8"))[1]
    path = root / "report" / "report.json"
    for bad in (text.replace('"overall"', '"overall": "pass",\n  "overall"', 1), text.replace("synthetic", "\\ud800"),
                '{"schema": "pac.report/2"}', "[" * 200000):
        assert bad != text
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(ReportError):
            read_report(path)
    with pytest.raises(OutputError):
        check_assembly(root, images=False)


def test_missing_part_the_longest_pin_could_run_into(tmp_path):
    parts = {**PARTS, "stop": box(-3, 3, -3, 3, -4, -1.2)}
    root = build(tmp_path, parts, HOLES, length={"value": 12.0, "source": "drawing", "range": [12.0, 12.6]})
    assert check(root)["fits"].status == "unchecked"
    (root / "stop.step").unlink()
    fits = check(root)["fits"]
    assert fits.status == "unchecked" and "stop" in fits.summary
