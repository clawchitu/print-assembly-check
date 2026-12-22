"""Start `pac serve` the way somebody who only pastes a line does, and use it once: the pages are there, the parts of
the sample are read, a step is checked, and the answer comes back. CI runs it on Windows and on a Mac.

    python tools/try_serve.py mac dist           the line of web/src/pages/line.json, with the wheel that is in dist/
    python tools/try_serve.py windows dist
"""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

LINES = Path(__file__).parents[1] / "web" / "src" / "pages" / "line.json"


def main(which: str, folder: str) -> int:
    wheel, = Path(folder).resolve().glob("*.whl")
    line = json.loads(LINES.read_text(encoding="utf-8"))[which].replace("{wheel}", wheel.as_uri()) + " --no-open"
    command = ["powershell", "-NoProfile", "-Command", line] if which == "windows" else ["/bin/sh", "-c", line]
    sys.stdout.reconfigure(encoding="utf-8")
    began = time.monotonic()
    p = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", start_new_session=os.name != "nt")
    try:
        said = None
        for line in p.stdout:
            print("|", line.rstrip(), flush=True)
            if said := re.search(r"127\.0\.0\.1:(\d+)/(\w*)#key=(\S+)", line):
                break
        if not said:
            raise SystemExit(f"it ended with {p.wait()} and gave no address")
        port, page, key = int(said[1]), said[2], said[3]
        print(f"started after {time.monotonic() - began:.0f} s", flush=True)

        def ask(method: str, path: str, body=None, may=(200, 202)):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
            c.request(method, path, None if body is None else json.dumps(body), {"X-Pac-Key": key, "Content-Type": "application/json"})
            r = c.getresponse()
            data = r.read()
            assert r.status in may, (path, r.status, data[:500])
            return json.loads(data) if (r.headers["Content-Type"] or "").startswith("application/json") else data.decode("utf-8")

        def done(job: dict) -> dict:
            until = time.monotonic() + 300
            while job["status"] in ("queued", "running"):
                assert time.monotonic() < until, job
                time.sleep(0.2)
                job = ask("GET", f"/api/jobs/{job['id']}")
            assert job["status"] == "done", job
            return job

        assert page == "assemble", "the pages of web/ are not in it"
        script = re.search(r'src="(/assets/[^"]+\.js)"', ask("GET", "/assemble"))
        assert script and len(ask("GET", script[1])) > 100_000, "the script of the page is not there"
        sample = ask("POST", "/api/samples/walle_step14")
        for job in sample["jobs"]:
            done(job)
        step = sample["table"]["steps"][-1]["id"]
        report = ask("GET", f"/api/checks/{done(ask('POST', '/api/checks', {'table': sample['table'], 'step': step}))['key']}")
        found = {i["id"]: i["status"] for i in report["report"]["items"]} if "report" in report else report
        print(json.dumps(found, ensure_ascii=False)[:600])
        assert (found.get("14c.path"), found.get("14c.press")) == ("pass", "fail"), "not what is known of the sample"
        print(f"checked a step after {time.monotonic() - began:.0f} s")
        return 0
    finally:                    # the shell, uv, and what they started
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdout=subprocess.DEVNULL)
        else:
            with contextlib.suppress(ProcessLookupError):       # it ended by itself
                os.killpg(p.pid, signal.SIGTERM)
        p.wait(30)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
