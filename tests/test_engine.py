from pathlib import Path

import pytest

from pac.engine import select_steps
from pac.package import load

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "walle_step14"


def test_step_filter():
    pkg = load(BASE)
    assert [s.id for s in select_steps(pkg, "14")] == ["14a", "14b", "14c"]
    assert [s.id for s in select_steps(pkg, "14c")] == ["14c"]
    with pytest.raises(ValueError):
        select_steps(pkg, "15")
    with pytest.raises(ValueError):
        select_steps(pkg, "1")
