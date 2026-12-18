import json
import shutil
from pathlib import Path

import pytest

from pac.engine import select_steps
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


def test_step_filter():
    pkg = load(BASE)
    assert [s.id for s in select_steps(pkg, "14")] == ["14a", "14b", "14c"]
    assert [s.id for s in select_steps(pkg, "14c")] == ["14c"]
    with pytest.raises(ValueError):
        select_steps(pkg, "15")


def test_missing_file_and_missing_hash_make_the_part_unusable(tmp_path):
    root = copy(tmp_path)
    (root / "horn_gr.step").unlink()
    edit(root, lambda d: d["parts"]["link_a_r"].pop("sha256"))
    pkg = load(root)
    assert "缺文件" in pkg.parts["horn_gr"].problem
    assert "sha256" in pkg.parts["link_a_r"].problem
    assert pkg.parts["palm"].usable


@pytest.mark.parametrize("breaker", [
    lambda d: d.update(schema="other"),
    lambda d: d["holes"][0].update(part="nope"),
    lambda d: d["steps"][3].pop("axis"),
    lambda d: d["steps"][3]["through"].append("nope"),
    lambda d: d["holes"].append(dict(d["holes"][0])),
])
def test_broken_description_is_rejected(tmp_path, breaker):
    root = copy(tmp_path)
    edit(root, breaker)
    with pytest.raises(PackageError):
        load(root)


def test_estimate_without_range_is_not_trusted():
    assert not parse_dim({"value": 4.4, "source": "estimated"}, "x").trusted
    assert parse_dim({"value": 4.4, "source": "estimated", "range": [4.3, 4.45]}, "x").trusted
    with pytest.raises(PackageError):
        parse_dim({"value": 1, "source": "guess"}, "x")
