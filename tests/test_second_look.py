"""Problems set by somebody who did not write the engine, each with good cases that have to stay good."""
import json

import pytest
from synth import box, build, check, cyl, hole, plate

from pac.core import FAIL, PASS, UNCHECKED
from pac.geom import common_volume


def screwed(root, shaft=2.0, d=2.0, core=1.6, wide=2.6, head=1.9, pin=None, said=None, **size):
    """A screw of `shaft` through a wide hole into a thread of size `d`, drawn as a hole of `core`."""
    build(root, {"cover": plate(7, 10, wide), "base": plate(0, 3, core)}, [hole("a", "cover", 10, 7, wide, "loose"), hole("b", "base", 3, 0, d, "thread", **(said or {}))],
          pin=pin or cyl(shaft / 2, -1, 10) + cyl(head, 10, 11.4), diameter={"value": shaft, "source": "drawing", **size})
    f = root / "assembly.json"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}), encoding="utf-8")
    return check(root)


@pytest.mark.parametrize("shaft, status", [(2.0, PASS), (1.98, PASS), (1.96, PASS), (2.02, PASS), (1.87, UNCHECKED), (2.04, FAIL), (2.2, FAIL), (2.3, FAIL), (2.1, FAIL), (1.8, FAIL), (1.7, FAIL)])
def test_screw_of_another_size(tmp_path, shaft, status):
    i = screwed(tmp_path, shaft)["fits"]
    assert i.status == status, i.summary
    if status == FAIL:
        assert "不是一个规格" in i.summary and "公称 2.00" in i.summary and ("底孔的直径" in i.summary) == (shaft > 2) and ("咬不住" in i.summary) == (shaft < 2)
        off = next(m for m in i.evidence.measurements if m["key"] == "thread_off.b")
        assert off["value"] == pytest.approx(shaft - 2, abs=1e-6)
        assert any(x.get("measurement") == "thread_off.b" for x in i.evidence.limits)


@pytest.mark.parametrize("nominal, measured", [(1.6, 1.48), (2.5, 2.37), (3, 2.87), (4, 3.83), (5, 4.83), (6, 5.80), (8, 7.77), (10, 9.74), (12, 11.71)])
def test_real_screws_are_a_little_thin(tmp_path, nominal, measured):
    """About the thinnest that usual metric screws are made."""
    assert screwed(tmp_path, measured, nominal, 0.8 * nominal, wide=nominal + 0.6, head=nominal, source="measured")["fits"].status == PASS


@pytest.mark.parametrize("value, range_, status", [(2.0, [1.9, 2.1], UNCHECKED), (2.1, [2.0, 2.2], UNCHECKED), (2.2, [2.1, 2.3], FAIL), (1.95, [1.9, 2.0], PASS), (1.75, [1.7, 1.8], FAIL), (1.85, [1.8, 1.9], UNCHECKED)])
def test_size_of_a_screw_that_is_only_known_within_a_range(tmp_path, value, range_, status):
    i = screwed(tmp_path, value, range=range_, source="measured")["fits"]
    assert i.status == status, i.summary


@pytest.mark.parametrize("sizes, status", [([2.0, 2.02], PASS), ([2.0, 2.5], UNCHECKED), ([2.4, 2.6], FAIL), ([1.6, 1.8], FAIL), ([1.6, 2.6], UNCHECKED)])
@pytest.mark.usefixtures("alone")
def test_thread_whose_size_is_only_known_within_a_range(tmp_path, sizes, status):
    i = screwed(tmp_path, 2.0, sum(sizes) / 2, source="measured", said={"source": "estimated", "range": sizes})["fits"]
    assert i.status == status, i.summary


@pytest.mark.parametrize("value", [2.0, 2.05, 2.1])
def test_which_size_of_the_range_is_written_does_not_matter(tmp_path, value):
    """Nobody measured the screw, and the thread may be the next size up."""
    assert screwed(tmp_path, 2.0, value, said={"source": "estimated", "range": [2.0, 2.1]})["fits"].status == UNCHECKED


@pytest.mark.parametrize("sizes, core", [([1.9, 2.0], 1.6), ([1.6, 2.0], 1.5)])
def test_thread_that_may_be_large_enough_does_not_block(tmp_path, sizes, core):
    r = screwed(tmp_path, 2.0, sum(sizes) / 2, core=core, source="measured", said={"source": "estimated", "range": sizes})
    assert r["fits"].status == UNCHECKED and r["path"].status != FAIL


@pytest.mark.usefixtures("alone")
def test_what_shows_that_a_screw_is_of_another_size(tmp_path):
    """Also when the model of the screw is of no use; and it is not called a tight fit."""
    for name, pin in (("a", None), ("b", cyl(1, -1, 10) + cyl(1.9, 10, 11.4))):
        i = screwed(tmp_path / name, 2.2, pin=pin)["fits"]
        assert i.status == FAIL and any(m["key"] == "thread_off.b" for m in i.evidence.measurements) and i.evidence.anchors
        assert not any("紧" in x["text"] or "TypeError" in x["text"] for x in i.evidence.anchors) and "TypeError" not in str(i.unknowns)


@pytest.mark.usefixtures("alone")
def test_wall_of_a_thread_gives_way_up_to_its_size(tmp_path):
    assert screwed(tmp_path / "a", 2.0)["path"].status == PASS
    assert screwed(tmp_path / "b", 2.2)["path"].status == FAIL


@pytest.mark.parametrize("screw, thread", [(1.6, 1.7), (1.7, 1.8), (2.2, 2.3), (2.5, 2.6), (2.845, 3), (4.826, 5)])
def test_next_size_down_is_not_taken_for_a_thin_screw(tmp_path, screw, thread):
    assert screwed(tmp_path, screw, thread, 0.8 * thread, wide=thread + 0.6, head=thread)["fits"].status == UNCHECKED


def test_thin_screw_of_a_range_still_goes_in(tmp_path):
    r = screwed(tmp_path, 3.0, 3.0, 2.5, wide=3.6, head=3, source="measured", range=[2.9, 3.1])
    assert r["path"].status == PASS and r["fits"].status == UNCHECKED


def test_screw_of_another_size_is_not_said_to_be_pressed(tmp_path):
    r = screwed(tmp_path, 1.8)
    assert r["fits"].status == FAIL and "过盈" not in r["fits"].summary and r["press"].status != FAIL


@pytest.mark.parametrize("collar, status", [(2.4, FAIL), (2.04, FAIL), (2.02, PASS)])
def test_collar_does_not_go_into_a_thread(tmp_path, collar, status):
    pin = cyl(1, -1, 1.5) + cyl(collar / 2, 1.5, 10) + cyl(1.9, 10, 11.4)
    i = screwed(tmp_path, 2.0, pin=pin)["fits"]
    assert i.status == status, i.summary
    if status == FAIL:
        off, limit = next(m for m in i.evidence.measurements if m["key"] == "thread_off.b"), next(x for x in i.evidence.limits if x.get("measurement") == "thread_off.b")
        assert off["value"] == pytest.approx(collar - 2, abs=1e-3) and off["value"] > limit["value"]


def entry(root, offset=0.0, top=2.18, low=2.2, top_at=0.0):
    parts = {"top": plate(7, 10, top, x=top_at), "low": plate(0, 3, low, x=offset)}
    items = check(build(root, parts, [hole("a", "top", 10, 7, top), hole("b", "low", 3, 0, low)]))
    assert items["path"].status == PASS         # straight down the middle it goes in
    return parts, items["entry"]


@pytest.mark.parametrize("offset, top_at, status", [(0, 0, PASS), (0.005, 0, PASS), (0.04, 0, UNCHECKED), (0, 0.04, UNCHECKED), (0.02, -0.02, UNCHECKED), (0.04, 0.04, PASS)])
def test_pin_off_to_one_side_and_hole_to_the_other(tmp_path, offset, top_at, status):
    """Each is within what the mouth of the lower hole takes; only together they are not."""
    parts, i = entry(tmp_path, offset, top_at=top_at)
    assert i.status == status, i.summary
    if (offset, top_at) == (0.04, 0):           # there it stands on the rim, while it is clear of the upper hole
        off = cyl(1, 2.5, 14.5, x=-0.085)
        assert common_volume(parts["top"], off)[0] == 0 and common_volume(parts["low"], off)[0] > 0
        assert i.details["layers"][1]["sway_mm"] == pytest.approx(0.13, abs=0.001)


def test_wide_lower_hole_takes_both(tmp_path):
    assert entry(tmp_path, 0.04, low=2.28)[1].status == PASS


@pytest.mark.parametrize("d, status", [(2.2, UNCHECKED), (2.5, PASS)])
@pytest.mark.usefixtures("alone")
def test_held_part_that_can_still_move(tmp_path, d, status):
    """The link moves 0.04 to each side between its walls, the pin 0.1 in the hole above it."""
    parts = {"top": plate(7, 10), "low": plate(0, 3, 2.6), "link": box(-2, 2, -2, 2, 4, 6) - cyl(d / 2, 3, 7),
             "walls": box(-3, 3, -3, 3, 4, 6) - box(-2.04, 2.04, -2.04, 2.04, 3, 7)}
    root = build(tmp_path, parts, [hole("a", "top", 10, 7), hole("m", "link", 6, 4, d), hole("b", "low", 3, 0, 2.6)],
                 before=[{"id": "2", "action": "place", "part": "link"}, {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}], insert={"aligned_by": "3"})
    assert check(root)["entry"].status == status


@pytest.mark.parametrize("d", [2.2, 2.203, 2.2006, 2.207])
@pytest.mark.parametrize("size", [{}, {"range": [1.98, 2.02]}])
def test_two_holes_in_line_guide_each_other(tmp_path, d, size):
    """How thick the pin is does not matter: it sways as much as it has room below."""
    root = build(tmp_path, {"top": plate(7, 10, d), "low": plate(0, 3, d)}, [hole("a", "top", 10, 7, d), hole("b", "low", 3, 0, d)], diameter={"value": 2.0, "source": "measured", **size})
    assert check(root)["entry"].status == PASS


def test_screw_wobbles_in_a_thread_too(tmp_path):
    """The thread is drawn narrower than it is: a thin screw is not held in its middle."""
    def go(x, d):
        build(tmp_path / str(x), {"top": plate(7, 10, 1.6), "low": plate(0, 3, d, x=x)}, [hole("a", "top", 10, 7, 2.0, "thread"), hole("b", "low", 3, 0, d)],
              pin=cyl(0.935, -1, 11), diameter={"value": 1.87, "source": "measured"})
        f = tmp_path / str(x) / "assembly.json"
        f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}), encoding="utf-8")
        return check(tmp_path / str(x))["entry"].status
    assert go(0.03, 2.0) == UNCHECKED and go(0.031, 2.1) == PASS
