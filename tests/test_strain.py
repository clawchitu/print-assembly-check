"""What hangs on a servo and whether a wire reaches, on parts whose answer can be worked out by hand."""
import json
import math

import build123d as bd
import numpy as np
import pytest
from synth import box
from test_turning import far_base, j, package

from pac import moves, requirements, strain, turning
from pac.joints import Joint, Linkage
from pac.package import Dim, PackageError, load
from pac.strain import Weight, looks, torque
from pac.turning import Stretch

X = {"point": [0, 0, 0], "dir": [1, 0, 0]}
HAND = {"grams": 0}


def num(v, *r, source="drawing"):
    return {"value": v, "source": source, **({"range": list(r)} if r else {})}


def arm(root, stall=num(3.0), mass=num(100), y=(90, 110), wires=None, more=None, **top):
    """A 100 g block out at y 100, on a shoulder that turns around x: 1 kg cm when it is level."""
    parts = {"base": far_base(), "arm": box(-2, 2, *y, 10, 14)}
    pkg = package(root, parts | (more or {}), [j(axis=X, servo="s", limits=[-180, 180])], up=[0, 0, 1], volts=6, standard_parts={"s": {"stall_kgcm": {"6": stall}}}, **({"wires": wires} if wires else {}), **top)
    said = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    if mass:
        said["parts"]["arm"]["mass_g"] = mass
    (root / "assembly.json").write_text(json.dumps(said), encoding="utf-8")
    return load(root) if mass else pkg


def go(pkg, *to, start=None, load=HAND, **k):
    r = moves.check(pkg, {"schema": "pac.motion/1", "start": start or {}, "rows": [{"to": {"j": a}, "seconds": 1} for a in to], **({"load": load} if load is not None else {})}, **k)
    return {i["id"].removeprefix("motion."): i for i in r["items"]} | {"all": r}


def test_enough_not_enough_and_too_close(tmp_path):
    """Level at first: 100 g at 100 mm is 1 kg cm; with its weight at the far end of the block 1.1."""
    for n, (stall, status, kind) in enumerate([(3.4, "pass", None), (3.2, "unchecked", None), (2.4, "fail", "余量小"), (0.85, "fail", None)]):
        t = go(arm(tmp_path / str(n), num(stall)), -80)["torque.j"]
        assert (t["status"], t["category_zh"]) == (status, kind), t["summary"]
        d = t["details"]
        assert d["needs_kgcm"] == pytest.approx(1.0, abs=0.015) and d["between_kgcm"] == pytest.approx([0.9, 1.1], abs=0.015)
        assert d["allowed_kgcm"] == pytest.approx(stall / 3, abs=1e-3) and "6 V" in t["summary"] and "经验数" in t["summary"]


def test_the_most_is_found_inside_a_row(tmp_path):
    """From hanging down on one side to hanging down on the other, level in the middle: both ends say nothing."""
    pkg = arm(tmp_path / "p", num(0.8), y=(90, 110))
    t = go(pkg, 78, start={"j": -102})["torque.j"]
    assert t["status"] == "fail" and t["details"]["seconds"] == pytest.approx((102 - math.degrees(math.atan2(12, 100))) / 180, abs=0.01) and t["details"]["needs_kgcm"] == pytest.approx(math.hypot(100, 12) / 100, abs=0.01)


def test_what_is_missing_is_named_and_is_never_a_pass(tmp_path):
    good = {"stall": num(30.0)}
    t = go(arm(tmp_path / "a", mass=None, **good), -80)["torque.j"]
    assert t["status"] == "unchecked" and "没写重量：arm" in t["summary"] and t["details"]["missing"] == [{"part": "arm", "label": "arm", "what": "重量"}] and "needs_kgcm" not in t["details"]
    pkg = arm(tmp_path / "b", **good)
    assert go(pkg, -80)["torque.j"]["status"] == "pass"
    t = go(pkg, -80, load=None)["torque.j"]
    assert t["status"] == "unchecked" and "没写手上拿多重" in t["summary"] and t["details"]["needs_kgcm"] == pytest.approx(1, abs=0.01)
    assert "没写拿在哪个件上" in go(pkg, -80, load={"grams": 50})["torque.j"]["summary"]
    for change, word in (({"up": None}, "没写哪边朝上"), ({"volts": None}, "没写舵机用几伏"), ({"volts": "7.4"}, "没有 7.4 V 的堵转力矩（只有 6 V 的）")):
        was = {k: getattr(pkg, k) for k in change}
        for k, v in change.items():
            setattr(pkg, k, v)
        t = go(pkg, -80)["torque.j"]
        assert t["status"] == "unchecked" and word in t["summary"]
        for k, v in was.items():
            setattr(pkg, k, v)
    for k, stall, mass in (("c", num(30, source="estimated"), num(100)), ("d", num(30), num(100, source="estimated"))):
        t = go(arm(tmp_path / k, stall, mass), -80)["torque.j"]
        assert t["status"] == "unchecked" and "估的数没写范围" in t["summary"]
    t = go(arm(tmp_path / "e", num(30, 27, 33, source="estimated")), -80)["torque.j"]
    assert t["status"] == "pass" and t["details"]["estimated"] == ["6 V 的堵转力矩"] and "估的数：6 V 的堵转力矩" in t["summary"]
    r = go(pkg, -80)
    assert r["torque.dynamic"]["status"] == "unchecked" and r["wire"]["status"] == "unchecked" and r["all"]["overall"] == "unchecked"
    assert go(pkg, -181)["torque.j"]["status"] == "unchecked"               # what comes after the limit is not looked at


def test_a_part_that_moves_and_nobody_put_on_a_joint_leaves_it_open(tmp_path):
    """The block that only touches the arm may ride along."""
    t = go(arm(tmp_path / "p", num(30.0), more={"rider": box(-2, 2, 90, 110, 14.1, 30)}), -80)["torque.j"]
    assert t["status"] == "unchecked" and "不知道跟谁走" in t["summary"] and "rider" in t["summary"]


def test_not_weighed_is_at_most_solid_and_may_be_a_counterweight(tmp_path):
    """A print of 1.6 cm3 out at 100 mm: solid 1.984 g. On the other side of the axis it helps, and then the lightest it can be counts."""
    root = tmp_path / "p"
    package(root, {"base": far_base(), "arm": box(-2, 2, 90, 110, 10, 30), "back": box(-2, 2, -110, -90, 10, 30)}, [j(axis=X, moves_=["arm", "back"], servo="s")], up=[0, 0, 1], volts=6,
            standard_parts={"s": {"stall_kgcm": {"6": num(1.0)}}})
    said = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    said["parts"]["back"]["density_gcm3"] = num(1.24)
    said["parts"]["arm"]["mass_g"] = num(2.0)
    (root / "assembly.json").write_text(json.dumps(said), encoding="utf-8")
    d = go(load(root), 10)["torque.j"]["details"]
    assert d["between_kgcm"][1] >= 2.0 * 110 / 1e4 and d["as_solid"] == ["back"] and d["needs_kgcm"] < 0.01


def test_the_load_hangs_on_the_part_that_holds_it(tmp_path):
    pkg = arm(tmp_path / "p", num(30.0))
    d = go(pkg, -80, load={"grams": 200, "on": "arm", "at": [0, 150, 12]})["torque.j"]["details"]
    assert d["needs_kgcm"] == pytest.approx(4.0, abs=0.02) and d["load_g"] == 200
    said = [go(pkg, 1, load=x)["all"]["summary_zh"].splitlines()[0] for x in ({"grams": 5, "on": "arm", "at": [0, 150, 12]}, HAND)]
    assert ["手上拿的东西会不会碰到别的，没查" in s for s in said] == [True, False]
    assert go(pkg, -80, load={"grams": 200, "on": "base", "at": [0, 150, 12]})["torque.j"]["details"]["needs_kgcm"] == pytest.approx(1, abs=0.01)
    for wrong in (100, {}, {"grams": -1}, {"grams": 5, "on": "x"}, {"grams": 5, "on": "arm", "at": [1, 2]}, {"grams": 5, "kg": 1}, {"grams": True}):
        with pytest.raises(moves.MotionError):
            go(pkg, 1, load=wrong)


def test_against_the_work_that_is_done():
    """Four joints anywhere, one of them following another backwards: what a servo holds is how much higher all the weights get per angle it turns.
    And wherever inside the parts the weight sits, it stays between `least` and `most`."""
    rng = np.random.default_rng(11)
    for _ in range(12):
        js = []
        for n, base in (("a", "x"), ("b", "pa"), ("c", "pb"), ("d", "pc")):
            way = rng.normal(size=3)
            js.append(Joint(n, n, tuple(rng.normal(size=3) * 40), tuple(way / np.linalg.norm(way)), base, [f"p{n}"], follows=("a", -1.5) if n == "c" else None))
        linkage = Linkage(js, ["x", "pa", "pb", "pc", "pd"])
        up = rng.normal(size=3)
        up /= np.linalg.norm(up)
        hulls = {n: rng.normal(size=(8, 3)) * 15 + rng.normal(size=3) * 50 for n in "abcd"}
        weights = [Weight(f"p{n}", n, n, Dim(10.0, "drawing", (9.0, 11.0)), None, h.mean(0), h, 0.0) for n, h in hulls.items()]
        s = Stretch(1, 0.0, 1.0, linkage.angles({}), linkage.angles({"a": 70, "b": -110, "d": 40}))

        def work(lead, t, spots, grams):
            free = {k: v for k, v in s.at(t).items() if k != "c"}
            high = [sum(g * (m[n][:3, :3] @ p + m[n][:3, 3]) @ up for (n, p), g in zip(spots.items(), grams)) for m in (linkage.place(linkage.angles(free | {lead: free[lead] + e})) for e in (1e-3, -1e-3))]
            return (high[0] - high[1]) / math.radians(2e-3)
        for lead in "ab":
            need = torque(linkage, lead, weights, [], up, looks(linkage, [s]))
            times = np.linspace(0, 1, 301)
            seen = np.abs([work(lead, t, {n: h.mean(0) for n, h in hulls.items()}, [10] * 4) for t in times])
            assert need.middle == pytest.approx(seen.max(), rel=2e-3) and abs(times[seen.argmax()] - need.time) < 0.03
            for _ in range(5):
                spots = {n: rng.dirichlet(np.ones(8) * 0.2) @ h for n, h in hulls.items()}
                most = max(abs(work(lead, t, spots, rng.uniform(9, 11, 4))) for t in times[::3])
                assert most <= need.most + 1e-3
                assert max(abs(work(lead, t, spots, [10] * 4)) for t in times) >= need.least - 1e-3 * need.most


def test_a_long_motion_is_looked_at_less_often_and_the_bound_makes_up_for_it(monkeypatch):
    linkage = Linkage([Joint("a", "a", (0, 0, 0), (1.0, 0, 0), "x", ["p"])], ["x", "p"])
    spot = np.array([0.0, 100.0, 0.0])
    w = [Weight("p", "p", "a", Dim(10.0, "drawing"), None, spot, spot[None], 0.0)]
    s = [Stretch(1, 0.0, 1.0, {"a": -61.0}, {"a": 59.0})]
    monkeypatch.setattr(strain, "MOST_LOOKS", 1)
    need = torque(linkage, "a", w, [], np.array([0, 0, 1.0]), looks(linkage, s))
    assert need.least < 600 and need.most >= 1000


def edit(root, change):
    said = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    change(said)
    (root / "assembly.json").write_text(json.dumps(said), encoding="utf-8")
    return load(root)


def test_a_part_that_is_weighed_is_not_reckoned_from_its_density(tmp_path):
    """There may be steel in a print."""
    arm(tmp_path / "p", num(2.9))
    pkg = edit(tmp_path / "p", lambda d: d["parts"]["arm"].update(density_gcm3=num(1.24, source="estimated")))
    d = go(pkg, -80)["torque.j"]
    assert d["status"] == "unchecked" and d["details"]["between_kgcm"][1] > 1.09


def test_a_part_that_cannot_be_read_may_ride_along(tmp_path):
    arm(tmp_path / "p", num(3.4), more={"rider": box(-2, 2, 90, 110, 14.1, 30)})
    pkg = edit(tmp_path / "p", lambda d: d["parts"]["rider"].update(sha256="0" * 64, mass_g=num(500)))
    t = go(pkg, -80)["torque.j"]
    assert t["status"] == "unchecked" and "rider" in t["summary"]
    assert go(edit(tmp_path / "p", lambda d: d.update(fixed=["rider"])), -80)["torque.j"]["status"] == "pass"


def test_something_may_ride_on_a_part_that_cannot_be_drawn(tmp_path, monkeypatch):
    """The rider touches only the hand, and the hand has no triangles, so nobody sees that they touch."""
    parts = {"base": far_base(), "arm": box(-2, 2, 90, 110, 10, 14), "hand": box(-2, 2, 110, 120, 10, 15), "rider": box(-2, 2, 110, 120, 15.1, 30)}
    package(tmp_path / "p", parts, [j(axis=X, moves_=["arm", "hand"], servo="s")], up=[0, 0, 1], volts=6, standard_parts={"s": {"stall_kgcm": {"6": num(30.0)}}})
    pkg = edit(tmp_path / "p", lambda d: [d["parts"][n].update(mass_g=num(10)) for n in parts])
    assert "rider" in go(pkg, -80)["torque.j"]["summary"]
    draw = turning.draw

    def not_the_hand(shape):
        if shape.volume == pytest.approx(200):
            raise ValueError
        return draw(shape)
    monkeypatch.setattr(turning, "draw", not_the_hand)
    t = go(pkg, -80)["torque.j"]
    assert t["status"] == "unchecked" and "hand" in t["summary"]


def test_when_the_time_is_up(tmp_path, monkeypatch):
    monkeypatch.setattr(strain, "TORQUE_TIME", -1.0)
    r = go(arm(tmp_path / "p", num(30.0)), -80, patience=1e-6)
    assert r["torque.j"]["status"] == "unchecked" and "时间到了" in r["torque.j"]["summary"] and r["all"]["complete"] is False


def test_the_weight_of_a_wire(tmp_path):
    """Nobody can say what it hangs on without its points; around a joint it goes out further than its points."""
    ends = ("base", (20, 0, 0)), ("arm", (20, 100, 0))
    assert "线" in go(arm(tmp_path / "a", num(30.0), wires=wire(num(200), *ends)), 10)["torque.j"]["summary"].split("最吃力")[0]
    r = go(arm(tmp_path / "b", num(30.0), wires=wire(num(200), *ends, mass_g=num(100))), 10)["torque.j"]
    assert r["status"] == "pass" and r["details"]["needs_kgcm"] == pytest.approx(1.5, abs=0.02)
    for n, more in enumerate(({}, {"mass_g": num(500)})):
        r = go(arm(tmp_path / str(n), num(30.0), wires=[{"id": "w", "length": num(200), **more}]), 10)["torque.j"]
        assert r["status"] == "unchecked" and "没写走线点" in r["summary"]
    parts = {"base": far_base(), "a": box(-2, 2, -60, -50, 40, 44), "b": box(-2, 2, 90, 110, 10, 14)}
    js = [j("s0", "base", ["a"], X, servo="s"), j("s1", "a", ["b"], X)]
    package(tmp_path / "ring", parts, js, up=[0, 0, 1], volts=6, standard_parts={"s": {"stall_kgcm": {"6": num(3)}}},
            wires=wire(num(70), ("a", (30, 0, 20)), ("b", (30, 0, -20), {"round": {"joint": "s1", "wrap": 180}}), mass_g=num(20)))
    pkg = edit(tmp_path / "ring", lambda d: [d["parts"][n].update(mass_g=num(1e-6)) for n in ("a", "b")])
    r = moves.check(pkg, {"schema": "pac.motion/1", "rows": [{"to": {"s0": 0}, "seconds": 1}], "load": HAND})
    assert next(i for i in r["items"] if i["id"] == "motion.torque.s0")["details"]["between_kgcm"][1] >= 20 * 2 * 20 / math.pi / 1e4


# ---------------------------------------------------------------- wires

def wire(length, *points, **more):
    return [{"id": "w", "label": "线", "points": [{"on": on, "at": list(at), **(r[0] if r else {})} for on, at, *r in points], **({"length": length} if length else {}), **more}]


def test_a_wire_reaches_or_does_not(tmp_path):
    """From (20, 0, 60) to the block at (20, 100, 60): 100 mm as drawn, 200 when the block is on the other side."""
    ends = ("base", (20, 0, 0)), ("arm", (20, 100, 0))
    for n, (length, start, to, status) in enumerate([(num(101), 0, 40, "pass"), (num(99), 0, 40, "fail"), (num(100, 98, 103), 0, 40, "unchecked"), (num(150, source="estimated"), 0, 40, "unchecked"), (None, 0, 40, "unchecked")]):
        r = go(arm(tmp_path / str(n), wires=wire(length, *ends)), to, start={"j": start})
        assert r["wire.w"]["status"] == status, r["wire.w"]["summary"]
        assert r["wire.w"]["details"]["needs"] == pytest.approx(100, abs=0.01) and r["wire.pinch"]["status"] == "unchecked"
    off = arm(tmp_path / "off", wires=wire(num(130), ("base", (20, -50, 0)), ("arm", (20, 100, 0))))
    assert go(off, 120, start={"j": 60})["wire.w"]["status"] == "fail"                 # 150 at 0 degrees, 132 at 60 and 87 at 120
    assert go(off, 120, start={"j": 70})["wire.w"]["status"] == "pass"
    assert go(off, 70, start={"j": 120}, patience=1e-6)["all"]["complete"] is False
    none = go(arm(tmp_path / "none", wires=[{"id": "w", "length": num(5)}]), 10)["wire.w"]
    assert none["status"] == "unchecked" and "没写走线点" in none["summary"]


def test_a_wire_that_would_have_to_go_through_a_part_is_open(tmp_path):
    """Long enough in a straight line, but a post is in the way, for a moment only: at both ends of the row the line is free."""
    more = {"post": box(16, 24, -1, 1, 45, 55)}
    ends = ("base", (20, -40, 0)), ("arm", (20, 100, 0))
    assert go(arm(tmp_path / "a", wires=wire(num(150), *ends)), 170)["wire.w"]["status"] == "pass"
    r = go(arm(tmp_path / "b", more=more, wires=wire(num(150), *ends)), 170)["wire.w"]
    assert r["status"] == "unchecked" and r["details"]["blocked"]["part"] == "post" and 0 < r["details"]["blocked"]["seconds"] < 1 and "多写几个走线点" in r["summary"]
    # inside the part it is plugged into only the last 10 mm are let off
    plug = {"brick": box(16, 24, 180, 188, -4, 4), "slab": box(16, 24, 150, 188, -4, 4)}
    for n, ok in (("brick", "pass"), ("slab", "unchecked")):
        w = wire(num(300), ("base", (20, 0, 0)), (n, (20, 187, 0)))
        assert go(arm(tmp_path / n, more={n: plug[n]}, wires=w, fixed=[n]), 1)["wire.w"]["status"] == ok


def test_a_wire_around_a_joint(tmp_path):
    """10 mm from the axis, half round as drawn: 31.4, and 90 degrees more make 47.1; the other way it gets less."""
    way = {"round": {"joint": "j", "wrap": 180}}
    p = arm(tmp_path / "p", wires=wire(num(40), ("base", (30, 10, 0)), ("arm", (30, -10, 0), way)))
    r = go(p, 90)["wire.w"]
    assert r["status"] == "fail" and r["details"]["needs"] == pytest.approx(15 * math.pi, abs=0.01) and r["details"]["shortest"] == pytest.approx(10 * math.pi, abs=0.01)
    assert go(p, -90)["wire.w"]["status"] == "pass"
    back = arm(tmp_path / "back", wires=wire(num(40), ("arm", (30, 10, 0)), ("base", (30, -10, 0), way)))
    assert go(back, 90)["wire.w"]["status"] == "pass" and go(back, -90)["wire.w"]["status"] == "fail"
    hub = arm(tmp_path / "hub", more={"hub": bd.Pos(30, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(12, 4)}, fixed=["hub"], wires=wire(num(60), ("base", (30, 10, 0)), ("arm", (30, -10, 0), way)))
    assert "hub" in go(hub, 90)["wire.w"]["summary"]                                   # the line is well inside it, far from its skin
    inside = arm(tmp_path / "inside", more={"hub": box(0, 60, -30, 60, -30, 5)}, fixed=["hub"], wires=wire(num(60), ("base", (20, 0, -10)), ("base", (30, 20, -10))))
    assert "hub" in go(inside, 5)["wire.w"]["summary"]


@pytest.mark.parametrize("wrap", [180, 171, 189])
def test_the_two_points_say_how_far_round_it_goes(tmp_path, wrap):
    pkg = arm(tmp_path / "p", wires=wire(num(30), ("base", (30, 10, 0)), ("arm", (30, -10, 0), {"round": {"joint": "j", "wrap": wrap}})))
    r = go(pkg, -1)["wire.w"]
    assert r["status"] == "fail" and r["details"]["needs"] == pytest.approx(10 * math.pi, abs=0.01)


@pytest.mark.parametrize("on, status", [("a", "unchecked"), ("base", "unchecked"), ("k", "unchecked"), ("far", "pass")])
def test_whatever_is_in_the_ring_leaves_it_open(tmp_path, on, status):
    """A rod through the way of a wire around a joint: on the link before it, on the base, on another joint of the base, or out of the way."""
    rod = box(28, 32, -1, 1, 9, 100) if on != "far" else box(28, 32, -1, 1, 40, 100)
    parts = {"base": box(-3, 3, -3, 3, -200, -190), "a": box(-2, 2, -60, -50, 40, 44), "b": box(-2, 2, 90, 110, 10, 14), "rod": rod}
    js = [j("s0", "base", ["a"] + ["rod"] * (on == "a"), {"point": [0, 0, -100], "dir": [1, 0, 0]}), j("s1", "a", ["b"], X), *([j("k", "base", ["rod"], {"point": [0, 0, -190], "dir": [0, 0, 1]})] if on == "k" else [])]
    pkg = package(tmp_path / "p", parts, js, fixed=["rod"] if on in ("base", "far") else [], wires=wire(num(60), ("a", (30, 10, 0)), ("b", (30, -10, 0), {"round": {"joint": "s1", "wrap": 180}})))
    r = moves.check(pkg, {"schema": "pac.motion/1", "rows": [{"to": {"s1": 5}, "seconds": 1}], "load": HAND})
    w = next(i for i in r["items"] if i["id"] == "motion.wire.w")
    assert w["status"] == status and ("rod" in w["summary"]) == (status == "unchecked")
    assert ("请人看一眼" in w["summary"]) == (on in ("base", "k")) and ("多写几个走线点" in w["summary"]) == (on == "a")


def test_only_the_plug_is_let_off_however_short_the_piece_is_at_some_moment(tmp_path):
    def look(root, base, at, *to, length=400):
        pkg = package(root, {"base": base, "arm": box(-2, 2, 90, 110, 40, 44)}, [j(axis=X, limits=[-400, 400])], fixed=["base"], wires=wire(num(length), ("base", (20, 100, 0)), ("arm", at)))
        return go(pkg, *to)["wire.w"]
    wall = box(16, 24, -30, 30, -60, 60) + box(16, 24, -30, 104, -60, -50) + box(16, 24, 96, 104, -60, 4)
    assert look(tmp_path / "a", wall, (20, 105, 0), 180)["details"]["blocked"]["part"] == "base"           # 5 mm as drawn, then through the wall
    two = bd.Compound([box(16, 24, 84, 90, 34, 40), box(16, 24, 96, 104, -4, 4)])
    assert [look(tmp_path / n, two, (20, 0, 105), *to)["status"] for n, to in (("b", (-180,)), ("c", (-50, -180)))] == ["unchecked"] * 2      # short in the middle of the row
    slab = package(tmp_path / "d", {"base": far_base(), "slab": box(16, 24, -30, 30, -4, 4), "arm": box(-2, 2, 90, 110, 10, 14)}, [j(axis=X)], fixed=["slab"],
                   wires=wire(num(30), ("slab", (20, 6, 0)), ("arm", (20, 12, 0))))
    r = go(slab, 180)["wire.w"]                                                         # it never comes near the skin of the slab
    assert r["status"] == "unchecked" and r["details"]["needs"] == pytest.approx(18, abs=0.01) and r["details"]["blocked"]["part"] == "slab"


def test_two_points_at_one_place(tmp_path):
    pkg = arm(tmp_path / "p", wires=wire(num(300), ("base", (20, 100, 0)), ("arm", (20, 100, 0))))
    assert go(pkg, 0)["wire.w"]["details"]["needs"] == 0


@pytest.mark.parametrize("change, word", [
    ({"up": [0, 0, 0]}, "up"), ({"volts": "6"}, "volts"), ({"volts": 0}, "volts"), ({"rules": {"servo_share": 0}}, "servo_share"), ({"rules": {"servo_share": 1.5}}, "servo_share"),
    ({"wires": {}}, "wires"), ({"wires": [{"id": "w", "points": [{"on": "arm", "at": [0, 0, 0]}]}]}, "两个走线点"), ({"wires": [{"id": "w"}, {"id": "W"}]}, "两根线"),
    ({"wires": [{"id": "w", "colour": 1}]}, "colour"), ({"wires": wire(None, ("nobody", (0, 0, 0)), ("arm", (0, 0, 0)))}, "nobody"),
    ({"wires": wire(None, ("base", (30, 10, 0)), ("arm", (30, -10, 0), {"round": {"joint": "j", "wrap": 90}}))}, "差 90 度"),
    ({"wires": wire(None, ("base", (30, 10, 0)), ("arm", (30, -14, 0), {"round": {"joint": "j", "wrap": 180}}))}, "一样远"),
    ({"wires": wire(None, ("arm", (30, 10, 0)), ("arm", (30, -10, 0), {"round": {"joint": "j", "wrap": 180}}))}, "另一头")])
def test_what_cannot_be_read_is_refused(tmp_path, change, word):
    with pytest.raises(PackageError, match=word):
        package(tmp_path / "p", {"base": far_base(), "arm": box(-2, 2, 90, 110, 10, 14)}, [j(axis=X)], **change)


def test_they_are_asked_for_and_change_the_key(tmp_path):
    pkg = arm(tmp_path / "p", wires=wire(num(101), ("base", (20, 0, 60)), ("arm", (20, 100, 60))))
    asked = requirements.requirements(pkg)
    assert asked["up"] == [0, 0, 1] and asked["volts"] == "6" and asked["wires.w"]["length"]["value"] == 101 and asked["parts.arm"]["mass_g"]["value"] == 100
    key = moves.fingerprint(pkg, {})
    for change in ({"volts": 7.4}, {"up": [0, 1, 0]}, {"wires": []}, {"rules": {"servo_share": 0.5}}, {"parts": pkg.data["parts"] | {"arm": pkg.data["parts"]["arm"] | {"mass_g": num(90)}}}):
        was, pkg.data = pkg.data, pkg.data | change
        assert moves.fingerprint(pkg, {}) != key
        pkg.data = was


def test_the_speed_is_that_at_the_volts_that_were_said(tmp_path):
    pkg = arm(tmp_path / "p")
    pkg.standard["s"]["speed_dps"] = {"6": num(80), "7.4": num(200)}
    assert go(pkg, 70)["speed"]["status"] == "pass" and go(pkg, 100)["speed"]["status"] == "fail"
    del pkg.standard["s"]["speed_dps"]["6"]
    assert "没写6 V 的转速" in go(pkg, 70)["speed"]["summary"]
