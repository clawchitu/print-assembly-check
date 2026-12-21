"""Command line:

    pac check <package_dir> [--step 14] [--out DIR] [--no-images] [--no-store]
    pac report <report> [--issue 14c.removal]       a report again, or everything about one item
    pac reports [--prune 30d]                       the reports kept on this computer

<report> is a report id, the first 8 or more digits of one, a report.json or the folder it is in.

`pac report` and `pac reports` exit with 0, or with 3 or 4 as below. `pac check`: 0 all pass, 1 something failed, 2 nothing failed but something is unchecked, 3 bad input or
arguments, 4 the program itself went wrong. With 3 and 4 nothing was checked.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import traceback

from .text import one_line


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
    c.add_argument("--no-store", action="store_true", help="do not keep the report under its id")
    r = sub.add_parser("report", help="show a report that was made before")
    r.add_argument("report", help="report id, the start of one, a report.json or the folder it is in")
    r.add_argument("--issue", default=None, help='everything about one item, like "14c.removal", as JSON')
    ls = sub.add_parser("reports", help="list the reports kept on this computer")
    ls.add_argument("--prune", type=_days, default=None, metavar="30d", help="delete those last checked longer ago than this")
    a = ap.parse_args(argv)
    try:
        if a.cmd != "check":
            try:
                return _kept(a)
            except OSError as exc:
                raise ValueError(f"本机的存放区用不了：{exc.strerror or exc}") from exc
        from .engine import check_assembly      # here, so that a kernel that does not load exits with 4 too
        r = check_assembly(a.package_dir, step=a.step, out_dir=a.out, images=not a.no_images,
                           store=not a.no_store, via="cli", by=a.by)
        print(r["summary_zh"])
        print(f"report: {r['files']['report']}")
        if r["store_problem"]:
            print(r["store_problem"], file=sys.stderr)
        return {"pass": 0, "fail": 1, "unchecked": 2}[r["overall"]]
    except ValueError as exc:           # PackageError and OutputError are ValueErrors
        print(f"输入有问题：{exc}", file=sys.stderr)
        return 3
    except Exception:  # noqa: BLE001 - Python would exit with 1, which has a meaning here
        traceback.print_exc()
        return 4


def _days(text: str) -> int:
    m = re.fullmatch(r"(\d{1,5})d", text)
    if not m:
        raise argparse.ArgumentTypeError('write a number of days, like "30d"')
    return int(m[1])


def _kept(a) -> int:
    from . import store
    from .report import summary_zh
    if a.cmd == "report":
        report, folder = store.find(a.report)
        print(json.dumps(store.issue(report, folder, a.issue), indent=2, ensure_ascii=False) if a.issue else summary_zh(report))
        return 0
    if a.prune is not None:
        gone, stuck = store.prune(a.prune)
        print(f"删了 {len(gone)} 份" + (f"：{'、'.join(gone)}" if gone else ""))
        if stuck:
            print(f"有 {len(stuck)} 份删不掉：{'、'.join(stuck)}", file=sys.stderr)
    for x in store.listed():
        print("  ".join(one_line(x[k]) for k in ("report_id", "checked_at", "overall", "package", "version") if x.get(k)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
