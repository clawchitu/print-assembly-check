"""A ring between two discs on one bar: what is shown to stay on, and everything near to it that is not."""
import math

import build123d as bd
import numpy as np
import pytest
from synth import box, cyl
from test_held import at, bolt, bolted, put

from pac import dumbbell, geom
from pac.core import FAIL, PASS, UNCHECKED
from pac.package import PackageError, load
from pac.requirements import requirements

UP = bd.Plane.XY
BASE = box(-15, 15, -15, 15, 0, 10) - cyl(1.25, -1, 11)
SCREW = {"s": (bolt(0, 0, 13), [0, 0], ["c", "b"])}
IN_BASE = at("b", "base", [0, 0], 10, 0, 2.5, "self_tap")


def cover(tmp_path, shape, *, d=3.4, base=BASE, screws=SCREW, bite=IN_BASE, change=None, fit="loose"):
    return bolted(tmp_path / "p", {"base": base, "cover": shape}, screws, [at("c", "cover", [0, 0], 13, 10, d, fit), bite], change=change)["cover"]


def slab(hole=1.7, z0=10, z1=13):
    return box(-8, 8, -8, 8, z0, z1) - cyl(hole, z0 - 1, z1 + 1)


def test_a_cover_under_one_screw_does_not_come_off(tmp_path):
    it = cover(tmp_path, slab())
    assert it.status == PASS and "cover 掉不出来" in it.summary and "固定" not in it.summary
    assert "只有一颗，能绕它转" in it.summary and "按硬的件算" in it.summary and "晃多少没查" in it.summary
    proof = it.details["links"][-1]["proof"]
    assert proof["pin"] == "s" and proof["ring"]["part"] == "cover" and 10 < proof["ring"]["at"][2] < 13
    low, high = proof["discs"]
    assert low["part"] == "base" and high["part"] == "s" and low["at"][2] <= 10 and high["at"][2] >= 13
    assert min(low["diameter_mm"], high["diameter_mm"]) > proof["ring"]["diameter_mm"] > 3.4


HALF = box(-20, 20, 0, 20, 0, 20)
NOT_SHOWN = {
    "open to the side": slab() - box(0, 9, -1.6, 1.6, 9, 14),
    "a cut as fine as a hair": slab() - box(0, 9, -.01, .01, 9, 14),
    "a long slot": box(-14, 14, -8, 8, 10, 13) - box(-10, 10, -1.7, 1.7, 9, 14) - cyl(1.7, 9, 14),
    "in two halves": bd.Compound([(slab() & HALF).solids()[0], (slab() - HALF).solids()[0]]),
    "too thin": slab(z0=12.4),
    "too narrow": cyl(2.3, 10, 13) - cyl(1.7, 9, 14),
}


@pytest.mark.parametrize("shape", NOT_SHOWN.values(), ids=NOT_SHOWN)
def test_what_is_no_whole_firm_ring_does_not_pass(tmp_path, shape):
    assert cover(tmp_path, shape).status != PASS


@pytest.mark.parametrize("wide, kept", [(2.75, True), (2.1, False), (1.7, False)])
def test_a_countersunk_head_has_to_be_wider_than_the_hole(tmp_path, wide, kept):
    """As wide as the hole, or only a hair wider, it does not stop it."""
    screw = cyl(1.5, 3, 13) + bd.Pos(0, 0, 14) * bd.Cone(1.5, wide, 2) + cyl(wide, 15, 16)
    assert (cover(tmp_path, slab(), screws={"s": (screw, [0, 0], ["c", "b"])}).status == PASS) is kept


@pytest.mark.parametrize("size, kept", [({"value": 3.4, "source": "estimated", "range": [3.3, 3.6]}, True), ({"value": 3.4, "source": "estimated", "range": [3.2, 5.0]}, False)])
def test_the_hole_counts_as_wide_as_it_may_be(tmp_path, size, kept):
    def change(d):
        d["holes"][0]["diameter"] = size
    it = cover(tmp_path, slab(), change=change)
    assert (it.status == PASS and "c 的孔径是估的" in it.summary) is kept


def test_a_head_that_may_be_smaller_than_it_is_drawn(tmp_path):
    def change(d):
        d["standard_parts"]["s"]["head_diameter"] = {"value": 5.5, "source": "estimated", "range": [3.6, 5.6]}
    assert cover(tmp_path, slab(), change=change).status != PASS


@pytest.mark.parametrize("hole", [1.7, 1.45])
def test_a_screw_that_is_only_put_through_keeps_nothing(tmp_path, hole):
    """It has a head and bites nothing, or it is not said to."""
    it = cover(tmp_path, slab(), base=box(-15, 15, -15, 15, 0, 10) - cyl(hole, -1, 11), bite=at("b", "base", [0, 0], 10, 0, 2 * hole, "loose"))
    assert it.status != PASS


def test_two_that_only_keep_each_other(tmp_path):
    """Two plates screwed to each other, above the base and tied to nothing."""
    base, low = box(-15, 15, -15, 15, 0, 10), box(-8, 8, -8, 8, 10, 20) - cyl(1.25, 9, 21, -4) - cyl(1.7, 9, 21, 4)
    top = box(-8, 8, -8, 8, 20, 30) - cyl(1.7, 19, 31, -4) - cyl(1.25, 19, 31, 4)
    screws = {"a": (cyl(1.5, 13, 30, -4) + cyl(2.75, 30, 33, -4), [-4, 0], ["ta", "la"]), "b": (cyl(1.5, 13, 30, 4) + cyl(2.75, 30, 33, 4), [4, 0], ["tb", "lb"])}
    holes = [at("ta", "top", [-4, 0], 30, 20, 3.4, "loose"), at("la", "low", [-4, 0], 20, 10, 2.5, "self_tap"),
             at("tb", "top", [4, 0], 30, 20, 2.5, "self_tap"), at("lb", "low", [4, 0], 20, 10, 3.4, "loose")]
    r = bolted(tmp_path / "p", {"base": base, "low": low, "top": top}, screws, holes)
    assert r["low"].status != PASS and r["top"].status != PASS


def test_shut_in_together_says_nothing_of_how_far_each_one_moves(tmp_path):
    """A disc on a screw with a nut, all of it in a closed box: what is known of the ball in one of them is not said of the other."""
    base = box(-15, 15, -15, 15, 0, 30) - box(-7, 7, -7, 7, 5, 25)
    parts = {"base": base, "nut": cyl(3, 6, 10) - cyl(1.25, 5, 11), "cover": cyl(5, 10, 13) - cyl(1.7, 9, 14)}
    r = bolted(tmp_path / "p", parts, {"s": (bolt(0, 0, 13, deep=6.5), [0, 0], ["c", "b"])}, [at("c", "cover", [0, 0], 13, 10, 3.4, "loose"), at("b", "nut", [0, 0], 10, 6, 2.5, "self_tap")])
    it = r["cover"]
    assert it.status == PASS and "这一摊被围死" in it.summary and "晃多少没查" in it.summary and "play_mm" not in it.details["shut_in"]


def test_a_kernel_that_fails_shows_nothing(tmp_path, monkeypatch):
    def broken(*_):
        raise ValueError("no")
    monkeypatch.setattr(dumbbell, "prove", broken)
    assert cover(tmp_path, slab()).status == UNCHECKED


# --- found in review: what is held by one screw turns on it, and so on ------------------------------
def shared(a, b):
    return sum(abs(s.volume) for s in geom.common_pieces(a, b))


# 1a. a keeper over the end of a pin without a head, on one screw; all of it leans 45 degrees
LEAN = bd.Rot(0, 45, 0)
K_BASE = box(-10, 30, -10, 10, 0, 10) + box(14, 30, -10, 10, 10, 13.5) - cyl(1.45, -1, 11) - cyl(1.25, -1, 20, 22)
K_LINK = box(-5, 5, -5, 5, 10.2, 13.2) - cyl(1.6, 9, 14)
KEEPER = box(-5, 28, -5, 5, 13.5, 16.5) - cyl(1.25, 12, 18, 22)
K_PIN, K_SCREW = cyl(1.5, 0, 13.5), bolt(22, 0, 16.5, deep=14)


def leaning(d):
    def f(p):
        return [round(x, 9) for x in tuple((LEAN * bd.Pos(*p)).position)]
    for h in d["holes"]:
        h["from"], h["to"] = f(h["from"]), f(h["to"])
    for s in d["steps"]:
        if "axis" in s:
            s["axis"] = {k: f(v) for k, v in s["axis"].items()}
        if "path" in s:
            s["path"]["dir"] = f(s["path"]["dir"])
    d["standard_parts"]["p"]["length"]["value"], d["standard_parts"]["q"]["length"]["value"] = 13.5, 17
    state, link, keeper, p, q = d["steps"]
    d["steps"] = [state, link, p, keeper, q]            # the order in which it can be done


def test_a_keeper_on_one_screw_swings_away(tmp_path):
    for a in range(0, 91, 3):           # it does come off: the keeper turns on its screw, the link is lifted
        turned = bd.Pos(22, 0, 0) * bd.Rot(0, 0, a) * bd.Pos(-22, 0, 0) * KEEPER
        assert shared(turned, K_BASE) + shared(turned, K_PIN) + shared(turned, K_LINK) == 0
    for k in range(40):
        up = bd.Pos(0, 0, k / 2) * K_LINK
        assert shared(up, turned) + shared(up, K_BASE) + shared(up, K_PIN) == 0
    it = bolted(tmp_path / "p", {"base": LEAN * K_BASE, "link": LEAN * K_LINK, "keeper": LEAN * KEEPER},
                {"p": (LEAN * K_PIN, [0, 0], ["l", "b"]), "q": (LEAN * K_SCREW, [22, 0], ["hk", "bk"])},
                [at("l", "link", [0, 0], 13.2, 10.2, 3.2, "slip"), at("b", "base", [0, 0], 10, 0, 2.9, "tight"),
                 at("hk", "keeper", [22, 0], 16.5, 13.5, 2.5, "self_tap"), at("bk", "base", [22, 0], 13.5, 0, 2.5, "self_tap")], change=leaning)["link"]
    assert it.status != PASS, it.summary


# 1b. upright: two half plates round the pin, each on one pin of its own
def test_two_halves_that_each_turn_away(tmp_path):
    base = box(-12, 12, -30, 30, 0, 10) + box(-12, 12, 15, 30, 10, 13.5) + box(-12, 12, -30, -15, 10, 13.5) - cyl(1.45, -1, 11) - cyl(1.45, -1, 20, 0, 22) - cyl(1.45, -1, 20, 0, -22)
    link, pin = box(-5, 5, -5, 5, 10.2, 13.2) - cyl(1.6, 9, 14), cyl(1.5, 0, 16.5)
    left = box(-8, 0, -6, 28, 13.5, 16.5) + box(-8, 5, 16, 28, 13.5, 16.5) - cyl(1.5, 12, 18) - cyl(1.45, 12, 18, 0, 22)
    right = bd.Rot(0, 0, 180) * left
    for a in range(0, 121, 3):
        one = bd.Pos(0, 22, 0) * bd.Rot(0, 0, -a) * bd.Pos(0, -22, 0) * left
        two = bd.Rot(0, 0, 180) * one
        assert shared(one, two) + sum(shared(x, y) for x in (one, two) for y in (pin, base, link)) < 1e-3
    for k in range(40):
        up = bd.Pos(0, 0, k / 2) * link
        assert sum(shared(up, x) for x in (one, two, pin, base)) < 1e-3
    it = bolted(tmp_path / "p", {"base": base, "link": link, "left": left, "right": right},
                {"p": (pin, [0, 0], ["l", "b"]), "pl": (cyl(1.5, 0, 16.5, 0, 22), [0, 22], ["hl", "bl"]), "pr": (cyl(1.5, 0, 16.5, 0, -22), [0, -22], ["hr", "br"])},
                [at("l", "link", [0, 0], 13.2, 10.2, 3.2, "slip"), at("b", "base", [0, 0], 10, 0, 2.9, "tight"),
                 at("hl", "left", [0, 22], 16.5, 13.5, 2.9, "tight"), at("bl", "base", [0, 22], 13.5, 0, 2.9, "tight"),
                 at("hr", "right", [0, -22], 16.5, 13.5, 2.9, "tight"), at("br", "base", [0, -22], 13.5, 0, 2.9, "tight")])["link"]
    assert it.status != PASS, it.summary


# 2. the disc is in a solid of its own, 3.5 mm away from the one the pin bites
@pytest.mark.parametrize("where", ["base", "pin"])
def test_a_disc_that_is_not_tied_to_what_the_pin_bites(tmp_path, where):
    block, cap, pin = box(-15, 15, -15, 15, 0, 10) - cyl(1.45, -1, 11), cyl(5, 13.5, 15.5) - cyl(1.5, 13, 16), cyl(1.5, 0, 15.5)
    link = box(-4, 4, -4, 4, 10.2, 13.2) - cyl(1.6, 9, 14)
    assert all(shared(bd.Pos(0, 0, k / 2) * x, pin) == 0 for k in range(40) for x in (cap, link))       # both slide off
    two = bd.Compound([(block if where == "base" else pin).solids()[0], cap.solids()[0]])
    it = bolted(tmp_path / "p", {"base": two if where == "base" else block, "link": link}, {"pin": (two if where == "pin" else pin, [0, 0], ["l", "b"])},
                [at("l", "link", [0, 0], 13.2, 10.2, 3.2, "slip"), at("b", "base", [0, 0], 10, 0, 2.9, "tight")])["link"]
    assert it.status != PASS, it.summary


# 3. sizes at their worst
def big(tmp_path, *, hole=9.1, head=None):
    def change(d):
        d["parts"]["s"]["kind"] = "bought"
        if head:
            d["standard_parts"]["s"]["head_diameter"] = head
    return bolted(tmp_path / "p", {"base": box(-15, 15, -15, 15, 0, 10) - cyl(1.25, -1, 11), "cover": box(-9, 9, -9, 9, 10, 13) - cyl(hole / 2, 9, 14)},
                  {"s": (bolt(0, 0, 13, head=5.0), [0, 0], ["c", "b"])}, [at("c", "cover", [0, 0], 13, 10, hole, "loose"), at("b", "base", [0, 0], 10, 0, 2.5, "self_tap")], change=change)["cover"]


def test_a_head_that_is_smaller_than_the_hole_by_its_range(tmp_path):
    """Drawn as its nominal 10, really 9.0 (the format allows that): it goes through a hole of 9.05."""
    it = big(tmp_path, hole=9.05, head={"value": 10, "source": "estimated", "range": [9.0, 9.0]})
    assert it.status != PASS, it.summary


# 4. a clamp round a tube, drawn with 0.1 mm of air, 2 mm between its halves: it was unchecked, and is no fail
def test_a_clamp_that_is_drawn_open_is_not_said_to_come_off(tmp_path):
    tube, room = bd.Rot(0, 90, 0) * cyl(8, -40, 40), bd.Rot(0, 90, 0) * cyl(8.1, -50, 50)
    low = box(-8, 8, -20, 20, -12, -1) - room - cyl(1.25, -13, 0, 0, -14) - cyl(1.25, -13, 0, 0, 14)
    top = box(-8, 8, -20, 20, 1, 12) - room - cyl(1.7, 0, 13, 0, -14) - cyl(1.7, 0, 13, 0, 14)
    screws, holes = {}, []
    for i, y in enumerate((-14, 14)):
        screws[f"s{i}"] = (bolt(0, y, 12, deep=22), [0, y], [f"t{i}", f"l{i}"])
        holes += [at(f"t{i}", "top", [0, y], 12, 1, 3.4, "loose"), at(f"l{i}", "low", [0, y], -1, -12, 2.5, "self_tap")]
    r = bolted(tmp_path / "p", {"tube": tube, "low": low, "top": top}, screws, holes)
    assert FAIL not in {r["low"].status, r["top"].status}, r["top"].summary


def two(a, b):
    return bd.Compound([a.solids()[0], b.solids()[0]])


def lifts(shape, *others):
    return all(shared(bd.Pos(0, 0, k / 2) * shape, x) == 0 for k in range(40) for x in others)


# 1. several solids in one file: only the one with the ring, or the one with the bar, is kept
@pytest.mark.parametrize("gap", [0.0, 0.2])
def test_a_plate_round_a_bushing_of_the_same_file(tmp_path, gap):
    """The screw keeps the bushing; the plate round it lifts off over the head."""
    bushing, plate, screw = cyl(3, 10, 13) - cyl(1.7, 9, 14), box(-12, 12, -12, 12, 10, 13) - cyl(3 + gap, 9, 14), bolt(0, 0, 13)
    assert lifts(plate, bushing, BASE, screw)
    it = bolted(tmp_path / "p", {"base": BASE, "cover": two(bushing, plate)}, {"s": (screw, [0, 0], ["c", "b"])}, [at("c", "cover", [0, 0], 13, 10, 3.4, "loose"), IN_BASE])["cover"]
    assert it.status != PASS, it.summary


def test_a_shaft_in_a_sleeve_of_the_same_file(tmp_path):
    """The base bites the sleeve; the shaft with the head slides out of it."""
    shaft, sleeve = cyl(1.5, 0, 13.5) + cyl(3.5, 13.5, 16), cyl(2, 9, 10) - cyl(1.5, 0, 20)
    base, link = box(-15, 15, -15, 15, 0, 10) - cyl(1.5, -1, 11) - cyl(1.95, 9, 11), box(-6, 6, -6, 6, 10.2, 13.2) - cyl(2.1, 9, 14)
    assert lifts(shaft, sleeve, base) and lifts(link, base, sleeve)
    it = bolted(tmp_path / "p", {"base": base, "link": link}, {"pin": (two(shaft, sleeve), [0, 0], ["l", "t", "b"])},
                [at("l", "link", [0, 0], 13.2, 10.2, 4.2, "slip"), at("t", "base", [0, 0], 10, 9, 3.9, "tight"), at("b", "base", [0, 0], 9, 0, 3.0, "tight")],
                change=lambda d: d["parts"]["pin"].update(kind="bought"))["link"]
    assert it.status != PASS, it.summary


# 2. a way out was found, and the words say that every way is blocked
def test_the_words_do_not_deny_the_way_out_that_was_found(tmp_path):
    """A cover, a screw and a nut screwed to each other, above the base and tied to nothing."""
    r = bolted(tmp_path / "p", {"base": box(-15, 15, -15, 15, 0, 10), "nut": cyl(4, 10.5, 14) - cyl(1.25, 9, 15), "cover": box(-8, 8, -8, 8, 14, 17) - cyl(1.7, 13, 18)},
               {"s": (bolt(0, 0, 17, deep=6), [0, 0], ["c", "n"])}, [at("c", "cover", [0, 0], 17, 14, 3.4, "loose"), at("n", "nut", [0, 0], 14, 10.5, 2.5, "self_tap")])
    for it in r.values():
        assert it.status == UNCHECKED and "直着拿得出来" in it.summary and "夹在别的件上没查" in it.summary, it.summary


@pytest.mark.parametrize("low, kept", [(8.0, True), (7.0, True), (4.0, False)])
def test_a_collar_that_may_be_smaller_than_it_is_drawn(tmp_path, low, kept):
    base, pin = box(-15, 15, -15, 15, 0, 10) - cyl(1.45, -1, 11), cyl(1.5, 0, 17)
    parts = {"base": base, "cover": box(-8, 8, -8, 8, 10, 13) - cyl(2.5, 9, 14), "collar": cyl(4, 13.2, 16.5) - cyl(1.45, 12, 17)}

    def change(d):
        d["parts"]["collar"]["spec"] = "collar"
        d["standard_parts"]["collar"] = {"outer_diameter": {"value": 8.0, "source": "estimated", "range": [low, 8.0]}}
    it = bolted(tmp_path / "p", parts, {"s": (pin, [0, 0], ["k", "c", "b"])}, [at("k", "collar", [0, 0], 16.5, 13.2, 2.9, "tight"), at("c", "cover", [0, 0], 13, 10, 5.0, "loose"),
                                                                                  at("b", "base", [0, 0], 10, 0, 2.9, "tight")], change=change)["cover"]
    assert (it.status == PASS) is kept, it.summary


# --- the three looks alone -------------------------------------------------------------------------
def test_a_ring_is_whole_and_in_one_solid():
    whole = cyl(5, 0, 2) - cyl(2, -1, 3)
    assert dumbbell.ring(geom.body(whole), 2.02, .5, UP)
    assert not dumbbell.ring(geom.body(whole), 1.9, .5, UP) and not dumbbell.ring(geom.body(whole), 4.3, .5, UP) and not dumbbell.ring(geom.body(whole), 2.02, 1.5, UP)
    assert not dumbbell.ring(geom.body(whole - box(0, 6, -.001, .001, -1, 3)), 2.02, .5, UP)


def test_a_disc_is_of_one_part_and_the_pin_and_has_no_slit():
    def there(pin, sleeve, core=1.5):
        return dumbbell.disc(dumbbell.End("x", geom.body(pin), geom.body(sleeve), core, 3), 1, UP)
    pin, sleeve = cyl(1.5, 0, 5), cyl(5, 0, 5) - cyl(1.5, -1, 6)
    assert there(pin, sleeve) and there(cyl(4, 0, 5), cyl(4, 0, 5), 0)
    assert not there(cyl(1, 0, 5), sleeve) and not there(pin, cyl(5, 0, 5) - cyl(1.501, -1, 6))
    assert not there(pin, sleeve - box(2, 6, -.001, .001, -1, 6))
    assert not there(cyl(2.5, 0, 5), cyl(5, 0, 5) - cyl(2.5, -1, 6))         # what is wide of the pin there may be less wide


@pytest.mark.parametrize("gap", [0.01, 1.0])
def test_a_bar_that_is_broken_is_none(gap):
    whole, broken = geom.body(cyl(1.5, 0, 10)), cyl(1.5, 0, 10) - box(-2, 2, -2, 2, 5, 5 + gap)
    assert dumbbell.bar(whole, 0, 9, UP) and not any(dumbbell.bar(geom.Body([s], s[1]), 0, 9, UP) for s in geom.body(broken).solids)


def test_only_the_solid_that_the_hole_is_in_is_bitten():
    block, cap = cyl(5, 0, 5) - cyl(1.45, -1, 6), cyl(5, 8, 9) - cyl(1.5, 7, 10)
    part = geom.body(bd.Compound([block.solids()[0], cap.solids()[0]]))
    assert dumbbell.bitten(part, 0, 5, 1.45, UP).box[1][2] == pytest.approx(5) and dumbbell.bitten(part, 0, 9, 1.45, UP) is None


# --- against a search that knows nothing of the proof ----------------------------------------------
class Bobbin:
    """A bar with two discs, some of it cut away, and a ring round it with or without an opening. Distances only by formula, so that a search is quick."""
    HALF, WIRE = 0.45, 0.05         # half as high as the ring is; of the ring the search only takes a wire along its inside, which gets out sooner

    def __init__(self, rng):
        self.bar, self.high = rng.uniform(.8, 1.6), rng.uniform(4, 8)
        self.r = self.bar + rng.uniform(.3, 1.5)           # of the ring, on the inside
        self.discs = [self.r + rng.choice([rng.uniform(-.6, .3), rng.uniform(.65, 2)]) for _ in range(2)]
        self.cut = [rng.choice([None, rng.uniform(-1, 1)]) if rng.random() < .5 else None for _ in range(2)]           # how much of a disc is left beyond the axis
        self.broken = rng.uniform(1.5, 3) if rng.random() < .2 else 0.0
        self.open = rng.uniform(.2, 1.2) if rng.random() < .25 else 0.0        # half the angle

    def solids(self):
        h = self.high / 2
        ends = [cyl(b, *z) - (box(self.bar + c, 9, -9, 9, z[0] - 1, z[1] + 1) if c is not None else box(20, 21, 20, 21, 20, 21))
                for b, c, z in zip(self.discs, self.cut, ((-h - 1, -h), (h, h + 1)), strict=True)]
        pin = ends[0] + ends[1] + cyl(self.bar, -h - 1, h + 1)
        if self.broken:
            pin -= box(-9, 9, -9, 9, -self.broken / 2, self.broken / 2)
        ring = cyl(self.r + 2 * self.HALF, -self.HALF, self.HALF) - cyl(self.r, -1, 1)
        if self.open:
            t = math.tan(min(self.open, 1.2))
            ring -= bd.extrude(bd.Plane.XY.offset(-1) * bd.make_face(bd.Polyline((0, 0), (9, 9 * t), (9, -9 * t), close=True).edges()), 2)
        return pin, ring

    def away(self, p):
        """mm from what stands still, for points (n, 3); a little less near an edge that is cut, never more."""
        h, rho = self.high / 2, np.hypot(p[:, 0], p[:, 1])

        def rod(r, z0, z1):
            a, b = rho - r, np.maximum(z0 - p[:, 2], p[:, 2] - z1)
            return np.where((a > 0) & (b > 0), np.hypot(np.maximum(a, 0), np.maximum(b, 0)), np.maximum(a, b))
        out = [np.maximum(rod(b, *z), -9 if c is None else p[:, 0] - self.bar - c) for b, c, z in zip(self.discs, self.cut, ((-h - 1, -h), (h, h + 1)), strict=True)]
        out += [rod(self.bar, -h - 1, -self.broken / 2), rod(self.bar, self.broken / 2, h + 1)] if self.broken else [rod(self.bar, -h - 1, h + 1)]
        return np.min(out, axis=0)

    def comes_off(self, rng, tries):
        """Whether a tree of small free moves gets the ring 12 mm away. That it does not shows nothing."""
        a = np.linspace(self.open + .12, math.tau - self.open - .12, 48) if self.open else np.linspace(0, math.tau, 48, endpoint=False)
        wire = (self.r + self.WIRE + .01) * np.stack([np.cos(a), np.sin(a), 0 * a], 1)

        def free(q):
            v = q[3:]
            t = np.linalg.norm(v)
            k = v / t if t > 1e-9 else np.array([1.0, 0, 0])
            p = wire * math.cos(t) + np.cross(k, wire) * math.sin(t) + np.outer(wire @ k, k) * (1 - math.cos(t)) + q[:3]
            return self.away(p).min() > self.WIRE
        nodes = np.zeros((tries + 1, 6))
        n, scale = 1, np.array([1, 1, 1, 3, 3, 3.0])
        for _ in range(tries):
            goal = np.concatenate([rng.uniform(-14, 14, 3), rng.uniform(-2, 2, 3)])
            q = nodes[np.argmin((((nodes[:n] - goal) * scale) ** 2).sum(1))]
            for _ in range(8):
                step = (goal - q) + rng.normal(0, 4, 6) / scale
                new = q + step * (.15 / np.linalg.norm(step * scale))
                if not free(new) or not free((q + new) / 2):
                    break
                nodes[n], q, n = new, new, n + 1
                if np.linalg.norm(q[:3]) > 12:
                    return True
                if n > tries:
                    return False
        return False


def shown(bobbin):
    ring = geom.body(bobbin.solids()[1])
    return dumbbell.prove(ring, [(-bobbin.HALF, bobbin.HALF, 2 * bobbin.r)], ("pin", bobbin.solids()[0]), {}, set(), math.inf, UP) is not None


def test_nothing_that_is_shown_to_stay_on_comes_off():
    rng, stay, off = np.random.default_rng(7), 0, 0
    for _ in range(24):
        b = Bobbin(rng)
        if shown(b):
            stay += 1
            assert not b.open and not b.broken and not b.comes_off(rng, 1500), vars(b)
        else:
            off += b.comes_off(rng, 1500)
    assert stay >= 3 and off >= 3           # the search does find a way where there is one


# what bends is no proof

def soft(*names):
    def change(d):
        for n in names:
            d["parts"][n]["soft"] = True
    return change


@pytest.mark.parametrize("which", ["cover", "s", "base"])
def test_nothing_soft_is_part_of_the_proof(tmp_path, which):
    it = cover(tmp_path, slab(), change=soft(which))
    assert it.status == UNCHECKED and f"{which} 写了是软的" in it.summary and "拽一拽" in it.summary


def test_not_soft_is_as_if_it_was_not_said(tmp_path):
    assert cover(tmp_path, slab(), change=lambda d: d["parts"]["cover"].update(soft=False)).status == PASS


@pytest.mark.parametrize("which", ["in", "base"])
def test_soft_is_not_shut_in_and_no_wall(tmp_path, which):
    parts = {"base": box(-15, 15, -15, 15, 0, 30) - box(-7, 7, -7, 7, 5, 25), "in": box(-6, 6, -6, 6, 6, 18)}
    assert put(tmp_path / "a", parts)["in"].status == PASS
    it = put(tmp_path / "b", parts, change=soft(which))["in"]
    assert it.status == UNCHECKED and f"{which} 写了是软的" in it.summary and "出口收小" not in it.summary


def test_soft_is_yes_or_no_and_asked_of_the_package(tmp_path):
    cover(tmp_path, slab(), change=soft("cover"))
    asked = requirements(load(tmp_path / "p"))
    assert asked["parts.cover"]["soft"] is True and "soft" not in asked["parts.base"]
    with pytest.raises(PackageError, match="soft"):
        cover(tmp_path / "x", slab(), change=lambda d: d["parts"]["cover"].update(soft="yes"))


# what only something soft ties to the base

CUP = box(-10, 13, -10, 10, -3, 0) + (box(-5, 5, -5, 5, 0, 10) - cyl(3.1, 4, 11))      # a cup on a plate
POST = cyl(3, 0, 10, 10, 0) - cyl(1.25, -1, 11, 10, 0)                                 # stands beside it
MAGNET, LID = cyl(3, 4, 9.9), cyl(1.5, 1, 10.5, 10, 0) + cyl(15, 10.5, 13.5, 10, 0)    # a screw with a wide head, over the cup


def one(*names, soft=()):
    def change(d):
        d["steps"] = [s for s in d["steps"] if s.get("part") not in names]
        d["steps"][0]["installed"] += names
        for n in soft:
            d["parts"][n]["soft"] = True
    return change


@pytest.mark.parametrize("soft, status", [((), PASS), (("post",), UNCHECKED)])
def test_a_screw_in_something_soft_is_no_wall(tmp_path, soft, status):
    r = bolted(tmp_path / "p", {"base": CUP, "post": POST, "magnet": MAGNET}, {"s": (LID, [10, 0], ["p"])},
               [at("p", "post", [10, 0], 10, 0, 2.5, "self_tap")], change=one("post", soft=soft))
    assert r["magnet"].status == status, r["magnet"].summary


@pytest.mark.parametrize("soft, status", [((), PASS), (("hinge",), UNCHECKED)])
def test_a_lid_on_a_soft_hinge_is_no_wall(tmp_path, soft, status):
    parts = {"base": box(-10, 10, -10, 10, 0, 20) - box(-7, 7, -7, 7, 5, 21), "hinge": box(10, 12, -10, 10, 10, 23),
             "lid": box(-10, 10, -10, 10, 20.2, 23), "in": box(-6, 6, -6, 6, 6, 18)}
    it = put(tmp_path / "p", parts, change=one("hinge", "lid", soft=soft))["in"]
    assert it.status == status, it.summary


@pytest.mark.parametrize("soft, status", [((), PASS), (("q",), UNCHECKED)])
def test_a_screw_in_a_soft_pin_is_no_wall(tmp_path, soft, status):
    base = CUP + box(6, 14, -5, 5, -9, 0) - cyl(2.95, -10, 1, 10, 0)
    post = cyl(3, -9, 10, 10, 0) - cyl(1.25, 0, 11, 10, 0)
    def change(d):
        d["standard_parts"]["q"]["diameter"]["value"] = 6.0
        for n in soft:
            d["parts"][n]["soft"] = True
    r = bolted(tmp_path / "p", {"base": base, "magnet": MAGNET}, {"q": (post, [10, 0], ["b"]), "s": (LID, [10, 0], ["p"])},
               [at("b", "base", [10, 0], 0, -9, 5.9, "tight"), at("p", "q", [10, 0], 10, 0, 2.5, "self_tap")], change=change)
    assert r["magnet"].status == status, r["magnet"].summary


def test_the_way_out_past_the_lid_on_a_soft_post_is_there():
    turned = bd.Pos(10, 0, 3) * bd.Rot(0, 60, 0) * bd.Pos(-10, 0, -3) * LID
    assert not any(geom.common_pieces(bd.Pos(0, 0, z) * MAGNET, x) for z in range(0, 41, 2) for x in (turned, CUP))


def test_a_soft_foot_under_the_box_changes_nothing(tmp_path):
    parts = {"base": box(-15, 15, -15, 15, 0, 30) - box(-7, 7, -7, 7, 5, 25), "foot": box(-5, 5, -5, 5, -2, 0), "in": box(-6, 6, -6, 6, 6, 18)}
    assert put(tmp_path / "p", parts, change=one("foot", soft=("foot",)))["in"].status == PASS


def test_a_pin_in_something_soft_says_that_the_bite_is_open(tmp_path):
    tight = [at("c", "cover", [0, 0], 13, 10, 2.9, "tight"), at("b", "base", [0, 0], 10, 0, 2.9, "tight")]
    parts = {"base": box(-15, 15, -15, 15, 0, 10) - cyl(1.45, -1, 11), "cover": slab(1.45)}
    r = bolted(tmp_path / "p", parts, {"q": (cyl(1.5, 0, 13), [0, 0], ["c", "b"])}, tight, change=soft("cover"))
    assert r["cover"].status == PASS and "cover 写了是软的，咬不咬得住没查" in r["cover"].summary, r["cover"].summary
