"""A size that is a guess and decides where parts are: both ends of its range."""
import json

import build123d as bd
import pytest
from synth import box, build, cyl, hole, plate

from pac.core import FAIL, LOW, PASS, UNCHECKED
from pac.engine import check_assembly, run_checks
from pac.geom import digest
from pac.package import load

BASE = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]
X = 60.0
SCREW = cyl(1.0, 6, 10, X, 0) + cyl(2.0, 10, 12, X, 0)


def stack(root, range_=(4.5, 5.5), lid=14.0, slot=False, models=(), change=None, more=(), arm=1.1, arm_more=None):
    """A motor (0..4), a horn on it (5..8), and an arm (8..10) that a screw ties to the horn; a lid `lid` high over it all, on the same base."""
    parts = {**BASE, "motor": box(X - 8, X + 8, -8, 8, 0, 4), "horn": box(X - 4, X + 4, -4, 4, 5, 8) - cyl(0.8, 4, 9, X, 0), "arm": box(X - 6, X + 20, -4, 4, 8, 10) - cyl(arm, 7, 11, X, 0) + (arm_more or []),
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


def test_into_what_it_is_measured_from(tmp_path):
    """The horn is 1 mm over the motor; how near is what the size says, but not through it."""
    i = stack(tmp_path, (3.5, 5.1))
    assert i.status == FAIL and closer(i)["horn", "motor", "low"] is None


def test_between_the_two_ends(tmp_path):
    """Sideways past a thin rib: clear at both ends, not in between."""
    def sideways(d):
        d["steps"][0]["installed"].append("rib")
        d["steps"] = [s for s in d["steps"] if s["id"] != "30"]
        d["stackups"][0] |= {"dir": [1, 0, 0], "dim": {"value": 5, "source": "estimated", "range": [4.9, 40]}}
    i = stack(tmp_path, more={"rib": box(X + 25, X + 26, -4, 4, 8, 9)}, change=sideways)
    assert i.status == FAIL and closer(i)["arm", "rib", "high"] is None and i.details["closer"][0]["size_mm"] < 40


@pytest.mark.parametrize("bump, want", [(0.03, FAIL), (0, PASS)])
def test_thin_rib_on_what_it_slides_along(tmp_path, bump, want):
    """The arm slides under a shelf, a foot 0.05 wide on it in a groove of the shelf; 13.33 mm on, a rib as thin hangs into the way of the foot."""
    def sideways(d):
        d["steps"][0]["installed"].append("shelf")
        d["steps"] = [s for s in d["steps"] if s["id"] != "30"]
        d["stackups"][0] |= {"dir": [1, 0, 0], "dim": {"value": 5, "source": "estimated", "range": [4.9, 20]}}
    shelf = box(X + 19, X + 60, -4, 4, 10, 12) - box(X + 18, X + 61, -3, 3, 9, 11)
    foot = box(X + 19.5, X + 19.55, -0.5, 0.5, 9.5, 10.5)
    rib = box(X + 32.83, X + 32.88, -2, 2, 10.5 - bump, 11.5)
    i = stack(tmp_path, more={"shelf": shelf + rib}, change=sideways, arm_more=foot)
    assert i.status == want and (want == PASS or closer(i)["arm", "shelf", "high"] is None and i.details["closer"][0]["size_mm"] == pytest.approx(18.3, abs=0.06))


def test_two_untied_parts_that_could_meet(tmp_path):
    """One stands on the arm, one hangs from the lid."""
    i = stack(tmp_path, (4.9, 6.9), lid=17, more={"cap": box(X + 10, X + 14, -4, 4, 10, 14), "hanger": box(X + 10, X + 14, -4, 4, 15, 17)})
    assert i.status == UNCHECKED and i.details["tied_to_neither"] == ["cap", "hanger"]


def test_pairs_that_overlap_as_drawn(tmp_path):
    def there(d):
        d["steps"][0]["installed"].append("bit")
        d["steps"] = [s for s in d["steps"] if s["id"] != "30"]
    i = stack(tmp_path, more={"bit": box(X + 10, X + 14, -4, 4, 9.5, 12)}, change=there)
    assert i.status == UNCHECKED and i.details["overlap_as_drawn"] == [["arm", "bit"]]


def test_plug_is_not_counted_in(tmp_path):
    def plugged(d):
        d["standard_parts"]["usb"] = {}
        d["steps"].append({"id": "40", "action": "connect", "plug": "usb", "to": "lid", "port": {"point": [X, 0, 14], "dir": [0, 0, 1], "source": "drawing"}})
    i = stack(tmp_path, change=plugged)
    assert i.status == UNCHECKED and "第 40 步插的插头" in i.reason


def test_screw_that_holds_both_does_not_take_the_arm_along(tmp_path):
    """The screw in the middle of a horn goes on into the motor: it neither moves nor ties the two together."""
    def middle(d):
        d["holes"].append({"id": "m", "part": "motor", "label": "m", "from": [X, 0, 4], "to": [X, 0, 1], "diameter": 1.6, "fit": "self_tap"})
        d["holes"].append({"id": "h", "part": "horn", "label": "h", "from": [X, 0, 8], "to": [X, 0, 5], "diameter": 2.2, "fit": "slip"})
        d["steps"] = [s for s in d["steps"] if s["id"] not in ("21", "22")]
        d["steps"] += [{"id": "22", "action": "insert", "part": "scr", "axis": {"point": [X, 0, 10], "dir": [0, 0, -1]}, "through": ["h", "m"]}, {"id": "23", "action": "place", "part": "arm"}]
    i = stack(tmp_path, change=middle)
    assert i.details["holds_both"] == ["scr"] and i.details["moves_along"] == ["horn"]


@pytest.mark.parametrize("ring", [False, True])
def test_overlap_with_what_it_is_measured_from(tmp_path, ring):
    """The shaft of the motor is drawn into the horn: then a boss beside it cannot be compared either."""
    def change(d):
        m = box(X - 8, X + 8, -8, 8, 0, 4) + box(X + 3, X + 4, -4, 4, 3, 4.7)
        if ring:
            m += cyl(3, 3, 5.5, X, 0) - cyl(2.4, 2, 6, X, 0)
        f = tmp_path / d["parts"]["motor"]["file"]
        bd.export_step(m, str(f))
        d["parts"]["motor"]["sha256"] = digest(f)
    i = stack(tmp_path, (4.5, 5.1), change=change)
    assert i.status == (UNCHECKED if ring else FAIL) and i.details["overlap_as_drawn"] == ([["horn", "motor"]] if ring else [])


@pytest.mark.parametrize("model, status", [("schematic", UNCHECKED), ("envelope", PASS)])
def test_sketch_nearly_in_the_way(tmp_path, model, status):
    """The head ends 1.05 mm under a lid that may be a millimetre lower than drawn."""
    assert stack(tmp_path, (4.9, 5.95), models={"lid": model}).status == status


@pytest.mark.parametrize("order", [(1, 2), (2, 1)])
@pytest.mark.parametrize("both", [True, False])
def test_link_on_pins(tmp_path, order, both):
    """Loose on a pin of each side it goes with neither, whichever pin comes first; on pins of the arm only it goes with the arm."""
    more = {"link": box(X + 10, X + 40, -3, 3, 10.2, 12.2) - cyl(1.1, 9, 13, X + 14, 0) - cyl(1.1, 9, 13, X + 36, 0),
            "p1": cyl(1.0, 8, 13, X + 14, 0), "p2": cyl(1.0, 8, 13, X + 36, 0), "br": box(X + 30, X + 40, -4, 4, 0, 10) - cyl(1.0, 7, 11, X + 36, 0)}

    def change(d):
        d["steps"][0]["installed"].append("br")
        d["steps"] = [s for s in d["steps"] if not s["id"].startswith("3")] + [{"id": "30", "action": "place", "part": "link"}]
        d["standard_parts"]["p"] = {"diameter": {"value": 2.0, "source": "drawing"}, "length": {"value": 5, "source": "drawing"}}
        f = tmp_path / d["parts"]["arm"]["file"]
        bd.export_step(box(X - 6, X + 20, -4, 4, 8, 10) - cyl(1.1, 7, 11, X, 0) - cyl(1.0, 7, 11, X + 14, 0), str(f))
        d["parts"]["arm"]["sha256"] = digest(f)
        for i in order:
            x, own = {1: (X + 14, "arm"), 2: (X + 36, "br")}[i]
            d["parts"][f"p{i}"].update(kind="standard", spec="p")
            d["holes"] += [{"id": f"l{i}", "part": "link", "label": "l", "from": [x, 0, 12.2], "to": [x, 0, 10.2], "diameter": 2.2, "fit": "slip"},
                           {"id": f"o{i}", "part": own, "label": "o", "from": [x, 0, 10], "to": [x, 0, 8], "diameter": 2.0, "fit": "tight"}]
            d["steps"].append({"id": f"3{i}", "action": "insert", "part": f"p{i}", "axis": {"point": [x, 0, 12.2], "dir": [0, 0, -1]}, "through": [f"l{i}", f"o{i}"] if both or i == 1 else [f"o{i}"]})
    i = stack(tmp_path, (5, 5.5), lid=16, more=more, change=change)
    assert ("link" in i.details["tied_to_neither"]) == both and ("link" in i.details["moves_along"]) != both
    assert i.status == (UNCHECKED if both else PASS)
