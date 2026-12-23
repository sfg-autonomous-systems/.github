from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.status import Status
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class Actionlint(Tool):
    """Lints GitHub Actions workflows."""

    name = "actionlint"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {name: frozenset({Scope.Lint})}
    can_fix = False

    _WORKFLOW_DIRECTORY: ClassVar[Path] = Path(".github") / "workflows"

    def has_files(self, repository: Repository) -> bool:
        return bool(self._find_files(repository))

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        return Result.combine(
            self._create_result(process)
            for process in self._run_on_files(
                [
                    # Otherwise, it takes the one in 'PATH', if there is any.
                    "-shellcheck",
                    str(constants.BINARY_DIRECTORY / "shellcheck"),
                    # Not packaged, so the findings would depend on the machine.
                    "-pyflakes=",
                    "-color" if options.has_colors else "-no-color",
                ],
                self._find_files(repository),
                repository,
                options,
            )
        )

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        return self.check(command, repository, options)

    @classmethod
    def _find_files(cls, repository: Repository) -> list[Path]:
        return [
            filepath
            for filepath in repository.files
            if filepath.is_relative_to(cls._WORKFLOW_DIRECTORY)
            and filepath.suffix in (".yaml", ".yml")
        ]

    def _create_result(self, process: ToolProcess) -> Result:
        if process.exit_status == 0:
            return self._pass(process)

        return Result(
            Status.Findings if process.exit_status == 1 else Status.Failed,
            process.output,
        )
