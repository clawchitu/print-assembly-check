"""Every failure has a category, and the conclusions say no more than what was checked."""
import ast
import json
from pathlib import Path

import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import CATEGORY_ZH, FAIL, FAILURES, PASS, UNCHECKED, Item, failed
from pac.engine import check_assembly, run_checks
from pac.package import load
from pac.evidence import Evidence, measured
from pac.report import conclusion, headline
from variants import VARIANTS

SRC = Path(__file__).resolve().parents[1] / "src" / "pac"
PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
TIGHT = [hole("a", "top", 10, 7, 2.0, "tight"), hole("b", "low", 3, 0, 2.0, "tight")]
BOTH_TIGHT = {"top": plate(7, 10, 2.0), "low": plate(0, 3, 2.0)}
HOLD = {"before": [{"id": "8", "action": "place", "part": "low"}, {"id": "8b", "action": "hold", "part": "low", "for_holes": ["b"]}],
        "insert": {"aligned_by": "8b"}}


def test_every_failure_in_the_code_is_in_the_table_and_the_other_way_round():
    """Nothing but `failed` makes a failure, and what it is given is a kind the table knows."""
    named = set()
    for f in SRC.glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or f.name == "core.py":
                continue
            if node.func.id == "Item":
                assert "FAIL" not in {a.id for a in ast.walk(node) if isinstance(a, ast.Name)}, (f.name, node.lineno)
            if node.func.id == "failed":
                named |= {c.value for c in ast.walk(node.args[3]) if isinstance(c, ast.Constant)}
    named |= {"hole_missing", "fixed_offset", "loose_part"}         # picked from a list in _entry_item
    assert named == {kind for _, kind in FAILURES}


def test_failure_the_table_does_not_know_is_refused():
    with pytest.raises(ValueError):
        failed("9.press", "9", "", "new_kind", "", {}, [])
    with pytest.raises(ValueError):
        Item("9.press", "9", "", FAIL, "")
    with pytest.raises(ValueError):
        Item("9.press", "9", "", PASS, "", failure="clash")


@pytest.mark.parametrize("name, want", [
    ("original", {"14b.locating": ("hard_to_assemble", "no_locator"), "14c.press": ("hard_to_assemble", "double_tight"),
                  "14c.entry": ("hard_to_assemble", "loose_part"), "14c.removal": ("cannot_remove", "blocked_removable")}),
    ("deck_offset", {"14c.holes": ("data_mismatch", "hole_mismatch"), "14c.path": ("cannot_assemble", "blocked")}),
    ("blocker_on_path", {"14c.path": ("cannot_assemble", "blocked")}),
])
def test_categories_of_step_14(tmp_path, name, want):
    items = {i.id: i for i in run_checks(load(VARIANTS[name](tmp_path / "p")), "14")}
    assert {k: (items[k].category, items[k].failure) for k in want} == want
    for i in items.values():
        assert (i.category is not None) == (i.status == FAIL)
        assert i.status == FAIL or not i.suggestions and not i.unknowns
        assert "建议" not in i.summary


SCREWED = {"top": plate(7, 10, 2.4), "low": plate(0, 3, 1.5)}


def _screw(root, parts, bottom=0):
    """A self-tapping screw whose tip is at -1."""
    return check(build(root, parts, [hole("a", "top", 10, 7, 2.4, "loose"), hole("b", "low", 3, bottom, 1.5, "self_tap")]))["overrun"]


def _head(root, **extra):
    said = {"standard_parts": {"pin": {"head_diameter": 3.8}}, "tools": {"rod": {"straight": True}}}
    build(root, {**SCREWED, **extra}, [hole("a", "top", 10, 7, 2.4, "loose"), hole("b", "low", 3, 0, 1.5, "self_tap")], pin=cyl(1.0, -1, 10) + cyl(1.9, 10, 11.4), insert={"tool": "rod"})
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    for table, rows in said.items():
        for n, row in rows.items():
            d[table][n] |= row
    f.write_text(json.dumps(d), encoding="utf-8")
    return check(root)


def _washer(root):
    from test_screws import ring, with_washer
    return with_washer(root, ring(d=1.8))["pin"]


CASES = {
    "head_room_small": lambda t: _head(t, wall=box(2.2, 3, -3, 3, 10, 11))["head"],
    "tool_blocked": lambda t: _head(t, lid=box(-3, 3, -3, 3, 30, 31))["tool"],
    "overlap": lambda t: check(build(t, {**PARTS, "x": box(5, 9, -2, 2, 2, 8)}, HOLES, after=[{"id": "10", "action": "place", "part": "x"}]), "10")["final_clear"],
    "pin_mismatch": lambda t: check(build(t, PARTS, HOLES, length={"value": 8.0, "source": "drawing"}))["pin"],
    "clash": lambda t: check(build(t, {**PARTS, "low": plate(0, 3, 1.5)}, [HOLES[0], hole("b", "low", 3, 0, 1.5, "tight")]))["press"],
    "washer_misfit": _washer,
    "fit_mismatch": lambda t: check(build(t, PARTS, [HOLES[0], hole("b", "low", 3, 0, fit="tight")]))["fits"],
    "not_reached": lambda t: check(build(t, PARTS, HOLES, pin=cyl(1.0, 4, 11)))["path"],
    "not_engaged": lambda t: check(build(t, PARTS, HOLES, pin=cyl(1.0, 4, 11)))["fits"],
    "hole_missing": lambda t: check(build(t, {**PARTS, "low": box(-10, 10, -10, 10, 0, 3)}, HOLES))["fits"],
    "tool_too_thick": lambda t: check(build(t, {**PARTS, "low": plate(0, 3, 1.6)}, [HOLES[0], hole("b", "low", 3, 0, 1.6, "tight")]))["removal"],
    "blocked": lambda t: check(build(t, {"cup": box(-10, 10, -10, 10, -5, 10) - cyl(1.1, -1, 11)}, [hole("a", "cup", 10, -1)], pin=cyl(1.0, -1, 10)))["removal"],
    "tip_too_close": lambda t: _screw(t, {**SCREWED, "x": box(-3, 3, -3, 3, -4, -1.5)}),
    "bottoms_out": lambda t: _screw(t, {**SCREWED, "low": box(-10, 10, -10, 10, -4, 3) - cyl(0.75, -1, 4)}, -1),
    "fixed_offset": lambda t: check(build(t, {**PARTS, "low": plate(0, 3, x=0.3)}, HOLES))["entry"],
}


@pytest.mark.parametrize("kind", CASES)
@pytest.mark.usefixtures("alone")
def test_the_other_kinds(tmp_path, kind):
    i = CASES[kind](tmp_path)
    assert (i.status, i.failure) == (FAIL, kind)
    assert [s["key"] for s in i.suggestions if s["kind"] == "no_reprint"] == {"tool_too_thick": ["thinner_tool"], "tip_too_close": ["shorter_screw"], "bottoms_out": ["shorter_screw"], "tool_blocked": ["other_tool"]}.get(kind, [])


def test_way_out_the_engine_worked_out(tmp_path):
    r = check(build(tmp_path, {**PARTS, "stop": box(-3, 3, -3, 3, -4, -1.2)}, HOLES))["removal"]
    first, second = r.suggestions
    assert first["key"] == "remove_first" and first["verified"] and first["kind"] == "no_reprint" and "stop" in first["text"]
    assert [a["removed_first"] for a in r.details["after_removing"] if a["ok"]]
    assert second["key"] == "tool_channel" and not second["verified"] and "0.20 mm" in second["text"]


def test_way_out_with_doubts_is_not_called_verified(tmp_path):
    pin = cyl(1.0, -1, 11) - cyl(0.9, -2, 10)       # the tool would slide into it from below
    r = check(build(tmp_path, {**PARTS, "stop": box(-3, 3, -3, 3, -4, -1.2), "lid": box(-3, 3, -3, 3, 12, 13)}, HOLES, pin=pin))["removal"]
    ways = {s["key"]: s for s in r.suggestions}
    good = [a for a in r.details["after_removing"] if a["ok"]]
    assert r.status == FAIL and good
    assert ways["remove_first"]["verified"] == any(not a["doubts"] for a in good)


def test_directions_are_told_from_the_mouth_of_the_hole(tmp_path):
    """Pressed in upwards, "from below" would send the tool to the wrong end."""
    up = {"axis": {"point": [0, 0, 0], "dir": [0, 0, 1]}}
    holes = [hole("b", "low", 0, 3), hole("a", "top", 7, 10)]
    r = check(build(tmp_path, {**PARTS, "stop": box(-3, 3, -3, 3, 11.2, 14)}, holes, insert=up))["removal"]
    assert r.suggestions[0]["text"] == "先拆 stop，再从另一头往入口那头顶" and r.suggestions[0]["verified"]
    assert not [w for w in ("上面", "下面", "往上", "往下") if w in r.summary + str(r.suggestions)]


def test_channel_names_the_nearest_part_and_the_short_tool(tmp_path):
    lids = {"far": box(-3, 3, -3, 3, -9, -8), "near": box(-3, 3, -3, 3, -4, -2)}
    r = check(build(tmp_path, {**PARTS, **lids}, HOLES, tool_reach=15.0))["removal"]
    text = {s["key"]: s["text"] for s in r.suggestions}["tool_channel"]
    assert "1.00 mm 就是 near" in text and "far" not in text and "15 mm" in text


@pytest.mark.usefixtures("alone")
def test_no_channel_is_suggested_when_the_hole_itself_is_wrong(tmp_path):
    items = {i.id: i for i in run_checks(load(VARIANTS["deck_offset"](tmp_path / "p")))}
    assert items["14c.removal"].status == FAIL and not items["14c.removal"].suggestions


def test_thick_tool_is_not_used_to_feel_for_the_hole(tmp_path):
    root = build(tmp_path, PARTS, HOLES, **HOLD)
    f = root / "assembly.json"
    f.write_text(f.read_text(encoding="utf-8").replace("1.7", "2.5"), encoding="utf-8")
    for step, k in (("8b", "locating"), ("9", "entry")):
        assert "比孔细的杆" in check(root, step)[k].suggestions[0]["text"]


THREE = {"h1": plate(7, 10, 2.0), "h2": plate(4, 6, 2.0), "h3": plate(0, 3, 2.0)}
THREE_HOLES = [hole("h1", "h1", 10, 7, 2.0, "tight"), hole("h2", "h2", 6, 4, 2.0, "tight"), hole("h3", "h3", 3, 0, 2.0, "tight")]


def test_reaming_leaves_one_tight_hole_in_all(tmp_path):
    r = check(build(tmp_path, THREE, THREE_HOLES, pin=cyl(1.0, 1, 8)))["press"]
    assert r.failure == "double_tight" and "h1、h2、h3 里的 2 处孔" in r.suggestions[0]["text"]


@pytest.mark.parametrize("bought, want", [(["low"], "把 a 的孔"), (["low", "top"], None)])
def test_bought_parts_are_not_reamed(tmp_path, bought, want):
    root = build(tmp_path, BOTH_TIGHT, TIGHT)
    d = json.loads((root / "assembly.json").read_text(encoding="utf-8"))
    for n in bought:
        d["parts"][n]["kind"] = "bought"
    (root / "assembly.json").write_text(json.dumps(d), encoding="utf-8")
    ways = check(root)["press"].suggestions
    assert want in ways[0]["text"] if want else ways == []


def test_thread_is_not_reamed(tmp_path):
    screw = [TIGHT[0], hole("b", "low", 3, 0, 2.0, "self_tap")]
    r = check(build(tmp_path, BOTH_TIGHT, screw))["press"]
    assert r.status != FAIL or [s["key"] for s in r.suggestions] == ["fix_description"]


def test_reaming_says_the_limits_of_this_package(tmp_path):
    root = build(tmp_path, BOTH_TIGHT, TIGHT)
    f = root / "assembly.json"
    f.write_text(f.read_text(encoding="utf-8").replace('"holes"', '"fit_rules": {"tight_max_clearance": 0.08}, "holes"', 1), encoding="utf-8")
    r = check(root)["press"]
    assert "0.08–" in r.suggestions[0]["text"] and r.suggestions[0]["key"] == "ream_one"


def _items(**status):
    """{check: "pass" / "unchecked" / a kind of failure} as items of step 9"""
    return [Item(f"9.{c}", "9", "", s, "") if s in (PASS, UNCHECKED) else failed(f"9.{c}", "9", "", s, "", {}, []) for c, s in status.items()]


@pytest.mark.parametrize("status, want", [
    ({"path": PASS, "press": PASS}, "这一步检查全部通过"),
    ({"path": PASS, "sight": UNCHECKED}, "已查的都通过；视线没查"),
    ({"path": PASS, "print_fit": UNCHECKED, "sight": UNCHECKED}, "已查的都通过；视线、打印后松紧没查"),
    ({"removal": UNCHECKED, "sight": UNCHECKED}, "还不能下结论：另有 2 项没查"),
    ({"path": UNCHECKED, "sight": UNCHECKED}, "还不能下结论：pin 插入路线等 2 项没查"),
    ({"path": PASS, "press": PASS, "removal": "blocked"}, "装上后拆不出"),
    ({"path": PASS, "press": PASS, "removal": "blocked", "sight": UNCHECKED}, "装上后拆不出；另有 1 项没查"),
    ({"path": UNCHECKED, "press": "double_tight", "removal": "blocked"}, "难装，装上后拆不出；pin 插入路线没查"),
    ({"entry": UNCHECKED, "press": UNCHECKED, "removal": "blocked"}, "装上后拆不出；pin 找孔等 2 项没查"),
    # what does not go together at all says nothing about how hard it is
    ({"path": "blocked", "press": "double_tight", "removal": "blocked"}, "装不上"),
    ({"press": "clash", "sight": UNCHECKED}, "装不上；另有 1 项没查"),
])
def test_conclusion_of_a_step(tmp_path, status, want):
    assert conclusion(load(build(tmp_path, PARTS, HOLES)), _items(**status)) == want


def _blocked(by, *left):
    return [failed("9.path", "9", "", "blocked", "", {}, [], evidence=lambda: Evidence([by], [], [measured("remaining", "", 1)], [], [])),
            *(Item(f"9.{c}", "9", "", UNCHECKED, "") for c in left)]


@pytest.mark.parametrize("label, by, want", [
    ("销 Φ2×12", "线夹（后加的）", "销 Φ2×12 被线夹挡住，装不上；另有 1 项没查"),
    ("左边的长长长长长长长长长长长长长销", "线夹", "被挡住，装不上；另有 1 项没查"),
])
def test_conclusion_names_what_is_in_the_way(tmp_path, label, by, want):
    root = build(tmp_path, PARTS, HOLES)
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["parts"]["pin"]["label"], d["parts"]["low"]["label"] = label, by
    f.write_text(json.dumps(d), encoding="utf-8")
    assert conclusion(load(root), _blocked("low", "sight")) == want


@pytest.mark.parametrize("name, want", [
    ("original", "难装，装上后拆不出；左内连杆放入路线等 3 项没查"),
    ("fix_slip_boss", "装上后拆不出；左内连杆放入路线等 5 项没查"),
    ("fix_slip_boss_clip", "左 A 销 Φ2×12 被线夹挡住，装不上；另有 6 项没查"),
])
def test_headline_of_step_14_and_of_two_repairs(tmp_path, name, want):
    """The sentences agreed on for the page, which shows them as they are."""
    pkg = load(VARIANTS[name](tmp_path / "p"))
    assert headline(pkg, run_checks(pkg)) == want


def test_parts_that_only_differ_in_the_remark_keep_it(tmp_path):
    x = box(5, 9, -2, 2, 2, 8)
    root = build(tmp_path, {**PARTS, "x": x}, HOLES, after=[{"id": "10", "action": "place", "part": "x"}])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["parts"]["x"]["label"], d["parts"]["low"]["label"], d["parts"]["top"]["label"] = "连杆（左）", "连杆（右）", "盖（新）"
    f.write_text(json.dumps(d), encoding="utf-8")
    pkg = load(root)
    assert conclusion(pkg, run_checks(pkg, "10")) == "连杆（左）被盖、连杆（右）挡住，装不上；另有 2 项没查"


def test_conclusion_never_says_it_goes_together(tmp_path):
    pkg = load(build(tmp_path, PARTS, HOLES))
    for s in ({"path": PASS}, {"path": PASS, "removal": "blocked"}, {"press": "double_tight"}, {"sight": UNCHECKED}):
        assert not any(w in conclusion(pkg, _items(**s)) for w in ("能装上", "压得进"))


def test_part_of_a_step_is_never_called_good(tmp_path):
    pkg = load(build(tmp_path, PARTS, HOLES))
    assert conclusion(pkg, _items(path=PASS), ["9"]) == "已查的都通过（只查了动作 9）"
    assert conclusion(pkg, _items(path=PASS, removal="blocked"), ["9"]) == "装上后拆不出（只查了动作 9）"


def test_headline_of_many_steps_keeps_the_worst(tmp_path):
    pkg = load(build(tmp_path, PARTS, HOLES))
    pkg.plan = [{"id": str(n), "name": "", "desc": ""} for n in range(1, 9)]
    many = [failed(f"{n}.press", str(n), "", "clash" if n == 7 else "double_tight", "", {}, []) for n in range(1, 8)]
    many.append(failed("6.removal", "6", "", "blocked", "", {}, []))        # hard and stuck is worse than hard
    text = headline(pkg, many + [Item("8.sight", "8", "", UNCHECKED, "")], not_done=0)
    assert "第 7 步：装不上" in text and "第 6 步" in text and "第 3 步" in text and "第 4 步" not in text
    assert text.endswith("另有 2 步有不通过；其他步骤还有 1 项没查（其中视线 1）")
    six = [failed(f"{n}.press", str(n), "", "double_tight", "", {}, []) for n in range(1, 7)]
    assert headline(pkg, [*six, *(Item(f"{n}.sight", str(n), "", UNCHECKED, "") for n in range(1, 7))]).endswith("另有 1 步有不通过；其他步骤还有 1 项没查（其中视线 1）；其余 2 步未查")       # as the first line counts them
    assert headline(pkg, [Item("8.sight", "8", "", UNCHECKED, "")]) == "已查的都通过；视线没查"
    assert headline(pkg, [Item("8.path", "8", "", PASS, "")]) == "这一步检查全部通过"


@pytest.mark.parametrize("action, step", [("14a", "14"), ("14", "14"), ("3.2b", "3.2"), ("base", "base"), ("9ab", "9")])
def test_step_of_an_action(tmp_path, action, step):
    assert load(build(tmp_path, PARTS, HOLES)).plan_step(action) == step


def test_report_and_summary_carry_it(tmp_path):
    r = check_assembly(build(tmp_path, PARTS, HOLES, **HOLD), images=False)
    assert set(r["counts_by_category"]) == set(CATEGORY_ZH) and sum(r["counts_by_category"].values()) == r["counts"]["fail"] > 0
    loc = next(i for i in r["items"] if i["id"] == "8b.locating")
    assert loc["category_zh"] == "难装" and [s["key"] for s in loc["suggestions"]] == ["hold_and_probe", "add_locator"]
    assert r["headline"] in r["summary_zh"] and "❌ 难装" in r["summary_zh"]
    for s in loc["suggestions"]:
        assert s["text"] in r["summary_zh"]


def test_other_pins_on_the_same_hold_are_dependencies(tmp_path):
    two = {"top": plate(7, 10) - cyl(1.1, 6, 11, 5), "low": plate(0, 3) - cyl(1.1, -1, 4, 5), "pin2": cyl(1.0, -1, 11, 5)}
    more = [hole(i, p, a, b) for i, p, a, b in (("t2", "top", 10, 7), ("c", "low", 3, 0))]
    for h in more:
        h["from"][0] = h["to"][0] = 5
    root = build(tmp_path, two, HOLES + more, through=["a", "b"], insert=HOLD["insert"],
                 before=[HOLD["before"][0], {**HOLD["before"][1], "for_holes": ["b", "c"]}],
                 after=[{"id": "10", "action": "insert", "part": "pin2", "axis": {"point": [5, 0, 10], "dir": [0, 0, -1]},
                         "approach_mm": 10, "through": ["t2", "c"], "aligned_by": "8b", "removal_tool": "rod"}])
    entry = next(i for i in check_assembly(root, images=False)["items"] if i["id"] == "9.entry")
    assert "steps.10" in entry["depends_on"]


def test_tool_that_is_only_too_short_needs_no_reprint(tmp_path):
    r = check(build(tmp_path, PARTS, HOLES, tool_reach=5.0))["removal"]
    assert r.status == FAIL and [(s["key"], s["kind"]) for s in r.suggestions] == [("longer_tool", "no_reprint"), ("tool_channel", "change_model")]


def test_pin_on_the_bottom_of_a_blind_hole_gets_a_channel(tmp_path):
    cup = {"cup": box(-10, 10, -10, 10, -5, 10) - cyl(1.1, -1, 11)}
    r = check(build(tmp_path, cup, [hole("a", "cup", 10, -1)], pin=cyl(1.0, -1, 10)))["removal"]
    assert r.status == FAIL and [s["key"] for s in r.suggestions] == ["tool_channel"]


def test_tool_has_to_fit_the_holes_before_too(tmp_path):
    """Thin enough for the part that is held, too thick for the plate above it."""
    parts = {"top": plate(7, 10, 2.0), "low": plate(0, 3, 2.4)}
    root = build(tmp_path, parts, [TIGHT[0], hole("b", "low", 3, 0, 2.4)], **HOLD)
    f = root / "assembly.json"
    f.write_text(f.read_text(encoding="utf-8").replace("1.7", "2.1"), encoding="utf-8")
    assert "比孔细的杆" in check(root, "8b")["locating"].suggestions[0]["text"]


def test_what_a_failure_leaves_open_is_said(tmp_path):
    """Tight at once is found first; the rest of the check must not vanish behind it."""
    wide = [TIGHT[0], hole("b", "low", 3, 0, 2.0, "tight", range=[1.85, 2.0])]
    root = build(tmp_path, {**BOTH_TIGHT, "far": box(20, 25, 0, 5, 0, 5)}, wide)
    (root / "far.step").unlink()
    r = check(root)["press"]
    assert r.failure == "double_tight"
    assert any("b 做到最小就压不进" in u for u in r.unknowns) and any("far.step" in u and "可能不止这些" in u for u in r.unknowns)


def test_layers_that_could_not_be_judged_are_said(tmp_path):
    parts = {"top": plate(7, 10), "mid": plate(4, 6), "low": plate(0, 3)}
    holes = [HOLES[0], hole("m", "mid", 6, 4), HOLES[1]]
    root = build(tmp_path, parts, holes, before=[{"id": "7", "action": "place", "part": "mid"}, *HOLD["before"]], insert=HOLD["insert"])
    r = check(root)["entry"]
    assert r.failure == "loose_part" and any(u.startswith("m 的位置偏差算不出") for u in r.unknowns)


def test_failure_stands_when_its_numbers_cannot_be_put_together(tmp_path, monkeypatch):
    from pac import context, fits
    monkeypatch.setattr(fits, "span", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(context.StepContext, "snug_on_the_way", property(lambda self: 1 / 0))
    r = check(build(tmp_path, BOTH_TIGHT, TIGHT))["press"]
    assert r.status == FAIL and r.failure == "double_tight"
    assert any("没整理出来" in u for u in r.unknowns) and any("没算出来" in u for u in r.unknowns)


def test_headline_of_a_part_says_so_without_a_failure(tmp_path):
    pkg = load(VARIANTS["original"](tmp_path / "p"))
    assert headline(pkg, run_checks(pkg, "14a")) == "还不能下结论：左内连杆放入路线等 2 项没查（只查了动作 14a）"


def test_tool_is_a_dependency_of_what_it_is_suggested_for(tmp_path):
    items = {i["id"]: i for i in check_assembly(build(tmp_path, PARTS, HOLES, **HOLD), images=False)["items"]}
    assert "tools.rod" in items["8b.locating"]["depends_on"] and "tools.rod" in items["9.entry"]["depends_on"]
