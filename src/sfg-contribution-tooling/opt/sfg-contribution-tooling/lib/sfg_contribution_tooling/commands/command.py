from __future__ import annotations

import abc
import argparse
import shutil
import textwrap
from typing import ClassVar

from sfg_contribution_tooling.compatibility import override


class Command(abc.ABC):
    """A command of the command line interface with its arguments and help."""

    class HelpFormatter(argparse.RawDescriptionHelpFormatter):
        """Keeps the line breaks of descriptions, which are written for 80 columns.

        The help of the arguments is wrapped to the same width, as argparse otherwise
        fills the whole terminal with it.
        """

        def __init__(self, prog: str) -> None:
            super().__init__(
                prog, width=min(shutil.get_terminal_size().columns - 2, 79)
            )

        @override
        def _split_lines(self, text: str, width: int) -> list[str]:
            # Like argparse, but keeps names such as 'github-actions' on one line.
            text = self._whitespace_matcher.sub(" ", text).strip()
            return textwrap.wrap(text, width, break_on_hyphens=False)

    NAME: ClassVar[str]
    HELP: ClassVar[str]
    DESCRIPTION: ClassVar[str]

    @abc.abstractmethod
    def run(self, args: argparse.Namespace) -> int:
        """Run the command and return its exit status.

        Args:
            args: The parsed command line arguments.

        Returns:
            The exit status.

        Raises:
            Error: If the command fails.
        """

    def register_with(
        self, subparsers: argparse._SubParsersAction[argparse.ArgumentParser]
    ) -> None:
        """Add a parser for the command to the subparsers, selected by its name.

        Args:
            subparsers: Subparsers of the main parser.
        """
        parser = subparsers.add_parser(
            self.NAME,
            help=self.HELP,
            description=self.DESCRIPTION,
            formatter_class=Command.HelpFormatter,
        )
        self._add_arguments(parser)

        # Puts the command into the parsed arguments, so that the main function can call
        # the run method without additional if statements for each command.
        parser.set_defaults(selected_command=self)

    @staticmethod
    def _add_languages_argument(
        parser: argparse.ArgumentParser, language_keys: list[str], help_text_prefix: str
    ) -> None:
        """Add the '--languages' option, which takes the languages as one value.

        Args:
            parser: Parser of the command.
            language_keys: Keys the option can choose.
            help_text_prefix: Start of the help text.
        """
        Command._add_names_argument(
            parser,
            "--languages",
            "language",
            language_keys,
            f"{help_text_prefix}, separated by spaces (default: all)",
        )

    @staticmethod
    def _add_names_argument(
        parser: argparse.ArgumentParser,
        option: str,
        noun: str,
        names: list[str],
        help_text_prefix: str,
    ) -> None:
        """Add an option that takes several names as one value, separated by spaces.

        The parsed value is the list of chosen names without duplicates, or None if the
        option is not given.

        Args:
            parser: Parser of the command.
            option: The option, such as '--languages'.
            noun: What a name stands for, in the singular.
            names: Names the option can choose.
            help_text_prefix: Start of the help text, which the names are appended to.
        """
        choices = ", ".join(f"'{name}'" for name in names)

        def parse_names(value: str) -> list[str]:
            selected_names = list(dict.fromkeys(value.split()))

            if not selected_names:
                raise argparse.ArgumentTypeError(f"expected at least one {noun}")

            unknown = [name for name in selected_names if name not in names]

            if unknown:
                unknown_text = ", ".join(f"'{name}'" for name in unknown)
                raise argparse.ArgumentTypeError(
                    f"unknown {noun if len(unknown) == 1 else f'{noun}s'} "
                    f"{unknown_text} (choose from {choices})"
                )

            return selected_names

        parser.add_argument(
            option,
            type=parse_names,
            metavar=f'"{noun.upper()} ..."',
            help=f"{help_text_prefix}: {choices}",
        )

    @abc.abstractmethod
    def _add_arguments(self, parser: argparse.ArgumentParser) -> None:
        """Add the arguments of the command.

        Args:
            parser: Parser of the command.
        """
