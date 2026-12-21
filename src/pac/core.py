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

    @property
    def check(self) -> str:
        """Kind of check: the last part of the id."""
        return self.id.rsplit(".", 1)[1]

    @property
    def reason(self) -> str | None:
        """Why it is unchecked; None for an item that was."""
        return self.details.get("reason") or self.summary.removeprefix("未查：") if self.status == UNCHECKED else None


def unchecked(id_: str, step: str, title: str, why: str, deps: list[str]) -> Item:
    return Item(id_, step, title, UNCHECKED, f"未查：{why}", {"reason": why}, deps)


def guarded(id_: str, step: str, title: str, deps: list[str], fn) -> Item:
    """Run one check; a geometry-kernel error makes that check unchecked instead of losing the report."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        return unchecked(id_, step, title, f"几何运算出错（{type(exc).__name__}：{exc}）", deps)


def _bad_parts(pkg: Package, names: list[str]) -> list[str]:
    return [f"{n}：{pkg.parts[n].problem}" for n in names if not pkg.parts[n].usable]
