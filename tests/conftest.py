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
