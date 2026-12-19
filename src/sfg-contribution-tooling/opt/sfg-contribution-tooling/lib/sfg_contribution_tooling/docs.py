from __future__ import annotations

from typing import TYPE_CHECKING

from sfg_contribution_tooling.docs_renderer import DocsRenderer

if TYPE_CHECKING:
    from pathlib import Path


class Docs:
    """The topics of the contribution guidelines, one Markdown file each.

    A topic is named by the path of its file relative to the docs directory, without
    the .md suffix and with dashes instead of underscores, e.g. style/c-cpp.
    """

    @property
    def topics(self) -> list[str]:
        return list(self._relative_paths)

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._relative_paths = {
            Docs.topic_of(relative_path): relative_path
            for relative_path in sorted(
                filepath.relative_to(directory).as_posix()
                for filepath in directory.rglob("*.md")
            )
        }

    @staticmethod
    def topic_of(relative_path: str) -> str:
        """Get the name of a topic from the path of its file.

        Args:
            relative_path: Path of the file relative to the docs directory, with
                forward slashes.

        Returns:
            The name of the topic.
        """
        return relative_path.removesuffix(".md").replace("_", "-")

    def get_relative_path(self, topic: str) -> str:
        """Get the path of the file of a topic relative to the docs directory.

        Args:
            topic: Name of the topic.

        Returns:
            The path, with forward slashes.
        """
        return self._relative_paths[topic]

    def get_title(self, topic: str) -> str:
        """Get the first level-one heading of a topic.

        Args:
            topic: Name of the topic.

        Returns:
            The heading without its marker, or the name if the topic has none.
        """
        for line in self._read(topic).splitlines():
            if line.startswith("# "):
                return line.removeprefix("# ").strip()

        return topic

    def get_description(self, topic: str) -> str:
        """Get the first sentence of the paragraph below the title of a topic.

        Args:
            topic: Name of the topic.

        Returns:
            The sentence with its links written as plain text, or an empty string if
            a heading follows the title directly.

        Raises:
            Error: If rendering the topic fails.
        """
        paragraph: list[str] = []
        is_below_title = False

        for line in self.render(topic).splitlines():
            if not is_below_title:
                is_below_title = line.startswith("# ")
            elif line.startswith("#") or (paragraph and not line.strip()):
                break
            elif line.strip() and not line.startswith("<!--"):
                paragraph.append(line.strip())

        text = " ".join(paragraph)
        sentence, separator, _ = text.partition(". ")
        return f"{sentence}." if separator else text

    def render(self, topic: str, width: int | None = None) -> str:
        """Render a topic as Markdown for the terminal.

        Args:
            topic: Name of the topic.
            width: Width to wrap paragraphs, list items and block quotes to, or None
                to keep each on one line. Code blocks and tables are not wrapped.

        Returns:
            The topic with its links written as plain text.

        Raises:
            Error: If an omit guard of the topic is not closed or not opened, or if
                rumdl fails.
        """
        return DocsRenderer(self, topic).render(self._read(topic), width)

    def _read(self, topic: str) -> str:
        return (self._directory / self._relative_paths[topic]).read_text(
            encoding="utf-8"
        )
