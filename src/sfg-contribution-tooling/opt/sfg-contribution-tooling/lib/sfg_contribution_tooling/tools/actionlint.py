from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository


class Actionlint(Tool):
    """Lints GitHub Actions workflows."""

    name = "actionlint"
    commands: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        name: frozenset({Tool.Scope.Lint})
    }
    can_fix = False

    _SUFFIXES = (".yaml", ".yml")
    _WORKFLOW_DIRECTORY: ClassVar[Path] = Path(".github") / "workflows"

    def _is_supported(self, filepath: Path, repository: Repository) -> bool:
        return filepath.is_relative_to(
            self._WORKFLOW_DIRECTORY
        ) and super()._is_supported(filepath, repository)

    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        return [
            # Otherwise, it takes the one in 'PATH', if there is any.
            "-shellcheck",
            str(constants.BINARY_DIRECTORY / "shellcheck"),
            # Not packaged, so the findings would depend on the machine.
            "-pyflakes=",
            "-color" if options.has_colors else "-no-color",
        ]
