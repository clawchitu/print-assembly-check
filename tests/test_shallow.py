"""Overlaps that are no deeper than a printed face may be off are not called either way."""
import json

import pytest
from synth import box, build, check, cyl, hole, plate
from test_route import AT, block, put

from pac.core import CANNOT, MISMATCH, PASS, UNCHECKED
from pac.engine import run_checks
from pac.package import load


def tight(i, depth, limit):
    s, *more = i.details.get("shallow") or [{}]
    return not more and i.status == UNCHECKED and "很挤，要看实物" in i.summary and s["depth_mm"] == pytest.approx(depth, abs=0.021) and s["limit_mm"] == limit and s["basis"] == "guess"


@pytest.mark.parametrize("over, shallow", [(0.1, True), (0.35, True), (0.5, False)])
def test_two_printed_parts_side_by_side(tmp_path, over, shallow):
    r = put(tmp_path, {"b": block(x=10 - over)}, block())
    if shallow:
        assert tight(r["final_clear"], over, 0.4) and tight(r["path"], over, 0.4) and r["passage"].status == UNCHECKED
        assert r["path"].details["shallow"][0]["pairs"] == [["me", "b"]] and "me 和 b" in r["path"].summary and r["path"].details["shallow"][0]["gives_dir"] == [-1, 0, 0] and "往旁边（-X）" in r["path"].summary
    else:
        assert r["final_clear"].category == r["path"].category == CANNOT


@pytest.mark.parametrize("over, kinds, shallow", [(0.15, {"b"}, True), (0.25, {"b"}, False), (0.05, {"b", "me"}, False)])
def test_metal_is_as_it_is_drawn(tmp_path, over, kinds, shallow):
    r = put(tmp_path, {"b": block(x=10 - over)}, block(), lambda d: [d["parts"][n].update(kind="bought") for n in kinds])
    assert tight(r["path"], over, 0.2) if shallow else r["path"].category == CANNOT


def test_slot_that_is_too_narrow_is_not_shallow(tmp_path):
    """0.15 on each side; or clear on one side and 0.3 on the other: it is as much too wide."""
    for name, x in (("middle", 0.0), ("aside", 0.15)):
        walls = box(AT - 12, AT - 4.85 + x, -5, 5, 0, 10) + box(AT + 4.85 + x, AT + 12, -5, 5, 0, 10)
        r = put(tmp_path / name, {"b": walls}, block())
        assert r["final_clear"].category == r["path"].category == CANNOT, name


@pytest.mark.parametrize("wide, off", [(10.05, 0.075), (10.2, 0.25)])
def test_slot_with_little_room_that_is_a_little_off(tmp_path, wide, off):
    """It has to give way by less than the slot is wider: any further and it meets the other wall."""
    walls = box(AT - 12, AT - wide / 2 + off, -5, 5, 0, 10) + box(AT + wide / 2 + off, AT + 12, -5, 5, 0, 10)
    assert tight(put(tmp_path, {"b": walls}, block())["path"], off - (wide - 10) / 2, 0.4)


def test_not_quite_down(tmp_path):
    r = put(tmp_path, {"floor": block(8, -3, 0.3)}, block())
    assert tight(r["path"], 0.3, 0.4) and r["path"].details["shallow"][0]["gives"] == "back" and r["path"].details["shallow"][0]["gives_dir"] == [0, 0, 1] and "退回（+Z）" in r["path"].summary


def test_pin_in_its_own_hole_is_a_matter_of_the_fit(tmp_path):
    r = check(build(tmp_path, {"top": plate(7, 10), "low": plate(0, 3, 1.9)}, [hole("a", "top", 10, 7), hole("b", "low", 3, 0, 1.9, "slip")]))
    assert not any("shallow" in i.details for i in r.values()) and r["path"].status != PASS


@pytest.mark.parametrize("apart, shallow", [(4.65, True), (4.5, False)])
def test_two_printed_washers_side_by_side(tmp_path, apart, shallow):
    """Two screws close together, each with a printed washer of 5 mm: both were really put in."""
    def screw(x):
        return cyl(1.0, -1, 10.5, x) + cyl(1.6, 10.5, 12, x)

    def washer(x):
        return cyl(2.5, 10, 10.5, x) - cyl(1.1, 9, 11, x)
    parts = {n: plate(a, b) - cyl(1.1, a - 1, b + 1, apart) for n, a, b in (("top", 7, 10), ("low", 0, 3))}
    root = build(tmp_path, {**parts, "w": washer(0), "w2": washer(apart), "s2": screw(apart)},
                 [hole("a", "top", 10, 7), hole("b", "low", 3, 0)], pin=screw(0), installed=["top", "low", "w2", "s2"])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["steps"][-1]["with"] = ["w"]
    d["parts"]["s2"]["kind"] = d["parts"]["pin"]["kind"] = "standard"
    f.write_text(json.dumps(d), encoding="utf-8")
    i = {i.id: i for i in run_checks(load(root))}["9.path"]
    assert tight(i, 0.35, 0.4) if shallow else i.category == CANNOT


@pytest.mark.parametrize("deep", ["other washer", "washer", "own part", None])
def test_shallow_first_does_not_hide_what_is_deep(tmp_path, deep):
    """A head or washer only touches a rib; something else of the same step is in the way for certain."""
    parts = {"top": plate(7, 10), "low": plate(0, 3)}
    under = []
    if deep in ("other washer", None):
        parts |= {"rib": box(2.3, 8, -3, 3, 11, 12.5), "w1": cyl(2.5, 11, 12) - cyl(1.1, 10, 13), "w2": cyl(2.2, 10, 11) - cyl(1.1, 9, 12)}
        under = ["w1", "w2"]
    else:
        parts["rib"] = box(1.5, 8, -3, 3, 12.01, 14)
    if deep == "washer":
        parts, under = parts | {"w1": cyl(4, 11, 12) - cyl(1.1, 10, 13)}, ["w1"]
    if deep == "own part":
        parts["top"] += box(-8, -1.2, -3, 3, 9, 13)
    elif deep:
        parts["wall"] = box(-8, -1.7 if deep == "other washer" else -2.6, -3, 3, 10, 10.9 if deep == "other washer" else 11.9)
    root = build(tmp_path, parts, [hole("a", "top", 10, 7), hole("b", "low", 3, 0)], pin=cyl(1, -1, 12) + cyl(1.6, 12, 13.5), installed=[n for n in parts if n not in under])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["steps"][-1] |= {"with": under} if under else {}
    f.write_text(json.dumps(d), encoding="utf-8")
    i = check(root)["path"]
    if deep:
        assert i.category == CANNOT and i.evidence.parts[0] in {"own part": ["top"], "washer": ["wall", "rib"], "other washer": ["wall"]}[deep]
    else:
        assert i.status == UNCHECKED and [s["pairs"] for s in i.details["shallow"]] == [[["w1", "rib"]]]


@pytest.mark.parametrize("d, fit, shallow", [(2.2, "slip", False), (2.0, "tight", False), (3.0, "loose", True)])
def test_a_pin_that_gives_way_has_to_stay_clear_of_its_own_holes(tmp_path, d, fit, shallow):
    parts = {"top": plate(7, 10, d), "low": plate(0, 3, d), "rib": box(0.65, 6, -3, 3, 4, 6)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, d, fit), hole("b", "low", 3, 0, d, fit)]))["path"]
    assert ("shallow" in r.details) == shallow and r.category == (None if shallow else CANNOT) and (shallow or r.evidence.parts == ["rib"])


def test_a_shallow_rib_beside_a_disputed_hole(tmp_path):
    """The hole stops the pin as it is described. That does not make the rib certain."""
    parts = {"top": plate(7, 10, 1.9), "low": plate(0, 3, 3.0), "rib": box(0.9, 6, -3, 3, 4, 6)}
    r = check(build(tmp_path, parts, [hole("a", "top", 10, 7, 1.9, "loose"), hole("b", "low", 3, 0, 3.0, "loose")]))
    assert r["fits"].category == MISMATCH and r["path"].status == UNCHECKED
