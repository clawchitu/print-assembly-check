"""The parts that are bought by a name: what is said of them, what is drawn, and what the checks make of them."""
import hashlib
import json

import build123d as bd
import pytest
from synth import box, build, check, hole, plate

from pac.core import PASS
from pac.library import STEPS, items, table
from pac.library.make import draw
from pac.package import PackageError, load, parse_dim

SIZES = {"screw": {"diameter", "length", "head_diameter", "head_height"}, "pin": {"diameter", "length"}}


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
        assert set(i.size) - {"label", "note"} == SIZES[i.family] == set(i.refs), i.id
        for k, refs in i.refs.items():
            d = parse_dim(i.size[k], k)         # what a description may say
            assert refs and all(raw["sources"][r]["title"] in d.note for r in refs), (i.id, k)
            assert d.range, (i.id, k)           # nothing is as exact as its nominal size
    assert "只有这一个网站" in items()["pin-m6-2x12"].size["length"]["note"]
    assert "只有这一个网站" not in items()["iso4762-m3x8"].size["head_diameter"]["note"]


def test_drawing_again_gives_the_same_shapes_and_they_are_what_the_table_says(tmp_path):
    """Not byte for byte: another machine may write a digit otherwise."""
    for i in items().values():
        (tmp_path / "new.step").write_bytes(draw(i))
        new = bd.import_step(str(tmp_path / "new.step"))
        old = drawn(i)
        assert len(old.solids()) == 1 and abs(old.volume - new.volume) < 1e-6 and (old - new).volume < 1e-6, i.id
        size = old.bounding_box().size
        lo, hi = i.size["length"]["range"]
        assert lo <= size.Z <= hi and abs(size.Z - i.size["length"]["value"]) < 1e-6, i.id
        wide = i.size["head_diameter"]["range"][1] if i.family == "screw" else i.size["diameter"]["value"]
        assert abs(size.X - wide) < 1e-6, i.id


def put(root, item, at, holes, parts):
    """A package with a part of the library, its row as it comes, pressed or screwed down from z = `at`."""
    root.mkdir()
    shape = bd.Pos(0, 0, at) * drawn(item)
    data = {"schema": "pac.assembly/2", "name": "library", "units": "mm", "parts": {}, "standard_parts": {item.id: item.size}, "holes": holes, "tools": {},
            "steps": [{"id": "1", "action": "state", "installed": list(parts)},
                      {"id": "9", "action": "insert", "part": "pin", "axis": {"point": [0, 0, at], "dir": [0, 0, -1]}, "approach_mm": 10, "through": [h["id"] for h in holes]}]}
    for n, s in {**parts, "pin": shape}.items():
        bd.export_step(s, str(root / f"{n}.step"))
        data["parts"][n] = {"file": f"{n}.step", "sha256": hashlib.sha256((root / f"{n}.step").read_bytes()).hexdigest()}
    data["parts"]["pin"] |= {k: v for k, v in item.part().items() if k not in ("file", "sha256")}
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
    assert servo(tmp_path).later == {}
