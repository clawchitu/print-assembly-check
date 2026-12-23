"""Assembly package: part STEP files + assembly.json (the assembly description).

Loading never raises for a single bad part: a missing file, an unreadable STEP or a
hash that does not match the description marks that part unusable, and every check
that depends on it reports "unchecked" instead of guessing.
"""
from __future__ import annotations

import hashlib
import json
import re
import math
import shutil
import tempfile
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path, PureWindowsPath
from typing import Any

import build123d as bd

from . import fixing, joints, later, not_drawn
from .geom import digest, load_step
from .text import reason

NOT_SAID = "没说要多紧，先写成过孔"          # `purpose` of a hole whose fit nobody has said: the one it has is a stand-in
SCHEMAS = ("pac.assembly/1", "pac.assembly/2")        # /2 = /1 and more fields, all of them optional
FITS = {"tight", "slip", "loose", "self_tap"}
NEW_FITS = {"thread", "heat_set"}      # only in pac.assembly/2
STEP_KEYS = {"all": {"id", "action", "title", "note"}, "state": {"installed"}, "place": {"part", "secured_by"},
             "hold": {"part", "for_holes"}, "join": {"sub", "secured_by"},
             "insert": {"part", "axis", "approach_mm", "through", "aligned_by", "removal_tool"}, "connect": {"plug", "to", "port"}}
FIT_DEFAULTS = {"tight_max_clearance": 0.05, "slip_max_clearance": 0.4, "tight_max_interference": 0.1,
                "self_tap_max_interference": 0.7}
HEAT_SET = {"heat_set_max_interference": 0.4}       # only in pac.assembly/2
RULE_DEFAULTS = {"tip_min_gap": 1.0, "passage_min": 1.0, "head_recess_extra": 1.5, "min_gap": 1.0,
                 "gear_min_depth_coef": 1.7, "gear_min_contact_ratio": 1.2, "axial_float_max": 0.6}                # design rules that are not about fits
MOTION_RULES = {"motion_min_gap", "servo_share"}                   # only for what moves (moves.py); not among the defaults, so that a package without joints asks for the same as before
WRAP_TOL = 10.0         # degrees, estimated: how far off it may be said how much of a round a wire makes ...
WIRE_ROUND_TOL = 1.0    # mm, estimated: ... and how much nearer to the axis it may be at one end of it
APPROACH = 20.0         # mm above the entry a pin starts from, when the description does not say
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


def belongs(action: str, step: str) -> bool:
    """Is this action, 14a, part of that step, 14? "1" does not take 14a."""
    action = action if "#" in step else action.partition("#")[0]        # 24c#2 is one of the four of 24c
    return action == step or bool(step[-1:].isdigit() and re.fullmatch(re.escape(step) + "[A-Za-z]+", action))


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
    model: str = "exact"         # how far it is to be trusted: exact, envelope or schematic
    mass: Dim | None = None      # g, as weighed; what is said of its spec counts when this is not
    density: Dim | None = None   # g/cm3 of what it is made of, for a part that is not weighed: it is no heavier than solid
    soft: bool = False           # it bends or can be squeezed (TPU, rubber): nothing that takes it for stiff is a proof
    shape: bd.Shape | None = None
    sha256_found: str | None = None   # of the file as it is; None when it is missing or cannot be read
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
    modelled: bool = True


@dataclass
class Step:
    id: str
    title: str
    action: str                     # state | place | hold | insert
    part: str | None = None
    installed: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    @property
    def picture(self) -> str:
        """The name of its section image. No "#": in the address of a web page that would end the path."""
        return f"section_{self.id.replace('#', '-')}.png"

    @property
    def where(self) -> str:
        """The sub-assembly it works on."""
        return self.raw.get("in", "main")

    @property
    def brings(self) -> list[str]:
        """The parts this step puts in place."""
        return self.installed if self.action == "state" else [self.part, *(self.raw.get("with") or [])] if self.action in ("place", "insert") else []

    @property
    def aligned_by(self) -> list[str]:
        """Hold steps that keep the holes of this insert in line (one id or a list of ids)."""
        ref = self.raw.get("aligned_by") or []
        return [str(r) for r in ref] if isinstance(ref, list) else [str(ref)]


@dataclass
class Round:
    """How a wire gets to a point: around a joint, as far from its axis as the two points are."""
    joint: str
    wrap: float                     # degrees it goes around as drawn, right-handed about the axis of the joint


@dataclass
class Wire:
    id: str
    label: str
    length: Dim | None              # of the wire as it is, from its first point to its last
    mass: Dim | None
    points: list[tuple[str, tuple[float, float, float], Round | None]]      # (part it is held at, where as drawn, how it gets there; None: straight)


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
    rules: dict[str, float]
    notes: list[str]
    stackups: list[dict]
    gears: list[dict]
    sha256: str = ""                # of assembly.json
    later: dict[str, list[str]] = field(default_factory=dict)       # {action: what it uses that is not checked by yet}
    sizes: dict[str, Any] = field(default_factory=dict)             # {part: sizes.Sizes}, filled as they are asked for
    joints: list[joints.Joint] = field(default_factory=list)        # the one nearer to the base first
    poses: dict[str, dict[str, float]] = field(default_factory=dict)
    fixed: list[str] = field(default_factory=list)      # said to stand still, for parts that only touch what moves
    up: tuple[float, float, float] | None = None        # of length 1, away from the ground; None = nobody said
    volts: str | None = None                            # what the servos run on, as the columns of standard_parts are named
    wires: list[Wire] = field(default_factory=list)
    not_drawn: dict | None = None                 # what is there and in none of the models; None = nobody said
    plan: list[dict] | None = None  # every step of the whole assembly; None = the description does not say

    def plan_step(self, action: str) -> str:
        """The step of the plan an action belongs to; without a plan, 14a, 14b and 14c are taken to be step 14."""
        for s in self.plan or []:
            if belongs(action, s["id"]):
                return s["id"]
        action = action.partition("#")[0]
        m = re.fullmatch(r"(.*[0-9])[A-Za-z]+", action)
        return m.group(1) if m else action

    @cached_property
    def _in_place(self) -> list[dict[str, list[str]]]:
        """Before every step and after the last: what each sub-assembly on the bench holds. The first that a
        join brings into another is gone after it."""
        now: dict[str, list[str]] = {}
        out = [now]
        for s in self.steps:
            now = dict(now)
            new = now.pop(s.raw.get("sub"), []) if s.action == "join" else s.brings
            now[s.where] = list(dict.fromkeys(now.get(s.where, []) + new))
            out.append(now)
        return out

    def installed_before(self, step_id: str) -> list[str]:
        """Parts in place where `step_id` works when it starts: what lies elsewhere on the bench is not in its way."""
        i = next((i for i, s in enumerate(self.steps) if s.id == step_id), None)
        if i is None:
            raise KeyError(step_id)
        return self._in_place[i].get(self.steps[i].where, [])

    def carried(self, step: Step) -> list[str]:
        """What a step brings along: its parts, or for a join all that the sub-assembly holds by then."""
        return self._in_place[self.steps.index(step)].get(step.raw["sub"], []) if step.action == "join" else step.brings

    def installed_at_end(self) -> list[str]:
        """Parts in place after the last step."""
        return [n for names in self._in_place[-1].values() for n in names]

    def first_with(self, parts: list[str], holes: list[str] = ()) -> Step:
        """The first action after which these parts stand in one sub-assembly and all that goes through these holes is in
        (what is only said to be in place is not looked at: the next one that is)."""
        last = max((i for i, s in enumerate(self.steps) if s.action == "insert" and set(s.raw["through"]) & set(holes)), default=0)
        i = next(i for i, now in enumerate(self._in_place[1:]) if i >= last and any(set(parts) <= set(names) for names in now.values()))
        real = [k for k, s in enumerate(self.steps) if s.action != "state"]
        return self.steps[next((k for k in real if k >= i), real[-1] if real else i)]

    def spec_dim(self, table: dict[str, dict], key: str | None, field_: str, where: str) -> Dim | None:
        """A dimension from the standard-part or tool table, or None when it is missing."""
        if not key or key not in table or field_ not in table[key]:
            return None
        return parse_dim(table[key][field_], f"{where}.{field_}")


def gear_depth(gear: dict, rules: dict | None = None) -> float:
    """How many modules deep the teeth have to reach: what the package says, or the default, more for teeth that are longer
    than usual. Shorter ones get no discount: whether they carry with less is not known."""
    said = (rules or {}).get("gear_min_depth_coef")
    return said if said is not None else RULE_DEFAULTS["gear_min_depth_coef"] * max(1.0, gear["addendum_coef"])


def _vec3(raw: Any, where: str) -> tuple[float, float, float]:
    if (not isinstance(raw, list) or len(raw) != 3 or
            not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in raw)):
        raise PackageError(f"{where}: expected [x, y, z]")
    return (float(raw[0]), float(raw[1]), float(raw[2]))


TABLE_KEYS = {"standard_parts": {"label", "note", "diameter", "length", "tip_chamfer"},
              "tools": {"label", "note", "diameter", "reach"}}
# of a part that moves; no check of an assembly needs them, so they are read and never make a step unchecked
BY_VOLTAGE = {"stall_kgcm", "speed_dps"}
VOLTS = re.compile(r"[1-9][0-9]?(\.[0-9]*[1-9])?")       # one way to write each: 6, not 6.0
MOVES = {"mass_g", "travel_deg"} | BY_VOLTAGE


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict:
    """JSON lets a key appear twice and keeps the last one, which would drop a part without a word."""
    out = dict(pairs)
    if len(out) != len(pairs):
        seen: set[str] = set()
        raise PackageError(f"assembly.json: {next(k for k, _ in pairs if k in seen or seen.add(k))!r} is defined twice")
    return out


def _dim_tables(raw: Any, where: str, new: bool) -> dict[str, dict]:
    """standard_parts / tools: every field except label and note is a dimension."""
    for name, row in raw.items():
        _known_keys(row, TABLE_KEYS[where] | (later.TABLE[where] | (MOVES if where == "standard_parts" else set()) if new else set()), f"{where}.{name}")
        for k, v in row.items():
            if k in ("straight", "socket"):
                if not isinstance(v, bool):
                    raise PackageError(f"{where}.{name}.{k}: must be true or false")
            elif k in BY_VOLTAGE and where == "standard_parts":
                if not isinstance(v, dict) or not v or not all(VOLTS.fullmatch(u) for u in v):
                    raise PackageError(f'{where}.{name}.{k}: expected {{"6": {{value, source}}, "7.4": ...}}, by volts')
                for u, x in v.items():
                    parse_dim(x, f"{where}.{name}.{k}.{u}")
            elif k not in ("label", "note"):
                parse_dim(v, f"{where}.{name}.{k}")
    return raw


def _fit_rules(raw: dict, new: bool = True) -> dict[str, float]:
    rules = FIT_DEFAULTS | (HEAT_SET if new else {})
    _known_keys(raw, set(rules), "fit_rules")
    for k, v in raw.items():
        if not _is_number(v) or v < 0:
            raise PackageError(f"fit_rules.{k}: must be a number, 0 or more")
    rules.update(raw)
    if rules["tight_max_clearance"] > rules["slip_max_clearance"]:
        raise PackageError("fit_rules: tight_max_clearance must not exceed slip_max_clearance")
    return rules


def _stackups(raw: Any, parts: dict[str, Part]) -> list[dict]:
    """Sizes that are a guess and decide where a part is: which part moves with them, which way, from what."""
    if not isinstance(raw, list) or not all(isinstance(s, dict) for s in raw):
        raise PackageError("stackups: expected a list of {id, dim, dir, moves, relative_to}")
    out: list[dict] = []
    for i, s in enumerate(raw):
        where = f"stackups[{i}]"
        if not {"id", "dim", "dir", "moves", "relative_to"} <= s.keys():
            raise PackageError(f"{where}: needs id, dim, dir, moves, relative_to")
        _known_keys(s, {"id", "label", "dim", "dir", "moves", "relative_to", "note"}, where)
        _check_id(s["id"], where)
        if s["id"] in {o["id"] for o in out}:
            raise PackageError(f"{where}: duplicate id {s['id']!r}")
        if s["id"] == "together":
            raise PackageError(f"{where}: 'together' is kept for all of them at once")
        moves = s["moves"] if isinstance(s["moves"], list) else [s["moves"]]
        for n in (*moves, s["relative_to"]):
            if not isinstance(n, str) or n not in parts:
                raise PackageError(f"{where}: unknown part {n!r}")
        if not moves or s["relative_to"] in moves:
            raise PackageError(f"{where}: moves must name a part, and not the one it is measured from")
        way = _vec3(s["dir"], f"{where}.dir")
        if math.hypot(*way) < 1e-9:
            raise PackageError(f"{where}.dir: must not be zero")
        out.append({"id": s["id"], "label": str(s.get("label", s["id"])), "dim": parse_dim(s["dim"], f"{where}.dim"), "dir": way,
                    "moves": moves, "relative_to": s["relative_to"]})
    return out


def _gears(raw: Any, parts: dict[str, Part], holes: dict[str, Hole]) -> list[dict]:
    """Pairs of spur gears: the teeth of both wheels, and where their axes are."""
    if not isinstance(raw, list) or not all(isinstance(g, dict) for g in raw):
        raise PackageError("gears: expected a list of {id, module, pressure_angle, addendum_coef, a, b}")
    for i, g in enumerate(raw):
        where = f"gears[{i}]"
        need = {"id", "module", "pressure_angle", "addendum_coef", "a", "b"}
        if not need <= g.keys():
            raise PackageError(f"{where}: needs {', '.join(sorted(need))}")
        _known_keys(g, need | {"label", "note", "full_turn"}, where)
        if "full_turn" in g and not isinstance(g["full_turn"], bool):
            raise PackageError(f"{where}.full_turn: must be true or false")
        _check_id(g["id"], where)
        if g["id"] in [o["id"] for o in raw[:i]]:
            raise PackageError(f"{where}: duplicate id {g['id']!r}")
        if not all(_is_number(g[k]) and g[k] > 0 for k in ("module", "pressure_angle", "addendum_coef")) or g["pressure_angle"] >= 45:
            raise PackageError(f"{where}: module, pressure_angle (below 45) and addendum_coef must be positive numbers")
        for k in "ab":
            w, at = g[k], f"{where}.{k}"
            if not isinstance(w, dict) or ("axis" in w) == ("axis_hole" in w) or not isinstance(w.get("part"), str) or w["part"] not in parts:
                raise PackageError(f"{at}: needs a part, its teeth, and either axis or axis_hole")
            _known_keys(w, {"part", "teeth", "axis", "axis_hole"}, at)
            if type(w.get("teeth")) is not int or w["teeth"] < 4:
                raise PackageError(f"{at}.teeth: must be a whole number, 4 or more")
            if "axis_hole" in w and (not isinstance(w["axis_hole"], str) or w["axis_hole"] not in holes or holes[w["axis_hole"]].part != w["part"]):
                raise PackageError(f"{at}.axis_hole: must be a hole of {w['part']!r}")
            if "axis" in w:
                if not isinstance(w["axis"], dict):
                    raise PackageError(f"{at}.axis: needs point and dir")
                _known_keys(w["axis"], {"point", "dir"}, f"{at}.axis")
                _vec3(w["axis"].get("point"), f"{at}.axis.point")
                if math.hypot(*_vec3(w["axis"].get("dir"), f"{at}.axis.dir")) < 1e-9:
                    raise PackageError(f"{at}.axis.dir: must not be zero")
        if g["a"]["part"] == g["b"]["part"]:
            raise PackageError(f"{where}: a and b are the same part")
    return raw


def _check_port(s: dict, parts: dict[str, Part], where: str) -> None:
    """What is plugged in, into which part, where and which way."""
    if not {"plug", "to", "port"} <= s.keys():
        raise PackageError(f"{where}: connect needs plug, to and port")
    if not isinstance(s["to"], str) or s["to"] not in parts:
        raise PackageError(f"{where}.to: unknown part {s['to']!r}")
    port = s["port"]
    if not isinstance(port, dict) or not {"point", "dir", "source"} <= port.keys():
        raise PackageError(f"{where}.port: needs point, dir and source")
    _known_keys(port, {"point", "dir", "source", "note", "wide"}, f"{where}.port")
    _vec3(port["point"], f"{where}.port.point")
    if math.hypot(*_vec3(port["dir"], f"{where}.port.dir")) < 1e-9:
        raise PackageError(f"{where}.port.dir: must not be zero")
    if "wide" in port:
        wide = _vec3(port["wide"], f"{where}.port.wide")
        if not 1e-9 < math.hypot(*wide) < 1e9 or abs(math.sumprod(wide, port["dir"])) > 1e-3 * math.hypot(*wide) * math.hypot(*port["dir"]):
            raise PackageError(f"{where}.port.wide: expected a nonzero direction perpendicular to port.dir")
    if port["source"] not in SOURCES:
        raise PackageError(f"{where}.port.source: must be one of {sorted(SOURCES)}")


def _wires(raw: Any, parts: dict[str, Part], known: list[joints.Joint]) -> list[Wire]:
    if not isinstance(raw, list) or not all(isinstance(w, dict) for w in raw):
        raise PackageError("wires 要写成一列线，每根是 {id, length, points}")
    out: list[Wire] = []
    named = {j.id: j for j in known}
    link = joints.Linkage(known, parts)
    for i, w in enumerate(raw):
        where = f"wires[{i}]"
        _known_keys(w, {"id", "label", "length", "mass_g", "points", "note"}, where)
        _check_id(w.get("id"), where)
        if str(w["id"]).lower() in {o.id.lower() for o in out}:
            raise PackageError(f"{where}: 有两根线都叫 {w['id']}")
        points = w.get("points", [])
        if not isinstance(points, list) or len(points) == 1 or not all(isinstance(p, dict) for p in points):
            raise PackageError(f"{where}.points: 至少写两个走线点 {{on, at}}，第一个是线的一头，最后一个是另一头")
        got: list[tuple[str, tuple[float, float, float], Round | None]] = []
        for k, p in enumerate(points):
            at = f"{where}.points[{k}]"
            _known_keys(p, {"on", "at", "round"}, at)
            if not isinstance(p.get("on"), str) or p["on"] not in parts:
                raise PackageError(f"{at}.on: 没有 {p.get('on')!r} 这个件")
            spot, way = _vec3(p.get("at"), f"{at}.at"), None
            if (r := p.get("round")) is not None:
                if not isinstance(r, dict) or set(r) != {"joint", "wrap"} or not isinstance(r["joint"], str) or r["joint"] not in named or not _is_number(r["wrap"]):
                    raise PackageError(f"{at}.round: 要写 {{joint 绕哪个关节, wrap 画的样子绕了几度}}")
                j = named[r["joint"]]
                if not got or {link.link_of[p["on"]], link.link_of[got[-1][0]]} != {j.id, link.parent[j.id]}:
                    raise PackageError(f"{at}.round: 绕着 {j.id} 走的一段，一头要在跟着它转的件上，另一头要在它装着的那一节上")
                way = Round(j.id, _wrap(j, got[-1][1], spot, float(r["wrap"]), f"{at}.round"))
            got.append((p["on"], spot, way))
        out.append(Wire(str(w["id"]), str(w.get("label", w["id"])), parse_dim(w["length"], f"{where}.length") if "length" in w else None,
                        parse_dim(w["mass_g"], f"{where}.mass_g") if "mass_g" in w else None, got))
    return out


def _wrap(j: joints.Joint, a: tuple, b: tuple, wrap: float, where: str) -> float:
    """How far a wire goes around from a to b: exactly what these two points make it, `wrap` says which way and how many rounds."""
    way = bd.Vector(*j.dir)
    u, v = (d - way * d.dot(way) for d in (bd.Vector(*p) - bd.Vector(*j.point) for p in (a, b)))
    if min(u.length, v.length) < WIRE_ROUND_TOL or abs(u.length - v.length) > WIRE_ROUND_TOL:
        raise PackageError(f"{where}: 两个点离转轴 {u.length:.1f} 和 {v.length:.1f}，要一样远（差不到 {WIRE_ROUND_TOL:g}），也不能在轴上：线就沿这个半径绕")
    off = (math.degrees(math.atan2(u.cross(v).dot(way), u.dot(v))) - wrap + 180) % 360 - 180
    if abs(off) > WRAP_TOL:
        raise PackageError(f"{where}: wrap 写的是 {wrap:g} 度，按这两个点算差 {abs(off):.0f} 度")
    return wrap + off


def _up(raw: Any) -> tuple[float, float, float]:
    x, y, z = _vec3(raw, "up")
    size = math.hypot(x, y, z)
    if size < 1e-9:
        raise PackageError("up: 方向是零，看不出哪边朝上")
    return x / size, y / size, z / size


def _volts(raw: Any) -> str:
    if not _is_number(raw) or not VOLTS.fullmatch(f"{raw:g}"):
        raise PackageError("volts: 要写一个数，舵机用几伏，比如 6 或 7.4")
    return f"{raw:g}"


def _rules(raw: dict) -> dict[str, float]:
    _known_keys(raw, set(RULE_DEFAULTS) | later.RULE_KEYS | MOTION_RULES, "rules")
    for k, v in raw.items():
        if not _is_number(v) or v < 0:
            raise PackageError(f"rules.{k}: must be a number, 0 or more")
    if not 0 < raw.get("servo_share", 1) <= 1:
        raise PackageError("rules.servo_share: 要大于 0，不超过 1（堵转的几成）")
    return RULE_DEFAULTS | {k: v for k, v in raw.items() if k in RULE_DEFAULTS}


def _check_id(raw: Any, where: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", str(raw)):          # it names files too
        raise PackageError(f"{where}: id may only have letters, digits, '.', '_' and '-', up to 64")


def nth(k: int, n: int) -> str:
    """What the title of one of several gets at its end."""
    return f"（{k}/{n}）"


def _patterns(raw: Any) -> dict[str, list]:
    """Offsets for things there are several of, like the four screws of a flange."""
    if not isinstance(raw, dict):
        raise PackageError("patterns: must be {name: [[x, y, z], ...]}")
    for name, rows in raw.items():
        if not isinstance(rows, list) or len(rows) < 2:
            raise PackageError(f"patterns.{name}: needs at least two offsets")
        seen = [_vec3(o, f"patterns.{name}[{i}]") for i, o in enumerate(rows)]
        if any(math.dist(a, b) < 1e-3 for i, a in enumerate(seen) for b in seen[:i]):
            raise PackageError(f"patterns.{name}: two offsets are the same")
    return raw


def _moved(point: Any, by: list, where: str) -> list[float]:
    return [round(a + b, 9) for a, b in zip(_vec3(point, where), by)]


def _wrote(rows: Any, row: Any, i: int, name: str) -> str:
    """Where in the description to look for the i-th hole or step after `_expand`: `steps[3] (24c#2)`."""
    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
        return f"{name}[{i}]"
    ids = [r.get("id") if isinstance(r, dict) else None for r in rows]
    n = row["id"] if row["id"] in ids else row["id"].partition("#")[0]
    return f"{name}[{ids.index(n) if n in ids else i}] ({row['id']})"


def _expand(data: dict) -> dict:
    """Write out every hole and insert that has a `repeat`: 24c with four offsets becomes 24c#1 ... 24c#4, and so
    do its holes and its part. Nothing after this knows that there was a pattern."""
    pats = _patterns(data.get("patterns") or {})
    parts, holes, steps = data.get("parts") or {}, [], []
    copies: dict[str, str] = {}             # {hole id: its pattern}
    for name in ("holes", "steps"):
        ids = [(str(r["id"]).lower(), "repeat" in r) for r in data.get(name) or [] if isinstance(r, dict) and "id" in r]
        both = [n for n, again in ids if again and sum(n == m for m, _ in ids) > 1]
        if both:
            raise PackageError(f"{name}: {both[0]!r} is repeated and is there on its own too: the same id twice")

    def pattern(row: dict, where: str) -> str:
        name = row["repeat"]
        if not isinstance(name, str) or name not in pats:
            raise PackageError(f"{where}: unknown pattern {name!r}")
        return name
    for i, h in enumerate(data.get("holes") or []):
        if not isinstance(h, dict) or "repeat" not in h:
            holes.append(h)
            continue
        where = f"holes[{i}]"
        if "#" in h["id"]:
            raise PackageError(f"{where}: the id of a hole that is repeated must not have a '#'")
        copies[h["id"]] = name = pattern(h, where)
        for k, by in enumerate(pats[name], 1):
            one = {f: v for f, v in h.items() if f != "repeat"} | {"id": f"{h['id']}#{k}", "from": _moved(h["from"], by, f"{where}.from"),
                                                                    "to": _moved(h["to"], by, f"{where}.to")}
            one.setdefault("label", h["id"])
            if h["part"] not in parts:          # a nut in every one of them
                one["part"] = f"{h['part']}#{k}"
            holes.append(one)
    for i, s in enumerate(data.get("steps") or []):
        where = f"steps[{i}]"
        if not isinstance(s, dict):
            steps.append(s)
            continue
        if s.get("action") == "hold" and isinstance(s.get("for_holes"), list):
            s = s | {"for_holes": [f"{h}#{k}" if h in copies else h for h in s["for_holes"]
                                   for k in (range(1, len(pats[copies[h]]) + 1) if h in copies else (0,))]}
        if "repeat" not in s:
            bad = [h for h in s.get("through") or [] if h in copies]
            if bad:
                raise PackageError(f"{where}: hole {bad[0]!r} is there {len(pats[copies[bad[0]]])} times: write #1, #2 ... or repeat the step")
            steps.append(s)
            continue
        if s.get("action") != "insert":
            raise PackageError(f"{where}: only an insert can be repeated")
        name = pattern(s, where)
        odd = [h for h in s["through"] if copies.get(h) != name]
        if odd:
            raise PackageError(f"{where}: hole {odd[0]!r} is not repeated by {name!r} as the step is")
        for k, by in enumerate(pats[name], 1):
            steps.append({f: v for f, v in s.items() if f != "repeat"} | {
                "id": f"{s['id']}#{k}", "title": f"{s.get('title', s['id'])}{nth(k, len(pats[name]))}", "part": f"{s['part']}#{k}", "through": [f"{h}#{k}" for h in s["through"]],
                **({"with": [f"{w}#{k}" for w in s["with"]]} if "with" in s else {}),
                "axis": s["axis"] | {"point": _moved(s["axis"].get("point"), by, f"{where}.axis.point")}})
    used = {r["repeat"] for r in [*(data.get("holes") or []), *(data.get("steps") or [])] if isinstance(r, dict) and "repeat" in r}
    if pats.keys() - used:
        raise PackageError(f"patterns.{min(pats.keys() - used)}: nothing is repeated by it")
    return data | {"holes": holes, "steps": steps}


def _check_version(raw: Any) -> None:
    if raw is None:
        return
    if not isinstance(raw, dict) or not isinstance(raw.get("name"), str) or not isinstance(raw.get("note", ""), str):
        raise PackageError("version: needs a name, and may have a note")
    _known_keys(raw, {"name", "note"}, "version")


def _plan(raw: Any, steps: list[Step]) -> list[dict]:
    """The whole plan. Every action has to belong to exactly one of its steps, or it would drop out of the count."""
    if not isinstance(raw, list) or not raw:
        raise PackageError("plan: must list the steps of the whole assembly")
    out: list[dict] = []
    for i, p in enumerate(raw):
        where = f"plan[{i}]"
        if not isinstance(p, dict) or "id" not in p or not isinstance(p.get("name"), str) or not isinstance(p.get("desc", ""), str):
            raise PackageError(f"{where}: needs id and name, and may have a desc")
        _known_keys(p, {"id", "name", "desc"}, where)
        _check_id(p["id"], where)
        out.append({"id": str(p["id"]), "name": p["name"], "desc": p.get("desc", "")})
    if len({p["id"].lower() for p in out}) != len(out):
        raise PackageError("plan: duplicate step ids (upper and lower case count as the same)")
    last = 0
    for s in steps:
        mine = [p["id"] for p in out if belongs(s.id, p["id"])]
        if len(mine) != 1:
            raise PackageError(f"step {s.id}: belongs to " + (f"{len(mine)} steps of the plan ({', '.join(mine)})" if mine else "no step of the plan"))
        at = next(i for i, p in enumerate(out) if p["id"] == mine[0])
        if at < last:
            raise PackageError(f"step {s.id}: comes after {out[last]['id']} in steps, but before it in the plan")
        last = at
    return out


def _check_sequence(pkg: Package) -> None:
    """Steps that contradict each other would drop a part from the checks without a word."""
    everywhere: list[str] = []
    gone: set[str] = set()
    for i, s in enumerate(pkg.steps):
        where = _wrote(pkg.data["steps"], s.raw, i, "steps")
        new, done, subs = s.brings, pkg.installed_before(s.id), pkg._in_place[i]
        if s.action == "join":
            if s.raw.get("sub") not in subs:
                raise PackageError(f"{where}: sub {s.raw.get('sub')!r} is nothing that was put together before (there is: {', '.join(subs) or 'nothing'})")
            if s.raw["sub"] == s.where or s.where not in subs:
                raise PackageError(f"{where}: joins {s.raw['sub']!r} to {s.where!r}, which has no parts of its own")
        elif s.where not in subs and s.where in gone:
            raise PackageError(f"{where}: {s.where!r} was joined to another one before")
        again = [n for n in new if n in everywhere and (s.action != "state" or n not in done)]
        if again:
            raise PackageError(f"{where}: {again[0]!r} is already installed")
        if far := [n for n in s.raw.get("located_by", []) if n not in done]:
            raise PackageError(f"{where}: located_by {far[0]!r}, which is not there yet")
        if s.action == "connect" and s.raw["to"] not in done:
            raise PackageError(f"{where}: plugs into {s.raw['to']!r}, which is not there yet")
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
        everywhere += new
        gone |= {s.raw["sub"]} if s.action == "join" else set()
    if len(pkg._in_place[-1]) > 1:
        raise PackageError(f"steps: {' and '.join(sorted(pkg._in_place[-1]))} are never joined, so nobody would check that they fit together")
    unused = [n for n in pkg.parts if n not in everywhere]
    if unused:
        raise PackageError(f"parts.{unused[0]}: no step installs it, so nothing would be checked against it")


def _load_shape(part: Part, f: Path) -> str | None:
    """Read the part's STEP into `part.shape`; returns why it cannot be used, if it cannot."""
    try:
        if not f.is_file():
            return f"缺文件 {part.file}"
        with tempfile.TemporaryDirectory(prefix="pac-") as d:
            # from a copy: CAD may be writing the file again, and what is checked must be what was fingerprinted
            copy = Path(d) / "part.step"
            shutil.copyfile(f, copy)
            part.sha256_found = digest(copy)
            if not part.sha256:
                return "说明里没记文件指纹（sha256），不知道是哪一版"
            if part.sha256_found != part.sha256:
                return f"文件版本和说明不符（{part.file} 的 sha256 对不上）"
            part.shape = load_step(copy)
    except Exception as exc:  # noqa: BLE001 - any read or kernel failure makes only this part unusable
        return f"读不了 {part.file}：{reason(exc, f.parent, Path(tempfile.gettempdir()))}"
    return None


def _check_insert(s: dict, holes: dict[str, Hole], where: str) -> None:
    """The parts of an insert a wrong value would turn into a wrong answer instead of an error."""
    d = bd.Vector(*s["axis"]["dir"])
    if d.length < 1e-9:
        raise PackageError(f"{where}.axis.dir: must not be zero")
    d = d.normalized()
    if not s["through"]:
        raise PackageError(f"{where}.through: needs at least one hole")
    ap = s.get("approach_mm", APPROACH)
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


def _check_way(s: dict, parts: dict[str, Part], where: str) -> None:
    """From where a part is put in place, and the parts it is meant to be close to."""
    if "path" in s:
        way = s["path"]
        if not isinstance(way, dict) or not {"dir", "approach_mm"} <= way.keys():
            raise PackageError(f"{where}.path: needs dir and approach_mm")
        _known_keys(way, {"dir", "approach_mm"}, f"{where}.path")
        if math.hypot(*_vec3(way["dir"], f"{where}.path.dir")) < 1e-9:
            raise PackageError(f"{where}.path.dir: must not be zero")
        if not _is_number(way["approach_mm"]) or way["approach_mm"] <= 0:
            raise PackageError(f"{where}.path.approach_mm: must be a positive number")
    if "located_by" in s:
        by = s["located_by"]
        if not isinstance(by, list) or not by or any(not isinstance(n, str) for n in by) or len(set(by)) != len(by):
            raise PackageError(f"{where}.located_by: must list parts, each once")
        if unknown := [n for n in by if n not in parts]:
            raise PackageError(f"{where}.located_by: unknown part {unknown[0]!r}")


def load(root: Path | str) -> Package:
    """Read a package. A description that cannot be used as written raises PackageError."""
    root = Path(root)
    path = root / "assembly.json"
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
        json.dumps(data, ensure_ascii=False).encode("utf-8")        # half a character ("\\ud800") could not be reported
    except PackageError:
        raise
    except (OSError, ValueError, RecursionError) as exc:     # ValueError: bad JSON or not UTF-8; or nested without end
        raise PackageError(f"cannot read {path}: {exc}") from exc
    try:
        pkg = _parse(root, data)
        pkg.sha256 = hashlib.sha256(raw).hexdigest()
        return pkg
    except PackageError:
        raise
    except (AttributeError, KeyError, TypeError, IndexError, ValueError, OverflowError, OSError) as exc:
        # a list where an object belongs, null, a number or path no machine can hold ...
        raise PackageError(f"assembly.json has a value that cannot be used: {exc}") from exc


def _parse(root: Path, data: dict) -> Package:
    if data.get("schema") not in SCHEMAS:
        raise PackageError(f"assembly.json schema must be one of {', '.join(SCHEMAS)}")
    new = data["schema"] == SCHEMAS[1]
    if data.get("units") != "mm":
        raise PackageError('assembly.json units must be "mm"')
    _known_keys(data, {"schema", "name", "units", "frame", "source", "parts", "standard_parts", "tools", "holes",
                       "fit_rules", "steps", "notes"} | ({"plan", "version", "patterns", "rules", "gears", "stackups", "guessed", "joints", "poses", "fixed", "up", "volts", "wires", "not_drawn"} if new else set()), "assembly.json")
    _check_version(data.get("version"))
    if not isinstance(data.get("guessed", []), list) or not all(isinstance(g, str) for g in data.get("guessed", [])):
        raise PackageError("guessed: expected a list of what was guessed")
    for i, s in enumerate(data.get("steps") or []):
        if isinstance(s, dict) and "id" in s:
            _check_id(s["id"], f"steps[{i}]")
            if new and str(s["id"]).partition(".")[0] in ("gear", "stackup"):
                raise PackageError(f"steps[{i}]: {s['id']!r} is kept for what is found of gears and stackups")
            if "not_drawn" in data and str(s["id"]).partition(".")[0].lower() == "package":
                raise PackageError(f"steps[{i}]: {s['id']!r} is kept for what is found of the whole package")
    whole = _expand(data) if new else data

    parts: dict[str, Part] = {}
    for name, p in (data.get("parts") or {}).items():
        if not isinstance(p, dict) or "file" not in p:
            raise PackageError(f"parts.{name}: needs a file")
        _known_keys(p, {"file", "sha256", "kind", "label", "spec"} | ({"model", "mass_g", "density_gcm3", "soft"} if new else set()), f"parts.{name}")
        win = PureWindowsPath(p["file"])        # knows both kinds of slash
        if Path(p["file"]).is_absolute() or win.anchor or ".." in win.parts:    # it goes into the report as written
            raise PackageError(f"parts.{name}: file must be written relative to the package folder, without '..'")
        if not (root / p["file"]).resolve().is_relative_to(root.resolve()):
            raise PackageError(f"parts.{name}: file must be inside the package folder")
        if any((root / p["file"]).resolve() == (root / q.file).resolve() for q in parts.values()):
            raise PackageError(f"parts.{name}: another part has the same file")
        part = Part(name, p["file"], p.get("sha256"), p.get("kind", "printed"), str(p.get("label", name)), p.get("spec"), p.get("model", "exact"),
                    *(parse_dim(p[k], f"parts.{name}.{k}") if k in p else None for k in ("mass_g", "density_gcm3")), p.get("soft", False))
        if not isinstance(part.soft, bool):
            raise PackageError(f"parts.{name}: soft must be true or false")
        if part.model not in ("exact", "envelope", "schematic") or part.model != "exact" and part.kind == "printed":
            raise PackageError(f"parts.{name}: model must be exact, envelope or schematic, and a printed part is what its file says")
        part.problem = _load_shape(part, root / part.file)
        parts[name] = part

    holes: dict[str, Hole] = {}
    for i, h in enumerate(whole.get("holes") or []):
        where = _wrote(data["holes"], h, i, "holes")
        if not isinstance(h, dict) or not {"id", "part", "from", "to", "diameter", "fit"} <= h.keys():
            raise PackageError(f"{where}: needs id, part, from, to, diameter, fit")
        _known_keys(h, {"id", "part", "label", "from", "to", "diameter", "fit", "purpose"} | ({"modelled"} if new else set()), where)
        if h["part"] not in parts:
            raise PackageError(f"{where}: unknown part {h['part']!r}")
        if h["id"] in holes:
            raise PackageError(f"{where}: duplicate id {h['id']!r}")
        if not isinstance(h.get("modelled", True), bool):
            raise PackageError(f"{where}: modelled must be true or false")
        if not h.get("modelled", True) and parts[h["part"]].model == "exact":
            raise PackageError(f"{where}: {h['part']} is drawn as it is, so its holes are in the model; say model envelope or schematic")
        fits = FITS | (NEW_FITS if new else set())
        if h["fit"] not in fits:
            raise PackageError(f"{where}: fit must be one of {sorted(fits)}")
        holes[h["id"]] = Hole(h["id"], h["part"], str(h.get("label", h["id"])), _vec3(h["from"], where + ".from"),
                              _vec3(h["to"], where + ".to"), parse_dim(h["diameter"], where + ".diameter"),
                              h["fit"], h.get("purpose", ""), h.get("modelled", True))

    steps: list[Step] = []
    for i, s in enumerate(whole.get("steps") or []):
        where = _wrote(data["steps"], s, i, "steps")
        if not isinstance(s, dict) or "id" not in s or s.get("action") not in {"state", "place", "hold", "insert"} | ({"join", "connect"} | later.ACTIONS if new else set()):
            raise PackageError(f"{where}: needs id and action state|place|hold|insert")
        _known_keys(s, STEP_KEYS["all"] | STEP_KEYS.get(s["action"], set()) | ({"in"} | ({"with", "tool", "secured_by"} if s["action"] == "insert" else {"path", "located_by"} if s["action"] in ("place", "join") else set()) | later.STEP if new else set()), where)
        try:
            fixing.check(s.get("secured_by"), new)
        except fixing.FixingError as exc:
            raise PackageError(f"{where}：{exc}") from exc
        for k in ("in", "sub"):
            if k in s:
                _check_id(s[k], f"{where}.{k}")
                s[k] = str(s[k])
        for n in [*s.get("installed", []), *s.get("with", []), *([s["part"]] if s.get("part") else [])]:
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
            under = [*s.get("with", []), s["part"]]
            if len(set(under)) != len(under):
                raise PackageError(f"{where}.with: lists a part twice, or the screw itself")
        _check_way(s, parts, where)
        if s["action"] == "connect":
            _check_port(s, parts, where)
        if s["action"] == "hold":
            if not s.get("for_holes"):
                raise PackageError(f"{where}: hold needs for_holes")
            for hid in s["for_holes"]:
                if hid not in holes:
                    raise PackageError(f"{where}: unknown hole {hid!r}")
        steps.append(Step(str(s["id"]), str(s.get("title", s["id"])), s["action"], s.get("part"),
                          list(s.get("installed", [])), s))
    if len({s.id.lower() for s in steps}) != len(steps):       # files on many disks do not tell 9A from 9a
        raise PackageError("duplicate step ids (upper and lower case count as the same)")
    if len({s.picture.lower() for s in steps}) != len(steps):
        raise PackageError("step ids: with 24c repeated, 24c-1 would name the same picture as 24c#1")
    if not steps:
        raise PackageError("assembly.json has no steps")

    pkg = Package(root, str(data.get("name", "未命名")), data, parts, holes, steps,
                  _dim_tables(data.get("standard_parts") or {}, "standard_parts", new),
                  _dim_tables(data.get("tools") or {}, "tools", new),
                  _fit_rules(data.get("fit_rules") or {}, new), _rules(data.get("rules") or {}), list(data.get("notes") or []), _stackups(data.get("stackups", []), parts),
                  _gears(data.get("gears", []), parts, holes))
    for p in parts.values():
        if p.spec is not None and p.spec not in pkg.standard:
            raise PackageError(f"parts.{p.name}: unknown spec {p.spec!r}")
    for s in steps:
        for k in ("removal_tool", "tool"):
            if s.raw.get(k) is not None and s.raw[k] not in pkg.tools:
                raise PackageError(f"step {s.id}: unknown {k} {s.raw[k]!r}")
        if s.action == "connect" and (not isinstance(s.raw["plug"], str) or s.raw["plug"] not in pkg.standard):
            raise PackageError(f"step {s.id}: unknown plug {s.raw['plug']!r}, it belongs into standard_parts")
    try:
        pkg.joints = joints.read(data.get("joints", []), parts, pkg.standard)
        pkg.poses = joints.read_poses(data.get("poses", {}), pkg.joints)
        pkg.fixed = joints.read_fixed(data.get("fixed", []), parts, pkg.joints)
    except joints.JointError as exc:
        raise PackageError(str(exc)) from exc
    pkg.up, pkg.volts = _up(data["up"]) if "up" in data else None, _volts(data["volts"]) if "volts" in data else None
    pkg.wires = _wires(data.get("wires", []), parts, pkg.joints)
    try:
        pkg.not_drawn = not_drawn.read(data["not_drawn"], parts) if "not_drawn" in data else None
    except not_drawn.NotDrawnError as exc:
        raise PackageError(str(exc)) from exc
    _check_sequence(pkg)
    pkg.plan = _plan(data["plan"], steps) if "plan" in data else None
    pkg.later = later.of_package(pkg)
    return pkg
