"""Export the whole right arm of xiaobu-robot (walle) as an assembly package, in one of two versions.

Read-only use of walle: the commit is unpacked into a temporary folder and imported from there.

    python tools/export_walle_arm.py <walle folder> <commit> <out folder>

Two commits make the exam: 3ab82fc (before the arm was made easier to assemble) and cf47a27 (after). Both get their
description from this one file, so that the only differences are what differs in the model or in the build guide of
that commit (models/stage1/README.md, 6.5): positions, washers, how the right inner link is fixed (step 13), the order
of steps 18 and 21-26, and what was known at the time about the height of the small horn and the head of its screw.

Frame: the arm frame of walle cad/stage1/arm.py (origin where the shoulder axis meets the mounting plane, X outwards,
Y forwards, Z up), upper arm hanging down, elbow straight, wrist centred, gripper open 30 mm.
Every solid is one STEP file. Where a hole is comes from the cylinders in the model or, where walle draws none,
from the fastener; what it is for (fit) is written here by hand.
"""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

POSE = (0.0, 0.0, 0.0, 30.0)
OLD, NEW = "3ab82fc", "cf47a27"
SLANT = (0.384615, 0.923077)                  # the outer link frames go on along the links, 22.6 degrees to the side: picture of step 15 in the build guide
SKIP = ("table", "clamps_back")                 # not parts of the arm

# ---------------------------------------------------------------- names

RENAME = {"pins_b_top": ["pin_b_top_r", "pin_b_top_l"], "pins_b_bot": ["pin_b_bot_r", "pin_b_bot_l"],
          "pins_jaw_r": ["pin_jaw_r_a", "pin_jaw_r_top", "pin_jaw_r_bot"], "pins_jaw_l": ["pin_jaw_l_a", "pin_jaw_l_top", "pin_jaw_l_bot"],
          "la_screws": ["la_screw_1", "la_screw_2"], "la_screw": ["la_screw_1"]}
LABEL = {
    "bracket": "桌面支架", "shoulder_module": "肩模块", "shoulder_cap": "肩盖", "upper_arm": "大臂", "pod": "肘舵机舱", "elbow_cap": "肘盖",
    "forearm": "小臂", "palm": "手掌", "palm_plate": "手掌底板", "wrist_cap": "手腕盖", "link_a_r": "右内连杆", "link_a_l": "左内连杆",
    "link_b_r": "右外连杆框", "link_b_l": "左外连杆框", "jaw_r": "右夹板", "jaw_l": "左夹板", "pad_r": "右硅胶垫", "pad_l": "左硅胶垫",
    "servo_sh": "肩舵机", "servo_el": "肘舵机", "servo_wr": "手腕舵机", "servo_gr": "夹爪舵机", "horn_sh": "肩主舵盘", "horn_el": "肘主舵盘",
    "horn_wr": "手腕单臂舵盘", "horn_gr": "夹爪单臂舵盘", "adapter": "舵机转接板", "sh_pa2": "肩舵机小自攻", "el_pa2": "肘舵机小自攻",
    "mod_screws": "肩模块 M3×8", "br_inserts": "支架铜螺母", "adapter_screws": "转接板 M2.5×6", "horn_sh_screw": "肩舵盘中心螺丝",
    "sh_m3x30": "肩 M3×30", "sh_washers": "肩螺丝下的 2 片 M4 垫片", "pod_screws": "舵机舱 M3×8", "pod_inserts": "舵机舱铜螺母",
    "horn_el_screw": "肘舵盘中心螺丝", "el_m3x20": "肘 M3×20", "wr_screws": "手腕舵机 M2×8 自攻", "horn_wr_screw": "手腕舵盘中心螺丝",
    "horn_gr_screw": "夹爪舵盘中心螺丝", "gr_screws": "夹爪舵机 M2×8 自攻", "la_screw_1": "右内连杆螺丝", "la_screw_2": "右内连杆第二颗螺丝",
    "pin_al": "左 A 销 Φ2×12", "pin_b_top_r": "右 B 上销 Φ2×12", "pin_b_top_l": "左 B 上销 Φ2×12", "pin_b_bot_r": "右 B 下销 Φ2×12",
    "pin_b_bot_l": "左 B 下销 Φ2×12", "pin_jaw_r_a": "右夹板 A 销 Φ2×12", "pin_jaw_r_top": "右夹板 B 上销 Φ2×12",
    "pin_jaw_r_bot": "右夹板 B 下销 Φ2×12", "pin_jaw_l_a": "左夹板 A 销 Φ2×12", "pin_jaw_l_top": "左夹板 B 上销 Φ2×12",
    "pin_jaw_l_bot": "左夹板 B 下销 Φ2×12", "wr_m2x6": "手腕舵盘臂螺丝", "plate_screws": "底板 M2×8 自攻",
    "la_washer_1": "右内连杆螺丝的打印垫圈", "la_washer_2": "右内连杆第二颗螺丝的打印垫圈", "wr_washer": "手腕舵盘臂螺丝的打印垫圈"}
DOWN = {"al", "b_top_r", "b_top_l", "jaw_r_a", "jaw_r_top", "jaw_l_a", "jaw_l_top"}        # pins pressed from the back of the hand; the others from below
WASHERS = {"la_screw_1": "la_washer_1", "la_screw_2": "la_washer_2", "wr_m2x6": "wr_washer"}       # printed, one under each of these heads
PRINTED = {*WASHERS.values(), "bracket", "shoulder_module", "shoulder_cap", "upper_arm", "pod", "elbow_cap", "forearm", "palm", "palm_plate", "wrist_cap",
           "link_a_r", "link_a_l", "link_b_r", "link_b_l", "jaw_r", "jaw_l"}
# what walle draws only roughly: an outline that is larger than the real part, or a sketch of it
MODEL = {"servo_sh": "envelope", "servo_el": "envelope", "servo_wr": "envelope", "servo_gr": "envelope", "horn_gr": "envelope",
         "horn_wr": "schematic", "horn_sh": "schematic", "horn_el": "schematic", "adapter": "schematic"}


def dim(value, source, lo=None, hi=None, note=None):
    out = {"value": value, "source": source}
    if lo is not None:
        out["range"] = [lo, hi]
    return out | ({"note": note} if note else {})


def tap(label, d, length, head, note):
    """A small self-tapping screw. walle draws its head as 1.9 x the diameter, so that is not a size to judge by."""
    return {"label": label, "diameter": dim(d, "drawing"), "length": dim(length, "model", note="连头"),
            "head_diameter": dim(head, "estimated", note=note), "head_height": dim(round(0.7 * d, 2), "estimated", note=note)}


def cap(label, d, length, head, head_lo, height, height_lo):
    return {"label": label, "diameter": dim(d, "drawing", d - 0.14, d), "length": dim(length + height, "drawing", length + height - 0.5, length + height, "连头"),
            "head_diameter": dim(head, "drawing", head_lo, head, "ISO 4762"), "head_height": dim(height, "drawing", height_lo, height)}


ROUGH_HEAD = "头是按直径 × 1.9 画的示意，没量"


def standard(new: bool) -> dict:
    out = {
        "pin_d2x12": {"label": "Φ2×12 钢销", "diameter": dim(2.0, "drawing", 2.002, 2.008, "按 GB/T 119.1 m6 公差带"), "length": dim(12.0, "drawing", 11.8, 12.0),
                      "tip_chamfer": dim(0.24, "estimated", note="模型里的倒角是示意")},
        "tap_2x6": tap("舵机自带小自攻 2×6", 2.0, 7.4, 3.8, ROUGH_HEAD), "tap_2x8": tap("M2×8 圆头自攻", 2.0, 9.4, 3.8, ROUGH_HEAD),
        "m3x6_pan": {"label": "舵盘中心螺丝 M3×6", "diameter": dim(3.0, "drawing", 2.86, 3.0), "length": dim(8.1, "model", note="连头"),
                     "head_diameter": dim(5.5, "estimated", note="没量"), "head_height": dim(2.1, "estimated", note="没量")},
        "m2x4_pan": {"label": "小舵盘中心螺丝 M2×4", "diameter": dim(2.0, "drawing", 1.86, 2.0), "length": dim(5.4, "model", note="连头"),
                     "head_diameter": dim(3.3, "measured", 3.2, 3.4, "12-13 量过约 3.3") if new else dim(3.8, "estimated", note=ROUGH_HEAD),
                     "head_height": dim(1.4, "estimated", note="没量")},
        "m3x8_cap": cap("M3×8 内六角圆柱头", 3.0, 8, 5.5, 5.32, 3.0, 2.86), "m3x20_cap": cap("M3×20 内六角圆柱头", 3.0, 20, 5.5, 5.32, 3.0, 2.86),
        "m3x30_cap": cap("M3×30 内六角圆柱头", 3.0, 30, 5.5, 5.32, 3.0, 2.86), "m2p5x6_cap": cap("M2.5×6 内六角圆柱头", 2.5, 6, 4.5, 4.32, 2.5, 2.36),
        "insert_m3x5": {"label": "热熔铜螺母 M3×5×4.2", "diameter": dim(4.2, "drawing"), "length": dim(5.0, "drawing")},
        "usb_c_plug": {"label": "USB-C 线的插头", "width": dim(12.35, "drawing", note="USB Type-C 规范的外模上限，没核对原文"),
                       "height": dim(6.5, "drawing", note="同上"),
                       "body_length": dim(22.0, "estimated", 16.65, 36.65, "金属头 6.65 要整段伸进口里，再加外壳；外壳按 10–30 估，没量过手上的线"),
                       "bend_room": dim(10.0, "estimated", 8.0, 15.0, "线弯，没量")},
    }
    if new:
        out["horn_tap"] = {"label": "舵盘袋原装小自攻", "diameter": dim(1.8, "model"), "length": dim(8.76, "model", note="连头"),
                           "head_diameter": dim(3.42, "model", note="没量"), "head_height": dim(1.26, "estimated", note="没量")}
        out["m4_washer_pair"] = {"label": "2 片 M4×9×0.8 垫片", "outer_diameter": dim(9.0, "drawing"), "inner_diameter": dim(4.3, "drawing"), "thickness": dim(1.6, "drawing")}
    else:
        out["m2x6_cap"] = cap("M2×6 内六角圆柱头", 2.0, 6, 3.8, 3.62, 2.0, 1.86)
    return out


TOOLS = {
    "hex_1p5": {"label": "1.5 内六角扳手", "diameter": dim(1.73, "drawing", 1.7, 1.73, "对角约 1.73"), "reach": dim(40.0, "estimated", 30.0, 50.0, "短边长度，按常见 L 形扳手估")},
    "hex_2": {"label": "2 内六角批头", "diameter": dim(2.31, "drawing", 2.27, 2.31, "对角"), "reach": dim(60.0, "estimated", 50.0, 100.0), "straight": True},
    "hex_2p5": {"label": "2.5 内六角批头", "diameter": dim(2.89, "drawing", 2.85, 2.89, "对角"), "reach": dim(60.0, "estimated", 50.0, 100.0), "straight": True},
    "ph0": {"label": "十字小螺丝刀 PH0", "diameter": dim(3.0, "estimated", 2.5, 3.5, "刀杆，没量"), "reach": dim(60.0, "estimated", 50.0, 100.0), "straight": True, "socket": False},
}
RULES = {"tip_min_gap": 1.0, "passage_min": 1.0, "head_recess_extra": 1.5, "min_gap": 1.0, "gear_min_depth_coef": 2.0, "gear_min_contact_ratio": 1.2,
         "axial_float_max": 0.6, "hands_max": 2}


# ---------------------------------------------------------------- geometry of the model

class Model:
    def __init__(self, walle: Path, commit: str):
        self.tmp = tempfile.TemporaryDirectory(prefix="pac-walle-")
        src = Path(self.tmp.name)
        tar = subprocess.run(["git", "-C", str(walle), "archive", commit, "cad"], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(src, filter="data")
        sys.path[:0] = [str(src / "cad" / "stage1"), str(src / "cad" / "manual")]
        sys.dont_write_bytecode = True
        import arm as A  # noqa: E402  (walle)
        import arm_parts as AP  # noqa: E402  (walle)
        import build123d as bd
        self.A, self.bd = A, bd
        self.parts: dict = {}
        self.groups: dict[str, int] = {}
        for name, shape in AP.assemble(POSE).items():
            if name in SKIP:
                continue
            solids = shape if isinstance(shape, list) else [shape]
            if name in RENAME:
                names = RENAME[name][:len(solids)]
            elif isinstance(shape, list):
                names = [f"{name}#{k}" for k in range(1, len(solids) + 1)]
                self.groups[name] = len(solids)
            else:
                names = [name]
            self.parts.update(zip(names, solids, strict=True))
        self.parts["adapter"] = self._board()
        self._faces: dict = {}
        if commit == NEW:
            for n in ("horn_wr_screw", "horn_gr_screw"):
                self._slimmer_head(n, 3.3)
            for n, washer in WASHERS.items():
                self._take_off_washer(n, washer)

    def _tube(self, part: str, r: float, z0: float = -1.0, z1: float = 100.0):
        """Round the axis of a fastener, between two depths from its head end."""
        top, d, _ = self.fastener(part)
        return self.bd.Plane(origin=top, z_dir=d) * self.bd.Pos(0, 0, (z0 + z1) / 2) * self.bd.Cylinder(r, z1 - z0)

    def _slimmer_head(self, part: str, head: float) -> None:
        """walle draws every head as 1.9 x the diameter; this one was measured."""
        self.parts[part] = (self.parts[part] & self._tube(part, head / 2)).solid()
        self._faces.pop(part, None)

    def _take_off_washer(self, part: str, washer: str) -> None:
        """walle draws the printed washer and the screw as one solid: make two of it."""
        top, d, _ = self.fastener(part)
        wide = max((c for c in self.cylinders(part) if not c[4]), key=lambda c: c[0])
        shank = min((c for c in self.cylinders(part) if not c[4]), key=lambda c: c[0])[0]
        z = [(v.center() - top).dot(d) for v in wide[3].vertices()]
        ring = self._tube(part, wide[0] + 1, min(z), max(z)) - self._tube(part, shank, min(z) - 1, max(z) + 1)
        whole = self.parts[part]
        self.parts[part], self.parts[washer] = (whole - ring).solid(), (whole & ring).solid()
        self._faces.pop(part, None)

    def _board(self):
        """The Bus Servo Adapter (A) as its product page shows it: round power socket, green terminal and USB-C on one long
        edge, facing out over it. walle draws the USB-C on a short edge, which is not what the picture shows.
        Sizes and places of the sockets are read off the picture, within about 1 mm; hole pitch as walle has it."""
        bd, A = self.bd, self.A
        w, h, (pz, py) = A.adapter.width, A.adapter.length, A.adapter.hole_pitch
        s = bd.Pos(-0.8, 0, 0) * bd.Box(1.6, w, h)
        for z, along, deep, high in ((10.0, 9.0, 11.0, 11.0), (0.0, 9.0, 8.0, 8.0), (-10.0, 9.0, 7.5, 3.2)):    # power, terminal, USB-C
            s += bd.Pos(-1.6 - high / 2, w / 2 - deep / 2, z) * bd.Box(high, deep, along)
        for z in (-9.0, 9.0):                                                                                  # servo sockets
            s += bd.Pos(-1.6 - 3.5, -w / 2 + 3.0, z) * bd.Box(7, 6, 8)
        for sz in (-1, 1):
            for sy in (-1, 1):
                s -= bd.Pos(0, sy * py / 2, sz * pz / 2) * bd.Rot(0, 90, 0) * bd.Cylinder(1.3, 10)
        x = -A.lay.panel_t - A.bk.wall_t - 5.0
        self.usb = ([x - 1.6 - 1.6, w / 2, A.bk.board_z - 10.0], [0, -1, 0])         # its mouth, and which way a plug goes in
        return bd.Pos(x, 0, A.bk.board_z) * s

    def cylinders(self, part: str) -> list:
        """(radius, a point on the axis, direction, heights of its corners along it as a function, is it a hole)"""
        if part not in self._faces:
            from OCP.BRepAdaptor import BRepAdaptor_Surface
            from OCP.GeomAbs import GeomAbs_Cylinder
            V, out = self.bd.Vector, []
            for f in self.parts[part].faces():
                su = BRepAdaptor_Surface(f.wrapped, True)
                if su.GetType() != GeomAbs_Cylinder:
                    continue
                c = su.Cylinder()
                p, d = c.Axis().Location(), c.Axis().Direction()
                p, d = V(p.X(), p.Y(), p.Z()), V(d.X(), d.Y(), d.Z())
                q = f.position_at(0.5, 0.5)
                out.append((c.Radius(), p, d, f, f.normal_at(q).dot((q - p) - d * (q - p).dot(d)) < 0))
            self._faces[part] = out
        return self._faces[part]

    def fastener(self, part: str):
        """(the middle of its head end, the direction it goes in, its length). A pin has no head: DOWN says how it goes in."""
        out = [c for c in self.cylinders(part) if not c[4]]
        shank, head = max(out, key=lambda c: c[3].area / c[0]), max(out, key=lambda c: c[0])
        p, d = shank[1], shank[2]
        t = [(v.center() - p).dot(d) for v in self.parts[part].vertices()]
        if part.startswith("pin_"):
            turn = d.Y > 0 if part.partition("_")[2] in DOWN else d.Y < 0
        else:
            turn = (head[3].center() - p).dot(d) > (min(t) + max(t)) / 2
        if turn:
            d, t = d * -1, [-x for x in t]
        return p + d * min(t), d, max(t) - min(t)

    def bore(self, part: str, fastener: str, diameter: float, after: float = -1.0) -> tuple[float, float]:
        """Where the first hole of that diameter that ends below `after` runs along the fastener, from its head end."""
        top, d, length = self.fastener(fastener)
        z = []
        for r, p, e, f, hole in self.cylinders(part):
            w = p - top
            if hole and abs(2 * r - diameter) < 0.02 and abs(abs(e.dot(d)) - 1) < 1e-6 and (w - d * w.dot(d)).length < 0.05:
                t = [(v.center() - top).dot(d) for v in f.vertices()]
                if max(t) > after + 0.05 and min(t) < length + 2:
                    z.append((min(t), max(t)))
        if not z:
            raise SystemExit(f"no hole of {diameter} in {part} along {fastener}")
        z.sort()
        lo, hi = z[0]
        for a, b in z[1:]:
            if a <= hi + 0.05:
                hi = max(hi, b)
        return lo, hi

    def solid(self, part: str, fastener: str, through: bool = False) -> tuple[float, float]:
        """Where the fastener runs through the material of a part that has no hole drawn; with `through`, out of the other
        side of the first wall it comes to, however far the fastener itself gets."""
        top, d, length = self.fastener(fastener)
        line = self.bd.Edge.make_line(top, top + d * (length + 20 * through)) & self.parts[part]
        edges = line.edges() if line is not None else []
        if not edges:
            raise SystemExit(f"{fastener} does not come into {part}")
        spans = sorted(sorted((v.center() - top).dot(d) for v in e.vertices()) for e in edges)
        return (spans[0][0], spans[0][-1]) if through else (spans[0][0], max(s[-1] for s in spans))


# ---------------------------------------------------------------- the description

class Writer:
    def __init__(self, m: Model):
        self.m, self.holes, self.steps, self.patterns = m, [], [], {}

    def at(self, fastener: str, z: float) -> list[float]:
        top, d, _ = self.m.fastener(fastener)
        return self.xyz(top + d * z)

    @staticmethod
    def xyz(v) -> list[float]:
        return [round(x, 4) + 0.0 for x in (v.X, v.Y, v.Z)]

    def _group(self, base: str) -> tuple[str, str | None]:
        """(the first of them, the name of their pattern) for the screws called base#1, base#2 ..."""
        if base not in self.m.groups:
            return base, None
        tops = [self.m.fastener(f"{base}#{k}")[0] for k in range(1, self.m.groups[base] + 1)]
        self.patterns[base] = [self.xyz(t - tops[0]) for t in tops]
        return f"{base}#1", base

    def fasten(self, step: str, sub: str, part: str, title: str, layers: list, tool: str | None = None, **more) -> None:
        """One insert and the holes it goes through. A layer is (part, id, label, fit, diameter, what for, options)."""
        one, pattern = self._group(part)
        top, d, length = self.m.fastener(one)
        through, z1 = [], -1.0
        for host, name, label, fit, diameter, purpose, *opt in layers:
            opt = opt[0] if opt else {}
            solid = f"{host}#1" if host in self.m.groups else host
            size = diameter if isinstance(diameter, dict) else dim(diameter, "model")
            if opt.get("drawn", True):
                z0, z1 = self.m.bore(solid, one, opt.get("as", size["value"]), z1)
            else:
                z0, z1 = self.m.solid(solid, one, opt.get("through", False))
            hole = {"id": f"{host}.{name}", "part": host, "label": label, "from": self.at(one, z0), "to": self.at(one, z1), "diameter": size, "fit": fit, "purpose": purpose}
            if not opt.get("drawn", True):
                hole["modelled"] = False
            if pattern:
                hole["repeat"] = pattern
            self.holes.append(hole)
            through.append(hole["id"])
        s = {"id": step, "action": "insert", "in": sub, "title": title, "part": part, "axis": {"point": self.xyz(top), "dir": self.xyz(d)}, "through": through}
        if pattern:
            s["repeat"] = pattern
        if tool:
            s["tool"] = tool
        self.steps.append(s | more)

    def place(self, step: str, sub: str, part: str, title: str, direction=None, by=(), approach: float = 40, **more) -> None:
        s = {"id": step, "action": "place", "in": sub, "part": part, "title": title}
        if by:
            s["located_by"] = list(by)
        if direction:
            s["path"] = {"dir": list(direction), "approach_mm": approach}
        self.steps.append(s | more)

    def join(self, step: str, sub: str, into: str, title: str, direction, by=(), approach: float = 40) -> None:
        s = {"id": step, "action": "join", "sub": sub, "in": into, "title": title}
        if by:
            s["located_by"] = list(by)
        self.steps.append(s | {"path": {"dir": list(direction), "approach_mm": approach}} if direction else s)

    def add(self, **s) -> None:
        self.steps.append(s)


def describe(m: Model, new: bool) -> dict:
    w = Writer(m)
    tapped = {"drawn": False}
    est = lambda v, why: dim(v, "estimated", note=why)  # noqa: E731
    m3_brass = lambda host: (host, "m3", "铜螺母", "thread", dim(3.0, "drawing", note="M3，模型画的是小径 2.5"), "M3 螺纹", {"as": 2.5})  # noqa: E731
    m3_horn = lambda horn, zh: (horn, "m3", f"{zh} M3 螺纹孔", "thread", dim(3.0, "drawing", note="飞特规格书：4-M3"), "M3 螺纹", {"drawn": False, "through": True})  # noqa: E731
    pin = lambda host, name, label, fit, purpose="": (host, name, label, fit, 2.0 if fit == "tight" else 2.2, purpose)  # noqa: E731

    # 1-2
    w.add(id="1a", action="state", **{"in": "main"}, title="支架放好", installed=["bracket"])
    w.fasten("1b", "main", "br_inserts", "支架正面烫 4 个铜螺母", [("bracket", "insert", "铜螺母孔", "heat_set", 4.0, "烫铜螺母")])
    w.add(id="1c", action="state", **{"in": "pod"}, title="舵机舱放好", installed=["pod"])
    w.fasten("1d", "pod", "pod_inserts", "舵机舱开口一圈烫 4 个铜螺母", [("pod", "insert", "铜螺母孔", "heat_set", 4.0, "烫铜螺母")])
    for k, (side, zh) in enumerate((("r", "右"), ("l", "左"))):
        w.add(id="2" + "ac"[k], action="state", **{"in": f"jaw_{side}"}, title=f"{zh}夹板放好", installed=[f"jaw_{side}"])
        w.place("2" + "bd"[k], f"jaw_{side}", f"pad_{side}", f"硅胶垫贴进{zh}夹板内侧的浅槽", secured_by="胶", by=[f"jaw_{side}"])
    # 3-8: upper arm and elbow
    w.add(id="3a", action="state", **{"in": "arm"}, title="大臂放好", installed=["upper_arm"])
    w.place("3b", "arm", "servo_el", "肘舵机正面贴到大臂板朝外的平面，输出轴穿过大孔", (-1, 0, 0), ["upper_arm"])
    w.fasten("3c", "arm", "el_pa2", "4 颗小自攻从大臂板内侧拧进肘舵机", [
        ("upper_arm", "el_pa2", "大臂过孔", "loose", 2.8, ""), ("servo_el", "pa2", "肘舵机壳上的小孔", "self_tap", est(1.7, "规格书没写孔径"), "自攻", tapped)], "ph0")
    w.join("5a", "pod", "arm", "舵机舱扣到大臂上", (-1, 0, 0), ["upper_arm", "servo_el"])
    w.fasten("5b", "arm", "pod_screws", "4 颗 M3×8 从大臂板内侧拧进舵机舱的铜螺母", [
        ("upper_arm", "pod_m3", "大臂过孔", "loose", 3.4, ""), m3_brass("pod_inserts")], "hex_2p5")
    w.place("6a", "arm", "horn_el", "肘主舵盘从板的内侧套到输出轴上", (1, 0, 0), ["servo_el"])
    w.fasten("6b", "arm", "horn_el_screw", "拧肘舵盘中心螺丝", [
        ("horn_el", "center", "舵盘中心孔", "loose", 5.9, "模型是示意，实物 3.2"), ("servo_el", "spline", "输出轴里的螺纹", "thread", dim(3.0, "drawing"), "", tapped)], "ph0")
    w.place("7a", "arm", "forearm", "小臂的圆凸台对进大孔，贴住舵盘，和大臂摆成一条直线", (1, 0, 0), ["upper_arm", "horn_el"])
    w.fasten("7b", "arm", "el_m3x20", "4 颗 M3×20 从小臂内侧拧进肘舵盘", [("forearm", "el", "小臂过孔", "loose", 3.4, ""), m3_horn("horn_el", "肘舵盘")], "hex_2p5")
    w.place("8a", "arm", "elbow_cap", "肘盖按进舵机舱外面的孔", (-1, 0, 0), ["pod"], secured_by="两个销压进孔里")
    # 9-10: wrist
    w.place("9a", "arm", "servo_wr", "手腕舵机放进小臂远端的槽，两个耳朵搭在台阶上", (0, -1, 0), ["forearm"])
    ear = {"note": "实物拧进去了，12-13 通过电。耳朵孔和螺丝的 2.0 都是图上写的，没量过"} if new else {}
    w.fasten("9b", "arm", "wr_screws", "2 颗 M2×8 自攻拧紧手腕舵机", [
        ("servo_wr", "ear", "舵机耳朵孔", "loose", dim(2.0, "drawing"), "", tapped), ("forearm", "wr", "小臂底孔", "self_tap", 1.7, "自攻")], "ph0", **ear)
    w.place("10a", "arm", "horn_wr", "单臂舵盘套到手腕舵机上，臂朝外", (0, -1, 0), ["servo_wr"])
    w.fasten("10b", "arm", "horn_wr_screw", "拧手腕舵盘中心螺丝", [
        ("horn_wr", "center", "舵盘中心孔", "loose", 4.05, "模型是示意"), ("servo_wr", "spline", "输出轴里的螺纹", "thread", dim(2.0, "drawing", note="中心 M2 内螺纹"), "", tapped)], "ph0")
    # 11-16: hand
    w.add(id="11a", action="state", **{"in": "hand"}, title="手掌放好", installed=["palm"])
    w.place("11b", "hand", "servo_gr", "夹爪舵机从手掌底下放进去，耳朵顶到台阶", (0, 1, 0), ["palm"])
    w.fasten("11c", "hand", "gr_screws", "2 颗 M2×8 自攻从下往上拧", [
        ("servo_gr", "ear", "舵机耳朵孔", "loose", dim(2.0, "drawing"), "", tapped), ("palm", "gr", "手掌底孔", "self_tap", 1.7, "自攻")], "ph0", **ear)
    w.place("12a", "hand", "horn_gr", "单臂舵盘套到夹爪舵机上，往外偏 20 度左右", (0, -1, 0), ["servo_gr"])
    w.fasten("12b", "hand", "horn_gr_screw", "拧夹爪舵盘中心螺丝", [
        ("horn_gr", "center", "舵盘中心孔", "loose", 2.2 if new else 4.05, "模型是示意"),
        ("servo_gr", "spline", "输出轴里的螺纹", "thread", dim(2.0, "drawing", note="中心 M2 内螺纹"), "", tapped)], "ph0")
    if new:
        w.place("13a", "hand", "link_a_r", "右内连杆从上面放下去，底面的槽扣住舵盘臂", (0, -1, 0), ["horn_gr", "palm"])
        w.fasten("13b", "hand", "la_screw_1", "第一颗舵盘螺丝穿连杆的圆孔拧进舵盘孔 2", [
            ("link_a_r", "horn2", "右内连杆圆孔", "loose", 2.4, ""), ("horn_gr", "h2", "舵盘孔 2", "self_tap", est(1.0, "孔径没量，模型是示意"), "自攻", {"as": 1.0})], "ph0", **{"with": ["la_washer_1"]})
        w.fasten("13c", "hand", "la_screw_2", "第二颗舵盘螺丝穿连杆的腰形孔拧进舵盘孔 4", [
            ("horn_gr", "h4", "舵盘孔 4", "self_tap", est(1.0, "孔径没量，模型是示意"), "自攻，先穿过连杆的腰形孔", {"as": 1.0})], "ph0", **{"with": ["la_washer_2"]},
            note="实物两颗都拧到位了，两片垫圈几乎没碰到；垫圈按图纸画 Ø5，实际外径没量")
    else:
        w.place("13a", "hand", "link_a_r", "右内连杆从前面插进顶板和护板之间，长缝对着舵盘臂", (0, 0, 1), ["horn_gr", "palm"])
        w.fasten("13b", "hand", "la_screw_1", "M2×6 从上面穿过长缝拧进舵盘臂上的孔", [
            ("horn_gr", "h2", "舵盘臂上的孔", "self_tap", est(1.0, "孔径没量，模型里没画"), "自攻，先穿过连杆的长缝", tapped)], "hex_1p5")
    w.place("14a", "hand", "link_a_l", "放左内连杆，齿咬上右内连杆")
    w.add(id="14b", action="hold", **{"in": "hand"}, part="link_a_l", title="扶住左内连杆，保持孔对位", for_holes=["link_a_l.A"])
    w.fasten("14c", "hand", "pin_al", "Φ2×12 销从护板上面压下去，穿过左内连杆，进顶板", [
        pin("palm", "A_l.guard", "护板", "tight", "左 A 销上端压紧"), pin("link_a_l", "A", "左内连杆", "slip", "左内连杆绕销转"),
        pin("palm", "A_l.deck", "顶板", "tight", "左 A 销下端压紧")], aligned_by="14b", removal_tool="hex_1p5")
    for k, (side, zh) in enumerate((("r", "右"), ("l", "左"))):
        a, b, c = "abc" if k == 0 else "def"
        w.place(f"15{a}", "hand", f"link_b_{side}", f"{zh}外连杆框从前面斜着往里套到手掌上", (SLANT[0] * (-1 if side == "r" else 1), 0, SLANT[1]), ["palm"])
        w.add(id=f"15{b}", action="hold", **{"in": "hand"}, part=f"link_b_{side}", title=f"扶住{zh}外连杆框，保持孔对位", for_holes=[f"link_b_{side}.B_top"])
        w.fasten(f"15{c}", "hand", f"pin_b_top_{side}", f"{zh}边压 1 根 Φ2×12 销，从护板往下", [
            pin("palm", f"B_{side}.guard", "护板", "tight"), pin(f"link_b_{side}", "B_top", f"{zh}外连杆框上杆", "slip"),
            pin("palm", f"B_{side}.deck", "手掌", "tight")], aligned_by=f"15{b}", removal_tool="hex_1p5")
    for k, (side, zh) in enumerate((("r", "右"), ("l", "左"))):
        n = "abcdefghij"[5 * k:5 * k + 5]
        jaw = f"jaw_{side}"
        w.join(f"16{n[0]}", jaw, "hand", f"{zh}夹板根部插到外连杆框上下两根杆之间，内连杆的头插到护桥底下", None)
        w.add(id=f"16{n[1]}", action="hold", **{"in": "hand"}, part=jaw, title=f"扶住{zh}夹板，保持孔对位",
              for_holes=[f"{jaw}.A.bridge", f"{jaw}.B_top", f"{jaw}.B_bot"])
        w.fasten(f"16{n[2]}", "hand", f"pin_jaw_{side}_a", "护桥上面往下压 1 根 Φ2×12 销", [
            pin(jaw, "A.bridge", "护桥", "tight"), pin(f"link_a_{side}", "A2", f"{zh}内连杆的头", "slip"), pin(jaw, "A.jaw", "夹板", "tight")],
            aligned_by=f"16{n[1]}", removal_tool="hex_1p5")
        w.fasten(f"16{n[3]}", "hand", f"pin_jaw_{side}_top", "外连杆框上面往下压 1 根 Φ2×12 销", [
            pin(f"link_b_{side}", "B2_top", f"{zh}外连杆框上杆", "slip"), pin(jaw, "B_top", "夹板", "tight")], aligned_by=f"16{n[1]}", removal_tool="hex_1p5")
        w.fasten(f"16{n[4]}", "hand", f"pin_jaw_{side}_bot", "外连杆框下面往上压 1 根 Φ2×12 销", [
            pin(f"link_b_{side}", "B2_bot", f"{zh}外连杆框下杆", "slip"), pin(jaw, "B_bot", "夹板", "tight")], aligned_by=f"16{n[1]}", removal_tool="hex_1p5")
    # 18-20: hand on the forearm
    w.join("18a", "hand", "arm", "手沿手腕轴从上面落下，手腕叉上片盖在手腕舵盘上面" if new else "手从前面套到小臂远端，手腕叉上片盖在手腕舵盘上面",
           (0, -1, 0) if new else (0, 0, 1), ["forearm", "horn_wr"])
    w.place("19a", "arm", "palm_plate", "手掌底板从下面盖上，短轴插进小臂底下的孔", (0, 1, 0), ["forearm", "palm"])
    w.fasten("19b", "arm", "plate_screws", "3 颗 M2×8 自攻从下面拧进手掌前壁", [
        ("palm_plate", "screw", "底板过孔", "loose", 2.4, ""), ("palm", "plate", "手掌底孔", "self_tap", 1.7, "自攻")], "ph0")
    for k, (side, zh) in enumerate((("r", "右"), ("l", "左"))):
        w.fasten("19" + "cd"[k], "arm", f"pin_b_bot_{side}", f"{zh}边从底板下面往上压 1 根 Φ2×12 销，穿过外连杆框下面那根杆", [
            pin("palm_plate", f"B_{side}", "底板", "tight"), pin(f"link_b_{side}", "B_bot", f"{zh}外连杆框下杆", "slip")], removal_tool="hex_1p5")
    w.fasten("20a", "arm", "wr_m2x6", "1 颗舵盘螺丝从上片的长缝拧进手腕舵盘臂" if new else "1 颗 M2×6 从上片的长缝拧进手腕舵盘", [
        ("horn_wr", "arm", "手腕舵盘臂上的孔", "self_tap", est(1.0, "孔径没量，模型里没画"), "自攻，先穿过上片的长缝", tapped)], "ph0" if new else "hex_1p5", **({"with": ["wr_washer"]} if new else {}))
    w.place("20b", "arm", "wrist_cap", "手腕盖按上", (0, -1, 0), ["palm"], secured_by="压进孔里")
    # 21-22: shoulder
    w.add(id="21a", action="state", **{"in": "shoulder"}, title="肩模块放好", installed=["shoulder_module"])
    w.place("21b", "shoulder", "servo_sh", "肩舵机从肩模块背后放进槽里，正面贴到底", (1, 0, 0), ["shoulder_module"])
    w.fasten("21c", "shoulder", "sh_pa2", "4 颗小自攻从面板正面拧进肩舵机", [
        ("shoulder_module", "pa2", "面板过孔", "loose", 2.8, ""), ("servo_sh", "pa2", "肩舵机壳上的小孔", "self_tap", est(1.7, "规格书没写孔径"), "自攻", tapped)], "ph0")
    w.place("22a", "shoulder", "horn_sh", "肩主舵盘套到输出轴上", (-1, 0, 0), ["servo_sh"])
    w.fasten("22b", "shoulder", "horn_sh_screw", "拧肩舵盘中心螺丝", [
        ("horn_sh", "center", "舵盘中心孔", "loose", 5.9, "模型是示意，实物 3.2"), ("servo_sh", "spline", "输出轴里的螺纹", "thread", dim(3.0, "drawing"), "", tapped)], "ph0")
    cap_at = lambda n, sub: w.place(n, sub, "shoulder_cap", "肩盖的两个销对准面板上的小孔按进去", (-1, 0, 0), ["shoulder_module"], secured_by="两个销压进孔里")  # noqa: E731
    m3x30 = [("upper_arm", "sh", "大臂过孔", "loose", 3.4, ""), m3_horn("horn_sh", "肩舵盘")]

    def module(n, sub):
        w.join(f"{n}a", "shoulder", "main", "肩模块的槽穿过支架立板的开口，面板贴住立板", (-1, 0, 0), approach=60)
        w.fasten(f"{n}b", "main", "mod_screws", "4 颗 M3×8 从正面拧进支架的铜螺母", [
            ("shoulder_module", "m3", "面板过孔", "loose", 3.4, ""), m3_brass("br_inserts")], "hex_2p5")
    if new:
        cap_at("23a", "shoulder")
        w.join("24a", "arm", "shoulder", "在桌上把整只手臂装到肩模块上，大臂内侧的圆柱贴住肩舵盘", (-1, 0, 0), ["horn_sh"])
        w.fasten("24b", "shoulder", "sh_m3x30", "4 颗 M3×30 穿大臂拧进肩舵盘，头下各垫 2 片 M4 垫片", m3x30, "hex_2p5", **{"with": ["sh_washers"]})
        module("26", "main")
    else:
        module("24", "main")
        cap_at("25a", "main")
        w.add(id="26a", action="orient", **{"in": "main"}, title="支架立着", gravity=[0, 0, -1])
        w.join("26b", "arm", "main", "整只手臂装上去，大臂内侧的圆柱贴住肩舵盘", (-1, 0, 0), ["horn_sh"])
        w.add(id="26c", action="hold", **{"in": "main"}, part="upper_arm", mode="carry", title="一手托着整只手臂", for_holes=["upper_arm.sh"])
        w.fasten("26d", "main", "sh_m3x30", "4 颗 M3×30 穿大臂拧进肩舵盘", m3x30, "hex_2p5")
    w.place("27a", "main", "adapter", "转接板放到支架背面的 4 个小柱子上", (1, 0, 0), ["bracket"])
    w.fasten("27b", "main", "adapter_screws", "4 颗 M2.5×6 拧住转接板", [
        ("adapter", "hole", "板上的孔", "loose", 2.6, ""), ("bracket", "post", "小柱子底孔", "self_tap", 2.1, "自攻")], "hex_2")
    point, direction = m.usb
    w.add(id="27c", action="connect", **{"in": "main"}, title="USB-C 线插到转接板", **({"note": "实物也插不下：转接板没装到支架背面，改平放在桌上"} if new else {}), plug="usb_c_plug", to="adapter",
          port={"point": [round(x, 4) for x in point], "dir": direction, "source": "drawing", "note": "口在长边、朝板外：微雪商品页首图；位置按图量，误差约 1 mm"})

    P = m.parts
    spec = {"el_pa2": "tap_2x6", "sh_pa2": "tap_2x6", "wr_screws": "tap_2x8", "gr_screws": "tap_2x8", "plate_screws": "tap_2x8", "mod_screws": "m3x8_cap",
            "pod_screws": "m3x8_cap", "el_m3x20": "m3x20_cap", "sh_m3x30": "m3x30_cap", "adapter_screws": "m2p5x6_cap", "br_inserts": "insert_m3x5",
            "pod_inserts": "insert_m3x5", "horn_sh_screw": "m3x6_pan", "horn_el_screw": "m3x6_pan", "horn_wr_screw": "m2x4_pan", "horn_gr_screw": "m2x4_pan",
            "la_screw_1": "horn_tap" if new else "m2x6_cap", "la_screw_2": "horn_tap", "wr_m2x6": "horn_tap" if new else "m2x6_cap", "sh_washers": "m4_washer_pair"}
    parts = {}
    for n in P:
        base = n.partition("#")[0]
        row = {"file": n.replace("#", "_") + ".step", "kind": "printed" if base in PRINTED else "bought", "label": LABEL[base] + (f" {n.partition('#')[2]}" if "#" in n else "")}
        if base.startswith("pin_") or base in spec:
            row |= {"kind": "standard", "spec": spec.get(base, "pin_d2x12")}
        if base in MODEL:
            row["model"] = MODEL[base]
        parts[n] = row
    top, d, _ = m.fastener("horn_gr_screw")
    horn = (dim(4.4, "estimated", 4.3, 4.45, "12-13 现场连杆被抬高后推的，没直接量") if new else
            dim(3.2, "estimated", 1.79, 4.33, "12-09 量过平板 1.49、含两面套筒 4.03，上下各凸多少没量：全在下面是 4.33，全在上面是 1.79"))
    face = dim(4.8, "estimated", 4.3, 5.2, "待量，只知道在 4.3 到 5.2 之间")
    return {
        "schema": "pac.assembly/2", "name": "小布右手臂（整条）", "units": "mm",
        "version": {"name": "安装友好版（2026-12-13）" if new else "安装友好版之前（2026-12-10）"},
        "frame": "walle cad/stage1/arm.py 手臂坐标：原点在肩轴和安装面的交点，X 向外，Y 向前，Z 向上；大臂朝下、肘伸直、手腕正、夹爪张开 30",
        "source": {"project": "小布同学 xiaobu-robot（https://github.com/clawchitu/xiaobu-robot）", "walle_commit": NEW if new else OLD,
                   "steps": "models/stage1/README.md 6.5 装配步骤", "exported_by": "tools/export_walle_arm.py"},
        "plan": [{"id": str(i), "name": n} for i, n in enumerate(PLAN_NEW if new else PLAN_OLD, 1)],
        "parts": parts, "standard_parts": standard(new), "tools": TOOLS, "patterns": w.patterns, "holes": w.holes,
        "fit_rules": {"tight_max_clearance": 0.05, "slip_max_clearance": 0.4}, "rules": RULES,
        "gears": [{"id": "grip", "module": 1.0, "pressure_angle": 20, "addendum_coef": 0.85,
                   "a": {"part": "link_a_r", "teeth": 12, "axis": {"point": w.xyz(top), "dir": w.xyz(d)}},
                   "b": {"part": "link_a_l", "teeth": 12, "axis_hole": "link_a_l.A"}}],
        "stackups": [
            {"id": "sc09_horn_top", "label": "夹爪舵盘臂顶高出舵机顶面", "dim": horn, "dir": [0, 1, 0], "moves": "horn_gr", "relative_to": "servo_gr"},
            {"id": "sts_horn_face_sh", "label": "肩主舵盘外表面高出舵机壳面", "dim": face, "dir": [1, 0, 0], "moves": "horn_sh", "relative_to": "servo_sh"},
            {"id": "sts_horn_face_el", "label": "肘主舵盘外表面高出舵机壳面", "dim": face, "dir": [-1, 0, 0], "moves": "horn_el", "relative_to": "servo_el"}],
        "steps": w.steps,
        "notes": ["插线、回中、开合检查和夹到桌边（第 4、17、25、28 步）没有写成动作，都是未查。" if new else "插线、回中、开合检查和夹到桌边（第 4、17、23、28 步）没有写成动作，都是未查。",
                  "只写了教程里说明的放入方向；没说的（左内连杆、夹板、硅胶垫）不写，路线报未查。",
                  "腰形孔不是圆孔，写在用途里，没有列进 through。"],
    }


PLAN_NEW = ["烫铜螺母（支架、舵机舱）", "夹板贴硅胶垫", "肘舵机装到大臂", "肘舵机背面插两根线", "扣上舵机舱", "肘舵机装主舵盘", "小臂装到肘舵盘", "按上肘盖",
            "手腕舵机放进小臂", "手腕舵机装单臂舵盘", "夹爪舵机放进手掌", "夹爪舵盘装上拧中心螺丝", "装右内连杆", "装左内连杆", "装两个外连杆框", "装两块夹板",
            "用手开合检查", "手套到小臂上", "装手掌底板", "拧手腕舵盘螺丝盖手腕盖", "肩舵机放进肩模块", "肩舵机装主舵盘", "按上肩盖", "整只手臂装到肩模块上",
            "肩舵机背面插两根线", "肩模块装到支架", "转接板装到支架背面", "夹到桌边"]
PLAN_OLD = PLAN_NEW[:22] + ["肩舵机背面插两根线", "肩模块装到支架", "按上肩盖", "整只手臂装到支架上", *PLAN_NEW[26:]]


def main(walle: Path, commit: str, out: Path) -> None:
    if commit not in (OLD, NEW):
        raise SystemExit(f"commit must be {OLD} or {NEW}")
    out.mkdir(parents=True, exist_ok=True)
    m = Model(walle.expanduser().resolve(), commit)
    data = describe(m, commit == NEW)
    used = {n for s in data["steps"] for n in (*s.get("installed", []), s.get("part"), *s.get("with", [])) if n}
    missing = sorted(n for n in m.parts if n.partition("#")[0] not in used)
    if missing:
        raise SystemExit(f"no step installs {missing}")
    for n, row in data["parts"].items():
        path = out / row["file"]
        if not m.bd.export_step(m.parts[n], str(path)):
            raise SystemExit(f"export failed: {n}")
        text = path.read_text(encoding="utf-8")         # the time of the export must not make another file of it
        head, sep, rest = text.partition("ENDSEC;")
        import re
        path.write_text(re.sub(r"'\d{4}-\d\d-\d\dT[\d:]+'", "'2026-12-20T00:00:00'", head) + sep + rest, encoding="utf-8")
        row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (out / "assembly.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{commit}: {len(data['parts'])} parts, {len(data['holes'])} holes, {len(data['steps'])} steps -> {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
