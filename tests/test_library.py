"""The parts that are bought by a name: what is said of them, what is drawn, and what the checks make of them."""
import hashlib
import json
import math

import build123d as bd
import pytest
from synth import box, build, check, hole, plate

from pac import geom
from pac.cli import main
from pac.core import PASS, UNCHECKED
from pac.library import STEPS, items, table
from pac.library.make import draw
from pac.package import BY_VOLTAGE, MOVES, PackageError, load, parse_dim
from pac.requirements import requirements

SCREW = {"diameter", "length", "head_diameter", "head_height"}
SIZES = {"screw": SCREW, "tapping": SCREW, "pin": {"diameter", "length"}, "insert": {"diameter", "length"}, "nut": set(), "bearing": set(), "horn": set(),
         "servo": {"mass_g", "travel_deg", "stall_kgcm", "speed_dps"}}
TURNED = [i for i in items().values() if i.family in ("screw", "pin")]


def numbers(item):
    """(what, where it was read, size) of all that is said of a part, to the checks and to people."""
    for k, v in (item.size | item.about).items():
        if k in BY_VOLTAGE:
            yield from ((f"{k}.{u}", item.refs[f"{k}.{u}"], x) for u, x in v.items())
        elif k not in ("label", "note"):
            yield k, item.refs[k], v


def drawn(item):
    return bd.import_step(str(item.file))


def test_every_file_is_there_and_is_the_one_that_was_drawn():
    assert {p.stem for p in STEPS.glob("*.step")} == set(items())
    for i in items().values():
        assert hashlib.sha256(i.file.read_bytes()).hexdigest() == i.sha256, i.id


def test_every_number_says_where_it_was_read():
    raw = table()
    assert all(s["url"].startswith("https://") and s["title"] and s["seen"] for s in raw["sources"].values())
    for i in items().values():
        said = set(i.size) - {"label", "note"}
        assert said == SIZES[i.family] or i.family == "servo" and said < SIZES[i.family], i.id
        assert i.refs["draw"] and i.size["note"] and (said or i.about), i.id
        for k, refs, x in numbers(i):
            d = parse_dim(x, k)         # what a description may say
            assert refs and all(raw["sources"][r]["title"] in d.note for r in refs), (i.id, k)
            assert d.range or d.source == "estimated", (i.id, k)           # nothing is as exact as its nominal size
            assert d.source != "measured" or "卡尺" in d.note or "量" in d.note, (i.id, k)
        # what nobody measured and no standard says cannot be taken for the real thing
        assert i.model == ("exact" if i.family in ("screw", "pin", "nut", "bearing") else "schematic"), i.id


def test_what_was_not_measured_is_never_enough_to_pass():
    for i in items().values():
        if i.family in ("tapping", "insert"):
            assert all(not parse_dim(x, k).trusted for k, _, x in numbers(i)), i.id


def test_what_is_only_put_down_has_no_sizes_that_nobody_would_look_at():
    for i in items().values():
        assert ("spec" in i.part()) == bool(SIZES[i.family]), i.id
        assert i.family in ("screw", "tapping", "pin", "insert") or set(i.size) - {"label", "note"} <= MOVES, i.id


def test_the_sources_are_used_and_one_alone_is_said_to_be_alone():
    raw = table()
    used = {r for i in items().values() for refs in i.refs.values() for r in refs}
    assert used == set(raw["sources"])
    assert "只有这一个网站" in items()["pin-m6-2x12"].size["length"]["note"]
    assert "只有这一个网站" not in items()["iso4762-m3x8"].size["head_diameter"]["note"]


def test_a_digit_that_was_mistyped_does_not_go_unseen():
    """The tolerances of a length and of a head are as wide to either side, and those of a length do not depend on the thread."""
    def off(d, nominal):
        return round(nominal - d[0], 4), round(d[1] - nominal, 4)
    lengths = {}
    for g in table()["groups"]:
        if g["family"] not in ("screw", "pin"):
            continue
        assert g["size"]["diameter"]["value"] == g["draw"]["diameter"]
        for name, d in g["lengths"].items():
            lo, hi = off(d, float(name))
            assert lo == hi > 0, (g["id"], name)
            assert lengths.setdefault((g["family"], name), lo) == lo, (g["id"], name)
        if g["family"] == "screw":
            assert g["size"]["diameter"]["range"] == {2: [1.886, 1.981], 2.5: [2.38, 2.48], 3: [2.874, 2.98]}[g["draw"]["diameter"]]
            head, high = g["size"]["head_diameter"], g["size"]["head_height"]
            assert off(head["range"], head["value"]) == (0.18, 0.18) and g["draw"]["head"] == head["range"][1], g["id"]
            assert off(high["range"], high["value"]) == (0.14, 0) and high["value"] == g["draw"]["diameter"] == g["draw"]["height"], g["id"]
        else:
            assert off(g["size"]["diameter"]["range"], g["draw"]["diameter"]) == (-0.002, 0.008), g["id"]
    for g in table()["groups"]:
        if g["family"] == "nut":
            assert (off(g["about"]["对边"]["range"], g["about"]["对边"]["value"]), off(g["about"]["厚"]["range"], g["about"]["厚"]["value"])) == ((0.18, 0), (0.25, 0)), g["id"]
        if g["family"] == "bearing":
            assert [off(g["about"][k]["range"], g["about"][k]["value"]) for k in ("内径", "外径", "宽")] == [
                (0.008, 0), (0.009 if g["about"]["外径"]["value"] > 18 else 0.008, 0), (0.04 if g["about"]["内径"]["value"] <= 2.5 else 0.12, 0)], g["id"]
    for family in ("screw", "pin"):         # a longer one is not made more exactly
        row = [v for _, v in sorted((float(n), v) for (f, n), v in lengths.items() if f == family)]
        assert row == sorted(row)


def test_drawing_again_gives_the_same_shapes_and_they_are_what_the_table_says(tmp_path):
    """Not byte for byte: another machine may write a digit otherwise."""
    for i in items().values():
        (tmp_path / "new.step").write_bytes(draw(i))
        new = bd.import_step(str(tmp_path / "new.step"))
        old = drawn(i)
        assert len(old.solids()) == 1 and abs(old.volume - new.volume) < 1e-6 and (old - new).volume < 1e-6, i.id
        if i not in TURNED:
            continue
        size = old.bounding_box().size
        lo, hi = i.size["length"]["range"]
        assert lo <= size.Z <= hi and abs(size.Z - i.size["length"]["value"]) < 1e-6, i.id
        wide = i.size["head_diameter"]["range"][1] if i.family == "screw" else i.size["diameter"]["value"]
        assert abs(size.X - wide) < 1e-6, i.id


# what is said to people: the way it is measured on the drawing, x, y or z, and how far that may be from it
AS_DRAWN = {"对边": "y", "厚": "z", "外径": "xy", "宽": "z"}
SAID = {"nut": {"对边", "厚"}, "bearing": {"外径", "宽"}}


def test_what_people_are_told_is_what_is_drawn():
    for i in items().values():
        box_ = drawn(i).bounding_box().size
        for k in SAID.get(i.family, ()):
            for axis in AS_DRAWN[k]:
                assert getattr(box_, axis.upper()) == pytest.approx(i.about[k]["value"], abs=1e-3), (i.id, k)
        if i.family == "bearing":
            assert [b.diameter for b in geom.bores(drawn(i))] == [pytest.approx(i.about["内径"]["value"], abs=1e-3)], i.id
        if i.family == "nut":               # as narrow as the thread may be inside: D1 of 6H
            assert [b.diameter for b in geom.bores(drawn(i))] == [pytest.approx({"m2": 1.567, "m2.5": 2.013, "m3": 2.459}[i.id.rsplit("-")[-1]], abs=1e-3)], i.id
        if i.family in ("tapping", "insert"):
            wide = i.size.get("head_diameter") or i.size["diameter"]
            assert (box_.X, box_.Z) == pytest.approx((wide["value"], i.size["length"]["value"]), abs=1e-3), i.id


@pytest.mark.parametrize("name, dims", [
    ("sts3215", {"长": lambda s: s.bounding_box().size.X, "宽": lambda s: s.bounding_box().size.Y, "厚（不算轴和凸台）": lambda s: (s & box(-30, -10, 8, 12, -50, 50)).bounding_box().size.Z,
                 "轴离近的一头": lambda s: s.bounding_box().max.X, "轴的外径": lambda s: (s & box(-9, 9, -9, 9, 3, 9)).bounding_box().size.X, "轴露出": lambda s: s.bounding_box().max.Z,
                 "背面凸台": lambda s: (s & box(-9, 9, -9, 9, -40, -32)).bounding_box().size.X, "背面凸台露出": lambda s: -29 - s.bounding_box().min.Z}),
    ("sc09", {"长": lambda s: (s & box(-40, 40, -9, 9, -25, -20)).bounding_box().size.X, "宽": lambda s: s.bounding_box().size.Y, "高（不算轴）": lambda s: -s.bounding_box().min.Z,
              "轴的外径": lambda s: (s & box(-9, 9, -9, 9, 1, 9)).bounding_box().size.X, "两个耳孔的距离": lambda s: ends(s)[0], "耳孔": lambda s: ends(s)[1]}),
    ("sts3215-horn", {"外径": lambda s: s.bounding_box().size.X, "法兰厚": lambda s: (s & box(8, 9, -1, 1, -9, 9)).bounding_box().size.Z, "四个 M3 孔所在的圆": lambda s: ends(s)[0]}),
    ("sc09-horn-short", {"臂厚": lambda s: (s & box(16, 17, -1, 1, -9, 9)).bounding_box().size.Z, "总厚": lambda s: -s.bounding_box().min.Z,
                         "第 2 个孔离轴": lambda s: along(s)[1], "第 4 个孔离轴": lambda s: along(s)[3]})])
def test_a_servo_is_drawn_as_it_is_said_to_be(name, dims):
    """Within what it may be, or 0.1 more where the larger of two sources is drawn."""
    i = items()[name]
    shape = drawn(i)
    assert set(i.about) - dims.keys() <= {"插头插上、线弯过去，高出背面"}
    for k, f in dims.items():
        d = parse_dim(i.about[k], k)
        assert d.lo <= d.value <= d.hi, k
        assert min(d.lo, d.value) - 1e-3 <= f(shape) <= max(d.hi, d.value) + 0.1, (k, f(shape))


def small(shape):
    """The holes along z that are not about the axis of the shaft."""
    return [b for b in geom.bores(shape) if b.parallel and math.hypot(b.x, b.y) > 1]


def ends(shape):
    """How far the two outermost holes are apart, and how wide they are."""
    xs = [b.x for b in small(shape)]
    return max(xs) - min(xs), small(shape)[0].diameter


def along(shape):
    return sorted({round(b.x, 3) for b in small(shape)})


def test_nothing_goes_unseen_above_the_arm_of_a_horn_nobody_measured(tmp_path):
    """The sleeve may be 2.54 above it: a lid 1.1 from the arm cannot be said to be clear."""
    horn = items()["sc09-horn-short"]
    data = {"schema": "pac.assembly/2", "name": "horn", "units": "mm", "parts": {}, "holes": [], "steps": [
        {"id": "1", "action": "state", "installed": ["horn"]}, {"id": "9", "action": "place", "part": "lid", "path": {"dir": [0, 0, -1], "approach_mm": 20}}]}
    for n, s in {"horn": drawn(horn), "lid": box(-8, 8, -8, 8, 1.1, 4.1)}.items():
        bd.export_step(s, str(tmp_path / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((tmp_path / f"{n}.step").read_bytes()).hexdigest()}
    data["parts"]["horn"] |= {k: v for k, v in horn.part().items() if k not in ("file", "sha256")}
    (tmp_path / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    r = check(tmp_path)
    assert r["final_clear"].status != PASS and r["path"].status != PASS


def test_a_nut_is_put_down_and_the_screw_goes_into_it(tmp_path):
    nut = items()["iso4032-m3"]
    r = put(tmp_path / "s", items()["iso4762-m3x8"], 0, [hole("a", "cover", 0, -3, 3.4, "loose"), hole("n", "nut", -3, -5.4, 3.0, "thread")],
            {"cover": plate(-3, 0, 3.4), "nut": bd.Pos(0, 0, -5.4) * drawn(nut)}, nut=nut)
    assert {k: r[k].status for k in ("pin", "holes", "path", "fits")} == dict.fromkeys(("pin", "holes", "path", "fits"), PASS)


@pytest.mark.parametrize("name", ["pa2x8", "insert-m3-4.2x5"])
def test_one_that_was_not_measured_leaves_its_step_open(tmp_path, name):
    r = put(tmp_path / "s", items()[name], 0, [hole("b", "base", 0, -14, 1.7 if name == "pa2x8" else 4.0, "self_tap" if name == "pa2x8" else "heat_set")], {"base": plate(-14, 0, 1.7 if name == "pa2x8" else 4.0)})
    assert {v.status for v in r.values()} == {UNCHECKED}


def put(root, item, at, holes, parts, **others):
    """A package with a part of the library, its row as it comes, pressed or screwed down from z = `at`."""
    root.mkdir()
    shape = bd.Pos(0, 0, at) * drawn(item)
    data = {"schema": "pac.assembly/2", "name": "library", "units": "mm", "parts": {}, "standard_parts": {item.id: item.size}, "holes": holes, "tools": {},
            "steps": [{"id": "1", "action": "state", "installed": list(parts)},
                      {"id": "9", "action": "insert", "part": "pin", "axis": {"point": [0, 0, at], "dir": [0, 0, -1]}, "approach_mm": 10, "through": [h["id"] for h in holes]}]}
    for n, s in {**parts, "pin": shape}.items():
        bd.export_step(s, str(root / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest()}
    for n, i in {"pin": item, **others}.items():
        data["parts"][n] |= {k: v for k, v in i.part().items() if k not in ("file", "sha256")}
    (root / "assembly.json").write_text(json.dumps(data), encoding="utf-8")
    return check(root)


@pytest.mark.parametrize("d, length, clear, core", [("2", 8, 2.4, 1.6), ("2.5", 10, 2.9, 2.05), ("3", 8, 3.4, 2.5)])
def test_a_screw_from_the_library_is_checked_as_one(tmp_path, d, length, clear, core):
    r = put(tmp_path / "s", items()[f"iso4762-m{d}x{length}"], 0, [hole("a", "cover", 0, -3, clear, "loose"), hole("b", "base", -3, -14, float(d), "thread")],
            {"cover": plate(-3, 0, clear), "base": plate(-14, -3, core)})
    assert {k: r[k].status for k in ("pin", "path", "fits", "overrun")} == dict.fromkeys(("pin", "path", "fits", "overrun"), PASS)


def test_the_room_beside_a_head_is_judged_by_the_widest_head(tmp_path):
    """5.6 is wide enough for the head as it is mostly drawn, 5.5, and too narrow for the 5.68 of a knurled one."""
    ring = box(-10, 10, -10, 10, 0, 4) - bd.Cylinder(2.8, 20)
    r = put(tmp_path / "s", items()["iso4762-m3x8"], 0, [hole("a", "cover", 0, -3, 3.4, "loose"), hole("b", "base", -3, -14, 3.0, "thread")],
            {"cover": plate(-3, 0, 3.4), "base": plate(-14, -3, 2.5), "ring": ring})
    assert r["path"].status != PASS and r["head"].status != PASS


def test_a_pin_from_the_library_is_checked_as_one(tmp_path):
    r = put(tmp_path / "s", items()["pin-m6-2x12"], -12, [hole("a", "top", 0, -6, 2.2, "slip"), hole("b", "base", -6, -12, 2.2, "slip")],
            {"top": plate(-6, 0, 2.2), "base": plate(-12, -6, 2.2)})
    assert {k: r[k].status for k in ("pin", "path", "fits")} == dict.fromkeys(("pin", "path", "fits"), PASS)


# what the servo programs will ask for

GUESS = {"value": 19.5, "source": "estimated", "note": "商品页"}


def servo(tmp_path, schema="pac.assembly/2", **more):
    said = {"mass_g": {"value": 55, "source": "drawing"}, "travel_deg": {"value": 360, "source": "drawing"}, "stall_kgcm": {"7.4": GUESS}, "speed_dps": {"6": GUESS, "7.4": GUESS}} | more
    f = build(tmp_path / "s", {"base": plate(0, 3)}, [hole("a", "base", 3, 0)]) / "assembly.json"
    d = json.loads(f.read_text("utf-8")) | {"schema": schema}
    d["standard_parts"]["pin"] |= said
    f.write_text(json.dumps(d), "utf-8")
    return load(f.parent)


def test_what_a_servo_can_do_is_read(tmp_path):
    assert servo(tmp_path).standard["pin"]["stall_kgcm"]["7.4"]["value"] == 19.5


@pytest.mark.parametrize("wrong", [GUESS, {}, {"6.0": GUESS}, {"6V": GUESS}, {"6": {"value": 1}}, {"6": 0}, 19.5, [GUESS]])
def test_what_changes_with_the_voltage_is_said_by_voltage(tmp_path, wrong):
    with pytest.raises(PackageError, match="stall_kgcm"):
        servo(tmp_path, stall_kgcm=wrong)


def test_they_are_not_known_to_the_old_format(tmp_path):
    with pytest.raises(PackageError, match="unknown field"):
        servo(tmp_path, "pac.assembly/1")


def test_they_leave_no_step_unchecked(tmp_path):
    pkg = servo(tmp_path)
    assert pkg.later == {}
    f = build(tmp_path / "plain", {"base": plate(0, 3)}, [hole("a", "base", 3, 0)]) / "assembly.json"
    f.write_text(json.dumps(json.loads(f.read_text("utf-8")) | {"schema": "pac.assembly/2"}), "utf-8")
    assert {k: v.status for k, v in check(pkg.root).items()} == {k: v.status for k, v in check(f.parent).items()}


def test_they_do_not_stop_a_report_and_are_to_be_confirmed(tmp_path):
    """A motion is judged by them, so whoever says that a servo is stronger changes what was agreed on."""
    pkg = servo(tmp_path)
    assert main(["check", str(pkg.root), "--step", "9", "--no-images", "--no-store"]) != 3
    said = requirements(pkg)
    assert [k for k, v in said.items() if "stall_kgcm" in json.dumps(v)] == [f"ratings.{n}" for n in pkg.standard if "stall_kgcm" in pkg.standard[n]] != []
