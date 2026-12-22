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
WINDOW = 40             # radii: no further than this from the middle at a time, so that small parts can be looked at finely
FINE = (6, 12, 24)      # cubes to a radius, one after the other
UNSURE: list[float] = []  # neither shown to stay nor seen to get out: too much to work out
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
        skin = np.concatenate(faces) if faces else np.zeros((0, 3, 3))
        if len(skin):               # past all of the walls it is out, however near that is
            self.lo, self.hi = np.maximum(self.lo, skin.min(axis=(0, 1))), np.minimum(self.hi, skin.max(axis=(0, 1)))
        self.skin = _near(skin, self.lo, self.hi)
        self.trees: dict[tuple, cKDTree | None] = {}

    def tree(self, apart: float, lo: np.ndarray, hi: np.ndarray) -> cKDTree | None:
        """Corners of the triangles in this box, cut up until none has a side longer than this."""
        key = (apart, *lo, *hi)
        if key not in self.trees:
            todo, points, many = _near(self.skin, lo, hi), [], 0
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
                todo = _near(np.concatenate([np.stack([a, mid, c], axis=1), np.stack([mid, b, c], axis=1)]), lo, hi)
            points = np.concatenate(points) if points else np.zeros((0, 3))
            self.trees[key] = cKDTree(points) if len(points) else None
        return self.trees[key]

    def closed(self, middle, radius: float, per: int, strict: bool = True) -> list[float] | None:
        """How far the ball can go along x, y and z at most; None when it gets out, UNSURE when neither was shown.
        Not `strict`: only through cubes whose middle it fits in, so None means that it most likely gets out."""
        cube = radius / per
        slop = cube * math.sqrt(3) / 2 + SKIN
        if not self.sure or strict and slop >= radius:
            return UNSURE
        middle = np.array(middle, dtype=float)
        if ((middle <= self.lo) | (middle >= self.hi)).any():
            return None
        half = min(WINDOW * radius, (ROOM ** (1 / 3) / 2 - 6) * cube)
        lo, hi = np.maximum(self.lo, middle - half), np.minimum(self.hi, middle + half)
        if (tree := self.tree(3 * cube, lo, hi)) is None:
            return UNSURE
        low = np.floor((lo - middle) / cube).astype(np.int64) - 2
        size = np.ceil((hi - middle) / cube).astype(np.int64) + 3 - low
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
            if ((at < self.lo + cube) | (at > self.hi - cube)).any():
                return None
            if many > CUBES or ((at < lo + cube) | (at > hi - cube)).any():
                return UNSURE
            if len(line):
                far = np.maximum(far, np.abs(line).max(axis=0))
        return [float(x) for x in (far + 0.5) * cube]


def _near(t: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    return t[((t.max(axis=1) >= lo - SKIN) & (t.min(axis=1) <= hi + SKIN)).all(axis=1)]


def stays(walls: Walls, middle, radius: float) -> list[float] | None:
    """`closed`, coarse first; no closer look where it is wide open."""
    for per in FINE:
        if far := walls.closed(middle, radius, per):
            return far
        if not walls.closed(middle, radius, per, strict=False):
            return None             # it gets out, or there is too much to look at already
    return None


def way_out(walls: Walls, middle, radius: float) -> float | None:
    """About how thick a ball just fits through the way out; None when there is no telling."""
    low, high = radius, radius * 1.5
    if not walls.closed(middle, high, FINE[0]) or walls.closed(middle, low, FINE[1]) is not None:
        return None             # as open as that, or not open at all: then it was the play of the walls that left it in doubt
    while high - low > 0.01 * radius:
        mid = (low + high) / 2
        got = walls.closed(middle, mid, FINE[1])
        if got is UNSURE:
            return None
        low, high = (mid, high) if got is None else (low, mid)
    return 2 * high - high / FINE[1] * math.sqrt(3) / 2 - SKIN


def blur(radius: float) -> float:
    """How far off `way_out` may be for a ball about this big."""
    return radius / FINE[1] * math.sqrt(3) / 2 + SKIN + 0.02 * radius
