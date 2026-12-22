"""Whether a ball can get out of the space it is in, on any way at all, turning corners too.

The space is cut into small cubes. Where every point of a cube is nearer to a wall than the radius of the ball, the middle
of the ball cannot be in it. When the cubes that are left round the ball do not lead out, the ball stays, and so does any
part it was drawn in. Everything is rounded the other way: "closed" is a proof, "open" is only that none was found.
"""
from __future__ import annotations

import math
from itertools import product

import build123d as bd
import numpy as np
from scipy.spatial import cKDTree

from . import geom

SKIN = 0.02             # mm: how far the triangles may be from the real wall
MARGIN = 30.0           # mm: walls are looked at so far round the part; whoever gets there counts as out
CUBES = 600_000         # cubes looked at before giving up
ROOM = 300_000_000      # cubes there may be in all
FINE = (6, 12, 24)      # cubes to a radius, one after the other
STEPS = np.array([s for s in product((-1, 0, 1), repeat=3) if any(s)])


class Walls:
    """The skin of the walls near a place, as points."""

    def __init__(self, walls: list[bd.Shape], box: geom.Corners):
        self.lo, self.hi = np.array(box[0]) - MARGIN, np.array(box[1]) + MARGIN
        self.sure = True
        faces = []
        for w in walls:
            for s in w.solids():
                got = geom.triangles(s, SKIN)
                if got is None:
                    self.sure = False
                else:
                    faces += got
        self.skin = self._near(np.concatenate(faces)) if faces else np.zeros((0, 3, 3))
        self.trees: dict[float, cKDTree | None] = {}

    def _near(self, t: np.ndarray) -> np.ndarray:
        return t[((t.max(axis=1) >= self.lo) & (t.min(axis=1) <= self.hi)).all(axis=1)]

    def tree(self, apart: float) -> cKDTree | None:
        """Corners of the triangles, cut up until none has a side longer than this."""
        if apart not in self.trees:
            todo, points, many = self.skin, [], 0
            while len(todo):
                side = np.linalg.norm(todo - np.roll(todo, -1, axis=1), axis=2)
                k = side.argmax(axis=1)
                fine = side.max(axis=1) <= apart
                points.append(todo[fine].reshape(-1, 3))
                many += len(points[-1])
                t, k = todo[~fine], k[~fine]
                if many + len(t) > 6_000_000:
                    points = []
                    break
                at = np.arange(len(t))
                a, b, c = t[at, k], t[at, (k + 1) % 3], t[at, (k + 2) % 3]
                mid = (a + b) / 2
                todo = self._near(np.concatenate([np.stack([a, mid, c], axis=1), np.stack([mid, b, c], axis=1)]))
            points = np.concatenate(points) if points else np.zeros((0, 3))
            self.trees[apart] = cKDTree(points) if len(points) else None
        return self.trees[apart]

    def closed(self, middle, radius: float, per: int, strict: bool = True) -> list[float] | None:
        """How far the ball can go along x, y and z at most; None when it was not shown to stay.
        Not `strict`: only through cubes whose middle it fits in, so None means that it most likely gets out."""
        cube = radius / per
        slop = cube * math.sqrt(3) / 2 + SKIN
        if not self.sure or slop >= radius or (tree := self.tree(3 * cube)) is None:
            return None
        middle = np.array(middle, dtype=float)
        low = np.floor((self.lo - middle) / cube).astype(np.int64) - 2
        size = np.ceil((self.hi - middle) / cube).astype(np.int64) + 3 - low
        if size.prod() > ROOM:
            return None
        seen, far, many = np.zeros(int(size.prod()), dtype=bool), np.zeros(3), 0
        row = np.array([size[1] * size[2], size[2], 1])
        line = np.zeros((1, 3), dtype=np.int64)
        seen[(-low) @ row] = True
        while len(line):
            new = np.unique(((line - low) @ row)[:, None] + (STEPS @ row)[None])
            new = new[~seen[new]]
            seen[new] = True
            many += len(new)
            new = np.stack([new // row[0], new // size[2] % size[1], new % size[2]], axis=1) + low
            line = new[tree.query(middle + new * cube, distance_upper_bound=radius)[0] + (slop if strict else 0.0) >= radius]
            at = middle + line * cube
            if many > CUBES or ((at < self.lo + cube) | (at > self.hi - cube)).any():
                return None
            if len(line):
                far = np.maximum(far, np.abs(line).max(axis=0))
        return [float(x) for x in (far + 0.5) * cube]


def stays(walls: Walls, middle, radius: float) -> list[float] | None:
    """`closed`, coarse first; no closer look where it is wide open."""
    for per in FINE:
        if far := walls.closed(middle, radius, per):
            return far
        if walls.closed(middle, radius, per, strict=False) is None:
            return None
    return None


def way_out(walls: Walls, middle, radius: float) -> float | None:
    """About how thick a ball just fits through the way out; None when it is wide open."""
    low, high = radius, radius * 1.5
    if walls.closed(middle, high, FINE[0]) is None:
        return None
    while high - low > 0.03 * radius:
        mid = (low + high) / 2
        low, high = (mid, high) if walls.closed(middle, mid, FINE[1]) is None else (low, mid)
    return 2 * high - high / FINE[1] * math.sqrt(3) / 2 - SKIN
