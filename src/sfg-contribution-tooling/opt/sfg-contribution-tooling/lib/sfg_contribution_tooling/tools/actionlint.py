from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository


class Actionlint(Tool):
    """Lints GitHub Actions workflows."""

    NAME = "actionlint"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {NAME: {Tool.Scope.Lint}}
    CAN_FIX = False

    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(suffixes=(".yaml", ".yml"))
    _WORKFLOW_DIRECTORY: ClassVar[Path] = Path(".github") / "workflows"

    @override
    def _is_supported_file(self, filepath: Path, repository: Repository) -> bool:
        if not super()._is_supported_file(filepath, repository):
            return False

        # In a workspace, each repository has its own workflows. GitHub does not run
        # those in other directories, such as in vendored code or in subdirectories.
        directory = repository.root / filepath.parent
        return filepath.parent == self._WORKFLOW_DIRECTORY or (
            directory.parts[-2:] == self._WORKFLOW_DIRECTORY.parts
            and (directory.parents[1] / ".git").exists()
        )

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        return [
            # Use our packaged shellcheck. Otherwise, it may take one in 'PATH'.
            "-shellcheck",
            str(constants.BINARY_DIRECTORY / "shellcheck"),
            # Don't use pyflakes because it's not packaged, so the findings would depend
            # on the machine-installed version.
            "-pyflakes=",
            "-color" if options.has_colors else "-no-color",
        ]
