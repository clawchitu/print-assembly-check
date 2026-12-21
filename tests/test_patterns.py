"""Things there are several of: written once, checked one by one, told in one line where they are the same."""
import hashlib
import json

import build123d as bd
import pytest
from synth import box, build, cyl, hole

from pac.core import PASS, UNCHECKED
from pac.engine import check_assembly, select_steps
from pac.package import PackageError, load
from pac.report import _alike, summary_zh

FOUR = [[8, 0, 0], [0, 8, 0], [-8, 0, 0], [0, -8, 0]]


def _plate(z0, z1, bores):
    p = box(-14, 14, -14, 14, z0, z1)
    for (x, y, _), r in zip(FOUR, bores):
        p -= bd.Pos(x, y, 0) * cyl(r, z0 - 1, z1 + 1)
    return p


def four(root, low=(1.1,) * 4, plan=("1", "24"), change=lambda d: None, **insert):
    """Two plates and four pins of one pattern."""
    build(root, {"top": _plate(7, 10, (1.1,) * 4), "low": _plate(0, 3, low), **{f"p#{k}": bd.Pos(*by) * cyl(1.0, -1, 11) for k, by in enumerate(FOUR, 1)}},
          [hole("a", "top", 10, 7), hole("b", "low", 3, 0)], installed=["top", "low"], pin=cyl(1.0, 90, 102),
          after=[{"id": "x", "action": "place", "part": f"p#{k}"} for k in range(1, 5)])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    pin = d["steps"][1]
    d["schema"], d["patterns"], d["plan"] = "pac.assembly/2", {"four": FOUR}, [{"id": n, "name": n} for n in plan]
    d["steps"] = [d["steps"][0], {**pin, "id": "24c", "title": "四颗销", "part": "p", "repeat": "four", **insert}]
    del d["parts"]["pin"]
    for k in range(1, 5):
        d["parts"][f"p#{k}"]["spec"] = "pin"
    for h in d["holes"]:
        h["repeat"] = "four"
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return root


def test_repeat_is_written_out(tmp_path):
    pkg = load(four(tmp_path))
    assert [(s.id, s.part, s.title) for s in pkg.steps[1:]] == [(f"24c#{k}", f"p#{k}", f"四颗销（{k}/4）") for k in range(1, 5)]
    assert [s.raw["axis"]["point"] for s in pkg.steps[1:]] == [[x, y, 10] for x, y, _ in FOUR]
    assert [s.raw["through"] for s in pkg.steps[1:]] == [[f"a#{k}", f"b#{k}"] for k in range(1, 5)]
    assert {n: (h.start, h.end) for n, h in pkg.holes.items()} == {
        f"{n}#{k}": ((x, y, a), (x, y, b)) for n, a, b in (("a", 10, 7), ("b", 3, 0)) for k, (x, y, _) in enumerate(FOUR, 1)}
    assert "repeat" in pkg.data["holes"][0] and len(pkg.data["steps"]) == 2         # the description stays as it was written
    assert {pkg.plan_step(s.id) for s in pkg.steps[1:]} == {"24"}
    pkg.plan = None
    assert pkg.plan_step("24c#2") == "24"
    for asked, n in (("24", 4), ("24c", 4), ("24c#2", 1)):
        assert len(select_steps(pkg, asked)) == n
    with pytest.raises(ValueError):
        select_steps(pkg, "2")


def test_four_that_are_the_same_take_one_line_each_check(tmp_path):
    r = check_assembly(four(tmp_path))
    c = r["counts"]
    assert c["fail"] == 0 and c["pass"] % 4 == 0 and c["unchecked"] == 8
    assert r["coverage"]["standing_unchecked"] == {"total": 8, "by_check": {"sight": 4, "print_fit": 4, "head": 0, "tool": 0}}
    assert "未查 8（其中视线、打印后松紧 8）" in r["verdict"]["first_line"]
    assert r["headline"] == "已查的都通过；视线、打印后松紧没查" and r["overall"] == UNCHECKED
    text = r["summary_zh"]
    assert text.count("## 第 24c 步 ×4：四颗销\n") == 1 and text.count("- ✅") == c["pass"] // 4 + 1 and text.count("- ⬜") == 2
    # the last of them has nothing coming after it
    assert "（24c#1、24c#2、24c#3）：" in text and "（24c#4）：" in text and "哪一步都没查" not in text
    assert r["actions"]["24c#3"]["repeat_of"] == "24c" and r["actions"]["1"]["repeat_of"] is None
    assert [i["images"] for i in r["items"] if i["check"] == "path"] == [[f"section_24c-{k}.png"] for k in range(1, 5)]
    assert not [p for p in r["images"] if "#" in p]


def test_the_one_that_differs_has_a_line_of_its_own(tmp_path):
    r = check_assembly(four(tmp_path, low=(1.1, 1.1, 0.9, 1.1)), images=False)
    fits = [line for line in r["summary_zh"].splitlines() if "每层配合" in line or "孔和说明" in line]
    assert any("（24c#3）" in line for line in fits) and any("（24c#1、24c#2、24c#4）" in line for line in fits)
    assert r["overall"] != PASS
    one = check_assembly(tmp_path, step="24c#3", images=False)
    assert "## 第 24c#3 步：四颗销（3/4）" in one["summary_zh"] and {i["step"] for i in one["items"]} == {"24c#3"}


def test_what_is_never_checked_is_said_once_for_all_steps(tmp_path):
    r = check_assembly(four(tmp_path), images=False)
    more = [{**i, "id": i["id"].replace("24c#1", "30"), "step": "30", "plan_step": "30"} for i in r["items"] if i["step"] == "24c#1"]
    r["items"] += more
    r["actions"]["30"] = {"title": "另一颗"}
    text = summary_zh(r)
    assert text.count("- ⬜") == 2 and " ×5（24c ×4、30）：" in text and text.index("哪一步都没查") > text.index("## 第 30 步：另一颗")
    more[-1]["summary"] = "别的原因"                      # another reason stays with its step
    assert "×4：别的原因" not in summary_zh(r) and summary_zh(r).count("- ⬜") == 3


def test_parts_with_the_same_label_are_not_taken_for_one(tmp_path):
    def ribs(d):
        for n, x in (("rib_l", 8), ("rib_r", -8)):
            for end, (a, b) in {"": (-9, -6), "_top": (20, 23)}.items():
                file = tmp_path / f"{n}{end}.step"
                bd.export_step(box(x - 2, x + 2, -2, 2, a, b), str(file))
                d["parts"][n + end] = {"file": file.name, "label": "加强筋", "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}
                d["steps"][0]["installed"].append(n + end)
    text = check_assembly(four(tmp_path, change=ribs), images=False)["summary_zh"]
    lines = [line for line in text.splitlines() if "拆不出" in line and line.startswith("- ")]
    assert [("24c#1" in line, "24c#3" in line) for line in lines] == [(True, False), (False, True)]


def test_same_trouble_in_the_same_hole_of_each_is_said_once(tmp_path):
    """Every item names its own hole, b#1, b#2: that is no difference. Holes that are only called the same are."""
    lines = [x for x in check_assembly(four(tmp_path / "a", change=lambda d: d["holes"][1].update(diameter={"value": 2.5, "source": "model"})), images=False)["summary_zh"].splitlines()
             if "孔和说明对得上" in x]
    assert len(lines) == 1 and "装不上" in lines[0]


def _told(summaries, **more):
    rows = [{"id": f"9#{k}.fits", "step": f"9#{k}", "status": "pass", "status_zh": "通过", "category_zh": None, "title": "t", "summary": s,
             "suggestions": [], "unknowns": [], "where": None, "details": {}} | {n: v[k - 1] for n, v in more.items()} for k, s in enumerate(summaries, 1)]
    return [[i["step"][2:] for i in same] for same in _alike(rows, lambda i: "fits", {"nut#1", "nut#2", "rib"})]


def test_what_counts_as_the_same(tmp_path):
    assert _told(["差 0.021", "差 0.0249"]) == [["1", "2"]] and _told(["差 0.02", "差 0.03"]) == [["1"], ["2"]]
    way = [{"kind": "reprint", "verified": True, "text": t} for t in "ab"]
    assert _told(["x", "x"], suggestions=[[way[0]], [way[1]]]) == [["1"], ["2"]] and _told(["x", "x"], unknowns=[["a"], ["b"]]) == [["1"], ["2"]]
    assert _told(["x", "x"], details=[{"p": ["nut#1"]}, {"p": ["nut#2"]}]) == [["1", "2"]]            # each one's own nut
    assert _told(["x", "x"], details=[{"p": "nut#1"}, {"p": "rib"}]) == [["1"], ["2"]]


def test_group_with_nothing_left_to_say_has_no_heading(tmp_path):
    r = check_assembly(four(tmp_path), images=False)
    r["items"] += [{**i, "id": i["id"].replace("24c#1", "30"), "step": "30", "plan_step": "30"} for i in r["items"] if i["step"] == "24c#1"]
    r["actions"]["30"] = {"title": "另一颗"}
    assert "## 第 24c 步" in summary_zh(r) and "## 第" not in summary_zh(r, passed=False)


def test_a_nut_in_every_one_of_them(tmp_path):
    def nuts(d):
        for k in range(1, 5):
            d["parts"][f"low#{k}"] = {"file": f"low{k}.step"}
            bd.export_step(bd.Pos(*FOUR[k - 1]) * (box(-2, 2, -2, 2, 0, 3) - cyl(1.1, -1, 4)), str(tmp_path / f"low{k}.step"))
        d["steps"][0]["installed"] = ["top"] + [f"low#{k}" for k in range(1, 5)]
        del d["parts"]["low"]
    pkg = load(four(tmp_path, change=nuts))
    assert [pkg.holes[f"b#{k}"].part for k in range(1, 5)] == [f"low#{k}" for k in range(1, 5)]


def test_mistake_after_a_repeated_step_is_named_where_it_was_written(tmp_path):
    with pytest.raises(PackageError, match=r"steps\[2\] \(30\)"):
        load(four(tmp_path, change=lambda d: d["steps"].append({"id": "30", "action": "place", "part": "nope"})))


def test_hold_lines_up_all_of_them(tmp_path):
    def change(d):
        d["steps"].insert(1, {"id": "24b", "action": "hold", "part": "top", "for_holes": ["a"]})
    pkg = load(four(tmp_path, change=change, aligned_by="24b"))
    assert pkg.steps[1].raw["for_holes"] == [f"a#{k}" for k in range(1, 5)] and pkg.steps[4].aligned_by == ["24b"]


@pytest.mark.parametrize("change, match", [
    (lambda d: d.update(schema="pac.assembly/1", plan=None), "unknown field"),
    (lambda d: d["holes"][1].pop("repeat"), "is not repeated by 'four'"),
    (lambda d: d["steps"][1].pop("repeat"), "is there 4 times"),
    (lambda d: d["steps"][1].update(repeat="five"), "unknown pattern"),
    (lambda d: d["holes"][0].update(repeat=["four"]), "unknown pattern"),
    (lambda d: d["patterns"].update(four=FOUR[:1]), "at least two"),
    (lambda d: d["patterns"].update(four=[*FOUR[:3], [0, 0]]), r"patterns.four\[3\]"),
    (lambda d: d["patterns"].update(four=[*FOUR[:3], FOUR[0]]), "the same"),
    (lambda d: d.update(patterns=[FOUR]), "patterns: must be"),
    (lambda d: d["steps"][0].update(repeat="four"), "only an insert"),
    (lambda d: d["steps"][1].update(id="24c#1"), "may only have"),
    (lambda d: d["parts"].pop("p#4"), "unknown part 'p#4'"),
    (lambda d: d["steps"].insert(0, {"id": "24C-1", "action": "state", "installed": ["top"]}), "same picture"),
    (lambda d: d["holes"].append({**d["holes"][0], "id": "a#1"}), "must not have a '#'"),
    (lambda d: d["holes"].append({f: v for f, v in d["holes"][0].items() if f != "repeat"} | {"id": "a#1"}), "duplicate id"),
    (lambda d: d["holes"].append({f: v for f, v in d["holes"][0].items() if f != "repeat"}), "the same id twice"),
    (lambda d: d["steps"].append({"id": "24C", "action": "state", "installed": ["top"]}), "the same id twice"),
    (lambda d: d["patterns"].update(five=FOUR), "nothing is repeated by it"),
])
def test_pattern_that_cannot_be_used_is_refused(tmp_path, change, match):
    def without_plan(d):
        d.pop("plan")
        change(d)
        if d.get("plan", 1) is None:
            d.pop("plan")
    with pytest.raises(PackageError, match=match):
        load(four(tmp_path, change=without_plan))
