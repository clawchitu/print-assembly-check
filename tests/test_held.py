"""Whether every part stays in: only a proof passes, only a way out fails."""
import hashlib
import json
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
from pac.held import Holding, turned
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


def bolted(root, parts, screws, holes, *, path=None, force=None):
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


@pytest.mark.parametrize("seed", range(6))
def test_no_motion_that_two_screws_allow_turns_further_than_is_said(seed):
    """Every small motion of a rigid part (3 shifts, 3 turns) that keeps both of its holes on their screws and both heads'
    rings between what is above and below: the largest turn there is, found by linear programming, for holes and gaps at random."""
    rng = np.random.default_rng(seed)
    around = np.linspace(0, 2 * np.pi, 16, endpoint=False)
    for _ in range(25):
        apart, high, thick = rng.uniform(2, 60), rng.choice([0, rng.uniform(0, 100)]), rng.uniform(1, 8)
        plays, along, radii = rng.uniform(0, 0.05, 2), rng.uniform(0, 0.03), rng.uniform(1, 5, 2)
        rows, most = [], []
        for x, low, play, radius in ((0.0, 0.0, plays[0], radii[0]), (apart, high, plays[1], radii[1])):
            for a in around:
                for z in (low, low + thick):                      # the hole stays around the pin, at both of its ends
                    rows.append(moved((x, 0, z), (np.cos(a), np.sin(a), 0)))
                    most.append(play * np.cos(np.pi / len(around)))
                for up in (1, -1):                      # and its rim under the head
                    rows.append(moved((x + radius * np.cos(a), radius * np.sin(a), low), (0, 0, up)))
                    most.append(along)
        said = turned(sum(plays), apart, high + thick, along / min(radii))
        for v in rng.normal(size=(6, 3)):
            v /= np.linalg.norm(v)
            got = linprog([0, 0, 0, *-v], A_ub=rows, b_ub=most, bounds=[(None, None)] * 6)
            assert got.status == 0 and -got.fun <= said + 1e-9


def moved(point, way):
    """How far a point goes that way, for a unit of each of the 3 shifts and the 3 turns."""
    return [*way, *np.cross(point, way)]
