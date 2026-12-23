"""A written package as the table a person would have laid out on the assembly page: the parts in some other place in their own files, and brought
back by their poses. For comparing the two; not a test itself.

    uv run python tests/laid_out.py fixtures/walle_step14 > fixtures/walle_step14/table.json       the table of the sample, nothing moved
    uv run python tests/laid_out.py --compare fixtures/walle_arm_new [14c ...]                      every action, laid out and written
"""
import json
import math
import random
import sys
import tempfile
import time
from pathlib import Path

import build123d as bd

from pac import geom, onestep
from pac.engine import run_checks, select_steps
from pac.features import features
from pac.package import load
from pac.report import build_report
from pac.table import Table, _dot, _off, placed, turned


def laid_out(package: Path, folder: Path | None, seed: int = 1, only: set | None = None) -> tuple[dict, dict]:
    """(pac.table/1, {fingerprint: pac.part/1}). `folder`: where the parts go after they were moved; None leaves them alone."""
    pkg, rnd = load(package), random.Random(seed)
    called = {n: n.replace("#", ".") for n in pkg.parts}
    rows, parts, found = {}, {}, {}
    for n, p in pkg.parts.items():
        file, pose = package / p.file, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
        if folder is not None:
            there = bd.Location(tuple(rnd.uniform(-80, 80) for _ in range(3)), tuple(rnd.uniform(-180, 180) for _ in range(3)))
            t = there.wrapped.Transformation()
            pose = [t.Value(i, k) for i in (1, 2, 3) for k in (1, 2, 3, 4)]
            file = folder / f"{called[n]}.step"
            bd.export_step(bd.import_step(str(package / p.file)).moved(there.inverse()), str(file), timestamp=onestep.STAMP)
        sha = geom.digest(file)
        found[n] = features(file)
        parts[sha] = {"usable": True, "features": found[n]}
        rows[n] = {"id": called[n], "file": sha, "pose": pose, "label": p.label, "kind": p.kind} | ({"model": p.model} if p.model != "exact" else {}) | (
            {"spec": p.spec} if p.spec else {})

    def rounds(n: str, kind: str, point, d):
        """The features of a part that lie on a line of the package, with their ends along it."""
        pose = rows[n]["pose"]
        for f in found[n]["features"]:
            if f["kind"] == kind and abs(abs(_dot(turned(pose, f["axis"]["dir"]), d)) - 1) < 1e-6:
                a, b = (placed(pose, e["at"]) for e in f["ends"])
                if _off(a, point, d) < 0.06:
                    yield f, *sorted((_dot(a, d), _dot(b, d)))

    def ref(h) -> str:
        if not h.modelled:
            back = bd.Location(_trsf(rows[h.part]["pose"])).inverse()
            mine = rows[h.part].setdefault("holes", [])
            id_ = h.id.replace("/", "-").replace("#", ".")
            if id_ not in [m["id"] for m in mine]:
                a, b = ((back * bd.Pos(*p)).position for p in (h.start, h.end))
                mine.append({"id": id_, "from": list(a), "to": list(b), "diameter": _dim(h.diameter), "fit": h.fit, "label": h.label})
            return f"{called[h.part]}/{id_}"
        size = math.dist(h.start, h.end)
        d = [(q - p) / size for p, q in zip(h.start, h.end)]
        lo, hi = _dot(h.start, d), _dot(h.end, d)
        best = max(rounds(h.part, "hole", h.start, d), key=lambda r: (min(hi, r[2]) - max(lo, r[1]), -abs(r[0]["drawn_diameter"] - h.diameter.value)))
        return f"{called[h.part]}/{best[0]['id']}"
    steps = []
    for s in pkg.steps:
        raw = dict(s.raw)
        out = {"id": s.id.replace("#", "."), "action": s.action}
        for k in ("title", "in", "sub", "secured_by", "tool", "removal_tool", "plug", "port"):
            if k in raw:
                out[k] = raw[k]
        for k in ("installed", "located_by", "with"):
            if k in raw:
                out[k] = [called[n] for n in raw[k]]
        for k in ("part", "to"):
            if raw.get(k):
                out[k] = called[raw[k]]
        if "path" in raw:
            out["way"] = raw["path"]
        if s.aligned_by:
            out["aligned_by"] = s.aligned_by
        if s.action == "hold":
            out["for_holes"] = [ref(pkg.holes[h]) for h in raw["for_holes"]]
        if s.action == "insert":
            point, d = raw["axis"]["point"], raw["axis"]["dir"]
            size = math.hypot(*d)
            d = [v / size for v in d]
            out["way"] = {"dir": d, "approach_mm": raw.get("approach_mm", 20.0)}
            dia = pkg.spec_dim(pkg.standard, pkg.parts[s.part].spec, "diameter", "")
            out["shaft"] = min(rounds(s.part, "shaft", point, d), key=lambda r: (round(abs(r[0]["drawn_diameter"] - (dia.value if dia else 0)), 2), r[1] - r[2]))[0]["id"]
            out["fits"] = {ref(h): {"fit": h.fit, "diameter": _dim(h.diameter)} for h in (pkg.holes[x] for x in raw["through"]) if h.modelled}
            for h in (pkg.holes[x] for x in raw["through"]):
                ref(h)
        steps.append(out)
    data = pkg.data
    table = {"schema": "pac.table/1", "name": data["name"], "instances": list(rows.values()), "steps": steps} | {
        k: data[k] for k in ("tools", "standard_parts", "fit_rules", "rules") if k in data}
    return table, parts


def _trsf(pose):
    from OCP.gp import gp_Trsf
    t = gp_Trsf()
    t.SetValues(*pose)
    return t


def _dim(d) -> dict:
    return {"value": d.value, "source": d.source} | ({"range": list(d.range)} if d.range else {})


def shape_of(report: dict, action: str) -> dict:
    """What was found out about an action, without the words: they name the holes, which the two call differently."""
    def numbers(rows):
        got = (r.get("value", r.get("range")) for r in rows)
        return sorted(str([round(float(x), 2) + 0.0 for x in (v if isinstance(v, list) else [v] if v is not None else [])]) for v in got)
    return {i["check"]: (i["status"], i["category"], sorted(n.replace("#", ".") for n in i["where"]["parts"]) if i["where"] else None, len(i["where"]["holes"]) if i["where"] else None,
                         str(numbers(i["measurements"])), str(numbers(i["limits"])), sorted(s["key"] for s in i["suggestions"])) for i in report["items"] if i["step"].replace("#", ".") == action}


def held_later(whole: dict, one: dict) -> tuple[dict, dict]:
    """Of an action that was looked at alone: what keeps the part is put in by a later one, so it may be left open there, and nothing else."""
    if whole.get("held", [None])[0] == "pass" and one.get("held", [None])[0] == "unchecked":
        whole, one = ({k: v for k, v in x.items() if k != "held"} for x in (whole, one))
    return whole, one


def compare(package: Path, only: list[str]) -> int:
    whole = load(package)
    print("written ...", flush=True)
    said = build_report(whole, run_checks(whole), None)
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        for n in ("files", "placed", "parts"):
            (folder / n).mkdir()
        raw, parts = laid_out(package, folder / "parts")
        for p in (folder / "parts").iterdir():
            p.rename(folder / "files" / f"{geom.digest(p)}.step")
        table, bad, items, worst, asked = Table(raw, parts), 0, 0, 0.0, []
        for s in select_steps(whole, None):
            id_ = s.id.replace("#", ".")
            if only and s.id not in only:
                continue
            draft = table.package(id_)
            if draft.missing and all(m["need"] == "fit" and f["suggest"] for m in draft.missing for f in draft.holes if (f["instance"], f["feature"]) == (m["instance"], m["feature"])):
                # a wider place of a hole that the written package names once: the table asks about it, and here takes what it suggests
                asked.append(id_)
                raw["steps"] = [s | {"fits": s["fits"] | {f"{f['instance']}/{f['feature']}": f["suggest"]["fit"] for f in draft.holes if f["fit"] is None}} if s["id"] == id_ else s for s in raw["steps"]]
                table = Table(raw, parts)
                draft = table.package(id_)
            if draft.missing:
                print(id_, "MISSING", draft.missing)
                bad += 1
                continue
            t = time.monotonic()
            got = onestep.check(folder, table.task(id_))["report"]
            worst = max(worst, time.monotonic() - t)
            a, b = shape_of(said, id_), shape_of(got, id_)
            a = {k: v for k, v in a.items() if not k.startswith(("mesh", "float", "stackup"))}
            a, b = held_later(a, b)
            items += len(a)
            for k in a.keys() | b.keys():
                if a.get(k) != b.get(k):
                    bad += 1
                    print(id_, k, "\n  written ", a.get(k), "\n  laid out", b.get(k), flush=True)
        print(f"{items} items, {bad} differ, slowest {worst:.1f} s; asked about a wider place of a hole: {' '.join(asked) or 'none'}")
    return bad


if __name__ == "__main__":
    if sys.argv[1] == "--compare":
        sys.exit(compare(Path(sys.argv[2]), sys.argv[3:]) > 0)
    print(json.dumps(laid_out(Path(sys.argv[1]), None)[0], ensure_ascii=False, indent=1))
