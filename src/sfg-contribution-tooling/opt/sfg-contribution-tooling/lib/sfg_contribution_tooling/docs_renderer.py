from __future__ import annotations

import json
import posixpath
from typing import TYPE_CHECKING, Any, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.binary import Binary
from sfg_contribution_tooling.errors import Error

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.docs import Docs


class DocsRenderer:
    """Writes the links of one topic as plain text, parsing the topic with rumdl.

    A link becomes 'text (target)', or the quoted target alone if its text is the
    target. The target is the docs command of another topic, the path of an
    installed file or a URL. Links to sections of the same topic keep only their
    text, and images only their alt text.
    """

    # Content between the guards is left out, e.g. badges that only make sense
    # rendered.
    _OMIT_START: ClassVar[str] = "<!-- docs: omit -->"
    _OMIT_END: ClassVar[str] = "<!-- docs: end -->"

    # Repository directory of the topics, and the installed directories of other
    # files.
    _DOCS_REPOSITORY_DIRECTORY: ClassVar[str] = "contributing"
    _INSTALLED_REPOSITORY_DIRECTORIES: ClassVar[dict[str, Path]] = {
        "contributing/config": constants.CONFIG_DIRECTORY,
        "src/sfg-contribution-tooling/opt/sfg-contribution-tooling": (
            constants.INSTALL_PREFIX
        ),
    }

    def __init__(self, docs: Docs, topic: str) -> None:
        self._docs = docs
        self._topic = topic
        # Relative links resolve against the place of the topic in the repository.
        self._repository_path = (
            f"{self._DOCS_REPOSITORY_DIRECTORY}/{docs.get_relative_path(topic)}"
        )

    def render(self, text: str, width: int | None = None) -> str:
        """Render a topic as Markdown for the terminal.

        Args:
            text: The topic.
            width: Width to wrap paragraphs, list items and block quotes to, or None
                to keep each on one line. Code blocks and tables are not wrapped.

        Returns:
            The topic with its links written as plain text.

        Raises:
            Error: If an omit guard of the topic is not closed or not opened, or if
                rumdl fails.
        """
        text = self._remove_omitted(text)
        # Turns reference links, autolinks and bare URLs into inline links, so that
        # only those are left to rewrite.
        text = self._run_rumdl(
            ["fmt"],
            text,
            ["MD034", "MD054"],
            [
                "MD054.full=false",
                "MD054.collapsed=false",
                "MD054.shortcut=false",
                "MD054.autolink=false",
            ],
        )
        # With inline links forbidden as well, rumdl reports the range of each.
        text = self._rewrite_links(
            text,
            self._find_warnings(
                text, ["MD054"], ["MD054.inline=false", "MD054.url-inline=false"]
            ),
        )
        # Only checked now, as rumdl takes link text like [CMake] for a use of the
        # definition [cmake].
        unused_definitions = self._find_warnings(text, ["MD053"], [])
        text = DocsRenderer._remove_lines(
            text, {warning["line"] for warning in unused_definitions}
        )
        # Collapses the blank lines left behind and aligns the tables, as rewritten
        # links change the widths of their cells.
        rules = ["MD012", "MD047", "MD060"]
        options = ['MD060.style="aligned"']

        if width is not None:
            rules.append("MD013")
            options += [f"MD013.line-length={width}", "MD013.reflow=true"]

        return self._run_rumdl(["fmt"], text, rules, options)

    @staticmethod
    def _run_rumdl(
        args: list[str],
        text: str,
        rules: list[str],
        options: list[str],
        allowed_statuses: tuple[int, ...] = (0,),
    ) -> str:
        """Run rumdl on text with only some rules, without a configuration file."""
        process = Binary("rumdl").run(
            [
                *args,
                "--stdin",
                "--no-config",
                "--enable",
                ",".join(rules),
                *(argument for option in options for argument in ("--config", option)),
            ],
            text=text,
            allowed_statuses=allowed_statuses,
        )
        return process.stdout

    @staticmethod
    def _find_warnings(
        text: str, rules: list[str], options: list[str]
    ) -> list[dict[str, Any]]:
        args = ["check", "--output-format", "json"]
        # Exits with status 1 if it reports anything.
        return json.loads(DocsRenderer._run_rumdl(args, text, rules, options, (0, 1)))

    @staticmethod
    def _strip_title(destination: str) -> str:
        destination = destination.strip()

        if destination.startswith("<"):
            return destination[1:].partition(">")[0]

        return destination.split(maxsplit=1)[0] if destination else ""

    @staticmethod
    def _format_link(text: str, target: str | None) -> str:
        if target is None:
            return text

        if not text or text == target:
            return f'"{target}"'

        return f"{text} ({target})"

    @staticmethod
    def _remove_lines(text: str, line_numbers: set[int]) -> str:
        return "".join(
            line
            for number, line in enumerate(text.splitlines(keepends=True), start=1)
            if number not in line_numbers
        )

    def _remove_omitted(self, text: str) -> str:
        kept: list[str] = []
        is_omitting = False

        for line in text.splitlines(keepends=True):
            if line.strip() == self._OMIT_START:
                if is_omitting:
                    raise Error(
                        f"'{self._OMIT_START}' is already open in the topic '{self._topic}'."
                    )

                is_omitting = True
            elif line.strip() == self._OMIT_END:
                if not is_omitting:
                    raise Error(
                        f"'{self._OMIT_END}' has no '{self._OMIT_START}' in the topic '{self._topic}'."
                    )

                is_omitting = False
            elif not is_omitting:
                kept.append(line)

        if is_omitting:
            raise Error(
                f"'{self._OMIT_START}' has no '{self._OMIT_END}' in the topic '{self._topic}'."
            )

        return "".join(kept)

    def _rewrite_links(self, text: str, warnings: list[dict[str, Any]]) -> str:
        """Rewrite the links that rumdl reported with their range.

        A link containing an image is reported without a range and stays unchanged.

        Args:
            text: The topic, with only inline links.
            warnings: The warnings of rumdl.

        Returns:
            The topic with the reported links rewritten.
        """
        ranges = [
            (warning["fix"]["range"]["start"], warning["fix"]["range"]["end"])
            for warning in warnings
            if "fix" in warning
        ]
        # The ranges count bytes, and rewriting from the end keeps those before valid.
        data = text.encode()

        for start, end in sorted(ranges, reverse=True):
            link = self._rewrite_link(data[start:end].decode())
            data = data[:start] + link.encode() + data[end:]

        return data.decode()

    def _rewrite_link(self, link: str) -> str:
        """Rewrite an inline link or image.

        Args:
            link: The link, '[text](destination)' with an optional title, or the
                image, '![alt](source)'.

        Returns:
            The link as plain text, or the alt text of the image.
        """
        # The destination cannot contain '](', the text can, e.g. in a code span.
        text, _, destination = (
            link.removeprefix("!").removeprefix("[").removesuffix(")").rpartition("](")
        )

        if link.startswith("!"):
            return text

        target = self._resolve_link(DocsRenderer._strip_title(destination))
        return DocsRenderer._format_link(text, target)

    def _resolve_link(self, destination: str) -> str | None:
        """Get the target of a link destination.

        Args:
            destination: Destination of the link, absolute or relative to the topic.

        Returns:
            The target, or None for a section of the same topic or no destination.
        """
        if "://" in destination or destination.startswith("mailto:"):
            return destination

        path, _, fragment = destination.partition("#")

        if not path:
            return None

        repository_path = posixpath.normpath(
            posixpath.join(posixpath.dirname(self._repository_path), path)
        )
        docs_prefix = f"{self._DOCS_REPOSITORY_DIRECTORY}/"

        if repository_path.startswith(docs_prefix) and repository_path.endswith(".md"):
            topic = self._docs.get_topic(repository_path.removeprefix(docs_prefix))

            if topic in self._docs.topics:
                return f"{constants.PROGRAM_NAME} docs {topic}"

        for (
            directory,
            install_directory,
        ) in self._INSTALLED_REPOSITORY_DIRECTORIES.items():
            if repository_path.startswith(f"{directory}/"):
                install_path = install_directory / repository_path.removeprefix(
                    f"{directory}/"
                )

                if install_path.exists():
                    return str(install_path)

        url = f"{constants.REPOSITORY_URL}/{repository_path}"
        return f"{url}#{fragment}" if fragment else url
