"""What a package asks to be checked, apart from its geometry, and whether a person has agreed to it.

An assembly can be made to "pass" without touching a part: by calling a tight hole a slip fit, by saying that
something is fixed, by leaving a step out. So everything in the description that the engine cannot check
against the models is taken out as `requirements`. A person confirms them once (`pac baseline accept`), which
writes baseline.json next to assembly.json, and every report says whether they are still the same.
Where a hole is and how wide it is modelled is not in here, so that a design may change: the checks compare that
with the models. But they only see that there is a hole, not that it is the one that was meant, so it is said
which bore of the part it is and whether it is open at its ends. A printed part may change, one that is bought may not.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
from pathlib import Path

import build123d as bd

from . import __version__
from . import fixing, geom, later, not_drawn
from .holes import POSITION_TOL, _chamfer
from .locating import Session
from .package import APPROACH, BY_VOLTAGE, MOTION_RULES, MOVES, Hole, Package, gear_depth, parse_dim
from .text import canonical, deeper, no_twins, one_line, tidy

SCHEMA = "pac.baseline/1"
NAME = "baseline.json"
_BORE = ("bore", "reaches", "ends", "beyond", "at")
KEYS = ("schema", "package_name", "accepted_by", "accepted_at", "accepted_with", "requirements", "fingerprint")


def _dim(raw, where: str) -> dict:
    d = parse_dim(raw, where)
    return {"value": d.value, "source": d.source, "range": list(d.range) if d.range else None}


def requirements(pkg: Package) -> dict[str, dict | list | None]:
    """{reference: what is asked there}, with the references the items of a report depend on."""
    out: dict = {"plan": [s["id"] for s in pkg.plan] if pkg.plan is not None else None,
                 "limits": {k: float(v) for k, v in (pkg.fit_rules | (pkg.rules if pkg.data["schema"] != "pac.assembly/1" else {})).items()}}
    if "gear_min_depth_coef" not in (pkg.data.get("rules") or {}) and any(g["addendum_coef"] != 1 for g in pkg.gears):          # the default goes with how long the teeth are
        out["limits"]["gear_min_depth_coef"] = {g["id"]: gear_depth(g) for g in pkg.gears}
    sess, fixed = Session(pkg), {}
    for s in pkg.steps:
        r = s.raw
        row: dict = {"action": s.action, "part": s.part} | ({"in": s.where} if s.where != "main" else {})
        if s.action == "state":
            row["installed"] = sorted(s.installed)
            fixed |= dict.fromkeys(s.installed, "state")
        elif s.action == "place":
            row["secured_by"] = fixing.asked(r.get("secured_by"))
            fixed.setdefault(s.part, "secured" if fixing.stops(r.get("secured_by")) else "placed")
        elif s.action == "join":
            row |= {"sub": r["sub"], "secured_by": fixing.asked(r.get("secured_by"))}
        elif s.action == "hold":
            row["for_holes"] = list(r["for_holes"])
        elif s.action == "insert":
            x, y, z = r["axis"]["dir"]
            size = (x * x + y * y + z * z) ** 0.5
            row |= {"through": list(r["through"]), "aligned_by": s.aligned_by, "removal_tool": r.get("removal_tool"),
                    "approach_mm": float(r.get("approach_mm", APPROACH)),
                    "direction": [round(v / size, 6) + 0.0 for v in (x, y, z)],
                    "off_axis": {n: _beside(pkg.holes[n], r["axis"]) for n in r["through"]}}
            fixed.setdefault(s.part, "inserted")
            row |= {k: fixing.asked(r[k]) if k == "secured_by" else r[k] for k in ("with", "tool", "secured_by") if k in r}
        elif s.action == "connect":
            row |= {k: r[k] for k in ("plug", "to", "tool") if k in r} | {"port": {k: v for k, v in r["port"].items() if k != "note"}}
        row |= {k: r[k] for k in ("path", "located_by") if k in r}
        for n in s.brings:
            fixed.setdefault(n, f"with {s.part}")
        out[f"steps.{s.id}"] = row | {k: r[k] for k in later.used(r, later.STEP)}
        if s.action != "state":         # what is in place by then, and what of it may move: depends on the order too
            wobbly, loose = sess.not_fixed(s.id, ("wobbly",)), sess.not_fixed(s.id, ("loose",))
            out[f"before.{s.id}"] = {n: "wobbly" if n in wobbly else "loose" if n in loose else "fixed" for n in pkg.installed_before(s.id)}
    for n, p in pkg.parts.items():
        out[f"parts.{n}"] = {"file": p.file, "kind": p.kind, "spec": p.spec, "fixed": fixed.get(n)} | (
            {} if p.kind == "printed" else {"sha256": p.sha256}) | ({} if p.model == "exact" else {"model": p.model}) | ({"soft": True} if p.soft else {}) | {
            k: _dim(pkg.data["parts"][n][k], f"parts.{n}.{k}") for k in ("mass_g", "density_gcm3") if k in pkg.data["parts"].get(n, {})}
    for h in pkg.holes.values():
        d = {"source": h.diameter.source, "range": list(h.diameter.range) if h.diameter.range else None}
        out[f"holes.{h.id}"] = {"part": h.part, "fit": h.fit, "purpose": h.purpose,
                                "diameter": d if d["source"] == "model" else {"value": h.diameter.value, **d}, **_bore(pkg, h), **({} if h.modelled else {"modelled": False})}
    for table, rows in (("standard_parts", pkg.standard), ("tools", pkg.tools)):
        for n, row in rows.items():
            out[f"{table}.{n}"] = {k: v if isinstance(v, bool) else _dim(v, f"{table}.{n}.{k}") for k, v in row.items() if k not in ("label", "note") and k not in MOVES}
            if rated := {k: {u: _dim(x, f"{table}.{n}.{k}.{u}") for u, x in v.items()} if k in BY_VOLTAGE else _dim(v, f"{table}.{n}.{k}") for k, v in row.items() if k in MOVES}:
                out[f"ratings.{n}"] = rated         # what it weighs and how strong a servo is said to be: only motions ask
    out |= {k: pkg.data[k] for k in ("gears", "stackups") if k in pkg.data}
    if pkg.not_drawn is not None:
        out["not_drawn"] = not_drawn.asked(pkg.not_drawn)
    if pkg.fixed:
        out["fixed"] = sorted(pkg.fixed)
    for j in pkg.joints:            # as read: neither its name nor the order things are written in is asked for
        out[f"joints.{j.id}"] = {"axis": {"point": list(j.point), "dir": list(j.dir)}, "base": j.base, "moves": sorted(j.moves), "drawn": j.drawn, "limits": j.limits and list(j.limits),
                                 "servo": j.servo, "follows": j.follows and {"joint": j.follows[0], "ratio": j.follows[1]}}
    out |= {k: v for k, v in (("up", pkg.up and list(pkg.up)), ("volts", pkg.volts)) if v is not None}
    for w in pkg.wires:
        out[f"wires.{w.id}"] = {"points": [{"on": on, "at": list(at)} | ({"round": {"joint": r.joint, "wrap": r.wrap}} if r else {}) for on, at, r in w.points],
                                **{k: _dim(raw, f"wires.{w.id}.{k}") for raw_w in pkg.data["wires"] if str(raw_w["id"]) == w.id for k, raw in raw_w.items() if k in ("length", "mass_g")}}
    if rest := {k: v for k, v in (pkg.data.get("rules") or {}).items() if k in later.RULE_KEYS | MOTION_RULES}:
        out["rules"] = rest
    return tidy(out)


def _beside(h: Hole, axis: dict) -> float:
    """How far a hole is declared from the axis of the pin, half way down as the checks look at it. 0 when they allow it:
    any other hole than the one on the axis is a hole the pin does not go through."""
    middle = (bd.Vector(*h.start) + bd.Vector(*h.end)) / 2 - bd.Vector(*axis["point"])
    off = middle.cross(bd.Vector(*axis["dir"]).normalized()).length
    return round(off, 2) if off > POSITION_TOL else 0.0


def _bore(pkg: Package, h: Hole) -> dict:
    """Which bore of its part a declared hole is, counted from where the pin comes in, all the bores it reaches
    into, what is at its two ends (`open`, `closed`, or `goes_on` when only a piece of the bore was declared), and
    how far the bore and its chamfer go on there (less than 0: the description goes on beyond them). Bore 0:
    none can be made out where the description says, so the place itself is what is agreed on (`at`), as it is where
    another bore is so near that a pin between them could be in either. None: the part cannot be read."""
    part = pkg.parts[h.part]
    a, b = bd.Vector(*h.start), bd.Vector(*h.end)
    if not part.usable:
        return {"bore": None, "reaches": None, "ends": None, "beyond": None, "at": None}
    nothing = {"bore": 0, "reaches": [], "ends": None, "beyond": None, "at": [list(h.start), list(h.end)]}
    if (b - a).length < 1e-6:
        return nothing
    way = _along(part.shape, a, b)
    shape = bd.Plane(origin=a, z_dir=way).to_local_coords(part.shape)         # comes in at z 0, runs down
    size, off = (a - b).dot(way), bd.Plane(origin=a, z_dir=way).to_local_coords(b)
    there = [(math.hypot(x.x - off.X / 2, x.y - off.Y / 2), x) for x in geom.bores(shape) if x.parallel]       # half way down, as the checks do
    at = nothing["at"] if any(POSITION_TOL < d <= 6 * POSITION_TOL for d, _ in there) else None
    walls = sorted(((x.z1, x.z0, round(x.diameter, 3)) for d, x in there if d <= POSITION_TOL), reverse=True)
    segments: list[list[float]] = []
    for z1, z0, d in walls:                 # the wall of one bore can be in several faces
        last = next((s for s in segments if s[2] == d and z1 >= s[1] - POSITION_TOL), None)
        if last:
            last[1] = min(last[1], z0)
        else:
            segments.append([z1, z0, d])
    mine = [(min(0.0, s[0]) - max(-size, s[1]), -abs(s[2] - h.diameter.value), -n, s) for n, s in enumerate(segments, 1)]
    mine = [m for m in mine if m[0] >= min(0.1, 0.3 * size)]
    if not mine:
        return nothing
    _, _, n, (top, bottom, d) = max(mine, key=lambda m: (m[1], m[0], m[2]))

    def end(z: float, side: int, goes_on: float) -> str:
        past = goes_on > POSITION_TOL
        probe = geom.cylinder_z(0.4 * d, *sorted((z + side * POSITION_TOL, z + side * max(3 * POSITION_TOL, goes_on))))
        return "closed" if geom.common_volume(shape, probe)[0] > 0 else "goes_on" if past else "open"
    more = [top, -size - bottom]
    for k, (z, side) in enumerate(((top, 1), (bottom, -1))):
        # the opening ends where its chamfer does; said without the chamfer, the hole goes on, and nobody looks in there
        more[k] += side * (_chamfer(shape, off.X / 2, off.Y / 2, d / 2, z, side)[1] - z)
    return {"bore": -n, "reaches": sorted(-m[2] for m in mine), "at": at, "ends": [end(0.0, 1, more[0]), end(-size, -1, more[1])],
            "beyond": [round(m, 2) if abs(m) > POSITION_TOL else 0.0 for m in more]}


def _along(shape: bd.Shape, a: bd.Vector, b: bd.Vector) -> bd.Vector:
    """The way out of a hole declared from a to b: along the bore that is modelled there when the two points are a
    little off it, as the checks allow. Else a slanted line would find no bore, and nobody would see which one is meant."""
    said, best = (a - b).normalized(), None
    for face in shape.faces():
        if face.geom_type != bd.GeomType.CYLINDER:
            continue
        axis = face.axis_of_rotation
        d = axis.direction if axis.direction.dot(said) > 0 else -axis.direction
        off = max((p - axis.position).cross(d).length for p in (a, b))
        if off <= 2 * POSITION_TOL and (best is None or off < best[0]):
            best = (off, d)
    return best[1] if best else said


def fingerprint(entries: dict) -> str:
    return hashlib.sha256(canonical(entries)).hexdigest()


def same(then, now) -> bool:
    """A part that cannot be read now is no difference, nothing passes with it. One that could not be read then is
    one as soon as it can: nobody has seen which bore was meant."""
    if isinstance(then, dict) and isinstance(now, dict) and now.get("bore", 0) is None:
        then, now = ({k: v for k, v in x.items() if k not in _BORE} for x in (then, now))
    return canonical(then) == canonical(now)


def differences(before: dict, after: dict) -> list[dict]:
    """What is not as it was agreed on: [{ref, kind, before, after}], in the order of `after`, what was removed last."""
    out = [{"ref": k, "kind": "modified" if k in before else "added", "before": before.get(k), "after": v}
           for k, v in after.items() if k not in before or not same(before[k], v)]
    return out + [{"ref": k, "kind": "removed", "before": v, "after": None} for k, v in before.items() if k not in after]


def _as_written(entries: dict) -> bool:
    plan = entries.get("plan")
    return not deeper(entries, 8) and (plan is None or isinstance(plan, list) and all(isinstance(s, str) for s in plan))


def read(folder: Path) -> dict | None:
    """baseline.json, or None when there is none. ValueError when it cannot be used."""
    path = folder / NAME
    if not path.exists() and not path.is_symlink():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_twins)
        ok = (isinstance(data, dict) and data.get("schema") == SCHEMA and all(k in data for k in KEYS) and isinstance(data["requirements"], dict) and _as_written(data["requirements"])
              and all(isinstance(data[k], str) and data[k].strip() for k in ("accepted_by", "accepted_at", "fingerprint"))
              and fingerprint(data["requirements"]) == data["fingerprint"])
        if ok:
            _dt.datetime.fromisoformat(data["accepted_at"])
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError("基准文件坏了或被改过") from exc
    if not ok:
        raise ValueError("基准文件坏了或被改过")
    return data


def compare(folder: Path, entries: dict) -> dict:
    """The `baseline` block of a report: none, locked, changed or invalid."""
    nothing = {"fingerprint": None, "accepted_by": None, "accepted_at": None, "changes": []}
    try:
        base = read(folder)
    except ValueError:
        return {"status": "invalid", **nothing}
    if base is None:
        return {"status": "none", **nothing}
    changes = differences(base["requirements"], entries)
    return {"status": "changed" if changes else "locked", "fingerprint": base["fingerprint"],
            "accepted_by": one_line(base["accepted_by"]), "accepted_at": base["accepted_at"], "changes": changes}


def accept(pkg: Package, by: str, note: str = "") -> dict:
    """What baseline.json says once `by` has agreed to the requirements of this package."""
    entries = requirements(pkg)
    return {"schema": SCHEMA, "package_name": pkg.name, "accepted_by": one_line(by),
            "accepted_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "accepted_with": f"print-assembly-check {__version__}", "note": note,
            "requirements": entries, "fingerprint": fingerprint(entries)}


def dropped_steps(base: dict, pkg: Package) -> list[str]:
    """Steps that were agreed on and that this description does not have any more."""
    was = base.get("plan") or list(dict.fromkeys(pkg.plan_step(k.removeprefix("steps.")) for k in base if k.startswith("steps.")))
    there = {s["id"] for s in pkg.plan} if pkg.plan is not None else {pkg.plan_step(s.id) for s in pkg.steps}
    return [str(s) for s in was if s not in there] if isinstance(was, list) else []


def said(value) -> str:
    """One requirement on one line, for a person to read."""
    if isinstance(value, dict):
        return "，".join(f"{k} {said(v) if not isinstance(v, dict) else '（' + said(v) + '）'}" for k, v in value.items()) or "没有"
    if isinstance(value, list):
        return "、".join(said(v) for v in value) or "没有"
    return "没有" if value is None or value == "" else one_line(f"{value:.6f}".rstrip("0").rstrip(".") if isinstance(value, float) else value)
