from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.binary import Binary
    from sfg_contribution_tooling.repository import Repository


class Shfmt(Tool):
    """Formats shell scripts."""

    NAME = "shfmt"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {NAME: {Tool.Scope.Format}}

    @override
    def _list_candidate_files(self, repository: Repository) -> list[Path]:
        scripts: list[Path] = []

        for process in self._run(
            # Separates the names by null characters, as they can contain newlines.
            ["--apply-ignore", "--find=0"],
            sorted(repository.filepaths),
            repository,
        ):
            if process.exit_status != 0:
                raise Error(process.output.strip())

            scripts += map(Path, filter(None, process.stdout.split("\0")))

        return scripts

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if options.fix:
            return ["--apply-ignore", "--write"]

        return ["--apply-ignore", "--diff" if options.diff else "--list"]

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        # The status is the same if a file cannot be read or written. Only syntax errors
        # name a line and column.
        if process.exit_status == 1 and not all(
            re.match(r".+?:\d+:\d+: ", line)
            for line in process.plain_stderr.splitlines()
        ):
            return self.Status.Failed

        return super()._get_status(process)
