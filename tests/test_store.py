"""A report can be asked for again by its id, and only as it was written."""
import json
import shutil

import pytest
from synth import build, hole, plate

from pac import engine, store
from pac.cli import main
from pac.engine import check_assembly
from pac.report import ReportError

PARTS = {"top": plate(7, 10), "low": plate(0, 3)}
HOLES = [hole("a", "top", 10, 7), hole("b", "low", 3, 0)]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("PAC_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def made(tmp_path, name="p", **kw):
    return check_assembly(build(tmp_path / name, PARTS, HOLES), images=False, **kw)


def lines(home):
    return [json.loads(x) for x in (home / "log.jsonl").read_text(encoding="utf-8").splitlines()]


def test_report_comes_back_by_its_id(tmp_path, home):
    r = made(tmp_path)
    for ref in (r["report_id"], r["report_id"][2:], r["report_id"][:10], f" {r['report_id'][2:10]} "):
        again, at = store.find(ref)
        assert again["report_id"] == r["report_id"] and again["items"] == json.loads(json.dumps(r["items"]))
    assert (at / "report.json").read_bytes() == (tmp_path / "p" / "report" / "report.json").read_bytes()
    assert (at / "summary.md").read_text(encoding="utf-8") == r["summary_zh"]


def test_same_result_is_kept_once_and_every_check_is_in_the_log(tmp_path, home):
    root = build(tmp_path / "p", PARTS, HOLES)
    first = check_assembly(root, images=False)
    second = check_assembly(root, images=True, by="again")
    assert first["report_id"] == second["report_id"] and [x["report_id"] for x in lines(home)] == [first["report_id"]] * 2
    report, at = store.find(first["report_id"])
    assert store.pictures(report, at) == [at / "section_9.png"]       # the first one had no picture
    check_assembly(root, images=False)
    assert store.pictures(*store.find(first["report_id"]))            # and one without does not take it away
    assert len(store.listed()) == 1 and len(lines(home)) == 3


def test_nothing_kept_says_where_the_package_was(tmp_path, home):
    made(tmp_path)
    for p in home.rglob("*"):
        if p.is_file():
            assert str(tmp_path).encode() not in p.read_bytes(), p


def test_changed_report_is_refused_and_the_next_check_puts_it_right(tmp_path, home):
    r = made(tmp_path)
    f = home / "reports" / r["report_id"] / "report.json"
    f.write_text(f.read_text(encoding="utf-8").replace('"status": "pass"', '"status": "fail"', 1), encoding="utf-8")
    with pytest.raises(ReportError, match="被改过"):
        store.find(r["report_id"])
    assert check_assembly(tmp_path / "p", images=False)["report_id"] == r["report_id"] and store.find(r["report_id"])


def test_another_report_put_under_an_id_is_not_taken_for_it(tmp_path, home):
    a = made(tmp_path)
    b = check_assembly(build(tmp_path / "q", {**PARTS, "low": plate(0, 3, 2.3)}, HOLES), images=False)
    assert a["report_id"] != b["report_id"]
    shutil.copy(home / "reports" / b["report_id"] / "report.json", home / "reports" / a["report_id"] / "report.json")
    with pytest.raises(ReportError, match="另一份"):
        store.find(a["report_id"])


def test_start_of_two_ids_is_not_guessed(tmp_path, home):
    r = made(tmp_path)
    twin = r["report_id"][:12] + ("0" * 6 if not r["report_id"].endswith("0" * 6) else "1" * 6)
    shutil.copytree(home / "reports" / r["report_id"], home / "reports" / twin)
    with pytest.raises(ReportError, match="2 份") as exc:
        store.find(r["report_id"][:12])
    assert twin in str(exc.value) and r["report_id"] in str(exc.value)
    assert store.find(r["report_id"])[0]["report_id"] == r["report_id"]


@pytest.mark.parametrize("ref", ["r-0123456789abcdef", "12345678", "", "r-12", "../..", "nothing here", "~nobody/x", "a\0b"])
def test_unknown_report_names_the_last_ones(tmp_path, home, ref):
    r = made(tmp_path)
    with pytest.raises(ReportError, match=r["report_id"]):
        store.find(ref)


def test_folder_is_read_checked_and_kept_without_what_does_not_belong_to_it(tmp_path, home):
    r = check_assembly(build(tmp_path / "p", PARTS, HOLES), store=False)
    assert not home.exists() and r["store_problem"] is None
    folder = tmp_path / "p" / "report"
    (folder / "summary.md").write_text("# 装配检查：全部通过", encoding="utf-8")
    d = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    d["images"] += ["../assembly.json", "section_other.png"]          # not part of what the id stands for
    d["image_sha256"]["section_other.png"] = "0" * 64
    (folder / "section_other.png").write_bytes(b"x")
    (folder / "report.json").write_text(json.dumps(d), encoding="utf-8")
    store.find(str(folder))
    at = home / "reports" / r["report_id"]
    assert {p.name for p in at.iterdir()} == {"report.json", "summary.md", "section_9.png"}
    assert (at / "summary.md").read_text(encoding="utf-8") == r["summary_zh"] and not (home / "log.jsonl").exists()


def test_check_goes_on_when_nothing_can_be_kept(tmp_path, home, capsys):
    home.write_text("a file where the folder should be", encoding="utf-8")
    r = made(tmp_path)
    assert r["items"] and "没存进" in r["store_problem"] and str(tmp_path) not in r["store_problem"]
    assert main(["check", str(tmp_path / "p"), "--no-images"]) in (1, 2) and "没存进" in capsys.readouterr().err


def test_long_report_only_names_what_passed(tmp_path):
    r = made(tmp_path)
    some = store.brief(r)
    assert "passed_ids" not in some and len(some["items"]) == len(r["items"])
    r["items"] = r["items"] * 6
    many = store.brief(r)
    assert many["passed_ids"] and all(i["status"] != "pass" for i in many["items"])
    assert len(many["passed_ids"]) + len(many["items"]) == len(r["items"])


def test_command_line(tmp_path, home, capsys):
    r = made(tmp_path)
    capsys.readouterr()
    assert main(["report", r["report_id"]]) == 0 and capsys.readouterr().out.strip() == r["summary_zh"].strip()
    assert main(["report", r["report_id"], "--issue", "9.sight"]) == 0 and json.loads(capsys.readouterr().out)["reason"]
    assert main(["report", r["report_id"], "--issue", "9.none"]) == 3 and "9.sight" in capsys.readouterr().err
    assert main(["report", "r-ffffffff"]) == 3
    assert main(["reports"]) == 0 and r["report_id"] in capsys.readouterr().out
    assert main(["reports", "--prune", "30d"]) == 0 and store.listed()
    with pytest.raises(SystemExit) as exc:
        main(["reports", "--prune", "soon"])
    assert exc.value.code == 3 and store.listed()
    assert main(["reports", "--prune", "0d"]) == 0 and not store.listed()


def test_prune_leaves_what_is_not_a_report(tmp_path, home):
    made(tmp_path)
    (home / "reports" / "mine").mkdir()
    (home / "reports" / "mine" / "report.json").write_text("{}", encoding="utf-8")
    assert len(store.prune(0)) == 1 and (home / "reports" / "mine" / "report.json").exists()


def test_broken_log_does_not_hide_a_report(tmp_path, home):
    r = made(tmp_path)
    (home / "log.jsonl").write_bytes(b'\xff\n{"report_id": \n[]\n5\n{"report_id": ["x"]}\n')
    assert store.find(r["report_id"]) and store.listed() == [{"report_id": r["report_id"]}]


def test_summary_needs_nothing_but_the_report(tmp_path):
    r = made(tmp_path)
    read = json.loads((tmp_path / "p" / "report" / "report.json").read_text(encoding="utf-8"))
    assert engine.summary_zh(read) == r["summary_zh"]
