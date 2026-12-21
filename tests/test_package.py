import json
import shutil
from pathlib import Path

import pytest

from pac.package import PackageError, load, parse_dim

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "walle_step14"


def copy(tmp_path):
    dst = tmp_path / "pkg"
    shutil.copytree(BASE, dst, ignore=shutil.ignore_patterns("report"))
    return dst


def edit(root, fn):
    p = root / "assembly.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    fn(d)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_fixture_loads_and_every_part_is_usable():
    pkg = load(BASE)
    assert all(p.usable for p in pkg.parts.values())
    assert pkg.installed_before("14c")[-1] == "link_a_l"
    assert "pin_al" not in pkg.installed_before("14c")


def test_missing_file_and_missing_hash_make_the_part_unusable(tmp_path):
    root = copy(tmp_path)
    (root / "horn_gr.step").unlink()
    edit(root, lambda d: d["parts"]["link_a_r"].pop("sha256"))
    pkg = load(root)
    assert "缺文件" in pkg.parts["horn_gr"].problem
    assert "sha256" in pkg.parts["link_a_r"].problem
    assert pkg.parts["palm"].usable


def test_unreadable_file_makes_only_that_part_unusable(tmp_path, monkeypatch):
    import pac.package as package
    real = package.shutil.copyfile

    def copyfile(src, dst):
        if src.name == "palm.step":
            raise PermissionError("no access")
        return real(src, dst)
    root = copy(tmp_path)
    monkeypatch.setattr(package.shutil, "copyfile", copyfile)
    pkg = load(root)
    assert "no access" in pkg.parts["palm"].problem
    assert all(p.usable for n, p in pkg.parts.items() if n != "palm")


@pytest.mark.parametrize("breaker", [
    lambda d: d.update(schema="other"),
    lambda d: d["holes"][0].update(part="nope"),
    lambda d: d["steps"][3].pop("axis"),
    lambda d: d["steps"][3]["through"].append("nope"),
    lambda d: d["holes"].append(dict(d["holes"][0])),
    lambda d: d["holes"][0].update(fit="interference"),
    lambda d: d["steps"][2].pop("for_holes"),
    lambda d: d["steps"][3].update(through=[]),
    lambda d: d["steps"][3]["through"].reverse(),
    lambda d: d["steps"][3]["axis"].update(dir=[0, 0, 0]),
    lambda d: d["steps"][3]["axis"].update(dir=[0, 0, 1]),
    lambda d: d["steps"][3]["axis"].update(dir=[1, 0, -1]),
    lambda d: d["steps"][3].update(approach_mm=-6),
    lambda d: d["steps"][3].update(aligned_by="14x"),
    # misspelt or missing fields must not fall back to a default
    lambda d: d["holes"][0].update(diameter={"value": 2.0, "sorce": "estimated"}),
    lambda d: d["holes"][0].update(diameter={"value": 2.0, "note": "估的，没量"}),
    lambda d: d["holes"][0].update(diameter={"value": 2.0, "source": "measured", "rnage": [1.9, 2.1]}),
    lambda d: d["holes"][0].update(diameter=-2),
    lambda d: d["holes"][0].update(diameter={"value": 2.0, "source": "measured", "range": [20, 21]}),
    lambda d: d["fit_rules"].update(tight_max_clearence=0.01),
    lambda d: d["fit_rules"].update(tight_max_clearance="0.05"),
    lambda d: d["fit_rules"].update(tight_max_clearance=float("nan")),
    lambda d: d.update(units="inch"),
    lambda d: d.pop("units"),
    lambda d: d["standard_parts"]["pin_d2x12"].update(diameter="2.0"),
    lambda d: d["parts"]["palm"].update(sha265="x"),
    lambda d: d["steps"][3].update(aproach_mm=5),
    # steps that contradict each other
    lambda d: d["steps"].pop(1),
    lambda d: d["steps"][2].update(part="palm"),
    lambda d: d["steps"][2].update(part="palm", for_holes=["palm.A_l.guard"]) or d["steps"][3].update(through=["link_a_l.A"]),
    lambda d: d["steps"][0]["installed"].append("pin_al"),
    lambda d: d["steps"][0]["installed"].remove("servo_gr"),
    lambda d: d["steps"][3]["through"].insert(1, "palm.A_l.guard"),
    lambda d: d.update(steps=[]),
    # wrong types and files outside the package
    lambda d: d.update(parts=[]),
    lambda d: d["steps"][3].update(axis=[]),
    lambda d: d["steps"][0].update(installed=None),
    lambda d: d["parts"]["palm"].update(file=3),
    lambda d: d["parts"]["palm"].update(file="../palm.step"),
    lambda d: d["parts"]["palm"].update(file="/etc/hosts"),
    lambda d: d["parts"]["palm"].update(file="a\0b"),
    lambda d: d["holes"][0].update(diameter=10**400),
    lambda d: d["standard_parts"]["pin_d2x12"].update(diametr=2.0),
    lambda d: d["parts"]["pin_al"].update(spec="pin_d2x21"),
    lambda d: d["steps"][3].update(removal_tool="hex_15"),
])
def test_broken_description_is_rejected(tmp_path, breaker):
    root = copy(tmp_path)
    edit(root, breaker)
    with pytest.raises(PackageError):
        load(root)


def test_key_defined_twice_is_rejected(tmp_path):
    root = copy(tmp_path)
    p = root / "assembly.json"
    p.write_text(p.read_text(encoding="utf-8").replace('"horn_gr_screw": {', '"servo_gr": {', 1), encoding="utf-8")
    with pytest.raises(PackageError, match="twice"):
        load(root)


@pytest.mark.parametrize("raw", [b"[]", b"{", b"\xff\xfe"])
def test_file_that_is_not_a_description(tmp_path, raw):
    (tmp_path / "assembly.json").write_bytes(raw)
    with pytest.raises(PackageError):
        load(tmp_path)


def test_estimate_without_range_is_not_trusted():
    assert not parse_dim({"value": 4.4, "source": "estimated"}, "x").trusted
    assert parse_dim({"value": 4.4, "source": "estimated", "range": [4.3, 4.45]}, "x").trusted
    with pytest.raises(PackageError):
        parse_dim({"value": 1, "source": "guess"}, "x")
