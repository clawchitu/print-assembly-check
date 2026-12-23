"""How much of the whole assembly was looked at, and what may be said of it."""
import json

import pytest
from synth import build, hole, plate
from variants import VARIANTS

from pac.core import CATEGORY_ZH, FAIL, PASS, UNCHECKED, Item
from pac.engine import check_assembly, select_steps
from pac.not_drawn import NOBODY_SAID
from pac.package import PackageError, load
from pac.report import _name, build_report, coverage, headline, plan_rows, verdict

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
LOCKED = {"status": "locked", "changes": [], "accepted_by": "x", "accepted_at": "2026-12-21T00:00:00+00:00"}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


def planned(root, plan, schema="pac.assembly/2", **more):
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d.update(schema=schema, plan=plan if isinstance(plan, str) else [p if isinstance(p, dict) else {"id": p, "name": f"step {p}"} for p in plan], **({"not_drawn": {"by": "person", "parts": {n: p["sha256"] for n, p in d["parts"].items()}, "items": []}} if schema.endswith("/2") else {}), **more)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    """Step 14 with its plan, in the first format, and with one action only."""
    base = tmp_path_factory.mktemp("plan")
    return {k: check_assembly(VARIANTS[v](base / k), step=s, images=False)
            for k, v, s in (("new", "original", None), ("old", "legacy_v1", None), ("one", "original", "14c"))}


def test_plan_of_step_14(reports):
    r = reports["new"]
    rows = r["plan"]["steps"]
    assert r["plan"]["known"] and [x["n"] for x in rows] == list(range(1, 29)) and rows[13]["name"] == "装左内连杆"
    assert [x["id"] for x in rows if x["checked"]] == ["14"]
    assert (r["coverage"]["total_steps"], r["coverage"]["checked_steps"], r["coverage"]["unchecked_steps"]) == (28, 1, 27)
    assert rows[12]["reason"] == "只写了装完的状态，没有检查" and rows[0]["reason"] == "装配说明里没有这一步的做法"
    assert all(x["status"] == UNCHECKED and x["conclusion"] == "未查" for x in rows if x["id"] != "14")
    row = rows[13]
    assert row["actions"] == ["14a", "14b", "14c"] and row["status"] == FAIL and row["worst_category"] == "hard_to_assemble"
    assert row["counts"] == r["counts"] and row["counts_by_category"] == r["counts_by_category"]
    assert row["conclusion"] in r["headline"] and {i["plan_step"] for i in r["items"]} == {"14"}
    assert r["package"]["version"]["name"].startswith("手掌 v3")
    v = r["verdict"]
    assert v["first_line"] == ("共 28 步，查了 1 步（第 14 步），其余 27 步未查｜不通过 4（难装 3、拆不出 1）｜未查 3（其中视线、打印后松紧 2）｜通过 6｜"
                               "基准未确认，结果只供探索")
    assert (v["whole"], v["checked"], v["whole_zh"]) == (FAIL, FAIL, "不通过")
    assert v["why_not_pass"] == ["有 4 条不通过", "有 3 条未查", "其余 27 步未查", "有 7 个件只写了装完的状态，怎么装上的没查", NOBODY_SAID, "基准未确认"]
    assert r["summary_zh"].splitlines()[2] == v["first_line"] and "整套：**不通过**" in r["summary_zh"]


def test_first_format_gives_the_same_items_and_an_unknown_total(reports):
    old, new = reports["old"], reports["new"]
    assert old["items"] == new["items"] and old["counts"] == new["counts"]
    assert old["versions"]["assembly_schema"] == "pac.assembly/1" and old["package"]["version"] is None
    assert not old["plan"]["known"] and [(x["n"], x["id"]) for x in old["plan"]["steps"]] == [(None, "13"), (None, "14")]
    assert old["coverage"]["total_steps"] is None and old["coverage"]["unchecked_steps"] is None
    assert "总步数未知" in old["verdict"]["first_line"] and "总步数未知" in old["verdict"]["why_not_pass"]


def test_part_of_a_step(reports):
    r = reports["one"]
    row = r["plan"]["steps"][13]
    assert row["checked"] and row["conclusion"].endswith("（只查了动作 14c）")
    assert "第 14 步只查了一部分" in r["verdict"]["why_not_pass"]
    assert r["verdict"]["first_line"].startswith("共 28 步，查了 1 步（第 14 步），其余 27 步未查，其中第 14 步只查了 14c｜")


def _pass(pkg, steps):
    return [Item(f"{s}.path", s, "", PASS, "") for s in steps]


def _whole(pkg, items, **kw):
    cover = coverage(pkg, plan_rows(pkg, items), items)
    return verdict(pkg, items, cover, **kw)


def test_whole_assembly_passes_only_when_nothing_is_left_open(tmp_path):
    """Every item passes in all of these; what is missing around them has to keep the whole from passing."""
    root = build(tmp_path / "p", PARTS, HOLES, before=[{"id": "8", "action": "place", "part": "low"}], installed=["top"])
    d = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    d["steps"][0]["id"] = "8s"                                      # the state belongs to step 8
    (root / "assembly.json").write_text(json.dumps(d), encoding="utf-8")
    unknown = load(root)
    full = load(planned(root, ["8", "9"]))
    done = _pass(full, ["8", "9"])
    good = _whole(full, done, base=LOCKED)
    assert good["whole"] == PASS and good["why_not_pass"] == [] and good["checked"] == PASS
    assert headline(full, done, PASS) == "全部通过" and headline(full, done) == "已查的都通过"
    left = Item("9.sight", "9", "", UNCHECKED, "")
    for pkg, items, kw, why in ((full, done, {}, "基准未确认"), (unknown, done, {"base": LOCKED}, "总步数未知"),
                                (full, done[:1], {"base": LOCKED}, "其余 1 步未查"), (full, [*done, left], {"base": LOCKED}, "有 1 条未查"),
                                (full, [], {"base": LOCKED}, "什么都没查")):
        v = _whole(pkg, items, **kw)
        assert v["whole"] == UNCHECKED and any(why in w for w in v["why_not_pass"]), why


def test_step_with_an_action_left_out_keeps_the_whole_from_passing(tmp_path):
    root = build(tmp_path, PARTS, HOLES, before=[{"id": "9a", "action": "place", "part": "low"}])
    d = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    d["steps"][0]["id"] = "9s"
    (root / "assembly.json").write_text(json.dumps(d), encoding="utf-8")
    pkg = load(planned(root, ["9"]))
    v = _whole(pkg, _pass(pkg, ["9"]), base=LOCKED)
    assert v["whole"] == UNCHECKED and v["why_not_pass"] == ["第 9 步只查了一部分"]
    assert v["first_line"].startswith("共 1 步，查了 1 步（第 9 步），其中第 9 步只查了 9｜") and "都查了" not in v["first_line"]
    assert "共 1 步，都查了" in _whole(pkg, _pass(pkg, ["9a", "9"]))["first_line"]


def test_parts_that_are_only_said_to_be_there_keep_the_whole_from_passing(tmp_path):
    pkg = load(planned(build(tmp_path, PARTS, HOLES), ["1", "9"]))
    pkg.plan = pkg.plan[1:]
    v = _whole(pkg, _pass(pkg, ["9"]), base=LOCKED)
    assert v["whole"] == UNCHECKED and v["why_not_pass"] == ["有 2 个件只写了装完的状态，怎么装上的没查"]


def test_part_that_is_said_to_be_there_later_on_is_not_the_first(tmp_path):
    root = build(tmp_path, PARTS, HOLES, before=[{"id": "9b", "action": "state", "installed": ["top"]}], installed=["low"])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["steps"][0] = {"id": "9a", "action": "place", "part": "low"}
    f.write_text(json.dumps(d), encoding="utf-8")
    pkg = load(planned(root, ["9"]))
    v = _whole(pkg, _pass(pkg, ["9a", "9"]), base=LOCKED)
    assert v["whole"] == UNCHECKED and v["why_not_pass"] == ["有 1 个件只写了装完的状态，怎么装上的没查"]
    assert v["first_line"].startswith("共 1 步，每步都查过，但有 1 个件只写了装完的状态｜")


def test_action_with_nothing_but_unchecked_items_is_not_a_checked_one(tmp_path):
    root = build(tmp_path, PARTS, HOLES, before=[{"id": "9a", "action": "place", "part": "low"}])
    d = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    d["steps"][0]["id"] = "9s"
    (root / "assembly.json").write_text(json.dumps(d), encoding="utf-8")
    pkg = load(planned(root, ["9"]))
    v = _whole(pkg, [*_pass(pkg, ["9"]), Item("9a.path", "9a", "", UNCHECKED, "")])
    assert "第 9 步只查了 9｜" in v["first_line"] and "第 9 步只查了一部分" in v["why_not_pass"]


def test_kinds_never_checked_are_only_named_when_there_is_one(tmp_path):
    pkg = load(build(tmp_path, PARTS, HOLES))
    assert coverage(pkg, [], _pass(pkg, ["9"]))["unchecked_kinds"] == []
    assert coverage(pkg, [], [Item("9.sight", "9", "", UNCHECKED, "")])["unchecked_kinds"] == ["视线"]


def test_parts_with_the_same_label_are_told_apart(tmp_path):
    pkg = load(build(tmp_path, PARTS, HOLES))
    pkg.parts["top"].label = pkg.parts["low"].label = "板"
    assert (_name(pkg, "top"), _name(pkg, "low")) == ("板 top ", "板 low ")


def _many(tmp_path):
    root = build(tmp_path, {**PARTS, "x": plate(20, 21), "y": plate(30, 31)}, HOLES, installed=["top"], before=[
        {"id": "7", "action": "place", "part": "low"}], after=[{"id": "10", "action": "place", "part": "x"}, {"id": "11", "action": "place", "part": "y"}])
    return load(planned(root, ["1", "7", "9", "10", "11"]))


def test_several_steps_without_a_failure_say_what_is_left_open(tmp_path):
    pkg = _many(tmp_path)
    left = [Item("10.path", "10", "", UNCHECKED, ""), Item("11.path", "11", "", UNCHECKED, "")]
    assert headline(pkg, _pass(pkg, ["7", "9"]) + left) == "还不能下结论：第 10 步的x 放入路线等 2 项没查；其余 3 步未查"
    pkg.parts["x"].label = "名字特别特别特别特别特别特别特别长的一个件"
    assert headline(pkg, _pass(pkg, ["7", "9"]) + left) == "还不能下结论：第 10 步的放入路线等 2 项没查；其余 3 步未查"
    assert headline(pkg, _pass(pkg, ["7", "9"]) + [Item("9.sight", "9", "", UNCHECKED, "")]) == "已查的都通过；视线没查；其余 3 步未查"
    both = headline(pkg, _pass(pkg, ["7", "9"]) + [Item("9.sight", "9", "", UNCHECKED, ""), left[0]])
    assert both.startswith("还不能下结论：第 10 步的") and "已查的都通过" not in both        # a path is not one of the standing two
    assert headline(pkg, _pass(pkg, ["7", "9"])) == "已查的都通过；其余 3 步未查"
    pkg.plan = [{"id": n, "name": n, "desc": ""} for n in ("7", "9")]
    assert headline(pkg, _pass(pkg, ["7", "9"])) == "已查的都通过"


def test_plan_in_another_order_than_the_actions_is_refused(tmp_path):
    with pytest.raises(PackageError, match="before it in the plan"):
        load(planned(build(tmp_path, PARTS, HOLES), ["9", "1"]))


def test_step_whose_items_are_all_unchecked_is_not_a_checked_one(tmp_path):
    pkg = load(planned(build(tmp_path, PARTS, HOLES), ["1", "9"]))
    rows = plan_rows(pkg, [Item("9.sight", "9", "", UNCHECKED, "")])
    assert not rows[1]["checked"] and rows[1]["reason"] == "每一条都是未查"
    assert plan_rows(pkg, [], "8")[1]["reason"] == "这次只查了第 8 步，没选这一步"


def test_real_report_never_passes_as_a_whole_yet(tmp_path):
    pkg = load(planned(build(tmp_path, PARTS, HOLES), ["1", "9"]))
    r = build_report(pkg, _pass(pkg, ["9"]), None)
    assert r["overall"] == PASS and r["verdict"]["whole"] == UNCHECKED and r["headline"] == "这一步检查全部通过"


@pytest.mark.parametrize("plan, more, match", [
    ([], {}, "must list"),
    ("nine", {}, "must list"),
    ([{"id": "1", "name": "a"}, {"id": "9"}], {}, "needs id and name"),
    ([{"id": "1", "name": "a"}, {"id": "9", "name": "b", "must": True}], {}, "unknown field"),
    ([{"id": "1", "name": "a"}, {"id": "9/", "name": "b"}], {}, "may only have"),
    (["1", "9", "9"], {}, "duplicate"),
    (["1", "8"], {}, "no step of the plan"),
    (["1", "9", "10"], {"version": {"note": "x"}}, "version"),
    (["1", "9"], {"version": {"name": "x", "parent": "y"}}, "unknown field"),
])
def test_plan_that_cannot_be_used_is_refused(tmp_path, plan, more, match):
    root = build(tmp_path, PARTS, HOLES)
    with pytest.raises(PackageError, match=match):
        load(planned(root, plan, **more))


def test_action_that_belongs_to_two_steps_is_refused(tmp_path):
    root = build(tmp_path, PARTS, HOLES, before=[{"id": "7a", "action": "place", "part": "low"}])
    with pytest.raises(PackageError, match="2 steps"):
        load(planned(root, ["1", "7", "7a", "9"]))


@pytest.mark.parametrize("field, value", [("plan", [{"id": "1", "name": "a"}]), ("version", {"name": "x"})])
def test_new_fields_are_unknown_to_the_first_format(tmp_path, field, value):
    root = build(tmp_path, PARTS, HOLES)
    f = root / "assembly.json"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {field: value}), encoding="utf-8")
    with pytest.raises(PackageError, match="unknown field"):
        load(root)


def test_plan_and_step_filter_agree_on_what_belongs_to_a_step(tmp_path):
    pkg = load(VARIANTS["original"](tmp_path / "p"))
    assert {pkg.plan_step(s.id) for s in select_steps(pkg, "14")} == {"14"}


def test_many_checked_steps_do_not_fill_the_line(tmp_path):
    pkg = load(build(tmp_path, PARTS, HOLES))
    rows = [{"id": str(n), "checked": True} for n in range(1, 21)]
    text = coverage(pkg, rows, [])["text"]
    assert "查了 20 步" in text and "……" in text and "19" not in text


def test_every_category_is_counted_in_every_row(reports):
    assert all(set(x["counts_by_category"]) == set(CATEGORY_ZH) for x in reports["new"]["plan"]["steps"])
