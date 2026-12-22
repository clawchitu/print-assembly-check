"""What a wheel has besides src/pac, so that `pac serve` needs nothing else: the pages of web/, when somebody built them
(npm run build), and the sample they ask for. An editable install looks for both in the repository."""
from __future__ import annotations

from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

BESIDE = {"web/dist": "pac/site", "fixtures/walle_step14": "pac/samples/walle_step14"}


class Hook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict) -> None:
        if version == "editable":
            return
        for here, there in BESIDE.items():
            for f in sorted((Path(self.root) / here).rglob("*")):
                if f.is_file() and "report" not in f.relative_to(Path(self.root) / here).parts[:1]:
                    build_data["force_include"][str(f)] = f"{there}/{f.relative_to(Path(self.root) / here).as_posix()}"
