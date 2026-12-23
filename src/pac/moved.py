"""What came of a motion as a report like any other (`pac.report/2`): it has an id, is kept, and can be compared. docs/report-format.md.

`moves` finds everything; here it is only put into the shape. What makes these reports different is the key `motion`. There are no steps
in it: whatever goes by step says "motion". What was not finished in time has no id and is not kept: how far one gets depends on the
machine, and the id of a report must not.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from . import __version__, moves, store
from .core import CANNOT_MOVE, CATEGORY_ZH, FAIL, LOW, PASS, STATUS_ZH, UNCHECKED, advice
from .joints import Joint, Linkage
from .package import Package
from .report import RULES, SCHEMA, ReportError, agreed, report_id, run_info
from .requirements import compare, fingerprint, requirements
from .text import canonical, one_line, tidy, toward

STEP = "motion"
SAID = {"torque": "舵机托不托得住", "wire": "线够不够长"}         # the titles of these have a name in them that somebody else gave
CATEGORIES = {CANNOT_MOVE: "动不了", LOW: CATEGORY_ZH[LOW]}         # worst first
STRAIN = ("travel", "speed", "torque", "wire")          # these also depend on servos, weights and wires
NAME = 200              # characters of a name that somebody else gave
WITHIN = advice("stay_within", "改动作，停在限位以内。限位说的是实物能转到哪：觉得写错了，请定它的人确认，不要为了通过去改", reprint=False)
ASK_LIMITS = advice("ask_limits", "体检里没有动作可改：画的样子、起了名字的姿势，或者跟着转的那个关节，超过了限位。姿势、比例、限位哪个写错了，请定它的人确认，不要为了通过去改", reprint=False)
ON_AXIS = 1.0           # mm: parts whose middle is nearer to the axis than this do not go one way rather than another
HOW = """动作表是 {"schema": "pac.motion/1", "name": "...", "start": 姿势, "rows": [一行, ...]}。姿势写名字，或者 {关节: 度数}；start 不写就是画的样子；从别处转到 start 的那一段没查，要查就写成第一行。
每行 to 是到哪个姿势，没写的关节停在原处；再写 seconds（用几秒）或 speed（每秒几度），写一样；hold 是到了以后停几秒。
角度都是绝对的，是这个关节自己转到几度，不是再转几度，也不是对地几度。driven 是 false 的关节跟着别的转，不能写。
要查舵机托不托得住，写 load：{"grams": 几克, "on": 拿在哪个件上, "at": [x, y, z]}，空手写 {"grams": 0}；不知道就问人，别猜。
改同一段动作再查，name 别换：名字一样的两次才能对比。"""


def report(pkg: Package, motion: dict | None, found: dict, run: dict | None = None) -> dict:
    """`found`: what `moves.check(pkg, motion)` gave, or `moves.sweep(pkg)` when `motion` is None. `report_id` is None when it was not finished.
    `motion` is the table, not the file it is in: that could say something else by now."""
    m = None if motion is None else moves.read(motion, pkg, Linkage(pkg.joints, pkg.parts))
    if found["key"] != moves.fingerprint(pkg, {"sweep": True} if m is None else m.raw):
        raise ValueError("这份结果查的不是这张动作表，重新查一遍")
    agreed_on = requirements(pkg)
    asked = agreed_on | tidy({"joints": sorted(j.id for j in pkg.joints)} | ({"poses": pkg.poses} if m is None else {"load": m.raw["load"]} if "load" in m.raw else {}))
    base = compare(pkg.root, agreed_on)
    limits = {j.id: j.limits for j in pkg.joints if j.limits}
    follow = {j.id for j in pkg.joints if j.follows}
    items = [_entry(i, asked, limits, follow, sweep=m is None) for i in found["items"]]
    drawn, bare = {j.id: j.drawn for j in pkg.joints}, [j for j in pkg.joints if not j.servo and not j.follows]
    start = {} if m is None else {j: v for j, v in m.rows[0].angles.items() if j not in follow and abs(v - drawn[j]) > 1e-9}
    reach = {} if m is None else {j: tidy([min(at), max(at)]) for j in m.rows[0].angles for at in [[m.rows[0].angles[j], *(r.to[j] for r in m.rows)]] if min(at) != max(at)}
    count = {"counts": {s: sum(i["status"] == s for i in items) for s in (PASS, FAIL, UNCHECKED)},
             "counts_by_category": {c: sum(i["category"] == c for i in items) for c in (*CATEGORY_ZH, CANNOT_MOVE)}}
    name = _name(found["name"])
    overall = UNCHECKED if found["overall"] == PASS and not found["complete"] else found["overall"]
    out = {
        "schema": SCHEMA,
        "versions": {"engine": __version__, "rules": RULES, "motion_rules": moves.RULES, "assembly_schema": pkg.data["schema"]},
        "fingerprints": {"assembly": pkg.sha256, "package": _package(pkg),
                         "requirements": fingerprint(asked), "baseline": base["fingerprint"], "motion": None if m is None else hashlib.sha256(canonical(m.raw)).hexdigest()},
        "run": run or run_info(),
        "package": {"name": pkg.name, "folder": pkg.root.resolve().name, "version": pkg.data.get("version"), "frame": pkg.data.get("frame"), "source": pkg.data.get("source")},
        "step_filter": None,
        "inputs": {n: {"file": p.file, "label": p.label, "kind": p.kind, "sha256_expected": p.sha256, "sha256": p.sha256_found, "usable": p.usable, "problem": p.problem} for n, p in pkg.parts.items()},
        "motion": {"kind": "sweep" if m is None else "motion", "name": name, "key": found["key"], "seconds": found["seconds"], "complete": found["complete"], "checked_until": _until(found), "rows": None if m is None else len(m.rows),
                   "start": tidy(start), "reach": reach,
                   **({"ways": tidy(found["ways"])} if m is None else {})},
        "requirements": {"entries": asked},
        "baseline": base,
        "coverage": {"total_steps": None, "checked_steps": 0, "unchecked_steps": None, "text": "查的是动作，不是装配步骤", "unchecked_kinds": [], "standing_unchecked": {"total": 0, "by_check": {}}},
        "plan": {"known": False, "steps": []},
        "actions": {STEP: {"title": name, "action": STEP, "part": None, "repeat_of": None, "as_drawn": [], "not_compared": {}}},
        "headline": _headline(items, found["complete"]),
        "verdict": _verdict(found, name, overall, items, base, asked, [*_not_seen(start), *(["没有关节转"] if m is not None and not reach else []),
                                                                      *([f"有 {len(bare)} 个关节没写舵机，托不托得住没查"] if bare else [])]),
        "overall": overall, "overall_zh": STATUS_ZH[overall], **count,
        "items": items, "notes": pkg.notes, "images": [], "image_problems": [], "image_sha256": {}}
    return {"schema": SCHEMA, "report_id": report_id(out) if found["complete"] else None, **out}


def _package(pkg: Package) -> str:
    return hashlib.sha256(canonical({"assembly": pkg.sha256, "files": {p.file: p.sha256_found for p in pkg.parts.values()}})).hexdigest()


def _not_seen(start: dict[str, float]) -> list[str]:
    """The way there from the pose as drawn is no part of the motion: what is in it stays there unseen."""
    some = "、".join(f"{j} {v:g} 度" for j, v in list(start.items())[:4]) + (" 等" if len(start) > 4 else "")
    return [f"从画的样子转到起点（{some}）那一段没查"] if start else []


def _entry(item: dict, asked: dict, limits: dict, follow: set[str], sweep: bool) -> dict:
    check = item["id"].split(".")[1]
    fail, details = item["status"] == FAIL, _plain(item["details"])
    category = (LOW if item["category_zh"] else CANNOT_MOVE) if fail else None
    places = details.get("hits") or details.get("near") or []
    for p in details.get("hits", []):
        p["to_limit"] = {j: round(min(v - limits[j][0], limits[j][1] - v), 3) for j, v in p["angles"].items() if j in limits}
    refs = ["joints", "fixed", "gears", "rules", "poses", *(r for r in asked if r.startswith(("joints.", "parts.")))]
    if check in STRAIN:
        refs += ["up", "volts", "load", *(r for r in asked if r.startswith(("standard_parts.", "ratings.", "wires.")))]
    unknowns = details.pop("unknowns", [])
    return tidy({"id": item["id"], "check": check, "step": STEP, "plan_step": STEP, "title": item["title"], "status": item["status"], "status_zh": item["status_zh"],
                 "category": category, "category_zh": CATEGORIES.get(category), "summary": item["summary"],
                 "reason": item["summary"].removeprefix("未查：") if item["status"] == UNCHECKED else None, "suggestions": _ways_out(places, follow) if check == "clear" and fail else [ASK_LIMITS if sweep else WITHIN] if check == "limits" and fail else [], "unknowns": unknowns,
                 "subject": {"part": None, "holes": []}, "where": {"parts": sorted({n for p in places for n in p.get("parts", [])}), "holes": []} if fail else None,
                 "measurements": [], "limits": [], "margin": None, "anchors": [], "images": [], "depends_on": refs, "details": details})


def _plain(details: dict) -> dict:
    """Without where the parts are at that moment: that follows from the angles, and is for a page that draws them."""
    return {k: [{a: b for a, b in x.items() if a != "matrices"} if isinstance(x, dict) else x for x in v] if isinstance(v, list) else v for k, v in details.items()}


def _ways_out(hits: list[dict], follow: set[str]) -> list[dict]:
    """Where to stop before the first thing that is hit: in a motion there is one, further on it has not got to; in a sweep one for each way a joint turns.
    `follow`: the joints that go along, which a motion cannot name."""
    out, first = [], {}
    for h in sorted(hits, key=lambda h: h["seconds"]):
        first.setdefault((h["from"], h["joint"], bool(h.get("clear")) and h["angles"][h["joint"]] > h["clear"]["angles"][h["joint"]]) if "from" in h else None, h)
    for h in list(first.values())[:moves.SHOWN]:
        if h.get("clear") and (back := {j: v for j, v in h["clear"]["angles"].items() if v != h["angles"][j] and j not in follow}):
            where = f"第 {h['row']} 行" if "from" not in h else f"体检里从姿势{_quoted(h['from'])}单独转 {h['joint']}，{'变大' if h['angles'][h['joint']] > h['clear']['angles'][h['joint']] else '变小'}的那一段"
            out.append(advice("stop_before", f"{where}停在{'、'.join(f'{j} {v:g} 度' for j, v in back.items())}：到这里为止，最早碰上的 {_quoted("、".join(h["parts"]))} 证明不碰。别的件看重查的结果。只是不碰，几乎贴着：要离得够，再往回留一点", reprint=False, verified=True))
    return out


def _until(found: dict) -> float | None:
    """How many seconds of the motion were looked at, when the time ran out while the parts were being held against each other."""
    return next((i["details"]["until"] for i in found["items"] if "until" in i["details"]), None)


def _quoted(name: str) -> str:
    """A name in quotes that it cannot close, so that it does not go on as if this program said it."""
    return f"「{one_line(name)[:NAME].replace('「', '『').replace('」', '』')}」"


def _headline(items: list[dict], complete: bool) -> str:
    """Nothing but words of this program."""
    bad, left = ([i for i in items if i["status"] == s] for s in (FAIL, UNCHECKED))
    more = f"另有 {len(left)} 项没查" if bad else f"{len(left)} 项没查"
    return "；".join([*("、".join(dict.fromkeys(SAID.get(i["check"], i["title"]) for i in rows)) + f"：{CATEGORIES[c]}" for c in CATEGORIES if (rows := [i for i in bad if i["category"] == c])), *([more] if left else []), *([] if complete else ["时间到了，没查完"])]) or "这段动作查的都通过"


def _verdict(found: dict, name: str, overall: str, items: list[dict], base: dict, asked: dict, not_seen: list[str]) -> dict:
    not_agreed, end = agreed(base)
    n = {s: sum(i["status"] == s for i in items) for s in (FAIL, UNCHECKED)}
    why = [*([f"{n[FAIL]} 条不通过"] if n[FAIL] else []), *([f"{n[UNCHECKED]} 条没查"] if n[UNCHECKED] else []), *([] if found["complete"] else ["时间到了没查完"]), *([not_agreed] if not_agreed else [])]
    whole = FAIL if n[FAIL] else UNCHECKED if why else PASS
    first = f"没查完：时间到了。不通过 {n[FAIL]}，未查 {n[UNCHECKED]}" if not found["complete"] else found["summary_zh"].split("\n", 1)[0].removesuffix("。").removeprefix(f"{one_line(found['name'])}：")
    loose = "姿势" if found.get("ways") is not None and "poses" in asked and asked["poses"] else "手上拿的" if "load" in asked else None
    if loose and base["status"] != "none":
        end += f"；{loose}不在基准里，没人确认过"
    end += "".join(f"；{x}" for x in not_seen)
    return {"checked": overall, "whole": whole, "whole_zh": STATUS_ZH[whole], "why_not_pass": why, "first_line": f"{_quoted(name)}{first}。{end}。"}


# ---------------------------------------------------------------- for an AI

def kept(pkg: Package, motion: dict | None) -> tuple[dict, Path] | None:
    """The report the store has of just this: the same package, the same motion (None: every joint by itself), the same baseline and the same engine."""
    key, base = moves.fingerprint(pkg, motion if motion is not None else {"sweep": True}), compare(pkg.root, requirements(pkg))
    try:
        lines = store.listed()
    except OSError:             # no place to keep anything: then it is checked
        return None
    for line in lines:
        if line.get("key") != key:
            continue
        try:
            r, folder = store.find(line["report_id"])
        except (ReportError, OSError):
            continue            # it is made again
        if (r.get("motion") or {}).get("key") == key and r["fingerprints"]["package"] == _package(pkg) and r["baseline"] == base and r["versions"]["rules"] == RULES and "start" in r["motion"]:
            return r, folder
    return None


def joints(pkg: Package) -> dict:
    """What somebody has to know to write a motion. Nothing is checked."""
    arm = Linkage(pkg.joints, pkg.parts)
    example = next((j for j in arm.joints.values() if not j.follows), None)
    return tidy({
        "package": {"name": _name(pkg.name)}, "baseline": compare(pkg.root, requirements(pkg))["status"], "up": pkg.data.get("up"), "volts": pkg.data.get("volts"),
        "joints": [_joint(pkg, arm, j) for j in arm.joints.values()], "poses": [{"name": _name(name), "angles": pose} for name, pose in pkg.poses.items()],
        "how_to_write": HOW, "example": example and {"schema": moves.SCHEMA, "name": "example", "rows": [{"to": {example.id: sum(example.limits) / 2 if example.limits else example.drawn}, "seconds": 2}]},
        "untrusted_text": ["package.name", "joints[].label", "joints[].base", "joints[].moves", "joints[].servo", "poses[].name"]})


def _joint(pkg: Package, arm: Linkage, j: Joint) -> dict:
    boxes = [pkg.parts[n].shape.bounding_box() for n in arm.carried(j.id) if pkg.parts[n].usable]
    way = None
    if boxes:
        middle = (np.min([tuple(b.min) for b in boxes], axis=0) + np.max([tuple(b.max) for b in boxes], axis=0)) / 2
        way = np.cross(j.dir, middle - np.asarray(j.point))         # as long as the middle is away from the axis
    return {"id": j.id, "label": _name(j.label), "driven": j.follows is None, "drawn": j.drawn, "limits": j.limits, "axis": {"point": j.point, "dir": j.dir},
            "positive": {"rule": "右手拇指朝 axis.dir，四指弯的方向是角度变大", "as_drawn_moves_toward": toward(way / np.linalg.norm(way)) if way is not None and np.linalg.norm(way) > ON_AXIS else None},
            "base": j.base, "moves": j.moves, "carries": len(arm.carried(j.id)), "servo": j.servo, "follows": j.follows and {"joint": j.follows[0], "ratio": j.follows[1]},
            "from": {k: "guess" if k in j.guessed else (_said(pkg, j).get(k)) for k in ("axis", "moves", "limits")}}


def _said(pkg: Package, j: Joint) -> dict:
    return next(raw for raw in pkg.data["joints"] if raw["id"] == j.id).get("from", {})


def _name(text: str) -> str:
    return one_line(text)[:NAME]
