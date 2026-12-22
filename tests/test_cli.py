import os
import subprocess
import sys
from pathlib import Path

import pytest
from synth import build, hole, plate

from pac.cli import main
from pac.engine import TITLE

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
    assert p.returncode == 1 and p.stdout          # nothing keeps this pin in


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
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "summary.md").write_text(TITLE + "last time", encoding="utf-8")
    (tmp_path / "pkg").chmod(0)
    try:
        assert main(["check", str(tmp_path / "pkg"), "--out", str(tmp_path / "out")]) == 3
        assert not (tmp_path / "out" / "summary.md").exists()
    finally:
        (tmp_path / "pkg").chmod(0o700)


def test_crash_has_an_exit_code_of_its_own(monkeypatch, capsys):
    monkeypatch.setattr("pac.engine.check_assembly", lambda *a, **k: 1 / 0)
    assert main(["check", str(BASE)]) == 4


def test_kernel_that_does_not_load_is_not_a_failed_check(tmp_path):
    (tmp_path / "build123d.py").write_text("raise ImportError('libGL.so.1: cannot open shared object file')", encoding="utf-8")
    p = subprocess.run([sys.executable, "-m", "pac.cli", "check", str(BASE), "--no-images"], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(tmp_path)})
    assert p.returncode == 4 and "libGL" in p.stderr
