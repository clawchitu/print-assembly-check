"""The commands in examples/README.md do what it says."""
import subprocess
import sys
from pathlib import Path

import pytest

from pac.cli import main

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "two_plates.py"


@pytest.mark.parametrize("extra,code,failed", [([], 2, "0"), (["--both-tight"], 1, "1（难装 1）")])
def test_two_plates(tmp_path, capsys, extra, code, failed):
    subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), *extra], check=True)
    assert main(["check", str(tmp_path), "--no-images"]) == code
    assert f"不通过 {failed}，未查 2" in capsys.readouterr().out
