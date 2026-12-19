from __future__ import annotations

import textwrap
from typing import TYPE_CHECKING

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.commands.command import Command

if TYPE_CHECKING:
    import argparse

    from sfg_contribution_tooling.docs import Docs


class DocsCommand(Command):
    """Prints a guide of the contribution guidelines, or lists the guides."""

    name = "docs"
    help = "list the contribution guidelines or print one"
    description = textwrap.dedent("""\
        Prints a guide of the contribution guidelines as Markdown, or lists the
        guides if no topic is given.

        Links are written as the link text followed by the target in parentheses:
        The docs command of another guide, the path of an installed file or a URL.
    """)

    def __init__(self, docs: Docs) -> None:
        self._docs = docs

    def run(self, args: argparse.Namespace) -> int:
        if args.topic is not None:
            print(self._docs.render(args.topic), end="")
            return 0

        width = max(len(topic) for topic in self._docs.topics)
        print("Guides of the contribution guidelines:\n")

        for topic in self._docs.topics:
            print(f"  {topic.ljust(width)}  {self._docs.get_title(topic)}")

        print(f"\nPrint a guide with '{constants.PROGRAM_NAME} docs TOPIC'.")
        return 0

    def _add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "topic",
            nargs="?",
            choices=self._docs.topics,
            metavar="TOPIC",
            help=f"guide to print: {', '.join(self._docs.topics)}",
        )
