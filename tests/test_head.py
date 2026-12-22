"""Room around the head of a screw, and for the tool that turns it."""
import build123d as bd
import pytest
from synth import box, cyl
from test_screws import PARTS, holes, screwed

from pac.core import FAIL, LOW, PASS, UNCHECKED
from pac.package import PackageError

HEAD = {"head_diameter": {"value": 3.8, "source": "drawing"}, "head_height": {"value": 1.4, "source": "drawing"}}
BIT = {"label": "批头", "diameter": {"value": 2.0, "source": "drawing"}, "reach": {"value": 50, "source": "drawing"}, "straight": True}


def turned(root, extra=None, head=HEAD, tool=BIT, rules=None, **kw):
    """The cover has a wall around the head 1.6 away (3.2 in diameter) unless told otherwise."""
    def change(d):
        d["standard_parts"]["pin"] |= head
        if tool:
            d["tools"]["bit"] = tool
            d["steps"][1]["tool"] = "bit"
        if rules:
            d["rules"] = rules
    return screwed(root, {**PARTS, **(extra or {})}, change=change, **kw)


def well(d, top=13):
    """A wall around the head."""
    return box(-10, 10, -10, 10, 10, top) - cyl(d / 2, 9, top + 1)


@pytest.mark.parametrize("d, want", [(4.3, FAIL), (5.28, FAIL), (5.3, PASS), (5.5, PASS)])
def test_room_around_the_head(tmp_path, d, want):
    i = turned(tmp_path, {"well": well(d)})["head"]
    assert i.status == want and i.details["room_diameter_mm"] == pytest.approx(d - 3.8, abs=0.011) and i.details["beside"] == "well"
    if want == FAIL:
        assert (i.category, i.failure) == (LOW, "head_room_small") and i.evidence.limits[0]["value"] == 1.5


def test_wall_on_one_side_counts(tmp_path):
    assert turned(tmp_path / "a", {"wall": box(2.2, 3, -3, 3, 10, 11)})["head"].status == FAIL
    assert turned(tmp_path / "b", {"wall": box(2.2, 3, -3, 3, 11.5, 13)})["head"].status == PASS       # above the head: the business of the tool
    assert turned(tmp_path / "c")["head"].details["at_least"]


def test_thin_rim_on_the_seat_counts(tmp_path):
    """0.04 high, 2.2 from the axis, under the edge of a head that might be bigger."""
    i = turned(tmp_path, {"rim": box(2.2, 3, -3, 3, 10, 10.04)})["head"]
    assert i.status == FAIL and i.details["room_diameter_mm"] == pytest.approx(0.6, abs=0.03)


def test_package_says_how_much_room(tmp_path):
    assert turned(tmp_path / "a", {"well": well(5.5)}, rules={"head_recess_extra": 2})["head"].status == FAIL
    assert turned(tmp_path / "b", {"well": well(4.5)}, rules={"head_recess_extra": 0.5})["head"].status == PASS


def test_biggest_head_counts(tmp_path):
    head = HEAD | {"head_diameter": {"value": 3.8, "source": "drawing", "range": [3.6, 3.85]}}
    assert turned(tmp_path, {"well": well(5.32)}, head=head)["head"].status == FAIL


@pytest.mark.parametrize("head", [{}, {"head_diameter": {"value": 3.8, "source": "estimated"}}])
def test_head_nobody_measured(tmp_path, head):
    r = turned(tmp_path, {"well": well(4.3)}, head=head)
    assert r["head"].status == UNCHECKED and r["tool"].status == PASS


@pytest.mark.parametrize("model, d, want", [("envelope", 4.3, UNCHECKED), ("envelope", 5.5, PASS), ("schematic", 5.5, UNCHECKED), ("schematic", 7.4, PASS)])
def test_head_beside_a_part_that_is_not_drawn_as_it_is(tmp_path, model, d, want):
    assert turned(tmp_path, {"well": well(d)}, models={"well": model})["head"].status == want


def test_way_in_for_the_tool(tmp_path):
    free = turned(tmp_path / "free", {"well": well(4.3)})["tool"]
    assert free.status == PASS and "50 mm" in free.summary
    r = turned(tmp_path / "lid", {"lid": box(-3, 3, -3, 3, 30, 31)})["tool"]
    assert r.status == FAIL and (r.category, r.failure) == ("hard_to_assemble", "tool_blocked") and "lid" in r.summary
    assert r.details["blocked_by"] == [{"part": "lid", "above_head_mm": pytest.approx(18.6, abs=0.01)}] and r.evidence.measurements[0]["value"] == pytest.approx(18.6, abs=0.01)
    assert turned(tmp_path / "far", {"lid": box(-3, 3, -3, 3, 62, 63)})["tool"].status == FAIL          # the rod has to get past it first
    assert turned(tmp_path / "far_thin", {"lid": box(1.6, 3, -3, 3, 62, 63)}, tool=BIT | {"handle_diameter": {"value": 3, "source": "drawing"}})["tool"].status == PASS
    assert turned(tmp_path / "beside", {"lid": box(1.1, 3, -3, 3, 30, 31)})["tool"].status == PASS


@pytest.mark.parametrize("z, want", [(62, FAIL), (121.3, FAIL), (121.5, UNCHECKED), (312, UNCHECKED)])
@pytest.mark.parametrize("handle", [{}, {"handle_diameter": {"value": 20, "source": "drawing"}}])
def test_beam_far_above_leaves_room_for_the_whole_tool(tmp_path, z, want, handle):
    """The head ends at 11.4, the blade is 50 long and the handle taken to be 60: from 121.4 on it all fits below the beam."""
    i = turned(tmp_path, {"beam": box(-3, 3, -3, 3, z, z + 1)}, tool=BIT | handle)["tool"]
    assert i.status == want and ("从侧面拿进来" in i.summary) == (want == UNCHECKED)


@pytest.mark.parametrize("window, want", [(False, FAIL), (True, UNCHECKED)])
def test_beam_far_above_with_walls_all_round(tmp_path, window, want):
    walls = cyl(12, 10, 132) - cyl(10, 9, 130) - (box(5, 15, -4, 4, 5, 125) if window else cyl(0.1, 0, 1))
    i = turned(tmp_path, {"tube": walls})["tool"]
    assert i.status == want


def test_near_thing_counts_even_with_a_beam_far_above(tmp_path):
    i = turned(tmp_path, {"beam": box(-3, 3, -3, 3, 312, 313), "lid": box(-3, 3, -3, 3, 30, 31)})["tool"]
    assert i.status == FAIL and [b["part"] for b in i.details["blocked_by"]] == ["lid", "beam"]


def test_handle_is_thicker(tmp_path):
    lid = {"lid": box(5, 8, -3, 3, 70, 75)}
    assert turned(tmp_path / "a", lid)["tool"].status == UNCHECKED
    assert turned(tmp_path / "c", {"lid": box(11, 14, -3, 3, 70, 75)})["tool"].status == PASS
    assert turned(tmp_path / "d", {"lid": box(5, 8, -3, 3, 130, 135)})["tool"].status == UNCHECKED     # the handle has to get past it, and its diameter is unknown
    assert turned(tmp_path / "b", lid, tool=BIT | {"handle_diameter": {"value": 20, "source": "drawing"}})["tool"].status == FAIL


@pytest.mark.parametrize("tool, word", [
    (None, "没写用什么工具"), ({k: v for k, v in BIT.items() if k != "straight"}, "转不转得开"), (BIT | {"straight": False}, "转不转得开"),
    (BIT | {"reach": {"value": 50, "source": "estimated"}}, "能伸多长"), ({k: v for k, v in BIT.items() if k != "reach"}, "能伸多长")])
def test_what_is_not_said_of_the_tool(tmp_path, tool, word):
    i = turned(tmp_path, tool=tool)["tool"]
    assert i.status == UNCHECKED and word in i.summary


def test_tool_that_is_not_there(tmp_path):
    with pytest.raises(PackageError, match="unknown tool"):
        screwed(tmp_path, change=lambda d: d["steps"][1].update(tool="bit"))


@pytest.mark.parametrize("model, lid, want", [("envelope", (0, 0), FAIL), ("envelope", (0.7, 0), UNCHECKED), ("schematic", (1.5, 0), UNCHECKED), ("envelope", (1.5, 0), PASS)])
def test_tool_beside_a_part_that_is_not_drawn_as_it_is(tmp_path, model, lid, want):
    x = lid[0] - (3 if not lid[0] else 0)
    assert turned(tmp_path, {"lid": box(x, x + 6, -3, 3, 30, 36)}, models={"lid": model})["tool"].status == want


def test_tool_too_short_to_come_out_of_the_well(tmp_path):
    i = turned(tmp_path, {"well": well(5.4, top=50)}, tool=BIT | {"reach": {"value": 10, "source": "drawing"}})["tool"]
    assert i.status == UNCHECKED and "只伸 10 mm" in i.summary


@pytest.mark.parametrize("rule, wide, model, want", [(10, 9, "exact", FAIL), (10, 10.1, "exact", PASS), (7.5, 8.2, "schematic", UNCHECKED), (7.5, 9.6, "schematic", PASS)])
def test_much_room_asked_for(tmp_path, rule, wide, model, want):
    """Looked for as far as it is asked for."""
    r = turned(tmp_path, {"well": well(3.8 + wide)}, rules={"head_recess_extra": rule}, models={"well": model} if model != "exact" else {})
    assert r["head"].status == want


def test_countersunk_head_sits_against_its_cone(tmp_path):
    """No room around it is asked for: it is meant to be close."""
    screw = cyl(1.0, 1, 8.9) + bd.Pos(0, 0, 9.25) * bd.Cone(1.0, 1.9, 0.9) + cyl(1.9, 9.7, 10)
    cover = PARTS["cover"] - bd.Pos(0, 0, 9.25) * bd.Cone(1.05, 1.95, 0.9) - cyl(1.95, 9.7, 11)
    i = turned(tmp_path, {"cover": cover}, pin=screw, wanted=[holes()[0] | {"from": [0, 0, 8.8]}, holes()[1]])["head"]
    assert i.status == UNCHECKED and "沉头" in i.reason


def test_tool_ranges_and_socket(tmp_path):
    tool = BIT | {"diameter": {"value": 2., "range": [1.9, 2.3], "source": "measured"}}
    for d, want in [(1.8, FAIL), (2.2, UNCHECKED), (2.4, PASS)]:
        lid = box(-6, 6, -6, 6, 30, 31) - cyl(d / 2, 29, 32)
        assert turned(tmp_path / str(d), {"lid": lid}, tool=tool)["tool"].status == want
    for d, want in [(5.5, FAIL), (6.5, PASS)]:
        i = turned(tmp_path / str(d), {"well": well(d, 11.4)}, tool=BIT | {"diameter": 6, "socket": True})["tool"]
        assert i.status == want
    assert turned(tmp_path / "far", {"rib": box(5, 8, -3, 3, 310, 315)})["tool"].status == UNCHECKED


@pytest.mark.parametrize("bad", [True, False])
def test_diameter_and_height_at_their_limits(tmp_path, bad):
    def size(lo, hi):
        return {"value": lo, "source": "drawing", "range": [lo, hi]}
    d = 3.9 if bad else 4.2
    window = box(-8, 8, -8, 8, 17, 19) - box(-d/2, d/2, -4, 4, 16, 20)
    want = UNCHECKED if bad else PASS
    assert turned(tmp_path / "d", {"w": window}, head=HEAD | {"head_diameter": size(3.8, 4)})["path"].status == want
    lip = box(2.1, 4, -2, 2, 11.5 if bad else 11.8, 12.5)
    assert turned(tmp_path / "e", {"lip": lip}, head=HEAD | {"head_height": size(1.4, 1.6)})["head"].status == want
    head = HEAD | {"head_height": size(1.2, 1.4) | {"value": 1.4}}
    bottom = -1.1 if bad else -1.5
    base = box(-10, 10, -10, 10, -3, 3) - cyl(.8, bottom, 4)
    r = turned(tmp_path / "k", {"base": base}, head=head, wanted=holes(base=(3, bottom)))
    assert r["overrun"].status == want and r["overrun"].details["longest_adds_mm"] == .2
    rim = box(4, 9, -3, 3, 60, 61.3 if bad else 61.1)
    i = turned(tmp_path / "l", {"rim": rim}, head=head, tool=BIT | {"handle_diameter": 16})["tool"]
    assert i.status == want and ("头高 取有利的一头" in i.summary) == bad, i.summary


def test_no_bearing_under_the_head_is_a_warning(tmp_path):
    from synth import plate
    wanted = holes()
    wanted[0]["diameter"]["value"] = 4.4
    r = turned(tmp_path, {"cover": plate(7, 10, 4.4)}, wanted=wanted)
    assert r["head"].status == PASS and "压住盖板" in r["head"].summary


@pytest.mark.parametrize("socket, top, want", [(None, 11.4, UNCHECKED), (False, 11.4, PASS), (True, 11.4, FAIL), (None, 14.4, FAIL), (False, 14.4, FAIL)])
def test_rod_thicker_than_the_head(tmp_path, socket, top, want):
    """A screwdriver stops on top of the head; only a socket goes around it. The wall is level with the head, or higher."""
    tool = BIT | {"diameter": 4.5} | ({} if socket is None else {"socket": socket})
    i = turned(tmp_path, {"well": well(4.3, top)}, tool=tool)["tool"]
    assert i.status == want and (want != UNCHECKED or "套筒" in i.summary)


def test_socket_is_true_or_false(tmp_path):
    with pytest.raises(PackageError, match="socket"):
        turned(tmp_path, tool=BIT | {"socket": "yes"})


def test_what_a_range_does_not_excuse(tmp_path):
    def size(v, lo, hi):
        return {"value": v, "source": "drawing", "range": [lo, hi]}
    thin = BIT | {"diameter": size(2, 1.9, 2.1)}
    for model in ("exact", "envelope", "schematic"):
        assert turned(tmp_path / model, {"lid": box(-3, 3, -3, 3, 30, 36)}, models={"lid": model}, tool=thin)["tool"].status == FAIL, model
    taller = turned(tmp_path / "a", {"lid": box(-5, 5, -5, 5, 11.5, 11.9)}, head=HEAD | {"head_height": size(1.4, 1.4, 2.0)})
    assert taller["tool"].status == FAIL
    for n, d in (("b", 4.3), ("c", 3.7)):
        i = turned(tmp_path / n, {"well": well(d)}, head=HEAD | {"head_height": size(1.4, 1.4, 1.6)})["head"]
        assert i.status == FAIL and i.suggestions


def test_a_socket_thinner_than_the_head(tmp_path):
    i = turned(tmp_path, tool=BIT | {"diameter": 3, "socket": True})["tool"]
    assert i.status == UNCHECKED and "套不住" in i.summary


def test_the_biggest_head_only_has_to_pass_what_it_passes(tmp_path):
    """A plate further out than where the screw starts: it is brought in from the side."""
    head = HEAD | {"head_diameter": {"value": 3.8, "source": "drawing", "range": [3.7, 3.9]}}
    r = [turned(tmp_path / n, {"lid": box(-30, 30, -30, 30, 60, 62)}, head=h)["path"].status for n, h in (("a", HEAD), ("b", head))]
    assert r[0] == r[1]


def test_a_head_that_is_drawn_lower_than_it_is_said_to_be(tmp_path):
    rib = box(2.1, 5, -3, 3, 11.45, 11.5)
    i = turned(tmp_path, {"rib": rib}, head=HEAD | {"head_height": {"value": 1.6, "source": "drawing"}}, tool=BIT | {"diameter": 4.5, "socket": False})["tool"]
    assert i.status == UNCHECKED and "头高（写的和画的不一样）取有利" in i.summary.replace(" ", ""), i.summary
