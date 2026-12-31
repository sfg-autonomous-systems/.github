from __future__ import annotations

import shutil
import sys
import textwrap
from typing import TYPE_CHECKING

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.commands.command import Command
from sfg_contribution_tooling.compatibility import override

if TYPE_CHECKING:
    import argparse

    from sfg_contribution_tooling.docs import Docs


class DocsCommand(Command):
    """Prints a topic of the contribution guidelines, or lists the topics."""

    NAME = "docs"
    HELP = "list the contribution guidelines or print one"
    DESCRIPTION = textwrap.dedent("""\
        Prints a topic of the contribution guidelines as Markdown, or lists the
        topics with their descriptions if no topic is given.

        Links are written as the link text followed by the target in parentheses:
        The docs command of another topic, the path of an installed file or a URL.
    """)

    def __init__(self, docs: Docs) -> None:
        self._docs = docs

    @override
    def run(self, args: argparse.Namespace) -> int:
        # Piped output keeps each paragraph on one line, for agents and pagers.
        width = shutil.get_terminal_size().columns if sys.stdout.isatty() else None

        if args.topic is not None:
            print(self._docs.render(args.topic, width), end="")
            return 0

        description_indent = " " * 6
        print("Topics of the contribution guidelines:\n")

        for topic in self._docs.topics:
            description = self._docs.get_description(topic)
            print(f"  '{topic}'")
            print(
                description_indent + description
                if width is None
                else textwrap.fill(
                    description,
                    width=width,
                    initial_indent=description_indent,
                    subsequent_indent=description_indent,
                )
            )

        print(f"\nPrint a topic with '{constants.PROGRAM_NAME} docs TOPIC'.")
        return 0

    @override
    def _add_arguments(self, parser: argparse.ArgumentParser) -> None:
        topics = ", ".join(f"'{topic}'" for topic in self._docs.topics)
        parser.add_argument(
            "topic",
            nargs="?",
            choices=self._docs.topics,
            metavar="TOPIC",
            help=f"topic to print: {topics}",
        )
