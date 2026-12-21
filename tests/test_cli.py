import os
import subprocess
import sys
from pathlib import Path

import pytest
from synth import build, hole, plate

from pac.cli import main

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "walle_step14"


def test_cli_exit_codes(tmp_path, capsys):
    assert main(["check", str(BASE), "--step", "14a", "--out", str(tmp_path), "--no-images"]) == 2
    assert main(["check", str(BASE), "--step", "14b", "--out", str(tmp_path), "--no-images"]) == 1
    assert main(["check", str(tmp_path / "nothing"), "--no-images"]) == 3
    assert "不通过" in capsys.readouterr().out


@pytest.mark.parametrize("encoding", ["utf-8", "gbk", "latin-1"])
def test_exit_code_does_not_depend_on_the_terminal_encoding(tmp_path, encoding):
    root = build(tmp_path / "pkg", {"top": plate(7, 10), "low": plate(0, 3)},
                 [hole("a", "top", 10, 7), hole("b", "low", 3, 0)])
    p = subprocess.run([sys.executable, "-m", "pac.cli", "check", str(root), "--no-images"],
                       capture_output=True, env={**os.environ, "PYTHONIOENCODING": encoding})
    assert p.returncode == 2 and p.stdout


@pytest.mark.parametrize("args", [["check", "x", "--stp", "9"], ["check"], [], ["chek", "x"]])
def test_wrong_arguments_do_not_look_like_a_result(args, capsys):
    with pytest.raises(SystemExit) as e:
        main(args)
    assert e.value.code == 3


def test_unknown_user_folder_is_bad_input(tmp_path, capsys):
    assert main(["check", "~nobody_here/pkg"]) == main(["check", str(BASE), "--out", "~nobody_here/x"]) == 3


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs folder permissions")
def test_locked_package_is_bad_input(tmp_path, capsys):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg").chmod(0)
    try:
        assert main(["check", str(tmp_path / "pkg")]) == 3
    finally:
        (tmp_path / "pkg").chmod(0o700)


def test_crash_has_an_exit_code_of_its_own(monkeypatch, capsys):
    monkeypatch.setattr("pac.cli.check_assembly", lambda *a, **k: 1 / 0)
    assert main(["check", str(BASE)]) == 4
