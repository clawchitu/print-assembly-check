"""The said sizes of a head and of a washer against what is drawn."""
import json

import build123d as bd
import pytest
from synth import cyl
from test_later import MM
from test_screws import SCREW, screwed, with_washer, ring

from pac.core import FAIL, PASS, UNCHECKED


def said(sizes, **more):
    def change(d):
        name = d["steps"][-1]["part"]
        spec = d["parts"][name]["spec"]
        d["standard_parts"][spec] |= {k: (v if isinstance(v, dict) else MM | {"value": v}) for k, v in sizes.items()}
    return change


def pin(root, sizes, shape=SCREW, **kw):
    return screwed(root, change=said(sizes), pin=shape, **kw)["pin"]


HEX = cyl(1.0, -1, 10) + bd.Pos(0, 0, 10) * bd.extrude(bd.RegularPolygon(2, 6), 1.4)
COLLAR = cyl(1.0, -1, 10) + cyl(2.5, 10, 10.5) + cyl(1.9, 10.5, 11.4)
SINK = cyl(1.0, -1, 10.2) + bd.Pos(0, 0, 10.7) * bd.Cone(1.0, 1.9, 1.0) + cyl(1.9, 11.2, 11.4)
UNDERCUT = cyl(1.0, -1, 10.2) + bd.Pos(0, 0, 10.1) * bd.Cone(1.7, 1.9, 0.2) + cyl(1.9, 10.2, 11.4)
DOME = cyl(1.0, -1, 10) + bd.fillet(cyl(1.9, 10, 11.4).edges().group_by(bd.Axis.Z)[-1], 0.5)


@pytest.mark.parametrize("shape, sizes, status, word", [
    (SCREW, {"head_diameter": 3.8, "head_height": 1.4}, PASS, "也一致"),
    (DOME, {"head_diameter": 3.8, "head_height": 1.4}, PASS, "也一致"),                            # rounded on top
    (SCREW, {"head_diameter": MM | {"value": 4.0, "range": [3.7, 4.0]}}, PASS, "也一致"),
    (SCREW, {"head_diameter": 3.3}, FAIL, "说明写 3.3，模型是 3.80"),
    (SCREW, {"head_diameter": 5.0}, FAIL, "说明写 5，模型是 3.80"),
    (SCREW, {"head_diameter": 3.8, "head_height": 2.0}, FAIL, "头的高度：说明写 2，模型是 1.40"),
    (cyl(1.0, -1, 11.4), {"head_diameter": 3.8}, FAIL, "模型里没有头"),
    (cyl(1.0, -1, 11.4), {"head_height": 1.4}, UNCHECKED, "没法核对"),                               # what is the head?
    (HEX, {"head_diameter": 4.0}, UNCHECKED, "没法核对"),                                           # nothing round to measure
    (COLLAR, {"head_diameter": 3.8, "head_height": 0.9}, PASS, "也一致"),                          # a washer drawn along with it
    (COLLAR, {"head_diameter": 5.0}, FAIL, "模型是 3.80"),
    (SCREW, {"head_diameter": {"value": 3.8, "source": "estimated"}}, UNCHECKED, "头的直径是估的"),
    (SCREW, {"head_diameter": {"value": 4.4, "source": "estimated"}}, UNCHECKED, "头的直径是估的"),
    (SINK, {"head_diameter": 3.8, "head_height": 1.2}, UNCHECKED, "头的高度说明里写了"),
    (UNDERCUT, {"head_height": 1.4, "head_diameter": 3.8}, UNCHECKED, "头的高度说明里写了"),
    (HEX + cyl(1.7, 9.8, 10), {"head_diameter": 4.0}, UNCHECKED, "没法核对"),                       # on its washer face
    (SCREW, {"thickness": 1.0}, UNCHECKED, "没法核对")])                                            # not a size of a screw
def test_head(tmp_path, shape, sizes, status, word):
    r = pin(tmp_path, sizes, shape)
    assert r.status == status and word in r.summary
    assert status != FAIL or (r.failure == "pin_mismatch" and r.evidence.measurements)


def test_head_of_a_rough_model_is_not_compared(tmp_path):
    assert screwed(tmp_path, change=said({"head_diameter": 3.8}), models={"pin": "envelope"})["not_yet"].status == UNCHECKED


@pytest.mark.parametrize("sizes, status, word", [
    ({"outer_diameter": 5, "inner_diameter": 2.2, "thickness": 1}, PASS, "也一致"), ({"outer_diameter": 7}, FAIL, "外径"),
    ({"inner_diameter": 2.6}, FAIL, "内径"), ({"thickness": 0.5}, FAIL, "厚度"), ({"head_diameter": 5}, UNCHECKED, "没法核对")])
def test_washer(tmp_path, sizes, status, word):
    import pac.package as package
    with_washer(tmp_path, ring())
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["parts"]["ring"].update(kind="standard", spec="w")
    d["standard_parts"]["w"] = {k: MM | {"value": v} for k, v in sizes.items()}
    f.write_text(json.dumps(d), encoding="utf-8")
    from pac.engine import run_checks
    r = next(i for i in run_checks(package.load(tmp_path)) if i.check == "pin")
    assert r.status == status and word in r.summary
