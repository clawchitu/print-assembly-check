"""The exam: ten real problems of a robot arm, before and after most of them were solved.

What is expected (exam/walle_arm.expected.json) was measured on the CAD model by scripts that do not use this engine.
A problem the engine cannot see yet is an expected failure; the change that teaches it takes it out of NOT_YET.
"""
import json
import pickle
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path

import pytest

from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import run_checks, select_steps
from pac.package import load

HERE = Path(__file__).resolve().parent
EXAM = json.loads((HERE / "exam" / "walle_arm.expected.json").read_text(encoding="utf-8"))
NOT_YET = {5, 6, 7, 8, 9, 10}


@lru_cache
def arm(version):
    return load(HERE.parent / "fixtures" / f"walle_arm_{version}")


@pytest.fixture(scope="session")
def checked(tmp_path_factory, worker_id):
    """The items of one step. The tests that run side by side ask for the same ones: each action is checked once in a
    run of the tests, by whoever comes to it first, and handed on in a file."""
    shared = tmp_path_factory.getbasetemp() if worker_id == "master" else tmp_path_factory.getbasetemp().parent
    known = {}

    def check(version, action, done):
        part = shared / f"exam-{version}-{action}.{worker_id}"
        part.write_bytes(pickle.dumps(run_checks(arm(version), action)))
        part.replace(done)

    def items(version, step):
        if (version, step) not in known:
            files = {s.id: shared / f"exam-{version}-{s.id}.pickle" for s in select_steps(arm(version), step)}
            for action, done in files.items():
                try:
                    done.with_suffix(".taken").mkdir()
                except FileExistsError:
                    continue
                check(version, action, done)
            until = time.monotonic() + 300
            for action, done in files.items():
                while not done.exists() and time.monotonic() < until:
                    time.sleep(0.05)
                if not done.exists():               # whoever took it broke off: look for ourselves
                    check(version, action, done)
            known[version, step] = {i.id: i for done in files.values() for i in pickle.loads(done.read_bytes())}
        return known[version, step]
    return items


def at(details, path):
    for k in path.split("."):
        details = details[k]
    return details


@pytest.mark.parametrize("version", ["old", "new"])
@pytest.mark.parametrize("problem", [pytest.param(p, id=str(p["n"]), marks=[pytest.mark.xfail(strict=True, raises=(KeyError, AssertionError))] if p["n"] in NOT_YET else [])
                                     for p in EXAM["problems"]])
def test_problem(checked, problem, version):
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
def test_what_is_not_found_yet_is_unchecked_and_not_judged_wrong(checked, version):
    """Until a question is answered, its items are missing or unchecked, never the opposite of the answer."""
    for p in EXAM["problems"]:
        steps = p["step"][version]
        items = {k: v for s in (steps if isinstance(steps, list) else [steps]) for k, v in checked(version, s).items()}          # None: all of them
        for want in p[version]:
            assert {items[n].status for n in want["items"] if n in items} <= {want["status"], UNCHECKED}, p["n"]


PLACES = {"old": "2b 2d 3b 5a 6a 7a 8a 9a 10a 11b 12a 13a 14a 15a 15d 16a 16f 18a 19a 20b 21b 22a 24a 25a 26a 26b 26c 27a 27c",
          "new": "2b 2d 3b 5a 6a 7a 8a 9a 10a 11b 12a 13a 14a 15a 15d 16a 16f 18a 19a 20b 21b 22a 23a 24a 26a 27a 27c"}      # left: how parts and sub-assemblies go in


@pytest.mark.parametrize("version", ["old", "new"])
def test_what_is_not_looked_at_yet_is_known(version):
    pkg = arm(version)
    assert all(p.usable for p in pkg.parts.values()) and len(pkg.plan) == 28
    assert " ".join(pkg.later) == PLACES[version]


def test_whole_arm_in_one_go(tmp_path):
    """From the command line, in a process of its own: 92 parts in bounded time (two minutes here, twice that
    on the slower machines of the CI) and memory, and no pass for the whole."""
    code = ("import json, resource, sys, time; from pac.cli import main; t = time.process_time(); rc = main(sys.argv[1:]); m = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss; "
            "print(json.dumps({'rc': rc, 'cpu_s': time.process_time() - t, 'mb': m / (1e6 if sys.platform == 'darwin' else 1e3)}))")
    out = subprocess.run([sys.executable, "-c", code, "check", str(HERE.parent / "fixtures" / "walle_arm_new"), "--no-images", "--out", str(tmp_path)],
                         capture_output=True, text=True, check=True).stdout
    spent = json.loads(out.splitlines()[-1])
    assert spent["rc"] == 1 and spent["cpu_s"] < 400 and spent["mb"] < 1000, spent
    r = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert r["verdict"]["whole"] == FAIL and "gears" in " ".join(r["verdict"]["why_not_pass"])
    assert not {i["step"] for i in r["items"] if i["status"] == PASS} & set(PLACES["new"].split())
