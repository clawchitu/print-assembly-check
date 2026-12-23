"""One uploaded STEP file, looked at in a process of its own: whether it can be used, what it looks like, what is on it.

A broken file can hang the geometry kernel or bring it down. It only takes this process with it, and what was asked for
gets an answer all the same.
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import signal
import struct
import sys
import threading
import time
from importlib.metadata import distributions
from pathlib import Path

from . import __version__

SCHEMA = "pac.part/1"
TOL_MM, TOL_RAD = 0.03, 0.2             # how far the triangles may be from the part: as in web/tools/export_samples.py
WORDS = {
    "no valid solids": "里面没有实体，或者不是 STEP 文件",
    "a solid is inside out": "有一个实体里外翻了（面朝里），要在 CAD 里修好再导出",
    "has surfaces that do not belong to a solid": "有不属于任何实体的面，要在 CAD 里缝成实体再导出",
    "a solid is not valid": "有一个实体是坏的，要在 CAD 里修好再导出",
    "a round corner may have been read the wrong way round": "有一个圆角可能读反了，不敢用；换个写法（比如不用扫掠的圆角）再导出",
    "a face cannot be drawn": "有一个面画不出来，要在 CAD 里修好再导出",
    "a solid runs through itself": "有一个实体自己穿过了自己，要在 CAD 里修好再导出",
    "a solid is too tangled to tell whether it runs through itself": "面挤得太密，看不出有没有自己穿过自己，不敢用",
    "cannot tell whether a solid runs through itself": "看不出有没有自己穿过自己，不敢用",
}


def engine(names: list[str]) -> str:
    """The version, and what the code and the kernel say that a result depends on: between two releases they change too."""
    here = Path(__file__).parent
    said = hashlib.sha256()
    for name in names:
        said.update((here / name).read_bytes())
    said.update(repr(sorted({(d.name, d.version) for n in ("build123d", "cadquery-ocp", "cadquery-ocp-novtk")
                             for d in distributions(name=n)})).encode())
    return f"{__version__}+{said.hexdigest()[:8]}"


ENGINE = engine(["bands.py", "features.py", "geom.py", "holes.py", "reading.py"])


def refers_to_files(data: bytes) -> bool:
    """A STEP file can have parts of it in other files, by their path on this computer."""
    return any(word in data.upper() for word in (b"DOCUMENT_FILE", b"DCMFL"))       # its long and its short name


def read(step: Path, sha: str) -> tuple[dict, bytes | None]:
    """What docs/serve.md calls a part, without its names, and its mesh. A part that cannot be used is still drawn if it can be."""
    import build123d as bd

    from .features import features
    from .text import reason
    out = {"schema": SCHEMA, "sha256": sha, "engine": ENGINE, "bytes": step.stat().st_size, "usable": False, "problem": None,
           "features": None, "mesh": None}
    if refers_to_files(step.read_bytes()):          # before the kernel sees it: it would open them, wherever they are
        return out | {"problem": "它引用了别的文件，这里只读传上来的这一个：导出时选「单个文件」，挂着的图纸和文档也去掉"}, None
    try:
        found = features(step)
        if found["sha256"] != sha:
            raise ValueError("存下来的文件被改过了")
        out |= {"usable": True, "features": found}
    except Exception as exc:  # noqa: BLE001 - whatever is wrong with it, it is this file that cannot be used
        said = reason(exc, step.parent)
        out["problem"] = WORDS.get(said, said)
    try:
        glb, out["mesh"] = mesh(bd.import_step(str(step)))
    except Exception as exc:  # noqa: BLE001
        glb = None
        if out["usable"]:
            out |= {"usable": False, "problem": f"画不出来：{reason(exc, step.parent)}"}
    return out, glb


def mesh(shape) -> tuple[bytes, dict]:
    """(a plain .glb in mm and in the part's own coordinates, which triangles belong to which face)."""
    import numpy as np

    from OCP.BRepMesh import BRepMesh_IncrementalMesh

    from .geom import triangles
    BRepMesh_IncrementalMesh(shape.wrapped, TOL_MM, False, TOL_RAD, False)      # finer round a corner than `triangles` asks for
    skin = triangles(shape, TOL_MM)
    if not skin:
        raise ValueError("有一个面画不出来")
    # corners that several faces share become one, so that the mesh is closed
    corners, at = np.unique(np.round(np.concatenate(skin).reshape(-1, 3), 5), axis=0, return_inverse=True)
    index = at.reshape(-1, 3)
    of = np.repeat(np.arange(len(skin)), [len(f) for f in skin])
    good = (index[:, 0] != index[:, 1]) & (index[:, 1] != index[:, 2]) & (index[:, 2] != index[:, 0])
    index, count = index[good], np.bincount(of[good], minlength=len(skin))
    if not len(index):
        raise ValueError("没有三角形")
    first = np.cumsum(count) - count
    pos, idx = corners.astype("<f4"), index.astype("<u4")
    blob = pos.tobytes() + idx.tobytes()
    doc = {
        "asset": {"version": "2.0", "generator": "print-assembly-check"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(pos), "type": "VEC3", "min": pos.min(0).tolist(), "max": pos.max(0).tolist()},
            {"bufferView": 1, "componentType": 5125, "count": int(idx.size), "type": "SCALAR"}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": pos.nbytes, "target": 34962},
            {"buffer": 0, "byteOffset": pos.nbytes, "byteLength": idx.nbytes, "target": 34963}],
        "buffers": [{"byteLength": len(blob)}],
    }
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    glb = (struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob)) + struct.pack("<I4s", len(text), b"JSON") + text
           + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    return glb, {"triangles": len(index), "faces": [[int(a), int(n)] for a, n in zip(first, count)]}


class Stopped(Exception):
    """Nobody waits for the answer any more."""


def _do(what: str, *args):
    if what == "part":
        return read(*args)
    from . import onestep
    try:
        return getattr(onestep, what)(*args)            # check, bundle
    except Exception as exc:  # noqa: BLE001 - a ValueError: what the page wrote does not go together. Another one is ours
        from .text import reason
        return (ValueError if isinstance(exc, ValueError) else RuntimeError)(reason(exc))


def _serve(pipe, for_checks: bool = False) -> None:
    import os
    signal.signal(signal.SIGINT, signal.SIG_IGN)        # Ctrl-C is for the one who started us; it ends us too
    signal.signal(signal.SIGTERM, signal.SIG_DFL)       # started while `pac serve` tidies up, we would ignore it too, and it waits for us
    os.dup2(2, 1)                                       # the kernel prints what it thinks of a file
    try:
        from . import features  # noqa: F401 - takes seconds: now, not when the first file is waiting
        if for_checks:
            from . import engine, onestep, report  # noqa: F401
        pipe.send("ready")
        while True:
            what, args, limit = pipe.recv()
            if hasattr(signal, "alarm"):
                signal.alarm(math.ceil(limit) + 5)      # when nobody is left to stop us; it works inside the kernel too
            pipe.send(_do(what, *args))
            if hasattr(signal, "alarm"):
                signal.alarm(0)
    except (EOFError, BrokenPipeError):
        sys.exit(0)


class Reader:
    """A process that reads files one after the other, or checks steps, and is replaced when it hangs or dies. For one thread at a time."""

    def __init__(self, for_checks: bool = False):
        self.for_checks = for_checks
        self.process = None
        self.pipe = None
        self.starting = threading.Lock()

    def start(self) -> None:
        here, there = mp.get_context("spawn").Pipe()
        process = mp.get_context("spawn").Process(target=_serve, args=(there, self.for_checks), daemon=True)
        if hasattr(signal, "pthread_sigmask"):          # Ctrl-C before it gets to where _serve ignores it: it inherits this
            before = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
        try:
            with self.starting:                         # interrupt() waits until there is something to end
                process.start()
                self.process, self.pipe = process, here
        finally:
            if hasattr(signal, "pthread_sigmask"):
                signal.pthread_sigmask(signal.SIG_SETMASK, before)
        there.close()                                   # so that its end of the pipe closes with it

    def read(self, step: Path, sha: str, limit: float) -> tuple[dict, bytes | None]:
        return self.ask("part", (step, sha), limit)

    def ask(self, what: str, args: tuple, limit: float, stop=lambda: False):
        """TimeoutError: it took longer than `limit` seconds. ChildProcessError: the kernel crashed. Stopped: `stop` said so."""
        if self.process is None or not self.process.is_alive():
            self.start()
        try:
            until = time.monotonic() + limit
            self.pipe.send((what, args, limit))
            while True:
                while not self.pipe.poll(max(0.0, min(0.1, until - time.monotonic()))):
                    if stop():
                        self.stop()
                        raise Stopped
                    if time.monotonic() >= until:
                        raise TimeoutError
                if (got := self.pipe.recv()) != "ready":
                    return got
        except (EOFError, OSError) as exc:
            self.stop()
            if isinstance(exc, TimeoutError):
                raise
            raise ChildProcessError from exc

    def interrupt(self) -> None:
        """From another thread: what is being read ends, and the thread that reads puts things in order."""
        with self.starting:
            if (process := self.process) is not None:
                process.kill()

    def stop(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.process.join()
            self.pipe.close()
            self.process = None
