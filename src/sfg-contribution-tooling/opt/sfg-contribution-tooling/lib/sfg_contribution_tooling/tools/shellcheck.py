from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.shfmt import Shfmt
from sfg_contribution_tooling.tools.status import Status
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class Shellcheck(Tool):
    """Lints shell scripts.

    It has neither a search for scripts nor exclusions, so it runs on those of shfmt,
    except for zsh, which it does not support.
    """

    name = "shellcheck"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {name: frozenset({Scope.Lint})}
    configuration_files = (".shellcheckrc",)
    can_fix = False

    def __init__(self) -> None:
        self._shfmt = Shfmt()

    def has_files(self, repository: Repository) -> bool:
        return bool(self._find_files(repository))

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        return Result.combine(
            self._create_result(process)
            for process in self._run_on_files(
                [f"--color={'always' if options.has_colors else 'never'}"],
                self._find_files(repository),
                repository,
                options,
            )
        )

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        # Its fixes can change behavior, such as quoting a variable that holds several
        # arguments.
        return self.check(command, repository, options)

    def _find_files(self, repository: Repository) -> list[Path]:
        return [
            filepath
            for filepath in self._shfmt.find_files(repository)
            if not self._is_zsh(repository.root / filepath)
        ]

    @classmethod
    def _is_zsh(cls, filepath: Path) -> bool:
        # The suffix only counts without a shebang, as for shellcheck.
        shebang = cls._read_shebang(filepath)
        return b"zsh" in shebang if shebang else filepath.suffix == ".zsh"

    def _create_result(self, process: ToolProcess) -> Result:
        if process.exit_status == 0:
            return self._pass(process)

        # An invalid configuration file is reported like a finding in the script.
        if process.exit_status == 1 and "SC1134 (error)" not in process.plain_stdout:
            return Result(Status.Findings, process.output)

        return Result(Status.Failed, process.output)
