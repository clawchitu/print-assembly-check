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
    real = package.digest

    def digest(path):
        if path.name == "palm.step":
            raise PermissionError("no access")
        return real(path)
    monkeypatch.setattr(package, "digest", digest)
    pkg = load(copy(tmp_path))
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
