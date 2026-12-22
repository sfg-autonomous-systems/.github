"""Docs suite: Listing and printing the topics of the contribution guidelines."""

from __future__ import annotations

import itertools
import re
import unittest
from pathlib import Path

from tests.support import PROGRAM_NAME, REPOSITORY_ROOT, CliTestCase

CONTRIBUTING_DIRECTORY = REPOSITORY_ROOT / "contributing"

# The topics of the repository, which the package must ship.
TOPICS = sorted(
    filepath.relative_to(CONTRIBUTING_DIRECTORY)
    .as_posix()
    .removesuffix(".md")
    .replace("_", "-")
    for filepath in CONTRIBUTING_DIRECTORY.rglob("*.md")
    if not filepath.is_relative_to(CONTRIBUTING_DIRECTORY / "config")
)

FENCED_CODE_BLOCK = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
CODE_SPAN = re.compile(r"(`+).*?\1")
MARKDOWN_LINK_SYNTAX = re.compile(
    r"\]\(|\]\[|^\[[^\]]+\]:|<https?://|<!-- docs:", re.MULTILINE
)
DOCS_COMMAND_TARGET = re.compile(rf"\({PROGRAM_NAME} docs ([^)]+)\)")
INSTALLED_FILE_TARGET = re.compile(rf"\((/opt/{PROGRAM_NAME}/[^)]+)\)")


class DocsTest(CliTestCase):
    def test_docs_lists_topics(self) -> None:
        """Without a topic, docs lists exactly the topics of the repository."""
        result = self.run_cli("docs")
        listed = [
            line.split()[0]
            for line in result.stdout.splitlines()
            if line.startswith("  ") and not line.startswith("   ")
        ]

        self.assertEqual(listed, TOPICS)

    def test_docs_lists_descriptions(self) -> None:
        """Every listed topic has a description of one sentence below its title."""
        entries = re.split(r"(?m)^  (?=\S)", self.run_cli("docs").stdout)[1:]

        for topic, entry in zip(TOPICS, entries):
            with self.subTest(topic=topic):
                description = " ".join(entry.split("\n\n")[0].splitlines()[1:])

                self.assertTrue(description.strip().endswith("."), entry)

    def test_docs_prints_topic(self) -> None:
        """A topic prints its file, starting with the first line of the file."""
        heading = (
            (CONTRIBUTING_DIRECTORY / "style" / "c_cpp.md").read_text().splitlines()[0]
        )
        result = self.run_cli("docs", "style/c-cpp")

        self.assertEqual(result.stdout.splitlines()[0], heading)

    def test_docs_rejects_unknown_topic(self) -> None:
        """An unknown topic exits with status 2 and names the topics to choose from."""
        result = self.run_cli("docs", "unknown", expected_status=2)

        self.assertIn("style/c-cpp", result.stderr)

    def test_docs_rewrites_all_links(self) -> None:
        """No topic prints Markdown link syntax or a guard outside code."""
        for topic in TOPICS:
            with self.subTest(topic=topic):
                prose = CODE_SPAN.sub(
                    "", FENCED_CODE_BLOCK.sub("", self.run_cli("docs", topic).stdout)
                )

                self.assertIsNone(MARKDOWN_LINK_SYNTAX.search(prose))
                self.assertNotIn("img.shields.io", prose)

    def test_docs_links_point_to_installed_targets(self) -> None:
        """Every docs command printed as a target names a topic, every path exists."""
        for topic in TOPICS:
            with self.subTest(topic=topic):
                output = self.run_cli("docs", topic).stdout

                for linked_topic in DOCS_COMMAND_TARGET.findall(output):
                    self.assertIn(linked_topic, TOPICS)

                for path in INSTALLED_FILE_TARGET.findall(output):
                    self.assertTrue(Path(path).is_file(), path)

    def test_docs_aligns_tables(self) -> None:
        """All rows of each printed table have the same width."""
        output = self.run_cli("docs", "code-style-and-tooling-guidelines").stdout
        tables = [
            list(lines)
            for is_table, lines in itertools.groupby(
                output.splitlines(), key=lambda line: line.startswith("|")
            )
            if is_table
        ]

        self.assertTrue(tables)

        for rows in tables:
            with self.subTest(table=rows[0]):
                self.assertEqual({len(row) for row in rows}, {len(rows[0])})

    def test_help_mentions_docs(self) -> None:
        """The top-level help lists the docs command with what it does."""
        result = self.run_cli("--help")

        self.assertRegex(
            result.stdout,
            r"(?m)^ +docs +list the contribution guidelines or print one$",
        )


if __name__ == "__main__":
    unittest.main()
