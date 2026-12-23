"""Make what people download, from the wheel `uv build --wheel` made.

    python tools/ship.py dist                 dist/*.whl then asks for the smaller threejs-materials at its own address
    python tools/ship.py slim <folder>        write that smaller one into the folder

build123d imports threejs-materials, and nearly all of its 90 MB are pictures of surfaces, which nothing here draws. The smaller one is the
same code without them. Its licence stays in, its METADATA says what was changed (Apache-2.0, section 4b), and its version
ends with +pac1, so that nobody takes it for the original. It is made from the wheel uv.lock names, comes out the same byte
for byte every time, and src/pac/slim.json has its fingerprints: `pac` compares them when it starts (src/pac/start.py).
What is once at that address never changes. Another one gets another name."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
import time
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pac.start import SLIM, fingerprint  # noqa: E402 - needs nothing that has to be installed

PICTURES = "threejs_materials/pbr_properties/_assets/"
NOTE = """
> **Changed by print-assembly-check (https://github.com/clawchitu/print-assembly-check):** the pictures under
> `threejs_materials/pbr_properties/_assets` are taken out; the code is not touched. The original, by its own authors:
> https://github.com/bernhard-42/threejs-materials, version {version}, Apache-2.0.
"""


def read(wheel: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(wheel)) as z:
        return {i.filename: z.read(i) for i in z.infolist() if not i.is_dir() and not i.filename.endswith(".dist-info/RECORD")}


def packed(files: dict[str, bytes], info: str, how: int) -> bytes:
    def digest(data: bytes) -> str:
        return base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    record = "".join(f"{name},sha256={digest(data)},{len(data)}\n" for name, data in files.items()) + f"{info}/RECORD,,\n"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in {**files, f"{info}/RECORD": record.encode()}.items():
            i = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            i.create_system, i.external_attr = 3, 0o100644 << 16        # the same on every computer
            z.writestr(i, data, how)
    return out.getvalue()


def slim(original: bytes, version: str) -> tuple[bytes, str]:
    """The smaller wheel and the fingerprint of its files."""
    old, new = f"threejs_materials-{version}.dist-info", f"threejs_materials-{SLIM['version']}.dist-info"
    files = {name.replace(old, new, 1): data for name, data in read(original).items() if not name.startswith(PICTURES)}
    head, body = files[f"{new}/METADATA"].decode("utf-8").split("\n\n", 1)
    assert head.count(f"\nVersion: {version}\n") == 1
    head = head.replace(f"\nVersion: {version}\n", f"\nVersion: {SLIM['version']}\n")
    files[f"{new}/METADATA"] = f"{head}\n\n{NOTE.format(version=version)}\n{body}".encode()
    return packed(files, new, zipfile.ZIP_STORED), fingerprint(files)     # not deflated: that differs from one zlib to the next


def asks_for_slim(wheel: bytes) -> bytes:
    files = read(wheel)
    name, = (n for n in files if n.endswith(".dist-info/METADATA"))
    head, body = files[name].decode("utf-8").split("\n\n", 1)
    assert SLIM["name"] not in head, "it asks for it already"
    files[name] = f"{head}\nRequires-Dist: {SLIM['name']} @ {SLIM['url']}\n\n{body}".encode()
    return packed(files, name.rpartition("/")[0], zipfile.ZIP_DEFLATED)


def get(url: str) -> bytes:
    for left in (3, 2, 1, 0):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "print-assembly-check"}), timeout=120) as r:
                return r.read()
        except OSError:
            if not left:
                raise
            time.sleep(10)


def main(what: str, folder: str = "") -> None:
    if what == "slim":
        lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
        package, = (p for p in lock["package"] if p["name"] == SLIM["name"])
        original = get(package["wheels"][0]["url"])
        assert f"sha256:{hashlib.sha256(original).hexdigest()}" == package["wheels"][0]["hash"], "not the wheel of uv.lock"
        made, files = slim(original, package["version"])
        sha = hashlib.sha256(made).hexdigest()
        (Path(folder) / unquote(SLIM["url"].rpartition("/")[2])).write_bytes(made)
        print(json.dumps({"sha256": sha, "files": files, "bytes": len(made)}))
        if (sha, files) != (SLIM["sha256"], SLIM["files"]):
            raise SystemExit("not the one src/pac/slim.json has")
        return
    there = hashlib.sha256(get(SLIM["url"])).hexdigest()
    if there != SLIM["sha256"]:
        raise SystemExit(f"{SLIM['url']} has {there}, src/pac/slim.json says {SLIM['sha256']}")
    wheel, = Path(what).glob("*.whl")
    wheel.write_bytes(asks_for_slim(wheel.read_bytes()))
    print(wheel.name, hashlib.sha256(wheel.read_bytes()).hexdigest())


if __name__ == "__main__":
    main(*sys.argv[1:])
