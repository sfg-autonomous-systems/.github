from __future__ import annotations

from typing import ClassVar

from sfg_contribution_tooling.tools.tool import Tool


class Ty(Tool):
    """Checks the types of Python."""

    NAME = "ty"
    COMMANDS: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        NAME: frozenset({Tool.Scope.Lint})
    }
    # Without the dependencies installed, 'ty check --fix' removes 'ty: ignore' comments
    # that are needed.
    CAN_FIX = False

    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(
        suffixes=(".ipynb", ".py", ".pyi"), interpreters=("python",)
    )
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
