"""What the web page says of the bought parts is what the library says (web/public/library/library.json)."""
import json
import sys
from pathlib import Path

WEB = Path(__file__).parent.parent / "web"
sys.path.insert(0, str(WEB / "tools"))
from export_library import library  # noqa: E402

from pac.features import features  # noqa: E402
from pac.library import items  # noqa: E402


def test_the_page_has_the_library_as_it_is_now():
    there = json.loads((WEB / "public" / "library" / "library.json").read_text(encoding="utf-8"))
    for i in (i for g in there["groups"] for i in g["items"]):
        assert i["features"]["sha256"] == i["sha256"] and (WEB / "public" / "library" / i.pop("mesh")).is_file()
        del i["features"]
    assert there == json.loads(json.dumps(library())), "run web/tools/export_library.py and `npm run add-library`"


def test_the_page_finds_the_holes_as_the_engine_does_now():
    """One of each kind: the page asks about holes by the numbers in here."""
    there = json.loads((WEB / "public" / "library" / "library.json").read_text(encoding="utf-8"))
    for i in {g["family"]: g["items"][0] for g in there["groups"]}.values():
        assert i["features"] == json.loads(json.dumps(features(items()[i["id"]].file))), i["id"]
