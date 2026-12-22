"""Set up and check a repository for the SFG contribution guidelines."""

from __future__ import annotations

import argparse
import io
import os
import sys
import traceback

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


def discard_output() -> None:
    """Discard all further output after the reader closed the pipe, such as 'head'.

    Otherwise, Python fails again when it flushes the rest of the output on exit.
    """
    null_device = os.open(os.devnull, os.O_WRONLY)

    for stream in (sys.stdout, sys.stderr):
        os.dup2(null_device, stream.fileno())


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
    # Status 1 stands for findings or differences, so other errors have status 2.
    except BrokenPipeError:
        discard_output()
        return 2
    except Exception:  # noqa: BLE001 - Only changes the exit status.
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
