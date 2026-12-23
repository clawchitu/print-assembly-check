"""One step of the assembly page, checked (docs/serve-check.md). Runs in a process of its own, see `reading.Reader`.

The draft of `table.Table` becomes a package like any other: every part in a STEP file of its own, where it stands on the table, and an
assembly.json. That package goes through the same code as `pac check <package> --step 3`.
"""
from __future__ import annotations

import hashlib
import io
import itertools
import json
import math
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

from . import geom
from .context import THREAD_CORE, THREAD_OVER
from .reading import engine
from .text import canonical

SCHEMA = "pac.check/1"
HERE = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0]
OTHERS_LIMIT = 30.0     # seconds spent on other ways in when the one that was guessed is no good
MADE_BY = engine(["geom.py", "onestep.py"])          # in the name of every part that is moved: another kernel may write it otherwise
STAMP = "2000-01-01T00:00:00"           # in every file that is written here: the same part in the same place is the same file


def place(files: Path, into: Path, sha: str, pose: list[float], scratch: Path | None = None) -> tuple[Path, str]:
    """(the part where it stands on the table, the fingerprint of that file). Not moved at all: the file as it came."""
    if pose == HERE:
        return files / f"{sha}.step", sha
    name = hashlib.sha256(canonical([MADE_BY, sha, [v + 0.0 for v in pose]])).hexdigest()
    out, note = into / f"{name}.step", into / f"{name}.json"
    try:
        said = json.loads(note.read_bytes())
        if out.is_file() and geom.digest(out) == said["sha256"]:
            geom._FAULTS.setdefault(said["sha256"], said["fault"])      # looked at before, by a process that is gone
            return out, said["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    import build123d as bd
    from OCP.gp import gp_Trsf
    t = gp_Trsf()
    t.SetValues(*pose)
    shape = bd.import_step(str(files / f"{sha}.step")).moved(bd.Location(t))
    with tempfile.TemporaryDirectory(dir=scratch or into, prefix=".pac-") as d:
        part = Path(d) / "part.step"
        bd.export_step(shape, str(part), timestamp=STAMP)
        n = itertools.count(1)          # the kernel goes on counting these from one file to the next
        part.write_bytes(re.sub(rb"(NEXT_ASSEMBLY_USAGE_OCCURRENCE\(')\d+'", lambda m: m[1] + str(next(n)).encode() + b"'", part.read_bytes()))
        found = geom.digest(part)
        try:
            geom.load_step(part)
        except ValueError:
            pass                        # it is said in the report, like of any part
        part.replace(out)
        if found in geom._FAULTS:
            said = Path(d) / "note.json"
            said.write_text(json.dumps({"sha256": found, "fault": geom._FAULTS[found]}), encoding="utf-8")
            said.replace(note)
    return out, found


def package(folder: Path, root: Path, data: dict, places: dict, scratch: Path | None = None) -> None:
    """Write the draft down as a package in `root`."""
    parts, stands = {}, {}
    for i, (n, (sha, pose)) in enumerate(places.items(), 1):
        there, found = place(folder / "files", folder / "placed", sha, pose, scratch)
        name = f"{i:03d}_{n}.step"
        shutil.copyfile(there, root / name)
        parts[n] = {"file": name, "sha256": found} | data["parts"][n]
        stands[n] = (sha, found)
    said = data.get("not_drawn")
    if isinstance(said, dict) and isinstance(said.get("parts"), dict):          # the page knows a part by the file that was sent; here it is one where it stands
        data = data | {"not_drawn": said | {"parts": {n: stands[n][1] if n in stands and stands[n][0] == sha else sha for n, sha in said["parts"].items()}}}
    (root / "assembly.json").write_bytes((json.dumps(data | {"parts": parts}, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def check(folder: Path, draft: dict, scratch: Path | None = None) -> dict:
    """pac.check/1 of one step. `scratch`: where what is only needed meanwhile goes, for whoever ends this process to clear away. PackageError: the description contradicts itself in a way the table did not see."""
    from .engine import run_checks
    from .package import NOT_SAID, load
    from .report import build_report, run_info
    step, lacks = draft["step"], [m for m in draft["missing"] if m["need"] == "fit"]

    def packed(root: Path, data: dict, widest: bool = False):
        root.mkdir()
        holes = [h if h["fit"] else h | (_widest_fit(data, h, draft["widths"].get(h["id"], [])) if widest else {"fit": "loose"}) | {"purpose": NOT_SAID} for h in data["holes"]]
        package(folder, root, data | {"holes": holes}, draft["places"], scratch)
        return load(root)
    with tempfile.TemporaryDirectory(dir=scratch or folder, prefix=".in-") as d:
        pkg = packed(Path(d) / "package", draft["data"])
        unsaid = frozenset(h["id"] for h in draft["data"]["holes"] if not h["fit"])
        items = run_checks(pkg, step, unsaid)
        if lacks:
            inserts = {s.id for s in pkg.steps if s.action == "insert"}         # whether a hole grips it is not known
            items = _without_fits([i for i in items if i.check != "held" or i.step not in inserts], lacks, lambda: run_checks(packed(Path(d) / "wide", draft["data"], widest=True), step, unsaid))
        items = _with_what_is_there(items)
        ways = []
        guessed = {a for s in draft["guessed_ways"] for a in draft["actions"][s]}
        if any(i.check == "path" and i.failure in SHUT and i.step in guessed for i in items):
            a = next(s for s in draft["data"]["steps"] if s["id"] in guessed and ("path" in s or "axis" in s))
            items, ways = _other_ways(pkg, items, guessed, (a.get("path") or a["axis"])["dir"],
                                      [(way, lambda k=k, data=data: packed(Path(d) / f"way{k}", data, widest=bool(lacks))) for k, (way, data) in enumerate(draft["others"])])
        report = build_report(pkg, items, step, run_info("serve"))
        assembly = json.loads((pkg.root / "assembly.json").read_bytes())
    inputs = _who_relies(draft, report)
    return {"report": report, "assembly": assembly, "inputs": inputs, "other_ways": ways}


def whole(root: Path, out: Path, at: Path, known: Path | None = None) -> dict:
    """The report of a package, as `pac check <root>` writes it, kept under its id like that one. `at` says meanwhile which step it is at.
    `known`: see `check_assembly`."""
    from .engine import check_assembly
    from .report import plan_rows
    from .store import write
    rows: list[str] = []

    def tell(pkg, s) -> None:
        rows[:] = rows or [r["id"] for r in plan_rows(pkg, [])]
        if (step := pkg.plan_step(s.id)) in rows:
            try:
                write(at, json.dumps({"at": rows.index(step) + 1, "of": len(rows)}).encode())
            except OSError:
                pass                # only for whoever is waiting; on Windows somebody may be reading it
    check_assembly(root, out_dir=out, images=False, via="serve", tell=tell, known=known)
    return json.loads((out / "report.json").read_bytes())


SHUT = ("blocked", "direction_blocked")          # nothing gets in along the way that was written; the second: the engine knows another


def _widest_fit(data: dict, hole: dict, widths: list[float]) -> dict:
    """The fit that lets the thickest pin into this hole. Which it is depends on the hole: one that presses gives way by so much, a
    thread up to the size of the screw. `widths`: of the pin where it is in the hole."""
    from .package import FIT_DEFAULTS, HEAT_SET, parse_dim
    rules = FIT_DEFAULTS | HEAT_SET | data.get("fit_rules", {})
    fit = max(("tight", "self_tap", "heat_set"), key=lambda f: rules[f"{f}_max_interference"])
    pin = next(s["part"] for s in data["steps"] if hole["id"] in s.get("through", []))
    wide = parse_dim(hole["diameter"], "").value
    said = data["standard_parts"].get(data["parts"][pin].get("spec"), {}).get("diameter")
    sizes = [(parse_dim(x, "").hi, x) for x in ([said] if said else []) + widths]
    thick, size = max((x for x in sizes if THREAD_CORE * x[0] <= wide), key=lambda x: x[0], default=(0.0, None))
    if thick + THREAD_OVER - wide > rules[f"{fit}_max_interference"]:
        return {"fit": "thread", "diameter": size}
    return {"fit": fit}


WITHOUT_FIT = {"pin", "holes", "head", "tool", "sight", "print_fit"}         # what a fit has no part in


def _with_what_is_there(items: list) -> list:
    """Whether a part stays in is asked of the finished whole. What is on the table may not be all of it, and what is
    still to come may well hold a part that comes off now."""
    from .core import FAIL, unchecked
    return [unchecked(i.id, i.step, i.title, "要等整套装完才能判：后面装的件可能会挡住它、固定它。" + i.summary, i.depends_on) if i.check == "held" and i.status == FAIL else i for i in items]


def _without_fits(items: list, lacks: list[dict], widest) -> list:
    """What is left of the answers while nobody has said how tight some holes are meant to be. They were worked out with holes
    that give way to nothing. What is clear then is clear with any fit; what is in the way counts only when it still is in holes that
    give way as far as any (`widest`)."""
    from .core import FAIL, unchecked
    why = "、".join(dict.fromkeys(m["text"] for m in lacks))
    wide, out = None, []
    for i in items:
        if i.check in ("path", "final_clear") and i.status == FAIL:
            wide = wide or {j.id: j for j in widest()}
            keep = wide[i.id].status == FAIL
            i = wide[i.id] if keep else i
        else:
            keep = i.check in WITHOUT_FIT or i.check in ("path", "final_clear")
        out.append(i if keep else unchecked(i.id, i.step, i.title, f"{why}，这一条靠它", i.depends_on))
    return out


def _other_ways(pkg, items: list, guessed: set[str], first: list[float], others: list[tuple[list[float], object]]) -> tuple[list, list[dict]]:
    """`guessed`: the actions whose way was, which was `first`. The way in was a guess and something is in it. That says nothing about the part when it goes in from somewhere else."""
    from .core import FAIL, PASS, UNCHECKED, unchecked
    from .route import stuck
    # where it ends up it is in something: then no way helps
    home = any(i.check == "final_clear" and i.status == FAIL or i.check == "path" and i.details.get("final_position_clear") is False for i in items if i.step in guessed)
    until, ways, tried, left = time.monotonic() + OTHERS_LIMIT, [], 0, 0
    for way, packed in others if not home else []:
        if time.monotonic() > until:
            left = len(others) - tried
            break
        tried += 1
        try:
            found = _way_in(packed(), guessed)
        except ValueError:
            continue
        if found.status == PASS:
            ways.append({"dir": way, "text": found.summary})
            break
    if not ways:        # the engine looked for one itself, along the axes and the faces of the part
        ways = [{"dir": i.details["clear_dir"], "text": "直着放，一路和到位后都不碰"} for i in items if i.failure == "direction_blocked" and i.step in guessed]
    late = f"（还有 {left} 个没来得及试）" if left else ""
    out = []
    for i in items:
        if i.check == "path" and i.failure in SHUT and i.step in guessed:
            shut = stuck(pkg, i.details["blocked_by"]) if i.failure == "direction_blocked" else i.summary
            if ways:
                i = unchecked(i.id, i.step, i.title, f"从猜的方向进不去（{shut}），{_arrow(first, ways[0]['dir'])}可以。换成那个方向再查一次", i.depends_on)
            elif not home:      # a few straight lines are not all the ways there are
                i = unchecked(i.id, i.step, i.title, f"装入方向是猜的，试过的 {tried + 1} 个方向都进不去，不等于没有别的路{late}。从猜的方向：{i.summary}", i.depends_on)
        out.append(i)
    if ways:            # what was judged along the way that is no good
        out = [unchecked(i.id, i.step, i.title, "要按能进去的方向再查", i.depends_on) if i.step in guessed and i.check in ("passage", "entry", "tool") and i.status != UNCHECKED else i for i in out]
    return out, ways


def _way_in(pkg, actions: set[str]):
    """The one item of these actions that says whether the part gets in."""
    from . import checks, route
    from .core import guarded
    from .locating import Session
    s = next(s for s in pkg.steps if s.id in actions and s.action in ("place", "join", "insert"))
    if s.action == "insert":
        ctx = Session(pkg).ctx(s)
        return guarded("way.path", s.id, "", [], lambda: checks._path_item(pkg, ctx, "way.path", "", [s.part, *s.raw.get("with", []), *ctx.installed]))
    return guarded("way.path", s.id, "", [], lambda: route._path_item(route.Route(pkg, s), "way.path", "", [], trial=True))


def _arrow(first: list[float], way: list[float]) -> str:
    """Another way in, in words: by how far it is from the one that was guessed. The page draws it."""
    turned = math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(first, way)) / math.hypot(*first) / math.hypot(*way)))))
    return "反过来进" if turned > 179 else f"转 {turned:.0f}° 从另一边进"


_LAST: dict = {}         # the arm that was looked at last: getting it ready takes longer than many a motion


def move(folder: Path, draft: dict, scratch: Path) -> dict:
    """pac.motion-report/1 of one motion."""
    from . import moves
    from .joints import Linkage
    from .package import load
    key = canonical([draft["data"], draft["places"]])
    if _LAST.get("key") != key:
        if "root" in _LAST:
            shutil.rmtree(_LAST["root"], ignore_errors=True)
        _LAST.clear()
        root = _LAST["root"] = Path(tempfile.mkdtemp(dir=scratch, prefix=".in-"))         # before anything can go wrong: the next one clears it away
        package(folder, root, draft["data"], draft["places"], scratch)
        pkg = load(root)
        _LAST.update(pkg=pkg, clear=moves.Clear(pkg, Linkage(pkg.joints, pkg.parts), moves.min_gap(pkg)), key=key)
    return moves.check(_LAST["pkg"], draft["motion"], patience=draft["patience"], prepared=_LAST["clear"])


def bundle(folder: Path, draft: dict, scratch: Path | None = None) -> bytes:
    """The whole package as a .zip. It is read once, so that nothing is handed out that `pac check` refuses."""
    from .package import load
    with tempfile.TemporaryDirectory(dir=scratch or folder, prefix=".in-") as d:
        root = Path(d) / "package"
        root.mkdir()
        package(folder, root, draft["data"], draft["places"], scratch)
        load(root)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(root.iterdir()):
                z.writestr(zipfile.ZipInfo(f"package/{p.name}", (2000, 1, 1, 0, 0, 0)), p.read_bytes(), zipfile.ZIP_DEFLATED)
        return out.getvalue()


def _who_relies(draft: dict, report: dict) -> list[dict]:
    """Every input with the items that rely on it, by what the items say they depend on. Rather one too many."""
    step_of = {a: s for s, actions in draft["actions"].items() for a in actions}
    asked = {i["id"]: (i["step"], set(i["depends_on"])) for i in report["items"]}
    out = []
    for x in draft["inputs"]:
        kind, rest = x["ref"].split(".", 1)
        items = []
        for id_, (at, refs) in asked.items():
            before = any(r.startswith("before.") for r in refs)
            if kind == "instances":
                n, field = next((n, rest[len(n) + 1:]) for n in sorted(draft["places"], key=len, reverse=True) if rest.startswith(n + "."))
                hit = f"parts.{n}" in refs or field.startswith("size") and f"standard_parts.{draft['data']['parts'][n].get('spec')}" in refs
            else:
                s = next(s for s in sorted(draft["actions"], key=len, reverse=True) if rest.startswith(s + "."))
                what = rest[len(s) + 1:]
                if what.startswith("fits."):
                    hit = f"holes.{x['hole']}" in refs
                elif step_of[at] == s:
                    hit = True
                else:                   # an earlier one decides what is there and whether it is held
                    hit = before and not what.startswith("way") or any(r.startswith("steps.") and step_of.get(r[6:]) == s for r in refs)
            if hit:
                items.append(id_)
        out.append({k: v for k, v in x.items() if k != "hole"} | {"items": items})
    return out
