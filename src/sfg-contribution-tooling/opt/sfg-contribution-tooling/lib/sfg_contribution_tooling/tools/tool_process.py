from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar


@dataclass
class ToolProcess:
    """A finished process of a tool."""

    exit_status: int
    stdout: str
    stderr: str

    # The escape sequences of colors and of the links some tools print with them.
    _ESCAPE_SEQUENCE: ClassVar[re.Pattern[str]] = re.compile(
        r"\x1b\[[0-9;]*[A-Za-z]|\x1b\]8;[^\x1b\x07]*(?:\x1b\\|\x07)"
    )

    @property
    def output(self) -> str:
        return "".join(
            text if text.endswith("\n") else f"{text}\n"
            for text in (self.stdout.strip("\n"), self.stderr.strip("\n"))
            if text.strip()
        )

    @property
    def plain_stdout(self) -> str:
        return self._ESCAPE_SEQUENCE.sub("", self.stdout)

    @property
    def plain_stderr(self) -> str:
        return self._ESCAPE_SEQUENCE.sub("", self.stderr)
