"""End to end: an MCP client calls check_assembly over stdio, as an AI agent would."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "walle_step14"


def test_check_assembly_over_stdio(tmp_path):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "pac.mcp_server"])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = [t.name for t in (await s.list_tools()).tools]
                assert names == ["check_assembly"]
                return await s.call_tool("check_assembly", {"package_dir": str(BASE), "step": "14c",
                                                            "out_dir": str(tmp_path)})
    res = asyncio.run(go())
    assert not res.is_error
    data = res.structured_content or json.loads(res.content[0].text)
    data = data.get("result", data)
    assert data["overall"] == "fail"
    ids = {i["id"]: i["status"] for i in data["items"]}
    assert ids["14c.press"] == "fail" and ids["14c.sight"] == "unchecked"
    assert (tmp_path / "report.json").is_file() and (tmp_path / "summary.md").is_file()
    assert [Path(p).name for p in data["images"]] == ["section_14c.png"]
    assert (tmp_path / "section_14c.png").stat().st_size > 10_000
    assert "未查的不算通过" in data["summary_zh"]


def test_client_sees_why_there_is_no_result(tmp_path):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "pac.mcp_server"])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                out = str(tmp_path / "out")
                return [await s.call_tool("check_assembly", a) for a in (
                    {"package_dir": str(tmp_path / "nothing"), "out_dir": out},
                    {"package_dir": str(BASE), "step": "99", "out_dir": out})]
    missing, no_step = asyncio.run(go())
    assert missing.is_error and "assembly.json" in missing.content[0].text
    assert no_step.is_error and "没有第 99 步" in no_step.content[0].text
