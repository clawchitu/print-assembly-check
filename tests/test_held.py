"""Whether every part stays in: only a proof passes, only a way out fails."""
import dataclasses
import hashlib
import json
import math
import shutil
from itertools import pairwise
from pathlib import Path

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate

from pac import cavity, geom, held
from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import run_checks
from pac.held import Holding, Link
from pac.package import load


def put(root, parts, *, path=(0, 0, -1), change=None, model=None):
    """The first part is what all stands on, the others are put in one after the other: {part: its item}."""
    root.mkdir(parents=True)
    first, *others = parts
    data = {"schema": "pac.assembly/2", "name": "held", "units": "mm", "parts": {}, "plan": [{"id": "1", "name": "装"}],
            "steps": [{"id": "1a", "action": "state", "installed": [first]},
                      *({"id": f"1{'bcdefg'[k]}", "action": "place", "part": n, "path": {"dir": list(path), "approach_mm": 30}} for k, n in enumerate(others))]}
    for n, shape in parts.items():
        bd.export_step(shape, str(root / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest()} | (model or {}).get(n, {})
    if change:
        change(data)
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    items = {i.id: i for i in run_checks(load(root))}
    return {s["part"]: items[f"{s['id']}.held"] for s in data["steps"] if s["action"] == "place"}


SCREW = cyl(1.0, -1, 10) + cyl(1.9, 10, 11.5)
LOW, TOP = plate(0, 7, 1.7), plate(7, 10)
BITE = hole("b", "low", 7, 0, 1.7, "self_tap")


def screwed(root, *, screw=SCREW, low=LOW, top=TOP, holes=None, change=None):
    """A cover put on a base, and a screw through it: the cover's item."""
    build(root, {"low": low, "top": top}, holes or [hole("a", "top", 10, 7), BITE], pin=screw, installed=["low"],
          before=[{"id": "2", "action": "place", "part": "top"}])
    data = json.loads((root / "assembly.json").read_text())
    if change:
        change(data)
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    return {i.id: i for i in run_checks(load(root))}


ALONG_Z = [0, 0, -1]


def bolted(root, parts, screws, holes, *, change=None):
    """Parts put on a base, and headed screws or pins through them: {part: its item}. `screws`: {name: (shape, [x, y], through)}"""
    root.mkdir(parents=True)
    first, *others = parts
    data = {"schema": "pac.assembly/2", "name": "held", "units": "mm", "parts": {}, "plan": [{"id": "1", "name": "装"}], "holes": holes, "standard_parts": {},
            "steps": [{"id": "1a", "action": "state", "installed": [first]},
                      *({"id": f"1{'bcdefg'[k]}", "action": "place", "part": n, "path": {"dir": ALONG_Z, "approach_mm": 30}} for k, n in enumerate(others)),
                      *({"id": f"1{'rstuv'[k]}", "action": "insert", "part": n, "axis": {"point": [*xy, 10], "dir": ALONG_Z}, "approach_mm": 20, "through": through}
                        for k, (n, (_, xy, through)) in enumerate(screws.items()))]}
    for n, shape in parts.items() | {k: v[0] for k, v in screws.items()}.items():
        bd.export_step(shape, str(root / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest()}
    for n, (shape, _, _) in screws.items():
        size = min(shape.faces().filter_by(bd.GeomType.CYLINDER), key=lambda f: f.radius).radius * 2
        data["parts"][n] |= {"spec": n}
        data["standard_parts"][n] = {"diameter": {"value": round(size, 3), "source": "drawing"}, "length": {"value": round(shape.bounding_box().size.Z, 3), "source": "drawing"}}
    if change:
        change(data)
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    items = {i.id: i for i in run_checks(load(root))}
    return {s["part"]: items[f"{s['id']}.held"] for s in data["steps"] if f"{s['id']}.held" in items}


def at(hid, part, xy, top, bottom, d, fit):
    return {"id": hid, "part": part, "label": hid, "from": [*xy, top], "to": [*xy, bottom], "diameter": {"value": d, "source": "model"}, "fit": fit}


def bolt(x, y, z, r=1.5, head=2.75, deep=10):
    """Its head sits at height z."""
    return cyl(r, z - deep, z, x, y) + cyl(head, z, z + 3, x, y)


def hung(it):
    """On a screw or pin, and nothing shows that it stays on."""
    return it.status == UNCHECKED and "能不能掉出来还没法证明，请人看一眼" in it.summary


def stays_on(it):
    """It cannot come off its screw or pin; how far it moves is left open."""
    return it.status == PASS and "掉不出来" in it.summary and "晃多少没查" in it.summary


def out(it, way="+Z"):
    return it.status == FAIL and it.failure == "falls_out" and f"往 {way} " in it.summary


# --- the five of the exam --------------------------------------------------------------------------
def bent(exit_):
    """A roofed slot with a corner; its far end is open, `exit_` wide and high."""
    b = box(-10, 30, -10, 30, -3, 10) - box(0, 20, 0, 6.4, 0, 6.4) - box(13.6, 20, 0, 31, 0, 6.4)
    return b if exit_ == 6.4 else b + (box(13.6, 20, 20, 30, 0, 6.4) - box(13.6, 13.6 + exit_, 19, 31, 0, exit_))


def test_a_ball_that_may_roll_out_round_a_corner_does_not_pass(tmp_path):
    ball = bd.Pos(3.2, 3.2, 3.0) * bd.Sphere(3)
    it = put(tmp_path / "open", {"base": bent(6.4), "ball": ball})["ball"]
    assert it.status == UNCHECKED and "Ø6.0" in it.summary and it.details["way_out_mm"] == pytest.approx(6.4, abs=0.2)
    it = put(tmp_path / "narrow", {"base": bent(5.5), "ball": ball})["ball"]
    assert it.status == PASS and "围死" in it.summary


POCKET = box(-15, 15, -8, 8, 0, 10) - cyl(3.1, 6, 11) - cyl(1.25, -1, 11, -10) - cyl(1.25, -1, 11, 10)
COVER = box(-15, 15, -8, 8, 10, 13) - cyl(1.7, 9, 14, -10) - cyl(1.7, 9, 14, 10)
MAGNET = cyl(3, 6, 9.9)
TWO = {"s1": (bolt(-10, 0, 13), [-10, 0], ["c1", "b1"]), "s2": (bolt(10, 0, 13), [10, 0], ["c2", "b2"])}
TWO_HOLES = [at("c1", "cover", [-10, 0], 13, 10, 3.4, "loose"), at("b1", "base", [-10, 0], 10, 0, 2.5, "self_tap"),
             at("c2", "cover", [10, 0], 13, 10, 3.4, "loose"), at("b2", "base", [10, 0], 10, 0, 2.5, "self_tap")]


def test_a_magnet_under_a_screwed_cover(tmp_path):
    r = bolted(tmp_path / "p", {"base": POCKET, "magnet": MAGNET, "cover": COVER}, TWO, TWO_HOLES)
    assert stays_on(r["cover"]) and r["magnet"].status == UNCHECKED and "cover 靠螺丝或销固定，孔里有间隙" in r["magnet"].summary
    assert out(put(tmp_path / "bare", {"base": POCKET, "magnet": MAGNET})["magnet"])


def test_a_magnet_in_a_cover_that_nothing_holds_comes_off_with_it(tmp_path):
    base = box(-15, 15, -8, 8, 0, 10) - cyl(1.25, -1, 11, -10) - cyl(1.25, -1, 11, 10)
    cover = box(-15, 15, -8, 8, 10, 18) - cyl(1.7, 9, 19, -10) - cyl(1.7, 9, 19, 10) - cyl(3.1, 9, 14)
    parts = {"base": base, "magnet": cyl(3, 10.05, 13.95), "cover": cover}
    r = put(tmp_path / "loose", parts)
    assert out(r["cover"]) and out(r["magnet"]) and "整组" in r["magnet"].summary and "cover" in r["magnet"].summary
    screws = {n: (bolt(x, 0, 18, deep=15), [x, 0], [f"c{n[1]}", f"b{n[1]}"]) for n, x in (("s1", -10), ("s2", 10))}
    r = bolted(tmp_path / "held", parts, screws, [{**h, **({"from": [*h["from"][:2], 18]} if h["part"] == "cover" else {})} for h in TWO_HOLES])
    assert stays_on(r["cover"]) and r["magnet"].status == UNCHECKED and "cover 靠螺丝或销固定" in r["magnet"].summary


def test_a_plate_under_two_screws_does_not_come_off(tmp_path):
    base = box(-15, 15, -8, 8, 0, 10) - cyl(1.25, -1, 11, -10) - cyl(1.25, -1, 11, 10)
    it = bolted(tmp_path / "p", {"base": base, "cover": COVER}, TWO, TWO_HOLES)["cover"]
    assert stays_on(it) and "只有一颗" not in it.summary


@pytest.mark.parametrize("head", [True, False])
def test_a_link_on_a_pin(tmp_path, head):
    base = box(-15, 15, -8, 8, 0, 10) - cyl(1.45, -1, 11)
    link = box(-4, 20, -4, 4, 10.2, 13.2) - cyl(1.6, 9, 14)
    pin = cyl(1.5, 0, 13.5) + (cyl(2.75, 13.5, 15) if head else cyl(1.5, 13, 15))
    it = bolted(tmp_path / "p", {"base": base, "link": link}, {"pin": (pin, [0, 0], ["l", "b"])},
                [at("l", "link", [0, 0], 13.2, 10.2, 3.2, "slip"), at("b", "base", [0, 0], 10, 0, 2.9, "tight")])["link"]
    if head:
        assert stays_on(it)
    else:
        assert out(it)


# --- what looks kept and is not --------------------------------------------------------------------
def test_a_slot_open_to_the_side_is_not_kept_by_its_screw(tmp_path):
    """The head sits on it, and the plate still slides out sideways."""
    base = box(-15, 15, -15, 15, 0, 10) - cyl(1.25, -1, 11)
    plate_ = box(-8, 8, -8, 8, 10, 13) - cyl(1.7, 9, 14) - box(-1.7, 1.7, 0, 9, 9, 14)
    r = bolted(tmp_path / "p", {"base": base, "cover": plate_}, {"s": (bolt(0, 0, 13), [0, 0], ["c", "b"])},
               [at("c", "cover", [0, 0], 13, 10, 3.4, "loose"), at("b", "base", [0, 0], 10, 0, 2.5, "self_tap")])
    assert r["cover"].status == UNCHECKED           # already its hole is not found to be a hole
    r = bolted(tmp_path / "q", {"base": base, "cover": plate_}, {"s": (bolt(0, 0, 13), [0, 0], ["b"])}, [at("b", "base", [0, 0], 10, 0, 2.5, "self_tap")])
    assert r["cover"].status == UNCHECKED and "螺丝压着才不滑，这个力没查" in r["cover"].summary


def test_a_loose_pin_fails_unless_something_is_said_to_keep_it(tmp_path):
    parts, holes = {"top": plate(7, 10), "low": plate(0, 3)}, [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
    it = {i.id: i for i in run_checks(load(build(tmp_path / "bare", parts, holes)))}["9.held"]
    assert out(it) and it.category == "comes_loose"
    assert it.details["fields"] == ["schema", "steps.9.secured_by"]          # the older format has none for a pin
    f = build(tmp_path / "said", parts, holes) / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["schema"], d["plan"], d["steps"][1]["secured_by"] = "pac.assembly/2", [{"id": "1", "name": "放"}, {"id": "9", "name": "压"}], "胶"
    f.write_text(json.dumps(d), encoding="utf-8")
    it = {i.id: i for i in run_checks(load(f.parent))}["9.held"]
    assert it.status == UNCHECKED and "胶" in it.summary


def test_a_stop_on_one_side_only_does_not_keep_a_part_that_can_turn(tmp_path):
    base = box(-30, 30, -15, 15, 0, 10) - cyl(1.45, -1, 11) + box(10, 14, -5, 5, 10, 20) + box(6, 14, -5, 5, 14, 20)
    link = box(-4, 9, -4, 4, 10.2, 13.2) - cyl(1.6, 9, 14)
    it = bolted(tmp_path / "p", {"base": base, "link": link}, {"pin": (cyl(1.5, 0, 14), [0, 0], ["l", "b"])},
                [at("l", "link", [0, 0], 13.2, 10.2, 3.2, "slip"), at("b", "base", [0, 0], 10, 0, 2.9, "tight")], )["link"]
    assert it.status == UNCHECKED


def test_a_cover_that_can_turn_away_shuts_nothing_in(tmp_path):
    one = {"s1": TWO["s1"]}
    base, cover = POCKET + cyl(1.3, 0, 10, 10), COVER + cyl(1.8, 10, 13, 10)
    r = bolted(tmp_path / "p", {"base": base, "magnet": MAGNET, "cover": cover}, one, TWO_HOLES[:2])
    assert stays_on(r["cover"]) and r["magnet"].status == UNCHECKED


def test_two_loose_parts_do_not_keep_each_other(tmp_path):
    """Each blocks the other's only way; together they come off."""
    hook = box(-4, 4, -2, 2, 0, 10) + box(-8, 8, -2, 2, 6, 8)
    ring = box(-9, 9, -9, 9, 0, 6) - box(-4.1, 4.1, -2.1, 2.1, -1, 7)
    r = put(tmp_path / "p", {"base": box(-20, 20, -20, 20, -5, 0), "hook": hook, "ring": ring})
    assert {i.status for i in r.values()} == {FAIL}


@pytest.mark.parametrize("d", [6.0, 6.4])
def test_a_magnet_in_an_open_pocket_falls_out(tmp_path, d):
    assert out(put(tmp_path / "p", {"base": box(-8, 8, -8, 8, 0, 4) - cyl(d / 2, 2, 5), "magnet": cyl(3, 2, 4)})["magnet"])


def test_a_cap_whose_thread_was_not_drawn_comes_off(tmp_path):
    assert out(put(tmp_path / "p", {"neck": cyl(8, 0, 20) - cyl(6, 1, 21), "cap": cyl(11, 10, 22) - cyl(8.2, 9, 20)})["cap"])


def test_a_part_in_the_air_fails(tmp_path):
    it = put(tmp_path / "p", {"base": box(-10, 10, -10, 10, -2, 0), "piece": box(-3, 3, -3, 3, 5, 9)})["piece"]
    assert it.status == FAIL and it.failure == "adrift" and it.details["gap_mm"] == 5.0


@pytest.mark.parametrize("words", ["卡扣", "胶", "snap"])
def test_words_neither_keep_a_part_nor_let_it_fail(tmp_path, words):
    parts = {"base": box(-8, 8, -8, 8, 0, 4) - cyl(3.2, 2, 5), "magnet": cyl(3, 2, 4)}
    it = put(tmp_path / "p", parts, change=lambda d: d["steps"][1].update(secured_by=words))["magnet"]
    assert it.status == UNCHECKED and words in it.summary and "+Z" in it.summary


TAIL = bd.extrude(bd.Plane.XZ * bd.Polygon((-3, 0), (3, 0), (5, 4), (-5, 4), align=None), -20)
BLOCKED = {"rail": box(-10, 10, -2, 22, -2, 6) - TAIL, "tail": TAIL}


def test_a_dovetail_slides_out_the_way_it_came_and_shut_at_both_ends_it_stays(tmp_path):
    assert out(put(tmp_path / "open", {"rail": box(-10, 10, -2, 20, -2, 4) - TAIL, "tail": TAIL}, path=(0, -1, 0))["tail"], "+Y")
    assert put(tmp_path / "shut", BLOCKED, path=(0, -1, 0))["tail"].status == PASS


def test_what_was_only_drawn_roughly_shuts_nothing_in(tmp_path):
    assert put(tmp_path / "p", BLOCKED, path=(0, 1, 0), model={"rail": {"model": "schematic", "kind": "bought"}})["tail"].status == UNCHECKED


# --- one screw, and what may be wrong with it ------------------------------------------------------
def test_what_a_screw_head_sits_on_stays_on_the_screw(tmp_path):
    it = screwed(tmp_path / "p")["2.held"]
    assert stays_on(it) and it.details["links"][0]["measurements"] and [k["shown"] for k in it.details["links"]] == [True, True]


def test_without_the_screw_the_cover_comes_off(tmp_path):
    def gone(data):
        data["steps"] = [s for s in data["steps"] if s["action"] != "insert"]
        data["holes"] = []
        del data["parts"]["pin"], data["standard_parts"], data["tools"]
    assert out(screwed(tmp_path / "p", change=gone)["2.held"])


@pytest.mark.parametrize("d", [4.2, 3.6])
def test_a_head_that_falls_through_or_only_just_catches_keeps_nothing(tmp_path, d):
    r = screwed(tmp_path / "p", top=plate(7, 10, d), holes=[hole("a", "top", 10, 7, d, "loose"), BITE])
    assert r["2.held"].status != PASS


def test_a_screw_that_was_not_shown_to_bite_keeps_nothing(tmp_path):
    r = screwed(tmp_path / "p", low=plate(0, 7, 2.2), holes=[hole("a", "top", 10, 7), hole("b", "low", 7, 0, 2.2, "self_tap")])
    assert r["2.held"].status == UNCHECKED


@pytest.mark.parametrize("d, kept", [(1.9, True), (2.0, False)])
def test_a_pin_keeps_only_when_it_is_tight_at_its_loosest(tmp_path, d, kept):
    r = screwed(tmp_path / "p", screw=cyl(1.0, 0, 10), low=plate(0, 7, d), top=plate(7, 10, d),
                holes=[hole("a", "top", 10, 7, d, "tight"), hole("b", "low", 7, 0, d, "tight")])
    assert (r["2.held"].status == PASS) is kept and r["2.held"].status != FAIL


def test_one_step_alone_does_not_count_screws_that_were_not_looked_at(tmp_path):
    root = tmp_path / "p"
    screwed(root)
    it = {i.id: i for i in run_checks(load(root), "2")}["2.held"]
    assert it.status == UNCHECKED and not any(k["shown"] for k in it.details["links"])


# --- what every sample has to stand ----------------------------------------------------------------
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def broken(root, sample, change, step=None):
    """A sample with something done to its description: {item id: item}"""
    shutil.copytree(FIXTURES / sample, root)
    f = root / "assembly.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    change(data, root)
    f.write_text(json.dumps(data), encoding="utf-8")
    return {i.id: i for i in run_checks(load(root), step)}


def lifted(part):
    """The part drawn far above all others."""
    def change(data, root):
        p = data["parts"][part]
        bd.export_step(bd.Pos(0, 0, 500) * bd.import_step(str(root / p["file"])), str(root / "lifted.step"))
        p["file"], p["sha256"] = "lifted.step", hashlib.sha256((root / "lifted.step").read_bytes()).hexdigest()
    return change


def test_the_link_of_step_14_does_not_come_off_its_pin(tmp_path):
    it = broken(tmp_path / "whole", "walle_step14", lambda d, root: None, "14")["14a.held"]
    assert stays_on(it) and "套在 左 A 销 Φ2×12 上的一整圈" in it.summary
    assert [d["parts"] for d in it.details["links"][-1]["proof"]["discs"]] == [["palm", "pin_al"]] * 2        # the hand reaches round it on both sides

    def unpinned(data, root):
        data["steps"] = [s for s in data["steps"] if s["id"] != "14c"]
        del data["parts"]["pin_al"]
    r = broken(tmp_path / "unpinned", "walle_step14", unpinned, "14a")
    assert r["14a.held"].status != PASS
    r = broken(tmp_path / "lifted", "walle_step14", lifted("link_a_l"), "14")
    assert r["14a.held"].status != PASS


SAMPLES = {"cover": ({"base": POCKET, "magnet": MAGNET, "cover": COVER}, TWO, TWO_HOLES)}


@pytest.mark.parametrize("gone", [["s1", "s2"], ["cover"], ["magnet"]])
def test_taken_apart_or_moved_away_nothing_still_passes(tmp_path, gone):
    parts, screws, holes = SAMPLES["cover"]
    if gone == ["s1", "s2"]:
        r = put(tmp_path / "p", parts)
        assert out(r["cover"]) and out(r["magnet"])
        return
    r = bolted(tmp_path / "p", {n: bd.Pos(0, 0, 200) * s if n in gone else s for n, s in parts.items()}, screws, holes)
    assert r[gone[0]].status != PASS


def test_half_a_ring_drawn_twice_is_no_ring(tmp_path):
    """The head has material on one side only, in two solids that lie in each other."""
    half = cyl(2.75, 13, 16) & box(-4, 4, 0, 4, 12, 17)
    screw = bd.Compound([cyl(1.5, 3, 16), half, half])
    base = box(-15, 15, -15, 15, 0, 10) - cyl(1.25, -1, 11)
    r = bolted(tmp_path / "p", {"base": base, "cover": box(-8, 8, -8, 8, 10, 13) - cyl(1.7, 9, 14)}, {"s": (screw, [0, 0], ["c", "b"])},
               [at("c", "cover", [0, 0], 13, 10, 3.4, "loose"), at("b", "base", [0, 0], 10, 0, 2.5, "self_tap")])
    assert r["cover"].status != PASS


# --- found when the check was looked over ----------------------------------------------------------
def test_a_stop_that_can_swing_aside_does_not_count(tmp_path):
    """The stub over the bush is at the end of a long arm; its two screws are 5 mm apart, so it can move aside by 4.5 mm."""
    base = box(-10, 70, -15, 15, -10, 0) + box(-6, 11, -8, 8, 0, 10.1) - cyl(1.45, -11, 1, 60) - cyl(1.25, -5, 12) - cyl(1.25, -5, 12, 5)
    bush = cyl(2.4, 0, 10, 60) - cyl(1.6, -1, 11, 60)
    arm = box(-4, 9, -4, 4, 10.1, 13.1) + box(8, 60, -1.9, 1.9, 10.1, 13.1) + cyl(1.9, 10.1, 13.1, 60) - cyl(1.7, 9, 14) - cyl(1.7, 9, 14, 5)
    screws = {"pin": (cyl(1.5, -8, 10, 60), [60, 0], ["l", "g"]), **{f"s{x}": (bolt(x, 0, 13.1, head=2.2), [x, 0], [f"c{x}", f"b{x}"]) for x in (0, 5)}}
    holes = [at("l", "bush", [60, 0], 10, 0, 3.2, "slip"), at("g", "base", [60, 0], 0, -10, 2.9, "tight")]
    for x in (0, 5):
        holes += [at(f"c{x}", "arm", [x, 0], 13.1, 10.1, 3.4, "loose"), at(f"b{x}", "base", [x, 0], 10.1, -5, 2.5, "self_tap")]
    r = bolted(tmp_path / "p", {"base": base, "bush": bush, "arm": arm}, screws, holes)
    assert hung(r["arm"]) and r["bush"].status == UNCHECKED


def test_a_pin_that_swings_aside_with_its_arm_is_not_stopped_by_the_base(tmp_path):
    """The same the other way round: the stub is on the base, and the pin sits in the arm."""
    base = box(-10, 70, -15, 15, -22, -20) + box(-10, 11, -8, 8, -20, 10.1) + cyl(1.9, -20, 0, 60)
    arm = box(-4, 9, -4, 4, 10.1, 13.1) + box(8, 64, -3, 3, 10.1, 13.1) - cyl(1.45, 9, 14, 60)
    screws = {"pin": (cyl(1.5, 2, 13.1, 60), [60, 0], ["g", "l"])}
    holes = [at("l", "bush", [60, 0], 10, 0, 3.2, "slip"), at("g", "arm", [60, 0], 13.1, 10.1, 2.9, "tight")]
    for x in (0, 5):
        base, arm = base - cyl(1.25, -5, 12, x), arm - cyl(1.7, 9, 14, x)
        screws[f"s{x}"] = (bolt(x, 0, 13.1, head=2.2), [x, 0], [f"c{x}", f"b{x}"])
        holes += [at(f"c{x}", "arm", [x, 0], 13.1, 10.1, 3.4, "loose"), at(f"b{x}", "base", [x, 0], 10.1, -5, 2.5, "self_tap")]
    r = bolted(tmp_path / "p", {"base": base, "bush": cyl(2.4, 0, 10, 60) - cyl(1.6, -1, 11, 60), "arm": arm}, screws, holes)
    assert hung(r["arm"]) and r["bush"].status == UNCHECKED


def test_a_thin_magnet_in_a_wide_box_is_shut_in(tmp_path):
    """Too many small cubes for the whole box, but the pocket itself is small."""
    it = put(tmp_path / "p", {"base": box(-30, 30, -8, 8, 0, 13) - cyl(3.1, 7.9, 10), "magnet": cyl(3, 8, 9.9)})["magnet"]
    assert it.status == PASS and "围死" in it.summary


def test_what_is_too_much_to_work_out_is_not_called_a_way_out(monkeypatch):
    """A closed box, and one with a hole in its lid, first with room for enough cubes and then for only a few."""
    shut = box(-20, 20, -20, 20, -20, 20) - box(-6, 6, -6, 6, -6, 6)
    walls, holed = (cavity.Walls([b], ((0, 0, 0), (0, 0, 0))) for b in (shut, shut - cyl(2.4, 5, 21)))
    assert cavity.stays(walls, (0, 0, 0), 2) and cavity.way_out(walls, (0, 0, 0), 2) is None
    assert cavity.stays(holed, (0, 0, 0), 2) is None and cavity.way_out(holed, (0, 0, 0), 2) == pytest.approx(4.8, abs=0.3)
    monkeypatch.setattr(cavity, "CUBES", 500)
    for w in (walls, holed):
        assert w.closed((0, 0, 0), 2, 6) is cavity.UNSURE and cavity.stays(w, (0, 0, 0), 2) is None and cavity.way_out(w, (0, 0, 0), 2) is None


def test_a_plate_on_screws_that_can_tilt_shuts_nothing_in(tmp_path):
    """Two screws come through a thin base with 0.5 mm of play; the plate is 115 mm further on and swings by 10 mm."""
    deep = 115
    base = (box(-60, 60, -20, 20, 0, 3) + box(-70, -60, -20, 20, -deep - 25, 3) + box(60, 70, -20, 20, -deep - 25, 3)
            + box(-70, 70, -20, 20, -deep - 25, -deep - 8) + box(-8, 8, -8, 8, -deep - 9, -deep - 6.05) - cyl(4.1, -deep - 14.1, -deep - 5))
    plate_, nuts, screws, holes = box(-55, 55, -14, 4.3, -deep - 6, -deep), {}, {}, []
    for i, x in (("1", -50), ("2", 50)):
        base, plate_ = base - cyl(1.7, -1, 4, x), plate_ - cyl(1.25, -deep - 7, 1 - deep, x)
        nuts[f"n{i}"] = cyl(2.75, -3.5, -0.5, x) - cyl(1.25, -4, 0, x)
        screws[f"s{i}"] = (cyl(1.5, -deep - 6, 3, x) + cyl(2.75, 3, 6, x), [x, 0], [f"b{i}", f"m{i}", f"p{i}"])
        holes += [at(f"b{i}", "base", [x, 0], 3, 0, 3.4, "loose"), at(f"m{i}", f"n{i}", [x, 0], -.5, -3.5, 2.5, "self_tap"), at(f"p{i}", "plate", [x, 0], -deep, -deep - 6, 2.5, "self_tap")]
    r = bolted(tmp_path / "p", {"base": base, "magnet": cyl(4, -deep - 14.1, -deep - 6.1), "plate": plate_, **nuts}, screws, holes)
    assert r["magnet"].status == UNCHECKED


@pytest.mark.parametrize("between", [
    {"m": box(-8, 8, -8, 8, 10, 16)}, {"m": box(-8, 8, -8, 8, 10, 13), "n": box(-8, 8, -8, 8, 13, 16)},
    {"m": bd.Pos(0, 0, 13) * bd.Rot(90, 0, 0) * bd.Cylinder(3, 16)}])
def test_what_a_screwed_cover_presses_on_is_not_said_to_fall_out(tmp_path, between):
    base = box(-20, 20, -15, 15, 0, 10) - cyl(1.25, -1, 11, -15) - cyl(1.25, -1, 11, 15)
    cover = box(-20, 20, -8, 8, 16, 19) - cyl(1.7, 15, 20, -15) - cyl(1.7, 15, 20, 15)
    screws, holes = {}, []
    for i, x in (("1", -15), ("2", 15)):
        screws[f"s{i}"] = (bolt(x, 0, 19, deep=16), [x, 0], [f"c{i}", f"b{i}"])
        holes += [at(f"c{i}", "cover", [x, 0], 19, 16, 3.4, "loose"), at(f"b{i}", "base", [x, 0], 10, 0, 2.5, "self_tap")]
    r = bolted(tmp_path / "p", {"base": base, **between, "cover": cover}, screws, holes)
    assert stays_on(r["cover"]) and all(r[n].status == UNCHECKED and "这个力没查" in r[n].summary for n in between)


def test_a_long_pin_swings_further_than_the_arm_it_sits_in(tmp_path):
    """The arm tilts by 2 degrees under its screws; the end of the pin, 200 mm down, goes 7 mm to the side."""
    z = -200
    base = box(-14, 14, -12, 12, z - 45, z - 40) + cyl(3.4, z - 40, z)
    arm = box(-10.5, 10.5, -4.5, 4.5, 0, 3) - cyl(2.95, -1, 4)
    pin, collar = cyl(3, z + 0.5, 3), cyl(4.2, z + 10.1, z + 14) - cyl(2.95, z + 9, z + 15)
    bush = cyl(3.6, z, z + 10) - cyl(3.1, z - 1, z + 11)
    screws = {"pin": (pin, [0, 0], ["g", "k", "l"])}
    holes = [at("g", "arm", [0, 0], 3, 0, 5.9, "tight"), at("k", "collar", [0, 0], z + 14, z + 10.1, 5.9, "tight"), at("l", "bush", [0, 0], z + 10, z, 6.2, "slip")]
    for x, a, b in ((-8, -14, -10), (8, 10, 14)):
        base += box(a, b, -12, 12, z - 45, -8) + box(min(a, x - 2), max(b, x + 2), -2, 2, -12, -8) + cyl(2, -9, 0, x)
        base, arm = base - cyl(1.25, -11.9, 1, x), arm - cyl(1.7, -1, 4, x)
        screws[f"s{x}"] = (bolt(x, 0, 3.15, head=2, deep=12), [x, 0], [f"c{x}", f"b{x}"])
        holes += [at(f"c{x}", "arm", [x, 0], 3, 0, 3.4, "loose"), at(f"b{x}", "base", [x, 0], 0, -9, 2.5, "self_tap")]

    def turned(s, deg, down=0.0):
        return bd.Pos(0, -2, 0.001) * bd.Rot(deg, 0, 0) * bd.Pos(0, 2, -down) * s

    def meet(a, b):
        c = a & b
        return c is not None and sum(s.volume for s in c.solids()) > 1e-6
    fixed = [base, *(s for n, (s, _, _) in screws.items() if n != "pin")]
    for k in range(0, 22, 3):           # the way out: it tilts, then the bush slides off
        assert not any(meet(turned(m, k / 10, d), f) for m, d in ((arm, 0), (pin, 0), (collar, 0), (bush, -0.09)) for f in fixed)
    for k in range(0, 21, 2):
        assert not any(meet(turned(bush, 2.1, k - 0.09), f) for f in [*fixed, *(turned(m, 2.1) for m in (arm, pin, collar))])
    r = bolted(tmp_path / "p", {"base": base, "bush": bush, "collar": collar, "arm": arm}, screws, holes)
    assert r["arm"].status == r["bush"].status == UNCHECKED, r["bush"].summary


def test_a_way_out_about_as_big_as_the_ball_is_not_given_as_a_size(tmp_path):
    ball = bd.Pos(3.2, 3.2, 3.0) * bd.Sphere(3)
    it = put(tmp_path / "p", {"base": bent(5.9), "ball": ball})["ball"]
    assert it.status == UNCHECKED and "算不准" in it.summary and "way_out_mm" not in it.details


def test_what_is_in_the_way_is_named_the_same_every_time(monkeypatch):
    """Two parts held to each other, each with something else in its way: a set comes in another order in every run."""
    hold = object.__new__(Holding)
    monkeypatch.setattr(Holding, "_hits", lambda self, m, n, way: (m, n) in {("a", "x"), ("b", "y")})
    assert hold._meets(["a", "b"], ["y", "x"], ALONG_Z) == hold._meets(["b", "a"], ["y", "x"], ALONG_Z) == "x"


def test_an_arm_held_at_two_heights_turns_about_the_line_through_both_holes(tmp_path):
    base = box(-14, 14, -114, 8, -26, -22) + box(-13, 13, -113, -87, -22, -0.1) - cyl(9.1, -18.2, 1, 0, -100) + cyl(1.9, -22.5, 0) + cyl(1.9, -22.5, 80, 5)
    base = base - cyl(1.25, -12, 1) - cyl(1.25, 68, 81, 5)
    arm = box(-3, 8, -8, -4, 0, 81) + box(-2.2, 2.2, -5, 2.2, 0, 1) + box(2.8, 7.2, -5, 2.2, 80, 81) + box(-3, 3, -100, -6, 0, 3) + cyl(10.5, 0, 3, 0, -100)
    arm = arm - cyl(1.55, -1, 2) - cyl(1.55, 79, 82, 5)
    ball = bd.Pos(0, -100, -9.15) * bd.Sphere(9)
    s1, s2 = (cyl(1.5, z - 10, z, x) + cyl(1.9, z, z + 2, x) for x, z in ((0, 1.05), (5, 81.05)))

    def meet(a, b):
        c = a & b
        return c is not None and sum(s.volume for s in c.solids()) > 1e-6

    def swung(deg):
        return bd.Pos(0, 0, 0.025) * arm.rotate(bd.Axis((0, 0, 0.5), (5, 0, 80)), deg)
    for k in range(0, 13, 2):               # the way out: the arm swings aside, then the ball is lifted out
        assert not any(meet(swung(-k), x) for x in (base, s1, s2, ball))
    for z in range(0, 31, 3):
        assert not any(meet(bd.Pos(0, 0, z) * ball, x) for x in (base, s1, s2, swung(-12)))
    r = bolted(tmp_path / "p", {"base": base, "ball": ball, "arm": arm}, {"s1": (s1, [0, 0], ["c1", "b1"]), "s2": (s2, [5, 0], ["c2", "b2"])},
               [at("c1", "arm", [0, 0], 1, 0, 3.1, "slip"), at("b1", "base", [0, 0], 0, -12, 2.5, "self_tap"),
                at("c2", "arm", [5, 0], 81, 80, 3.1, "slip"), at("b2", "base", [5, 0], 80, 68, 2.5, "self_tap")])
    assert r["ball"].status != PASS, r["ball"].summary


def two_arms(root, *, radius, fr, thick, apart, off=0.0, neck=None, wide=5.0, change=None):
    """Two arms, each on two screws, meet over a ball in a pit: ({part: its item}, {side: arm}, all that does not move, the ball).
    The holes are 0.055 wider than the screws all round, and `off` to a side; `neck`: (radius, height) under the heads."""
    base = box(-30, 30, fr - 15, apart + 9, -2 * radius - 8, 0) - cyl(radius + 0.1, -2 * radius - 0.3, 1, 0, fr)
    ball, arms, screws, holes = bd.Pos(0, fr, -radius - 0.1) * bd.Sphere(radius), {}, {}, []
    for side in (-1, 1):
        x, name = side * (wide / 2 + 4.5), "lr"[side > 0]
        arm = box(*sorted((side * wide / 2, side * (wide / 2 + 9))), fr - 10, apart + 6, 0, thick)
        for j, y in enumerate((0, apart)):
            arm -= cyl(1.555, -1, 4, x + side * off * (2 * j - 1), y)
            base -= cyl(1.25, -9, 1, x, y)
            top = thick + (neck[1] if neck else 0.0)
            pin = cyl(1.5, -7, thick, x, y) + cyl(2.75, top, top + 3, x, y) + (cyl(neck[0], thick, top, x, y) if neck else [])
            screws[f"s{name}{j}"] = (pin, [x, y], [f"c{name}{j}", f"b{name}{j}"])
            holes += [at(f"c{name}{j}", name, [x, y], thick, 0, 3.11, "slip"), at(f"b{name}{j}", "base", [x, y], 0, -9, 2.5, "self_tap")]
        arms[side] = arm
    r = bolted(root, {"base": base, "ball": ball, "l": arms[-1], "r": arms[1]}, screws, holes, change=change)
    return r, arms, [base, *(s[0] for s in screws.values())], ball


def comes_out(arms, still, ball, swing, high):
    """Shown with the solids themselves: the arms go to `swing(side, 1)` without touching, then the ball is lifted out."""
    def meet(a, b):
        c = a & b
        return c is not None and sum(s.volume for s in c.solids()) > 1e-6
    way = [swing(side, k / 4) for side in arms for k in range(5)]
    away = [swing(side, 1) for side in arms]
    return not any(meet(m, x) for m in way for x in [*still, ball]) and not any(meet(bd.Pos(0, 0, z) * ball, x) for z in range(0, high, 2) for x in [*still, *away])


def test_a_hole_drawn_beside_its_screw_can_go_further_to_the_other_side(tmp_path):
    r, arms, still, ball = two_arms(tmp_path / "p", radius=6.0, fr=-100, thick=3, apart=6, off=0.045, wide=7.0)
    turn = math.degrees(math.atan(2 * 0.098 / 6))
    assert comes_out(arms, still, ball, lambda side, k: arms[side].rotate(bd.Axis((side * 8, 3, 0), (0, 0, 1)), side * turn * k), 16)
    assert r["ball"].status != PASS, r["ball"].summary


@pytest.mark.parametrize("neck, free", [(0.6, True), (1.5, False)])
def test_a_thin_arm_that_slides_onto_the_neck_of_its_screws_can_turn(tmp_path, neck, free):
    def shank(d):
        for n, row in d["standard_parts"].items():
            row["diameter"]["value"] = 3.0
    r, arms, still, ball = two_arms(tmp_path / "p", radius=9.0, fr=-23, thick=0.2, apart=5, neck=(neck, 0.21), change=shank)
    turn = math.degrees(2 * (1.555 - neck - 0.02) / 5)

    def swing(side, k):         # up onto the neck, then to the side
        return bd.Pos(0, 0, min(2 * k, 1) * 0.205) * arms[side].rotate(bd.Axis((side * 7, 2.5, 0), (0, 0, 1)), side * turn * max(2 * k - 1, 0))
    assert comes_out(arms, still, ball, swing, 22) == free and r["ball"].status != PASS


def test_narrow_rims_beside_each_other_do_not_keep_a_part_from_leaning(tmp_path):
    """Rings of 0.24 around a hole with 1.5 of play: they cross in two places only, and the arm leans over these."""
    def ring(z0, z1, y):
        return cyl(5.24, z0, z1, 0, y) - cyl(5, z0 - 1, z1 + 1, 0, y)
    base, arm, screws, holes = box(-10, 10, -10, 110, -12, -3), box(-60, 60, -7, 107, 0.7, 0.9), {}, []
    for j, y in enumerate((0, 100)):
        base = base + ring(-3, 0, y) - cyl(3.35, -13, 0, 0, y)
        arm = arm + cyl(5.24, 0, 1.6, 0, y) - cyl(5, -1, 3, 0, y)
        screws[f"s{j}"] = (cyl(3.5, -9, 5.6, 0, y) + ring(1.8, 4.6, y) + cyl(5.24, 4.6, 5.6, 0, y), [0, y], [f"c{j}", f"b{j}"])
        holes += [at(f"c{j}", "arm", [0, y], 1.6, 0, 10, "loose"), at(f"b{j}", "base", [0, y], -3, -12, 6.7, "self_tap")]
    bolted(tmp_path / "p", {"base": base, "arm": arm}, screws, holes)
    pkg = load(tmp_path / "p")
    hold = Holding(pkg, run_checks(pkg))
    assert "arm" not in hold.held and "arm" not in hold.rigid()


@pytest.mark.parametrize("washer", [False, True])
def test_a_hole_whose_wall_is_whole_only_at_one_height(tmp_path, washer):
    """The lowest bit of each hole is a slot: once the arm is lifted, its whole ring is around the neck of the screw and only the
    slot around the shank. `washer`: the arms are said to come in `with` the screws, whose holes nobody looks at."""
    thick, step, neck = (2, 1.94, 0.07) if washer else (1, 0.09, 0.93)
    base = box(-60, 60, -117, 36.5, -59, 0) - cyl(27.1, -54.3, 1, 0, -85)
    ball, arms, screws, holes = bd.Pos(0, -85, -27.1) * bd.Sphere(27), {}, {}, []
    for s, n in ((-1, "l"), (1, "r")):
        x = s * 13.8
        arm = box(*sorted((s * 2, s * 25.6)), -85, 32.3, 0, thick) + box(*sorted((s * 2, s * 29)), -114, -56, 0, thick)
        for j, (y, way) in enumerate(((0, -s), (20.5, s))):
            e, top = x + way * 2.7, thick + neck
            base -= cyl(7.75, -9, 1, x, y)
            arm = arm - cyl(8.5, -1, 3, x, y) - box(*sorted((x, e)), y - 8.5, y + 8.5, -1, step) - cyl(8.5, -1, step, e, y)
            screws[f"s{n}{j}"] = (cyl(8, -8, thick, x, y) + cyl(4, thick, top, x, y) + cyl(11.6, top, top + 3, x, y), [x, y], [f"b{n}{j}"] if washer else [f"c{n}{j}", f"b{n}{j}"])
            holes += [at(f"b{n}{j}", "base", [x, y], 0, -9, 15.5, "self_tap")] + ([] if washer else [at(f"c{n}{j}", n, [x, y], thick, 0, 17, "loose")])
        arms[s] = arm
    up = neck - 0.008

    def swing(s, k):
        return bd.Pos(0, 0, up * min(4 * k, 1)) * arms[s].rotate(bd.Axis((s * 13.8, 10.25, 0), (0, 0, 1)), s * 16.5 * max(4 * k - 1, 0) / 3)
    assert comes_out(arms, [base, *(v[0] for v in screws.values())], ball, swing, 56)

    def change(d):
        for row in d["standard_parts"].values():
            row["diameter"]["value"] = 16.0
        if washer:
            for t in d["steps"]:
                if t["action"] == "insert" and t["part"].endswith("0"):
                    t["with"] = [t["part"][1]]
            d["steps"] = [t for t in d["steps"] if t.get("part") not in ("l", "r")]
    r = bolted(tmp_path / "p", {"base": base, "ball": ball, "l": arms[-1], "r": arms[1]}, screws, holes, change=change)
    assert r["ball"].status != PASS, r["ball"].summary


@pytest.mark.parametrize("kind", ["one", "two", "three", "two heights", "pins"])
def test_what_hangs_on_a_screw_stays_on_it_and_is_no_wall(tmp_path, kind):
    """The guard. That a part cannot come off is shown by a ring between two discs (`dumbbell`), without any play in it. How far it moves
    under its screws is not known: a bound on that was tried and dropped, for review upon review found a shape that moved further.
    So nothing may pass because such a part is in its way. Bring that back only with a proof for every shape, and change this test then."""
    spots = {"one": [(-10, 0)], "three": [(-10, -5), (10, 0), (-10, 5)]}.get(kind, [(-10, 0), (10, 0)])
    base, cover, screws, holes = box(-15, 15, -8, 8, 0, 10) - cyl(3.1, 6, 11), box(-15, 15, -8, 8, 10, 13), {}, []
    if kind == "two heights":
        cover += box(6, 14, -4, 4, 13, 23)
    for j, (x, y) in enumerate(spots):
        top = 23 if kind == "two heights" and j else 13
        d, fit = (2.9, "tight") if kind == "pins" else (2.5, "self_tap")
        base, cover = base - cyl(d / 2, -1, 11, x, y), cover - cyl(1.6, 9, 24, x, y)
        screws[f"s{j}"] = (bolt(x, y, top, deep=top - 1), [x, y], [f"c{j}", f"b{j}"])
        holes += [at(f"c{j}", "cover", [x, y], top, 10, 3.2, "slip"), at(f"b{j}", "base", [x, y], 10, 0, d, fit)]
    r = bolted(tmp_path / "p", {"base": base, "magnet": MAGNET, "cover": cover}, screws, holes)
    assert stays_on(r["cover"]) and r["magnet"].status == UNCHECKED
    pkg = load(tmp_path / "p")
    hold = Holding(pkg, run_checks(pkg))
    assert hold.rigid() == {"base", *screws} and hold.held == {"base", "cover", *screws}
    assert not any(k.why for k in hold.links if k.kind == "ring") and sum(k.kind == "ring" for k in hold.links) == len(spots)
    assert [f.name for f in dataclasses.fields(Link)] == ["a", "b", "step", "kind", "how", "why", "unsure", "seen", "limits", "proof"]         # no room for a play


def test_walls_are_only_what_is_one_with_the_base(tmp_path, monkeypatch):
    """What the proof really builds its walls of: were a held cover among them, this would see it."""
    given, old = [], held.cavity.Walls
    monkeypatch.setattr(held.cavity, "Walls", lambda shapes, near: (given.append(list(shapes)), old(shapes, near))[1])
    # shut in by the base alone, so that the proof is tried, with a screwed cover right beside it
    box_ = box(-15, 15, -8, 8, 0, 10) - cyl(3.1, 3, 9.6) - cyl(1.25, -1, 11, -10) - cyl(1.25, -1, 11, 10)
    r = bolted(tmp_path / "p", {"base": box_, "magnet": cyl(3, 3.1, 9.5), "cover": COVER}, TWO, TWO_HOLES)
    assert r["magnet"].status == PASS and stays_on(r["cover"])
    assert given and all(abs(x.volume - COVER.volume) > 1 for shapes in given for x in shapes)


def test_what_a_screw_bites_into_after_the_base_is_no_wall(tmp_path):
    """A screw up through the base bites into the cover: it leans in the hole of the base, and the cover goes with it."""
    base = box(-15, 15, -8, 8, 0, 10) - cyl(3.1, 6, 11) - cyl(1.25, 5, 11, -10) - cyl(1.25, 5, 11, 10)
    cover = box(-15, 15, -8, 8, 10, 20) - cyl(1.25, 9, 21, -10) - cyl(1.25, 9, 21, 10)
    screws = {f"s{j}": (cyl(1.5, 5, 20, x) + cyl(2.75, 20, 22, x), [x, 0], [f"c{j}", f"b{j}"]) for j, x in enumerate((-10, 10))}
    holes = [h for j, x in enumerate((-10, 10)) for h in (at(f"c{j}", "cover", [x, 0], 20, 10, 2.5, "self_tap"), at(f"b{j}", "base", [x, 0], 10, 5, 2.5, "self_tap"))]
    r = bolted(tmp_path / "p", {"base": base, "magnet": MAGNET, "cover": cover}, screws, holes)
    pkg = load(tmp_path / "p")
    hold = Holding(pkg, run_checks(pkg))
    assert "cover" in hold.held and "cover" not in hold.rigid()
    assert r["cover"].status == PASS and r["magnet"].status == UNCHECKED and "cover 靠螺丝或销固定，孔里有间隙，能不能稍微转开" in r["magnet"].summary


# ---- parts that come off their pin although they look stopped at both ends. All of these had passed

def on_a_pin(root, base, link, pin, holes, way=(-1, 0, 0)):
    return bolted(root, {"base": base, "link": link}, {"pin": (pin, [0, 0], [h["id"] for h in holes])}, holes,
                  change=lambda d: d["steps"][1].update(path={"dir": list(way), "approach_mm": 60}))


def turned(shape, x, z, t):
    return bd.Pos(x, 0, z) * bd.Rot(0, math.degrees(t), 0) * shape


@pytest.mark.parametrize("tip", [19, 15, -3])
def test_a_pin_that_ends_inside_the_part_does_not_keep_it(tmp_path, tip):
    """The base reaches round below the link, but the pin does not go down to it: the link leans and goes round the end of the pin.
    Pressed in on both sides (-3) it would stay, but that is not shown either."""
    base = (box(-16, -10, -5, 5, -7, 29) + box(-16, 3, -5, 5, -7, -3) + box(-16, 3, -5, 5, 25, 29) + cyl(2, -3.5, 0) + cyl(2.5, 22, 25.5)) - cyl(1.45, 21, 30)
    if tip < 1:
        base -= cyl(1.45, -7.5, 1)
    link, pin = box(-2.5, 12, -2.5, 2.5, 0, 20) - cyl(1.7, -1, 21), cyl(1.5, tip, 29) + cyl(2.75, 29, 31)
    if tip == 19:       # it is really out: every pose is clear, by solids
        way = [(0, 1, 0), (3.95, .6, -.2025), (4.95, .6, -.2525), (5.75, .5, -.29), (6.15, .2, -.3025), (12.1, .1, -.45), (40, .1, -.45)]
        poses = [turned(link, *(u + (v - u) * k / 40 for u, v in zip(a, b, strict=True))) for a, b in pairwise(way) for k in range(41)]
        assert min(m.distance_to(s) for m in poses for s in (base, pin)) > 0.015 and poses[-1].bounding_box().min.X > base.bounding_box().max.X + 20
    holes = [at("g", "base", [0, 0], 29, 22, 2.9, "tight"), at("l", "link", [0, 0], 21, 1, 3.4, "slip")]
    if tip < 0:
        holes.append(at("b", "base", [0, 0], 0, -7, 2.9, "tight"))
    r = on_a_pin(tmp_path / "p", base, bd.Pos(0, 0, 1) * link, pin, holes)
    assert hung(r["link"]), r["link"].summary


def test_a_ring_round_a_pin_whose_end_is_flush_with_the_base_below(tmp_path):
    """The whole ring is still on the pin at its lowest, and yet it leans into the wide hole below and goes round the end."""
    base = (box(-30, -20, -5, 5, -6, 18) + box(-30, -11, -5, 5, -6, 0) + box(-30, 0, -5, 5, 12, 18) + cyl(14, -6, 0) + cyl(13, 12, 18)) - cyl(12, -7, 1) - cyl(1.45, 11, 19)
    r = on_a_pin(tmp_path / "p", base, bd.Pos(0, 0, 2) * (cyl(12.5, 0, 1) - cyl(10, -1, 2)), cyl(1.5, 0, 18) + cyl(2.75, 18, 20),
                 [at("g", "base", [0, 0], 18, 12, 2.9, "tight"), at("l", "link", [0, 0], 3, 2, 20, "loose")])
    assert r["link"].status != PASS, r["link"].summary


def test_a_fork_round_what_grips_a_pin_without_a_head(tmp_path):
    """One plate of the link above the tongue, one below: lowered, the lower one is off the pin and swings past the tongue."""
    base = (box(-30, -20, -5, 5, -40, 5) + box(-20, 0, -2, 2, 0, 5) + cyl(2, 0, 5)) - cyl(1.45, -1, 6)
    link = (box(-2.5, 14, -2.5, 2.5, 0, 39) - box(-3, 10, -3, 3, 2, 37)) - cyl(1.7, -1, 40)
    r = on_a_pin(tmp_path / "p", base, bd.Pos(0, 0, -3) * link, cyl(1.5, -2, 36),
                 [at("u", "link", [0, 0], 36, 34, 3.4, "slip"), at("g", "base", [0, 0], 5, 0, 2.9, "tight"), at("l", "link", [0, 0], -1, -3, 3.4, "slip")])
    assert r["link"].status != PASS, r["link"].summary


def test_a_loose_washer_is_no_stop(tmp_path):
    """The hole of the cover is wider than the head: only the washer is in its way, and that may shift itself."""
    base, cover, washer = box(-15, 15, -8, 8, 0, 10) - cyl(1.25, -1, 11), box(-15, 15, -8, 8, 10, 13) - cyl(3.2, 9, 14), cyl(5, 13, 14) - cyl(1.6, 12, 15)

    def change(d):
        for t in d["steps"]:
            if t["action"] == "insert":
                t["with"] = ["washer"]
        d["steps"] = [t for t in d["steps"] if t.get("part") != "washer"]
    r = bolted(tmp_path / "p", {"base": base, "cover": cover, "washer": washer}, {"s": (bolt(0, 0, 14, deep=13), [0, 0], ["c", "b"])},
               [at("c", "cover", [0, 0], 13, 10, 6.4, "loose"), at("b", "base", [0, 0], 10, 0, 2.5, "self_tap")], change=change)
    assert r["cover"].status != PASS, r["cover"].summary


def test_a_wheel_round_a_post_that_grips_the_pin_inside(tmp_path):
    """What grips the pin stands inside the wheel as well, so the wheel goes over the top of it: up, and then away sideways."""
    base = (box(-15, 30, -15, 15, -6, 0) + box(-25, -15, -15, 15, -6, 34) + box(-25, 15, -15, 15, 30, 34) + cyl(4, -1, 10)) - cyl(1.45, -7, 11) - cyl(3, 29, 35)
    wheel, pin = cyl(9, .5, 5.5) - cyl(4.5, -1, 7), cyl(1.5, -5, 9)
    way = [bd.Pos(0, 0, 11.5 * k / 50) for k in range(51)] + [bd.Pos(60 * k / 120, 0, 11.5) for k in range(121)]
    assert min((p * wheel).distance_to(s) for p in way for s in (base, pin)) > 0.49 and (way[-1] * wheel).bounding_box().min.X > base.bounding_box().max.X + 20

    def change(d):
        d["steps"][1]["path"] = {"dir": [0, 0, -1], "approach_mm": 11.5}
        d["steps"][2]["approach_mm"] = 15
    r = bolted(tmp_path / "p", {"base": base, "wheel": wheel}, {"pin": (pin, [0, 0], ["g", "w"])},
               [at("g", "base", [0, 0], 10, -6, 2.9, "tight"), at("w", "wheel", [0, 0], 5.5, .5, 9, "loose")], change=change)
    assert r["wheel"].status != PASS, r["wheel"].summary


def test_one_intersection_that_goes_wrong_does_not_decide_alone(monkeypatch):
    """What is in the way at any place is in the way; only when no place shows it is an error an error. Pulled back, the other one meets the same."""
    hold, up, down = object.__new__(Holding), (0.0, 0.0, 1.0), (-0.0, -0.0, -1.0)
    bodies = {"cube": held.geom.body(bd.Solid.make_box(4, 4, 4)), "block": held.geom.body(bd.Solid.make_box(4, 4, 20).moved(bd.Pos(0, 0, 4.2)))}
    hold.body, old, tried = bodies.get, held.geom.common_pieces, []

    def breaks(when):
        def pieces(a, b):
            tried.append(a.box[0][2])
            if when(len(tried)):
                raise ValueError("incomplete")
            return old(a, b)
        tried.clear()
        hold._hit = {}
        monkeypatch.setattr(held.geom, "common_pieces", pieces)
    breaks(lambda n: n == 1)
    assert hold._hits("cube", "block", up) and len(tried) == 2 and hold._hits("block", "cube", down) and len(tried) == 2
    breaks(lambda n: True)
    with pytest.raises(ValueError):
        hold._hits("cube", "block", up)
    breaks(lambda n: False)
    assert not hold._hits("cube", "block", down) and not tried        # the boxes part: nothing to intersect


# ---- a printed part of several pieces
def test_a_part_in_two_solids_of_which_only_one_is_bitten(tmp_path):
    base = box(-15, 15, -30, 15, 0, 10) - cyl(1.25, -1, 11, 0, -22)
    kept, free = box(-8, 8, -28, -16, 10, 14) - cyl(1.25, 9, 15, 0, -22), box(-8, 8, -8, 8, 10, 14) - cyl(1.25, 9, 15)
    cover, s, t = box(-8, 8, -8, 8, 14, 17) - cyl(1.7, 13, 18), bolt(0, 0, 17, deep=6), bolt(0, -22, 14)
    for k in range(40):         # the free solid, the cover and their screw lift off together
        assert not any(geom.common_pieces(bd.Pos(0, 0, k / 2) * x, y) for x in (free, cover, s) for y in (base, kept, t))
    r = bolted(tmp_path / "p", {"base": base, "mid": bd.Compound([kept.solids()[0], free.solids()[0]]), "cover": cover}, {"s": (s, [0, 0], ["c", "m"]), "t": (t, [0, -22], ["m2", "b"])},
               [at("c", "cover", [0, 0], 17, 14, 3.4, "loose"), at("m", "mid", [0, 0], 14, 10, 2.5, "self_tap"),
                at("m2", "mid", [0, -22], 14, 10, 2.5, "self_tap"), at("b", "base", [0, -22], 10, 0, 2.5, "self_tap")])
    assert not [n for n, it in r.items() if it.status == PASS], {n: it.summary for n, it in r.items()}
    assert "2 块互不相连的实体" in r["mid"].summary


@pytest.mark.parametrize("gap, kind, kept", [(0, "printed", True), (.5, "printed", False), (.5, "bought", True)])
def test_a_part_of_two_solids_is_one_when_they_touch_or_when_it_is_bought(tmp_path, gap, kind, kept):
    base, screw = box(-15, 15, -15, 15, 0, 10) - cyl(1.25, -1, 11), bolt(0, 0, 13)
    two = bd.Compound([(box(-6, 6, -6, 6, 10, 13) - cyl(1.25, 9, 14)).solids()[0], box(6 + gap, 12, -6, 6, 10, 13).solids()[0]])
    r = bolted(tmp_path / "p", {"base": base, "top": two}, {"s": (screw, [0, 0], ["t", "b"])},
               [at("t", "top", [0, 0], 13, 10, 2.5, "self_tap"), at("b", "base", [0, 0], 10, 0, 2.5, "self_tap")], change=lambda d: d["parts"]["top"].update(kind=kind))
    assert (r["top"].status == PASS) is kept and r["top"].status != FAIL


def test_one_piece_that_is_shut_in_does_not_keep_the_other(tmp_path):
    base = box(-15, 15, -15, 15, 0, 30) - box(-7, 7, -7, 7, 5, 25)
    two = bd.Compound([box(-3, 3, -3, 3, 6, 12).solids()[0], box(-3, 3, -3, 3, 40, 42).solids()[0]])
    assert put(tmp_path / "p", {"base": base, "in": two})["in"].status != PASS


def two(*shapes):
    return bd.Compound([s for x in shapes for s in x.solids()])


@pytest.mark.parametrize("begun", [["a", "b"], ["b", "a"]])
def test_a_piece_in_a_joined_lot_that_only_words_keep(tmp_path, begun):
    base, b = box(-15, 15, -15, 15, 0, 10) - cyl(1.25, -1, 11), box(-6, 6, -6, 6, 10, 13) - cyl(1.25, 9, 14)
    a = two(box(6, 12, -6, 6, 10, 13), box(6, 12, -6, 6, 13.5, 16))         # the upper one lies loose
    root = tmp_path / "p"

    def change(d):
        d["steps"] = [d["steps"][0], {"id": "1b", "action": "state", "in": "k", "installed": begun},
                      {"id": "1c", "action": "join", "sub": "k", "path": {"dir": ALONG_Z, "approach_mm": 30}}, d["steps"][-1]]
    with pytest.raises(KeyError):       # bolted() wants a "part" in every step; the package is written by then
        bolted(root, {"base": base, "b": b, "a": a}, {"s": (bolt(0, 0, 13), [0, 0], ["t", "g"])},
               [at("t", "b", [0, 0], 13, 10, 2.5, "self_tap"), at("g", "base", [0, 0], 10, 0, 2.5, "self_tap")], change=change)
    assert {i.id: i for i in run_checks(load(root))}["1c.held"].status != PASS


def test_a_loose_piece_of_the_base_is_no_wall(tmp_path):
    base = two(box(-15, 15, -15, 15, 0, 20) - box(-7, 7, -7, 7, 5, 21), box(-15, 15, -15, 15, 20.5, 24))       # the lid lies loose
    it = put(tmp_path / "p", {"base": base, "in": box(-5, 5, -5, 5, 6, 16)}, change=lambda d: d["steps"][1].pop("path"))["in"]
    assert it.status != PASS


def test_a_box_of_two_pieces_says_so_and_not_to_make_the_way_out_smaller(tmp_path):
    base = two(box(-15, 15, -15, 15, 0, 30) - box(-7, 7, -7, 7, 5, 25), box(60, 65, 0, 5, 0, 5))
    it = put(tmp_path / "p", {"base": base, "in": box(-3, 3, -3, 3, 6, 12)})["in"]
    assert it.status == UNCHECKED and "2 块互不相连的实体" in it.summary and "出口收小" not in it.summary


@pytest.mark.parametrize("begun", [["a", "b", "c"], ["b", "a", "c"], ["c", "b", "a"]])
def test_a_part_in_pieces_does_not_part_the_others_whichever_comes_first(tmp_path, begun):
    a = two(box(-5, 5, 20, 25, 0, 5), box(-5, 5, 20, 25, 6, 9))
    put(tmp_path / "p", {"a": a, "b": box(-15, 15, -15, 15, 0, 10), "c": box(-5, 5, -5, 5, 10, 15)})
    pkg = load(tmp_path / "p")
    pkg.steps[0].installed = begun
    hold = Holding(pkg, [], [])
    assert {frozenset((k.a, k.b)) for k in hold.links if not k.why} >= {frozenset("bc")} and all(k.why for k in hold.links if "a" in (k.a, k.b))


def test_two_pieces_in_a_shut_box_are_said_to_be_two(tmp_path):
    base = box(-15, 15, -15, 15, 0, 30) - box(-7, 7, -7, 7, 5, 25)
    it = put(tmp_path / "p", {"base": base, "in": two(box(-3, 3, -3, 3, 6, 12), box(-3, 3, -3, 3, 14, 20))})["in"]
    assert it.status == UNCHECKED and "2 块互不相连的实体" in it.summary and "bought" in it.summary


def test_many_pieces_are_counted_quickly(tmp_path, monkeypatch):
    many, looked, real = two(*(cyl(1, 10, 11, 3 * (k % 10), 3 * (k // 10)) for k in range(100))), [], held.geom.nearest
    put(tmp_path / "p", {"base": box(-20, 40, -20, 40, 0, 10), "in": many})
    hold = Holding.__new__(Holding)
    hold.pkg, hold._bodies, hold._pieces = load(tmp_path / "p"), {}, {}
    monkeypatch.setattr(held.geom, "nearest", lambda *a: (looked.append(1), real(*a))[1])
    assert hold.pieces("in") == 100 and not looked
