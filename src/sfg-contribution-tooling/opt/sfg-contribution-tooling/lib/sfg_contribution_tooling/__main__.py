"""Set up and check a repository for the SFG contribution guidelines."""

from __future__ import annotations

import argparse
import io
import sys

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.commands.check_command import CheckCommand
from sfg_contribution_tooling.commands.command import Command
from sfg_contribution_tooling.commands.docs_command import DocsCommand
from sfg_contribution_tooling.commands.fix_command import FixCommand
from sfg_contribution_tooling.commands.init_command import InitCommand
from sfg_contribution_tooling.commands.update_command import UpdateCommand
from sfg_contribution_tooling.docs import Docs
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.language_setups import LanguageSetups


def create_parser(commands: list[Command]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=constants.PROGRAM_NAME, description=__doc__)
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {constants.VERSION}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    for command in commands:
        command.register_with(subparsers)

    return parser


def main() -> int:
    # Keeps the order of stdout and stderr in logs, where stdout is not a terminal. The
    # output of the tools can have characters that the encoding of stdout lacks.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(line_buffering=True, errors="backslashreplace")

    try:
        language_setups = LanguageSetups.read(constants.LANGUAGE_SETUPS_FILE)
        commands: list[Command] = [
            InitCommand(language_setups),
            UpdateCommand(language_setups),
            CheckCommand(),
            FixCommand(),
            DocsCommand(Docs(constants.DOCS_DIRECTORY)),
        ]
        args = create_parser(commands).parse_args()
        command: Command = args.selected_command
        return command.run(args)
    except Error as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
