"""The answers the web site shows for its sample were given by this engine (web/public/parts/walle_step14.checks.json)."""
import json
import threading
import warnings
from pathlib import Path

import pytest

from pac.serve import Server, Work
from test_onestep import result
from test_onestep import said as put_in
from test_serve import ask, wait

KEPT = Path(__file__).parent.parent / "web" / "public" / "parts" / "walle_step14.checks.json"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    work = Work(tmp_path_factory.mktemp("kept") / "work", readers=2)
    work.checks.limit = 300.0           # what is asked here is what it answers, not how fast beside a whole arm on the same machine
    s = Server(work)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for job in ask(s, "POST", "/api/samples/walle_step14")[1]["jobs"]:
        assert wait(s, job)["status"] == "done"
    yield s
    s.shutdown()
    s.server_close()


def said(got):
    return {"missing": got["missing"], "holes": got["holes"], "ways": got["other_ways"], "headline": got["report"]["headline"],
            "items": [{k: i.get(k) for k in ("id", "status", "category", "summary", "reason")} for i in got["report"]["items"]]}


def test_the_kept_answers_are_what_the_engine_says_now(server):
    kept = [x for x in json.loads(KEPT.read_text())["all"] if "asked" in x]
    assert {x["got"]["step"] for x in kept} == {"1", "2", "3", "4", "5"}
    slowest = max((wait(server, put_in(server, {"table": x["asked"], "step": x["got"]["step"]}), 300)["seconds"], x["got"]["step"], k) for k, x in enumerate(kept))
    warnings.warn("the slowest answer: %.0f s, step %s (number %d)" % slowest, stacklevel=1)          # the page gives up after `checking.LIMIT`
    for x in kept:
        assert said(result(server, x["asked"], x["got"]["step"])) == said(x["got"]), "the engine says something else now: run `npm run keep` in web/"
