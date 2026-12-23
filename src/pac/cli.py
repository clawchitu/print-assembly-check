"""Command line:

    pac check <package_dir> [--step 14] [--out DIR] [--no-images] [--no-store]
    pac report <report> [--issue 14c.removal]       a report again, or everything about one item
    pac baseline show <package_dir>                 what the package asks to be checked, and who agreed to it
    pac baseline accept <package_dir> [--by NAME]   agree to it; only a person at a terminal can
    pac compare <report> <report>                   the older one first: what is solved, still there, new
    pac reports [--prune 30d]                       the reports kept on this computer
    pac features <part.step>                        the holes, shafts and flat faces of a part, as JSON
    pac pose <package_dir> <pose> [--out FILE.step] the parts as they stand in a pose: its name, or "elbow=60,wrist=-10"
    pac motion check <package_dir> <motion.json>    does the motion stay clear, all the way (docs/motion-format.md)
    pac motion check <package_dir> --sweep          every joint by itself, to both ends of its limits
    pac serve                                       a page on this computer to drop STEP files on

<report> is a report id, the first 8 or more digits of one, a report.json or the folder it is in.

`pac compare` exits with 0 when there is nothing to stop for, 1 when somebody has to look first, 3 when the two
cannot be compared. All others but `pac check` and `pac motion check` exit with 0, or with 3 or 4 as below. These two: 0 all pass, 1 something failed, 2 nothing failed but something is unchecked, 3 bad input or
arguments, 4 the program itself went wrong. With 3 and 4 nothing was checked.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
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
    m = sub.add_parser("compare", help="compare two reports")
    m.add_argument("base", help="the older report, as for `pac report`")
    m.add_argument("head", help="the newer one")
    m.add_argument("--json", action="store_true")
    b = sub.add_parser("baseline", help="the requirements a person agreed to")
    b.add_argument("what", choices=["show", "accept"])
    b.add_argument("package_dir")
    b.add_argument("--by", default=None, help="name of who accepts")
    f = sub.add_parser("features", help="the holes, shafts and flat faces of a part, as JSON (docs/features-format.md)")
    f.add_argument("step_file")
    o = sub.add_parser("pose", help="the parts where the joints put them (docs/motion-format.md)")
    o.add_argument("package_dir")
    o.add_argument("pose", help='the name of a pose of the package, or angles like "elbow=60,wrist=-10"')
    o.add_argument("--out", default=None, metavar="FILE.step", help="write the parts there as one STEP file; without it only where they are is printed, as JSON")
    t = sub.add_parser("motion", help="what moves: whether it stays clear (docs/motion-format.md)")
    t.add_argument("what", choices=["check"])
    t.add_argument("package_dir")
    t.add_argument("motion", nargs="?", default=None, help="a file with the motion (pac.motion/1)")
    t.add_argument("--sweep", action="store_true", help="instead of a motion: every joint by itself, to both ends of its limits")
    t.add_argument("--json", action="store_true", help="everything that was found, as JSON")
    t.add_argument("--no-store", action="store_true", help="do not keep the report under its id")
    t.add_argument("--patience", type=float, default=None, metavar="SECONDS", help="what is not looked at by then stays unchecked (default 120, with --sweep 600)")
    v = sub.add_parser("serve", help="a page on this computer to drop STEP files on (docs/serve.md)")
    v.add_argument("--dir", default=None, help="the folder it keeps the files in (default ~/.pac/serve)")
    v.add_argument("--port", type=int, default=None, help="default: always the same one, any that is free when that is taken; 0: any")
    v.add_argument("--no-open", action="store_true", help="do not open the page, only say its address")
    a = ap.parse_args(argv)
    try:
        if a.cmd != "check":
            try:
                return {"baseline": _baseline, "compare": _compare, "features": _features, "pose": _pose, "motion": _motion, "serve": _serve}.get(a.cmd, _kept)(a)
            except OSError as exc:
                raise ValueError(f"读写不了：{exc.strerror or exc}") from exc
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
    except KeyboardInterrupt:
        print("停了。", file=sys.stderr)
        return 130
    except Exception:  # noqa: BLE001 - Python would exit with 1, which has a meaning here
        traceback.print_exc()
        return 4


def _days(text: str) -> int:
    m = re.fullmatch(r"(\d{1,5})d", text)
    if not m:
        raise argparse.ArgumentTypeError('write a number of days, like "30d"')
    return int(m[1])


def _serve(a) -> int:
    print("正在启动，第一次要等一会儿…", flush=True)      # the kernel is large: seconds with nothing to see
    from .serve import run
    if a.port is not None and not 0 <= a.port <= 65535:
        raise ValueError("端口要在 0 到 65535 之间")
    return run(a.dir, a.port, not a.no_open)


def _features(a) -> int:
    from .features import features
    with _kernel_to_stderr():
        found = features(a.step_file)
    print(json.dumps(found, indent=1, ensure_ascii=False))
    return 0


def _motion(a) -> int:
    from . import moved, moves, store
    from .joints import Linkage
    from .report import run_info
    from .package import load
    if (a.motion is None) != a.sweep:
        raise ValueError("给一个动作表，或者写 --sweep，两样里写一样")
    if a.patience is not None and not a.patience > 0:
        raise ValueError("--patience 要大于零")
    with _kernel_to_stderr():
        pkg = load(a.package_dir)
        table = None if a.sweep else moves.read(a.motion, pkg, Linkage(pkg.joints, pkg.parts)).raw           # once: it may be a pipe, or change meanwhile
        r = moves.sweep(pkg, a.patience or moves.SWEEP_PATIENCE) if a.sweep else moves.check(pkg, table, a.patience or moves.PATIENCE)
        kept = None if a.no_store else moved.report(pkg, table, r, run_info("cli"))
    print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else r["summary_zh"])
    if kept and kept["report_id"]:
        try:
            store.keep(kept)
        except store.NotLogged as exc:
            print(f"报告存好了，但这次检查没记进 log.jsonl：{exc.strerror or exc}", file=sys.stderr)
        except OSError as exc:          # the result is there all the same
            print(f"报告没存进本机的存放区，以后不能按报告号取：{exc.strerror or exc}", file=sys.stderr)
        print(f"报告号 {kept['report_id']}", file=sys.stderr if a.json else sys.stdout)
    elif not a.no_store:
        print("没查完，没有报告号", file=sys.stderr)
    return {"pass": 0, "fail": 1, "unchecked": 2}[r["overall"]]


def _pose(a) -> int:
    from .joints import JointError, Linkage
    from .package import load
    with _kernel_to_stderr():
        pkg = load(a.package_dir)
    if not pkg.joints:
        raise ValueError("这个装配包没有写关节（joints），摆不了姿势")
    pose = pkg.poses.get(a.pose)
    if pose is None:
        if "=" not in a.pose:
            raise ValueError(f"没有叫 {a.pose!r} 的姿势（有：{'、'.join(pkg.poses) or '一个都没有'}），也可以写成 关节=度数,关节=度数")
        pose = {}
        for one in a.pose.split(","):
            name, _, value = (x.strip() for x in one.partition("="))
            if name in pose:
                raise ValueError(f"{name} 写了两遍")
            if not re.fullmatch(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)", value):
                raise ValueError(f"{one.strip()!r} 看不懂，要写成 关节=度数")
            pose[name] = float(value)
    arm = Linkage(pkg.joints, pkg.parts)
    try:
        angles = arm.angles(pose)
    except JointError as exc:
        raise ValueError(str(exc)) from exc
    for j, v in arm.beyond(angles):
        print(f"注意：{one_line(j.label)}要到 {v:g} 度，限位是 {j.limits[0]:g} 到 {j.limits[1]:g}", file=sys.stderr)
    for p in pkg.parts.values():
        if not p.usable:
            print(f"没有摆上：{one_line(p.label)}，{p.problem}", file=sys.stderr)
    place = arm.place(angles)
    if a.out is None:
        print(json.dumps({"angles": angles, "parts": {n: place[link][:3].tolist() for n, link in arm.link_of.items()},
                          "unusable": {n: p.problem for n, p in pkg.parts.items() if not p.usable}}, ensure_ascii=False))
        return 0
    import build123d as bd
    from .geom import moved
    from .onestep import STAMP
    shapes = []
    for n, link in arm.link_of.items():
        if pkg.parts[n].usable:
            shape = moved(pkg.parts[n].shape, place[link])
            shape.label = n
            shapes.append(shape)
    if not shapes:
        raise ValueError("没有一个零件能用")
    try:
        with _kernel_to_stderr():
            bd.export_step(bd.Compound(label="pose", children=shapes), a.out, timestamp=STAMP)
    except RuntimeError as exc:
        raise ValueError(f"写不了 {a.out}") from exc
    print(f"{len(shapes)} 个件，写进 {a.out}")
    return 0


@contextlib.contextmanager
def _kernel_to_stderr():
    """The geometry kernel prints to stdout when a file is broken; what is read by a program must not have that in it."""
    sys.stdout.flush()
    kept = os.dup(1)
    os.dup2(2, 1)
    try:
        yield
    finally:
        os.dup2(kept, 1)
        os.close(kept)


def _compare(a) -> int:
    from .compare import compare
    from .store import find
    c = compare(find(a.base)[0], find(a.head)[0])
    print(json.dumps(c, indent=2, ensure_ascii=False) if a.json else c["summary_zh"])
    return 3 if not c["comparable"] else 1 if c["stop"] else 0


def _baseline(a) -> int:
    from . import requirements as req
    from .package import load
    from .store import write
    pkg = load(a.package_dir)
    now = req.requirements(pkg)
    try:
        base = req.read(pkg.root)
    except ValueError as exc:
        print(f"{exc}，按没有基准处理")
        base = None
    if base:
        changes = req.differences(base["requirements"], now)
        print(f"{one_line(base['accepted_by'])} {base['accepted_at'][:10]} 确认过，" + (f"现在有 {len(changes)} 处不同：" if changes else "现在的要求和那时相同。"))
        for x in changes:
            print(f"  {one_line(x['ref'])}\n    原来：{req.said(x['before'])}\n    现在：{req.said(x['after'])}")
    else:
        changes = True
        print("还没有确认过。要求有这些：")
        for ref, value in now.items():
            print(f"  {one_line(ref)}：{req.said(value)}")
    if a.what == "show" or not changes:
        return 0
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("确认要求要人在终端里做，不能由程序代替")
    try:
        by = (a.by or input("确认人的名字：")).strip()
        if not by:
            raise ValueError("没写确认人，没有确认")
        if input(f"以上要求由 {one_line(by)} 确认，写进 {req.NAME}。确认请输入 yes：").strip().lower() != "yes":
            raise ValueError("没有确认")
    except EOFError:
        raise ValueError("没有确认") from None
    write(pkg.root / req.NAME, (json.dumps(req.accept(pkg, by), indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print("确认好了。以后要求一变，报告第一行就会写出来。")
    return 0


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
