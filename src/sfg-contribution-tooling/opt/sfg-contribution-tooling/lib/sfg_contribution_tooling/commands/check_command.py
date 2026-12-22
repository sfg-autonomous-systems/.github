from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING

from sfg_contribution_tooling.commands.tools_command import ToolsCommand

if TYPE_CHECKING:
    import argparse


class CheckCommand(ToolsCommand):
    """Runs the linters and formatters without changing any file."""

    name = "check"
    help = "run the linters and formatters without changing any file"
    description = textwrap.dedent("""\
        Runs the linters and formatters on files and directories and reports their
        findings. Never changes files.

        Each tool uses its configuration file in the repository. A missing one is an
        error if there are files of its language, and one that differs from the shipped
        file is a warning. Submodules are skipped unless a path inside one is given.

        Exits with status 0 if there are no findings, 1 if there are findings, and 2 if
        a tool failed or a configuration file is missing or invalid.
    """)

    _applies_fixes = False

    def _add_arguments(self, parser: argparse.ArgumentParser) -> None:
        super()._add_arguments(parser)
        parser.add_argument(
            "--diff",
            action="store_true",
            help="show the changes the fix command would make",
        )
