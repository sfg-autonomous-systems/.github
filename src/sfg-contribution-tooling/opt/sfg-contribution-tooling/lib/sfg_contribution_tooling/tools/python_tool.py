from __future__ import annotations

from typing import TYPE_CHECKING

from sfg_contribution_tooling.tools.searching_tool import SearchingTool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.repository import Repository


class PythonTool(SearchingTool):
    """A tool for Python."""

    suffixes = frozenset({".ipynb", ".py", ".pyi"})

    def has_files(self, repository: Repository) -> bool:
        return super().has_files(repository) or any(
            self._is_supported(repository.root / filepath)
            for filepath in repository.explicit_files
        )

    def _get_excluded_paths(self, repository: Repository) -> list[Path]:
        # Unlike the other tools, those for Python follow symlinks to files, which can
        # be broken or lead into a submodule.
        return [*super()._get_excluded_paths(repository), *repository.symlinks]

    def _is_supported(self, filepath: Path) -> bool:
        if super()._is_supported(filepath):
            return True

        # Scripts without a suffix are not found in directories, only checked if passed.
        if filepath.suffix or not filepath.is_absolute():
            return False

        try:
            with filepath.open("rb") as file:
                first_line = file.readline(256)
        except OSError:
            return False

        return first_line.startswith(b"#!") and b"python" in first_line
