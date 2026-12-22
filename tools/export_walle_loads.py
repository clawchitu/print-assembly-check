"""What the parts of the right arm v1.1 weigh and where its wires run, for the exam of torque and wires.

Read-only use of walle, as tools/export_walle_motion.py: the commit is unpacked into a temporary folder and imported from there.

    python tools/export_walle_loads.py <walle folder> <commit> tests/motion/walle_arm_v11.loads.json

The weights are those the CAD code reckons with (`mass_of` of arm_v2_check.py: servos by their data sheet, steel by volume, prints at
three quarters of solid), and so are the torques and the lengths of the wires this engine is held against. The engine has no part in them.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


def main(walle: str, commit: str, out: str) -> None:
    with tempfile.TemporaryDirectory(prefix="walle-") as tmp:
        tarfile.open(fileobj=io.BytesIO(subprocess.run(["git", "-C", walle, "archive", commit, "cad"], check=True, capture_output=True).stdout)).extractall(tmp, filter="data")
        sys.dont_write_bytecode = True
        sys.path[:0] = [f"{tmp}/cad/stage2", f"{tmp}/cad/stage1", f"{tmp}/cad"]
        import arm_v2 as V
        import arm_v2_check as C
        import numpy as np
        drawn = (0.0, 0.0, 0.0, 30.0)
        parts = {n.replace("-", "m"): round(C.mass_of(n, r, s), 4) for rows in V.groups(drawn, True).values() for n, r, s in rows}
        A, load = V.A, 100.0

        def rows(p, wires):
            g = V.groups(p, False)
            o = [(k, C.mass_of(n, r, s), np.array(tuple(s.center()))) for k in "UFH" for n, r, s in g[k]]
            for k, w in V.wires(p).items() if wires else ():
                if k != "board_shoulder":
                    w = np.array(w)
                    o += [("W", m, c) for m, c in zip(np.linalg.norm(np.diff(w, axis=0), axis=1) * C.WIRE_G_MM, (w[1:] + w[:-1]) / 2)]
            return o

        def held(wires):            # as `torques` of arm_v2_check.py, with and without the wires; the gripper open 30 as drawn
            level, ul = (90.0, 90.0, 0.0, 30.0), A.ap.upper_len
            r, gy = rows(level, wires), A.grasp_point(*level)[1]
            sh = (sum(m * c[1] for k, m, c in r if k != "W" or c[1] > 0) + load * gy) / 1e4
            el = (sum(m * (c[1] - ul) for k, m, c in r if k in "FH" or (k == "W" and c[1] > ul)) + load * (gy - ul)) / 1e4
            side = (0.0, 0.0, 60.0, 30.0)
            wx = (A.frames(*side[:3])[1] * V.Pos(V.L.uf, 0, -A.ap.fore_len)).position.X
            wr = abs(sum(m * (c[0] - wx) for k, m, c in rows(side, wires) if k == "H") + load * (A.grasp_point(*side)[0] - wx)) / 1e4
            return {"shoulder": round(sh, 4), "elbow": round(el, 4), "wrist": round(wr, 4)}
        lengths = {}
        for th in range(0, 171, 10):
            for k, w in V.wires((float(th), float(th), 0.0, 30.0)).items():
                lengths.setdefault(k, []).append(round(V.path_len(w), 3))
        Path(out).write_text(json.dumps({
            "what": "Weights (g), wires (mm) and torques (kg cm, 100 g in the hand) as the CAD code of the arm has them, by tools/export_walle_loads.py", "walle_commit": commit,
            "mass_g": parts, "grasp": [round(v, 6) for v in A.grasp_point(*drawn)], "torque": {"parts": held(False), "with_wires": held(True)},
            "wire_drawn": [[round(v, 3) for v in p] for p in V.wires(drawn)["shoulder_elbow"]], "wire_lengths": {k: [min(v), max(v)] for k, v in lengths.items()},
            "wire_g_mm": C.WIRE_G_MM}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
