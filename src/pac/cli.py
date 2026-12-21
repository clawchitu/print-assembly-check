"""Command line: pac check <package_dir> [--step 14] [--out DIR] [--no-images]

Exit code: 0 all pass, 1 something failed, 2 nothing failed but something is unchecked, 3 bad input or
arguments, 4 the program itself went wrong. With 3 and 4 nothing was checked.
"""
from __future__ import annotations

import argparse
import sys
import traceback


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):
        self.print_usage(sys.stderr)
        self.exit(3, f"{self.prog}: {message}\n")        # argparse would use 2, which has a meaning here


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")        # a terminal that has no such character shows "?"
    ap = _Parser(prog="pac", description="Check that printed parts can really be assembled.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check an assembly package")
    c.add_argument("package_dir")
    c.add_argument("--step", default=None, help='"14" for 14a/b/c, "14c" for one step')
    c.add_argument("--out", default=None, help="output folder (default <package>/report)")
    c.add_argument("--no-images", action="store_true")
    c.add_argument("--by", default=None, help="a few words about who asked, kept in the report")
    a = ap.parse_args(argv)
    try:
        from .engine import check_assembly      # here, so that a kernel that does not load exits with 4 too
        r = check_assembly(a.package_dir, step=a.step, out_dir=a.out, images=not a.no_images,
                           via="cli", by=a.by)
        print(r["summary_zh"])
        print(f"report: {r['files']['report']}")
        return {"pass": 0, "fail": 1, "unchecked": 2}[r["overall"]]
    except ValueError as exc:           # PackageError and OutputError are ValueErrors
        print(f"输入有问题：{exc}", file=sys.stderr)
        return 3
    except Exception:  # noqa: BLE001 - Python would exit with 1, which has a meaning here
        traceback.print_exc()
        return 4


if __name__ == "__main__":
    sys.exit(main())
