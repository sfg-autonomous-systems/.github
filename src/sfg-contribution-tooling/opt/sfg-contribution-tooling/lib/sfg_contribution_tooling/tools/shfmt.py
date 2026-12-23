from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.options import Options
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.status import Status
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class Shfmt(Tool):
    """Formats shell scripts."""

    name = "shfmt"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {name: frozenset({Scope.Format})}
    configuration_files = (".editorconfig",)

    def has_files(self, repository: Repository) -> bool:
        return bool(self.find_files(repository))

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        return Result.combine(
            self._create_check_result(process)
            for process in self._run_on_files(
                ["--apply-ignore", "--diff" if options.shows_diff else "--list"],
                self.find_files(repository),
                repository,
                options,
            )
        )

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        return Result.combine(
            self._create_fix_result(process)
            for process in self._run_on_files(
                ["--apply-ignore", "--list", "--write"],
                self.find_files(repository),
                repository,
                options,
            )
        )

    def find_files(self, repository: Repository) -> list[Path]:
        """Find the shell scripts by their suffix or shebang.

        Leaves out those that '.editorconfig' ignores.

        Args:
            repository: The repository.

        Returns:
            The scripts, relative to the repository root.

        Raises:
            Error: If shfmt fails.
        """
        scripts: list[Path] = []

        for process in self._run_on_files(
            # Separates the names by null characters, as they can contain newlines.
            ["--apply-ignore", "--find=0"],
            repository.files,
            repository,
            Options(frozenset(), shows_diff=False, has_colors=False),
        ):
            if process.exit_status != 0:
                raise Error(process.output.strip())

            scripts += map(Path, filter(None, process.stdout.split("\0")))

        return scripts

    def _create_check_result(self, process: ToolProcess) -> Result:
        if process.exit_status == 0:
            return self._pass(process)

        if self._has_only_syntax_errors(process):
            return Result(Status.Findings, process.output)

        return Result(Status.Failed, process.output)

    def _create_fix_result(self, process: ToolProcess) -> Result:
        if process.exit_status == 0:
            # Prints the names of the files it changed.
            if process.stdout.strip():
                return Result(Status.Fixed, process.output)

            return self._pass(process)

        return Result(
            Status.Findings if self._has_only_syntax_errors(process) else Status.Failed,
            process.output,
        )

    @staticmethod
    def _has_only_syntax_errors(process: ToolProcess) -> bool:
        """Check whether every error is a syntax error, which names a line and column.

        The status is the same if a file cannot be read or written.

        Args:
            process: The finished process.

        Returns:
            Whether there are no other errors.
        """
        return process.exit_status == 1 and all(
            re.match(r".+?:\d+:\d+: ", line)
            for line in process.plain_stderr.splitlines()
        )
