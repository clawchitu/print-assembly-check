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


LONG = ("test_exam.py", "test_kept.py")          # some of these take as long as hundreds of others: they look at a whole arm


def pytest_collection_modifyitems(config, items):
    """PAC_TEST_PART=2/8: only the second eighth of the tests. CI runs all of them, each on its own machine."""
    part = os.environ.get("PAC_TEST_PART")
    if part:
        k, n = map(int, part.split("/"))
        assert 1 <= k <= n
        config.hook.pytest_deselected(items=[i for at, i in enumerate(items) if at % n != k - 1])
        items[:] = [i for at, i in enumerate(items) if at % n == k - 1]
        items.sort(key=lambda i: i.path.name not in LONG)           # the rest runs beside them; at the end there is nothing left to


@pytest.fixture
def alone(monkeypatch):
    """Every check as it comes out by itself, also where the description and the model disagree (see `pac.odds`)."""
    monkeypatch.setattr("pac.engine.set_aside", lambda pkg, items, unsaid: items)


@pytest.fixture
def as_drawn(monkeypatch):
    """Printed faces are where they are drawn: every overlap counts (see `pac.shallow`)."""
    monkeypatch.setattr("pac.shallow.SURFACE_TOL", 0.0)
