"""What turns: the joints of a package, and where every part is when they stand at given angles.

Angles are of the joint itself (an elbow: the forearm against the upper arm), in degrees, right-handed around `dir`; `drawn` is
the angle at which the STEP files show it. Every axis is written where it is as drawn, so a part that hangs on the joints
a, b, c (a next to the base) is moved by  turn(a) · turn(b) · turn(c),  with  turn(j) = around its axis by angle - drawn.
docs/motion-format.md says the same for whoever draws it.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Iterable

import numpy as np

MOST = 32               # joints in one package
KEYS = {"id", "label", "axis", "base", "moves", "drawn", "limits", "servo", "follows", "from"}
SAID_BY = {"person", "guess"}


class JointError(ValueError):
    """The joints cannot be used as written. The words are for whoever set them, not only for whoever wrote the file."""


@dataclass
class Joint:
    id: str
    label: str
    point: tuple[float, float, float]
    dir: tuple[float, float, float]             # of length 1
    base: str                                   # a part it is fixed to; which one of its link does not matter
    moves: list[str]                            # what turns with it, up to the next joint
    drawn: float = 0.0
    limits: tuple[float, float] | None = None
    servo: str | None = None                    # a row of standard_parts
    follows: tuple[str, float] | None = None    # (joint, ratio)
    guessed: list[str] = field(default_factory=list)        # what of it nobody has confirmed: axis, moves, limits


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e300         # not isfinite: that fails on a whole number no float can hold


def _three(raw: Any, what: str) -> tuple[float, float, float]:
    if not isinstance(raw, list) or len(raw) != 3 or not all(map(_number, raw)):
        raise JointError(f"{what} 要写成三个数 [x, y, z]")
    return tuple(map(float, raw))


def _only(raw: dict, known: set[str], what: str) -> None:
    if extra := sorted(set(raw) - known):
        raise JointError(f"{what} 里有不认识的字段 {extra[0]!r}（认识的有：{'、'.join(sorted(known))}）")


def read(raw: Any, parts: Iterable[str], standard: Iterable[str]) -> list[Joint]:
    """The joints of a description, the one nearer to the base first."""
    parts, standard = set(parts), set(standard)
    if not isinstance(raw, list) or not all(isinstance(j, dict) for j in raw):
        raise JointError("joints 要写成一列关节，每个关节是 {id, axis, base, moves}")
    if len(raw) > MOST:
        raise JointError(f"关节最多 {MOST} 个，这里写了 {len(raw)} 个")
    out: list[Joint] = []
    owner: dict[str, str] = {}              # {part: the joint it turns with}
    for i, j in enumerate(raw):
        what = f"第 {i + 1} 个关节"
        if not isinstance(j.get("id"), str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", j["id"]):
            raise JointError(f"{what}要有编号 id，只能用字母、数字、_ 和 -，最长 64 个")
        what = f"关节 {j['id']}"
        if any(j["id"].lower() == o.id.lower() for o in out):
            raise JointError(f"有两个关节都叫 {j['id']}（只差大小写也算同一个）")
        _only(j, KEYS, what)
        if lost := [k for k in ("axis", "base", "moves") if k not in j]:
            raise JointError(f"{what} 没写 {lost[0]}：" + {"axis": "绕哪根轴转", "base": "装在哪个件上", "moves": "哪些件跟着转"}[lost[0]])
        if not isinstance(j.get("label", ""), str):
            raise JointError(f"{what} 的 label 要写成文字")
        if not isinstance(j["axis"], dict):
            raise JointError(f"{what} 的转轴要写成 {{point, dir}}：经过哪一点、朝哪个方向")
        _only(j["axis"], {"point", "dir"}, f"{what} 的转轴")
        way = _three(j["axis"].get("dir"), f"{what} 转轴的方向 dir")
        size = math.hypot(*way)
        if size < 1e-9:
            raise JointError(f"{what} 转轴的方向 dir 是零，看不出朝哪边")
        if not isinstance(j["base"], str) or j["base"] not in parts:
            raise JointError(f"{what} 装在 {j['base']!r} 上，可是没有这个件")
        moves = j["moves"]
        if not isinstance(moves, list) or not moves:
            raise JointError(f"{what} 没有一个件跟着转，moves 至少写一个件")
        for n in moves:
            if not isinstance(n, str) or n not in parts:
                raise JointError(f"{what} 的 moves 里有 {n!r}，可是没有这个件")
            if n in owner:
                raise JointError(f"{n} 写进了两个关节（{owner[n]} 和 {j['id']}）：只写进离它最近的那个，外面的关节会带着它走" if owner[n] != j["id"]
                                 else f"{what} 的 moves 里 {n} 写了两遍")
            owner[n] = j["id"]
        if j["base"] in moves:
            raise JointError(f"{what} 装在 {j['base']} 上，{j['base']} 又写成跟着它转：两边是同一个件")
        drawn = j.get("drawn", 0.0)
        if not _number(drawn):
            raise JointError(f"{what} 的 drawn 要是一个数：画的这个姿势算几度")
        limits = j.get("limits")
        if limits is not None:
            if not isinstance(limits, list) or len(limits) != 2 or not all(map(_number, limits)) or not limits[0] < limits[1]:
                raise JointError(f"{what} 的限位要写成 [最小, 最大]，单位是度，前一个要比后一个小")
            limits = (float(limits[0]), float(limits[1]))
        servo = j.get("servo")
        if servo is not None and (not isinstance(servo, str) or servo not in standard):
            raise JointError(f"{what} 的舵机 {servo!r} 不在 standard_parts 里")
        follows = j.get("follows")
        if follows is not None:
            if not isinstance(follows, dict) or not {"joint", "ratio"} <= follows.keys():
                raise JointError(f"{what} 的 follows 要写跟着哪个关节 joint、转多少倍 ratio")
            _only(follows, {"joint", "ratio"}, f"{what} 的 follows")
            if not _number(follows["ratio"]) or follows["ratio"] == 0:
                raise JointError(f"{what} 的 ratio 要是一个不为零的数：跟着的那个关节转 1 度，它转几度")
            if servo is not None:
                raise JointError(f"{what} 跟着 {follows['joint']!r} 转，就不能再有自己的舵机")
            follows = (follows["joint"], float(follows["ratio"]))
        said = j.get("from", {})
        if not isinstance(said, dict) or set(said) - {"axis", "moves", "limits"} or not all(isinstance(v, str) and v in SAID_BY for v in said.values()):
            raise JointError(f"{what} 的 from 只能写 axis、moves、limits 各是谁定的：person 人确认过，guess 猜的")
        out.append(Joint(j["id"], j.get("label") or j["id"], _three(j["axis"].get("point"), f"{what} 转轴经过的点 point"), tuple(v / size for v in way),
                         j["base"], list(moves), float(drawn), limits, servo, follows, [k for k, v in said.items() if v == "guess"]))
    named = {j.id: j for j in out}
    for j in out:
        if j.follows is None:
            continue
        lead = named.get(j.follows[0]) if isinstance(j.follows[0], str) else None
        if lead is None:
            raise JointError(f"关节 {j.id} 跟着 {j.follows[0]!r} 转，可是没有这个关节")
        if lead.follows is not None or lead is j:
            raise JointError(f"关节 {j.id} 跟着 {lead.id} 转，{lead.id} " + ("就是它自己" if lead is j else f"自己又跟着 {lead.follows[0]} 转：直接写成跟着 {lead.follows[0]}"))
    done: list[Joint] = []
    while len(done) < len(out):
        ready = [j for j in out if j not in done and (owner.get(j.base) is None or named[owner[j.base]] in done)]
        if not ready:
            left = [j for j in out if j not in done]
            ring, j = [], left[0]
            while j not in ring:
                ring.append(j)
                j = named[owner[j.base]]
            ring = ring[ring.index(j):]
            raise JointError(f"关节成了一个圈：{' 装在 '.join(x.id for x in (*ring, ring[0]))} 上，没有一头是固定的")
        done += ready
    return done


def read_poses(raw: Any, joints: list[Joint]) -> dict[str, dict[str, float]]:
    """{name: {joint: degrees}}. A joint that is not named stays as drawn."""
    if not isinstance(raw, dict):
        raise JointError("poses 要写成 {姿势名: {关节: 度数}}")
    for name, pose in raw.items():
        if not name.strip():
            raise JointError("有一个姿势没有名字")
        if not isinstance(pose, dict):
            raise JointError(f"姿势 {name!r} 要写成 {{关节: 度数}}")
        check_angles(pose, joints, f"姿势 {name!r}")
    return {name: {j: float(v) for j, v in pose.items()} for name, pose in raw.items()}


def read_fixed(raw: Any, parts: Iterable[str], joints: list[Joint]) -> list[str]:
    """Parts that somebody says stand still."""
    if not isinstance(raw, list) or not all(isinstance(n, str) for n in raw):
        raise JointError("fixed 要写成一列不动的件")
    for n in raw:
        if n not in set(parts):
            raise JointError(f"fixed 里有 {n!r}，可是没有这个件")
        if on := [j.id for j in joints if n in j.moves]:
            raise JointError(f"{n} 写成了不动，又写成跟着关节 {on[0]} 转")
    return list(raw)


def check_angles(pose: dict, joints: list[Joint], what: str) -> None:
    named = {j.id: j for j in joints}
    for j, v in pose.items():
        if j not in named:
            raise JointError(f"{what} 里有 {j!r}，可是没有这个关节（有：{'、'.join(named) or '一个都没有'}）")
        if named[j].follows:
            raise JointError(f"{what} 里写了 {j}，它是跟着 {named[j].follows[0]} 转的，不能单独定")
        if not _number(v):
            raise JointError(f"{what} 里 {j} 要是一个数，单位是度")


def turn(point, way, degrees: float) -> np.ndarray:
    """4 x 4: around the line through `point` along `way` (of length 1)."""
    a = math.radians(degrees)
    c, s, k = math.cos(a), math.sin(a), np.asarray(way, float)
    r = c * np.eye(3) + s * np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]]) + (1 - c) * np.outer(k, k)
    out = np.eye(4)
    out[:3, :3] = r
    out[:3, 3] = np.asarray(point, float) - r @ np.asarray(point, float)
    return out


class Linkage:
    """The joints as a tree. A link is named after the joint that turns it; what no joint turns is the link None."""

    def __init__(self, joints: list[Joint], parts: Iterable[str]):
        self.joints = {j.id: j for j in joints}
        self.link_of: dict[str, str | None] = {n: None for n in parts} | {n: j.id for j in joints for n in j.moves}
        self.parent = {j.id: self.link_of[j.base] for j in joints}

    @cached_property
    def links(self) -> dict[str | None, list[str]]:
        """{link: its parts}, the base first."""
        out: dict[str | None, list[str]] = {None: [], **{j: [] for j in self.joints}}
        for n, link in self.link_of.items():
            out[link].append(n)
        return out

    def chain(self, link: str | None) -> list[str]:
        """The joints between the base and a link, the one at the base first."""
        out: list[str] = []
        while link is not None:
            out.insert(0, link)
            link = self.parent[link]
        return out

    def carried(self, joint: str) -> list[str]:
        """Every part that goes along when a joint turns, those of the joints further out too."""
        return [n for n, link in self.link_of.items() if joint in self.chain(link)]

    def angles(self, pose: dict[str, float]) -> dict[str, float]:
        """The angle of every joint: as drawn where the pose does not say; what follows goes along."""
        check_angles(pose, list(self.joints.values()), "姿势")
        out = {j.id: float(pose.get(j.id, j.drawn)) for j in self.joints.values() if not j.follows}
        for j in self.joints.values():
            if j.follows:
                lead, ratio = j.follows
                out[j.id] = j.drawn + ratio * (out[lead] - self.joints[lead].drawn)
        return {j: out[j] for j in self.joints}

    def place(self, angles: dict[str, float]) -> dict[str | None, np.ndarray]:
        """{link: the 4 x 4 matrix that takes its parts from where they are drawn}; `angles` are those of every joint."""
        out: dict[str | None, np.ndarray] = {None: np.eye(4)}
        for j in self.joints.values():
            out[j.id] = out[self.parent[j.id]] @ turn(j.point, j.dir, angles[j.id] - j.drawn)
        return out

    def beyond(self, angles: dict[str, float]) -> list[tuple[Joint, float]]:
        """The joints that would have to go further than they may, and to where."""
        return [(j, angles[j.id]) for j in self.joints.values() if j.limits and not j.limits[0] - 1e-9 <= angles[j.id] <= j.limits[1] + 1e-9]
