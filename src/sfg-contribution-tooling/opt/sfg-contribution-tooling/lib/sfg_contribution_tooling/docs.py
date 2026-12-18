from __future__ import annotations

import posixpath
import re
from typing import TYPE_CHECKING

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

    def get_title(self, topic: str) -> str:
        """Get the first level-one heading of a guide.

        Args:
            topic: Topic of the guide.

        Returns:
            The heading without its marker, or the topic if the guide has none.
        """
        for line, is_code in _split_code(self._read(topic)):
            if not is_code and line.startswith("# "):
                return line.removeprefix("# ").strip()

        return topic

    def render(self, topic: str) -> str:
        """Render a guide as Markdown for the terminal.

        Args:
            topic: Topic of the guide.

        Returns:
            The guide with its links written as plain text.

        Raises:
            Error: If an omit guard of the guide is not closed or not opened.
        """
        return _Renderer(self, topic).render(self._read(topic))

    def get_relative_path(self, topic: str) -> str:
        """Get the path of a guide relative to the docs directory.

        Args:
            topic: Topic of the guide.

        Returns:
            The path, with forward slashes.
        """
        return self._relative_paths[topic]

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

_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_DEFINITION = re.compile(
    r" {0,3}\[(?P<label>[^\]]+)\]:\s*(?P<destination><[^>]*>|\S+)"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*"
)
_CODE_SPAN = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
_TOKEN = re.compile(r"\x00(\d+)\x00")
_SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:")

# The target of an image only matters when rendered, so it is not captured.
_IMAGE_TARGET = r"(?:\([^)]*\)|\[[^\]]*\])"
_LINK_TARGET = (
    r"(?:\(\s*(?P<destination><[^>]*>|[^\s()]+)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
    r"|\[(?P<label>[^\]]*)\])"
)
_LINKED_IMAGE = re.compile(
    r"\[!\[(?P<text>[^\]]*)\]" + _IMAGE_TARGET + r"\]" + _LINK_TARGET
)
_IMAGE = re.compile(r"!\[(?P<text>[^\]]*)\]" + _IMAGE_TARGET)
_LINK = re.compile(r"\[(?P<text>[^\]]*)\]" + _LINK_TARGET)
_SHORTCUT_LINK = re.compile(r"\[(?P<text>[^\]]+)\](?![(\[:])")
_AUTOLINK = re.compile(r"<(?P<url>[a-zA-Z][a-zA-Z0-9+.-]*:[^\s<>]*)>")
_BARE_URL = re.compile(r"(?<![\w/\"])https?://[^\s<>]*[^\s<>.,:;!?'\")\]]")

_TABLE_DELIMITER_ROW = re.compile(r"\s*\|(?:\s*:?-+:?\s*\|)+\s*")
_TABLE_CELL_SEPARATOR = re.compile(r"(?<!\\)\|")


class _Renderer:
    """Writes the links of one guide as plain text and aligns its tables.

    A link becomes "text (target)", or the quoted target alone if it has no other
    text. The target is the docs command of another guide, the path of an installed
    file, or a URL. Links to sections of the same guide keep only their text, and
    images only their alt text.
    """

    def __init__(self, docs: Docs, topic: str) -> None:
        self._docs = docs
        self._topic = topic
        # Relative links resolve against the place of the guide in the repository.
        self._repository_path = (
            f"{_DOCS_REPOSITORY_DIRECTORY}/{docs.get_relative_path(topic)}"
        )
        self._definitions: dict[str, str] = {}
        self._tokens: list[str] = []

    def render(self, text: str) -> str:
        lines = self._omit(_split_code(text))
        lines = self._remove_definitions(lines)
        lines = [
            (line if is_code else self._rewrite_links(line), is_code)
            for line, is_code in lines
        ]
        lines = _align_tables(lines)
        return "\n".join(_collapse_blank_lines(lines)) + "\n"

    def _omit(self, lines: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
        kept: list[tuple[str, bool]] = []
        is_omitting = False

        for line, is_code in lines:
            if not is_code and line.strip() == _OMIT_START:
                if is_omitting:
                    raise Error(f"{self._topic}: '{_OMIT_START}' is already open")

                is_omitting = True
            elif not is_code and line.strip() == _OMIT_END:
                if not is_omitting:
                    raise Error(f"{self._topic}: '{_OMIT_END}' has no '{_OMIT_START}'")

                is_omitting = False
            elif not is_omitting:
                kept.append((line, is_code))

        if is_omitting:
            raise Error(f"{self._topic}: '{_OMIT_START}' has no '{_OMIT_END}'")

        return kept

    def _remove_definitions(
        self, lines: list[tuple[str, bool]]
    ) -> list[tuple[str, bool]]:
        kept: list[tuple[str, bool]] = []

        for line, is_code in lines:
            match = None if is_code else _DEFINITION.fullmatch(line)

            if match is None:
                kept.append((line, is_code))
            else:
                # Like in CommonMark, the first definition of a label wins.
                self._definitions.setdefault(
                    match["label"].casefold(), match["destination"]
                )

        return kept

    def _rewrite_links(self, line: str) -> str:
        self._tokens = []
        # Hides code spans, so that nothing inside them is taken for a link, and
        # hides each rewritten link, so that its target is not taken for a bare URL.
        line = _CODE_SPAN.sub(lambda match: self._hide(match[0]), line)
        line = _LINKED_IMAGE.sub(self._replace_link, line)
        line = _IMAGE.sub(lambda match: self._hide(match["text"]), line)
        line = _LINK.sub(self._replace_link, line)
        line = _SHORTCUT_LINK.sub(self._replace_shortcut_link, line)
        line = _AUTOLINK.sub(lambda match: self._hide(f'"{match["url"]}"'), line)
        line = _BARE_URL.sub(lambda match: self._hide(f'"{match[0]}"'), line)

        # A hidden link can contain hidden code spans, so this restores in rounds.
        while _TOKEN.search(line):
            line = _TOKEN.sub(lambda match: self._tokens[int(match[1])], line)

        return line

    def _hide(self, text: str) -> str:
        self._tokens.append(text)
        return f"\x00{len(self._tokens) - 1}\x00"

    def _replace_link(self, match: re.Match[str]) -> str:
        text = match["text"]
        destination = match["destination"]

        if destination is None:
            destination = self._definitions.get((match["label"] or text).casefold())

            if destination is None:
                return match[0]

        return self._hide(_format_link(text, self._resolve(destination)))

    def _replace_shortcut_link(self, match: re.Match[str]) -> str:
        destination = self._definitions.get(match["text"].casefold())

        if destination is None:
            return match[0]

        return self._hide(_format_link(match["text"], self._resolve(destination)))

    def _resolve(self, destination: str) -> str | None:
        """Get the target of a link destination.

        Args:
            destination: Destination of the link, absolute or relative to the guide.

        Returns:
            The target, or None for a section of the same guide.
        """
        destination = destination.removeprefix("<").removesuffix(">")

        if _SCHEME.match(destination):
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


def _split_code(text: str) -> list[tuple[str, bool]]:
    """Split Markdown into lines, marking those of fenced code blocks.

    Args:
        text: The Markdown.

    Returns:
        Each line, and whether it belongs to a fenced code block, fences included.
    """
    lines: list[tuple[str, bool]] = []
    fence = ""

    for line in text.splitlines():
        match = _FENCE.match(line)

        if fence:
            lines.append((line, True))

            # A closing fence is at least as long as the opening one and has no info.
            if (
                match
                and match[1][0] == fence[0]
                and len(match[1]) >= len(fence)
                and not line.strip().lstrip(fence[0])
            ):
                fence = ""
        elif match:
            fence = match[1]
            lines.append((line, True))
        else:
            lines.append((line, False))

    return lines


def _format_link(text: str, target: str | None) -> str:
    if target is None:
        return text

    if not text or text == target:
        return f'"{target}"'

    return f"{text} ({target})"


def _align_tables(lines: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """Pad the cells of each table, as rewritten links change their widths.

    Args:
        lines: Each line, and whether it belongs to a fenced code block.

    Returns:
        The lines with aligned tables.
    """
    aligned: list[tuple[str, bool]] = []
    index = 0

    while index < len(lines):
        line, is_code = lines[index]
        is_table = (
            not is_code
            and line.lstrip().startswith("|")
            and index + 1 < len(lines)
            and not lines[index + 1][1]
            and _TABLE_DELIMITER_ROW.fullmatch(lines[index + 1][0]) is not None
        )

        if not is_table:
            aligned.append((line, is_code))
            index += 1
            continue

        end = index + 2

        while (
            end < len(lines)
            and not lines[end][1]
            and lines[end][0].lstrip().startswith("|")
        ):
            end += 1

        aligned.extend(
            (row, False) for row in _align_table([row for row, _ in lines[index:end]])
        )
        index = end

    return aligned


def _align_table(rows: list[str]) -> list[str]:
    cells = [
        [cell.strip() for cell in _TABLE_CELL_SEPARATOR.split(row.strip().strip("|"))]
        for row in rows
    ]
    column_count = max(len(row) for row in cells)

    for row in cells:
        row.extend([""] * (column_count - len(row)))

    widths = [
        max(
            3,
            *(
                len(row[column])
                for row_index, row in enumerate(cells)
                if row_index != 1
            ),
        )
        for column in range(column_count)
    ]
    cells[1] = [
        _align_delimiter(delimiter, width) for delimiter, width in zip(cells[1], widths)
    ]
    return [
        "| " + " | ".join(cell.ljust(width) for cell, width in zip(row, widths)) + " |"
        for row in cells
    ]


def _align_delimiter(delimiter: str, width: int) -> str:
    is_left = delimiter.startswith(":")
    is_right = delimiter.endswith(":")
    return ":" * is_left + "-" * (width - is_left - is_right) + ":" * is_right


def _collapse_blank_lines(lines: list[tuple[str, bool]]) -> list[str]:
    """Replace runs of blank lines outside code blocks with one, and trim both ends.

    Removed definitions and omitted content otherwise leave blank lines behind.

    Args:
        lines: Each line, and whether it belongs to a fenced code block.

    Returns:
        The lines.
    """
    collapsed: list[str] = []

    for line, is_code in lines:
        if not is_code and not line.strip() and (not collapsed or not collapsed[-1]):
            continue

        collapsed.append(line if is_code or line.strip() else "")

    while collapsed and not collapsed[-1]:
        collapsed.pop()

    return collapsed
