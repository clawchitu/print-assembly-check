"""The pictures of the site are drawn as the engine draws them: no face is left out without a word."""
import json
import struct
import sys
from pathlib import Path

import build123d as bd
import numpy as np
import pytest

from pac import bands
from test_bands import countersunk, undrawn  # noqa: F401  (a fixture)

sys.path.append(str(Path(__file__).parent.parent / "web" / "tools"))
from export_meshes import write_glb  # noqa: E402


def volume(glb: bytes) -> float:
    """Of what the triangles go round; a missing face makes another one."""
    n, = struct.unpack_from("<I", glb, 12)
    doc, blob = json.loads(glb[20:20 + n]), glb[28 + n:]
    pos, idx = (np.frombuffer(blob, t, count=a["count"] * w, offset=doc["bufferViews"][a["bufferView"]].get("byteOffset", 0)) for a, t, w in zip(doc["accessors"], ("<f4", "<u4"), (3, 1)))
    t = pos.reshape(-1, 3).astype(float)[idx.reshape(-1, 3)]
    return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6)


def test_a_face_the_kernel_does_not_draw_is_drawn_or_said(tmp_path, undrawn, monkeypatch):  # noqa: F811
    part, step, out = countersunk((30, 20, 10)), tmp_path / "a.step", tmp_path / "a.glb"
    bd.export_step(part, str(step))
    write_glb(step, out)
    assert volume(out.read_bytes()) == pytest.approx(part.volume, rel=2e-3)
    monkeypatch.setattr(bands, "draw", lambda *a: (None, False))
    with pytest.raises(ValueError, match="画不出来"):
        write_glb(step, tmp_path / "b.glb")
    assert not (tmp_path / "b.glb").exists()
