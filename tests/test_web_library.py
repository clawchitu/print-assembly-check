"""What the web page says of the bought parts is what the library says (web/public/library/library.json)."""
import json
import sys
from pathlib import Path

WEB = Path(__file__).parent.parent / "web"
sys.path.insert(0, str(WEB / "tools"))
from export_library import library  # noqa: E402


def test_the_page_has_the_library_as_it_is_now():
    there = json.loads((WEB / "public" / "library" / "library.json").read_text(encoding="utf-8"))
    for i in (i for g in there["groups"] for i in g["items"]):
        assert i["features"]["sha256"] == i["sha256"] and (WEB / "public" / "library" / i.pop("mesh")).is_file()
        del i["features"]
    assert there == json.loads(json.dumps(library())), "run web/tools/export_library.py and `npm run add-library`"
