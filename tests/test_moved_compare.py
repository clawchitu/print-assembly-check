"""Two motions side by side: a problem is solved by another motion or another shape, never by asking for less."""
import build123d as bd
import pytest
from synth import box
from test_moved import X, arm, change, table, told
from test_strain import HAND, num
from test_turning import far_base, j, package

from pac.compare import compare
from pac.engine import check_assembly
from pac.package import load
from pac.report import read_report


def ids(rows):
    return [r if isinstance(r, str) else r["id"] for r in rows]


def test_wider_limits_solve_nothing(tmp_path):
    """The trap: it leaves its limits, so the limits are made wider, and it passes."""
    pkg = arm(tmp_path / "p", limits=(-30, 30), wall=None)
    before = told(pkg, table(50))
    after = told(change(pkg, lambda d: d["joints"][0].update(limits=[-60, 60])), table(50))
    assert before["overall"] == "fail" and after["overall"] == "pass"
    c = compare(before, after)
    assert c["comparable"] and c["resolved"] == [] and c["stop"]
    assert [(r["id"], r["requirements"]) for r in c["requirement_changed"]] == [("motion.limits", ["joints.j"])]
    assert "joints.j" in c["summary_zh"] and "要求变化 1" in c["summary_zh"]


def _drop_wall(d):
    del d["parts"]["wall"]
    for s in d["steps"]:
        s["installed"] = [n for n in s["installed"] if n != "wall"]


@pytest.mark.parametrize("how,ref", [
    (lambda d: d["joints"][0]["moves"].append("wall"), "joints.j"),
    (lambda d: d["joints"].append(j(id="k", axis=X, moves=["wall"], follows={"joint": "j", "ratio": 1})), "joints"),
    (_drop_wall, "parts.wall")])
def test_what_is_in_the_way_is_said_to_come_along(tmp_path, how, ref):
    pkg = arm(tmp_path / "p")
    before = told(pkg, table(90))
    after = told(change(pkg, how), table(90))
    assert {i["id"]: i["status"] for i in after["items"]}["motion.clear"] == "pass"
    c = compare(before, after)
    assert c["resolved"] == [] and c["stop"] and ref in next(r for r in c["requirement_changed"] if r["id"] == "motion.clear")["requirements"]


@pytest.mark.parametrize("how,motion,ref", [
    (lambda d: None, table(-80, load=HAND), "load"),
    (lambda d: d["standard_parts"]["s"]["stall_kgcm"]["6"].update(value=9.0), table(-80, load={"grams": 100, "on": "arm", "at": [0, 100, 12]}), "ratings.s")])
def test_a_lighter_load_or_a_stronger_servo_solves_nothing(tmp_path, how, motion, ref):
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(-2, 2, 90, 110, 10, 14)}, [j(axis=X, servo="s", limits=[-180, 180])], up=[0, 0, 1], volts=6,
                  standard_parts={"s": {"stall_kgcm": {"6": num(4.0)}}})
    pkg = change(pkg, lambda d: d["parts"]["arm"].update(mass_g=num(50)))
    before = told(pkg, table(-80, load={"grams": 100, "on": "arm", "at": [0, 100, 12]}))
    c = compare(before, told(change(pkg, how), motion))
    row = next(r for g in ("requirement_changed", "resolved") for r in c[g] if r["id"] == "motion.torque.j")
    assert row in c["requirement_changed"] and ref in row["requirements"] and c["stop"]


def test_a_weight_said_for_the_first_time_solves_nothing(tmp_path):
    """Written into the part on the other side, it holds up the arm."""
    pkg = package(tmp_path / "p", {"base": far_base(), "arm": box(-2, 2, 90, 110, 10, 14), "cw": box(-2, 2, -110, -90, 10, 14)}, [j(axis=X, servo="s", moves_=("arm", "cw"), limits=[-180, 180])],
                  up=[0, 0, 1], volts=6, standard_parts={"s": {"stall_kgcm": {"6": num(1.0)}}, "bar": {"diameter": num(4.0)}})
    pkg = change(pkg, lambda d: (d["parts"]["arm"].update(mass_g=num(50)), d["parts"]["cw"].update(spec="bar", density_gcm3=num(7.8))))
    before = told(pkg, table(-80, load=HAND))
    after = told(change(pkg, lambda d: d["standard_parts"]["bar"].update(mass_g=num(50))), table(-80, load=HAND))
    assert [next(i["status"] for i in r["items"] if i["id"] == "motion.torque.j") for r in (before, after)] == ["fail", "pass"]
    c = compare(before, after)
    assert c["stop"] and next(r for r in c["requirement_changed"] if r["id"] == "motion.torque.j")["requirements"] == ["ratings.bar"]


def test_one_pose_less_in_a_sweep(tmp_path):
    pkg = arm(tmp_path / "p", limits=(-20, 20), poses={"高": {"j": 50}})
    before = told(pkg)
    c = compare(before, told(change(pkg, lambda d: d.update(poses={}))))
    assert before["overall"] == "fail" and c["resolved"] == [] and c["stop"] and all("poses" in r["requirements"] for r in c["requirement_changed"])


def test_another_motion_is_a_fair_way_out_and_is_told(tmp_path):
    pkg = arm(tmp_path / "p")
    before, after = told(pkg, table(90)), told(pkg, table(20, 10))
    c = compare(before, after)
    assert "motion.clear" in ids(c["resolved"]) and not c["requirement_changes"] and not c["same_version"] and not c["stop"]
    assert c["motion_change"] == {"rewritten": True, "seconds": [1.0, 2.0], "rows": [1, 2], "reach": {"j": [[0, 90], [0, 20]]}} and "j 原来 0 到 90 度，现在 0 到 20 度" in c["summary_zh"]


def test_another_order_is_told_too(tmp_path):
    """As long, as many rows, and every joint goes as far as before."""
    pkg = arm(tmp_path / "p", wall=None)
    c = compare(told(pkg, table(20, -20, 0)), told(pkg, table(-20, 20, 0)))
    assert c["motion_change"] == {"rewritten": True} and "动作改了：先后" in c["summary_zh"]


def test_not_moving_at_all_is_for_somebody_to_look_at(tmp_path):
    pkg = arm(tmp_path / "p")
    c = compare(told(pkg, table(90)), told(pkg, table(0)))
    assert "motion.clear" in ids(c["resolved"]) and c["stop"] and "哪个关节都不转" in "".join(c["stop_reasons"]) and "现在不动" in c["summary_zh"]


def test_a_part_that_was_printed_anew_is_a_fair_way_out(tmp_path):
    pkg = arm(tmp_path / "p")
    before = told(pkg, table(90))
    bd.export_step(box(-2, 2, 40, 60, 90, 94), str(pkg.root / pkg.parts["wall"].file))
    from pac.geom import digest
    c = compare(before, told(change(pkg, lambda d: d["parts"]["wall"].update(sha256=digest(pkg.root / pkg.parts["wall"].file)) if "sha256" in d["parts"]["wall"] else None), table(90)))
    assert "motion.clear" in ids(c["resolved"]) and c["motion_change"] == {} and not c["requirement_changes"]


def test_the_same_again_is_nothing_new(tmp_path):
    pkg = arm(tmp_path / "p")
    c = compare(told(pkg, table(90)), told(load(pkg.root), table(90)))
    assert c["same_version"] and c["stop"] and ids(c["still"]) == ["motion.clear"]


def test_different_questions_are_not_compared(tmp_path):
    pkg = arm(tmp_path / "p")
    a = told(pkg, table(90))
    check_assembly(pkg.root, out_dir=tmp_path / "r", images=False)
    for other, words in ((read_report(tmp_path / "r"), "装配"), (told(pkg), "体检"), (told(pkg, table(90, name="别的")), "同一个名字")):
        c = compare(a, other)
        assert not c["comparable"] and c["stop"] and words in c["not_comparable_reason"] and not compare(other, a)["comparable"]
    older = a | {"versions": a["versions"] | {"motion_rules": 0}}
    assert "规则" in compare(older, a)["not_comparable_reason"]


def test_worse_and_somewhere_else_too(tmp_path):
    """Too near before, and now it runs into it: that is worse."""
    pkg = arm(tmp_path / "p", wall=(-2, 2, 20, 30, 2.5, 6))
    a, b = told(pkg, table(-3)), told(pkg, table(20))
    c = compare(a, b)
    assert "motion.clear" in ids(c["new"]) and c["stop"]
