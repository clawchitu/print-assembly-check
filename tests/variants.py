"""Build the contrast variants of the step-14 fixture.

Each variant changes exactly one thing against the original (palm v3) so a test can
check that only the expected findings move. Geometry edits are plain booleans on the
exported STEP; the description (assembly.json) is edited to match what a designer
would have written for that variant.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import build123d as bd

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "walle_step14"
AX, AY = -6.0, 22.2                       # left A pin axis (hand frame)
GUARD = (22.2, 25.2)
DECK = (13.5, 16.35)
LINK = (16.55, 20.95)


def _cyl(r, z0, z1, x=AX, y=AY):
    return bd.Pos(x, y, (z0 + z1) / 2) * bd.Cylinder(r, z1 - z0)


def _copy(dst: Path) -> Path:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(BASE, dst, ignore=shutil.ignore_patterns("report"))
    return dst


def _load(root: Path, name: str) -> bd.Shape:
    return bd.import_step(str(root / f"{name}.step"))


def _save(root: Path, name: str, shape: bd.Shape) -> None:
    assert bd.export_step(shape, str(root / f"{name}.step"))


def _json(root: Path) -> dict:
    return json.loads((root / "assembly.json").read_text(encoding="utf-8"))


def _write(root: Path, data: dict, rehash: bool = True) -> None:
    if rehash:
        for p in data["parts"].values():
            p["sha256"] = hashlib.sha256((root / p["file"]).read_bytes()).hexdigest()
    (root / "assembly.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _hole(data: dict, hid: str) -> dict:
    return next(h for h in data["holes"] if h["id"] == hid)


def original(dst: Path) -> Path:
    return _copy(dst)


def legacy_v1(dst: Path) -> Path:
    """The same package in the first format, which has no plan and no version."""
    root = _copy(dst)
    data = _json(root)
    data["schema"] = "pac.assembly/1"
    del data["plan"], data["version"]
    _write(root, data)
    return root


def guard_slip(dst: Path) -> Path:
    """Only the guard bore opened to Φ2.2 (slip), as README 6.12 item 2 proposes."""
    return _open_guard(_copy(dst))


def _open_guard(root: Path) -> Path:
    palm = _load(root, "palm") - _cyl(1.1, GUARD[0] - 0.5, GUARD[1] + 0.5)
    _save(root, "palm", palm)
    data = _json(root)
    h = _hole(data, "palm.A_l.guard")
    h["diameter"] = {"value": 2.2, "source": "model"}
    h["fit"] = "slip"
    _write(root, data)
    return root


def locating_boss(dst: Path) -> Path:
    """Only an effective locator added: a Φ5.0 × 1.0 boss on the deck around the pin axis and a
    Φ5.1 counterbore under the left link (0.05 per side). The tight fits are left as they are."""
    root = _copy(dst)
    boss_top = DECK[1] + 1.0
    palm = _load(root, "palm") + _cyl(2.5, DECK[1] - 0.01, boss_top)
    palm = palm - _cyl(1.0, DECK[0], boss_top + 0.5)
    _save(root, "palm", palm)
    link = _load(root, "link_a_l") - _cyl(2.55, LINK[0] - 1.0, LINK[0] + 1.0)
    _save(root, "link_a_l", link)
    data = _json(root)
    _hole(data, "palm.A_l.deck")["from"][2] = boss_top
    _hole(data, "link_a_l.A")["to"][2] = LINK[0] + 1.0
    _write(root, data)
    return root


def deck_offset(dst: Path, offset: float = 0.30) -> Path:
    """Only the deck bore moved sideways by `offset` (as a modelling slip would); the description
    still says the hole is on the pin axis."""
    root = _copy(dst)
    palm = _load(root, "palm") + _cyl(1.0, DECK[0] + 0.001, DECK[1] - 0.001)
    palm = palm - _cyl(1.0, DECK[0] - 0.5, DECK[1] + 0.001, x=AX + offset)
    _save(root, "palm", palm)
    _write(root, _json(root))
    return root


def missing_pin_diameter(dst: Path) -> Path:
    """The description forgets the pin diameter."""
    root = _copy(dst)
    data = _json(root)
    del data["standard_parts"]["pin_d2x12"]["diameter"]
    _write(root, data, rehash=False)
    return root


def wrong_pin_version(dst: Path) -> Path:
    """pin_al.step replaced by another export (a 10 mm pin) without updating the description."""
    root = _copy(dst)
    pin = bd.Pos(AX, AY, GUARD[1] - 5.0) * bd.Cylinder(1.0, 10.0)
    _save(root, "pin_al", pin)
    return root


def blocker_on_path(dst: Path) -> Path:
    """A clip bridging over the pin entry, 2.8 mm above the guard: nothing collides once the pin
    is home, but the pin cannot get there."""
    return _add_clip(_copy(dst))


def _add_clip(root: Path) -> Path:
    post = bd.Pos(AX - 7.0, AY, (GUARD[1] + 29.5) / 2) * bd.Box(2.0, 4.0, 29.5 - GUARD[1])
    arm = bd.Pos(AX - 3.0, AY, 28.75) * bd.Box(10.0, 4.0, 1.5)
    _save(root, "clip", post + arm)
    data = _json(root)
    data["parts"]["clip"] = {"file": "clip.step", "kind": "printed", "label": "线夹（对照题加的）"}
    data["steps"][0]["installed"].append("clip")
    _write(root, data)
    return root


def fix_slip_boss(dst: Path) -> Path:
    """A repair of the original: the guard slips and the link sits on a boss. The pin still cannot come out."""
    return _open_guard(locating_boss(dst))


def fix_slip_boss_clip(dst: Path) -> Path:
    """The same repair, with a clip put where the pin has to pass."""
    return _add_clip(fix_slip_boss(dst))


VARIANTS = {
    "legacy_v1": legacy_v1,
    "original": original,
    "guard_slip": guard_slip,
    "locating_boss": locating_boss,
    "deck_offset": deck_offset,
    "missing_pin_diameter": missing_pin_diameter,
    "wrong_pin_version": wrong_pin_version,
    "blocker_on_path": blocker_on_path,
    "fix_slip_boss": fix_slip_boss,
    "fix_slip_boss_clip": fix_slip_boss_clip,
}
