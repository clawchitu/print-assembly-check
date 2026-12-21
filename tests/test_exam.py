"""The exam: ten real problems of a robot arm, before and after most of them were solved.

What is expected (exam/walle_arm.expected.json) was measured on the CAD model by scripts that do not use this engine.
A problem the engine cannot see yet is an expected failure; the change that teaches it takes it out of NOT_YET.
"""
import json
from functools import lru_cache
from pathlib import Path

import pytest

from pac.core import UNCHECKED
from pac.engine import run_checks
from pac.package import load
from pac.report import build_report

HERE = Path(__file__).resolve().parent
EXAM = json.loads((HERE / "exam" / "walle_arm.expected.json").read_text(encoding="utf-8"))
NOT_YET = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10}


@lru_cache
def arm(version):
    return load(HERE.parent / "fixtures" / f"walle_arm_{version}")


@lru_cache
def checked(version, step):
    return {i.id: i for i in run_checks(arm(version), step)}


def at(details, path):
    for k in path.split("."):
        details = details[k]
    return details


@pytest.mark.parametrize("version", ["old", "new"])
@pytest.mark.parametrize("problem", [pytest.param(p, id=str(p["n"]), marks=[pytest.mark.xfail(strict=True, raises=(KeyError, AssertionError))] if p["n"] in NOT_YET else [])
                                     for p in EXAM["problems"]])
def test_problem(problem, version):
    steps = problem["step"][version]
    items = {k: v for s in (steps if isinstance(steps, list) else [steps]) for k, v in checked(version, s).items()}
    for want in problem[version]:
        assert {n: items[n].status for n in want["items"]} == dict.fromkeys(want["items"], want["status"])
        if "number" in want:
            found = min(at(items[n].details, want["number"]) for n in want["items"])
            if "at_least" in want:
                assert found >= want["at_least"] - EXAM["tolerance_mm"]
            else:
                assert found == pytest.approx(want["min"], abs=want.get("tolerance", EXAM["tolerance_mm"]))


def _written(version):
    return json.loads((HERE.parent / "fixtures" / f"walle_arm_{version}" / "assembly.json").read_text(encoding="utf-8"))


def test_both_versions_are_described_alike():
    """What may differ: positions, washers, the order of the steps, and what was known of the small horn. Not how much is
    declared: one version must not pass because more was said about it."""
    old, new = _written("old"), _written("new")
    for k in ("schema", "units", "fit_rules", "rules", "tools", "gears", "frame"):
        a, b = (json.loads(json.dumps(d[k])) for d in (old, new))
        if k == "gears":
            a[0]["a"].pop("axis"), b[0]["a"].pop("axis")
        assert a == b, k
    a, b = ({s["id"]: s for s in d["stackups"]} for d in (old, new))
    assert a.keys() == b.keys() and [k for k in a if a[k] != b[k]] == ["sc09_horn_top"]
    a, b = ({h["id"]: h for h in d["holes"]} for d in (old, new))
    assert b.keys() - a.keys() == {"horn_gr.h4", "link_a_r.horn2"} and not a.keys() - b.keys()          # one more screw in that link
    assert all(a[k][f] == b[k][f] for k in a for f in ("part", "fit") if f in a[k]) and all(a[k].get("modelled") == b[k].get("modelled") for k in a if k != "horn_gr.h2")
    same = [{s["title"]: s for s in d["steps"]} for d in (old, new)]
    for k in same[0].keys() & same[1].keys():
        assert all(same[0][k].get(f) == same[1][k].get(f) for f in ("through", "located_by", "path", "aligned_by", "removal_tool", "mode", "port")), k
    declared = [sorted((s["located_by"], s.get("part") or s.get("sub")) for s in d["steps"] if "located_by" in s) for d in (old, new)]
    assert declared[0] == declared[1]
    assert {n: p.get("model") for n, p in old["parts"].items() if "model" in p} == {n: p["model"] for n, p in new["parts"].items() if "model" in p}


    assert all(a[k]["diameter"]["source"] == b[k]["diameter"]["source"] for k in a.keys() & b.keys() if isinstance(a[k]["diameter"], dict) and isinstance(b[k]["diameter"], dict))
    assert [k for k in old["standard_parts"].keys() & new["standard_parts"].keys() if old["standard_parts"][k] != new["standard_parts"][k]] == ["m2x4_pan"]      # its head was measured in between
    assert all(same[0][k].get("tool") == same[1][k].get("tool") for k in same[0].keys() & same[1].keys())


@pytest.mark.parametrize("version", ["old", "new"])
def test_every_question_is_about_an_action_that_is_there(version):
    """A slip in an id would be an expected failure for ever."""
    there = {s.id for s in arm(version).steps} | {f"gear.{g['id']}" for g in arm(version).data["gears"]} | {f"stackup.{s['id']}" for s in arm(version).data["stackups"]}
    asked = {n if n.startswith("stackup.") else n.rpartition(".")[0] for p in EXAM["problems"] for want in p[version] for n in want["items"]}
    assert asked <= there
    assert {n.rpartition(".")[2] for p in EXAM["problems"] for want in p[version] for n in want["items"]} == {
        "locating", "entry", "press", "removal", "overrun", "head", "passage", "mesh", "float", "plug", "sc09_horn_top", "path"}


@pytest.mark.parametrize("version", ["old", "new"])
def test_what_is_not_found_yet_is_unchecked_and_not_judged_wrong(version):
    """Until a question is answered, its items are missing or unchecked, never the opposite of the answer."""
    for p in EXAM["problems"]:
        steps = p["step"][version]
        items = {k: v for s in (steps if isinstance(steps, list) else [steps]) for k, v in checked(version, s).items()}          # None: all of them
        for want in p[version]:
            assert {items[n].status for n in want["items"] if n in items} <= {want["status"], UNCHECKED}, p["n"]


@pytest.mark.parametrize("version", ["old", "new"])
def test_whole_arm_can_be_read_and_nothing_passes_unseen(version):
    pkg = arm(version)
    assert all(p.usable for p in pkg.parts.values()) and len(pkg.plan) == 28
    assert set(pkg.later) == {s.id for s in pkg.steps if s.action != "state"}          # the first change that checks one says which are left
    items = run_checks(pkg, None)
    assert {i.status for i in items} == {UNCHECKED}
    r = build_report(pkg, items, None)
    assert r["verdict"]["whole"] == UNCHECKED and "gears" in " ".join(r["verdict"]["why_not_pass"])
