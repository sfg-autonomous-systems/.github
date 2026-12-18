from __future__ import annotations

import json
import posixpath
import subprocess
from typing import TYPE_CHECKING, Any

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.errors import Error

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
        return _Renderer(self, topic).render(self._read(topic))

    def _read(self, topic: str) -> str:
        return (self._directory / self._relative_paths[topic]).read_text(
            encoding="utf-8"
        )


# Content between the guards is left out, e.g. badges that only make sense rendered.
_OMIT_START = "<!-- docs: omit -->"
_OMIT_END = "<!-- docs: end -->"

# Repository directory of the guides, and the installed directories of other files.
_DOCS_REPOSITORY_DIRECTORY = "contributing"
_INSTALLED_REPOSITORY_DIRECTORIES = {
    "contributing/config": constants.CONFIG_DIRECTORY,
    "src/sfg-contribution-tooling/opt/sfg-contribution-tooling": (
        constants.INSTALL_PREFIX
    ),
}


class _Renderer:
    """Writes the links of one guide as plain text, parsing the guide with rumdl.

    A link becomes "text (target)", or the quoted target alone if its text is the
    target. The target is the docs command of another guide, the path of an
    installed file or a URL. Links to sections of the same guide keep only their
    text, and images only their alt text.
    """

    def __init__(self, docs: Docs, topic: str) -> None:
        self._docs = docs
        self._topic = topic
        # Relative links resolve against the place of the guide in the repository.
        self._repository_path = (
            f"{_DOCS_REPOSITORY_DIRECTORY}/{docs.get_relative_path(topic)}"
        )

    def render(self, text: str) -> str:
        text = self._omit(text)
        # Turns reference links, autolinks and bare URLs into inline links, so that
        # only those are left to rewrite.
        text = _run_rumdl(
            "fmt",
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
            _check_with_rumdl(
                text, "MD054", ["MD054.inline=false", "MD054.url-inline=false"]
            ),
        )
        # Only checked now, as rumdl takes link text like [CMake] for a use of the
        # definition [cmake].
        unused_definitions = _check_with_rumdl(text, "MD053", [])
        text = _remove_lines(text, {warning["line"] for warning in unused_definitions})
        # Collapses the blank lines left behind and aligns the tables, as rewritten
        # links change the widths of their cells.
        return _run_rumdl(
            "fmt", text, ["MD012", "MD047", "MD060"], ['MD060.style="aligned"']
        )

    def _omit(self, text: str) -> str:
        kept: list[str] = []
        is_omitting = False

        for line in text.splitlines(keepends=True):
            if line.strip() == _OMIT_START:
                if is_omitting:
                    raise Error(f"{self._topic}: '{_OMIT_START}' is already open")

                is_omitting = True
            elif line.strip() == _OMIT_END:
                if not is_omitting:
                    raise Error(f"{self._topic}: '{_OMIT_END}' has no '{_OMIT_START}'")

                is_omitting = False
            elif not is_omitting:
                kept.append(line)

        if is_omitting:
            raise Error(f"{self._topic}: '{_OMIT_START}' has no '{_OMIT_END}'")

        return "".join(kept)

    def _rewrite_links(self, text: str, warnings: list[dict[str, Any]]) -> str:
        """Rewrite the links that rumdl reported with their range.

        A link containing an image is reported without a range and stays unchanged.

        Args:
            text: The guide, with only inline links.
            warnings: The warnings of rumdl.

        Returns:
            The guide with the reported links rewritten.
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
            link: The link, "[text](destination)" with an optional title, or the
                image, "![alt](source)".

        Returns:
            The link as plain text, or the alt text of the image.
        """
        # The destination cannot contain "](", the text can, e.g. in a code span.
        text, _, destination = (
            link.removeprefix("!").removeprefix("[").removesuffix(")").rpartition("](")
        )

        if link.startswith("!"):
            return text

        return _format_link(text, self._resolve(_strip_title(destination)))

    def _resolve(self, destination: str) -> str | None:
        """Get the target of a link destination.

        Args:
            destination: Destination of the link, absolute or relative to the guide.

        Returns:
            The target, or None for a section of the same guide or no destination.
        """
        if "://" in destination or destination.startswith("mailto:"):
            return destination

        path, _, fragment = destination.partition("#")

        if not path:
            return None

        repository_path = posixpath.normpath(
            posixpath.join(posixpath.dirname(self._repository_path), path)
        )
        docs_prefix = f"{_DOCS_REPOSITORY_DIRECTORY}/"

        if repository_path.startswith(docs_prefix) and repository_path.endswith(".md"):
            topic = Docs.topic_of(repository_path.removeprefix(docs_prefix))

            if topic in self._docs.topics:
                return f"{constants.PROGRAM_NAME} docs {topic}"

        for directory, install_directory in _INSTALLED_REPOSITORY_DIRECTORIES.items():
            if repository_path.startswith(f"{directory}/"):
                install_path = install_directory / repository_path.removeprefix(
                    f"{directory}/"
                )

                if install_path.exists():
                    return str(install_path)

        url = f"{constants.REPOSITORY_URL}/{repository_path}"
        return f"{url}#{fragment}" if fragment else url


def _run_rumdl(
    command: str,
    text: str,
    rules: list[str],
    options: list[str],
    extra_args: list[str] | None = None,
) -> str:
    """Run the shipped rumdl on Markdown, ignoring any rumdl configuration around.

    Args:
        command: Either "fmt", which prints the fixed Markdown, or "check".
        text: The Markdown.
        rules: The only rules to run.
        options: Options of the rules, e.g. "MD054.full=false".
        extra_args: Further arguments.

    Returns:
        The output of rumdl.

    Raises:
        Error: If rumdl fails.
    """
    args = [
        str(constants.RUMDL_BINARY),
        command,
        "--stdin",
        "--no-config",
        "--enable",
        ",".join(rules),
    ]

    for option in options:
        args += ["--config", option]

    result = subprocess.run(
        [*args, *(extra_args or [])],
        input=text,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )

    # Only the check exits with status 1, if it reports anything.
    if result.returncode not in ((0, 1) if command == "check" else (0,)):
        raise Error(f"rumdl failed with status {result.returncode}: {result.stderr}")

    return result.stdout


def _check_with_rumdl(text: str, rule: str, options: list[str]) -> list[dict[str, Any]]:
    """Check Markdown with one rule of the shipped rumdl.

    Args:
        text: The Markdown.
        rule: The rule.
        options: Options of the rule.

    Returns:
        The warnings, as rumdl writes them in JSON.

    Raises:
        Error: If rumdl fails.
    """
    return json.loads(
        _run_rumdl("check", text, [rule], options, ["--output-format", "json"])
    )


def _strip_title(destination: str) -> str:
    destination = destination.strip()

    if destination.startswith("<"):
        return destination[1:].partition(">")[0]

    return destination.split(maxsplit=1)[0] if destination else ""


def _format_link(text: str, target: str | None) -> str:
    if target is None:
        return text

    if not text or text == target:
        return f'"{target}"'

    return f"{text} ({target})"


def _remove_lines(text: str, line_numbers: set[int]) -> str:
    return "".join(
        line
        for number, line in enumerate(text.splitlines(keepends=True), start=1)
        if number not in line_numbers
    )
