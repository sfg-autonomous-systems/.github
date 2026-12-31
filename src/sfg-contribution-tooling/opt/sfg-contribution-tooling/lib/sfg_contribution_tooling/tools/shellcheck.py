from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import files
from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.tools.shfmt import Shfmt
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.binary import Binary
    from sfg_contribution_tooling.repository import Repository


class Shellcheck(Tool):
    """Lints shell scripts.

    It has neither a search for scripts nor exclusions, so it runs on those of shfmt,
    except for zsh, which it does not support.
    """

    NAME = "shellcheck"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {NAME: {Tool.Scope.Lint}}
    # Its fixes can change behavior, such as quoting a variable that holds several
    # arguments.
    CAN_FIX = False

    @staticmethod
    def _is_zsh(filepath: Path) -> bool:
        # The suffix only counts without a shebang, as for shellcheck.
        shebang = files.read_shebang(filepath)
        return "zsh" in shebang if shebang else filepath.suffix == ".zsh"

    @override
    def _list_candidate_files(self, repository: Repository) -> list[Path]:
        return [
            filepath
            for filepath in Shfmt().find_files(repository)
            if not self._is_zsh(repository.root / filepath)
        ]

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        return [f"--color={options.color}"]

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        # An invalid configuration file is reported like a finding in the script.
        if "SC1134 (error)" in process.plain_stdout:
            return self.Status.Failed

        return super()._get_status(process)
