import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from variants import VARIANTS  # noqa: E402

from pac.engine import run_checks  # noqa: E402
from pac.package import load  # noqa: E402


os.environ["PAC_HOME"] = tempfile.mkdtemp(prefix="pac-home-")        # never the reports of whoever runs the tests


@pytest.fixture(scope="session")
def results(tmp_path_factory):
    """Run step 14 once for every contrast variant: {variant: {item_id: Item}}."""
    root = tmp_path_factory.mktemp("variants")
    out = {}

    def get(name):
        if name not in out:
            pkg = load(VARIANTS[name](root / name))
            out[name] = {i.id: i for i in run_checks(pkg, "14")}
        return out[name]
    return get


# Some take as long as hundreds of others: they look at a whole arm. In the CI each of these lots has a machine of its own to begin
# on, the longest first. Those that ask for the same actions of the same arm are one lot: an action is checked once on each machine.
LONG = ("test_exam.py::test_problem[*old]", "test_exam.py::test_problem[*new]", "test_exam.py::test_whole_arm_in_one_go", "test_motion_exam.py::test_robot",
        "test_kept.py::*", "test_motion_exam.py::test_arm_alone")


def _lot(item) -> int | None:
    name = item.nodeid.rpartition("/")[2]
    return next((k for k, long in enumerate(LONG) if name.startswith((ends := long.split("*"))[0]) and name.endswith(ends[-1])), None)


def pytest_collection_modifyitems(config, items):
    """PAC_TEST_PART=2/8: only the second eighth of the tests. CI runs all of them, each on its own machine."""
    part = os.environ.get("PAC_TEST_PART")
    if part:
        k, n = map(int, part.split("/"))
        assert 1 <= k <= n
        lots = [(_lot(i), i) for i in items]
        rest = [i for lot, i in lots if lot is None]
        mine = [i for lot, i in lots if lot is not None and lot % n == k - 1] + rest[k - 1::n]
        side = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", 1))
        mine = [i for j in range(side) for i in mine[j::side]]          # each worker is given a piece of the list to begin with: the long ones first in every piece
        config.hook.pytest_deselected(items=list(set(items) - set(mine)))
        items[:] = mine


@pytest.fixture
def alone(monkeypatch):
    """Every check as it comes out by itself, also where the description and the model disagree (see `pac.odds`)."""
    monkeypatch.setattr("pac.engine.set_aside", lambda pkg, items, unsaid: items)


@pytest.fixture
def as_drawn(monkeypatch):
    """Printed faces are where they are drawn: every overlap counts (see `pac.shallow`)."""
    monkeypatch.setattr("pac.shallow.SURFACE_TOL", 0.0)
