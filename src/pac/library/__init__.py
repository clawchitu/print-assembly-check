"""Parts that are bought by a name: one table with every size and where it was read, one STEP per part (docs/library.md).

table.json is written by hand. make.py draws the parts from it and writes step/ and files.json; nobody edits those.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from ..package import BY_VOLTAGE

HERE = Path(__file__).parent
STEPS = HERE / "step"


@dataclass(frozen=True)
class Item:
    id: str
    family: str             # screw | tapping | pin | insert | nut | bearing | servo | horn
    label: str
    kind: str
    model: str
    size: dict              # as a row of standard_parts: label, note and the sizes, each saying where it is from
    refs: dict[str, list[str]]          # {size: where it was read}; `draw`: what is only drawn
    draw: dict = field(repr=False)      # what make.py needs
    about: dict = field(default_factory=dict)       # {what: size} to be read by people. A part that is only put down is judged as it is drawn, no check holds these against it
    sha256: str = ""

    @property
    def file(self) -> Path:
        return STEPS / f"{self.id}.step"

    def part(self) -> dict:
        """As a row of `parts` in assembly.json, but for where it goes."""
        return {"file": self.file.name, "sha256": self.sha256, "kind": self.kind, "label": self.label, "model": self.model} | (
            {"spec": self.id} if self.size.keys() - {"label", "note"} else {})


def table() -> dict:
    return json.loads((HERE / "table.json").read_text("utf-8"))


def _dim(raw: dict, sources: dict[str, dict], more: str = "") -> dict:
    """Without `ref`, which a description does not know: where it was read goes into the note, and when that is one web site only."""
    one = len({urlsplit(sources[r]["url"]).hostname for r in raw["ref"]}) < 2
    note = "；".join(x for x in (more, raw.get("note", ""), "出处：" + "、".join(sources[r]["title"] for r in raw["ref"]) + ("（只有这一个网站）" if one else "")) if x)
    return {k: raw[k] for k in ("value", "source", "range") if k in raw} | {"note": note}


def _r(x: float) -> float:
    return round(x, 4)


def _items(raw: dict) -> list[Item]:
    sources, out = raw["sources"], []
    for g in raw["groups"]:
        size, head = g.get("size", {}), g.get("size", {}).get("head_height")
        if "lengths" not in g:
            volts = {k: v for k, v in size.items() if k in BY_VOLTAGE}
            said = {k: _dim(v, sources) for k, v in size.items() if k not in volts} | {k: {u: _dim(x, sources) for u, x in v.items()} for k, v in volts.items()}
            about = g.get("about", {})
            refs = {k: v["ref"] for k, v in (size | about).items() if k not in volts} | {f"{k}.{u}": x["ref"] for k, v in volts.items() for u, x in v.items()}
            out.append(Item(g["id"], g["family"], g["label"], g.get("kind", "standard"), g["model"], {"label": g["label"], "note": g["note"]} | said, refs | {"draw": g["draw_ref"]},
                            g["draw"], {k: _dim(v, sources) for k, v in about.items()}))
            continue
        for name, (lo, hi) in g["lengths"].items():
            n = float(name)
            length = {"value": n, "source": g.get("length_source", "drawing"), "ref": g["length_ref"]} | ({"range": [lo, hi]} if lo is not None else {})
            more = ""
            if head:                    # `length` of a screw is said with its head
                length |= {"value": _r(n + head["value"])} | ({"range": [_r(lo + head["range"][0]), _r(hi + head["range"][1])]} if lo is not None else {}) | {"ref": list(dict.fromkeys(g["length_ref"] + head["ref"]))}
                more = f"连头：头下面长 {name}，头高 {head['value']:g}"
            dims = {k: _dim(v, sources) for k, v in size.items()} | {"length": _dim(length, sources, more)}
            label = g["label"].replace("{l}", name)
            out.append(Item(f"{g['id']}x{name}", g["family"], label, "standard", g["model"], {"label": label, "note": g["note"]} | dims,
                            {k: v["ref"] for k, v in size.items()} | {"length": length["ref"], "draw": g["draw_ref"]}, g["draw"] | {"length": n}))
    return out


@cache
def items() -> dict[str, Item]:
    found = json.loads((HERE / "files.json").read_text("utf-8"))
    return {i.id: Item(**{**i.__dict__, "sha256": found[i.id]}) for i in _items(table())}
