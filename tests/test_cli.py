from pathlib import Path

from pac.cli import main

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "walle_step14"


def test_cli_exit_codes(tmp_path, capsys):
    assert main(["check", str(BASE), "--step", "14a", "--out", str(tmp_path), "--no-images"]) == 2
    assert main(["check", str(BASE), "--step", "14b", "--out", str(tmp_path), "--no-images"]) == 1
    assert main(["check", str(tmp_path / "nothing"), "--no-images"]) == 3
    assert "不通过" in capsys.readouterr().out
