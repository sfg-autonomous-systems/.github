from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository


class Shfmt(Tool):
    """Formats shell scripts."""

    name = "shfmt"
    commands: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        name: frozenset({Tool.Scope.Format})
    }
    configuration_files = (".editorconfig",)

    def _list_files(self, repository: Repository) -> list[Path]:
        scripts: list[Path] = []

        for process in self._run_on_files(
            # Separates the names by null characters, as they can contain newlines.
            ["--apply-ignore", "--find=0"],
            repository.files,
            repository,
        ):
            if process.exit_status != 0:
                raise Error(process.output.strip())

            scripts += map(Path, filter(None, process.stdout.split("\0")))

        return scripts

    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        return ["--apply-ignore", "--diff" if options.shows_diff else "--list"]

    def _get_fix_args(self, command: str, options: Tool.Options) -> list[str]:
        return ["--apply-ignore", "--write"]

    def _get_status(self, process: Tool.Process) -> Tool.Status:
        # The status is the same if a file cannot be read or written. Only syntax errors
        # name a line and column.
        if process.exit_status == 1 and not all(
            re.match(r".+?:\d+:\d+: ", line)
            for line in process.plain_stderr.splitlines()
        ):
            return self.Status.Failed

        return super()._get_status(process)
