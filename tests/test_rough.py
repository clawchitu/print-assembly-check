"""Parts whose model is only a hull (envelope) or a sketch (schematic): never more passes, and a failure only when it is sure."""
import json

import build123d as bd
import pytest
from synth import box, build, check, cyl, hole, plate

from pac.context import StepContext
from pac.core import FAIL, PASS, UNCHECKED, Unproved
from pac.engine import check_assembly, run_checks
from pac.package import PackageError, load

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
HOLD = [{"id": "8", "action": "place", "part": "low"}, {"id": "8b", "action": "hold", "part": "low", "for_holes": ["b"]}]


def rough(root, extra, models, low=2.2, **kw):
    """The two plates and the pin, with `extra` parts; `models` = {part: envelope or schematic}."""
    parts = {**PARTS, "low": plate(0, 3, low), **extra}
    build(root, parts, [HOLES[0], hole("b", "low", 3, 0, low)], **kw)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    for n in d["parts"]:
        if n not in PARTS and n not in models:
            d["parts"][n].update(kind="bought")
    for n, m in models.items():
        d["parts"][n].update(kind="bought", model=m)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


def both(root, extra, model, name="block", **kw):
    """The same with the model taken as it is drawn, and as `model`."""
    return check(rough(root / "exact", extra, {}, **kw)), check(rough(root / "rough", extra, {name: model}, **kw))


@pytest.mark.parametrize("start, end, d, want", [
    ([0, 0, 24], [0, 0, 14], 3, UNCHECKED), ([6, 0, 24], [6, 0, 14], 3, FAIL), ([0, 0, 24], [0, 0, 14], 0.5, FAIL),
    ([8, 0, 19], [0, 0, 19], 3, FAIL), ([0, 0, 500], [0, 0, 490], 3, FAIL)])         # beside it, too narrow, across it, far away
def test_hole_that_is_said_but_not_drawn_may_let_it_through(tmp_path, start, end, d, want):
    """The pin's way goes through a hull 5 mm thick, and the description has a hole there (or next to it)."""
    root = rough(tmp_path, {"block": box(-8, 8, -8, 8, 14, 24)}, {"block": "envelope"})
    f = root / "assembly.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["holes"].append(hole("c", "block", 24, 14, d) | {"from": start, "to": end, "modelled": False})
    f.write_text(json.dumps(data), encoding="utf-8")
    r = check(root)["path"]
    assert r.status == want and ("没画的孔（c）" in r.summary) == (want == UNCHECKED)


@pytest.mark.parametrize("model", ["envelope", "schematic"])
def test_in_the_way_for_sure(tmp_path, model):
    """The middle of the path runs 5 mm deep: whatever the real part looks like, it is there."""
    exact, r = both(tmp_path, {"block": box(-8, 8, -8, 8, 14, 24)}, model)
    assert exact["path"].status == r["path"].status == FAIL and "实物也挡" in r["path"].summary
    row = r["path"].details["rough_models"][0]
    assert row["verdict"] == "blocks" and row["depth_mm"] > 1
    assert any(m["key"] == "inside_model.block" and m["value"] > 1 for m in r["path"].evidence.measurements)
    assert any(x["key"] == "model_slack.block" for x in r["path"].evidence.limits)


@pytest.mark.parametrize("model", ["envelope", "schematic"])
@pytest.mark.parametrize("shape", [box(-8, 8, -8, 8, 14, 15.6), box(0.8, 8, -8, 8, 14, 24)], ids=["thin", "beside the middle"])
def test_touched_but_not_deep(tmp_path, model, shape):
    exact, r = both(tmp_path, {"block": shape}, model)
    assert exact["path"].status == FAIL and r["path"].status == UNCHECKED and "要对实物" in r["path"].reason


def test_exact_part_behind_it_still_fails(tmp_path):
    extra = {"block": box(-8, 8, -8, 8, 16, 17), "wall": box(-8, 8, -8, 8, 13, 14)}
    r = check(rough(tmp_path, extra, {"block": "envelope"}))["path"]
    assert r.status == FAIL and r.details["first_contact"]["part"] == "wall" and "实物也挡" not in r.summary


def test_part_in_the_way_is_not_hidden_by_a_hull_nobody_can_tell_about(tmp_path, monkeypatch):
    sweep = StepContext.sweep

    def open_for_the_block(self, shape, names, *a, **kw):
        if names == ["block"]:
            raise Unproved("not shown to be clear")
        return sweep(self, shape, names, *a, **kw)
    monkeypatch.setattr(StepContext, "sweep", open_for_the_block)
    extra = {"block": box(-8, 8, -8, 8, 16, 17), "wall": box(-8, 8, -8, 8, 13, 14)}
    assert check(rough(tmp_path / "both", extra, {"block": "envelope"}))["path"].status == FAIL
    assert check(rough(tmp_path / "block", {"block": extra["block"]}, {"block": "envelope"}))["path"].status == UNCHECKED


@pytest.mark.parametrize("gap, envelope, schematic", [(0.2, PASS, UNCHECKED), (0.9, PASS, UNCHECKED), (1.2, PASS, PASS)])
def test_close_by(tmp_path, gap, envelope, schematic):
    """An envelope can only be smaller; a sketch may be too small."""
    extra = {"block": box(1 + gap, 8, -8, 8, 11, 24)}
    for model, want in (("envelope", envelope), ("schematic", schematic)):
        assert check(rough(tmp_path / model, extra, {"block": model}))["path"].status == want


@pytest.mark.parametrize("model", ["envelope", "schematic"])
def test_tool_and_the_way_out(tmp_path, model):
    """In the way of the tool from below, and of the pin when it is pushed on from above."""
    thin, deep = box(-8, 8, -8, 8, -6, -5), box(-8, 8, -8, 8, -9, -3)
    for name, block, want in (("thin", thin, UNCHECKED), ("deep", deep, FAIL)):
        r = check(rough(tmp_path / name, {"block": block}, {"block": model}))["removal"]
        assert r.status == want, r.reason
        assert ("实物也挡" in r.summary) == (want == FAIL)
    sure = check(rough(tmp_path / "wall", {"block": thin, "wall": box(-8, 8, -8, 8, -12, -11)}, {"block": model}))["removal"]
    assert sure.status == FAIL


def test_tool_that_is_too_short_only_by_a_model(tmp_path):
    """The tower makes the way in 32.x mm long; the tool has 31.9."""
    tower = {"block": box(5, 7, -3, 3, -20, 30)}
    need = min(t["tool_length_needed_mm"] for t in check(rough(tmp_path / "a", tower, {}))["removal"].details["direct"])
    for short, model, want in ((0.5, "envelope", UNCHECKED), (0.5, "schematic", UNCHECKED), (3, "envelope", FAIL), (3, "schematic", FAIL),
                               (-0.5, "envelope", PASS), (-0.5, "schematic", UNCHECKED), (-3, "schematic", PASS)):
        r = check(rough(tmp_path / f"{model}{short}", tower, {"block": model}, tool_reach=need - short))["removal"]
        assert r.status == want, (short, model, r.reason, r.summary)


FRAME = box(-12, 12, -12, 12, -1, 5) - box(-10.05, 10.05, -10.05, 10.05, -2, 6)


@pytest.mark.parametrize("model", ["envelope", "schematic"])
@pytest.mark.usefixtures("alone")
def test_located_only_by_such_a_part(tmp_path, model):
    """The frame leaves 0.05 mm. Drawn exactly that locates the plate; as a hull nobody knows."""
    kw = {"low": 2.5, "before": HOLD, "insert": {"aligned_by": "8b"}}
    exact, r = check(rough(tmp_path / "e", {"block": FRAME}, {}, **kw), None), check(rough(tmp_path / "r", {"block": FRAME}, {"block": model}, **kw), None)
    assert exact["locating"].status == PASS and exact["entry"].status == PASS
    assert r["locating"].status == UNCHECKED and "block" in r["locating"].reason and r["entry"].status == UNCHECKED
    held = check(rough(tmp_path / "f", {"block": FRAME, "wall": FRAME}, {"block": model}, **kw), None)
    assert held["locating"].status == PASS                                                # an exact one does it alone


def test_loose_next_to_such_a_part(tmp_path):
    """0.9 mm of play around the plate: a hull leaves at least that much, a sketch may leave none."""
    kw = {"before": HOLD, "insert": {"aligned_by": "8b"}}
    wide = box(-12, 12, -12, 12, -1, 5) - box(-10.9, 10.9, -10.9, 10.9, -2, 6)
    assert check(rough(tmp_path / "e", {"block": wide}, {"block": "envelope"}, **kw), None)["locating"].status == FAIL
    r = check(rough(tmp_path / "s", {"block": wide}, {"block": "schematic"}, **kw), None)
    assert r["locating"].status == r["entry"].status == UNCHECKED and "示意模型" in r["locating"].reason
    r = check(rough(tmp_path / "far", {"block": wide.scale(1.3)}, {"block": "schematic"}, **kw), None)
    assert r["locating"].status == FAIL                                                   # 4 mm off: it stops nothing


def test_plate_that_overlaps_a_hull_at_rest(tmp_path):
    kw = {"before": HOLD, "insert": {"aligned_by": "8b"}}
    r = check(rough(tmp_path, {"block": box(9, 12, -5, 5, 0, 3)}, {"block": "envelope"}, **kw), None)
    assert r["locating"].status == UNCHECKED


@pytest.mark.parametrize("model", ["envelope", "schematic"])
def test_hole_in_such_a_part(tmp_path, model):
    r = check(rough(tmp_path, {}, {"low": model}))
    for name in ("holes", "fits", "press", "entry", "removal"):
        assert r[name].status == UNCHECKED and "不能当真" in r[name].reason, name


SCENES = {"above": box(-8, 8, -8, 8, 14, 24), "thin": box(-8, 8, -8, 8, -6, -5), "beside": box(1.3, 8, -8, 8, -30, -3), "frame": FRAME,
          "tower": box(5, 7, -3, 3, -40, 40), "far": box(30, 40, 0, 5, 0, 5)}


@pytest.mark.parametrize("scene", SCENES)
def test_a_rough_model_never_adds_a_pass(tmp_path, scene):
    kw = {"before": HOLD, "insert": {"aligned_by": "8b"}, "tool_reach": 40.0}
    exact = check(rough(tmp_path / "e", {"block": SCENES[scene]}, {}, **kw), None)
    for model in ("envelope", "schematic"):
        r = check(rough(tmp_path / model, {"block": SCENES[scene]}, {"block": model}, **kw), None)
        assert {n for n in r if r[n].status == PASS} <= {n for n in exact if exact[n].status == PASS}, model
        # nor a failure that is not one as drawn
        assert {n for n in r if r[n].status == FAIL} <= {n for n in exact if exact[n].status == FAIL}, model


# ---------------------------------------------------------------- the real part, drawn, within what the model may be off

HEAD = cyl(1, -1, 11) + box(-2, 2, -2, 2, 11, 13)
TUBE = {"pin": cyl(3, -1, 11) - cyl(2.1, -2, 12), "diameter": {"value": 6.0, "source": "drawing"}}
REAL = {       # name: (parts, the block as drawn, the real one, more for build)
    "corner of a square head": ({}, box(1.6, 4, 1.6, 4, 11.5, 25), box(1.6, 4, 1.6, 4, 11.5, 25), {"pin": HEAD}),
    "leaving the holes": ({"floor": box(-8, 8, -8, 8, -14, -13)}, box(1.3, 8, -8, 8, 24, 40), box(.5, 8, -8, 8, 24, 40), {"insert": {"approach_mm": 2}}),
    "touching the pin": ({}, box(1.3, 8, -3, 3, 3.5, 6.5), box(1, 8, -3, 3, 3.5, 6.5), {}),
    "can slide over": ({}, box(3.3, 8, -3, 3, 3.5, 6.5), box(2.5, 8, -3, 3, 3.5, 6.5), {"before": [{"id": "8", "action": "place", "part": "block"}]}),
    "second tower": ({"tower": box(5, 7, -3, 3, -20, 30)}, box(-7, -5, -3, 3, -19.9, 29.9), box(-7, -5, -3, 3, -20.8, 30.8), {"tool_reach": 32.2}),
    "hole drawn too narrow": ({"floor": box(-8, 8, -8, 8, -60, -50)}, plate(-12, -10, 2.9), plate(-12, -10, 4.5), {"tool_reach": 18.0}),
}


@pytest.mark.parametrize("name", REAL)
def test_neither_pass_nor_failure_when_the_real_part_can_be_otherwise(tmp_path, name):
    """The real part is within 1 mm of the model. What it gives, drawn exactly, must not be contradicted."""
    more, drawn, real, kw = REAL[name]
    truth = check(rough(tmp_path / "real", {**more, "block": real}, {}, **kw))
    exact = check(rough(tmp_path / "exact", {**more, "block": drawn}, {}, **kw))
    r = check(rough(tmp_path / "s", {**more, "block": drawn}, {"block": "schematic"}, **kw))
    for n, i in r.items():
        assert i.status == UNCHECKED or i.status == truth[n].status == exact[n].status, (n, i.status, truth[n].status, i.summary)


@pytest.mark.parametrize("model", ["envelope", "schematic"])
@pytest.mark.parametrize("post", [2.0, 2.2])
def test_tube_over_a_post_that_may_be_thinner_or_thicker(tmp_path, model, post):
    parts, holes = {"top": plate(7, 10, 6.2), "low": plate(0, 3, 6.2), "block": cyl(post, -1, 20)}, [hole("a", "top", 10, 7, 6.2), hole("b", "low", 3, 0, 6.2)]
    root = build(tmp_path, parts, holes, **TUBE)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["block"].update(kind="bought", model=model)
    f.write_text(json.dumps(d), encoding="utf-8")
    want = PASS if model == "envelope" and post == 2.0 else UNCHECKED
    assert check(root)["path"].status == want


def test_hull_beside_the_shank_below_a_wide_head_is_clear(tmp_path):
    r = check(rough(tmp_path, {"block": box(1.5, 8, -3, 3, 3.5, 6.5)}, {"block": "envelope"}, pin=cyl(1, -1, 11) + cyl(2, 10, 12)))
    assert r["path"].status == PASS


def test_lead_in_of_the_pin_counts_next_to_a_sketch(tmp_path):
    """1.3 mm of play; the real frame may leave 0.3, and then the tip of the pin still leads in."""
    root = rough(tmp_path, {"block": box(-14, 14, -14, 14, -1, 5) - box(-11.3, 11.3, -11.3, 11.3, -2, 6)}, {"block": "schematic"}, before=HOLD, insert={"aligned_by": "8b"})
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["standard_parts"]["pin"]["tip_chamfer"] = {"value": 0.5, "source": "drawing"}
    f.write_text(json.dumps(d), encoding="utf-8")
    assert check(root, None)["locating"].status == UNCHECKED


def test_put_down_next_to_such_a_part(tmp_path):
    root = rough(tmp_path, {"block": box(-8, 8, -8, 8, 40, 44)}, {"block": "envelope"}, before=HOLD, insert={"aligned_by": "8b"})
    pkg = load(root)
    assert pkg.later == {} and {i.id: i.status for i in run_checks(pkg)}["8.final_clear"] == PASS


def test_part_that_is_not_drawn_as_it_is_and_is_held(tmp_path):
    root = rough(tmp_path, {}, {"low": "envelope"}, before=HOLD, insert={"aligned_by": "8b"})
    assert "model" in load(root).later["8b"]


def test_model_is_a_word_we_know_and_not_for_printed_parts(tmp_path):
    with pytest.raises(PackageError, match="model must be"):
        load(rough(tmp_path / "a", {"block": box(20, 22, 0, 2, 0, 2)}, {"block": "rough"}))
    root = rough(tmp_path / "b", {}, {"low": "envelope"})
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["parts"]["low"]["kind"] = "printed"
    f.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(PackageError, match="printed part"):
        load(root)


def test_it_is_something_a_person_agrees_to(tmp_path):
    a, b = (check_assembly(rough(tmp_path / m, {"block": box(20, 22, 0, 2, 0, 2)}, {"block": m}), images=False) for m in ("exact", "envelope"))
    assert "model" not in a["requirements"]["entries"]["parts.block"] and b["requirements"]["entries"]["parts.block"]["model"] == "envelope"


@pytest.mark.parametrize("model, drawn, real", [("schematic", 11.2, 11.2), ("schematic", 10.0, 10.9), ("envelope", 10.0, 10.9)])
def test_tower_that_may_be_outside_the_room_for_the_hand(tmp_path, model, drawn, real):
    """The tool with the hand around it takes 10.85: a real tower just outside is not in the way of anything."""
    def tower(x):
        return {"block": box(x, 13, -3, 3, -60, 60)}
    truth = check(rough(tmp_path / "real", tower(real), {}, tool_reach=30.0))["removal"]
    r = check(rough(tmp_path / "m", tower(drawn), {"block": model}, tool_reach=30.0))["removal"]
    assert truth.status == PASS and r.status == UNCHECKED, r.summary
    near = check(rough(tmp_path / "near", tower(9.0), {"block": model}, tool_reach=30.0))["removal"]
    assert near.status == FAIL                  # that one is there, whatever it looks like


def test_hole_in_a_sketch_that_nobody_listed(tmp_path):
    """Drawn 3.6, so the real one may be 2.6 and the pin goes through it."""
    ring = {"ring": plate(12, 14, 3.6)}
    exact, r = both(tmp_path, ring, "schematic", "ring")
    assert exact["holes"].status == PASS and r["holes"].status == UNCHECKED and "没写的孔" in r["holes"].summary


@pytest.mark.parametrize("d, want", [(2.4, UNCHECKED), (1.0, FAIL)])
def test_undrawn_hole_for_the_shank_of_a_pin_with_a_square_head(tmp_path, d, want):
    """The head stays above: only the shank has to go through."""
    square = cyl(1.0, -1, 11) + box(-2, 2, -2, 2, 11, 12)
    truth = check(rough(tmp_path / "real", {"block": plate(3.2, 6.8, 2.4)}, {}, pin=square))["path"]
    root = rough(tmp_path / "m", {"block": box(-10, 10, -10, 10, 3.2, 6.8)}, {"block": "envelope"}, pin=square)
    f = root / "assembly.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["holes"].append(hole("c", "block", 6.8, 3.2, d) | {"modelled": False})
    f.write_text(json.dumps(data), encoding="utf-8")
    r = check(root)["path"]
    assert truth.status == PASS and r.status == want, r.summary


def test_held_part_that_is_not_exact(tmp_path):
    root = rough(tmp_path, {}, {"low": "envelope"}, before=HOLD, insert={"aligned_by": "8b"})
    assert "model" in load(root).later["8b"]


@pytest.mark.parametrize("x, want", [(0, UNCHECKED), (3, FAIL)])
def test_hole_that_is_drawn_in_a_sketch_is_not_taken_at_its_word(tmp_path, x, want):
    """Not where it is drawn, and not when the pin is nowhere near it."""
    assert check(rough(tmp_path, {"top": plate(7, 10, x=x)}, {"top": "schematic"}))["path"].status == want


def test_point_of_a_pin_is_solid(tmp_path):
    pin = cyl(1.0, 0, 11) + bd.Pos(0, 0, -0.5) * bd.Cone(0.001, 1.0, 1.0)
    assert check(rough(tmp_path, {"lid": box(-5, 5, -5, 5, 12, 16)}, {"lid": "envelope"}, pin=pin))["path"].status == FAIL
