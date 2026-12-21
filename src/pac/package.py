"""Assembly package: part STEP files + assembly.json (the assembly description).

Loading never raises for a single bad part: a missing file, an unreadable STEP or a
hash that does not match the description marks that part unusable, and every check
that depends on it reports "unchecked" instead of guessing.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import build123d as bd

from .geom import digest, load_step

SCHEMA = "pac.assembly/1"
FITS = {"tight", "slip", "loose", "self_tap"}
STEP_KEYS = {"all": {"id", "action", "title", "note"}, "state": {"installed"}, "place": {"part", "secured_by"},
             "hold": {"part", "for_holes"},
             "insert": {"part", "axis", "approach_mm", "through", "aligned_by", "removal_tool"}}
SOURCES = {"measured", "drawing", "model", "estimated"}
SOURCE_ZH = {"measured": "实测", "drawing": "图纸", "model": "模型", "estimated": "估的"}


class PackageError(ValueError):
    """The description itself is unusable (bad schema); nothing can be checked."""


@dataclass
class Dim:
    """A dimension with where it came from and how far it may be off."""
    value: float
    source: str
    range: tuple[float, float] | None = None
    note: str = ""

    @property
    def lo(self) -> float:
        return self.range[0] if self.range else self.value

    @property
    def hi(self) -> float:
        return self.range[1] if self.range else self.value

    @property
    def trusted(self) -> bool:
        """An estimate without an error range cannot be used for a worst-case answer."""
        return not (self.source == "estimated" and self.range is None)

    def describe(self) -> str:
        s = f"{self.value:g}（{SOURCE_ZH.get(self.source, self.source)}"
        if self.range:
            s += f"，{self.range[0]:g}–{self.range[1]:g}"
        return s + "）"


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _known_keys(raw: dict, allowed: set[str], where: str) -> None:
    """A misspelt field must not silently fall back to a default."""
    extra = sorted(set(raw) - allowed)
    if extra:
        raise PackageError(f"{where}: unknown field {extra[0]!r} (known: {', '.join(sorted(allowed))})")


def parse_dim(raw: Any, where: str) -> Dim:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        raw = {"value": raw, "source": "model"}
    if not isinstance(raw, dict) or not {"value", "source"} <= raw.keys():
        raise PackageError(f"{where}: expected a number or {{value, source, range}}")
    _known_keys(raw, {"value", "source", "range", "note"}, where)
    v, src, rng = raw["value"], raw["source"], raw.get("range")
    if not _is_number(v) or v <= 0:
        raise PackageError(f"{where}: value must be a positive number")
    if src not in SOURCES:
        raise PackageError(f"{where}: source must be one of {sorted(SOURCES)}")
    if rng is not None:
        if not isinstance(rng, list) or len(rng) != 2 or not all(map(_is_number, rng)) or not 0 < rng[0] <= rng[1]:
            raise PackageError(f"{where}: range must be [low, high]")
        rng = (float(rng[0]), float(rng[1]))
        # the nominal size may lie just outside (an m6 pin is always above nominal), not somewhere else
        if not rng[0] - 0.1 * v <= v <= rng[1] + 0.1 * v:
            raise PackageError(f"{where}: range {list(rng)} does not belong to value {v:g}")
    return Dim(float(v), src, rng, str(raw.get("note", "")))


@dataclass
class Part:
    name: str
    file: str
    sha256: str | None
    kind: str
    label: str
    spec: str | None = None
    shape: bd.Shape | None = None
    problem: str | None = None   # why the part cannot be used (missing / wrong version / unreadable)

    @property
    def usable(self) -> bool:
        return self.shape is not None and self.problem is None


@dataclass
class Hole:
    id: str
    part: str
    label: str
    start: tuple[float, float, float]
    end: tuple[float, float, float]
    diameter: Dim
    fit: str
    purpose: str = ""


@dataclass
class Step:
    id: str
    title: str
    action: str                     # state | place | hold | insert
    part: str | None = None
    installed: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    @property
    def aligned_by(self) -> list[str]:
        """Hold steps that keep the holes of this insert in line (one id or a list of ids)."""
        ref = self.raw.get("aligned_by") or []
        return [str(r) for r in ref] if isinstance(ref, list) else [str(ref)]


@dataclass
class Package:
    root: Path
    name: str
    data: dict
    parts: dict[str, Part]
    holes: dict[str, Hole]
    steps: list[Step]
    standard: dict[str, dict]
    tools: dict[str, dict]
    fit_rules: dict[str, float]
    notes: list[str]

    def installed_before(self, step_id: str) -> list[str]:
        """Parts in place when `step_id` starts."""
        out: list[str] = []
        for s in self.steps:
            if s.id == step_id:
                return out
            if s.action == "state":
                out = list(dict.fromkeys(out + s.installed))
            elif s.action in ("place", "insert") and s.part:
                out = list(dict.fromkeys(out + [s.part]))
        raise KeyError(step_id)

    def installed_at_end(self) -> list[str]:
        """Parts in place after the last step."""
        last = self.steps[-1]
        return list(dict.fromkeys(self.installed_before(last.id) + last.installed +
                                  ([last.part] if last.action in ("place", "insert") else [])))

    def loose_before(self, step_id: str) -> list[str]:
        """Placed parts that nothing holds yet when `step_id` starts (see `_held_before`)."""
        return [n for n, how in self._held_before(step_id).items() if how == "loose"]

    def wobbly_before(self, step_id: str) -> list[str]:
        """Placed parts held only by a pin that has clearance: they stay, but not in one exact spot."""
        return [n for n, how in self._held_before(step_id).items() if how == "wobbly"]

    def _held_before(self, step_id: str) -> dict[str, str]:
        """How each placed part is held when `step_id` starts: fixed / wobbly / loose.

        A part is fixed when its place step says how it stays put (`secured_by`) or a `state` step lists
        it. A pin or screw passes that on from one part it goes through to the others: a pin that is
        tight in both parts holds firmly, and so does a screw for what lies between its head and the last
        hole it bites into; anything else leaves play. A pin through loose parts only holds nothing. The
        pin itself is judged the same way: it stands firm only where it is tight."""
        fixed: set[str] = set()
        placed: list[str] = []                 # and inserted
        pins: list[dict[str, bool]] = []       # per insert: part -> does the pin grip it (the pin grips itself)
        clamped: list[set[str]] = []           # per insert: parts from the screw's head to its last thread, and the screw
        for s in self.steps:
            if s.id == step_id:
                break
            if s.action == "state":
                fixed |= set(s.installed)
            elif s.action == "place":
                placed.append(s.part)
                if s.raw.get("secured_by"):
                    fixed.add(s.part)
            elif s.action == "insert":
                holes = [self.holes[h] for h in s.raw["through"]]
                placed.append(s.part)
                pins.append({s.part: True, **{p: any(h.part == p and h.fit in ("tight", "self_tap") for h in holes)
                                              for p in {h.part for h in holes}}})
                last = max((i for i, h in enumerate(holes) if h.fit == "self_tap"), default=-1)
                clamped.append({h.part for h in holes[:last + 1]} | ({s.part} if last >= 0 else set()))
        else:
            raise KeyError(step_id)

        def spread(start: set[str], firm: bool) -> set[str]:
            held, before = set(start), None
            while before != held:
                before = set(held)
                for grip, clamp in zip(pins, clamped):
                    on = held & set(grip)
                    if not on:
                        continue
                    if not firm:
                        held |= set(grip)
                        continue
                    if clamp & held:
                        held |= clamp
                    if any(grip[p] for p in on):
                        held |= {p for p, g in grip.items() if g}
            return held

        firm = spread(fixed, True)
        some = spread(firm, False)
        return {n: "fixed" if n in firm else "wobbly" if n in some else "loose" for n in dict.fromkeys(placed)}

    def spec_dim(self, table: dict[str, dict], key: str | None, field_: str, where: str) -> Dim | None:
        """A dimension from the standard-part or tool table, or None when it is missing."""
        if not key or key not in table or field_ not in table[key]:
            return None
        return parse_dim(table[key][field_], f"{where}.{field_}")


def _vec3(raw: Any, where: str) -> tuple[float, float, float]:
    if (not isinstance(raw, list) or len(raw) != 3 or
            not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in raw)):
        raise PackageError(f"{where}: expected [x, y, z]")
    return (float(raw[0]), float(raw[1]), float(raw[2]))


TABLE_KEYS = {"standard_parts": {"label", "note", "diameter", "length", "tip_chamfer"},
              "tools": {"label", "note", "diameter", "reach"}}


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict:
    """JSON lets a key appear twice and keeps the last one, which would drop a part without a word."""
    out = dict(pairs)
    if len(out) != len(pairs):
        seen: set[str] = set()
        raise PackageError(f"assembly.json: {next(k for k, _ in pairs if k in seen or seen.add(k))!r} is defined twice")
    return out


def _dim_tables(raw: Any, where: str) -> dict[str, dict]:
    """standard_parts / tools: every field except label and note is a dimension."""
    for name, row in raw.items():
        _known_keys(row, TABLE_KEYS[where], f"{where}.{name}")
        for k, v in row.items():
            if k not in ("label", "note"):
                parse_dim(v, f"{where}.{name}.{k}")
    return raw


def _fit_rules(raw: dict) -> dict[str, float]:
    rules = {"tight_max_clearance": 0.05, "slip_max_clearance": 0.4, "tight_max_interference": 0.1,
             "self_tap_max_interference": 0.7}
    _known_keys(raw, set(rules), "fit_rules")
    for k, v in raw.items():
        if not _is_number(v) or v < 0:
            raise PackageError(f"fit_rules.{k}: must be a number, 0 or more")
    rules.update(raw)
    if rules["tight_max_clearance"] > rules["slip_max_clearance"]:
        raise PackageError("fit_rules: tight_max_clearance must not exceed slip_max_clearance")
    return rules


def _check_sequence(pkg: Package) -> None:
    """Steps that contradict each other would drop a part from the checks without a word."""
    done: list[str] = []
    for i, s in enumerate(pkg.steps):
        where = f"steps[{i}] ({s.id})"
        new = s.installed if s.action == "state" else [s.part] if s.action in ("place", "insert") else []
        again = [n for n in new if n in done and s.action != "state"]
        if again:
            raise PackageError(f"{where}: {again[0]!r} is already installed")
        if s.action == "hold":
            if s.part not in done:
                raise PackageError(f"{where}: holds {s.part!r}, which is not there yet")
            if any(pkg.holes[h].part != s.part for h in s.raw["for_holes"]):
                raise PackageError(f"{where}: for_holes must be holes of {s.part!r}")
        if s.action == "insert":
            for h in s.raw["through"]:
                if pkg.holes[h].part not in done:
                    raise PackageError(f"{where}: goes through {h!r}, but {pkg.holes[h].part!r} is not installed yet")
            for ref in s.aligned_by:
                hold = next((p for p in pkg.steps[:i] if p.id == ref and p.action == "hold"), None)
                if hold is None:
                    raise PackageError(f"{where}: aligned_by {ref!r} is not an earlier hold step")
                if not set(hold.raw["for_holes"]) & set(s.raw["through"]):
                    raise PackageError(f"{where}: hold step {ref!r} aligns none of the holes in through")
        done += [n for n in new if n not in done]
    unused = [n for n in pkg.parts if n not in done]
    if unused:
        raise PackageError(f"parts.{unused[0]}: no step installs it, so nothing would be checked against it")


def _load_shape(part: Part, f: Path) -> str | None:
    """Read the part's STEP into `part.shape`; returns why it cannot be used, if it cannot."""
    try:
        if not f.is_file():
            return f"缺文件 {part.file}"
        if not part.sha256:
            return "说明里没记文件指纹（sha256），不知道是哪一版"
        if digest(f) != part.sha256:
            return f"文件版本和说明不符（{part.file} 的 sha256 对不上）"
        part.shape = load_step(f)
    except Exception as exc:  # noqa: BLE001 - any read or kernel failure makes only this part unusable
        return f"读不了 {part.file}：{exc}"
    return None


def _check_insert(s: dict, holes: dict[str, Hole], where: str) -> None:
    """The parts of an insert a wrong value would turn into a wrong answer instead of an error."""
    d = bd.Vector(*s["axis"]["dir"])
    if d.length < 1e-9:
        raise PackageError(f"{where}.axis.dir: must not be zero")
    d = d.normalized()
    if not s["through"]:
        raise PackageError(f"{where}.through: needs at least one hole")
    ap = s.get("approach_mm", 20.0)
    if not _is_number(ap) or ap <= 0:
        raise PackageError(f"{where}.approach_mm: must be a positive number")
    last = None
    for hid in s["through"]:
        a, b = bd.Vector(*holes[hid].start), bd.Vector(*holes[hid].end)
        run = (b - a).dot(d)
        if run <= 0:
            raise PackageError(f"{where}: hole {hid!r} must run from -> to along axis.dir")
        if ((b - a) - d * run).length > 0.05:
            raise PackageError(f"{where}: hole {hid!r} is not parallel to axis.dir")
        if last is not None and a.dot(d) <= last + 1e-6:
            raise PackageError(f"{where}.through: holes must be listed in the order they are reached")
        last = a.dot(d)


def load(root: Path | str) -> Package:
    """Read a package. A description that cannot be used as written raises PackageError."""
    root = Path(root)
    path = root / "assembly.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except PackageError:
        raise
    except (OSError, ValueError) as exc:     # ValueError: bad JSON or not UTF-8
        raise PackageError(f"cannot read {path}: {exc}") from exc
    try:
        return _parse(root, data)
    except PackageError:
        raise
    except (AttributeError, KeyError, TypeError, IndexError, ValueError, OverflowError, OSError) as exc:
        # a list where an object belongs, null, a number or path no machine can hold ...
        raise PackageError(f"assembly.json has a value that cannot be used: {exc}") from exc


def _parse(root: Path, data: dict) -> Package:
    if data.get("schema") != SCHEMA:
        raise PackageError(f"assembly.json schema must be {SCHEMA!r}")
    if data.get("units") != "mm":
        raise PackageError('assembly.json units must be "mm"')
    _known_keys(data, {"schema", "name", "units", "frame", "source", "parts", "standard_parts", "tools", "holes",
                       "fit_rules", "steps", "notes"}, "assembly.json")

    parts: dict[str, Part] = {}
    for name, p in (data.get("parts") or {}).items():
        if not isinstance(p, dict) or "file" not in p:
            raise PackageError(f"parts.{name}: needs a file")
        _known_keys(p, {"file", "sha256", "kind", "label", "spec"}, f"parts.{name}")
        if not (root / p["file"]).resolve().is_relative_to(root.resolve()):
            raise PackageError(f"parts.{name}: file must be inside the package folder")
        part = Part(name, p["file"], p.get("sha256"), p.get("kind", "printed"), p.get("label", name), p.get("spec"))
        part.problem = _load_shape(part, root / part.file)
        parts[name] = part

    holes: dict[str, Hole] = {}
    for i, h in enumerate(data.get("holes") or []):
        where = f"holes[{i}]"
        if not isinstance(h, dict) or not {"id", "part", "from", "to", "diameter", "fit"} <= h.keys():
            raise PackageError(f"{where}: needs id, part, from, to, diameter, fit")
        _known_keys(h, {"id", "part", "label", "from", "to", "diameter", "fit", "purpose"}, where)
        if h["part"] not in parts:
            raise PackageError(f"{where}: unknown part {h['part']!r}")
        if h["id"] in holes:
            raise PackageError(f"{where}: duplicate id {h['id']!r}")
        if h["fit"] not in FITS:
            raise PackageError(f"{where}: fit must be one of {sorted(FITS)}")
        holes[h["id"]] = Hole(h["id"], h["part"], h.get("label", h["id"]), _vec3(h["from"], where + ".from"),
                              _vec3(h["to"], where + ".to"), parse_dim(h["diameter"], where + ".diameter"),
                              h["fit"], h.get("purpose", ""))

    steps: list[Step] = []
    for i, s in enumerate(data.get("steps") or []):
        where = f"steps[{i}]"
        if not isinstance(s, dict) or "id" not in s or s.get("action") not in ("state", "place", "hold", "insert"):
            raise PackageError(f"{where}: needs id and action state|place|hold|insert")
        _known_keys(s, STEP_KEYS["all"] | STEP_KEYS[s["action"]], where)
        for n in s.get("installed", []) + ([s["part"]] if s.get("part") else []):
            if n not in parts:
                raise PackageError(f"{where}: unknown part {n!r}")
        if s["action"] in ("place", "hold", "insert") and not s.get("part"):
            raise PackageError(f"{where}: {s['action']} needs a part")
        if s["action"] == "insert":
            for k in ("axis", "through"):
                if k not in s:
                    raise PackageError(f"{where}: insert needs {k}")
            _vec3(s["axis"].get("point"), where + ".axis.point")
            _vec3(s["axis"].get("dir"), where + ".axis.dir")
            for hid in s["through"]:
                if hid not in holes:
                    raise PackageError(f"{where}: unknown hole {hid!r}")
            _check_insert(s, holes, where)
        if s["action"] == "hold":
            if not s.get("for_holes"):
                raise PackageError(f"{where}: hold needs for_holes")
            for hid in s["for_holes"]:
                if hid not in holes:
                    raise PackageError(f"{where}: unknown hole {hid!r}")
        steps.append(Step(str(s["id"]), s.get("title", str(s["id"])), s["action"], s.get("part"),
                          list(s.get("installed", [])), s))
    if len({s.id for s in steps}) != len(steps):
        raise PackageError("duplicate step ids")
    if not steps:
        raise PackageError("assembly.json has no steps")

    pkg = Package(root, data.get("name", root.name), data, parts, holes, steps,
                  _dim_tables(data.get("standard_parts") or {}, "standard_parts"),
                  _dim_tables(data.get("tools") or {}, "tools"),
                  _fit_rules(data.get("fit_rules") or {}), list(data.get("notes") or []))
    for p in parts.values():
        if p.spec is not None and p.spec not in pkg.standard:
            raise PackageError(f"parts.{p.name}: unknown spec {p.spec!r}")
    for s in steps:
        tool = s.raw.get("removal_tool")
        if tool is not None and tool not in pkg.tools:
            raise PackageError(f"step {s.id}: unknown removal_tool {tool!r}")
    _check_sequence(pkg)
    return pkg
