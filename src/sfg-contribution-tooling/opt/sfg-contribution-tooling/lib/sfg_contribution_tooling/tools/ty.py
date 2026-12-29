from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.binary import Binary


class Ty(Tool):
    """Checks the types of Python."""

    NAME = "ty"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {NAME: {Tool.Scope.Lint}}
    # Without the dependencies installed, 'ty check --fix' removes 'ty: ignore' comments
    # that are needed.
    CAN_FIX = False

    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(
        suffixes=(".ipynb", ".py", ".pyi"), interpreters=("python",)
    )
    _MAX_FILES_PER_CALL = 5000

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        return ["check", "--force-exclude", "--no-progress", "--color", options.color]

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        # Happens if the configuration file excludes all passed files.
        if process.exit_status == 0 and "No python files found" in process.plain_stderr:
            return self.Status.NoFiles

        return super()._get_status(process)

    @override
    def _create_result(self, process: Binary.Process) -> Tool.Result:
        result = super()._create_result(process)

        # Prints warnings to stdout. They are only findings if the configuration file
        # says so.
        if (
            result.status is self.Status.Passed
            and "All checks passed!" not in process.plain_stdout
        ):
            return self.Result(result.status, process.output)

        return result
