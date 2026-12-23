"""What a part is said to be held by. Whatever is added to the table goes through all of these by itself."""
import json

import pytest
from synth import box, build, check, cyl, hole, plate
from test_held import BLOCKED, put

from pac import fixing
from pac.core import FAIL, PASS, UNCHECKED
from pac.engine import check_assembly
from pac.package import PackageError, load
from pac.requirements import differences, requirements

MAGNET = {"base": box(-8, 8, -8, 8, 0, 4) - cyl(3.2, 2, 5), "magnet": cyl(3, 2, 4)}
THREE = {"in an open pocket": (MAGNET, (0, 0, -1)), "in the air": ({"base": box(-10, 10, -10, 10, -2, 0), "piece": box(-3, 3, -3, 3, 5, 9)}, (0, 0, -1)), "shut in": (BLOCKED, (0, -1, 0))}
DOES_NOT_HOLD: dict = {}        # {kind that the engine checks: (the three arguments of `put` for a package in which it does not hold)}


def said(kind):
    return {"kind": kind} | ({"note": "两道橡皮筋"} if kind == "other" else {})


def held(tmp_path, where, how):
    parts, path = THREE[where]
    return next(iter(put(tmp_path / "p", parts, path=path, change=lambda d: how and d["steps"][1].update(secured_by=how)).values()))


@pytest.mark.parametrize("where, bare", [("in an open pocket", FAIL), ("in the air", FAIL), ("shut in", PASS)])
def test_nothing_that_is_said_makes_a_part_stay(tmp_path, where, bare):
    """It is what it was, or unchecked: never one pass more."""
    assert held(tmp_path / "bare", where, None).status == bare
    for kind, k in fixing.KINDS.items():
        it = held(tmp_path / kind, where, said(kind))
        assert it.status == (bare if k.checked or bare == PASS else UNCHECKED), kind
        if it.status == UNCHECKED:
            assert k.open in it.summary and fixing.name(said(kind)) in it.summary


def test_a_kind_that_is_checked_comes_with_one_that_fails(tmp_path):
    assert {n for n, k in fixing.KINDS.items() if k.checked} == set(DOES_NOT_HOLD), "先交反例：引擎会查的种类，要有一个留不住、报不通过的样例"
    for kind, (parts, path, how) in DOES_NOT_HOLD.items():
        assert FAIL in {i.status for i in put(tmp_path / kind, parts, path=path, change=how).values()}


def framed(root, how, before=()):
    """A link in a frame that only somebody's word keeps in place: does the frame hold the link over its hole?"""
    parts = {"top": plate(7, 10), "low": plate(0, 3), "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7), "frame": box(-9, 9, -9, 9, 4, 6) - box(-2.03, 2.03, -2.03, 2.03, 3, 7)}
    steps = [*before, {"id": "f", "action": "place", "part": "frame", **({"secured_by": how} if how is not None else {})}, {"id": "2", "action": "place", "part": "link"},
             {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}]
    build(root, parts, [hole("a", "top", 10, 7), hole("m", "link", 6, 4), hole("b", "low", 3, 0)], before=steps, through=["a", "m", "b"], insert={"aligned_by": "3"})
    f = root / "assembly.json"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}), encoding="utf-8")
    return root


def test_nothing_that_is_only_said_to_be_held_may_be_leaned_on(tmp_path):
    """Whatever it is: glue that nobody has pulled at is no proof. Stated to be in place it is, and what is no use even as a wall still fails."""
    for kind, k in fixing.KINDS.items():
        it = check(framed(tmp_path / kind, said(kind)), "3")["locating"]
        assert it.status == UNCHECKED, kind
        assert fixing.name(said(kind)) in it.summary and ("牢不牢没查" in it.summary) == k.stops and it.details.get("relies_on_said") == ({"frame": [kind]} if k.stops else None)
        assert "state" in it.summary and it.details["fields"] == ["steps[state].installed"]
    assert check(framed(tmp_path / "bare", None), "3")["locating"].status == FAIL
    root = framed(tmp_path / "there", said("glue"))
    f = root / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["steps"].insert([s["id"] for s in d["steps"]].index("f") + 1, {"id": "t", "action": "state", "installed": ["frame"]})
    f.write_text(json.dumps(d), encoding="utf-8")
    it = check(root, "3")["locating"]
    assert it.status == PASS and "relies_on_said" not in it.details


def joined(root, frame, join, deep=False, there=False):
    """The frame stands on a foot on another bench, and comes over with it. `deep`: it was a bench of its own before. `there`: said to be in place after that."""
    parts = {"top": plate(7, 10), "low": plate(0, 3), "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7), "foot": box(-9, -7, -9, 9, 3, 4),
             "frame": box(-9, 9, -9, 9, 4, 6) - box(-2.03, 2.03, -2.03, 2.03, 3, 7)}
    how = {"secured_by": frame} if frame else {}
    put_in = [{"id": "s1", "action": "state", "in": "a", "installed": ["frame"]}, {"id": "f", "action": "join", "sub": "a", "in": "k", **how}] if deep else [
        {"id": "f", "action": "place", "in": "k", "part": "frame", **how}]
    build(root, parts, [hole("a", "top", 10, 7), hole("m", "link", 6, 4), hole("b", "low", 3, 0)], installed=["top", "low"], through=["a", "m", "b"], insert={"aligned_by": "3"},
          before=[{"id": "s", "action": "state", "in": "k", "installed": ["foot"]}, *put_in, {"id": "j", "action": "join", "sub": "k", "secured_by": join},
                  *([{"id": "t", "action": "state", "installed": ["frame"]}] if there else []), {"id": "2", "action": "place", "part": "link"}, {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}])
    f = root / "assembly.json"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}), encoding="utf-8")
    return check(root, "3")["locating"]


@pytest.mark.parametrize("frame, join, more, want, words", [
    ("magnet", "glue", {}, UNCHECKED, "frame（说明里写靠「磁铁吸」留住）"), ("glue", "magnet", {"deep": True}, UNCHECKED, "它那一摊靠「磁铁吸」"), ("glue", "magnet", {}, UNCHECKED, "它那一摊靠「磁铁吸」"),
    (None, "magnet", {}, FAIL, "没有有效定位"), (None, "glue", {}, FAIL, "没有有效定位"), ("press_fit", "glue", {}, UNCHECKED, "靠「压进窝里、胶」固定"), ("glue", "glue", {"there": True}, PASS, "孔就基本对正"), ("magnet", "glue", {"there": True}, PASS, "孔就基本对正")])
def test_what_comes_over_keeps_what_was_said_of_it(tmp_path, frame, join, more, want, words):
    it = joined(tmp_path, frame and said(frame), said(join), **more)
    assert it.status == want and words in it.summary, it.summary
    assert ("relies_on_said" in it.details) == (frame == "press_fit")


def test_what_is_held_on_a_bench_and_glued_over(tmp_path):
    """The hold is on the bench, the pin comes after the joint."""
    parts = {"top": plate(7, 10), "low": plate(0, 3), "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.1, 3, 7), "frame": box(-9, 9, -9, 9, 4, 6) - box(-2.03, 2.03, -2.03, 2.03, 3, 7)}
    for kind, want in (("glue", UNCHECKED), ("magnet", UNCHECKED)):
        root = build(tmp_path / kind, parts, [hole("a", "top", 10, 7), hole("m", "link", 6, 4), hole("b", "low", 3, 0)], installed=["top", "low"], through=["a", "m", "b"], insert={"aligned_by": "3"},
                     before=[{"id": "s", "action": "state", "in": "k", "installed": ["frame"]}, {"id": "2", "action": "place", "in": "k", "part": "link"},
                             {"id": "3", "action": "hold", "in": "k", "part": "link", "for_holes": ["m"]}, {"id": "j", "action": "join", "sub": "k", "secured_by": said(kind)}])
        f = root / "assembly.json"
        f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}), encoding="utf-8")
        it = check(root, "3")["locating"]
        assert it.status == want, it.summary
        assert it.details.get("relies_on_said") == ({"link": ["glue"]} if kind == "glue" else None) and ("是说明里写的靠「胶」固定，牢不牢没查" in it.summary) == (kind == "glue")


def test_a_sentence_counts_like_glue(tmp_path):
    """Also when it is the name of a kind that others may not lean on."""
    for words in ("magnet", "卡扣"):
        it = check(framed(tmp_path / words, words), "3")["locating"]
        assert it.status == UNCHECKED and f"说明里写靠「{words}」固定" in it.summary and it.details["relies_on_said"] == {"frame": [words]}
    it = held(tmp_path, "in an open pocket", "magnet")
    assert it.status == UNCHECKED and "靠「magnet」留住，引擎不查这种力" in it.summary


def test_what_is_agreed_on(tmp_path):
    def asked(name, how):
        return requirements(load(framed(tmp_path / name, how)))
    words, glue, noted, magnet, band, other = (asked(str(n), how) for n, how in enumerate(
        ("胶", {"kind": "glue"}, {"kind": "glue", "note": "502"}, {"kind": "magnet"}, said("other"), {"kind": "other", "note": "铁丝"})))
    assert words["steps.f"]["secured_by"] == "胶" and glue == noted
    assert [c["ref"] for c in differences(words, glue)] == ["steps.f"] and {"steps.f", "before.2"} <= {c["ref"] for c in differences(glue, magnet)}
    assert [c["ref"] for c in differences(band, other)] == ["steps.f"]


@pytest.mark.parametrize("how, words", [({"kind": "bluetack"}, "可以选：glue"), ({"kind": ["glue"]}, "可以选"), ({}, "可以选"), ({"kind": "other"}, "写明靠什么"), ({"kind": "other", "note": " "}, "写明靠什么"),
                                        ({"kind": "glue", "strength": 5}, "strength"), ({"kind": "glue", "note": 5}, "文字"), (["glue"], "一句话"), (True, "一句话")])
def test_what_is_not_in_the_table_is_refused(tmp_path, how, words):
    with pytest.raises(PackageError, match=words):
        load(framed(tmp_path / "p", how))


def test_the_older_format_only_has_the_sentence(tmp_path):
    root = framed(tmp_path / "p", {"kind": "glue"})
    f = root / "assembly.json"
    f.write_text(f.read_text(encoding="utf-8").replace("pac.assembly/2", "pac.assembly/1"), encoding="utf-8")
    with pytest.raises(PackageError, match="pac.assembly/2"):
        load(root)


def test_the_report_says_what_the_parts_are_held_by(tmp_path):
    def text(name, how):
        r = check_assembly(framed(tmp_path / name, how), images=False, store=False)
        return r["coverage"]["fixing"], r["summary_zh"]
    glue, words, none = text("a", {"kind": "glue"}), text("b", "卡扣"), text("c", None)
    assert glue[0]["kinds"] == {"glue": 1} and glue[0]["unsaid"] == 1 and "1 处写了靠胶，引擎不查牢不牢" in glue[1]
    assert words[0]["sentences"] == 1 and "旧写法" in words[1]
    assert none[0] is None and "靠什么固定" not in none[1]


def leaning(tmp_path, parts, holes, before, installed):
    """The held link and the way in, of a package where something else is only said to be glued."""
    root = build(tmp_path, parts, holes, before=before, installed=installed, insert={"aligned_by": "3"})
    f = root / "assembly.json"
    f.write_text(json.dumps(json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}), encoding="utf-8")
    return check(root, "3")["locating"], check(root)["entry"]


def ring(gap, z0, z1, r=2):
    return box(-9, 9, -9, 9, z0, z1) - box(-r - gap, r + gap, -r - gap, r + gap, z0 - 1, z1 + 1)


HOLD = [{"id": "2", "action": "place", "part": "link"}, {"id": "3", "action": "hold", "part": "link", "for_holes": ["m"]}]
GLUED = [{"id": "g", "action": "place", "part": "g", "secured_by": said("glue")}, *HOLD]
MID = {"top": plate(7, 10), "low": plate(0, 3, 2.6), "link": box(-2, 2, -2, 2, 4, 6) - cyl(1.3, 3, 7)}
MID_HOLES = [hole("a", "top", 10, 7), hole("m", "link", 6, 4, 2.6, "loose"), hole("b", "low", 3, 0, 2.6, "loose")]


def glued_over(*stated):
    return [{"id": "s", "action": "state", "in": "k", "installed": ["frame"]}, *({**s, "in": "k"} for s in HOLD), {"id": "j", "action": "join", "sub": "k", "secured_by": said("glue")},
            *([{"id": "t", "action": "state", "installed": list(stated)}] if stated else [])]


def test_the_first_layer_that_was_glued_over_guides_nothing(tmp_path):
    parts = {"low": plate(0, 3, 2.6), "link": box(-4, 4, -4, 4, 7, 10) - cyl(1.1, 6, 11), "frame": ring(.03, 7, 10, 4)}
    holes = [hole("m", "link", 10, 7), MID_HOLES[2]]
    for stated, want in (((), UNCHECKED), (("frame",), PASS)):
        loc, entry = leaning(tmp_path / str(len(stated)), parts, holes, glued_over(*stated), ["low"])
        assert loc.status == entry.status == want, (loc.summary, entry.summary)


def test_what_stops_it_is_what_has_to_be_in_place(tmp_path):
    """Not the part that is held: it can still wander, and the way in has to count that."""
    parts = MID | {"frame": ring(.15, 4, 6)}
    loc, _ = leaning(tmp_path / "not", parts, MID_HOLES, glued_over(), ["top", "low"])
    assert loc.status == UNCHECKED and "在第 j 步之后、第 9 步之前加一步 state，写明挡住它的 frame 已经装好" in loc.summary, loc.summary
    loc, entry = leaning(tmp_path / "there", parts, MID_HOLES, glued_over("frame"), ["top", "low"])
    assert loc.status == PASS and entry.status == UNCHECKED, (loc.summary, entry.summary)


@pytest.mark.parametrize("wall", [True, False])
def test_drawn_into_what_is_said_to_be_glued(tmp_path, wall):
    parts = MID | {"g": box(1.5, 3, -1, 1, 4, 6)} | ({"w": ring(.03, 4, 6) - box(1, 3.2, -1.2, 1.2, 3, 7)} if wall else {})
    loc, _ = leaning(tmp_path, parts, MID_HOLES, GLUED, ["top", "low", *(["w"] if wall else [])])
    assert loc.status == UNCHECKED and "重叠" in loc.summary, loc.summary


def test_the_way_in_says_the_same_as_the_hold(tmp_path):
    """Glue keeps it closer, but the wall that stands is what counts, for both."""
    loc, entry = leaning(tmp_path, MID | {"g": ring(.02, 4, 5), "w": ring(.08, 5, 6)}, MID_HOLES, GLUED, ["top", "low", "w"])
    assert loc.status == PASS and entry.details["layers"][1]["expected_offset_mm"] == loc.details["play"]["max_free_mm"] > .08


@pytest.mark.parametrize("stated, want", [((), UNCHECKED), (("S",), UNCHECKED), (("frame",), PASS), (("S", "frame"), PASS)])
def test_a_sketch_that_is_in_place_does_not_do_for_what_is_drawn_as_it_is(tmp_path, stated, want):
    """The frame is what stops it for sure, so that is what has to be in place, and what is asked for."""
    steps = glued_over(*stated)
    steps[0]["installed"] = ["S", "frame"]
    build(tmp_path, MID | {"S": ring(.02, 4, 5), "frame": ring(.08, 5, 6)}, MID_HOLES, before=steps, installed=["top", "low"], insert={"aligned_by": "3"})
    f = tmp_path / "assembly.json"
    d = json.loads(f.read_text(encoding="utf-8")) | {"schema": "pac.assembly/2"}
    d["parts"]["S"].update(kind="bought", model="schematic")
    f.write_text(json.dumps(d), encoding="utf-8")
    it = check(tmp_path, "3")["locating"]
    assert it.status == want and ("挡住它的 frame 已经装好" in it.summary) == (want == UNCHECKED), it.summary
