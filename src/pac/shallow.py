"""An overlap too shallow to call: printed faces are a little off from how they are drawn, so nobody can tell from the
model whether these two parts really meet.

How deep it is: how far the part that goes in has to give way, as a whole and all along its way, for it to be clear of
everything. A slot that is too narrow is not shallow: whichever way the part gives, it meets the other wall.
"""
from __future__ import annotations

import math
from typing import Callable

from .evidence import BASIS_ZH, ENGINE
from .package import Package

SURFACE_TOL = 0.2       # mm: how far a printed face may be from where it is drawn
FINE = 0.01             # mm: how deep it is, to this resolution
HALVES = 4             # how often a smaller step is tried when a big one meets something
SIDES = 24              # directions tried around the way


def limit(pkg: Package, pairs: list[tuple[str, str]]) -> float:
    """How shallow an overlap has to be: what both faces may be off together. 0 when one pair is metal on metal, or drawn roughly."""
    def off(name: str) -> float:
        return SURFACE_TOL if pkg.parts[name].kind == "printed" else 0.0
    if any(pkg.parts[n].model != "exact" for pair in pairs for n in pair):
        return 0.0
    return min((off(a) + off(b) for a, b in pairs), default=0.0)


def depth(most: float, clear: Callable[[float, float, float], bool]) -> tuple[float, str] | None:
    """(how far it has to give way, "side" or "back"); None when `most` is not enough on any way. `clear(x, y, z)`: whether
    nothing is met with the moving part shifted so, its way running towards -Z."""
    best = None
    ways = [("side", math.cos(2 * math.pi * k / SIDES), math.sin(2 * math.pi * k / SIDES), 0.0) for k in range(SIDES)] + [("back", 0.0, 0.0, 1.0)]
    for name, x, y, z in ways if most > 0 else []:
        # in a slot with little room there is another wall behind: too far is as bad as not far enough
        start = best[0] - FINE if best else most
        tries = [t for t in (start / 2 ** k for k in range(HALVES)) if t > 0]
        high = next((t for t in tries if clear(x * t, y * t, z * t)), None)
        if high is None:
            continue
        low = 0.0
        while high - low > FINE:
            mid = (low + high) / 2
            low, high = (low, mid) if clear(x * mid, y * mid, z * mid) else (mid, high)
        best = high, name
    return best


def text(pkg: Package, pairs: list[tuple[str, str]], got: tuple[float, str], most: float) -> str:
    who = "、".join(f"{pkg.parts[a].label} 和 {pkg.parts[b].label}" for a, b in pairs)
    printed = [pkg.parts[n].label for n in dict.fromkeys(n for p in pairs for n in p) if pkg.parts[n].kind == "printed"]
    return (f"很挤，要看实物。按画的尺寸 {who} 重叠，{'往旁边让' if got[1] == 'side' else '退回'} {got[0]:.2f} mm 就不碰；"
            f"打印的面每面可能差 {SURFACE_TOL:g} mm（{BASIS_ZH[ENGINE['shallow.SURFACE_TOL'][2]]}），{most:.2f} mm 以内分不清。量一下 {'、'.join(printed)} 的这一处")


def details(pairs: list[tuple[str, str]], got: tuple[float, str], most: float) -> dict:
    return {"pairs": [list(p) for p in pairs], "depth_mm": round(got[0], 3), "gives": got[1], "limit_mm": round(most, 3), "basis": ENGINE["shallow.SURFACE_TOL"][2]}
