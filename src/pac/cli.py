"""Command line: pac check <package_dir> [--step 14] [--out DIR] [--no-images]

Exit code: 0 all pass, 1 something failed, 2 nothing failed but something is unchecked, 3 bad input.
"""
from __future__ import annotations

import argparse
import sys

from .engine import check_assembly
from .package import PackageError


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pac", description="Check that printed parts can really be assembled.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check an assembly package")
    c.add_argument("package_dir")
    c.add_argument("--step", default=None, help='"14" for 14a/b/c, "14c" for one step')
    c.add_argument("--out", default=None, help="output folder (default <package>/report)")
    c.add_argument("--no-images", action="store_true")
    a = ap.parse_args(argv)
    try:
        r = check_assembly(a.package_dir, step=a.step, out_dir=a.out, images=not a.no_images)
    except (PackageError, ValueError) as exc:
        print(f"输入有问题：{exc}", file=sys.stderr)
        return 3
    print(r["summary_zh"])
    print(f"report: {r['files']['report']}")
    return {"pass": 0, "fail": 1, "unchecked": 2}[r["overall"]]


if __name__ == "__main__":
    sys.exit(main())
