"""The table of the assembly page (pac.table/1, docs/serve-check.md) written down as an ordinary package.

    t = Table(raw, parts)       parts: {file fingerprint: what `pac serve` found out about it (pac.part/1)}
    t.package("3")              -> Draft: assembly.json, the files in their places, and what is missing

Only arithmetic and words: no geometry is looked at here. What is checked is the package, by the same code as `pac check`.
A single step is checked with what comes before it only. So the result depends on nothing that is not in the draft, and the
fingerprint of the draft says whether an older result still holds.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from . import fixing, joints, not_drawn
from .context import ENGAGE_MIN
from .holes import POSITION_TOL, SEARCH_RADIUS
from .locating import Session
from .library import items
from .package import APPROACH, FIT_DEFAULTS, Hole, Package, Step, belongs, parse_dim
from .rough import MODEL_SLACK
from .shallow import SURFACE_TOL
from .sleeves import SITS
from .text import canonical, one_line

SCHEMA = "pac.table/1"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}/[A-Za-z0-9._#-]{1,64}")
RIGID = 1e-6            # how far a pose may be from a turn and a shift
PARALLEL = 1e-3         # rad: two axes, and the way in along one
WIDER = 0.5             # mm: a hole with this much more radius than the widest place of the pin, head and all, is not one it goes through, as in StepContext.undeclared
FROM = ("person", "guess", "data")
SAME_SIZE = 0.02        # mm: a hole and a pin drawn this alike say nothing about how tight they are meant to be
OTHERS = 12             # ways in that are tried when the one that was guessed is no good
SAME_WAY = math.cos(math.radians(2))
OURS = {"mates", "open", "page", "name"}                    # the page's own: may be there, are not looked at
TOP = {"schema", "name", "instances", "steps", "page"}
TURNS = {"joints", "poses", "fixed", "up", "volts", "wires", "not_drawn"}      # as in assembly.json: only for what moves (docs/motion-format.md) and for the whole, no step asks for them
WEIGHS = ("mass_g", "density_gcm3")                          # of an instance, as of a part there: only for what moves too
AS_IT_IS = {"tools", "standard_parts", "fit_rules", "rules", "gears", "stackups"}          # as in assembly.json
INSTANCE = {"id", "file", "pose", "label", "kind", "model", "size", "spec", "library", "holes", "from", "mass_g", "density_gcm3", "soft"} | OURS
SAME = {"title", "note", "in", "part", "installed", "secured_by", "located_by", "tool", "removal_tool", "with", "sub", "for_holes", "aligned_by",
        "plug", "to", "port", "tool"}                       # of a step, as in assembly.json
STEP = {"id", "action", "way", "shaft", "hold", "fits", "from"} | SAME | OURS
ACTIONS = {"state", "place", "insert", "hold", "join", "connect"}
FITS = {"tight", "slip", "loose", "self_tap", "thread", "heat_set"}


class TableError(ValueError):
    """The table cannot be used as it is; says where."""


class PartsMissing(ValueError):
    """Files that were not sent, are still being read or cannot be used."""

    def __init__(self, files: list[str]):
        super().__init__("有零件还没传、还没读完，或者读了不能用")
        self.files = files


@dataclass
class Draft:
    """One package: what goes into assembly.json but for the fingerprints of the files, and where every part goes."""
    data: dict              # a hole nobody has said the fit of has None there, and is only in the step that is asked about
    places: dict[str, tuple[str, list[float]]]              # instance -> its file and its pose
    missing: list[dict] = field(default_factory=list)       # of the step that is asked about
    holes: list[dict] = field(default_factory=list)         # same
    inputs: list[dict] = field(default_factory=list)
    after: list[str] = field(default_factory=list)
    actions: dict[str, list[str]] = field(default_factory=dict)         # a step -> its actions in the package
    key: str = ""


@dataclass
class _Done:
    """A step of the table as actions of the package."""
    id: str
    actions: list[dict]
    holes: list[dict] = field(default_factory=list)
    missing: list[dict] = field(default_factory=list)
    trial: list[dict] = field(default_factory=list)         # the actions, when only fits are missing: what does not rely on them can be looked at
    found: list[dict] = field(default_factory=list)
    inputs: list[dict] = field(default_factory=list)
    widths: dict[str, list[float]] = field(default_factory=dict)


def _obj(x, where: str) -> dict:
    if not isinstance(x, dict):
        raise TableError(f"{where} 要写成对象")
    return x


def _known(x: dict, allowed: set[str], where: str) -> None:
    if odd := sorted(set(x) - allowed):
        raise TableError(f"{where} 有不认识的字段 {one_line(odd[0])[:60]}")


def _numbers(x, n: int, where: str) -> list[float]:
    if not isinstance(x, list) or len(x) != n or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e6 for v in x):
        raise TableError(f"{where} 要写成 {n} 个数")
    return [float(v) for v in x]


def _text(x, where: str) -> str:
    if not isinstance(x, str):
        raise TableError(f"{where} 要写成文字")
    return x


def _names(x, where: str) -> list[str]:
    if not isinstance(x, list) or not all(isinstance(v, str) for v in x):
        raise TableError(f"{where} 要写成名字的列表")
    return x


def _dot(a, b) -> float:
    return sum(p * q for p, q in zip(a, b))


def _off(a, b, d) -> float:
    """How far `a` is from the line through `b` along the unit vector `d`."""
    v = [p - q for p, q in zip(a, b)]
    t = _dot(v, d)
    return math.dist(v, [t * c for c in d])


def turned(pose: list[float], v) -> list[float]:
    return [_dot(pose[4 * i:4 * i + 3], v) for i in range(3)]


def placed(pose: list[float], v) -> list[float]:
    return [_dot(pose[4 * i:4 * i + 3], v) + pose[4 * i + 3] for i in range(3)]


def _pose(x, where: str) -> list[float]:
    p = _numbers(x, 12, where)
    rows = [p[0:3], p[4:7], p[8:11]]
    for i in range(3):
        for k in range(3):
            if abs(_dot(rows[i], rows[k]) - (i == k)) > RIGID:
                raise TableError(f"{where} 不是刚体：不能缩放、不能歪")
    a, b, c = rows
    if a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]) < 0:
        raise TableError(f"{where} 是镜像，零件不能翻成反的")
    return p


def _from(x, allowed: set[str], where: str) -> dict[str, str]:
    out = _obj(x if x is not None else {}, f"{where}.from")
    for k, v in out.items():
        if k.partition(".")[0] not in allowed or v not in FROM:
            raise TableError(f"{where}.from 里 {one_line(k)[:60]} 写错了：字段要是这里有的，值是 {'、'.join(FROM)} 之一")
    return out


class Table:
    def __init__(self, raw, parts: dict[str, dict | None]):
        try:
            self._read(_obj(raw, "台面"), parts)
        except (TypeError, AttributeError, KeyError, IndexError) as exc:            # a number where a list belongs, and so on: what is not said below on its own
            raise TableError("台面有字段的类型写错了（该写文字、数、列表还是对象，照接口文档）") from exc

    def _read(self, raw: dict, parts: dict[str, dict | None]) -> None:
        _known(raw, TOP | AS_IT_IS | TURNS, "台面")
        if raw.get("schema") != SCHEMA:
            raise TableError(f"台面的 schema 要是 {SCHEMA}")
        if not isinstance(raw.get("name", ""), str):
            raise TableError("name 要写成文字")
        for k in ("standard_parts", "fit_rules"):
            _obj(raw.get(k, {}), k)
        self.raw, self.parts = raw, parts
        self.instances = self._instances(raw.get("instances"))
        self._own_rows()
        self.steps = self._steps(raw.get("steps"))
        used = {n for s in self.steps for n in self._brings(s)}
        self.used = [n for n in self.instances if n in used]
        if "not_drawn" in raw:
            try:
                not_drawn.read(raw["not_drawn"], self.used)
            except not_drawn.NotDrawnError as exc:
                raise TableError(str(exc)) from exc
        files = dict.fromkeys(self.instances[n]["file"] for n in self.used)
        if bad := [f for f in files if not (parts.get(f) or {}).get("usable")]:
            raise PartsMissing(bad)
        self.features = {f: parts[f]["features"] for f in files}
        self.there = self._lots()
        self.names: dict[str, str] = {}         # a hole -> the step whose pin was the first in it
        self.done = [self._do(s, there) for s, there in zip(self.steps, self.there)]

    @staticmethod
    def files(raw) -> list[str]:
        """The files a table names, for whoever has to look them up before there is a Table."""
        rows = raw.get("instances") if isinstance(raw, dict) else None
        return list(dict.fromkeys(r["file"] for r in rows if isinstance(r, dict) and isinstance(r.get("file"), str))) if isinstance(rows, list) else []

    # --- what is written ------------------------------------------------------------------------
    @staticmethod
    def _instances(rows) -> dict[str, dict]:
        if not isinstance(rows, list) or not rows:
            raise TableError("instances 要写成件的列表")
        out: dict[str, dict] = {}
        for i, r in enumerate(rows):
            r = _obj(r, f"instances[{i}]")
            if not isinstance(r.get("id"), str) or not ID.fullmatch(r["id"]):
                raise TableError(f"instances[{i}].id 只能用字母、数字、点、下划线、减号，最长 64")
            where = f"件 {r['id']}"
            if r["id"].lower() in {n.lower() for n in out}:
                raise TableError(f"{where} 写了两遍")
            _known(r, INSTANCE, where)
            if not isinstance(r.get("file"), str) or not re.fullmatch("[0-9a-f]{64}", r["file"]):
                raise TableError(f"{where} 的 file 要是文件的 sha256")
            for k in ("label", "kind", "model", "spec"):
                _text(r.get(k, ""), f"{where} 的 {k}")
            if not isinstance(r.get("holes") or [], list):
                raise TableError(f"{where} 的 holes 要写成列表")
            if r.get("kind", "printed") not in ("printed", "bought", "standard"):
                raise TableError(f"{where} 的 kind 要是 printed、bought、standard 之一")
            if not isinstance(r.get("soft", False), bool):
                raise TableError(f"{where} 的 soft 要是 true 或 false")
            if "size" in r and "spec" in r:
                raise TableError(f"{where} 的 size 和 spec 只能写一个")
            bought = Table._library(r, where) if "library" in r else {}
            if not bought and (it := next((i for i in items().values() if i.sha256 == r["file"] and i.model != "exact"), None)):
                raise TableError(f"{where} 的文件是库里的 {it.label}，画的是示意：写上 library: \"{it.id}\"，它没量过，写上编号才会照未查报")
            for h in r.get("holes") or []:
                _known(_obj(h, f"{where} 的 holes"), {"id", "from", "to", "diameter", "fit", "label"}, f"{where} 的 holes")
                if not isinstance(h.get("id"), str) or not REF.fullmatch(f"{r['id']}/{h['id']}"):
                    raise TableError(f"{where} 的 holes 要有 id")
                for k in ("from", "to"):
                    _numbers(h.get(k), 3, f"{where} 的 holes {h['id']}.{k}")
            _obj(r.get("size", {}), f"{where} 的 size")
            out[r["id"]] = {k: v for k, v in bought.items() if k == "label"} | r | {"pose": _pose(r.get("pose"), f"{where} 的 pose"), "from": _from(r.get("from"), INSTANCE - set(WEIGHS), where) | dict.fromkeys(bought, "data")} | {
                k: v for k, v in bought.items() if k != "label"}
        return out

    @staticmethod
    def _library(r: dict, where: str) -> dict:
        """What the library says of a part that is said to be one of it: that is not for the page to say otherwise."""
        item = items().get(r["library"]) if isinstance(r["library"], str) else None
        if item is None:
            raise TableError(f"{where} 的 library 写的 {one_line(r['library'])[:64]} 库里没有")
        if wrong := sorted({"size", "spec", "model", "kind"} & r.keys()):
            raise TableError(f"{where} 是库里的件，{'、'.join(wrong)} 由库说，不要写")
        if r["file"] != item.sha256:
            raise TableError(f"{where} 的文件和库里的 {item.label} 不是同一个：网页和检查程序的版本不一样，更新检查程序再试")
        return {k: v for k, v in item.part().items() if k in ("label", "kind", "model", "spec")}

    def _steps(self, rows) -> list[dict]:
        if not isinstance(rows, list) or not rows:
            raise TableError("steps 要写成步骤的列表")
        out, seen = [], set()
        for i, s in enumerate(rows):
            s = _obj(s, f"steps[{i}]")
            if not isinstance(s.get("id"), str) or not ID.fullmatch(s["id"]):
                raise TableError(f"steps[{i}].id 只能用字母、数字、点、下划线、减号，最长 64")
            where = f"第 {s['id']} 步"
            if s["id"].lower() in seen:
                raise TableError(f"{where}写了两遍")
            seen.add(s["id"].lower())
            _known(s, STEP, where)
            if _text(s.get("action", ""), f"{where}的 action") not in ACTIONS:
                raise TableError(f"{where}的 action 要是 {'、'.join(sorted(ACTIONS))} 之一")
            if s["action"] in ("place", "insert", "hold") and not isinstance(s.get("part"), str):
                raise TableError(f"{where}没写是哪一件（part）")
            for k in ("installed", "located_by", "with", "for_holes", "hold"):
                if k in s:
                    _names(s[k], f"{where}的 {k}")
            try:
                fixing.check(s.get("secured_by"), True)
            except fixing.FixingError as exc:
                raise TableError(f"{where}的 {exc}") from exc
            if "shaft" in s:
                _text(s["shaft"], f"{where}的 shaft")
            if not isinstance(s.get("aligned_by", ""), str):
                _names(s["aligned_by"], f"{where}的 aligned_by")
            for n in [*self._brings(s), *s.get("hold", [])]:
                if n not in self.instances:
                    raise TableError(f"{where}用到的件 {one_line(n)[:64]} 不在台面上")
            if s.get("hold") and not s["id"][-1].isdigit():
                raise TableError(f"{where}写了 hold，步骤号要以数字结尾")
            _text(s.get("in", "main"), f"{where}的 in")
            if "way" in s:
                way = _obj(s["way"], f"{where}的 way")
                _known(way, {"dir", "approach_mm"}, f"{where}的 way")
                if math.hypot(*_numbers(way.get("dir"), 3, f"{where}的 way.dir")) < 1e-9:
                    raise TableError(f"{where}的 way.dir 不能是 0")
                far = way.get("approach_mm", APPROACH)
                if not isinstance(far, (int, float)) or isinstance(far, bool) or not 0 < far < 1e5:
                    raise TableError(f"{where}的 way.approach_mm 要大于 0")
            for ref, fit in _obj(s.get("fits", {}), f"{where}的 fits").items():
                word = fit.get("fit") if isinstance(fit, dict) else fit
                if not isinstance(word, str) or word not in FITS:
                    raise TableError(f"{where}的 fits 里 {one_line(ref)[:130]} 要是 {'、'.join(sorted(FITS))} 之一")
                if isinstance(fit, dict):
                    _known(fit, {"fit", "diameter"}, f"{where}的 fits")
                if (fit == "thread" or isinstance(fit, dict) and fit["fit"] == "thread") and not (isinstance(fit, dict) and "diameter" in fit):
                    raise TableError(f"{where}的 fits 里 {one_line(ref)[:130]} 是螺纹，要写公称直径 diameter")
            out.append(s | {"from": _from(s.get("from"), STEP, where)})
        return out

    def called(self, n: str) -> str:
        """What a person calls the part: what is said here is shown on the page."""
        inst = self.instances.get(n) if isinstance(n, str) else None
        return one_line(inst.get("label") or n)[:64] if inst else one_line(n)[:64]

    @staticmethod
    def _brings(s: dict) -> list[str]:
        return s.get("installed", []) if s["action"] == "state" else [s["part"], *s.get("with", [])] if s["action"] in ("place", "insert") else []

    def _lots(self) -> list[dict[str, list[str]]]:
        """Before every step, and after the last: what every sub-assembly holds. Says what is not there yet in words of the page."""
        now: dict[str, list[str]] = {}
        out, first = [now], {}
        for s in self.steps:
            here, where = s.get("in", "main"), f"第 {s['id']} 步"
            now = dict(now)
            for n in self._brings(s):
                if n in first and not (s["action"] == "state" and n in now.get(here, [])):
                    raise TableError(f"{where}又装了一遍 {self.called(n)}，它在第 {first[n]} 步已经装上了")
                first.setdefault(n, s["id"])
            need = [*s.get("hold", []), *s.get("located_by", []), *(str(r).partition("/")[0] for r in s.get("fits", {}))] + ([s["part"]] if s["action"] == "hold" else [])
            for n in need:
                if n not in now.get(here, []):
                    raise TableError(f"{where}要用到 {self.called(n)}，但那时它还没装上：先给它一步，底座写成 state")
            if s["action"] == "join" and (s.get("sub") not in now or s["sub"] == here or here not in now):
                raise TableError(f"{where}要并进来的一摊 {one_line(s.get('sub'))[:64]} 还没有，或者并到的那边是空的")
            if s["action"] in ("place", "insert") and not now.get(here):
                raise TableError(f"{where}之前这一摊还是空的：先写一步 state，说明哪一件是底座")
            now[here] = list(dict.fromkeys(now.get(here, []) + (now.pop(s["sub"]) if s["action"] == "join" else self._brings(s))))
            out.append(now)
        return out

    # --- one step -------------------------------------------------------------------------------
    def _rounds(self, n: str, kind: str) -> list[dict]:
        """The holes or shafts of a part where it is on the table."""
        inst, out = self.instances[n], []
        for f in self.features[inst["file"]]["features"]:
            if f["kind"] == kind:
                out.append({"ref": f"{n}/{f['id']}", "id": f["id"], "certain": f["certain"], "d": f["drawn_diameter"], "line": f["line"], "dir": turned(inst["pose"], f["axis"]["dir"]),
                            "at": [placed(inst["pose"], e["at"]) for e in f["ends"]], "mouth": [placed(inst["pose"], e["mouth"]) for e in f["ends"]]})
        return out

    def _do(self, s: dict, there: dict[str, list[str]]) -> _Done:
        same = {k: v for k, v in s.items() if k in SAME}
        out = _Done(s["id"], [])
        said = s["from"]

        def used(name: str, value, ref: str | None = None) -> None:
            from_ = said.get(ref or name) or said.get(name) or "unsaid"
            out.inputs.append({"ref": f"steps.{s['id']}.{ref or name}", "value": value, "from": from_})
        for k in ("action", "installed", "part", "shaft", "hold", "secured_by", "located_by", "tool", "removal_tool", "with"):
            if k in s:
                used(k, s[k])
        if "way" in s:
            used("way", s["way"]["dir"], "way.dir")
            if "approach_mm" in s["way"]:
                used("way", s["way"]["approach_mm"], "way.approach_mm")
            else:
                out.inputs.append({"ref": f"steps.{s['id']}.way.approach_mm", "value": APPROACH, "from": "default"})
        way = s.get("way")
        if s["action"] in ("place", "join") and way:
            same["path"] = {"dir": [float(v) for v in way["dir"]], "approach_mm": float(way.get("approach_mm", APPROACH))}
        if s["action"] != "insert":
            for k in ("way", "shaft", "hold", "fits"):
                if k in s and not (k == "way" and s["action"] in ("place", "join")):
                    raise TableError(f"第 {s['id']} 步是 {s['action']}，不能写 {k}")
            out.actions = [{"id": s["id"], "action": s["action"]} | same]
            return out
        return self._insert(s, same, there.get(s.get("in", "main"), []), out, used)

    def _insert(self, s: dict, same: dict, there: list[str], out: _Done, used) -> _Done:
        where, me = f"第 {s['id']} 步", s["part"]

        def lacks(need: str, text: str, instance: str = me, feature: str | None = None) -> None:
            out.missing.append({"step": s["id"], "need": need, "instance": instance, "feature": feature, "text": text})
        shafts = {f["id"]: f for f in self._rounds(me, "shaft")}
        if "shaft" not in s:
            lacks("shaft", "没说用件上的哪根轴")
        elif s["shaft"] not in shafts:
            raise TableError(f"{where}的 shaft：{self.called(me)} 上没有轴 {one_line(s['shaft'])[:64]}")
        if "way" not in s:
            lacks("way", "没说从哪边进")
        if not out.missing:
            shaft = shafts[s["shaft"]]
            size = math.hypot(*s["way"]["dir"])
            d = [v / size for v in s["way"]["dir"]]
            if abs(abs(_dot(d, shaft["dir"])) - 1) > PARALLEL ** 2 / 2:
                raise TableError(f"{where}的 way.dir 和轴 {s['shaft']} 不平行")
            d = [math.copysign(1.0, _dot(d, shaft["dir"])) * v for v in shaft["dir"]]
            line = [f for f in shafts.values() if f["line"] == shaft["line"]]
            holes, vague = self._through(shaft, line, d, there, s)
            for h in holes:
                # a second pin in the same hole describes it anew: from its own side, with its own fit
                h["name"] = h["ref"] if self.names.setdefault(h["ref"], s["id"]) == s["id"] else f"{h['ref']}~{s['id']}"
                # how wide the pin is where it is in this hole or has been through it
                out.widths[h["name"]] = sorted({f["d"] for f in line if max(_dot(p, d) for p in f["at"]) > _dot(h["from"], d) + ENGAGE_MIN})
                fit = h["fit"]
                out.found.append({"instance": h["part"], "feature": h["id"], "certain": h["certain"], "drawn_diameter": h["d"], "fit": fit, "named": True} | self._gap(me, shaft, h))
                if fit is None:
                    lacks("fit", f"没说{h['label']}要多紧", h["part"], h["id"])
                elif not h["undrawn"]:
                    used("fits", fit, f"fits.{h['ref']}")
                    out.inputs[-1]["hole"] = h["name"]
            # what it goes through but nobody can be sure of: only a person can say that it is meant to
            out.found += [{"instance": h["part"], "feature": h["id"], "certain": h["certain"], "drawn_diameter": h["d"], "fit": None, "gap_mm": self._gap(me, shaft, h)["gap_mm"], "suggest": None, "named": False} for h in vague]
            for h in vague:
                if not holes or h["part"] in s.get("hold", []) and all(x["part"] != h["part"] for x in holes):
                    lacks("hole", f"{h['of']} 上那个 Ø{h['d']:.2f} 的孔认不准：是穿过它的，说要多紧；不是的，这一步改成放件", h["part"], h["id"])
            if not holes and not vague:
                raise TableError(f"{where}：{self.called(me)} 没有穿过任何孔。不穿孔的件用 place")
            if left := set(s.get("fits", {})) - {h["ref"] for h in holes}:
                raise TableError(f"{where}的 fits 里 {one_line(min(left))[:130]} 不是这根轴穿过的孔")
            if "hold" not in s:
                out.inputs.append({"ref": f"steps.{s['id']}.hold", "value": [], "from": "default"})
        if any(m["need"] != "fit" for m in out.missing):        # it is there, and nobody says it holds anything
            out.actions = self._only_there(s, same)
            return out
        hold = list(dict.fromkeys(s.get("hold", [])))
        ids = [f"{s['id']}{c}" for c in "abcdefghijklmnopqrstuvwxyz"[:len(hold) + 1]] if hold else [s["id"]]
        if len(ids) != (len(hold) + 1 if hold else 1):
            raise TableError(f"{where}的 hold 太多了")
        for n, id_ in zip(hold, ids):
            mine = [h["name"] for h in holes if h["part"] == n]
            if not mine:
                raise TableError(f"{where}扶着 {self.called(n)}，可是{self.called(me)} 不穿过它的孔")
            out.actions.append({"id": id_, "action": "hold", "part": n, "for_holes": mine} | ({"in": s["in"]} if "in" in s else {}))
        ref = s.get("aligned_by", [])
        aligned = ids[:-1] + (ref if isinstance(ref, list) else [ref])
        out.actions.append(same | {"id": ids[-1], "action": "insert", "axis": {"point": holes[0]["from"], "dir": d}, "approach_mm": float(s["way"].get("approach_mm", APPROACH)),
                                   "through": [h["name"] for h in holes]} | ({"aligned_by": aligned} if aligned else {}))
        out.holes = [{"id": h["name"], "part": h["part"], "label": h["label"], "from": h["from"], "to": h["to"], "diameter": h["size"], "fit": h["fit"]["fit"] if isinstance(h["fit"], dict) else h["fit"]}
                     | ({"modelled": False} if h["undrawn"] else {}) for h in holes]
        if out.missing:
            out.actions, out.trial = self._only_there(s, same), out.actions
        return out

    @staticmethod
    def _only_there(s: dict, same: dict) -> list[dict]:
        keep = {k: same[k] for k in ("in", "title", "note") if k in same}
        return [{"id": s["id"], "action": "place", "part": s["part"]} | keep] + [
            {"id": f"{s['id']}.with{i}", "action": "place", "part": n} | keep for i, n in enumerate(s.get("with", []), 1)]

    def _fit_rules(self) -> dict:
        return FIT_DEFAULTS | {k: v for k, v in _obj(self.raw.get("fit_rules", {}), "fit_rules").items() if isinstance(v, (int, float))}

    def _apart(self, me: str, shaft: dict, h: dict) -> tuple[float, float, float]:
        """How much wider the hole is than the pin: by their sizes, at least, at most."""
        said = self._said_size(me, "diameter")
        try:
            pin = parse_dim(said if said is not None else shaft["d"], "")
            hole = parse_dim(h["size"], "")
        except ValueError as exc:
            raise TableError(f"件 {me} 或孔 {h['ref']} 的直径写错了") from exc
        return hole.value - pin.value, round(hole.lo - pin.hi, 6), round(hole.hi - pin.lo, 6)

    def _gap(self, me: str, shaft: dict, h: dict) -> dict:
        """How much wider the hole is than the pin, by the sizes that are checked with, and the fit that is most likely meant.
        Where two fits are as likely nobody guesses."""
        gap, near, far = self._apart(me, shaft, h)
        rules = self._fit_rules()

        def meant(gap: float) -> str | None:
            if -rules["tight_max_interference"] - 1e-9 <= gap < -SAME_SIZE:
                return "tight"
            if rules["tight_max_clearance"] < gap <= rules["slip_max_clearance"] + 1e-9:
                return "slip"
            return "loose" if gap > rules["slip_max_clearance"] else None

        # as tight and as wide as they may be: where that is not one fit, one of the two would be said to be wrong
        fit = meant(near) if meant(near) == meant(far) else None
        least, most = sorted(f"{abs(g):.2f}" for g in (near, far))
        size = f"{least} mm" if least == most else f"{least}–{most} mm"
        why = {"tight": f"孔比轴小 {size}，像是压紧的", "slip": f"孔比轴大 {size}，像是能转、能滑的", "loose": f"孔比轴大 {size}，像是只让它穿过去的"}
        return {"gap_mm": round(gap, 4) + 0.0, "suggest": {"fit": fit, "text": why[fit]} if fit else None}

    def _own_rows(self) -> None:
        """A row of the library is for a part of the library, and the page has no say in it."""
        ours = {i["spec"] for i in self.instances.values() if "library" in i and "spec" in i}
        if twice := sorted(ours & (self.raw.get("standard_parts") or {}).keys()):
            raise TableError(f"standard_parts 里的 {twice[0]} 是库里的件，由库说，不要写")
        if borrowed := sorted(n for n, i in self.instances.items() if "library" not in i and i.get("spec") in ours):
            raise TableError(f"{borrowed[0]} 的 spec 是库里的件：是同一个件就写 library，不是就换个名字")
        if same := sorted(ours & {n for n, i in self.instances.items() if "library" not in i and "spec" not in i}):
            raise TableError(f"{same[0]} 和台面上库里的件重名：件换个 id")

    def _standard(self, names) -> dict:
        """standard_parts: what the page says, and those of these parts that are from the library."""
        ours = [i for i in (self.instances[n] for n in names) if "library" in i and "spec" in i]
        return dict(self.raw.get("standard_parts") or {}) | {i["spec"]: items()[i["library"]].size for i in ours}

    def _said_size(self, n: str, key: str):
        inst = self.instances[n]
        row = inst.get("size") if "spec" not in inst else self._standard([n]).get(inst["spec"])
        return row.get(key) if isinstance(row, dict) else None

    def _through(self, shaft: dict, line: list[dict], d: list[float], there: list[str], s: dict) -> tuple[list[dict], list[dict]]:
        """The holes this shaft has gone into by the time it is home, in the order it comes to them: those the checks would ask for,
        or the page could not say how tight they are. A hole much wider than the shaft and its head, and one nobody can be sure of,
        count only when the page names them: named by us, what is odd about it would be held against the parts. The second list has those
        nobody can be sure of."""
        fits, axis = s.get("fits", {}), shaft["at"][0]
        tip = max(_dot(p, d) for f in line for p in f["at"])            # of the round part, as in StepContext.not_reached
        point = max(_dot(p, d) for f in line for p in f["mouth"])
        wide = max(f["d"] for f in line) / 2 + WIDER
        out, vague = [], []
        for n in there:
            inst = self.instances[n]
            label = str(inst.get("label") or n)
            near = wide + (MODEL_SLACK if inst.get("model") == "schematic" else 0.0)
            rows = [h | {"undrawn": False, "size": h["d"], "fit": fits.get(h["ref"]), "label": None} for h in self._rounds(n, "hole")]
            for h in inst.get("holes") or []:
                a, b = placed(inst["pose"], h["from"]), placed(inst["pose"], h["to"])
                size = math.dist(a, b)
                value = h["diameter"].get("value") if isinstance(h.get("diameter"), dict) else h.get("diameter")
                if size < 1e-9 or not isinstance(value, (int, float)) or isinstance(value, bool):
                    raise TableError(f"件 {n} 的 holes {h['id']} 写错了")
                rows.append({"ref": f"{n}/{h['id']}", "id": h["id"], "certain": True, "d": value, "dir": [(q - p) / size for p, q in zip(a, b)], "at": [a, b],
                             "undrawn": True, "size": h["diameter"], "fit": h.get("fit"), "label": str(h["label"]) if h.get("label") else None})
            for h in rows:
                a, b = sorted(h["at"], key=lambda p: _dot(p, d))
                asked = h["ref"] in fits
                if (1 - abs(_dot(h["dir"], d)) > PARALLEL ** 2 / 2 or _off(a, axis, d) > SEARCH_RADIUS or _dot(a, d) > (point if asked else tip) - ENGAGE_MIN
                        or not asked and h["d"] / 2 > near):
                    continue
                if not asked and not h["certain"]:
                    vague.append(h | {"part": n, "of": label})
                    continue
                size = h["fit"]["diameter"] if isinstance(h["fit"], dict) and "diameter" in h["fit"] else h["size"]
                out.append(h | {"part": n, "of": label, "from": a, "to": b, "size": size})
        out = [h for h in out if h["ref"] in fits or h["undrawn"] or h["part"] in s.get("hold", []) or not self._kept_off(h, out, shaft, d, s)]
        # of those that begin at one height the wider ones lie around the first, which is the one the pin is in
        out.sort(key=lambda h: (round(_dot(h["from"], d), 4), h["ref"] not in fits, h["d"]))
        out = [h for i, h in enumerate(out) if not i or _dot(h["from"], d) > _dot(out[i - 1]["from"], d) + 1e-4]
        for i, h in enumerate(out):
            same = [k for k, x in enumerate(out) if x["part"] == h["part"]]
            h["label"] = h["label"] or (f"{h['of']} 的孔" if len(same) == 1 else f"{h['of']} 的第 {same.index(i) + 1} 个孔")
        return out, vague

    def _kept_off(self, h: dict, line: list[dict], shaft: dict, d: list[float], s: dict) -> bool:
        """Whether this hole lies round a sleeve or a nut that the pin is in, and nobody need say how tight it is there. Only whom to ask is settled here:
        the checks look at the sleeve itself (`sleeves`), and a hole that was left out and can be touched is unchecked with them. But for one that goes on in another hole of the part: where the two
        meet the checks may take it for that one, so it is asked for."""
        def fit_in(a: dict, n: str) -> set[str]:
            return {f["fit"] if isinstance(f, dict) else f for ref, f in a.get("fits", {}).items() if ref.split("/")[0] == n}

        def sits(n: str) -> bool:
            before = self.steps[:next(i for i, x in enumerate(self.steps) if x["id"] == s["id"])]
            return any(a["action"] == "insert" and a["part"] == n and fit_in(a, h["part"]) & set(SITS) or a["action"] == "state" and {n, h["part"]} <= set(self._brings(a)) for a in before)
        lo, hi = _dot(h["from"], d), _dot(h["to"], d)
        outer = self.instances[h["part"]]
        for q in self._rounds(h["part"], "hole"):
            a, b = sorted(_dot(p, d) for p in q["at"])
            if q["ref"] != h["ref"] and _off(q["at"][0], h["from"], d) <= SEARCH_RADIUS and max(a - hi, lo - b) < ENGAGE_MIN:
                return False
        if outer.get("soft") or outer.get("holes"):
            return False
        room = self._apart(s["part"], shaft, h)[1] - (2 * SURFACE_TOL if outer.get("kind", "printed") == "printed" else 0.0)
        for k in line:
            a, b = _dot(k["from"], d), _dot(k["to"], d)
            if self.instances[k["part"]].get("soft") or k["part"] == h["part"] or k["d"] >= h["d"] or min(b, hi) - max(a, lo) < ENGAGE_MIN or _off(k["from"], h["from"], d) > POSITION_TOL or not sits(k["part"]):
                continue
            if a <= lo + ENGAGE_MIN and b >= hi - ENGAGE_MIN or room > max(self._fit_rules()["slip_max_clearance"], 2 * POSITION_TOL):
                return True
        return False

    # --- a package ------------------------------------------------------------------------------
    def _select(self, step: str) -> list[int]:
        """The steps that decide what is found out about this one: those before it in its own sub-assembly and all that was
        joined to that, and with a hold that is a step of its own the pins that rely on it."""
        mine = [i for i, s in enumerate(self.steps) if belongs(s["id"], step) and s["action"] != "state"]
        if not mine:
            raise TableError(f"台面上没有第 {one_line(step)[:64]} 步，或者它只是说明哪些件已经在了")
        if self.raw.get("gears") or self.raw.get("stackups"):       # these are judged with everything in place
            return list(range(len(self.steps)))

        def leans(i: int) -> set[str]:
            ref = self.steps[i].get("aligned_by", [])
            return set(ref if isinstance(ref, list) else [ref])
        want, before = set(mine), None
        while want != before:
            before = set(want)
            holds = {self.steps[i]["id"] for i in want if self.steps[i]["action"] == "hold"} | {r for i in want for r in leans(i)}
            want |= {i for i in range(len(self.steps)) if leans(i) & holds}
        last = max(want)
        lots = {self.steps[last].get("in", "main")}
        keep = []
        for i in range(last, -1, -1):
            s = self.steps[i]
            if s.get("in", "main") in lots:
                keep.append(i)
                if s["action"] == "join":
                    lots.add(s["sub"])
        if not set(mine) <= set(keep):
            raise TableError(f"第 {one_line(step)[:64]} 步跨了还没并在一起的两摊，要分开查")
        return keep[::-1]

    def package(self, step: str | None = None) -> Draft:
        """Everything (None), or what decides one step."""
        rows = list(range(len(self.steps))) if step is None else self._select(step)
        mine = rows if step is None else [i for i in rows if belongs(self.steps[i]["id"], step)]
        done = [self.done[i] for i in rows]
        acts = {i: self.done[i].trial if step is not None and i in mine and self.done[i].trial else self.done[i].actions for i in rows}
        holds = [h for i, d in zip(rows, done) for h in d.holes if acts[i] is not self.done[i].actions or not d.missing]
        names = list(dict.fromkeys(n for i in rows for n in self._brings(self.steps[i])))
        shafts = {self.steps[i]["part"]: self.steps[i] for i in rows if self.steps[i]["action"] == "insert" and "shaft" in self.steps[i]}
        parts, specs = {}, self._standard(names)
        inputs = [x for d in done for x in d.inputs]
        for n in names:
            inst = self.instances[n]
            row = {"kind": inst.get("kind", "printed"), "label": str(inst.get("label") or n)} | {k: inst[k] for k in ("model", "soft") if k in inst}
            inputs.append({"ref": f"instances.{n}.pose", "value": inst["pose"], "from": inst["from"].get("pose", "unsaid")})
            inputs += [{"ref": f"instances.{n}.{k}", "value": inst[k], "from": inst["from"].get(k, "unsaid")} for k in ("kind", "model", "spec", "soft") if k in inst]
            if step is None:
                row |= {k: inst[k] for k in WEIGHS if k in inst}
            if "spec" in inst:
                row["spec"] = inst["spec"]
            elif n in shafts or "size" in inst:
                if n in specs:
                    raise TableError(f"standard_parts 里的 {n} 和件重名，件上写 spec")
                row["spec"], specs[n] = n, {"label": row["label"]} | self._size(n, shafts.get(n)) | inst.get("size", {})
                inputs += [{"ref": f"instances.{n}.size.{k}", "value": v, "from": "default" if k not in inst.get("size", {}) else
                            inst["from"].get(f"size.{k}") or inst["from"].get("size") or "unsaid"} for k, v in specs[n].items() if k not in ("label", "note")]
            parts[n] = row
        guessed = [x["ref"] for x in inputs if x["from"] == "guess"]
        data = {"schema": "pac.assembly/2", "name": one_line(self.raw.get("name") or "")[:200] or "没起名字", "units": "mm", "frame": "拼装页的台面坐标",
                "parts": parts, "standard_parts": specs, "holes": holds, "steps": [a for i in rows for a in acts[i]]}
        data |= {k: self.raw[k] for k in (AS_IT_IS | TURNS if step is None else AS_IT_IS) - {"standard_parts"} if k in self.raw}
        if guessed:
            data["guessed"] = guessed
        data["notes"] = ([f"这些是网页猜的，没有人确认：{'、'.join(guessed)}"] if guessed else []) + [
            f"第 {d.id} 步没填全（{'、'.join(dict.fromkeys(m['text'] for m in d.missing))}），" + ("靠它的几条没查" if acts[i] is d.trial else f"只当 {self.called(self.steps[i]['part'])} 放在那里") for i, d in zip(rows, done) if d.missing]
        out = Draft(data, {n: (self.instances[n]["file"], self.instances[n]["pose"]) for n in names}, [m for i in mine for m in self.done[i].missing],
                    [h for i in mine for h in self._secured(i, rows, acts, holds)], inputs, [self.steps[i]["id"] for i in rows if i not in mine and (self._brings(self.steps[i]) or self.steps[i]["action"] == "join")])
        out.actions = {self.steps[i]["id"]: [a["id"] for a in acts[i]] for i in rows}
        out.key = hashlib.sha256(canonical([step, data, out.places, inputs])).hexdigest()
        return out

    def task(self, step: str | None) -> dict:
        """What the process that looks at the geometry is told, see `onestep`."""
        d = self.package(step)
        return {"step": step, "key": d.key, "data": d.data, "places": d.places, "missing": d.missing, "holes": d.holes, "inputs": d.inputs, "after": d.after,
                "actions": d.actions, "guessed_ways": [s["id"] for s in self._guessed_ways(step)] if step is not None else [], "others": self.others(step) if step is not None else [],
                "widths": {h: w for r, x in zip(self.steps, self.done) if step is not None and belongs(r["id"], step) for h, w in x.widths.items()}}

    def motion(self, raw) -> dict:
        """What the process that looks at a motion is told: the parts that were put together, where they are, what turns, and the motion.
        How they were put together has no part in it, nor what a pose is called: change either and the answer still holds."""
        if not self.raw.get("joints"):
            raise TableError("还没设哪里会转（joints）")
        d = self.package()
        try:
            turns = joints.read(self.raw.get("joints", []), d.data["parts"], d.data["standard_parts"])
            poses = joints.read_poses(self.raw.get("poses", {}), turns)
            joints.read_fixed(self.raw.get("fixed", []), d.data["parts"], turns)
        except joints.JointError as exc:
            raise TableError(str(exc)) from exc

        def angles(x):
            if isinstance(x, str) and x not in poses:
                raise TableError(f"动作里要到「{one_line(x)[:60]}」，可是没有这个姿势")
            x = poses[x] if isinstance(x, str) else x
            return {k: float(v) if type(v) is int and abs(v) < 1e9 else v for k, v in x.items()} if isinstance(x, dict) else x
        raw = _obj(raw, "motion")
        rows = raw.get("rows")
        raw = raw | {k: angles(raw[k]) for k in ("start",) if k in raw} | (
            {"rows": [r | {"to": angles(r["to"])} if isinstance(r, dict) and "to" in r else r for r in rows]} if isinstance(rows, list) else {})
        data = {k: d.data[k] for k in ("schema", "name", "units", "frame", "parts", "standard_parts", "rules", "gears", "joints", "fixed", "up", "volts", "wires") if k in d.data} | {
            "holes": [], "steps": [{"id": "1", "action": "state", "installed": list(d.data["parts"])}]}
        if isinstance(data.get("gears"), list):
            data["gears"] = [{k: self._round_an_axis(w, d.data["holes"]) if k in ("a", "b") else w for k, w in g.items()} if isinstance(g, dict) else g for g in data["gears"]]
        return {"key": hashlib.sha256(canonical(["motion", data, d.places, raw])).hexdigest(), "data": data, "places": d.places, "motion": raw}

    def _round_an_axis(self, wheel, holes: list[dict]):
        """A wheel that is said to turn in a hole, with the axis of that hole instead: here nothing is said of holes, nor of how tight they are."""
        ref = wheel.get("axis_hole") if isinstance(wheel, dict) else None
        if not isinstance(ref, str) or "axis" in wheel:
            return wheel
        line = next(((h["from"], h["to"]) for h in holes if h["id"] == ref), None) or next(
            (h["at"] for h in (self._rounds(wheel["part"], "hole") if wheel.get("part") in self.used else []) if h["ref"] == ref), None)
        if line is None:
            raise TableError(f"齿轮的 axis_hole 写的 {one_line(ref)[:130]} 不是 {self.called(wheel.get('part'))} 上的孔")
        a, b = line
        return {k: v for k, v in wheel.items() if k != "axis_hole"} | {"axis": {"point": list(a), "dir": [q - p for p, q in zip(a, b)]}}

    def _guessed_ways(self, step: str) -> list[dict]:
        return [s for s in self.steps if belongs(s["id"], step) and "way" in s and (s["from"].get("way.dir") or s["from"].get("way")) == "guess"]

    def others(self, step: str) -> list[tuple[list[float], dict]]:
        """Other ways in for a step whose way is a guess: (direction, the package with it), the most likely first."""
        mine = self._guessed_ways(step)
        if len(mine) != 1:
            return []
        s, size = mine[0], math.hypot(*mine[0]["way"]["dir"])
        d = [v / size for v in s["way"]["dir"]]
        back = [-v + 0.0 for v in d]
        if s["action"] == "insert":             # a pin goes in along its axis, from one end or from the other
            rows = [r | {"way": r["way"] | {"dir": back}} if r["id"] == s["id"] else r for r in self.raw["steps"]]
            try:
                other = Table(self.raw | {"steps": rows}, self.parts)
                return [(back, other.package(step).data)] if not any(m["need"] != "fit" for m in other.package(step).missing) else []
            except TableError:
                return []
        moved = self.instances[s["part"]] if s["action"] == "place" else None
        rows = sorted((f for f in self.features[moved["file"]]["features"]), key=lambda f: -f.get("area", math.inf)) if moved else []
        ways = [back] + [[k * v for v in turned(moved["pose"], f["axis"]["dir"] if "axis" in f else f["normal"])] for f in rows for k in (1.0, -1.0)]
        ways += [[k * float(i == j) for j in range(3)] for i in range(3) for k in (1.0, -1.0)]
        seen, out, data = [d], [], self.package(step).data
        for way in ways:
            if len(out) < OTHERS and all(_dot(way, w) < SAME_WAY for w in seen):
                seen.append(way)
                out.append(([v + 0.0 for v in way], data | {"steps": [a | {"path": a["path"] | {"dir": way}} if a["id"] == s["id"] else a for a in data["steps"]]}))
        return out

    def _secured(self, i: int, rows: list[int], acts: dict[int, list[dict]], holes: list[dict]) -> list[dict]:
        """The holes of a step, each with whether its part is fixed when the step begins: as the checks see it."""
        s, found = self.steps[i], self.done[i].found
        if not found:
            return []
        steps = [Step(a["id"], "", a["action"], a.get("part"), a.get("installed", []), a) for k in rows for a in acts[k]]
        zero = (0.0, 0.0, 0.0)
        pkg = Package(None, "", {}, {}, {h["id"]: Hole(h["id"], h["part"], "", zero, zero, None, "") for h in holes}, steps, {}, {}, {}, {}, [], [], [])
        free = Session(pkg).not_fixed(acts[i][0]["id"])
        return [h | {"secured": h["instance"] not in free, "held": h["instance"] in s.get("hold", [])} for h in found]

    def _size(self, n: str, step: dict | None) -> dict:
        """What is drawn, for a pin nobody gave sizes of. The length only when it can be read off the box of the part."""
        if step is None:
            return {}
        f = self.features[self.instances[n]["file"]]
        shaft = next(x for x in f["features"] if x["id"] == step["shaft"])
        along = [i for i in range(3) if abs(shaft["axis"]["dir"][i]) > 1 - 1e-12]
        length = {"length": {"value": round(f["box"]["max"][along[0]] - f["box"]["min"][along[0]], 6), "source": "model"}} if along else {}
        return {"diameter": {"value": round(shaft["drawn_diameter"], 6), "source": "model"}} | length

