from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.tools.python_tool import PythonTool
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.status import Status

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options


class Ty(PythonTool):
    """Checks the types of Python."""

    name = "ty"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {name: frozenset({Scope.Lint})}
    configuration_files = ("ty.toml",)
    can_fix = False

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        paths = self._get_paths(repository)

        if not paths:
            return Result(Status.NoFiles)

        exclude_args = [
            argument
            for pattern in self._get_exclude_patterns(repository)
            for argument in ("--exclude", pattern)
        ]
        process = self._run(
            [
                "check",
                "--force-exclude",
                "--no-progress",
                "--color",
                "always" if options.has_colors else "never",
                *exclude_args,
                "--",
                *paths,
            ],
            repository.root,
            options,
        )

        if process.exit_status == 0:
            if "No python files found" in process.plain_stderr:
                return Result(Status.NoFiles)

            # Warnings are only findings if the configuration file says so.
            if "All checks passed!" not in process.plain_stdout:
                return Result(Status.Passed, process.output)

            return self._pass(process)

        return Result(
            Status.Findings if process.exit_status == 1 else Status.Failed,
            process.output,
        )

    @staticmethod
    def _escape(character: str) -> str:
        # Rejects a backslash, even an escaped one.
        return "?" if character == "\\" else PythonTool._escape(character)

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        # Without the dependencies installed, 'ty check --fix' removes 'ty: ignore'
        # comments that are needed.
        return self.check(command, repository, options)
