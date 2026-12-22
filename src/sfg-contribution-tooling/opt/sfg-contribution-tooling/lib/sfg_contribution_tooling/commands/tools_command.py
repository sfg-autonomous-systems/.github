from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.commands.command import Command
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.repository import Repository
from sfg_contribution_tooling.tool_runner import ToolRunner
from sfg_contribution_tooling.tools.options import Options
from sfg_contribution_tooling.tools.scope import Scope

if TYPE_CHECKING:
    import argparse


class ToolsCommand(Command):
    """A command that runs the tools on files and directories."""

    _applies_fixes: ClassVar[bool]

    def run(self, args: argparse.Namespace) -> int:
        options = Options(
            scopes=frozenset(Scope) if args.scope is None else frozenset({args.scope}),
            shows_diff=getattr(args, "diff", False),
            has_colors=sys.stdout.isatty() and not os.environ.get("NO_COLOR"),
        )

        try:
            repositories = Repository.find_all(
                [Path(path) for path in args.paths], is_recursive=args.recursive
            )
            return ToolRunner(
                repositories,
                args.skip or [],
                options,
                applies_fixes=self._applies_fixes,
            ).run()
        except Error as error:
            # Status 1 stands for findings.
            print(f"Error: {error}", file=sys.stderr)
            return 2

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
            type=Scope,
            choices=list(Scope),
            metavar=f"{{{','.join(scope.value for scope in Scope)}}}",
            help="run only linters or only formatters (default: both)",
        )
        self._add_names_argument(
            parser,
            "--skip",
            "tool",
            [tool.name for tool in ToolRunner.TOOLS],
            "tools to skip, separated by spaces",
        )
        parser.add_argument(
            "--no-recursive",
            dest="recursive",
            action="store_false",
            help="do not search the subdirectories of directories",
        )
