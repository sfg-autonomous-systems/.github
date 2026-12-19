from __future__ import annotations

from typing import TYPE_CHECKING

from sfg_contribution_tooling.docs_renderer import DocsRenderer

if TYPE_CHECKING:
    from pathlib import Path


class Docs:
    """The guides of the contribution guidelines, each a topic named by its path.

    A topic is the path of the guide relative to the docs directory, without the .md
    suffix and with dashes instead of underscores, e.g. style/c-cpp.
    """

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._relative_paths = {
            Docs.topic_of(relative_path): relative_path
            for relative_path in sorted(
                filepath.relative_to(directory).as_posix()
                for filepath in directory.rglob("*.md")
            )
        }

    @property
    def topics(self) -> list[str]:
        return list(self._relative_paths)

    @staticmethod
    def topic_of(relative_path: str) -> str:
        """Get the topic of a guide.

        Args:
            relative_path: Path of the guide relative to the docs directory, with
                forward slashes.

        Returns:
            The topic.
        """
        return relative_path.removesuffix(".md").replace("_", "-")

    def get_relative_path(self, topic: str) -> str:
        """Get the path of a guide relative to the docs directory.

        Args:
            topic: Topic of the guide.

        Returns:
            The path, with forward slashes.
        """
        return self._relative_paths[topic]

    def get_title(self, topic: str) -> str:
        """Get the first level-one heading of a guide.

        Args:
            topic: Topic of the guide.

        Returns:
            The heading without its marker, or the topic if the guide has none.
        """
        for line in self._read(topic).splitlines():
            if line.startswith("# "):
                return line.removeprefix("# ").strip()

        return topic

    def render(self, topic: str) -> str:
        """Render a guide as Markdown for the terminal.

        Args:
            topic: Topic of the guide.

        Returns:
            The guide with its links written as plain text.

        Raises:
            Error: If an omit guard of the guide is not closed or not opened, or if
                rumdl fails.
        """
        return DocsRenderer(self, topic).render(self._read(topic))

    def _read(self, topic: str) -> str:
        return (self._directory / self._relative_paths[topic]).read_text(
            encoding="utf-8"
        )
