"""Two reports: only a problem that went away with nothing asked otherwise counts as solved."""
import copy
import hashlib
import json
import shutil

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate
from variants import VARIANTS

from pac.cli import main
from pac.compare import GROUPS, compare
from pac.core import CATEGORY_ZH, FAIL, PASS, UNCHECKED
from pac.engine import check_assembly
from pac.report import RULES, RULES_CHANGED, read_report, report_id

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def report(root):
    check_assembly(root, images=False, store=False)
    return json.loads(json.dumps(read_report(root / "report")))


def edit(root, change):
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


def where(c, n):
    return next(g for g in GROUPS for r in c[g] if (r if isinstance(r, str) else r["id"]) == n)


def row(c, n):
    return next(r for g in GROUPS for r in c[g] if not isinstance(r, str) and r["id"] == n)


# ---------------------------------------------------------------- every cell of the table, on made-up items

@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    return report(build(tmp_path_factory.mktemp("plain"), PARTS, HOLES))


def made(plain, status, *, category="hard_to_assemble", parts=(), asked=True, version="v"):
    """The report with the state of `9.press` as given (None = the item is not there)."""
    r = copy.deepcopy(plain)
    i = next(i for i in r["items"] if i["id"] == "9.press")
    if status is None:
        r["items"].remove(i)
    else:
        i.update(status=status, category=category if status == FAIL else None, where={"parts": list(parts), "holes": []} if status == FAIL else None)
    if not asked:
        r["requirements"]["entries"]["limits"]["tight_max_clearance"] = 0.01
    r["fingerprints"]["package"] = version
    return r


@pytest.mark.parametrize("was, now, asked, group, marks", [
    (FAIL, FAIL, True, "still", []),
    (FAIL, FAIL, False, "still", ["requirements_changed"]),
    (PASS, FAIL, True, "new", []),
    (UNCHECKED, FAIL, True, "new", ["was_unchecked"]),
    (None, FAIL, True, "new", ["was_unchecked"]),
    (PASS, FAIL, False, "new", ["requirements_changed"]),
    (FAIL, PASS, True, "resolved", []),
    (FAIL, PASS, False, "requirement_changed", []),
    (PASS, PASS, True, "always_pass", []),
    (PASS, PASS, False, "always_pass", ["requirements_changed"]),
    (PASS, UNCHECKED, True, "unchecked", ["regressed"]),
    (FAIL, UNCHECKED, True, "unchecked", ["lost"]),
    (UNCHECKED, UNCHECKED, True, "unchecked", []),
    (PASS, None, True, "unchecked", ["regressed", "dropped"]),
    (FAIL, None, True, "unchecked", ["lost", "dropped"]),
    (UNCHECKED, PASS, True, "unchecked", ["no_baseline"]),
    (None, PASS, True, "unchecked", ["no_baseline"]),
])
def test_every_pair_of_states(plain, was, now, asked, group, marks):
    c = compare(made(plain, was), made(plain, now, asked=asked, version="w"))
    assert where(c, "9.press") == group
    assert group == "always_pass" and not marks or row(c, "9.press")["marks"] == marks
    assert c["stop"] == (group == "new" or "regressed" in marks or "lost" in marks or "dropped" in marks or not asked)
    assert sum(c["counts"].values()) == len({i["id"] for i in plain["items"]})


def test_worse_or_in_more_places_is_a_reason_to_stop(plain):
    base = made(plain, FAIL, parts=["top"])
    order = list(CATEGORY_ZH)
    for head, marks in ((made(plain, FAIL, category=order[0], parts=["top"], version="w"), ["worse"]), (made(plain, FAIL, parts=["top", "low"], version="w"), ["moved"]),
                        (made(plain, FAIL, category=order[-1], version="w"), [])):
        c = compare(base, head)
        assert where(c, "9.press") == "still" and row(c, "9.press")["marks"] == marks and c["stop"] == bool(marks)


def test_not_everything_can_be_compared(plain):
    other = copy.deepcopy(plain)
    other["versions"]["rules"] += 1
    c = compare(plain, other)
    assert not c["comparable"] and "同一版" in c["not_comparable_reason"] and c["stop"] and not any(c["counts"].values())
    assert c["rules_changed"] == ["还有这一版引擎不认识的改动"] and compare(plain, plain)["rules_changed"] == []
    other = copy.deepcopy(plain)
    for i in other["items"]:
        i["id"] = "x" + i["id"]
    assert "对得上" in compare(plain, other)["not_comparable_reason"]
    newer = copy.deepcopy(plain)
    newer["versions"]["engine"] = "9.9"
    assert compare(plain, newer)["comparable"] and "不是同一版引擎" in compare(plain, newer)["summary_zh"]


def test_other_rules_say_what_changed_and_solve_nothing(plain):
    """A failure that is gone only because the rules changed must not look solved."""
    base, head = made(plain, FAIL), made(plain, PASS, version="w")
    base["versions"]["rules"] = 1
    for c in (compare(base, head), compare(head, base)):
        assert not c["comparable"] and c["resolved"] == [] and c["stop"]
        assert c["rules_changed"] == [RULES_CHANGED[v] for v in range(2, RULES + 1)]
        assert "规则变过，不能直接比" in c["summary_zh"] and all(t in c["summary_zh"] for t in c["rules_changed"])


def test_every_version_of_the_rules_says_what_it_changed():
    assert list(RULES_CHANGED) == list(range(2, RULES + 1)) and all(RULES_CHANGED.values())


def test_each_reason_to_stop_stands_alone(plain):
    base, head = made(plain, PASS), made(plain, PASS, version="w")
    for r in (base, head):
        r["plan"]["steps"] = [{"id": "9", "checked": True}, {"id": "10", "checked": True}]
    assert compare(base, head)["stop_reasons"] == []
    head["fingerprints"]["baseline"] = "another"
    assert compare(base, head)["stop_reasons"] == ["两份按的基准不同"]
    head["fingerprints"]["baseline"] = base["fingerprints"]["baseline"]
    head["plan"]["steps"][1]["checked"] = False
    assert compare(base, head)["stop_reasons"] == ["少查了第 10 步"]


def test_item_that_no_longer_depends_on_something_was_asked_otherwise(plain):
    base, head = made(plain, FAIL), made(plain, PASS, version="w")
    next(i for i in head["items"] if i["id"] == "9.press")["depends_on"].remove("limits")
    c = compare(base, head)
    assert where(c, "9.press") == "requirement_changed" and row(c, "9.press")["requirements"] == ["limits"]


def test_the_same_twice_is_not_progress(plain):
    c = compare(plain, plain)
    assert c["same_version"] and c["stop"] and not c["counts"]["new"] and not c["counts"]["resolved"]


# ---------------------------------------------------------------- step 14

@pytest.fixture(scope="module")
def step14(tmp_path_factory):
    d = tmp_path_factory.mktemp("s14")
    out = {}

    def get(v):
        if v not in out:
            out[v] = report(VARIANTS[v](d / v))
        return out[v]
    return get


def test_a_repair_with_a_new_part_in_the_way(step14):
    c = compare(step14("original"), step14("fix_slip_boss_clip"))
    assert c["counts"] == {"new": 1, "still": 1, "resolved": 1, "requirement_changed": 0, "unchecked": 6, "always_pass": 4}
    assert [r["id"] for g in ("new", "still", "resolved") for r in c[g]] == ["14c.path", "14c.removal", "14b.locating"]
    assert "moved" in row(c, "14c.removal")["marks"] and c["stop"]
    assert {r["id"] for r in c["unchecked"] if "lost" in r["marks"]} == {"14c.press", "14c.entry"}
    assert c["summary_zh"].startswith("新增 1｜仍在 1｜解决 1｜要求变化 0｜未查 6｜一直通过 4｜停")


def test_opening_the_guard_changes_what_is_asked(step14):
    c = compare(step14("original"), step14("guard_slip"))
    assert not c["resolved"] and [r["id"] for r in c["requirement_changed"]] == ["14c.press"]
    assert c["requirement_changed"][0]["requirements"] == ["holes.palm.A_l.guard"]
    assert [x["ref"] for x in c["requirement_changes"]] == ["holes.palm.A_l.guard"] and c["stop"]


def test_a_real_locator_solves_it(step14):
    c = compare(step14("original"), step14("locating_boss"))
    assert "14b.locating" in [r["id"] for r in c["resolved"]] and not c["requirement_changes"] and not c["new"]


# ---------------------------------------------------------------- ways to make a problem go away without repairing it

def solved(root, change):
    before = report(root)
    after = report(edit(root, change))
    return before, compare(before, after)


def step(d, n):
    return next(s for s in d["steps"] if s["id"] == n)


def place(n, part, **k):
    return {"id": n, "action": "place", "part": part, **k}


HOLD = {"id": "8b", "action": "hold", "part": "low", "for_holes": ["b"]}
FRAME = box(-14, 14, -14, 14, 0, 3) - box(-10.05, 10.05, -10.05, 10.05, -1, 4)


def test_calling_a_tight_hole_slip_solves_nothing(tmp_path):
    tight = [hole("a", "top", 10, 7, 2.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]
    root = build(tmp_path, {"top": plate(7, 10, 2.0), "low": plate(0, 3, 2.0)}, tight)
    _, c = solved(root, lambda d: d["holes"][0].update(fit="slip"))
    assert not c["resolved"] and "9.fits" in [r["id"] for r in c["new"]] and c["stop"]


@pytest.mark.parametrize("change, now", [
    (lambda d: step(d, "5").update(secured_by="glue"), "unchecked"),                                            # said to be held: no proof for another part
    (lambda d: d["steps"].insert(2, {"id": "6", "action": "state", "installed": ["frame"]}), "requirement_changed"),       # stated to be in place
    (lambda d: d["steps"].insert(2, d["steps"].pop()), "requirement_changed"),                                  # the same steps in another order
], ids=["secured", "stated", "order"])
def test_saying_that_the_frame_is_fixed_solves_nothing(tmp_path, change, now):
    root = build(tmp_path, {**PARTS, "frame": FRAME}, HOLES, before=[place("5", "frame"), place("8", "low"), HOLD], insert={"aligned_by": "8b"},
                 after=[{"id": "20", "action": "state", "installed": ["frame"]}])
    before, c = solved(root, change)
    assert next(i for i in before["items"] if i["id"] == "8b.locating")["status"] == FAIL
    assert not c["resolved"] and "8b.locating" in [r["id"] for r in c[now]] and c["stop"]


def test_putting_the_blocker_in_later_solves_nothing(tmp_path):
    root = build(tmp_path, {**PARTS, "stop": box(-3, 3, -3, 3, -4, -1.2)}, HOLES)

    def later(d):
        d["steps"][0]["installed"].remove("stop")
        d["steps"].append(place("12", "stop"))
    before, c = solved(root, later)
    assert next(i for i in before["items"] if i["id"] == "9.removal")["status"] == FAIL
    assert not c["resolved"] and "9.removal" in [r["id"] for r in c["requirement_changed"]] and c["stop"]


def test_another_pin_on_paper_solves_nothing(tmp_path):
    """Two pins rely on the same hold; one of them is said to be thinner than it is modelled."""
    def two(z0, z1, d2):
        return box(-10, 10, -10, 10, z0, z1) - cyl(1.1, z0 - 1, z1 + 1) - cyl(d2 / 2, z0 - 1, z1 + 1, 5)
    c2, t2 = hole("c", "low", 3, 0, 2.9, "loose"), hole("t2", "top", 10, 7)
    c2.update({"from": [5, 0, 3], "to": [5, 0, 0]})
    t2.update({"from": [5, 0, 10], "to": [5, 0, 7]})
    root = build(tmp_path, {"top": two(7, 10, 2.2), "fr": box(-14, 14, -14, 14, 0, 3) - box(-10.2, 10.2, -10.2, 10.2, -1, 4), "low": two(0, 3, 2.9),
                            "pin2": cyl(1.0, -1, 11, 5)}, [*HOLES, t2, c2], through=["a", "b"], before=[place("8", "low"), {**HOLD, "for_holes": ["b", "c"]}],
                 insert={"aligned_by": "8b"},
                 after=[{"id": "10", "action": "insert", "part": "pin2", "axis": {"point": [5, 0, 10], "dir": [0, 0, -1]}, "approach_mm": 10,
                         "through": ["t2", "c"], "aligned_by": "8b", "removal_tool": "rod"}])
    thin = {"diameter": {"value": 1.5, "source": "drawing"}, "length": {"value": 12, "source": "drawing"}}
    before, c = solved(root, lambda d: (d["standard_parts"].update(thin=thin), d["parts"]["pin"].update(spec="thin")))
    assert next(i for i in before["items"] if i["id"] == "8b.locating")["status"] == FAIL
    assert not c["resolved"] and c["stop"]


def _hole(d, n):
    return next(h for h in d["holes"] if h["id"] == n)


def _to(root, name):
    return {"file": f"{name}.step", "sha256": hashlib.sha256((root / f"{name}.step").read_bytes()).hexdigest()}


def _second_bore(d, root):
    _hole(d, "c").update({"from": [0, 0, 2.99], "to": [0, 0, 0]})


def _wider_bore(d, root):
    _hole(d, "c").update({"from": [0, 0, 3], "to": [0, 0, 0.5]})
    _hole(d, "c")["diameter"].update(value=2.2)
    _hole(d, "b").update({"from": [0, 0, 2.9]})


def _redrawn(d, root):
    bd.export_step(box(5, 6, 5, 6, -4, -3), str(root / "stop.step"))
    d["parts"]["stop"].update(_to(root, "stop"))


STEP = plate(0, 3) + box(-10, -8, -10, 10, -5, 4)
STOP = {**PARTS, "stop": box(-3, 3, -3, 3, -4, -1.2)}


@pytest.mark.parametrize("parts, holes, item, change", [
    # the pin never comes to the lower bore of the part: say that the upper one was meant
    ({**PARTS, "low": STEP + plate(-8, -5)}, [*HOLES, hole("c", "low", -5, -8)], "9.path", _second_bore),
    ({**PARTS, "low": STEP + plate(3.5, 5, 3.2)}, [HOLES[0], hole("c", "low", 5, 3.5, 3.2), HOLES[1]], "9.fits", _wider_bore),
    # a film at the far end, and only the bore above it is declared
    ({**PARTS, "low": plate(0, 3) + box(-2, 2, -2, 2, 0, 0.3)}, HOLES, "9.holes", lambda d, root: _hole(d, "b").update(to=[0, 0, 0.4])),
    # what is in the way is said to be in another file, or is bought and drawn smaller
    ({**STOP, "far": box(12, 13, -3, 3, 0, 3)}, HOLES, "9.removal", lambda d, root: d["parts"]["stop"].update(_to(root, "far"), file="copy.step")),
    (STOP, HOLES, "9.removal", _redrawn),
])
def test_what_only_the_description_says_solves_nothing(tmp_path, parts, holes, item, change):
    root = build(tmp_path, parts, holes, **({"pin": cyl(1, 0.5, 12)} if item == "9.holes" else {}))
    edit(root, lambda d: [d["parts"]["stop"].update(kind="bought")] if "stop" in d["parts"] else None)
    before = report(root)
    if (root / "far.step").exists():
        shutil.copy(root / "far.step", root / "copy.step")
    after = report(edit(root, lambda d: change(d, root)))
    c = compare(before, after)
    assert next(i for i in before["items"] if i["id"] == item)["status"] == FAIL
    assert c["stop"] and c["requirement_changes"] and item not in [r["id"] for r in c["resolved"]]


def test_a_problem_that_can_no_longer_be_checked_is_a_reason_to_stop(tmp_path):
    root = build(tmp_path, {**PARTS, "y": box(5, 6, 5, 6, 20, 21), "x": box(5, 9, -2, 2, 2, 8)}, HOLES,
                 after=[{"id": "10a", "action": "place", "part": "y"}, {"id": "10b", "action": "place", "part": "x"}])
    before = report(root)
    (root / "x.step").unlink()
    c = compare(before, report(root))
    assert row(c, "10b.final_clear")["marks"] == ["lost"] and c["stop"] and any("10b.final_clear" in r for r in c["stop_reasons"])
    assert not c["requirement_changes"]


def test_leaving_a_step_out_is_less_checked(tmp_path):
    root = build(tmp_path, {**PARTS, "x": box(5, 9, -2, 2, 2, 8)}, HOLES, after=[place("10", "x")])

    def drop(d):
        d["steps"].pop()
        d["steps"][0]["installed"].append("x")
    _, c = solved(root, drop)
    assert not c["resolved"] and c["coverage_change"]["dropped_items"] == ["10.final_clear", "10.path", "10.held"] and c["coverage_change"]["dropped_steps"] == ["10"]
    assert row(c, "10.final_clear")["marks"] == ["lost", "dropped", "requirements_changed"] and c["stop"]


OUT = plate(0, 3) - bd.Pos(0, 0, .25) * bd.Cone(1.6, 1.1, .5)
IN = plate(0, 3) - bd.Pos(0, 0, 2.75) * bd.Cone(1.1, 1.6, .5)


@pytest.mark.parametrize("low, end, z", [(OUT + box(.9, 2, -.2, .2, .1, .3), "to", .5), (IN + box(1.02, 2, -.2, .2, 2.7, 2.9), "from", 2.5)])
def test_saying_the_hole_without_its_chamfer_solves_nothing(tmp_path, low, end, z):
    """Something sticks into the chamfer. Said as far as the straight wall only, nobody looks there."""
    root = build(tmp_path, {"top": plate(7, 10), "low": low}, HOLES, pin=cyl(1, .6, 12))
    old, c = solved(root, lambda d: d["holes"][1].update({end: [0, 0, z]}))
    assert next(i for i in old["items"] if i["id"] == "9.holes")["status"] == FAIL
    assert c["stop"] and where(c, "9.holes") == "requirement_changed" and "holes.b" in row(c, "9.holes")["requirements"]


# ---------------------------------------------------------------- the command

def test_command_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PAC_HOME", str(tmp_path / "home"))
    a = check_assembly(build(tmp_path / "a", {**PARTS, "x": box(5, 9, -2, 2, 2, 8)}, HOLES, after=[{**place("10", "x"), "secured_by": "胶"}]), images=False)["report_id"]
    b = check_assembly(build(tmp_path / "b", {**PARTS, "x": box(5, 9, -2, 2, 3.5, 6)}, HOLES, after=[{**place("10", "x"), "secured_by": "胶"}]), images=False)["report_id"]
    assert main(["compare", a, b]) == 0
    out = capsys.readouterr().out
    assert "解决 1" in out and "没有要停的" in out
    assert main(["compare", b, a]) == 1 and "新增 1 条不通过：10.final_clear" in capsys.readouterr().out
    assert main(["compare", a, b, "--json"]) == 0 and json.loads(capsys.readouterr().out)["counts"]["resolved"] == 1
    assert main(["compare", a, "r-00000000"]) == 3
    other = json.loads((tmp_path / "a" / "report" / "report.json").read_text(encoding="utf-8"))
    for i in other["items"]:
        i["id"] = "x" + i["id"]
    other["report_id"] = report_id(other)
    (tmp_path / "b" / "report" / "report.json").write_text(json.dumps(other), encoding="utf-8")
    assert main(["compare", a, str(tmp_path / "b" / "report")]) == 3


@pytest.mark.parametrize("gone", [("versions", "rules"), ("requirements", "entries"), ("fingerprints", "baseline"), ("items", 0, "depends_on")])
def test_made_up_report_is_bad_input(tmp_path, capsys, gone):
    good = report(build(tmp_path / "a", PARTS, HOLES))
    bad = copy.deepcopy(good)
    at = bad
    for k in gone[:-1]:
        at = at[k]
    del at[gone[-1]]
    bad["report_id"] = report_id(bad)
    f = tmp_path / "bad" / "report.json"
    f.parent.mkdir()
    f.write_text(json.dumps(bad), encoding="utf-8")
    assert main(["compare", str(tmp_path / "a" / "report"), str(f.parent)]) == 3 and "重新查一遍" in capsys.readouterr().err
