"""A size that is a guess and decides where parts are: both ends of its range."""
import json

import pytest
from synth import box, build, cyl, hole, plate

from pac.core import FAIL, LOW, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.package import load

BASE = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
X = 60.0
SCREW = cyl(1.0, 6, 10, X, 0) + cyl(2.0, 10, 12, X, 0)


def stack(root, range_=(4.5, 5.5), lid=14.0, slot=False, models=(), change=None, more=(), arm=1.1):
    """A motor (0..4), a horn on it (5..8), and an arm (8..10) that a screw ties to the horn; a lid `lid` high over it all, on the same base."""
    parts = {**BASE, "motor": box(X - 8, X + 8, -8, 8, 0, 4), "horn": box(X - 4, X + 4, -4, 4, 5, 8) - cyl(0.8, 4, 9, X, 0), "arm": box(X - 6, X + 20, -4, 4, 8, 10) - cyl(arm, 7, 11, X, 0),
             "lid": box(X - 20, X + 30, -10, 10, lid, lid + 2), "scr": SCREW, **dict(more)}
    holes = [*HOLES, *([] if slot else [hole("free", "arm", 0, 0, 2.2, "slip") | {"from": [X, 0, 10], "to": [X, 0, 8]}]), hole("grip", "horn", 0, 0, 1.6, "self_tap") | {"from": [X, 0, 8], "to": [X, 0, 5]}]
    build(root, parts, holes, through=["a", "b"], installed=[*BASE])
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["scr"].update(kind="standard", spec="scr")
    d["standard_parts"]["scr"] = {"diameter": {"value": 2.0, "source": "drawing"}, "length": {"value": 4, "source": "drawing"}}
    for n, m in dict(models).items():
        d["parts"][n].update(kind="bought", model=m)
    d["steps"][0]["installed"] += ["motor", "lid"]
    d["steps"] += [{"id": "20", "action": "place", "part": "horn"}, {"id": "21", "action": "place", "part": "arm"},
                   {"id": "22", "action": "insert", "part": "scr", "axis": {"point": [X, 0, 10], "dir": [0, 0, -1]}, "through": ["grip"] if slot else ["free", "grip"]},
                   *({"id": f"3{k}", "action": "place", "part": n} for k, n in enumerate(dict(more)))]
    d["stackups"] = [{"id": "h", "label": "舵盘多高", "dim": {"value": 5, "source": "estimated"} | ({"range": list(range_)} if range_ else {}), "dir": [0, 0, 2], "moves": "horn", "relative_to": "motor"}]
    if change:
        change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    return {i.id: i for i in run_checks(load(root))}["stackup.h"]


def closer(i):
    return {(r["part"], r["beside"], r["end"]): r["gap_mm"] for r in i.details["closer"]}


def test_clear_at_both_ends(tmp_path):
    i = stack(tmp_path)
    assert i.status == PASS and i.step == "20" and i.details["moves_along"] == ["arm", "horn", "scr"]


@pytest.mark.parametrize("slot", [False, True])
def test_what_is_screwed_on_moves_along(tmp_path, slot):
    """The arm goes up with the horn, whether its hole is in the description or only its place under the head."""
    i = stack(tmp_path, (4.9, 6.5), lid=12.3, slot=slot)
    assert i.status == FAIL and i.category == LOW and "arm" in i.details["moves_along"]
    assert closer(i)["scr", "lid", "high"] is None and closer(i)["arm", "lid", "high"] == pytest.approx(0.8, abs=0.01) and i.details["worst_gap_mm"] == pytest.approx(0.8, abs=0.01)
    assert "会撞上" in i.summary and i.margin["value"] == 0 and i.margin["measure"] == "舵盘多高" and i.evidence.parts == ["lid"]


@pytest.mark.parametrize("high, status", [(5.98, PASS), (6.05, FAIL)])
def test_less_than_asked(tmp_path, high, status):
    """The screw ends 2 mm under the lid."""
    assert stack(tmp_path, (4.9, high)).status == status


def test_near_as_drawn_and_not_nearer_is_no_news(tmp_path):
    """Half a millimetre beside the arm, which slides past it."""
    def beside(d):
        d["steps"][0]["installed"].append("post")
        d["steps"].pop()
    assert stack(tmp_path / "x", (4.8, 5.2), more={"post": box(X + 20.5, X + 25, -4, 4, 0, 13.9)}, change=beside).status == PASS


def test_part_tied_to_neither(tmp_path):
    i = stack(tmp_path, more={"cap": box(X + 10, X + 14, -4, 4, 10, 13)})
    assert i.status == UNCHECKED and "cap 没写固定在哪一边" in i.reason and i.details["tied_to_neither"] == ["cap"]


@pytest.mark.parametrize("model", ["envelope", "schematic"])
def test_rough_part(tmp_path, model):
    i = stack(tmp_path, (4.9, 6.5), lid=12.3, models={"lid": model})
    assert i.status == UNCHECKED and "模型不准" in i.reason


def test_no_range(tmp_path):
    i = stack(tmp_path, None)
    assert i.status == UNCHECKED and "没写误差范围" in i.reason


def test_tied_another_way_round(tmp_path):
    def change(d):
        d["steps"][0]["installed"] += ["horn", "arm"]
        d["steps"] = [s for s in d["steps"] if s["id"] not in ("20", "21")]
    i = stack(tmp_path, change=change)
    assert i.status == UNCHECKED and "分不出谁动谁不动" in i.reason


def test_part_that_cannot_be_read(tmp_path):
    assert stack(tmp_path, change=lambda d: d["parts"]["lid"].update(sha256="0" * 64)).status == UNCHECKED


def test_report(tmp_path):
    stack(tmp_path, (4.9, 6.5), lid=12.3)
    r = check_assembly(tmp_path, images=False)
    i = next(i for i in r["items"] if i["id"] == "stackup.h")
    assert i["check"] == "stackup" and i["plan_step"] == "20" and {"stackups", "limits", "steps.22", "parts.lid"} <= set(i["depends_on"]) and i["anchors"]
    assert "走到两头" in (tmp_path / "report" / "summary.md").read_text(encoding="utf-8")


def test_part_that_goes_with_what_it_is_next_to(tmp_path):
    """It is near nothing of the other side, so it does not matter that nobody said what holds it."""
    i = stack(tmp_path, more={"cap": box(X + 10, X + 14, -4, 4, 10, 12)})
    assert i.status == PASS and i.details["tied_to_neither"] == []
