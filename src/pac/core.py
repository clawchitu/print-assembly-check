"""Results: every check returns pass / fail / unchecked; missing input is never a pass."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .package import Package

PASS, FAIL, UNCHECKED = "pass", "fail", "unchecked"
STATUS_ZH = {PASS: "通过", FAIL: "不通过", UNCHECKED: "未查"}


@dataclass
class Item:
    id: str
    step: str
    title: str
    status: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"id": self.id, "step": self.step, "title": self.title, "status": self.status,
                "status_zh": STATUS_ZH[self.status], "summary": self.summary,
                "depends_on": self.depends_on, "details": self.details}


def unchecked(id_: str, step: str, title: str, why: str, deps: list[str]) -> Item:
    return Item(id_, step, title, UNCHECKED, f"未查：{why}", {"reason": why}, deps)


def guarded(sess: "Session", id_: str, step: str, title: str, deps: list[str], fn) -> Item:
    """Run one check; a geometry-kernel error makes that check unchecked instead of losing the report."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        return unchecked(id_, step, title, f"几何运算出错（{type(exc).__name__}：{exc}）", deps)


def _bad_parts(pkg: Package, names: list[str]) -> list[str]:
    return [f"{n}：{pkg.parts[n].problem}" for n in names if not pkg.parts[n].usable]
