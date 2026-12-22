"""Section drawings for insert steps: one cut along the pin axis and one cut across every hole layer."""
from __future__ import annotations

import logging
import warnings
from pathlib import Path

import build123d as bd

from . import geom
from .names import called
from .package import Package, Step
from .text import one_line, reason

PALETTE = ["#c9a227", "#4c72b0", "#55a868", "#8172b2", "#64b5cd", "#937860", "#da8bc3", "#8c8c8c", "#ccb974"]
PIN_COLOR = "#c44e52"
CLASH_COLOR = "#000000"
FIT_ZH = {"tight": "紧", "slip": "滑", "loose": "松", "self_tap": "自攻", "thread": "螺纹", "heat_set": "热熔"}


def _setup_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.sans-serif"] = ["PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "WenQuanYi Zen Hei",
                                       "Arial Unicode MS", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    return plt


def _lighter(color: str, by: float) -> tuple[float, ...]:
    rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c + (1 - c) * by for c in rgb)


def _text(label: str, most: int = 28) -> str:
    """A label as matplotlib should show it: one line, no formula, not left out for a leading "_"."""
    s = one_line(label)
    s = s if len(s) <= most else s[:most - 1] + "…"
    return (" " + s if s.startswith("_") else s).replace("$", r"\$")


def _section_polys(shape: bd.Shape, cut: bd.Face, proj):
    """Triangles of the cut face, projected to 2D with `proj(Vector) -> (u, v)`."""
    sec = shape & cut
    tris = []
    for f in sec.faces() if sec else []:
        verts, idx = f.tessellate(0.005, 0.2)
        pts = [proj(v) for v in verts]
        tris += [[pts[a], pts[b], pts[c]] for a, b, c in idx]
    return tris


def render_sections(pkg: Package, step: str | None, out: Path) -> tuple[list[Path], list[str]]:
    """Draw every insert step: (files written, what could not be drawn). A step that cannot be drawn does
    not take the others with it."""
    from .engine import select_steps
    files, problems = [], []
    for s in select_steps(pkg, step):
        if s.action != "insert":
            continue
        path = out / s.picture
        if path.exists():           # our own old pictures are gone by now
            problems.append(f"第 {s.id} 步的图没画：文件夹里已经有别的 {path.name}，不覆盖")
            continue
        missing = [n for n in [s.part, *pkg.installed_before(s.id)] if not pkg.parts[n].usable]
        if missing:
            problems.append(f"第 {s.id} 步的图缺 {'、'.join(pkg.parts[n].label for n in dict.fromkeys(missing))}")
        if s.part in missing:
            continue
        try:
            _draw(pkg, s, path, list(dict.fromkeys(missing)))
            files.append(path)
        except Exception as exc:  # noqa: BLE001 - a failed drawing only loses the picture, never a check result
            problems.append(f"第 {s.id} 步的图没画出来：{reason(exc, out, pkg.root)}")
    return files, problems


def _draw(pkg: Package, s: Step, path: Path, missing: list[str]) -> None:
    from .context import StepContext
    from .engine import MADE_BY
    plt = _setup_matplotlib()
    from matplotlib.collections import PolyCollection
    from matplotlib.patches import Circle

    ctx = StepContext(pkg, s)
    me = called(pkg, s)
    names = [n for n in ctx.installed + [ctx.moving] if pkg.parts[n].usable]
    # opaque: with transparency the edges of the triangles show through
    colors = {n: _lighter(PALETTE[i % len(PALETTE)], 0.25 + 0.3 * (i // len(PALETTE) % 3)) for i, n in enumerate(names)}
    colors[ctx.moving] = _lighter(PIN_COLOR, 0.05)
    # where the pin at home and a part are in the same place; the give of a tight bore is not shown
    clash, notes = [], [f"图里缺 {_text(pkg.parts[n].label)}（文件用不了）" for n in missing]
    for n in names:
        vol, box = geom.common_volume(ctx.obstacle(n), ctx.pin) if n != ctx.moving else (0.0, None)
        if vol > 0:         # said in words too: the cuts may miss it
            clash.append(ctx.obstacle(n) & ctx.pin)
            notes.append(f"{me}和 {_text(pkg.parts[n].label)} 重叠，在 {box.min.Z:.1f}～{box.max.Z:.1f} mm")
    pb = ctx.pin_box
    zs = [z for h in ctx.through for z in ctx.hole_local(h)[1]]
    z_lo, z_hi = min(pb.min.Z, min(zs)) - 6, max(pb.max.Z, max(zs)) + 4
    layers = ctx.through
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        plt.close("all")            # a drawing that failed halfway leaves its figure behind
        fig = plt.figure(figsize=(4.2 + 2.6 * len(layers), 6.2 + 0.24 * min(len(notes), 4)), dpi=130)
        gs = fig.add_gridspec(2, 1 + len(layers), height_ratios=[1, 1], width_ratios=[1.6] + [1] * len(layers))
        ax = fig.add_subplot(gs[:, 0])
        # wide enough to see the walls of the widest hole
        w = max([7.0] + [1.2 * h.diameter.value for h in layers])
        cut = bd.Face.make_rect(2 * w, z_hi - z_lo, bd.Plane(origin=(0, 0, (z_lo + z_hi) / 2), x_dir=(1, 0, 0),
                                                                 z_dir=(0, -1, 0)))
        for n in names:
            tris = _section_polys(ctx.local(n), cut, lambda v: (v.X, v.Z))
            if tris:
                ax.add_collection(PolyCollection(tris, facecolors=colors[n], edgecolors=colors[n], linewidths=0.3,
                                                 label=_text(pkg.parts[n].label)))
        hits = [t for c in clash for t in _section_polys(c, cut, lambda v: (v.X, v.Z))]
        if clash:           # in the legend even when this cut misses it
            ax.add_collection(PolyCollection(hits, facecolors=CLASH_COLOR, edgecolors=CLASH_COLOR, linewidths=0.6,
                                             label=f"{me}和别的件重叠：装不进去"))
        for h in layers:
            (_, _), zz = ctx.hole_local(h)
            m = ctx.matches.get(h.id)
            fit = FIT_ZH.get(h.fit, h.fit) if m and m.found else "没找到" if m else "没查"
            ax.annotate(f"{_text(h.label)} Φ{h.diameter.value:g} {fit}", xy=(w * 0.98, (zz[0] + zz[1]) / 2), ha="right",
                        va="center", fontsize=8, color="#222")
            if m and m.found and m.offset and m.offset > 0.05:
                ax.annotate(f"偏 {m.offset:.2f}", xy=(-w * 0.98, (zz[0] + zz[1]) / 2), ha="left", va="center",
                            fontsize=8, color=PIN_COLOR)
        ax.axvline(0, color="#444", lw=0.6, ls="--")
        ax.annotate("", xy=(0, pb.max.Z + 0.5), xytext=(0, pb.max.Z + 3.5),
                    arrowprops=dict(arrowstyle="->", color=PIN_COLOR, lw=1.5))
        ax.set_xlim(-w, w)
        ax.set_ylim(z_lo, z_hi)
        ax.set_aspect("equal")
        ax.set_title(f"沿{me}的轴线剖开", fontsize=10)
        ax.set_xlabel("x (mm，局部)")
        ax.set_ylabel(f"沿{me}的轴线 (mm，0 = 入口面，往里为负)")
        ax.legend(loc="lower left", fontsize=6, framealpha=0.8)
        for i, h in enumerate(layers):
            (_, _), zz = ctx.hole_local(h)
            zc = (zz[0] + zz[1]) / 2
            r = max(4.0, 0.9 * h.diameter.value)
            cut2 = bd.Face.make_rect(2 * r, 2 * r, bd.Plane(origin=(0, 0, zc), x_dir=(1, 0, 0), z_dir=(0, 0, 1)))
            for row, with_pin in ((0, False), (1, True)):
                a2 = fig.add_subplot(gs[row, 1 + i])
                for n in names:
                    if n == ctx.moving and not with_pin:
                        continue
                    tris = _section_polys(ctx.local(n), cut2, lambda v: (v.X, v.Y))
                    if tris:
                        a2.add_collection(PolyCollection(tris, facecolors=colors[n], edgecolors=colors[n], linewidths=0.3))
                hits = [t for c in clash for t in _section_polys(c, cut2, lambda v: (v.X, v.Y))] if with_pin else []
                if hits:
                    a2.add_collection(PolyCollection(hits, facecolors=CLASH_COLOR, edgecolors=CLASH_COLOR, linewidths=0.6))
                a2.add_patch(Circle((0, 0), h.diameter.value / 2, fill=False, ls="--", lw=0.8, color="#222"))
                a2.plot([0], [0], "+", color="#222", ms=6)
                a2.set_xlim(-r, r)
                a2.set_ylim(-r, r)
                a2.set_aspect("equal")
                a2.tick_params(labelsize=6)
                title = f"{_text(h.label, 14)}（入口下 {-zc:.2f}）放{me}前" if row == 0 else f"装上{me}以后"
                a2.set_title(title, fontsize=8)
        fig.suptitle(f"{_text(pkg.name, 40)}｜装{_text(pkg.parts[s.part].label, 30)}，逐层剖面（虚线 = 说明写的孔）", fontsize=10)
        more = f"；另有 {len(notes) - 4} 处，见报告" if len(notes) > 4 else ""
        if notes:
            fig.text(0.5, 0.01, "\n".join(notes[:4]) + more, ha="center", va="bottom", fontsize=9, color="#b00020")
        fig.tight_layout(rect=(0, 0.24 * (min(len(notes), 4) + 0.5) / fig.get_figheight() if notes else 0, 1, 1))
        fig.savefig(path, metadata={"Software": MADE_BY})
        plt.close(fig)
