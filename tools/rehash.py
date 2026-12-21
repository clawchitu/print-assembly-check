"""Write the current sha256 of every part file into assembly.json.

Only run this after you have checked that the STEP files really are the version the
description is about: the whole point of the hash is to catch a file swapped behind
the description's back.

    python tools/rehash.py fixtures/walle_step14
"""
import hashlib
import json
import sys
from pathlib import Path


def rehash(root: Path) -> None:
    path = root / "assembly.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for part in data["parts"].values():
        part["sha256"] = hashlib.sha256((root / part["file"]).read_bytes()).hexdigest()
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    rehash(Path(sys.argv[1]))
