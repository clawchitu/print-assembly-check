"""End to end: an MCP client calls check_assembly over stdio, as an AI agent would."""
import asyncio
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "walle_step14"


def test_check_assembly_over_stdio(tmp_path):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "pac.mcp_server"], env={**os.environ})
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = [t.name for t in (await s.list_tools()).tools]
                assert names == ["check_assembly", "get_report", "compare_reports"]        # nothing that accepts requirements or changes files
                first = await s.call_tool("check_assembly", {"package_dir": str(BASE), "step": "14c",
                                                            "out_dir": str(tmp_path)})
                ref = first.structured_content["report_id"]
                return first, [await s.call_tool("get_report", a) for a in (
                    {"report": ref}, {"report": ref[2:12], "issue": "14c.removal"}, {"report": ref, "issue": "14c.nothing"}, {"report": "r-00000000"})] + [
                    await s.call_tool("compare_reports", {"base": ref, "head": ref}), await s.call_tool("compare_reports", {"base": ref, "head": "r-00000000"})]
    res, (again, one, no_item, no_report, itself, no_head) = asyncio.run(go())
    assert not res.is_error
    data = res.structured_content or json.loads(res.content[0].text)
    data = data.get("result", data)
    assert data["overall"] == "fail"
    assert data["report_id"] == json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["report_id"]
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["run"]["client"].startswith("mcp ")
    written = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert {k: data[k] for k in ("first_line", "whole", "why_not_pass")} == {k: written["verdict"][k] for k in ("first_line", "whole", "why_not_pass")}
    assert data["headline"] == written["headline"] != data["first_line"]
    same = again.structured_content
    assert all(same[k] == data[k] for k in ("report_id", "first_line", "whole", "headline", "items", "summary_zh", "coverage", "baseline")) and data["baseline"] == "none"
    assert len(json.dumps(same, ensure_ascii=False)) < 6000 and data["store_problem"] is None
    one = one.structured_content
    assert itself.structured_content["same_version"] and itself.structured_content["stop"] and no_head.is_error
    assert one["anchors"] and one["limits"] and one["suggestions"] and [Path(p).name for p in one["image_paths"]] == ["section_14c.png"]
    assert no_item.is_error and "14c.removal" in no_item.content[0].text and no_report.is_error and data["report_id"] in no_report.content[0].text
    ids = {i["id"]: i["status"] for i in data["items"]}
    assert ids["14c.press"] == "fail" and ids["14c.sight"] == "unchecked"
    assert (tmp_path / "report.json").is_file() and (tmp_path / "summary.md").is_file()
    assert [Path(p).name for p in data["images"]] == ["section_14c.png"]
    assert (tmp_path / "section_14c.png").stat().st_size > 10_000
    assert "未查的不算通过" in data["summary_zh"]


def test_client_sees_why_there_is_no_result(tmp_path):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "pac.mcp_server"], env={**os.environ})
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                out = str(tmp_path / "out")
                return [await s.call_tool("check_assembly", a) for a in (
                    {"package_dir": str(tmp_path / "nothing"), "out_dir": out},
                    {"package_dir": str(BASE), "step": 99, "out_dir": out})]
    missing, no_step = asyncio.run(go())
    assert missing.is_error and "assembly.json" in missing.content[0].text
    assert no_step.is_error and "没有第 99 步" in no_step.content[0].text


def test_kernel_output_stays_out_of_the_protocol(tmp_path):
    """The geometry kernel prints about a broken STEP file; stdout may only carry protocol messages."""
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "a.step").write_text("ISO-10303-21;\nHEADER;\nbroken", encoding="utf-8")
    sha = hashlib.sha256((root / "a.step").read_bytes()).hexdigest()
    (root / "assembly.json").write_text(json.dumps({
        "schema": "pac.assembly/1", "units": "mm", "parts": {"a": {"file": "a.step", "sha256": sha}},
        "steps": [{"id": "1", "action": "place", "part": "a"}]}), encoding="utf-8")
    calls = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "check_assembly", "arguments": {"package_dir": str(root)}}}]
    p = subprocess.Popen([sys.executable, "-m", "pac.mcp_server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        for c in calls:
            p.stdin.write(json.dumps(c) + "\n")
            p.stdin.flush()
        seen = []
        while not seen or seen[-1].get("id") != 2:
            line = p.stdout.readline()
            assert line, p.stderr.read()
            seen.append(json.loads(line))           # raises on anything that is not a message
        assert seen[-1]["result"]["structuredContent"]["overall"] == "unchecked"
        p.stdin.close()
        assert p.stdout.read() == ""
    finally:
        p.kill()
        p.wait()
