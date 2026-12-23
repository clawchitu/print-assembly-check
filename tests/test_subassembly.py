"""Parts put together in several places on the bench, and joined later."""
import json

import pytest
from synth import box, build, cyl, hole, plate

from pac import requirements as req
from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import run_checks
from pac.locating import Session
from pac.package import PackageError, load
from pac.report import build_report

PARTS = {"top": plate(7, 10), "low": plate(0, 3), "lid": box(-3, 3, -3, 3, 14, 16), "knob": box(-3, 3, -3, 3, 16, 18)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
JOIN = {"id": "10", "action": "join", "sub": "cap", "in": "main"}


def benches(root, change=lambda d: None, join=JOIN):
    """Two plates and a pin in one place, a lid with its knob right above the pin in another."""
    build(root, PARTS, HOLES, installed=["top", "low"])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["steps"] = [{"id": "2", "action": "state", "in": "cap", "installed": ["lid"]},
                  {"id": "3", "action": "place", "in": "cap", "part": "knob", "secured_by": "glue"}, *d["steps"], *([dict(join)] if join else [])]
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


def step(d, sid):
    return next(s for s in d["steps"] if s["id"] == sid)


def results(root):
    return {i.id: i.status for i in run_checks(load(root))}


def test_what_lies_elsewhere_is_not_in_the_way(tmp_path):
    pkg = load(benches(tmp_path / "a"))
    assert (pkg.installed_before("9"), pkg.installed_before("3"), pkg.installed_before("10")) == (["top", "low"], ["lid"], ["top", "low", "pin"])
    assert pkg.installed_at_end() == ["top", "low", "pin", "lid", "knob"]
    r = results(tmp_path / "a")
    assert r["9.path"] == r["10.final_clear"] == PASS and r["10.path"] == UNCHECKED
    before = benches(tmp_path / "b", lambda d: d["steps"].insert(3, d["steps"].pop()))          # joined first, then the pin
    assert [s.id for s in load(before).steps] == ["2", "3", "1", "10", "9"] and results(before)["9.path"] == FAIL


def test_part_that_cannot_be_read_only_stops_its_own_bench(tmp_path):
    (benches(tmp_path) / "lid.step").unlink()
    r = results(tmp_path)
    assert r["3.final_clear"] == UNCHECKED and r["9.path"] == PASS


def _more(d, **screw):
    d["steps"].append({"id": "12", "action": "hold", "part": "low", "for_holes": ["b"]})


@pytest.mark.parametrize("join, how", [({}, "loose"), ({"secured_by": "screws"}, "fixed")])
def test_what_is_joined_is_only_fixed_when_that_is_said(tmp_path, join, how):
    pkg = load(benches(tmp_path, _more, {**JOIN, **join}))
    now = req.requirements(pkg)["before.12"]
    assert (now["lid"], now["knob"], now["low"]) == (how, how, "fixed")
    assert not Session(pkg).not_fixed("3")                      # on its own bench it stands firm


def test_pin_through_one_part_ties_all_that_is_firm_with_it(tmp_path):
    """The two plates stand on a bench of their own; the pin goes in after they were joined to the lid."""
    def change(d):
        step(d, "1")["in"] = "plates"
        step(d, "9")["in"] = "cap"
        d["steps"].insert(3, {"id": "8", "action": "join", "sub": "plates", "in": "cap"})
        _more(d)
        step(d, "12")["in"] = "cap"
    pkg = load(benches(tmp_path, change, None))
    asked = req.requirements(pkg)
    assert asked["before.9"] == {"lid": "fixed", "knob": "fixed", "top": "loose", "low": "loose"}
    assert asked["before.12"]["pin"] == "loose"                 # it ties the plates to each other, not to the lid


def test_where_a_step_works_is_a_requirement(tmp_path):
    before = req.requirements(load(benches(tmp_path / "a")))
    changed = req.differences(before, req.requirements(load(benches(tmp_path / "b", lambda d: d["steps"].insert(3, d["steps"].pop())))))
    assert {"before.9", "before.10"} == {c["ref"] for c in changed}
    renamed = req.requirements(load(benches(tmp_path / "c", lambda d: [s.update({k: "hat"}) for s in d["steps"] for k in ("in", "sub") if s.get(k) == "cap"])))
    assert {c["ref"] for c in req.differences(before, renamed)} == {"steps.2", "steps.3", "steps.10"}


def test_first_part_of_every_bench_may_just_lie_there(tmp_path):
    pkg = load(benches(tmp_path))
    assert "有 2 个件只写了装完的状态，怎么装上的没查" in build_report(pkg, [], None)["verdict"]["why_not_pass"]          # top and low, not the lid


@pytest.mark.parametrize("change, match", [
    (lambda d: d["steps"].pop(), "cap and main are never joined"),
    (lambda d: step(d, "10").update(sub="hat"), "'hat' is nothing that was put together before"),
    (lambda d: step(d, "10").pop("sub"), "None is nothing that was put together"),
    (lambda d: step(d, "10").update(sub="main"), "joins 'main' to 'main'"),
    (lambda d: step(d, "10").update({"in": "table"}), "'table', which has no parts"),
    (lambda d: d["steps"].append({"id": "11", "action": "state", "in": "cap", "installed": ["knob"]}), "'cap' was joined to another one before"),
    (lambda d: step(d, "1").update(installed=["top", "low", "lid"]), "'lid' is already installed"),
    (lambda d: step(d, "9").update({"in": "cap"}), "not installed yet"),
    (lambda d: step(d, "3").update({"in": ["cap"]}), "id may only have"),
    (lambda d: d.update(schema="pac.assembly/1"), "unknown field 'in'"),
])
def test_benches_that_contradict_each_other_are_refused(tmp_path, change, match):
    with pytest.raises(PackageError, match=match):
        load(benches(tmp_path, change))


@pytest.mark.parametrize("secured, again, want", [(None, False, UNCHECKED), ("glue", False, UNCHECKED), (None, True, FAIL)])
@pytest.mark.usefixtures("alone")
def test_hold_from_before_the_whole_thing_was_moved(tmp_path, secured, again, want):
    """The frame keeps the plate in place, but on a bench of its own: joined without being fixed, all of it can move."""
    frame = box(-12, 12, -12, 12, -1, 5) - box(-10.05, 10.05, -10.05, 10.05, -2, 6)
    build(tmp_path, {**PARTS, "low": plate(0, 3, 2.5), "frame": frame}, [HOLES[0], hole("b", "low", 3, 0, 2.5)], installed=["top"])
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    for n in ("lid", "knob"):
        del d["parts"][n]
    pin = d["steps"][-1] | {"aligned_by": "7" if again else "4"}
    d["steps"] = [{"id": "2", "action": "state", "in": "cap", "installed": ["frame"]}, {"id": "3", "action": "place", "in": "cap", "part": "low"},
                  {"id": "4", "action": "hold", "in": "cap", "part": "low", "for_holes": ["b"]}, {"id": "5", "action": "state", "installed": ["top"]},
                  {"id": "6", "action": "join", "sub": "cap", **({"secured_by": secured} if secured else {})},
                  *([{"id": "7", "action": "hold", "part": "low", "for_holes": ["b"]}] if again else []), pin]
    f.write_text(json.dumps(d), encoding="utf-8")
    r = {i.id: i for i in run_checks(load(tmp_path))}
    assert r["9.entry"].status == want and r["7.locating" if again else "4.locating"].status == want, r["9.entry"].summary
