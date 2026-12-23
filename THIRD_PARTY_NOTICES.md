# Third-party notices

## OpenAI community-plugins — physical-engineering (Apache-2.0)

- Source: https://github.com/openai/community-plugins, `plugins/physical-engineering/scripts/`
  (commit 7df7a417be7200bd0e25f66e8d8860f020835c3b, 2026-12-15).
- License: Apache License 2.0, full text in `LICENSES/Apache-2.0.txt`.
- What was taken and changed (each adapted function is marked "Modified:" in its docstring):

| Here | From | Change |
|---|---|---|
| `src/pac/geom.py` `digest` | `engineering.py` `digest` | none |
| `src/pac/geom.py` `common_volume` | `assembly_fit.py` `boolean_solids`, `measure_pair` | returns total common volume + bounds only; intersects solid by solid; skips the boolean when bounding boxes are disjoint; ignores volumes below 1e-4 mm³ |
| `src/pac/geom.py` `_cylinders` (`bores`, `shafts`) | `verify_geometry.py` `_cylinders` | works in a caller-given local frame; returns a small dataclass; records whether the bore is parallel to the local axis; also finds shafts; joins a wall split into arcs |
| `src/pac/geom.py` `open_bore` | idea of `verify_geometry.py` `_through_hole_match` probe | one probe per axial segment, fixed 0.005 mm inset |
| `src/pac/holes.py` `match` | replaces `verify_geometry.py` `_hole_match` | matches each declared hole by axis **and axial span**, so two coaxial bores of one part (guard + deck of the palm) are matched separately instead of being rejected as a non-unique XY position; reports a misplaced bore with its offset instead of only "no match"; the wall-area comparison is replaced by a probe of the material behind the wall (`geom.wall_missing`) |

## 小布同学 xiaobu-robot: example parts (Apache-2.0)

- Files: the STEP files, sizes and descriptions in `fixtures/walle_step14/`, `fixtures/walle_arm_old/`, `fixtures/walle_arm_new/` and `fixtures/walle_arm_v11/` (there also the head, the body, the door and a fender of the robot, in `robot/`), and the variants that `tests/variants.py` makes of them.
- Author: the xiaobu-robot project, https://github.com/clawchitu/xiaobu-robot. Exported from its CAD code (`cad/stage1/arm.py`, `cad/manual/arm_parts.py`; `cad/stage2/arm_v2.py` and `cad/stage2/robot_v2.py` for `walle_arm_v11`); the charging adapter board of the arm is drawn by `tools/export_walle_arm.py` after the pictures on its shop page.
- License: the author releases **these files in this repository** under Apache-2.0, like the code around them. That covers nothing
  else: xiaobu-robot itself has its own licenses (models and documents CC BY 4.0, code MIT).
- Servos, horns, screws and pins are simplified shapes, drawn by the same project from datasheet dimensions and measurements. None is a manufacturer's
  model; product names only say which part is meant.

## threejs-materials without its pictures (Apache-2.0)

Not in this repository, nor in its wheel. The wheel people download asks for `threejs-materials 1.2.5+pac1` at
https://assembly.haoqianglyu.com/get/, which `tools/ship.py` makes from the original.

- Source: https://github.com/bernhard-42/threejs-materials (now under github.com/build123d), version 1.2.5 on PyPI.
- License: Apache License 2.0; its text is in that wheel, as in the original.
- Changed: the pictures under `threejs_materials/pbr_properties/_assets` are taken out, the version ends with `+pac1`, and the
  METADATA says so. The code is not touched.

## Web pages: React, three.js and what they need (MIT)

Not in this repository. The pages that `npm run build` makes contain them, and so does a wheel built after it. Two files beside the pages
(`pac/site/` in the wheel), written by the build itself, say what is in them: `licenses.md` has the names, versions and full license texts of the
npm packages; `THIRD_PARTY_NOTICES.md` (here `web/THIRD_PARTY_NOTICES.md`) has what that list cannot see: the meshoptimizer decoder that comes
inside three.js, and the texts taken from xiaobu-robot.

## Installed beside it, not in this repository or in the wheel

`uv` or `pip` fetches these from PyPI under their own licenses; nothing of them is copied here. `uv.lock` has the full list. The ones to know about:

- The geometry kernel, Open CASCADE Technology (LGPL-2.1 with the OCCT exception, https://github.com/Open-Cascade-SAS/OCCT), comes as separate shared
  libraries inside `cadquery-ocp-novtk`, whose Python bindings are Apache-2.0 (https://github.com/CadQuery/OCP). That wheel does not carry the text of the LGPL.
- `build123d` (Apache-2.0), `lib3mf` (BSD-3-Clause), `certifi` (MPL-2.0), `matplotlib` (its own license, based on the PSF one), NumPy and SciPy (BSD-3-Clause).
