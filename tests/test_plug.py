"""Plugging in a cable: the room in front of the port."""
import json

import pytest
from synth import box, build, hole, plate

from pac import requirements as req
from pac.core import CANNOT, FAIL, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.package import PackageError, load

BASE = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
USB = {"width": 12, "height": 6, "body_length": {"value": 20, "source": "measured", "range": [18, 22]}, "bend_room": {"value": 10, "source": "estimated", "range": [8, 12]}}
PORT = {"point": [50, 0, 0], "dir": [-1, 0, 0], "source": "drawing"}        # on the right side of the board, plugged in to the left


def wall(at, **k):
    return box(at, at + 2, k.get("y", -20), 20, -20, 20)


def plug(root, there, usb=(), port=(), model="exact", change=None, step="20"):
    build(root, {**BASE, "board": box(30, 50, -10, 10, -1, 1), **there}, HOLES)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["board"].update(kind="bought", model=model)
    d["standard_parts"]["usb"] = {k: v for k, v in (USB | dict(usb)).items() if v}
    d["steps"].append({"id": "20", "action": "connect", "plug": "usb", "to": "board", "port": PORT | dict(port)})
    if change:
        change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return load(root) if step is None else {i.id: i for i in run_checks(load(root), step)}["20.plug"]


@pytest.mark.parametrize("at, status", [(8.5, FAIL), (25.9, FAIL), (26.1, UNCHECKED), (33.9, UNCHECKED), (34.1, PASS)])
def test_room_in_front(tmp_path, at, status):
    """26 mm is the least the plug and its cable can do with, 34 the most they can ask for."""
    i = plug(tmp_path, {"rib": wall(50 + at)})
    assert i.status == status
    if status == FAIL:
        assert i.category == CANNOT and i.details["room_mm"] == pytest.approx(at, abs=0.01) and i.evidence.parts == ["rib"] and len(i.evidence.anchors) == 2 and i.unknowns


def test_beside_the_plug_depends_on_how_it_is_turned(tmp_path):
    """The plug is 12 wide and 6 thick: what is 4 mm from its axis is in the way of one side only."""
    assert plug(tmp_path / "a", {"rib": wall(55, y=4)}).status == UNCHECKED
    assert plug(tmp_path / "b", {"rib": wall(55, y=2.9)}).status == FAIL
    assert plug(tmp_path / "c", {"rib": wall(55, y=6.8)}).status == PASS


def test_port_that_may_be_a_little_off(tmp_path):
    assert plug(tmp_path / "a", {"rib": wall(75.2)}, model="schematic").status == UNCHECKED      # 25.2 mm, and maybe 26.2
    i = plug(tmp_path / "b", {"rib": wall(74.8)}, model="schematic")
    assert i.status == FAIL and "再差 1 mm 也不够" in i.summary
    assert plug(tmp_path / "c", {"rib": wall(84.5)}, model="schematic").status == UNCHECKED and plug(tmp_path / "d", {"rib": wall(85.1)}, model="schematic").status == PASS


@pytest.mark.parametrize("model", ["envelope", "schematic"])
def test_rough_part_in_the_way_is_no_proof(tmp_path, model):
    assert plug(tmp_path, {"rib": wall(58)}, change=lambda d: d["parts"]["rib"].update(kind="bought", model=model)).status == UNCHECKED


@pytest.mark.parametrize("usb, port, why", [
    ({"bend_room": None}, {}, "没写插头的线弯"), ({"body_length": {"value": 20, "source": "estimated"}}, {}, "没写误差范围"), ({}, {"source": "estimated"}, "口在哪、朝哪边是估的"),
    ({}, {"point": [51, 0, 0]}, "位置对不上")])
def test_what_is_not_known(tmp_path, usb, port, why):
    i = plug(tmp_path, {"rib": wall(58)}, usb, port)
    assert i.status == UNCHECKED and why in i.reason


def test_part_that_cannot_be_read(tmp_path):
    assert plug(tmp_path, {"rib": wall(58)}, change=lambda d: d["parts"]["rib"].update(sha256="0" * 64)).status == UNCHECKED


def test_what_comes_after_does_not_know_the_plug_is_there(tmp_path):
    def later(d):
        d["steps"][0]["installed"].remove("rib")
        d["steps"].append({"id": "21", "action": "place", "part": "rib"})
    assert plug(tmp_path, {"rib": wall(58)}, change=later, step=None).later == {"21": ["connect"]}


def test_report_and_requirements(tmp_path):
    pkg = plug(tmp_path, {"rib": wall(58)}, port={"note": "from the shop"}, step=None)
    r = check_assembly(tmp_path, images=False)
    assert "插头被rib挡住，装不上" in r["headline"].replace(" ", "")
    i = next(i for i in r["items"] if i["id"] == "20.plug")
    assert {"standard_parts.usb", "steps.20", "parts.rib", "before.20"} <= set(i["depends_on"]) and i["subject"] == {"part": None, "holes": []}
    assert req.requirements(pkg)["steps.20"] == {"action": "connect", "part": None, "plug": "usb", "to": "board", "port": {"point": [50, 0, 0], "dir": [-1, 0, 0], "source": "drawing"}}


@pytest.mark.parametrize("change, why", [
    ({"plug": "hdmi"}, "unknown plug"), ({"to": "nut"}, "unknown part"), ({"port": {"point": [0, 0, 0]}}, "needs point, dir and source"), ({"port": PORT | {"dir": [0, 0, 0]}}, "must not be zero"),
    ({"port": PORT | {"source": "seen"}}, "source: must be"), ({"port": PORT | {"up": 1}}, "unknown field"), ({"through": ["a"]}, "unknown field"), ({"port": []}, "needs point")])
def test_written_wrong(tmp_path, change, why):
    with pytest.raises(PackageError, match=why):
        plug(tmp_path, {}, change=lambda d: d["steps"][-1].update(change))


def test_into_a_part_that_is_not_there_yet(tmp_path):
    def before(d):
        d["steps"][0]["installed"].remove("rib")
        d["steps"][-1]["to"] = "rib"
        d["steps"].append({"id": "21", "action": "place", "part": "rib"})
    with pytest.raises(PackageError, match="not there yet"):
        plug(tmp_path, {"rib": wall(58)}, change=before)


@pytest.mark.parametrize("x, want", [(49.95, PASS), (50.0, PASS)])
def test_port_written_a_hair_inside(tmp_path, x, want):
    assert plug(tmp_path, {"rib": wall(90)}, port={"point": [x, 0, 0]}).status == want


def test_port_that_looks_into_the_board(tmp_path):
    i = plug(tmp_path, {"rib": wall(90)}, port={"dir": [1, 0, 0]})
    assert i.status == UNCHECKED and "写反了" in i.reason


def test_what_is_in_the_way_for_sure_is_named(tmp_path):
    """The port may be 1 mm off: the first part may not be in the way then, the second is."""
    i = plug(tmp_path, {"graze": wall(55, y=2.5), "back": wall(70)}, model="schematic")
    assert i.status == FAIL and i.evidence.parts == ["back"] and i.details["room_mm"] == pytest.approx(20, abs=0.01)


def test_behind_the_plug_there_is_only_a_cable(tmp_path):
    """23 mm out: past the shortest plug, where a thin cable still gets by."""
    assert plug(tmp_path / "a", {"rib": wall(73, y=2.5)}).status == UNCHECKED
    assert plug(tmp_path / "b", {"rib": wall(73, y=-20)}).status == FAIL


def test_cable_that_cannot_get_out(tmp_path):
    tube = box(50, 86, -12, 12, -12, 12) - box(49, 84.2, -8, 8, -8, 8)
    i = plug(tmp_path, {"tube": tube})
    assert i.status == UNCHECKED and "出不去" in i.reason
    assert plug(tmp_path / "b", {"tube": tube - box(70, 90, 0, 20, -8, 8)}).status == PASS


def test_corner_of_the_plug_counts(tmp_path):
    """12 by 6: its corner is 6.7 from the axis."""
    assert plug(tmp_path, {"rib": wall(55, y=6.4)}).status == UNCHECKED
