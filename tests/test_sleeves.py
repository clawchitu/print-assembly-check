"""A hole around a nut or a sleeve: when the pin cannot touch it, nobody has to list it."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac.context import StepContext
from pac.core import PASS, UNCHECKED
from pac.package import load


def sleeve(z0, z1, bore=2.2, wide=3.0, x=0.0):
    return cyl(wide / 2, z0, z1, x) - cyl(bore / 2, z0 - 1, z1 + 1)


def seen(root, pipe, *, block=None, wide=3.0, pin=None, change=None, holes=(), length=None, **more):
    """A block with a hole all through it, z 0 to 10, a sleeve in it, a lid on top, and a pin of 2 down to z -1 through lid and sleeve."""
    lo, hi = pipe.bounding_box().min.Z, pipe.bounding_box().max.Z
    root = build(root, {"block": block or plate(0, 10, wide), "pipe": pipe, "lid": plate(10, 12, 2.4)},
                 [hole("l", "lid", 12, 10, 2.4), hole("p", "pipe", hi, lo), *holes], pin=pin, length=length, **more)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["schema"] = "pac.assembly/2"
    if change:
        change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return check(root)


def left(r):
    return r["holes"].status == UNCHECKED and "说明里没写的孔：block" in r["holes"].summary


def test_a_sleeve_all_the_way_keeps_the_pin_off(tmp_path):
    r = seen(tmp_path / "p", sleeve(0, 10))
    assert r["holes"].status == PASS and "block Ø3.00 不用写：pipe 整圈包住 10.00 mm，碰不到" in r["holes"].summary
    assert r["holes"].details["hidden"][0]["by"] == "pipe" and "没写的孔" not in r["press"].summary + r["entry"].summary


def test_what_sticks_out_is_let_go_when_the_hole_is_loose_there(tmp_path):
    r = seen(tmp_path / "p", sleeve(4, 10))
    assert r["holes"].status == PASS and "露出 4.00 mm，孔比销大 0.60" in r["holes"].summary, r["holes"].summary
    assert r["holes"].details["hidden"][0]["covered_mm"] == 6


@pytest.mark.parametrize("ends", [(4, 10), (0, 6), (2, 8)])
def test_what_sticks_out_into_a_close_hole_is_still_not_listed(tmp_path, ends):
    """The hole is drawn .8 wider than the pin; printed, that may be no more than loose. All covered, it does not matter."""
    assert left(seen(tmp_path / "p", sleeve(*ends, wide=2.8), wide=2.8))
    assert not left(seen(tmp_path / "q", sleeve(0, 10, wide=2.8), wide=2.8))


def test_the_pin_may_be_longer_and_the_sleeve_shorter_than_drawn(tmp_path):
    pin = cyl(1, 4.1, 13)
    said = {"value": 8.9, "source": "drawing"}
    assert not left(seen(tmp_path / "a", sleeve(4, 10, wide=2.8), wide=2.8, pin=pin, length=said))
    assert left(seen(tmp_path / "b", sleeve(4, 10, wide=2.8), wide=2.8, pin=pin, length=said | {"range": [8.5, 9.3]}))

    def size(**dim):
        def change(d):
            d["parts"]["pipe"]["spec"] = "pipe"
            d["standard_parts"]["pipe"] = {"length": {"value": 6.0, "source": "drawing"} | dim}
        return change
    assert left(seen(tmp_path / "c", sleeve(4, 10, wide=2.8), wide=2.8, pin=pin, length=said, change=size(range=[5.5, 6.0])))
    assert left(seen(tmp_path / "d", sleeve(4, 10), pin=pin, length=said, change=size(source="estimated")))


SLIT = sleeve(0, 10) - box(0, 3, -.05, .05, -1, 11)
WINDOW = sleeve(0, 10) - box(0, 3, -.5, .5, 4, 5)


@pytest.mark.parametrize("pipe", [SLIT, WINDOW, sleeve(0, 10, bore=2.2, wide=2.5), sleeve(0, 10, x=.2)], ids=["slit", "window", "a mere sheet", "beside the axis"])
def test_no_whole_wall_round_the_pin_keeps_nothing_off(tmp_path, pipe):
    r = seen(tmp_path / "p", pipe)
    assert r["holes"].status != PASS and "hidden" not in r["holes"].details


def loose(d):
    d["steps"][0]["installed"].remove("pipe")
    d["steps"].insert(1, {"id": "2", "action": "place", "part": "pipe", "path": {"dir": [0, 0, -1], "approach_mm": 20}})


def test_a_sleeve_that_nothing_holds_there_keeps_nothing_off(tmp_path):
    assert left(seen(tmp_path / "a", sleeve(0, 10), change=loose))

    def glued(d):
        loose(d)
        d["steps"][1]["secured_by"] = {"kind": "glue"}
    assert left(seen(tmp_path / "b", sleeve(0, 10), change=glued))          # somebody says so, nobody has worked it out


@pytest.mark.parametrize("model", ["schematic", "envelope"])
def test_a_sketch_of_a_sleeve_keeps_nothing_off(tmp_path, model):
    r = seen(tmp_path / "p", sleeve(0, 10), change=lambda d: d["parts"]["pipe"].update(kind="bought", model=model))
    assert r["holes"].status != PASS and "hidden" not in r["holes"].details


def test_a_step_below_the_sleeve_is_not_let_go_with_it(tmp_path):
    """The hole goes on narrower: that one is a hole of its own, and the pin is in it."""
    block = box(-10, 10, -10, 10, 0, 10) - cyl(1.5, 3, 11) - cyl(1.1, -1, 4)
    r = seen(tmp_path / "p", sleeve(4, 10), block=block)
    assert left(r) and "Ø2.20" in r["holes"].summary and "Ø3.00" not in r["holes"].summary


def test_what_the_tip_runs_into_is_asked_all_the_same(tmp_path):
    """The hole is loose under the sleeve, and has a bottom right under the tip."""
    screw = cyl(1, 1.2, 12) + cyl(2, 12, 14)
    block = box(-10, 10, -10, 10, -5, 10) - cyl(1.5, 1, 11)
    r = seen(tmp_path / "p", sleeve(4, 10, bore=1.7), block=block, pin=screw,
             change=lambda d: d["holes"][1].update(fit="thread", diameter={"value": 2.0, "source": "drawing"}))
    assert not left(r) and r["overrun"].status != PASS, r["overrun"].summary


def test_the_hole_still_counts_for_the_way_the_rod_takes(tmp_path):
    seen(tmp_path / "p", sleeve(0, 10))
    pkg = load(tmp_path / "p")
    ctx = StepContext(pkg, pkg.steps[-1])
    assert ctx.undeclared == [] and [u["part"] for u, _ in ctx.unlisted] == ["block"]


def test_two_holes_and_only_one_with_a_sleeve(tmp_path):
    r = seen(tmp_path / "p", sleeve(0, 10), change=lambda d: d["holes"].pop(0) and d["steps"][-1].update(through=["p"]))
    assert r["holes"].status == UNCHECKED and "lid Ø2.40" in r["holes"].summary and "block" not in r["holes"].summary


def test_a_soft_sleeve_can_be_squeezed_and_keeps_nothing_off(tmp_path):
    assert left(seen(tmp_path / "p", sleeve(0, 10), change=lambda d: d["parts"]["pipe"].update(soft=True)))


# from the review

def look(root, pipe, pin, block, bore, fit="slip", size=2.0, length=None):
    b = pipe.bounding_box()
    build(root, {"block": block, "pipe": pipe}, [hole("p", "pipe", b.max.Z, b.min.Z, bore, fit)], pin=pin, length=length,
          diameter={"value": size, "source": "drawing"})
    f = root / "assembly.json"
    d = json.loads(f.read_text())
    d["schema"] = "pac.assembly/2"
    f.write_text(json.dumps(d))
    return check(root)


CONE = bd.Pos(0, 0, 9.05) * bd.Cone(1.0, 1.45, 1.1)
HEX = bd.Pos(0, 0, 8.5) * bd.extrude(bd.RegularPolygon(1.25, 6, major_radius=False), 1.1)


@pytest.mark.parametrize("head", [cyl(1.45, 8.5, 9.6), CONE, HEX], ids=["round", "countersunk", "hex"])
def test_a_head_in_the_open_part(tmp_path, head):
    r = look(tmp_path / "p", sleeve(0, 8), cyl(1, -1, 8.5) + head, plate(0, 10, 3.0), 2.2)
    assert r["holes"].status != "pass" and r["press"].status != "pass", r["holes"].summary


def test_a_shoulder_that_may_sit_lower(tmp_path):
    pin = cyl(1, -1, 10.05) + cyl(1.45, 10.05, 13) + cyl(2.5, 13, 15)
    r = look(tmp_path / "p", sleeve(0, 8), pin, plate(0, 10, 3.0), 2.2, length={"value": 16, "source": "drawing", "range": [15, 17]})
    assert r["holes"].status != "pass"


def test_a_window_down_to_the_thread(tmp_path):
    pipe = sleeve(0, 10, bore=2.4, wide=3.1) - (box(0, 3, -1, 1, 3, 7) - cyl(1.42, 2, 8))
    r = look(tmp_path / "p", pipe, cyl(1.5, -1, 12) + cyl(2.75, 12, 14), plate(0, 10, 3.1), 3.0, "thread", 3.0)
    assert r["holes"].status != "pass" and r["press"].status != "pass", r["holes"].summary


def test_loose_by_the_package_is_not_enough_beside_the_axis(tmp_path):
    def tight(d):
        d["fit_rules"] = {"tight_max_clearance": 0.0, "slip_max_clearance": 0.01}
        d["holes"][1]["diameter"]["value"] = 2.02
    assert left(seen(tmp_path / "p", sleeve(4, 10, bore=2.02, wide=2.5), block=plate(0, 10, 2.5, x=.04), change=tight))


def test_a_sentence_does_not_say_that_it_is_held(tmp_path):
    def said(d):
        loose(d)
        d["steps"][1]["secured_by"] = "松松放着，会滑"
    assert left(seen(tmp_path / "p", sleeve(0, 10), change=said))


def test_a_soft_block_is_as_wide_as_it_likes(tmp_path):
    assert left(seen(tmp_path / "p", sleeve(4, 10), change=lambda d: d["parts"]["block"].update(soft=True)))


def test_a_head_that_fits_into_the_hole_is_not_stopped_by_it(tmp_path):
    """Drawn just above the mouth: nothing there keeps it from going in."""
    pin = cyl(1, -1, 10.05) + cyl(1.45, 10.05, 13)
    r = look(tmp_path / "p", sleeve(0, 8), pin, plate(0, 10, 3.0), 2.2, length={"value": 14, "source": "drawing", "range": [13, 15]})
    assert r["holes"].status != "pass", r["holes"].summary
