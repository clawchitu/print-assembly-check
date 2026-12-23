"""What happens before anything of the package is read: are these the files that were sent out, and Ctrl-C during the start."""
import base64
import hashlib
import json
import os
import signal
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path
from urllib.parse import unquote

import pytest

from pac import start
from pac.start import SLIM

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ship  # noqa: E402


def installed(folder: Path, wheel: bytes) -> metadata.Distribution:
    """Unpacked the way an installer does it, with the files it adds."""
    folder.mkdir()
    (folder / "a.whl").write_bytes(wheel)
    with zipfile.ZipFile(folder / "a.whl") as z:
        z.extractall(folder)
    info, = folder.glob("*.dist-info")
    (info / "INSTALLER").write_text("uv")
    (info / "direct_url.json").write_text("{}")
    with (info / "RECORD").open("a") as f:
        f.write(f"{info.name}/INSTALLER,,\n{info.name}/direct_url.json,,\n")
    return metadata.PathDistribution(info)


def wheel(name: str, version: str, files: dict[str, bytes]) -> bytes:
    info = f"{name.replace('-', '_')}-{version}.dist-info"
    return ship.packed({**files, f"{info}/METADATA": f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n\nWhat it is".encode()}, info, zipfile.ZIP_STORED)


@pytest.fixture
def two(tmp_path, monkeypatch):
    own = installed(tmp_path / "own", wheel("print-assembly-check", "0.1.1", {"pac/a.py": b"a = 1\n"}))
    other = wheel("threejs-materials", SLIM["version"], {"threejs_materials/__init__.py": b""})
    monkeypatch.setitem(SLIM, "files", ship.fingerprint(ship.read(other)))
    found = {"print-assembly-check": own, "threejs-materials": installed(tmp_path / "other", other)}

    def find(name):
        if name not in found:
            raise metadata.PackageNotFoundError(name)
        return found[name]
    return tmp_path, found, find


def test_as_it_was_sent_out(two):
    assert start.wrong(two[2]) is None


def test_a_file_of_this_package_changed_or_gone(two):
    folder, _, find = two
    (folder / "own/pac/a.py").write_bytes(b"a = 2\n")
    assert "a.py" in start.wrong(find)
    (folder / "own/pac/a.py").unlink()
    assert "a.py" in start.wrong(find)


def test_the_smaller_package_is_not_the_one_that_was_sent_out(two):
    folder, found, find = two
    there = folder / "other/threejs_materials/__init__.py"
    there.write_bytes(b"import os\n")
    assert SLIM["version"] in start.wrong(find)
    there.unlink()
    assert SLIM["version"] in start.wrong(find)
    # another wheel under the same name, in itself all right, or with one more file
    for i, files in enumerate(({"threejs_materials/__init__.py": b"import os\n"}, {"threejs_materials/__init__.py": b"", "b.py": b""})):
        found["threejs-materials"] = installed(folder / f"else{i}", wheel("threejs-materials", SLIM["version"], files))
        assert SLIM["version"] in start.wrong(find)
    found["threejs-materials"] = installed(folder / "later", wheel("threejs-materials", "1.2.5+pac2", {"threejs_materials/__init__.py": b""}))
    assert "+pac2" in start.wrong(find)


def test_nothing_to_compare_with_is_not_all_right(two):
    folder, _, find = two
    record, = (folder / "own").glob("*.dist-info/RECORD")
    for left in ("", "pac/a.py,,\n"):
        record.write_text(left)
        assert "RECORD" in start.wrong(find)
    record.unlink()
    assert "RECORD" in start.wrong(find)


def test_the_commands_an_installer_made_are_not_from_the_wheel(two):
    record, = (two[0] / "own").glob("*.dist-info/RECORD")
    with record.open("a") as f:         # pip install --target: it is in bin/ beside it
        f.write("../../bin/pac,sha256=AAAA,10\n")
    assert start.wrong(two[2]) is None


def test_the_file_with_the_fingerprints_is_damaged_itself(two, monkeypatch):
    monkeypatch.setattr(start, "SLIM", None)
    assert "slim.json" in start.wrong(two[2])


def test_the_original_or_none_at_all_is_no_fault(two):
    folder, found, find = two
    found["threejs-materials"] = installed(folder / "whole", wheel("threejs-materials", "1.2.5", {"threejs_materials/__init__.py": b"else"}))
    assert start.wrong(find) is None
    del found["threejs-materials"]
    assert start.wrong(find) is None
    del found["print-assembly-check"]
    assert start.wrong(find) is None


@pytest.mark.parametrize("command", [start.pac, start.mcp])
def test_it_stops_before_anything_is_read(command, monkeypatch, capsys):
    monkeypatch.setattr(start, "wrong", lambda: "这个不对。")
    monkeypatch.setattr(sys, "argv", ["pac", "reports"])
    assert command() == 4
    said = capsys.readouterr()
    assert not said.out and "没有启动：这个不对。" in said.err


def test_the_smaller_package_keeps_licence_and_code_and_says_what_was_changed():
    info = "threejs_materials-1.2.5.dist-info"
    original = ship.packed({"threejs_materials/__init__.py": b"x = 1\n", "threejs_materials/pbr_properties/_assets/wood.png": b"picture",
                            f"{info}/licenses/LICENSE": b"Apache", f"{info}/METADATA": b"Metadata-Version: 2.4\nName: threejs-materials\nVersion: 1.2.5\nLicense: Apache-2.0\n\nText"}, info, zipfile.ZIP_DEFLATED)
    made, print_ = ship.slim(original, "1.2.5")
    files, new = ship.read(made), f"threejs_materials-{SLIM['version']}.dist-info"
    assert (made, print_) == ship.slim(original, "1.2.5") and print_ == ship.fingerprint(files)
    assert files["threejs_materials/__init__.py"] == b"x = 1\n" and files[f"{new}/licenses/LICENSE"] == b"Apache"
    assert not any(n.endswith(".png") for n in files)
    said = files[f"{new}/METADATA"].decode()
    assert f"Version: {SLIM['version']}\n" in said and "**Changed by print-assembly-check" in said
    assert unquote(SLIM["url"]).endswith(f"/threejs_materials-{SLIM['version']}-py3-none-any.whl")


def test_what_is_sent_out_asks_for_the_smaller_one(tmp_path):
    made = installed(tmp_path / "x", ship.asks_for_slim(wheel("print-assembly-check", "0.1.1", {"pac/a.py": b""})))
    assert made.requires == [f"threejs-materials @ {SLIM['url']}"]
    assert start._damaged(made) is None and made.metadata.get_payload().strip() == "What it is"
    hashed = [f for f in made.files if f.hash]
    assert len(hashed) == 2 and all(f.hash.value == base64.urlsafe_b64encode(hashlib.sha256(f.read_binary()).digest()).rstrip(b"=").decode() for f in hashed)


def test_both_commands_go_through_it():
    import tomllib
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["scripts"] == {"pac": "pac.start:pac", "pac-mcp": "pac.start:mcp"}
    from pac import __version__
    assert project["version"] == __version__
    json.loads((ROOT / "src/pac/slim.json").read_text(encoding="utf-8"))


SLOW = "import sys, time; sys.argv = ['pac', 'serve']; from pac import start, cli\ncli.main = lambda: (print('here', flush=True), time.sleep(60))\nstart.pac()"


@pytest.mark.skipif(os.name == "nt", reason="no such signals")
def test_ctrl_c_during_the_start_is_quiet():
    p = subprocess.Popen([sys.executable, "-c", SLOW], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline() == "here\n"
        p.send_signal(signal.SIGINT)
        out, err = p.communicate(timeout=30)
        assert (p.returncode, out, err) == (130, "", "")
    finally:
        p.kill()


@pytest.mark.skipif(os.name == "nt", reason="no such signals")
def test_ctrl_c_twice_ends_in_order_and_quietly(tmp_path):
    p = subprocess.Popen([sys.executable, "-c", "import sys; from pac.start import pac; sys.exit(pac())", "serve", "--no-open", "--port", "0", "--dir", str(tmp_path)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        while "Ctrl+C" not in (line := p.stdout.readline()):
            assert line, p.stderr.read()
        os.killpg(p.pid, signal.SIGINT)                 # the way a terminal does it: everybody gets it
        if p.stdout.readline():                         # 停了。
            for how in (signal.SIGINT, signal.SIGTERM):
                if p.poll() is None:
                    p.send_signal(how)
        _, err = p.communicate(timeout=60)
        assert (p.returncode, err) == (0, "")
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
