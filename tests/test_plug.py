"""Plugging in a cable: the room in front of the port."""
import json
import math

import build123d as bd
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


def plug(root, there, usb=(), port=(), model="exact", change=None, step="20", goes_in=None):
    build(root, {**BASE, "board": box(30, 50, -10, 10, -1, 1), **there}, HOLES)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["board"].update(kind="bought", model=model)
    d["standard_parts"]["usb"] = {k: v for k, v in (USB | dict(usb) | {"insert_length": goes_in}).items() if v}
    d["steps"].append({"id": "20", "action": "connect", "plug": "usb", "to": "board", "port": PORT | dict(port)})
    if change:
        change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return load(root) if step is None else {i.id: i for i in run_checks(load(root), step)}["20.plug"]


@pytest.mark.parametrize("at, status", [(8.5, FAIL), (25.9, FAIL), (26.1, UNCHECKED), (33.9, UNCHECKED), (34.1, UNCHECKED)])
def test_room_in_front(tmp_path, at, status):
    """26 mm is the least the plug and its cable can do with, 34 the most they can ask for. Then the plug still has to
    get there, and how far it goes into the port is not said."""
    i = plug(tmp_path, {"rib": wall(50 + at)})
    assert i.status == status
    assert ("beside" in i.details) == (26 < at < 34) and (i.details.get("fields") == ["standard_parts.usb.insert_length"]) == (at > 34)
    if status == FAIL:
        assert i.category == CANNOT and i.details["room_mm"] == pytest.approx(at, abs=0.01) and i.evidence.parts == ["rib"] and len(i.evidence.anchors) == 2 and i.unknowns


@pytest.mark.parametrize("at, depth, status, why", [
    (39.9, 6, UNCHECKED, "一共空 40.00 mm"), (40.1, 6, PASS, "从旁边送到口前面"), (40.1, {"value": 6, "source": "measured", "range": [5, 7]}, UNCHECKED, "一共空 41.00 mm"),
    (60, {"value": 6, "source": "estimated"}, UNCHECKED, "是估的"), (60, None, UNCHECKED, "说明里没写")])
def test_from_a_side_it_has_to_back_off_first(tmp_path, at, depth, status, why):
    """By as much as goes into the port, with all of its cable's bend still behind it."""
    i = plug(tmp_path, {"rib": wall(50 + at)}, goes_in=depth)
    assert i.status == status and why in i.summary
    assert ("fields" in i.details) == (why in ("是估的", "说明里没写"))


def test_what_goes_into_the_port_takes_up_room_too(tmp_path):
    """Backed off by 6 mm its front still stands in a collar of 5.9 mm; and a ring in between is in the way of all of it."""
    collar = box(50, 55.9, -10, 10, -10, 10) - box(49, 57, -7, 7, -7, 7)
    for k, port in enumerate(({}, {"wide": [0, 1, 0]})):
        assert plug(tmp_path / f"a{k}", {"collar": collar, "rib": wall(91)}, port=port, goes_in=6).status == UNCHECKED
    ring, thin = box(75, 79, -10, 10, -10, 10) - box(74, 80, -2, 2, -2, 2), {"width": 10, "height": 10, "body_length": 15, "bend_room": 8}
    assert plug(tmp_path / "b", {"ring": ring, "rib": wall(110)}, thin, goes_in=31).status == UNCHECKED


def test_a_side_that_is_met_is_no_matter_of_length(tmp_path):
    port = {"wide": [0, 1, 0]}
    i = plug(tmp_path / "a", {"rib": wall(60, y=4)}, port=port)
    assert i.status == FAIL and "长的那条边" in i.summary and "线弯" not in i.summary and [s["key"] for s in i.suggestions] == ["make_room"] and i.evidence.limits[0]["value"] == 18
    i = plug(tmp_path / "far", {"rib": wall(60, y=4), "back": wall(80)}, port=port)          # what is on the axis is far enough away
    assert i.status == FAIL and i.evidence.parts == ["rib"] and "线弯" not in i.summary
    import build123d as bd
    i = plug(tmp_path / "slanted", {"rib": bd.Pos(62, 0, 0) * bd.Rot(0, 0, 20) * bd.Box(2, 60, 40)}, port=port)
    assert i.status == FAIL and "线弯" in i.summary and len(i.suggestions) == 2
    assert plug(tmp_path / "b", {"rib": wall(68.02, y=4)}, port=port | {"point": [50.05, 0, 0]}).status == UNCHECKED       # 18.02 from the board, and it is 18 long


def test_beside_the_plug_depends_on_how_it_is_turned(tmp_path):
    """The plug is 12 wide and 6 thick: what is 4 mm from its axis is in the way of one side only."""
    assert plug(tmp_path / "a", {"rib": wall(55, y=4)}).status == UNCHECKED
    assert plug(tmp_path / "b", {"rib": wall(55, y=2.9)}).status == FAIL
    assert plug(tmp_path / "c", {"rib": wall(55, y=6.8)}).status == PASS


def test_port_that_may_be_a_little_off(tmp_path):
    assert plug(tmp_path / "a", {"rib": wall(75.2)}, model="schematic").status == UNCHECKED      # 25.2 mm, and maybe 26.2
    i = plug(tmp_path / "b", {"rib": wall(74.8)}, model="schematic")
    assert i.status == FAIL and "再差 1 mm 也不够" in i.summary
    assert plug(tmp_path / "c", {"rib": wall(84.5)}, model="schematic").status == UNCHECKED and plug(tmp_path / "d", {"rib": wall(85.1)}, model="schematic").status == UNCHECKED
    assert [plug(tmp_path / f"e{k}", {"rib": wall(at)}, model="schematic", goes_in=6).status for k, at in enumerate((90.9, 91.1))] == [UNCHECKED, PASS]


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
    assert plug(tmp_path, {"rib": wall(95)}, port={"point": [x, 0, 0]}, goes_in=6).status == want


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
    assert plug(tmp_path / "b", {"tube": tube - box(70, 90, 0, 20, -8, 8)}).status == UNCHECKED  # only the cable fits
    long = box(50, 96, -12, 12, -12, 12) - box(49, 94.2, -8, 8, -8, 8)
    assert plug(tmp_path / "c", {"tube": long - box(50, 95, 0, 20, -8, 8)}, goes_in=6).status == PASS
    assert plug(tmp_path / "d", {"tube": long - box(65, 95, 0, 20, -8, 8)}, goes_in=6).status == UNCHECKED


def test_corner_of_the_plug_counts(tmp_path):
    """12 by 6: its corner is 6.7 from the axis."""
    assert plug(tmp_path, {"rib": wall(55, y=6.4)}).status == UNCHECKED


@pytest.mark.parametrize("wide", [[0, 1, 0], [0, 0, 1]])
def test_rectangular_window(tmp_path, wide):
    y, z = (6.5, 3.5) if wide[1] else (3.5, 6.5)
    shell = wall(53) - box(52, 56, -y, y, -z, z)
    assert plug(tmp_path / "known", {"s": shell}, port={"wide": wide}).status == PASS
    assert plug(tmp_path / "turned", {"s": shell}, port={"wide": [0, wide[2], wide[1]]}).status == FAIL
    assert plug(tmp_path / "unknown", {"s": shell}).status == UNCHECKED
    with pytest.raises(PackageError, match="perpendicular"):
        plug(tmp_path / "bad", {}, port={"wide": [1, 0, 0]})


# through a hole of 16 mm in the end of a closed case: no hand gets in there, and the text says that was not looked at
@pytest.mark.parametrize("length,d,entry,cable", [(36, 16, "straight", True), (36, 3, None, True), (66, 0, None, False)])
def test_cable_can_leave_but_plug_cannot_enter(tmp_path, length, d, entry, cable):
    import build123d as bd
    from synth import cyl
    end = 50 + length
    case = box(25, end + 2, -14, 14, -14, 14) - box(28, end, -12, 12, -12, 12)
    if d:
        case -= bd.Rot(0, 90, 0) * cyl(d / 2, end - 1, end + 3)
    item = plug(tmp_path, {"case": case})
    assert (item.details["entry"], item.details["cable_clear"]) == (entry, cable)
    assert item.status == (PASS if entry and cable else UNCHECKED)


@pytest.mark.parametrize("wide", [None, [0, 1, 0], [0, 1, 1], [0, 3, 1]])
def test_in_from_above_whatever_way_it_is_turned(tmp_path, wide):
    """An open box: the only way in is from above, then towards the port."""
    tray = box(20, 160, -30, 30, -15, 40) - box(23, 157, -27, 27, -12, 41)
    port = {"wide": wide} if wide else {}
    assert plug(tmp_path / "open", {"tray": tray}, port=port, goes_in=6).status == PASS
    assert plug(tmp_path / "shut", {"tray": tray, "lid": box(20, 160, -30, 30, 40, 43)}, port=port, goes_in=6).status == UNCHECKED


def test_the_wide_side_is_the_longer_one(tmp_path):
    """Whichever of the two is written as the width."""
    tall, shell = {"width": 6, "height": 12}, wall(53) - box(52, 56, -6.5, 6.5, -3.5, 3.5)
    assert plug(tmp_path / "a", {"s": shell}, tall, {"wide": [0, 1, 0]}).status == PASS
    assert plug(tmp_path / "b", {"s": shell}, tall, {"wide": [0, 0, 1]}).status == FAIL
    either = {"width": {"value": 9, "source": "measured", "range": [6, 12]}, "height": {"value": 9, "source": "measured", "range": [6, 12]}}
    assert plug(tmp_path / "c", {"s": shell}, either, {"wide": [0, 1, 0]}).status == UNCHECKED


@pytest.mark.parametrize("usb, half, r", [({}, (6.3, 3.3), 1.5), ({}, (6.3, 3.3), 3.2), ({"width": 8, "height": 8}, (4.3, 4.3), 4.29)])
def test_only_the_corners_are_in_the_way(tmp_path, usb, half, r):
    """Plugs have round corners, and how round is not said."""
    import build123d as bd
    hole = bd.Pos(54, 0, 0) * bd.Rot(0, 90, 0) * bd.extrude(bd.RectangleRounded(2 * half[1], 2 * half[0], r), 5, both=True)
    assert plug(tmp_path, {"s": wall(53) - hole}, usb, {"wide": [0, 1, 0]}).status == UNCHECKED


def test_no_new_ways_when_nobody_said_how_it_is_turned(tmp_path):
    pkg = plug(tmp_path, {}, port={"dir": [-1, -1, -2]}, step=None)
    from pac import geom, plug as p
    ways = p._sideways(geom.axis_plane([0, 0, 0], pkg.steps[-1].raw["port"]["dir"]), False)
    assert ways[0] == (1.0, 0.0) and len(ways) == p.WAYS


def test_wide_may_be_rounded_but_not_absurd(tmp_path):
    slant = {"dir": [-0.8729, -0.4364, -0.2182], "wide": [-0.4472, 0.8944, 0]}
    assert plug(tmp_path / "a", {}, port=slant).status in (PASS, UNCHECKED)
    for k, wide in enumerate(([0, 1e200, 0], [0.01, 1, 0], [0, 0, 0])):
        with pytest.raises(PackageError, match="perpendicular"):
            plug(tmp_path / f"b{k}", {}, port={"wide": wide})


def hand(root, there=(), tool=None, usb=(), more=(), **kw):
    """The other item of a plug that goes in; `tool`: (how thick, how long)."""
    def change(d):
        if tool:
            d["tools"]["pliers"] = {"label": "尖嘴钳"} | dict(zip(("diameter", "reach"), tool)) | dict(more)
            d["steps"][-1]["tool"] = "pliers"
    root.mkdir(parents=True, exist_ok=True)
    assert plug(root, dict(there), usb, change=change, **kw).status == PASS
    return {i.id: i for i in run_checks(load(root), "20")}["20.plug_hand"]


def well(deep, wide, y=0.0):
    """A block with a square hole round the plug, from the port outward."""
    return box(50, 50 + deep, -80, 80, -80, 80) - box(49, 51 + deep, y - wide / 2, y + wide / 2, -wide / 2, wide / 2)


def test_a_port_in_the_open_is_within_reach(tmp_path):
    i = hand(tmp_path)
    assert i.status == PASS and "是估的" in i.summary and i.details["beside"] == {}


@pytest.mark.parametrize("there", [well(100, 16), well(100, 40), well(16, 16), well(100, 60), box(50, 150, -80, 80, -80, 80) - box(49, 110, -60, 60, -60, 60) - box(49, 151, -9, 9, -9, 9)],
                         ids=["deep and narrow", "deep, room for fingers", "past the end of the plug", "deep, no room for the hand", "narrow further out"])
def test_deep_down_nobody_says_that_a_hand_gets_there(tmp_path, there):
    i = hand(tmp_path, {"case": there})
    assert i.status == UNCHECKED and "够不够得着没查" in i.summary and i.details["fields"] == ["steps.20.tool"], i.summary
    assert "case" in i.summary


def test_fingers_go_down_a_wide_hole_that_is_not_deep(tmp_path):
    assert hand(tmp_path / "a", {"case": well(45, 60)}).status == PASS
    # a slot leaves room on two sides: that is enough, whichever way it runs
    slot = box(50, 85, -80, 80, -80, 80) - box(49, 86, -9, 9, -81, 81)
    assert hand(tmp_path / "b", {"case": slot}).status == PASS


@pytest.mark.parametrize("tool, status, why", [((2, 120), PASS, "尖嘴钳能从插头正后面"), ((2, 60), UNCHECKED, "尖嘴钳够不够得着没查"), ((8, 120), UNCHECKED, "尖嘴钳够不够得着没查"),
                                               (({"value": 2, "source": "estimated"}, 120), UNCHECKED, "多粗没写"), ((2,), UNCHECKED, "能伸多长没写")])
def test_with_a_tool_its_own_size_counts(tmp_path, tool, status, why):
    i = hand(tmp_path, {"case": well(100, 20)}, tool)
    assert i.status == status and why in i.summary and "tools.pliers" in i.depends_on, i.summary


def test_a_sketch_beside_the_plug_may_be_nearer(tmp_path):
    """The gap for the fingers is .5 more than they need."""
    r = math.hypot(math.hypot(12, 6) / 2 + 16, 8) + .5
    case = box(50, 95, -80, 80, -80, 80) - bd.Pos(70, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(r, 60)
    for model, want in (("exact", PASS), ("schematic", UNCHECKED)):
        def change(d, model=model):
            d["parts"]["case"].update(kind="bought", model=model)

        root = tmp_path / model
        assert plug(root, {"case": case}, change=change).status == PASS
        i = {i.id: i for i in run_checks(load(root), "20")}["20.plug_hand"]
        assert i.status == want, i.summary


def test_from_a_side_nobody_follows_the_hand(tmp_path):
    assert plug(tmp_path, {"rib": wall(110)}, goes_in=6).status == PASS
    i = {i.id: i for i in run_checks(load(tmp_path), "20")}["20.plug_hand"]
    assert i.status == UNCHECKED and "从旁边送" in i.summary


def test_no_hand_is_asked_for_where_the_plug_does_not_go(tmp_path):
    plug(tmp_path, {"rib": wall(58)})
    assert "20.plug_hand" not in {i.id for i in run_checks(load(tmp_path), "20")}


def ring(low, r):
    """A plate across the way in, with a round hole."""
    return box(50 + low, 60 + low, -150, 150, -150, 150) - bd.Pos(55 + low, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(r, 20)


def test_a_bent_tool_and_a_thick_handle(tmp_path):
    i = hand(tmp_path / "bent", {"case": well(100, 20)}, (2, 120), more={"straight": False})
    assert i.status == UNCHECKED and "不是直的" in i.summary and i.details["fields"] == ["tools.pliers.straight"]
    for thick, want in ((100, PASS), (200, UNCHECKED), ({"value": 100, "source": "estimated"}, UNCHECKED)):
        assert hand(tmp_path / str(thick)[:5].strip("{'"), {"case": ring(150, 60)}, (2, 120), more={"handle_diameter": thick}).status == want


@pytest.mark.parametrize("usb, tool", [({"width": 70, "height": 40}, None), ({}, (40, 50))], ids=["a wide plug", "a thick tool"])
def test_what_is_wider_than_a_hand_has_to_come_in_too(tmp_path, usb, tool):
    """Fingers beside a wide plug need more room than the hand behind them, further out as well."""
    assert hand(tmp_path / "in", {"case": ring(70, 46)}, tool, usb).status == UNCHECKED
    assert hand(tmp_path / "wide", {"case": ring(70, 70)}, tool, usb).status == PASS


def test_what_is_in_the_way_is_what_is_named(tmp_path):
    """A low rib leaves room for the fingers; it is the plate further out that stops the hand."""
    i = hand(tmp_path, {"rib": box(50, 65, 14, 18, -80, 80), "plate": ring(100, 30)})
    assert i.status == UNCHECKED and "plate" in i.summary and "rib" not in i.summary, i.summary


@pytest.mark.parametrize("turn", [0, 10, 45, 77])
def test_a_slot_along_the_wide_side_may_be_turned(tmp_path, turn):
    """The slot is just wide enough for a finger: the wide side of the plug says which way to try first."""
    slot = box(50, 85, -80, 80, -80, 80) - box(49, 86, -9, 9, -100, 100)
    a = math.radians(turn)
    assert hand(tmp_path, {"case": bd.Rot(turn, 0, 0) * slot}, port={"wide": [0, -math.sin(a), math.cos(a)]}).status == PASS


def round_well(r, deep=40):
    return box(50, 50 + deep, -80, 80, -80, 80) - bd.Pos(50 + deep / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(r, deep + 2)


@pytest.mark.parametrize("there, says, not_", [
    ({"case": round_well(23.5)}, "手指的地方有 case", "放手"), ({"case": well(30, 30), "rod": box(50, 100, 13.5, 14.5, -1, 1)}, "手指的地方有 case", "放手"),
    ({"case": well(40, 16), "plate": ring(100, 10)}, "手指的地方有 case；离口 58 mm 以外要放手的地方有 plate", "、plate")], ids=["the corners of a finger", "a rod that is higher", "both"])
def test_each_place_names_what_is_there(tmp_path, there, says, not_):
    i = hand(tmp_path, there)
    assert i.status == UNCHECKED and says in i.summary and not_ not in i.summary, i.summary


def test_a_handle_that_is_in_the_way_is_said_to_be(tmp_path):
    i = hand(tmp_path, {"case": ring(150, 60)}, (2, 120), more={"handle_diameter": 200})
    assert "手柄小一点" in i.summary and "tools.pliers.handle_diameter" in i.details["fields"]
    assert "手柄按 200 mm" in hand(tmp_path / "in", {}, (2, 120), more={"handle_diameter": 200}).summary
