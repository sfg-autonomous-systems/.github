from __future__ import annotations

import os
import sys
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.commands.command import Command
from sfg_contribution_tooling.configuration_files import ConfigurationFiles
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.repository import Repository
from sfg_contribution_tooling.tools.actionlint import Actionlint
from sfg_contribution_tooling.tools.clang_format import ClangFormat
from sfg_contribution_tooling.tools.dprint import Dprint
from sfg_contribution_tooling.tools.gersemi import Gersemi
from sfg_contribution_tooling.tools.ruff import Ruff
from sfg_contribution_tooling.tools.rumdl import Rumdl
from sfg_contribution_tooling.tools.shellcheck import Shellcheck
from sfg_contribution_tooling.tools.shfmt import Shfmt
from sfg_contribution_tooling.tools.tool import Tool
from sfg_contribution_tooling.tools.ty import Ty

if TYPE_CHECKING:
    import argparse


class CheckCommand(Command):
    """Runs the linters and formatters, and applies their fixes if asked to."""

    NAME = "check"
    HELP = "run the linters and formatters and optionally apply their fixes"
    DESCRIPTION = textwrap.dedent("""\
        Runs the linters and formatters on files and directories and reports their
        findings. Never changes files unless '--fix' is given.

        With '--fix', formats files in place and applies the safe fixes of ruff and the
        fixes of rumdl. Reports all other findings. Even safe fixes can change behavior
        in rare cases, such as removing an import that is needed for its side effects,
        so review the changes.

        Each tool uses its configuration file in the repository. A missing one is an
        error if there are files of its language, and one that differs from the shipped
        file is a warning. Files that git ignores are skipped unless they are given
        themselves, and so are submodules unless a path inside one is given.

        Exits with status 0 if there are no findings or all are fixed, 1 if there are
        findings left, and 2 if a tool failed or a configuration file is missing or
        invalid.
    """)

    _TOOLS: ClassVar[tuple[Tool, ...]] = (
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

    def run(self, args: argparse.Namespace) -> int:
        options = Tool.Options(
            scopes=(
                frozenset(Tool.Scope) if args.scope is None else frozenset({args.scope})
            ),
            shows_diff=args.diff,
            has_colors=sys.stdout.isatty() and not os.environ.get("NO_COLOR"),
        )
        # The commands to run of each tool, which are none for a skipped tool.
        selected_commands = {
            tool: [
                command
                for command, scopes in tool.COMMANDS.items()
                if tool.NAME not in (args.skip or [])
                and not options.scopes.isdisjoint(scopes)
            ]
            for tool in self._TOOLS
        }

        try:
            repositories = Repository.find_all([Path(path) for path in args.paths])
            self._warn_about_differing_configuration_files(
                [tool for tool, commands in selected_commands.items() if commands],
                repositories,
            )
        except Error as error:
            # Status 1 stands for findings.
            print(f"Error: {error}", file=sys.stderr)
            return 2

        results: dict[str, Tool.Result] = {}

        # All tools run even if one fails.
        for tool, commands in selected_commands.items():
            tool_results = [
                self._run_tool(
                    tool,
                    commands,
                    repository,
                    options,
                    applies_fixes=args.fix,
                    # The paths in the output are relative to the repository root.
                    heading_suffix=(
                        f" in {os.path.relpath(repository.root)}"
                        if len(repositories) > 1
                        else ""
                    ),
                )
                for repository in repositories
                if commands
            ]

            for command in tool.COMMANDS:
                results[command] = (
                    Tool.Result.combine(result[command] for result in tool_results)
                    if command in commands
                    else Tool.Result(Tool.Status.Skipped)
                )

        self._print_summary(results, applies_fixes=args.fix)
        statuses = {result.status for result in results.values()}

        if Tool.Status.Failed in statuses:
            return 2

        return 1 if Tool.Status.Findings in statuses else 0

    def _add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "paths",
            nargs="*",
            default=["."],
            metavar="path",
            help="file or directory (default: current directory)",
        )
        parser.add_argument(
            "--scope",
            type=Tool.Scope,
            choices=list(Tool.Scope),
            metavar=f"{{{','.join(scope.value for scope in Tool.Scope)}}}",
            help="run only linters or only formatters (default: both)",
        )
        self._add_names_argument(
            parser,
            "--skip",
            "tool",
            [tool.NAME for tool in self._TOOLS],
            "tools to skip, separated by spaces",
        )
        group = parser.add_mutually_exclusive_group()
        group.add_argument(
            "--fix",
            action="store_true",
            help="format files and apply safe fixes",
        )
        group.add_argument(
            "--diff",
            action="store_true",
            help="show the changes '--fix' would make",
        )

    @staticmethod
    def _warn_about_differing_configuration_files(
        tools: list[Tool], repositories: list[Repository]
    ) -> None:
        configuration_files = ConfigurationFiles(
            name for tool in tools for name in tool.CONFIGURATION_FILES
        )

        for repository in repositories:
            configuration_files.warn_about_differing(repository.root)

    @staticmethod
    def _run_tool(
        tool: Tool,
        commands: list[str],
        repository: Repository,
        options: Tool.Options,
        *,
        applies_fixes: bool,
        heading_suffix: str,
    ) -> dict[str, Tool.Result]:
        """Run commands of a tool on a repository and print their output.

        Args:
            tool: The tool.
            commands: The commands.
            repository: The repository.
            options: The options.
            applies_fixes: Whether to fix the files instead of only checking them.
            heading_suffix: Text to append to the headings.

        Returns:
            The result of each command.
        """
        try:
            filepaths = CheckCommand._find_files(tool, repository)
        except Error as error:
            results = dict.fromkeys(commands, CheckCommand._create_failure(error))
        else:
            run = tool.fix if applies_fixes else tool.check
            results = {}

            for command in commands:
                try:
                    results[command] = (
                        run(command, filepaths, repository, options)
                        if filepaths
                        else Tool.Result(Tool.Status.NoFiles)
                    )
                except Error as error:
                    results[command] = CheckCommand._create_failure(error)

        for command, result in results.items():
            if result.output:
                print(f"== {command}{heading_suffix} ==\n{result.output}")

        return results

    @staticmethod
    def _create_failure(error: Error) -> Tool.Result:
        return Tool.Result(Tool.Status.Failed, f"Error: {error}\n")

    @staticmethod
    def _find_files(tool: Tool, repository: Repository) -> list[Path]:
        """Find the files of a tool and check that its configuration files exist.

        Args:
            tool: The tool.
            repository: The repository.

        Returns:
            The files, relative to the repository root.

        Raises:
            Error: If the search fails or a configuration file is missing.
        """
        filepaths = tool.find_files(repository)
        missing = ConfigurationFiles(tool.CONFIGURATION_FILES).find_missing(
            repository.root
        )

        if not missing:
            return filepaths

        # Without its configuration file, a tool may silently use its own defaults.
        if not tool.needs_configuration_files(filepaths, repository):
            return []

        raise Error(
            f"{', '.join(os.path.relpath(repository.root / name) for name in missing)}: "
            f"missing, run '{constants.PROGRAM_NAME} init' in the repository root"
        )

    @classmethod
    def _print_summary(
        cls, results: dict[str, Tool.Result], *, applies_fixes: bool
    ) -> None:
        width = max(map(len, results)) + 4
        print("== Summary ==")

        for command, result in results.items():
            print(f"{command:<{width}}{result.status.value}")

        if not applies_fixes and any(
            results[command].status is Tool.Status.Findings
            for tool in cls._TOOLS
            if tool.CAN_FIX
            for command in tool.COMMANDS
        ):
            print(
                f"\nRun '{constants.PROGRAM_NAME} {cls.NAME} --fix' to apply any "
                "available fixes."
            )
