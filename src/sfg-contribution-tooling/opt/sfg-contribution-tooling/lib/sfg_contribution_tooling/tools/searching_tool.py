from __future__ import annotations

import re
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.repository import Repository


class SearchingTool(Tool):
    """A tool that gets the passed paths and searches directories itself."""

    # The suffixes and names of the files the tool finds, in lowercase.
    suffixes: ClassVar[frozenset[str]]
    filenames: ClassVar[frozenset[str]] = frozenset()

    def has_files(self, repository: Repository) -> bool:
        return any(map(self._is_supported, repository.files))

    def _is_supported(self, filepath: Path) -> bool:
        return (
            filepath.suffix.lower() in self.suffixes
            or filepath.name.lower() in self.filenames
        )

    def _accepts(self, filepath: Path) -> bool:
        """Check whether the tool can handle a passed file.

        Args:
            filepath: The absolute path of the file.

        Returns:
            Whether to pass it to the tool.
        """
        return self._is_supported(filepath)

    def _get_paths(self, repository: Repository) -> list[str]:
        """Get the paths to pass to the tool.

        Leaves out passed files of other languages, as most tools do not check the type
        of the files passed to them.

        Args:
            repository: The repository.

        Returns:
            The paths, relative to the repository root.
        """
        return [
            *map(str, repository.directories),
            *(
                str(filepath)
                for filepath in repository.explicit_files
                if self._accepts(repository.root / filepath)
            ),
        ]

    def _get_excluded_paths(self, repository: Repository) -> list[Path]:
        """Get the absolute paths that the tool must leave out."""
        return repository.excluded_paths

    def _get_exclude_patterns(self, repository: Repository) -> list[str]:
        """Get the excluded paths as glob patterns.

        The patterns are absolute, as some tools match relative ones in every directory.
        The tools do not agree on which characters are special or how to escape them,
        but all of them match any character with a question mark.

        Args:
            repository: The repository.

        Returns:
            The patterns.
        """
        return [
            re.sub(r"[^\w./-]", "?", str(path))
            for path in self._get_excluded_paths(repository)
        ]
