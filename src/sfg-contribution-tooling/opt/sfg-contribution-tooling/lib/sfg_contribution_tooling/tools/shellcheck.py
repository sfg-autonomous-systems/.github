from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.tools.shfmt import Shfmt
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.repository import Repository


class Shellcheck(Tool):
    """Lints shell scripts.

    It has neither a search for scripts nor exclusions, so it runs on those of shfmt,
    except for zsh, which it does not support.
    """

    name = "shellcheck"
    commands: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        name: frozenset({Tool.Scope.Lint})
    }
    configuration_files = (".shellcheckrc",)
    # Its fixes can change behavior, such as quoting a variable that holds several
    # arguments.
    can_fix = False

    def _list_files(self, repository: Repository) -> list[Path]:
        return [
            filepath
            for filepath in Shfmt().find_files(repository)
            if not self._is_zsh(repository.root / filepath)
        ]

    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        return [f"--color={options.color}"]

    def _get_status(self, process: Tool.Process) -> Tool.Status:
        # An invalid configuration file is reported like a finding in the script.
        if "SC1134 (error)" in process.plain_stdout:
            return self.Status.Failed

        return super()._get_status(process)

    @classmethod
    def _is_zsh(cls, filepath: Path) -> bool:
        # The suffix only counts without a shebang, as for shellcheck.
        shebang = cls._read_shebang(filepath)
        return "zsh" in shebang if shebang else filepath.suffix == ".zsh"
