"""A ring between two discs on one bar: what is shown to stay on, and everything near to it that is not."""
import math

import build123d as bd
import numpy as np
import pytest
from synth import box, cyl
from test_held import at, bolt, bolted

from pac import dumbbell, geom
from pac.core import PASS, UNCHECKED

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
    assert set(low["parts"]) == {"base", "s"} and high["parts"] == ["s"] and low["at"][2] <= 10 and high["at"][2] >= 13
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
    assert (it.status == PASS and "c 的尺寸是估的" in it.summary) is kept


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


# --- the three looks alone -------------------------------------------------------------------------
def test_a_ring_is_whole_and_in_one_solid():
    whole = cyl(5, 0, 2) - cyl(2, -1, 3)
    assert dumbbell.ring(geom.body(whole), 2.02, .5, UP)
    assert not dumbbell.ring(geom.body(whole), 1.9, .5, UP) and not dumbbell.ring(geom.body(whole), 4.3, .5, UP) and not dumbbell.ring(geom.body(whole), 2.02, 1.5, UP)
    assert not dumbbell.ring(geom.body(whole - box(0, 6, -.001, .001, -1, 3)), 2.02, .5, UP)


def test_a_disc_may_be_made_of_several_but_has_no_slit():
    pin, sleeve = cyl(1.5, 0, 5), cyl(5, 0, 5) - cyl(1.5, -1, 6)
    assert dumbbell.disc([geom.body(pin), geom.body(sleeve)], 3, 1, UP)
    assert not dumbbell.disc([geom.body(sleeve)], 3, 1, UP)
    assert not dumbbell.disc([geom.body(pin), geom.body(cyl(5, 0, 5) - cyl(1.501, -1, 6))], 3, 1, UP)
    assert not dumbbell.disc([geom.body(pin), geom.body(sleeve - box(2, 6, -.001, .001, -1, 6))], 3, 1, UP)


@pytest.mark.parametrize("gap", [0.01, 1.0])
def test_a_bar_that_is_broken_is_none(gap):
    a, b = geom.body(cyl(1.5, 0, 5)), geom.body(cyl(1.5, 5 + gap, 10))
    assert dumbbell.bar([a, b], 0, 4, UP) and not dumbbell.bar([a, b], 0, 9, UP) and dumbbell.bar([a, geom.body(cyl(1, 4, 10))], 0, 9, UP)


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
    pin, ring = map(geom.body, bobbin.solids())
    return dumbbell.prove(ring, [(-bobbin.HALF, bobbin.HALF, 2 * bobbin.r)], {"pin": pin}, set(), "pin", 0.0, UP) is not None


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
