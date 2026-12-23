"""`geom.nearest` measures between skins where it may: that says the same as the solids themselves."""
import build123d as bd
import pytest

from pac import geom


def _block(x=0.0, size=10.0):
    return bd.Pos(x, 0, 0) * bd.Box(size, size, size)


CASES = {
    "apart": (_block(), _block(12.5), 2.5),
    "touching": (_block(), _block(10.0), 0.0),
    "overlapping": (_block(), _block(6.0), 0.0),
    "one inside the other, skins far apart": (_block().solid(), _block(size=2.0).solid(), 0.0),
    "inside a hollow": (_block() - _block(size=8.0), _block(size=2.0), 3.0),
    "in the empty corner of an L": (_block() - bd.Pos(3, 3, 0) * bd.Box(6, 6, 20), bd.Pos(3, 3, 0) * bd.Box(2, 2, 2), 2.0),
    "inside, in a compound: here the kernel measures to the skin": (_block(), _block(size=2.0), 4.0),
    "a face": (_block(), _block(12.0).faces().sort_by(bd.Axis.X)[0], 2.0),
}


@pytest.mark.parametrize("swap", [False, True])
@pytest.mark.parametrize("case", CASES)
def test_nearest_says_what_the_solids_say(case, swap):
    a, b, want = CASES[case]
    a, b = (b, a) if swap else (a, b)
    d, p, q = geom.nearest(a, b)
    assert d == pytest.approx(want, abs=1e-6) and d == a.distance_to(b)
    assert (q - p).length == pytest.approx(d, abs=1e-6)
