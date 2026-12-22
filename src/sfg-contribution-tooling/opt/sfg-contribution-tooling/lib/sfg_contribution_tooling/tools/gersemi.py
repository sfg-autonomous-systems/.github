from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import files
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.status import Status
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class Gersemi(Tool):
    """Formats CMake."""

    name = "gersemi"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {name: frozenset({Scope.Format})}

    # Without definitions, it warns about every command of a package, such as those of
    # ament, even if nothing is left to format.
    _WARNING_ARGS: ClassVar[list[str]] = ["--no-warn-about-unknown-commands"]

    def has_files(self, repository: Repository) -> bool:
        return any(map(self._is_supported, repository.files))

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        return Result.combine(
            self._create_result(process)
            for process in self._run_on_files(
                [
                    "--check",
                    "--no-cache",
                    *self._WARNING_ARGS,
                    *(["--diff"] if options.shows_diff else []),
                ],
                self._find_files(repository, options),
                repository,
                options,
            )
        )

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        filepaths = self._find_files(repository, options)
        contents = {
            filepath: files.read_bytes(repository.root / filepath)
            for filepath in filepaths
        }
        result = Result.combine(
            self._create_result(process)
            for process in self._run_on_files(
                ["--in-place", *self._WARNING_ARGS], filepaths, repository, options
            )
        )
        return self._add_changed_files(result, contents, repository)

    @staticmethod
    def _is_supported(filepath: Path) -> bool:
        return filepath.name.removesuffix(".in") == "CMakeLists.txt" or (
            filepath.name.removesuffix(".in").endswith(".cmake")
        )

    def _find_files(self, repository: Repository, options: Options) -> list[Path]:
        """Let gersemi find the files, so that it applies its ignore files.

        It does not apply ignore files to passed files, so those are only formatted if
        it finds them in the repository.

        Args:
            repository: The repository.
            options: The options.

        Returns:
            The files, relative to the repository root.

        Raises:
            Error: If gersemi fails, such as for an invalid configuration file.
        """
        found_paths: dict[Path, None] = {}

        if repository.directories:
            found_paths.update(
                dict.fromkeys(
                    self._search(
                        list(map(str, repository.directories)), repository, options
                    )
                )
            )

        explicit_files = list(filter(self._is_supported, repository.explicit_files))

        if explicit_files:
            all_paths = set(self._search(["."], repository, options))
            found_paths.update(
                dict.fromkeys(path for path in explicit_files if path in all_paths)
            )

        return list(filter(repository.contains, found_paths))

    def _search(
        self, directories: list[str], repository: Repository, options: Options
    ) -> list[Path]:
        # Lists the files each configuration applies to as comments.
        process = self._run(
            ["--print-config", "verbose", "--", *directories], repository.root, options
        )

        if process.exit_status != 0:
            raise Error(process.output.strip())

        return [
            Path(path).relative_to(repository.root)
            for path in re.findall(r"^## - (.+)$", process.stdout, re.MULTILINE)
        ]

    def _create_result(self, process: ToolProcess) -> Result:
        if process.exit_status == 0:
            return self._pass(process)

        # Finding the files already failed for an invalid configuration file, which has
        # status 1 as well. Status 123 stands for a syntax error.
        return Result(
            Status.Findings if process.exit_status in (1, 123) else Status.Failed,
            process.output,
            has_fixes="would be reformatted" in process.plain_stderr,
        )
