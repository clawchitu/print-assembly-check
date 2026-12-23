"""What `pac` and `pac-mcp` do before anything else of the package is read.

An installer checks what it gets from PyPI, but not a wheel that it got from an address (uv says nothing, not even when the
address ends with #sha256=…). So what came that way is looked at here, before any of its code runs:
- this package: every file still has the fingerprint its wheel gave it. The wheel says that itself, so this finds a file that
  is damaged, not a wheel that somebody made; whoever wants to know that compares the fingerprint of the wheel;
- the smaller threejs-materials (tools/ship.py): its files are the ones that slim.json in here names."""
from __future__ import annotations

import base64
import csv
import hashlib
import json
import os
import signal
import sys
from importlib import metadata
from pathlib import Path

try:
    SLIM = json.loads(Path(__file__).with_name("slim.json").read_text(encoding="utf-8"))
except (OSError, ValueError):       # damaged too: wrong() says so
    SLIM = None
MADE_LATER = {"RECORD", "INSTALLER", "REQUESTED", "direct_url.json", "uv_cache.json"}      # by who installs it, in the .dist-info


def fingerprint(files: dict[str, bytes]) -> str:
    """Of what is in a wheel, whatever folder it is put in."""
    return hashlib.sha256("".join(f"{name} {hashlib.sha256(data).hexdigest()}\n" for name, data in sorted(files.items())).encode()).hexdigest()


def _damaged(dist: metadata.Distribution) -> str | None:
    rows = [row for row in csv.reader((dist.read_text("RECORD") or "").splitlines()) if len(row) == 3 and row[1]]       # not dist.files: that leaves out what is missing
    if not rows:
        return "RECORD"
    for name, given, _ in rows:
        if name.startswith(".."):           # not from the wheel: the commands an installer makes, and not always where it says
            continue
        how, _, value = given.partition("=")
        try:
            found = hashlib.new(how, Path(dist.locate_file(name)).read_bytes()).digest()
        except OSError:
            return name
        if base64.urlsafe_b64encode(found).rstrip(b"=").decode() != value:
            return name
    return None


def _slim(dist: metadata.Distribution) -> dict[str, bytes]:
    """The files that were in the wheel. One that is missing is left out: that gives another fingerprint."""
    return {f.as_posix(): p.read_bytes() for f in dist.files or []
            if f.suffix != ".pyc" and not (f.parent.name.endswith(".dist-info") and f.name in MADE_LATER) and (p := Path(f.locate())).is_file()}


def wrong(find=metadata.distribution) -> str | None:
    """What is not as it should be, for the one at the terminal."""
    try:
        own = find("print-assembly-check")
    except metadata.PackageNotFoundError:       # run from its files, not installed
        return None
    if damaged := _damaged(own):
        return f"检查程序的文件不对（{damaged}），可能没下完整，也可能被改过。"
    if SLIM is None:
        return "检查程序的文件不对（slim.json），可能没下完整，也可能被改过。"
    try:
        materials = find(SLIM["name"])
    except metadata.PackageNotFoundError:       # the import says so
        return None
    if "+pac" in materials.version and (materials.version != SLIM["version"] or fingerprint(_slim(materials)) != SLIM["files"]):
        return f"{SLIM['name']} {materials.version} 和发布时的不一样，可能没下完整，也可能被改过。"
    return None


def _checked() -> bool:
    if what := wrong():
        print(f"没有启动：{what}\n先运行 uv cache clean，再贴一次网页上那一行。还这样就别用，到这里说一声：\n"
              "  https://github.com/clawchitu/print-assembly-check/issues", file=sys.stderr)
    return not what


def _leave(signum, frame) -> None:
    os._exit(130)           # at once: raised in the middle of an import it would come out as another error, with a page of text


def pac() -> int:
    if sys.argv[1:2] == ["serve"]:          # seconds of imports; serve.run takes over when it is ready to stop in order
        signal.signal(signal.SIGINT, _leave)
    if not _checked():
        return 4
    from .cli import main
    return main()


def mcp() -> int | None:
    if not _checked():
        return 4
    from .mcp_server import main
    return main()
