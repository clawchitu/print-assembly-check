English | [中文](README.md)

# print-assembly-check

[![ci](https://github.com/clawchitu/print-assembly-check/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/clawchitu/print-assembly-check/actions/workflows/ci.yml)
[![license](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**Assemble your 3D-printed parts on the computer before you print them.** It reports what cannot go together, what
cannot be pressed in, which holes you will not find, and what will never come apart again.
For AI agents (a local MCP server) and for people (a summary and section drawings, in Chinese for now).

![Section of a Φ2 pin going through a guard, a link and a deck](docs/images/section_14c.png)

The picture is the example that ships with this repository: a Φ2×12 pin pressed through three layers. The check finds
three problems:

- The guard and the deck are both press fits, and the pin has to go through both at once.
- Nothing locates the link in the middle: unless a hand holds it, its hole drifts and the pin may miss it.
- Once in, the pin cannot be pushed back out: a servo is in the way.

## One line, without Git or Node

To put your own parts together in the browser, paste the line for your system (Mac or Windows) from the [setup page](https://assembly.haoqianglyu.com/setup) (in Chinese). It is a preview.

## Five-minute start

You need [uv](https://docs.astral.sh/uv/). It brings its own Python 3.12.

```bash
git clone https://github.com/clawchitu/print-assembly-check
cd print-assembly-check
uv sync
uv run pac check fixtures/walle_step14 --step 14
```

The summary is printed in the terminal; `report.json`, `summary.md` and the drawings are in `fixtures/walle_step14/report/`.

Exit code: 0 everything passed, 1 something failed, 2 nothing failed but something is unchecked, 3 bad input or
arguments, 4 the program itself went wrong. With 3 and 4 there is no result.
With a pin to press in, 2 is the best you can get for now: line of sight and the fit after printing are always unchecked.

[examples/](examples/) has a smaller package that shows how to write your own.

## Use it from an AI agent (MCP)

A local stdio server with five tools:

- `check_assembly(package_dir, step, out_dir, images)` runs the checks.
- `get_joints(package_dir)` says what turns, which way is positive, the limits, and how to write a motion.
- `check_motion(package_dir, motion, sweep)` checks whether a motion runs into anything, goes past a limit or is too much for a servo; `sweep` turns every joint by itself to both ends.
- `get_report(report, issue)` brings back an earlier report by its id, or everything about one item of it.
- `compare_reports(base, head)` compares before and after a change.

None of them can change a package or agree to its requirements. Add this to the MCP configuration of your client:

```json
{
  "mcpServers": {
    "print-assembly-check": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/print-assembly-check", "pac-mcp"]
    }
  }
}
```

Everything is computed on your machine and nothing is uploaded. If your agent runs in the cloud, though, it does see the
sizes in the result, and it may read the drawings and part files.

## What it checks

One kind of action so far: **pressing a pin or a screw in along a straight axis**.

| Check | How |
|---|---|
| Pin and holes match the description | position, diameter and length of the model against the description; several bores of one part on one axis are matched one by one; blocked bores |
| Straight insertion | the pin is moved all the way in; the first contact is located to 0.01 mm |
| Fit of every layer | tight, slip or loose, for the worst sizes in the given range |
| Can it be pressed | how many press fits are pressed at once, and how long each one is |
| Finding the holes | how far off each entry may be, against how far the pin and loose parts can really be off |
| Pushing it back out | whether the tool gets in and is long enough, whether the pin gets out, what has to come off first |
| Does it stay | passes only when a screw or a tight pin bites into it, or when it is shut in; fails when it can be pulled straight out; what only hangs on a screw or pin is left for a person to look at |

Every item is **pass / fail / unchecked**. Missing data, a file of another version or something that cannot be computed is
always unchecked. **Unchecked is not a pass.**

## What it does not check

- Parts that are turned or tilted into place, snap fits, wires and plugs.
- The way a part takes to its place: only whether it overlaps something once it is there.
- Line of sight and the real fit after printing: not implemented yet, reported as unchecked for every step that presses in a pin or drives a screw.
- What only glue, a snap, a magnet or its weight keeps in place: forces are not checked; say so with `secured_by` and it is reported as unchecked.
- Pressing force: it does not guess. A pass for "can it be pressed" means that no two press fits are pressed at once and none
  is too tight, not that your hand is strong enough.
- Room for a hand: only checked for plugs, with an estimated size of a hand. For everything else the report does not mention it.
- Strength, wear. In motion: pinched wires, the push of starting and stopping, how hard a gripper grips, teeth against teeth. Whether parts with joints
  stay clear of each other while they move, whether the servos hold them still and whether the wires reach can be checked: `pac motion check`.
- Loose parts are only shifted, not turned about another point.

Known small gaps are listed in [docs/TODO.md](docs/TODO.md) (Chinese). This is a filter before printing, not a replacement
for a test assembly.

## Assembly packages

A folder with the part STEP files (each in its assembled position) and `assembly.json` (sizes, holes, steps). The format is
described in [docs/assembly-format.md](docs/assembly-format.md) (Chinese). Reports are described in
[docs/report-format.md](docs/report-format.md) (Chinese). Joints and poses: [docs/motion-format.md](docs/motion-format.md) (Chinese). `pac features <part.step>` lists the holes, shafts
and flat faces of a part: [docs/features-format.md](docs/features-format.md) (Chinese). `pac serve` opens a page on this computer
to drop STEP files on: [docs/serve.md](docs/serve.md) (Chinese). Results are only as good as this description.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) tells how to run the tests and open a pull request. The most useful report is a **false
pass**: it said the parts go together and they do not. Changes are in [CHANGELOG.md](CHANGELOG.md); for security problems see
[SECURITY.md](SECURITY.md).

## License

Apache-2.0, including the example parts in `fixtures/`; commercial use is fine. Sources of borrowed code and parts are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
