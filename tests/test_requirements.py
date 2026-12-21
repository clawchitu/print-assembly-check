"""What a person agreed to, and that a report says when it is no longer the same."""
import hashlib
import json
import sys

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate
from variants import VARIANTS

from pac import requirements as req
from pac.cli import main
from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import check_assembly
from pac.package import load
from pac.report import build_report

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
HOLD = {"before": [{"id": "8", "action": "place", "part": "low"}, {"id": "8b", "action": "hold", "part": "low", "for_holes": ["b"]}],
        "insert": {"aligned_by": "8b"}}


def edit(root, change):
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


def agreed(root, by="某人"):
    (root / req.NAME).write_text(json.dumps(req.accept(load(root), by)), encoding="utf-8")
    return root


def base(root):
    """The baseline block, without running a check."""
    r = build_report(load(root), [], None)
    return r["baseline"], r


def remodel(root, name, shape):
    """Another model for a part, and its fingerprint in the description: without that nobody would read it."""
    bd.export_step(shape, str(root / f"{name}.step"))
    return edit(root, lambda d: d["parts"][name].update(sha256=hashlib.sha256((root / f"{name}.step").read_bytes()).hexdigest()))


@pytest.fixture
def root(tmp_path):
    return agreed(build(tmp_path / "p", PARTS, HOLES, **HOLD))


def test_without_a_baseline_the_result_is_only_for_a_look(tmp_path):
    b, r = base(build(tmp_path, PARTS, HOLES))
    assert b == {"status": "none", "fingerprint": None, "accepted_by": None, "accepted_at": None, "changes": []}
    assert "基准未确认" in r["verdict"]["why_not_pass"] and r["fingerprints"]["baseline"] is None


def test_agreed_requirements_are_locked(root):
    b, r = base(root)
    assert b["status"] == "locked" and not b["changes"] and b["fingerprint"] == r["fingerprints"]["requirements"] == r["fingerprints"]["baseline"]
    assert r["verdict"]["first_line"].endswith("确认的基准查的") and "按 某人 20" in r["verdict"]["first_line"] and not any("基准" in w for w in r["verdict"]["why_not_pass"])


def test_every_reference_of_an_item_is_one_of_the_requirements(tmp_path):
    r = check_assembly(VARIANTS["original"](tmp_path / "p"), images=False)
    asked = r["requirements"]["entries"]
    assert all(d in asked for i in r["items"] for d in i["depends_on"])
    assert len(json.dumps(asked, ensure_ascii=False)) < 5000


def hole_b(d):
    return next(h for h in d["holes"] if h["id"] == "b")


def step(d, n):
    return next(s for s in d["steps"] if s["id"] == n)


@pytest.mark.parametrize("change, refs", [
    (lambda d: hole_b(d).update(fit="tight"), {"holes.b"}),
    (lambda d: hole_b(d)["diameter"].update(source="measured"), {"holes.b"}),
    (lambda d: hole_b(d)["diameter"].update(range=[2.1, 2.3]), {"holes.b"}),
    (lambda d: step(d, "8").update(secured_by="glue"), {"steps.8", "parts.low", "before.8b", "before.9"}),
    (lambda d: d["standard_parts"]["pin"]["diameter"].update(source="measured"), {"standard_parts.pin"}),
    (lambda d: d["standard_parts"]["pin"]["length"].update(range=[11.9, 12]), {"standard_parts.pin"}),
    (lambda d: d["tools"]["rod"]["reach"].update(value=90), {"tools.rod"}),
    (lambda d: d.update(fit_rules={"slip_max_clearance": 0.6}), {"limits"}),
    (lambda d: step(d, "9").update(removal_tool=None) or step(d, "9").pop("removal_tool"), {"steps.9"}),
    (lambda d: step(d, "9").update(approach_mm=3), {"steps.9"}),
    (lambda d: hole_b(d).update(to=[0, 0, 0.5]), {"holes.b"}),       # only a piece of the bore
    (lambda d: hole_b(d).update({"from": [0, 0, 2.5]}), {"holes.b"}),
    (lambda d: hole_b(d).update(purpose="x"), {"holes.b"}),
    (lambda d: hole_b(d).update(diameter={"value": 2.3, "source": "measured"}), {"holes.b"}),
    (lambda d: d["parts"]["low"].update(kind="bought"), {"parts.low"}),
    (lambda d: d["parts"]["low"].update(file="low2.step"), {"parts.low"}),
    (lambda d: d["standard_parts"].update(other=d["standard_parts"]["pin"]) or d["parts"]["pin"].update(spec="other"), {"standard_parts.other", "parts.pin"}),
    (lambda d: step(d, "9").pop("aligned_by"), {"steps.9"}),
    (lambda d: step(d, "8b").update(for_holes=["b", "b2"]) or d["holes"].append({**hole_b(d), "id": "b2"}), {"steps.8b", "holes.b2"}),
    (lambda d: step(d, "9").update(through=["b"]), {"steps.9"}),
    (lambda d: step(d, "9")["axis"].update(dir=[0, 0.001, -1]), {"steps.9"}),
])
def test_each_way_to_ask_for_less_is_seen(root, change, refs):
    b, r = base(edit(root, change))
    assert b["status"] == "changed" and {c["ref"] for c in b["changes"]} == refs
    assert r["verdict"]["whole"] == UNCHECKED and f"有 {len(refs)} 处不同" in r["verdict"]["first_line"]


@pytest.mark.parametrize("change", [
    lambda d: hole_b(d).update(to=[0, 0, 0.02]),
    lambda d: hole_b(d).update(label="another name"),
    lambda d: hole_b(d)["diameter"].update(value=2.3),              # the checks hold it against the model
    lambda d: d["parts"]["low"].update(label="x"),
    lambda d: d.update(name="y", notes=["z"]),
    lambda d: step(d, "9").update(title="t", note="n", approach_mm=10.0),
    lambda d: d["standard_parts"]["pin"].update(diameter={"value": 2, "source": "drawing", "note": "n"}),
    lambda d: d.update(fit_rules={"slip_max_clearance": 0.4}),       # what it is anyway
])
def test_what_the_models_or_a_reader_decide_is_not_a_requirement(root, change):
    assert base(edit(root, change))[0]["status"] == "locked"


def test_which_bore_of_a_part_is_meant_is_a_requirement(tmp_path):
    """Two bores on one axis in one part, and the pin only comes to the first."""
    low = plate(0, 3) + plate(-8, -5) + box(-10, -8, -10, 10, -5, 0)
    root = agreed(build(tmp_path, {"top": plate(7, 10), "low": low}, [*HOLES, hole("c", "low", -5, -8)]))
    before = check_assembly(root, images=False)
    assert before["overall"] == FAIL and [before["requirements"]["entries"][f"holes.{h}"]["bore"] for h in "abc"] == [1, 1, 2]
    after = check_assembly(edit(root, lambda d: d["holes"][2].update({"from": [0, 0, 2.99], "to": [0, 0, 0]})), images=False)
    assert after["baseline"]["status"] == "changed" and [c["ref"] for c in after["baseline"]["changes"]] == ["holes.c"]
    holes = next(i for i in after["items"] if i["id"] == "9.holes")
    assert holes["status"] == FAIL and "同一段孔" in holes["summary"]


@pytest.mark.parametrize("low, ends", [
    (plate(0, 3), ["open", "open"]), (plate(0, 3) + box(-2, 2, -2, 2, -1, 0), ["open", "closed"]), (plate(-2, 3), ["open", "goes_on"])])
def test_ends_of_a_hole(tmp_path, low, ends):
    assert req.requirements(load(build(tmp_path, {**PARTS, "low": low}, HOLES)))["holes.b"]["ends"] == ends


TWO = plate(0, 3) + plate(-8, -5) + box(-10, -8, -10, 10, -5, 0)       # two bores on one axis, the pin only comes to the upper one


@pytest.mark.parametrize("low, pin, then, now, unreadable", [
    (TWO, None, ([0, 0, -5], [0, 0, -8]), ([0, 0, 3], [0.01, 0, 0]), False),            # the new line is a little slanted
    (TWO, None, ([0, 0, -5], [0, 0, -8]), ([0, 0, 3], [0.049, 0, 0]), False),
    (TWO, None, ([0, 0, -5], [0, 0, -8]), ([0, 0, 3], [0, 0, 0]), True),                # the part could not be read when it was agreed on
    (TWO, None, ([0, 0, -1], [0, 0, -4]), ([0, 0, 3], [0, 0, 0]), False),               # there was no bore then
    (plate(-4, 3), cyl(1, 1, 12), ([0, 0, 0], [0, 0, -2]), ([0, 0, 2.5], [0, 0, 1.5]), False),      # another piece of a long one
    (TWO, None, ([0.06, 0, -5], [0.02, 0, -8]), ([0.06, 0, 3], [0.02, 0, 0]), False),   # beside the bore at one end, both times
    (TWO, None, ([0.2, 0, -5], [0.2, 0, -8]), ([0.07, 0, 3], [0.02, 0, 0]), False),
    (TWO, None, ([0, 0, -1], [0, 0, -4]), ([0.07, 0, 3], [0.02, 0, 0]), False),         # there was none, and now it is written beside it
    (TWO, None, ([0, 0, 3], [0, 0, -8]), ([0, 0, 3], [0, 0, 0]), False),                # both bores in one, and now only the first
])
def test_easier_hole_is_not_what_was_agreed_on(tmp_path, low, pin, then, now, unreadable):
    root = build(tmp_path, {"top": plate(7, 10), "low": low}, [HOLES[0], hole("c", "low", 0, -1)], pin=pin)
    edit(root, lambda d: d["holes"][1].update({"from": then[0], "to": then[1]}))
    if unreadable:
        (root / "low.step").rename(root / "away")
    agreed(root)
    assert base(root)[0]["status"] == "locked"
    if unreadable:
        (root / "away").rename(root / "low.step")
    assert check_assembly(root, images=False)["overall"] == FAIL
    r = check_assembly(edit(root, lambda d: d["holes"][1].update({"from": now[0], "to": now[1]})), images=False)
    assert "holes.c" in [c["ref"] for c in r["baseline"]["changes"]]


SIDE = plate(0, 3) - cyl(1.1, -1, 4, x=5)                                       # two bores beside each other
OFF = plate(0, 3) + plate(-8, -5, x=0.3) + box(-10, -8, -10, 10, -5, 0)         # one above the other, 0.3 apart
NEAR = plate(0, 3, x=-0.04) + plate(-8, -5, x=0.04) + box(-10, -8, -10, 10, -5, 0)      # the pin half way between
SQUARE = plate(0, 3) + box(-10, 10, -10, 10, -4, 0) - box(-1.1, 1.1, -1.1, 1.1, -5, 0)      # round, then square


@pytest.mark.parametrize("low, then, now", [
    (SIDE, ([5, 0, 3], [5, 0, 0]), ([0, 0, 3], [0, 0, 0])), (SIDE, ([5, 0, 3], [5, 0, 0]), ([0.04, 0, 3], [0, 0, 0])),
    (OFF, ([0.3, 0, -5], [0.3, 0, -8]), ([0, 0, 3], [0, 0, 0])), (OFF, ([0, 0, 3], [0, 0, -8]), ([0, 0, 3], [0, 0, 0])),
    (NEAR, ([0.04, 0, -5], [0.04, 0, -8]), ([-0.04, 0, 3], [-0.04, 0, 0])), (NEAR, ([0.09, 0, -5], [0.09, 0, -8]), ([-0.09, 0, 3], [-0.09, 0, 0])),
    (SQUARE, ([0, 0, 3], [0, 0, -4]), ([0, 0, 3], [0, 0, 0])),
])
def test_hole_on_another_axis_is_not_what_was_agreed_on(tmp_path, low, then, now):
    root = agreed(edit(build(tmp_path, {"top": plate(7, 10), "low": low}, [HOLES[0], hole("c", "low", 0, -1)]),
                       lambda d: d["holes"][1].update({"from": then[0], "to": then[1]})))
    r = check_assembly(root, images=False)
    assert r["baseline"]["status"] == "locked" and r["overall"] == FAIL
    assert base(edit(root, lambda d: d["holes"][1].update({"from": now[0], "to": now[1]})))[0]["status"] == "changed"


def test_holes_and_pin_may_move_together(root):
    for n in ("top", "low", "pin"):
        remodel(root, n, bd.Pos(5, 0, 0) * bd.import_step(str(root / f"{n}.step")))

    def move(d):
        step(d, "9")["axis"]["point"][0] += 5
        for h in d["holes"]:
            h["from"][0] += 5
            h["to"][0] += 5
    assert base(edit(root, move))[0]["status"] == "locked"


def test_hole_of_two_pins_is_beside_the_one_that_moved(root):
    def second(d):
        bd.export_step(cyl(1.0, 20, 32), str(root / "other.step"))
        d["parts"]["other"] = {"file": "other.step", "spec": "pin"}
        d["steps"].append({**step(d, "9"), "id": "10", "part": "other"})
    agreed(edit(root, second))
    assert base(root)[0]["status"] == "locked"
    b, _ = base(edit(root, lambda d: step(d, "10")["axis"].update(point=[1, 0, 10])))
    assert [c["ref"] for c in b["changes"]] == ["steps.10"] and set(b["changes"][0]["after"]["off_axis"].values()) == {1.0}


def test_example_holes_are_all_made_out():
    asked = req.requirements(load("fixtures/walle_step14"))
    assert [(v["bore"], v["at"]) for k, v in asked.items() if k.startswith("holes.")] == [(1, None), (1, None), (2, None)]


def test_chamfer_at_the_mouth_is_not_another_hole(root):
    low = plate(0, 3) - bd.Pos(0, 0, 2.75) * bd.Cone(1.1, 1.6, 0.5) - bd.Pos(0, 0, 0.25) * bd.Cone(1.6, 1.1, 0.5)
    remodel(root, "low", low)
    assert load(root).parts["low"].usable and base(root)[0]["status"] == "locked" and req.requirements(load(root))["holes.b"]["beyond"] == [0.0, 0.0]


@pytest.mark.parametrize("top", [.5, .3, .1])
def test_plug_in_the_chamfer_is_seen_when_the_hole_is_said_without_it(tmp_path, top):
    low = plate(0, 3) - bd.Pos(0, 0, .25) * bd.Cone(1.6, 1.1, .5)
    root = build(tmp_path, {"top": plate(7, 10), "low": low}, [HOLES[0], hole("b", "low", 3, .5)], pin=cyl(1, .6, 12))
    said = req.requirements(load(root))
    assert said["holes.b"]["ends"] == ["open", "goes_on"]
    remodel(root, "low", low + cyl(.5, -2, top) + box(-3, 3, -3, 3, -3, -2))
    assert req.differences(said, req.requirements(load(root))) and req.requirements(load(root))["holes.b"]["ends"] == ["open", "closed"]


def test_plug_under_a_hole_is_seen_next_to_another_bore(tmp_path):
    parts = {"top": plate(7, 10), "low": OFF}
    root = agreed(build(tmp_path, parts, HOLES))
    remodel(root, "low", OFF + box(-2, 2, -2, 2, -1, 0))
    b, _ = base(root)
    assert [(c["ref"], c["before"]["ends"], c["after"]["ends"]) for c in b["changes"]] == [("holes.b", ["open", "open"], ["open", "closed"])]


def test_place_without_a_bore_is_agreed_on_as_it_is_written(root):
    agreed(edit(root, lambda d: hole_b(d).update({"from": [5, 0, 3], "to": [5, 0, 0]})))
    b = req.requirements(load(root))["holes.b"]
    assert (b["bore"], b["at"]) == (0, [[5.0, 0.0, 3.0], [5.0, 0.0, 0.0]]) and base(root)[0]["status"] == "locked"
    assert base(edit(root, lambda d: hole_b(d).update({"from": [5.01, 0, 3], "to": [5, 0, 0]})))[0]["status"] == "changed"


def test_line_a_little_off_the_bore_is_the_same_bore(root):
    assert base(edit(root, lambda d: hole_b(d).update({"from": [0.01, 0, 3], "to": [0, 0.02, 0]})))[0]["status"] == "locked"


def test_what_is_in_the_way_above_a_hole_is_seen_however_the_hole_is_declared(tmp_path):
    roof = box(-3, 3, -3, 3, 42, 44)             # only a pin that starts above the real mouth, 15, meets it
    parts, axis = {"top": plate(7, 15), "low": plate(0, 3), "roof": roof}, {"axis": {"point": [0, 0, 15], "dir": [0, 0, -1]}, "approach_mm": 20}
    for n, z in (("whole", 15), ("piece", 8)):
        r = check_assembly(build(tmp_path / n, parts, [hole("a", "top", z, 7), hole("b", "low", 3, 0)], insert=axis), images=False)
        assert next(i for i in r["items"] if i["id"] == "9.path")["status"] == FAIL


def test_bought_part_may_not_be_swapped(root):
    edit(root, lambda d: d["parts"]["top"].update(kind="bought"))
    agreed(root)
    bd.export_step(plate(7, 10, half=9), str(root / "top.step"))
    edit(root, lambda d: d["parts"]["top"].update(sha256=hashlib.sha256((root / "top.step").read_bytes()).hexdigest()))
    assert [c["ref"] for c in base(root)[0]["changes"]] == ["parts.top"]


def test_part_that_cannot_be_read_is_not_another_requirement(root):
    (root / "low.step").unlink()
    assert base(root)[0]["status"] == "locked"


def test_numbers_with_many_digits_are_still_the_same_afterwards(root):
    edit(root, lambda d: d["standard_parts"]["pin"]["length"].update(value=12.0000001, range=[12 - 0.1, 12.3 - 0.2]))
    assert base(agreed(root))[0]["status"] == "locked"


def test_another_model_is_not_another_requirement(root):
    remodel(root, "low", plate(0, 3, 2.3))
    assert base(root)[0]["status"] == "locked"


def test_order_of_the_steps_is_a_requirement(tmp_path):
    """The same steps in another order: a part that is only later said to be fixed would count as fixed for the hold."""
    frame = plate(0, 3, 21)
    root = agreed(build(tmp_path, {**PARTS, "frame": frame}, HOLES, before=[{"id": "5", "action": "place", "part": "frame"}, *HOLD["before"]],
                        insert=HOLD["insert"], after=[{"id": "20", "action": "state", "installed": ["frame"]}]))

    def move(d):
        d["steps"].insert(2, d["steps"].pop())
    b, _ = base(edit(root, move))
    assert {c["ref"] for c in b["changes"]} == {"before.8", "before.8b", "before.9"}
    assert next(c for c in b["changes"] if c["ref"] == "before.8b")["before"]["frame"] == "loose"


def test_step_that_was_dropped_stays_in_the_count(tmp_path):
    root = build(tmp_path, {**PARTS, "x": cyl(1, 20, 21)}, HOLES, after=[{"id": "10", "action": "place", "part": "x"}])
    edit(root, lambda d: d.update(schema="pac.assembly/2", plan=[{"id": n, "name": n} for n in ("1", "9", "10")]))
    agreed(root)

    def drop(d):
        d["plan"].pop()
        d["steps"].pop()
        d["steps"][0]["installed"].append("x")
    b, r = base(edit(root, drop))
    assert {c["ref"]: c["kind"] for c in b["changes"]} == {
        "plan": "modified", "steps.1": "modified", "parts.x": "modified", "before.9": "modified", "steps.10": "removed", "before.10": "removed"}
    assert [(s["id"], s["reason"]) for s in r["plan"]["steps"]][-1] == ("10", "基准里有，这次的说明里没有") and r["coverage"]["total_steps"] == 3


@pytest.mark.parametrize("spoil", [
    lambda t: t.replace('"slip"', '"tight"', 1), lambda t: t[:-5], lambda t: "[]", lambda t: t.replace("pac.baseline/1", "pac.baseline/9"),
    lambda t: t.replace('"accepted_by": "', '"accepted_by": "", "x": "'), lambda t: t.replace('"note": ""', '"note": "", "note": "1"'),
    lambda t: "[" * 100_000,
    lambda t: json.dumps((d := json.loads(t)) | {"requirements": (q := {**d["requirements"], "plan": [["x"]]}), "fingerprint": req.fingerprint(q)}),
    lambda t: json.dumps((d := json.loads(t)) | {"requirements": (q := {**d["requirements"], "limits": json.loads("[" * 300 + "]" * 300)}), "fingerprint": req.fingerprint(q)}),
])
def test_baseline_that_was_changed_by_hand_counts_as_none(root, spoil):
    f = root / req.NAME
    text = json.dumps(json.loads(f.read_text(encoding="utf-8")), ensure_ascii=False)
    assert spoil(text) != text
    f.write_text(spoil(text), encoding="utf-8")
    b, r = base(root)
    assert b["status"] == "invalid" and b["fingerprint"] is None and "基准文件坏了或被改过" in r["verdict"]["why_not_pass"]


def test_baseline_changes_no_item(tmp_path):
    root = VARIANTS["original"](tmp_path / "p")
    before = check_assembly(root, images=False)
    after = check_assembly(agreed(root), images=False)
    assert before["items"] == after["items"] and before["report_id"] != after["report_id"]
    assert after["overall"] == FAIL and after["baseline"]["status"] == "locked"
    assert PASS not in (after["verdict"]["whole"], before["verdict"]["whole"])


def terminal(monkeypatch, *answers):
    said = iter(answers)
    monkeypatch.setattr(sys, "stdin", type("T", (), {"isatty": lambda self: True})())
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)

    def ask(_):
        try:
            return next(said)
        except StopIteration:
            raise EOFError from None
    monkeypatch.setattr("builtins.input", ask)


def test_only_a_person_at_a_terminal_can_agree(tmp_path, monkeypatch, capsys):
    root = build(tmp_path, PARTS, HOLES)
    accept = ["baseline", "accept", str(root)]
    assert main([*accept, "--by", "x"]) == 3 and "人在终端" in capsys.readouterr().err
    for answers in ((), ("",), ("某人",), ("某人", ""), ("某人", "no")):
        terminal(monkeypatch, *answers)
        assert main(accept) == 3 and not (root / req.NAME).exists()
    terminal(monkeypatch, "某人", "yes")
    assert main(accept) == 0 and base(root)[0] | {"accepted_at": 0, "fingerprint": 0} == {
        "status": "locked", "fingerprint": 0, "accepted_by": "某人", "accepted_at": 0, "changes": []}
    capsys.readouterr()
    (root / req.NAME).rename(root / "kept")
    (root / req.NAME).mkdir()                       # cannot be written
    terminal(monkeypatch, "某人", "yes")
    assert main(accept) == 3 and "Traceback" not in capsys.readouterr().err
    (root / req.NAME).rmdir()
    (root / "kept").rename(root / req.NAME)
    assert main(["baseline", "show", str(root)]) == 0 and "相同" in capsys.readouterr().out
    edit(root, lambda d: hole_b(d).update(fit="tight"))
    assert main(["baseline", "show", str(root)]) == 0
    text = capsys.readouterr().out
    assert "有 1 处不同" in text and "fit slip" in text and "fit tight" in text and "holes.a" not in text
