from __future__ import annotations

from typing import ClassVar

from sfg_contribution_tooling.tools.tool import Tool


class Ty(Tool):
    """Checks the types of Python."""

    name = "ty"
    commands: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        name: frozenset({Tool.Scope.Lint})
    }
    configuration_files = ("ty.toml",)
    # Without the dependencies installed, 'ty check --fix' removes 'ty: ignore' comments
    # that are needed.
    can_fix = False

    _SUFFIXES = (".ipynb", ".py", ".pyi")
    _INTERPRETERS = frozenset({"python"})
    _NO_FILES_MESSAGE = "No python files found"
    _MAX_FILES = 5000

    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        return ["check", "--force-exclude", "--no-progress", "--color", options.color]

    def _create_result(self, process: Tool.Process) -> Tool.Result:
        result = super()._create_result(process)

        # Prints warnings to stdout. They are only findings if the configuration file
        # says so.
        if (
            result.status is self.Status.Passed
            and "All checks passed!" not in process.plain_stdout
        ):
            return self.Result(result.status, process.output)

        return result
