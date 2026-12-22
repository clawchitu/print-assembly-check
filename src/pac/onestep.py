"""One step of the assembly page, checked (docs/serve-check.md). Runs in a process of its own, see `reading.Reader`.

The draft of `table.Table` becomes a package like any other: every part in a STEP file of its own, where it stands on the table, and an
assembly.json. That package goes through the same code as `pac check <package> --step 3`.
"""
from __future__ import annotations

import hashlib
import io
import itertools
import json
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

from . import geom
from .store import write
from .text import canonical

SCHEMA = "pac.check/1"
HERE = [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0]
OTHERS_LIMIT = 30.0     # seconds spent on other ways in when the one that was guessed is no good
STAMP = "2000-01-01T00:00:00"           # in every file that is written here: the same part in the same place is the same file


def place(files: Path, into: Path, sha: str, pose: list[float]) -> tuple[Path, str]:
    """(the part where it stands on the table, the fingerprint of that file). Not moved at all: the file as it came."""
    if pose == HERE:
        return files / f"{sha}.step", sha
    name = hashlib.sha256(canonical([sha, [v + 0.0 for v in pose]])).hexdigest()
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
    with tempfile.TemporaryDirectory(dir=into, prefix=".pac-") as d:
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
        write(note, json.dumps({"sha256": found, "fault": geom._FAULTS[found]}).encode())
    return out, found


def package(folder: Path, root: Path, data: dict, places: dict) -> None:
    """Write the draft down as a package in `root`."""
    parts = {}
    for i, (n, (sha, pose)) in enumerate(places.items(), 1):
        there, found = place(folder / "files", folder / "placed", sha, pose)
        name = f"{i:03d}_{n}.step"
        shutil.copyfile(there, root / name)
        parts[n] = {"file": name, "sha256": found} | data["parts"][n]
    (root / "assembly.json").write_bytes((json.dumps(data | {"parts": parts}, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def check(folder: Path, draft: dict) -> dict:
    """pac.check/1 of one step. PackageError: the description contradicts itself in a way the table did not see."""
    from .engine import run_checks
    from .package import load
    from .report import build_report, run_info
    step, lacks = draft["step"], [m for m in draft["missing"] if m["need"] == "fit"]

    def packed(root: Path, data: dict, fit: str = "loose"):
        root.mkdir()
        holes = [h if h["fit"] else h | {"fit": fit, "purpose": NOT_SAID} for h in data["holes"]]
        package(folder, root, data | {"holes": holes}, draft["places"])
        return load(root)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".in-") as d:
        pkg = packed(Path(d) / "package", draft["data"])
        items = run_checks(pkg, step)
        if lacks:
            items = _without_fits(items, lacks, lambda: run_checks(packed(Path(d) / "wide", draft["data"], "self_tap"), step))
        ways = []
        guessed = {a for s in draft["guessed_ways"] for a in draft["actions"][s]}
        if any(i.check == "path" and i.failure == "blocked" and i.step in guessed for i in items):
            items, ways = _other_ways(items, guessed, [(way, lambda k=k, data=data: packed(Path(d) / f"way{k}", data)) for k, (way, data) in enumerate(draft["others"])])
        report = build_report(pkg, items, step, run_info("serve"))
        assembly = json.loads((pkg.root / "assembly.json").read_bytes())
    inputs = _who_relies(draft, report)
    return {"report": report, "assembly": assembly, "inputs": inputs, "other_ways": ways}


NOT_SAID = "没说要多紧，先写成过孔"
WITHOUT_FIT = {"pin", "holes", "head", "tool", "sight", "print_fit"}         # what a fit has no part in


def _without_fits(items: list, lacks: list[dict], widest) -> list:
    """What is left of the answers while nobody has said how tight some holes are meant to be. They were worked out with holes
    that give way to nothing. What is clear then is clear with any fit; what is in the way counts only when it still is in holes that
    give way as far as any (`widest`)."""
    from .core import FAIL, unchecked
    why = "没说 " + "、".join(f"{m['instance']} 的 {m['feature']}" for m in lacks) + " 要多紧"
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


def _other_ways(items: list, guessed: set[str], others: list[tuple[list[float], object]]) -> tuple[list, list[dict]]:
    """`guessed`: the actions whose way was. The way in was a guess and something is in it. That says nothing about the part when it goes in from somewhere else."""
    from .core import FAIL, PASS, UNCHECKED, unchecked
    # where it ends up it is in something: then no way helps
    home = any(i.check == "final_clear" and i.status == FAIL or i.check == "path" and i.details.get("final_position_clear") is False for i in items if i.step in guessed)
    until, ways, tried = time.monotonic() + OTHERS_LIMIT, [], 0
    for way, packed in others if not home else []:
        if time.monotonic() > until:
            break
        tried += 1
        try:
            found = _way_in(packed(), guessed)
        except ValueError:
            continue
        if found.status == PASS:
            ways.append({"dir": way, "text": found.summary})
            break
    out = []
    for i in items:
        if i.check == "path" and i.failure == "blocked" and i.step in guessed:
            if ways:
                i = unchecked(i.id, i.step, i.title, f"从猜的方向进不去（{i.summary}），从 {_arrow(ways[0]['dir'])} 方向可以。换成那个方向再查一次", i.depends_on)
            elif not home:      # a few straight lines are not all the ways there are
                i = unchecked(i.id, i.step, i.title, f"装入方向是猜的，试过的 {tried + 1} 个方向都进不去，不等于没有别的路。从猜的方向：{i.summary}", i.depends_on)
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
    return guarded("way.path", s.id, "", [], lambda: route._path_item(route.Route(pkg, s), "way.path", "", []))


def _arrow(way: list[float]) -> str:
    big = max(range(3), key=lambda i: abs(way[i]))
    if abs(way[big]) > 0.9999:
        return f"{'+' if way[big] > 0 else '−'}{'XYZ'[big]}"
    return "（" + ", ".join(f"{v:.2f}" for v in way) + "）"


def bundle(folder: Path, draft: dict) -> bytes:
    """The whole package as a .zip. It is read once, so that nothing is handed out that `pac check` refuses."""
    from .package import load
    with tempfile.TemporaryDirectory(dir=folder, prefix=".in-") as d:
        root = Path(d) / "package"
        root.mkdir()
        package(folder, root, draft["data"], draft["places"])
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
