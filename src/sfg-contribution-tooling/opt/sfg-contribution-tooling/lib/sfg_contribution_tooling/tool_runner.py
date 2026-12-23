from __future__ import annotations

import os
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.configuration_files import ConfigurationFiles
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.actionlint import Actionlint
from sfg_contribution_tooling.tools.clang_format import ClangFormat
from sfg_contribution_tooling.tools.dprint import Dprint
from sfg_contribution_tooling.tools.gersemi import Gersemi
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.ruff import Ruff
from sfg_contribution_tooling.tools.rumdl import Rumdl
from sfg_contribution_tooling.tools.shellcheck import Shellcheck
from sfg_contribution_tooling.tools.shfmt import Shfmt
from sfg_contribution_tooling.tools.status import Status
from sfg_contribution_tooling.tools.ty import Ty

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool import Tool


class ToolRunner:
    """Runs the tools on repositories and prints their output and a summary."""

    TOOLS: ClassVar[tuple[Tool, ...]] = (
        Ruff(),
        Ty(),
        Rumdl(),
        Dprint(),
        Gersemi(),
        ClangFormat(),
        Shellcheck(),
        Shfmt(),
        Actionlint(),
    )

    def __init__(
        self,
        repositories: list[Repository],
        skipped_tools: list[str],
        options: Options,
        *,
        applies_fixes: bool,
    ) -> None:
        self._repositories = repositories
        self._skipped_tools = skipped_tools
        self._options = options
        self._applies_fixes = applies_fixes

    def run(self) -> int:
        """Run the tools, all of them even if one fails.

        Returns:
            The exit status: 0 without findings, 1 with findings, 2 if a tool failed.

        Raises:
            Error: If a configuration file cannot be read.
        """
        self._warn_about_differing_configuration_files()
        results: dict[str, Result] = {}

        for tool in self.TOOLS:
            for command in tool.commands:
                results[command] = (
                    Result.combine(
                        self._run_command(tool, command, repository)
                        for repository in self._repositories
                    )
                    if self._is_selected(tool, command)
                    else Result(Status.Skipped)
                )

        self._print_summary(results)
        statuses = {result.status for result in results.values()}

        if Status.Failed in statuses:
            return 2

        return 1 if Status.Findings in statuses else 0

    def _is_selected(self, tool: Tool, command: str) -> bool:
        return tool.name not in self._skipped_tools and not (
            self._options.scopes.isdisjoint(tool.commands[command])
        )

    def _warn_about_differing_configuration_files(self) -> None:
        configuration_files = ConfigurationFiles(
            name
            for tool in self.TOOLS
            if any(self._is_selected(tool, command) for command in tool.commands)
            for name in tool.configuration_files
        )

        for repository in self._repositories:
            configuration_files.warn_about_differing(repository.root)

    def _run_command(self, tool: Tool, command: str, repository: Repository) -> Result:
        """Run a command of a tool on a repository and print its output.

        Args:
            tool: The tool.
            command: The command.
            repository: The repository.

        Returns:
            The result.
        """
        try:
            result = self._get_result(tool, command, repository)
        except Error as error:
            result = Result(Status.Failed, f"Error: {error}\n")

        if result.output:
            heading = command

            # The paths in the output are relative to the repository root.
            if len(self._repositories) > 1:
                heading += f" in {os.path.relpath(repository.root)}"

            print(f"== {heading} ==\n{result.output}")

        return result

    def _get_result(self, tool: Tool, command: str, repository: Repository) -> Result:
        missing = ConfigurationFiles(tool.configuration_files).find_missing(
            repository.root
        )

        if missing:
            # Without its configuration file, a tool may silently use its own defaults.
            if not tool.has_files(repository):
                return Result(Status.NoFiles)

            raise Error(
                f"{', '.join(os.path.relpath(repository.root / name) for name in missing)}: "
                f"missing, run '{constants.PROGRAM_NAME} init' in the repository root"
            )

        if self._applies_fixes:
            return tool.fix(command, repository, self._options)

        return tool.check(command, repository, self._options)

    def _print_summary(self, results: dict[str, Result]) -> None:
        width = max(map(len, results)) + 4
        print("== Summary ==")

        for command, result in results.items():
            print(f"{command:<{width}}{result.status.value}")

        if not self._applies_fixes and any(
            results[command].status is Status.Findings
            for tool in self.TOOLS
            if tool.can_fix
            for command in tool.commands
        ):
            print(f"\nRun '{constants.PROGRAM_NAME} fix' to apply any available fixes.")
