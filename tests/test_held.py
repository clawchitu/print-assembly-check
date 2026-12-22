"""Whether every part stays in: only a proof passes, only a way out fails."""
import hashlib
import itertools
import json
import math
import shutil
from pathlib import Path

import build123d as bd
import numpy as np
import pytest
from scipy.optimize import linprog
from synth import box, build, cyl, hole, plate

from pac import cavity
from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import run_checks
from pac.held import Holding, Tie, _goes, steadied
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
    assert r["cover"].status == PASS and "整圈挡住" in r["cover"].summary
    assert r["magnet"].status == PASS and "围死" in r["magnet"].summary
    assert out(put(tmp_path / "bare", {"base": POCKET, "magnet": MAGNET})["magnet"])


def test_a_magnet_in_a_cover_that_nothing_holds_comes_off_with_it(tmp_path):
    base = box(-15, 15, -8, 8, 0, 10) - cyl(1.25, -1, 11, -10) - cyl(1.25, -1, 11, 10)
    cover = box(-15, 15, -8, 8, 10, 18) - cyl(1.7, 9, 19, -10) - cyl(1.7, 9, 19, 10) - cyl(3.1, 9, 14)
    parts = {"base": base, "magnet": cyl(3, 10.05, 13.95), "cover": cover}
    r = put(tmp_path / "loose", parts)
    assert out(r["cover"]) and out(r["magnet"]) and "整组" in r["magnet"].summary and "cover" in r["magnet"].summary
    screws = {n: (bolt(x, 0, 18, deep=15), [x, 0], [f"c{n[1]}", f"b{n[1]}"]) for n, x in (("s1", -10), ("s2", 10))}
    r = bolted(tmp_path / "held", parts, screws, [{**h, **({"from": [*h["from"][:2], 18]} if h["part"] == "cover" else {})} for h in TWO_HOLES])
    assert r["cover"].status == PASS and r["magnet"].status == PASS


def test_a_plate_under_two_screws_is_kept_and_its_play_is_told(tmp_path):
    base = box(-15, 15, -8, 8, 0, 10) - cyl(1.25, -1, 11, -10) - cyl(1.25, -1, 11, 10)
    it = bolted(tmp_path / "p", {"base": base, "cover": COVER}, TWO, TWO_HOLES)["cover"]
    assert it.status == PASS and "沿轴最多动 0.00 mm，横向每边最多 0.20 mm" in it.summary and "只有一颗" not in it.summary


@pytest.mark.parametrize("head", [True, False])
def test_a_link_on_a_pin(tmp_path, head):
    base = box(-15, 15, -8, 8, 0, 10) - cyl(1.45, -1, 11)
    link = box(-4, 20, -4, 4, 10.2, 13.2) - cyl(1.6, 9, 14)
    pin = cyl(1.5, 0, 13.5) + (cyl(2.75, 13.5, 15) if head else cyl(1.5, 13, 15))
    it = bolted(tmp_path / "p", {"base": base, "link": link}, {"pin": (pin, [0, 0], ["l", "b"])},
                [at("l", "link", [0, 0], 13.2, 10.2, 3.2, "slip"), at("b", "base", [0, 0], 10, 0, 2.9, "tight")])["link"]
    if head:
        assert it.status == PASS and "沿轴最多动 0.50 mm" in it.summary and "能绕它转" in it.summary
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
    assert "pac.assembly/2" in it.suggestions[0]["text"]          # the older format has no `secured_by` for a pin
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
    assert r["cover"].status == PASS and "只有一颗，能绕它转" in r["cover"].summary
    assert r["magnet"].status == UNCHECKED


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
def test_a_screw_keeps_what_its_head_sits_on(tmp_path):
    it = screwed(tmp_path / "p")["2.held"]
    assert it.status == PASS and "整圈挡住" in it.summary and "松没查" in it.summary and it.details["links"][0]["measurements"]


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
    assert it.status == UNCHECKED and "这次没查" in it.summary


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


def test_the_link_of_step_14_is_kept_by_its_pin_and_by_nothing_else(tmp_path):
    assert broken(tmp_path / "whole", "walle_step14", lambda d, root: None, "14")["14a.held"].status == PASS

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
    assert r["arm"].status == PASS and r["bush"].status == UNCHECKED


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
    assert r["arm"].status == PASS and r["bush"].status == UNCHECKED


def test_a_thin_magnet_in_a_wide_box_is_shut_in(tmp_path):
    """Too many small cubes for the whole box, but the pocket itself is small."""
    base = box(-30, 30, -8, 8, 0, 10) - cyl(3.1, 7.9, 11) - cyl(1.25, -1, 11, -25) - cyl(1.25, -1, 11, 25)
    cover = box(-30, 30, -8, 8, 10, 13) - cyl(1.7, 9, 14, -25) - cyl(1.7, 9, 14, 25)
    screws = {f"s{x}": (bolt(x, 0, 13), [x, 0], [f"c{x}", f"b{x}"]) for x in (-25, 25)}
    holes = [h for x in (-25, 25) for h in (at(f"c{x}", "cover", [x, 0], 13, 10, 3.4, "loose"), at(f"b{x}", "base", [x, 0], 10, 0, 2.5, "self_tap"))]
    it = bolted(tmp_path / "p", {"base": base, "magnet": cyl(3, 8, 9.9), "cover": cover}, screws, holes)["magnet"]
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
    assert r["plate"].status == PASS and "只有一颗" not in r["plate"].summary and r["magnet"].status == UNCHECKED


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
    assert r["cover"].status == PASS and all(r[n].status == UNCHECKED and "这个力没查" in r[n].summary for n in between)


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
    assert r["arm"].status == PASS and r["bush"].status == UNCHECKED, r["bush"].summary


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


AROUND = np.linspace(0, 2 * np.pi, 12, endpoint=False)


def across(way):
    u = np.cross(way, [1, 0, 0] if abs(way[0]) < 0.7 else [0, 1, 0])
    u /= np.linalg.norm(u)
    return u, np.cross(way, u)


def moved(point, way):
    """How far a point goes that way, for a unit of each of the 3 shifts and the 3 turns."""
    return [*way, *np.cross(point, way)]


def farthest(pins, points):
    """The furthest that any small motion of a rigid part takes one of the points, and it turns, while its holes stay around
    their pins and their rims between the stops: found by linear programming, without a formula. The unknowns are the 3
    shifts and 3 turns of the part and of every pin (a pin may sit in something that moves itself)."""
    rows, most, size = [], [], 6 * (1 + len(pins))

    def allow(mine, pin, much):
        row = np.zeros(size)
        row[:6] = mine
        if pin is not None:
            row[6 * (pin + 1):6 * (pin + 2)] = [-x for x in mine] if any(mine) else 0
        rows.append(row)
        most.append(much)
    shrink = np.cos(np.pi / len(AROUND))          # a polygon inside the circle: every motion found is one that can be
    for k, p in enumerate(pins):
        u, v = across(p["way"])
        for a in AROUND:
            out = np.cos(a) * u + np.sin(a) * v
            for z in (0, p["deep"]):
                allow(moved(p["at"] + z * p["way"], out), k, p["play"] * shrink - out @ p.get("off", np.zeros(3)))
            for up, r, room in ((1, p["radius"], p["along"]), (-1, *p.get("below", (p["radius"], p["along"])))):
                allow(moved(p["at"] + r * out, up * p["way"]), k, room)
        for w in (*np.eye(3), *-np.eye(3)):          # what the pin sits in
            for z in (0, p["deep"]):
                row = np.zeros(size)
                row[6 * (k + 1):6 * (k + 2)] = moved(p["at"] + z * p["way"], w)
                rows.append(row)
                most.append(p["shift"] / np.sqrt(3))
            row = np.zeros(size)
            row[6 * (k + 1) + 3:6 * (k + 2)] = w
            rows.append(row)
            most.append(p["turn"] / np.sqrt(3))

    def largest(aim):
        got = linprog([*(-x for x in aim), *[0] * (size - 6)], A_ub=np.array(rows), b_ub=most, bounds=[(None, None)] * size)
        return math.inf if got.status == 3 else -got.fun
    ways = [*np.eye(3), *(x / np.linalg.norm(x) for x in np.array(list(itertools.product((1, -1), repeat=3))[:4], dtype=float))]
    return max(largest(moved(p, w)) for p in points for w in ways), max(largest([0, 0, 0, *w]) for w in ways)


KINDS = {"two": 2, "two heights": 2, "deep and thin": 2, "on something loose": 2, "three": 3, "three, one askew": 3, "close together": 2}


@pytest.mark.parametrize("kind", KINDS)
def test_no_motion_goes_further_than_is_said(kind):
    """For parts on screws at random, turned any way: what is said is never less than what linear programming finds."""
    rng = np.random.default_rng(sorted(KINDS).index(kind))
    told = 0
    for _ in range(40):
        frame = bd.Plane(origin=tuple(rng.uniform(-30, 30, 3)), x_dir=tuple(rng.normal(size=3)), z_dir=tuple(rng.normal(size=3)))
        turn = np.array([tuple(frame.x_dir), tuple(frame.y_dir), tuple(frame.z_dir)]).T
        pins = []
        for k in range(KINDS[kind]):
            high = rng.uniform(5, 100) if kind != "two" and k else 0.0
            spot = np.array([(rng.uniform(1.2, 3) if kind == "close together" else rng.uniform(4, 60)) * k, rng.uniform(-10, 10) * (k == 2), high])
            way = np.array([0, 0, 1.0]) if not (kind == "three, one askew" and k == 2) else np.array([0.6, 0, 0.8])
            loose = kind == "on something loose"
            pins.append({"at": turn @ spot, "way": turn @ way, "deep": rng.choice([0.5, 30]) if kind == "deep and thin" else rng.uniform(1, 8), "play": rng.uniform(0, 0.05),
                         "along": rng.uniform(0, 0.03), "radius": rng.uniform(1, 5), "shift": rng.uniform(0, 0.05) * loose, "turn": rng.uniform(0, 0.002) * loose})
        ends = [[tuple(p["at"]), tuple(p["at"] + p["deep"] * p["way"])] for p in pins]
        ties = [Tie(tuple(p["way"]), e, p["shift"] + p["play"], p["shift"] + p["along"], p["along"] / p["radius"] + p["turn"], tuple(p["at"])) for p, e in zip(pins, ends)]
        middle = pins[0]["at"] if rng.random() < 0.5 else rng.uniform(-60, 60, 3)
        box = [tuple(middle + x) for x in rng.uniform(-1, 1, (3, 3)) * rng.choice([0.1, 5, 120])]
        said = steadied(ties, box, tuple(middle))
        if said is None:
            continue
        told += 1
        far, turns = farthest(pins, [np.array(x) for x in box])
        assert far <= _goes(said, box) + 1e-7 and turns <= said.turn + 1e-9, kind
    assert told >= 20


@pytest.mark.parametrize("ways", [[(0, 0, 1)], [(0, 0, 1), (0, 0.6, 0.8)], [(0, 0, 1), (1, 0, 0)], [(0, 0, 1), (0, 0, 1)]])
def test_what_no_formula_covers_is_not_called_steady(ways):
    """One pin, pins at an angle to each other, and two on one line."""
    ties = [Tie(w, [(0, 0, 9.0 * k)], 0.01, 0.01, 0.001, (0, 0, 9.0 * k)) for k, w in enumerate(ways)]
    assert steadied(ties, [(0, 0, 0)], (0, 0, 0)) is None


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
    assert comes_out(arms, still, ball, swing, 22) == free and (r["ball"].status == PASS) != free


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
    assert "arm" in hold.held and "arm" not in hold.firm()


@pytest.mark.parametrize("kind", ["screws", "pins", "three", "two heights", "thin and long"])
def test_what_is_said_of_a_real_part_is_never_less_than_it_can_move(tmp_path, kind):
    """The same, from the solids on: gaps, holes beside their pins and heads as they are drawn, not as the engine read them."""
    rng = np.random.default_rng(len(kind))
    spots = {"three": [(0, 0), (20, 3), (9, 15)], "thin and long": [(0, 0), (7, 0)]}.get(kind, [(0, 0), (18, 5)])
    heights = [0, 40 if kind == "two heights" else 0, 0]
    thick, screws, holes, pins = 1.0 if kind == "thin and long" else 4.0, {}, [], []
    base = box(-15, 35, -15, 30, -14, -10)
    arm = box(-6, 26, -6, 21, 0, thick) if kind != "two heights" else box(-6, 6, -6, 6, 0, thick) + box(-6, 6, 5, 13, 0, thick) + box(-6, 26, 10, 13, 0, 40 + thick) + box(12, 26, -2, 13, 40, 40 + thick)
    if kind == "thin and long":
        arm += box(26, 90, -6, 0, 0, thick)
    for j, ((x, y), h) in enumerate(zip(spots, heights)):
        gap, lift, (dx, dy) = rng.uniform(0.03, 0.15), rng.uniform(0, 0.08), rng.uniform(-0.03, 0.03, 2)
        base += cyl(4.5, -10.5, h, x, y)
        base -= cyl(1.4 if kind == "pins" else 1.25, h - 9, h + 1, x, y)
        arm -= cyl(1.5 + gap, h - 1, h + thick + 1, x + dx, y + dy)
        top = h + thick + lift
        screws[f"s{j}"] = (cyl(1.5, h - 8, top, x, y) + cyl(3, top, top + 2, x, y), [x, y], [f"c{j}", f"b{j}"])
        holes += [at(f"c{j}", "arm", [x, y], h + thick, h, 3 + 2 * gap, "slip"), at(f"b{j}", "base", [x, y], h, h - 9, 2.8 if kind == "pins" else 2.5, "tight" if kind == "pins" else "self_tap")]
        pins.append({"at": np.array([x, y, h], dtype=float), "way": np.array([0, 0, 1.0]), "deep": thick, "play": gap, "along": lift, "radius": 3.0, "below": (4.5, 0.0), "off": np.array([dx, dy, 0]), "shift": 0.0, "turn": 0.0})

    def wide(d):
        d["fit_rules"] = {"tight_max_interference": 0.3}
    bolted(tmp_path / "p", {"base": base, "arm": arm}, screws, holes, change=wide)
    pkg = load(tmp_path / "p")
    hold = Holding(pkg, run_checks(pkg))
    far, _ = farthest(pins, [np.array(x) for x in itertools.product(*zip(*hold.body("arm").box))])
    assert far <= hold.firm()["arm"] < 30 * far
