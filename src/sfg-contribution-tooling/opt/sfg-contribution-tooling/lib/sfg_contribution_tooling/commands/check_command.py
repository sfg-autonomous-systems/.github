from __future__ import annotations

import os
import sys
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.commands.command import Command
from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.repository import Repository
from sfg_contribution_tooling.style import Style
from sfg_contribution_tooling.tools import (
    Actionlint,
    ClangFormat,
    Dprint,
    Gersemi,
    Ruff,
    Rumdl,
    Shellcheck,
    Shfmt,
    Tool,
    Ty,
)

if TYPE_CHECKING:
    import argparse


class CheckCommand(Command):
    """Runs the linters and formatters, and applies their fixes if asked to."""

    NAME = "check"
    HELP = "run the linters and formatters and optionally apply their fixes"
    DESCRIPTION = textwrap.dedent("""\
        Runs the linters and formatters on files and directories and reports their
        findings. With '--fix', formats the files, applies safe fixes and reports what
        is left.

        Skips submodules and files that git ignores, unless they are passed.

        Exits with status 0 if no findings are left, 1 if there are any, and 2 if a tool
        failed.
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
    _STATUS_STYLES: ClassVar[dict[Tool.Status, Style]] = {
        Tool.Status.Skipped: Style.Dim,
        Tool.Status.NoFiles: Style.Dim,
        Tool.Status.Passed: Style.Green,
        Tool.Status.Fixed: Style.Green,
        Tool.Status.Findings: Style.Yellow,
        Tool.Status.Failed: Style.Red,
    }

    @override
    def run(self, args: argparse.Namespace) -> int:
        options = Tool.Options(
            scopes=(
                set(Tool.Scope) if args.scope is None else {Tool.Scope(args.scope)}
            ),
            fix=args.fix,
            diff=args.diff,
            has_colors=sys.stdout.isatty() and not os.environ.get("NO_COLOR"),
        )
        # The commands to run of each tool. Skipped tools are kept with no commands so
        # that the summary lists them.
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
        except Error as error:
            # Status 1 stands for findings.
            print(f"Error: {error}", file=sys.stderr)
            return 2

        results: dict[str, Tool.Result] = {}

        # All tools run even if one fails.
        for tool, commands in selected_commands.items():
            results_per_repository = [
                self._run_tool(
                    tool,
                    commands,
                    repository,
                    options,
                    # The paths in the output are relative to the repository root.
                    heading_suffix=(
                        f" in '{os.path.relpath(repository.root)}'"
                        if len(repositories) > 1
                        else ""
                    ),
                )
                for repository in repositories
                if commands
            ]

            for command in tool.COMMANDS:
                results[command] = (
                    Tool.Result.combine(
                        result[command] for result in results_per_repository
                    )
                    if command in commands
                    else Tool.Result(Tool.Status.Skipped)
                )

        self._print_summary(results, options)
        statuses = {result.status for result in results.values()}

        if Tool.Status.Failed in statuses:
            return 2

        return 1 if Tool.Status.Findings in statuses else 0

    @staticmethod
    def _run_tool(
        tool: Tool,
        commands: list[str],
        repository: Repository,
        options: Tool.Options,
        *,
        heading_suffix: str,
    ) -> dict[str, Tool.Result]:
        """Run commands of a tool on a repository and print their output.

        Args:
            tool: The tool.
            commands: The commands.
            repository: The repository.
            options: The options.
            heading_suffix: Text to append to the headings.

        Returns:
            The result of each command.
        """
        try:
            filepaths = tool.find_files(repository)
        except Error as error:
            results = dict.fromkeys(commands, CheckCommand._create_failure(error))
        else:
            results = {}

            for command in commands:
                try:
                    results[command] = (
                        tool.check(command, filepaths, repository, options)
                        if filepaths
                        else Tool.Result(Tool.Status.NoFiles)
                    )
                except Error as error:
                    results[command] = CheckCommand._create_failure(error)

        for command, result in results.items():
            if result.output:
                heading = Style.Bold.apply(
                    f"== {command}{heading_suffix} ==", has_colors=options.has_colors
                )
                print(f"{heading}\n{result.output}")

        return results

    @staticmethod
    def _create_failure(error: Error) -> Tool.Result:
        return Tool.Result(Tool.Status.Failed, f"Error: {error}\n")

    @classmethod
    def _print_summary(
        cls, results: dict[str, Tool.Result], options: Tool.Options
    ) -> None:
        width = max(map(len, results)) + 4
        print(Style.Bold.apply("== Summary ==", has_colors=options.has_colors))

        for command, result in results.items():
            status = cls._STATUS_STYLES[result.status].apply(
                result.status.value, has_colors=options.has_colors
            )
            print(f"{command:<{width}}{status}")

        if not options.fix and any(
            results[command].status is Tool.Status.Findings
            for tool in cls._TOOLS
            if tool.CAN_FIX
            for command in tool.COMMANDS
        ):
            print(
                f"\nRun '{constants.PROGRAM_NAME} {cls.NAME} --fix' to apply any "
                "available fixes."
            )

    @override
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
            choices=[scope.value for scope in Tool.Scope],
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
