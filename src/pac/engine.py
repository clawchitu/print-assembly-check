"""Run every check for the selected steps."""
from __future__ import annotations

import re

from .checks import check_insert, check_place
from .core import FAIL, PASS, UNCHECKED, Item
from .locating import Session, check_hold
from .package import Package


def select_steps(pkg: Package, step: str | None):
    """`step` None = every step; "14" = 14, 14a, 14b ...; "14c" = exactly that step."""
    steps = [s for s in pkg.steps if s.action != "state"]
    if step is None:
        return steps
    # "14" also selects 14a, 14b ...; "1" must not select 14a
    pref = [s for s in steps if s.id == step or
            (step[-1:].isdigit() and re.fullmatch(re.escape(step) + "[A-Za-z]+", s.id))]
    if not pref:
        known = ", ".join(s.id for s in steps)
        raise ValueError(f"没有第 {step} 步（有：{known}）")
    return pref


def run_checks(pkg: Package, step: str | None = None) -> list[Item]:
    sess = Session(pkg)
    items: list[Item] = []
    for s in select_steps(pkg, step):
        if s.action == "place":
            items += check_place(sess, s)
        elif s.action == "hold":
            items += check_hold(sess, s)
        elif s.action == "insert":
            items += check_insert(sess, s)
    return items


def overall(items: list[Item]) -> str:
    st = {i.status for i in items}
    if FAIL in st:
        return FAIL
    if UNCHECKED in st or not items:
        return UNCHECKED
    return PASS
