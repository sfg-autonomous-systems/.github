from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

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
        contents = self._read_contents(filepaths, repository)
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
            Error: If gersemi fails, such as for an invalid configuration file of one
                of the files.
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

        filepaths = list(filter(repository.contains, found_paths))
        self._validate_configuration(filepaths, repository, options)
        return filepaths

    def _search(
        self, directories: list[str], repository: Repository, options: Options
    ) -> list[Path]:
        # Lists the files each configuration applies to as comments. The search also
        # goes through submodules, so an empty configuration file keeps it from reading
        # theirs, which could be invalid.
        process = self._run(
            [
                "--config",
                os.devnull,
                "--print-config",
                "verbose",
                "--",
                *directories,
            ],
            repository.root,
            options,
        )

        if process.exit_status != 0:
            raise Error(process.output.strip())

        return [
            Path(path).relative_to(repository.root)
            for path in re.findall(r"^## - (.+)$", process.stdout, re.MULTILINE)
        ]

    def _validate_configuration(
        self, filepaths: list[Path], repository: Repository, options: Options
    ) -> None:
        """Check the configuration files that apply to the files.

        When formatting, the exit status for an invalid one is the same as for findings.

        Args:
            filepaths: The files, relative to the repository root.
            repository: The repository.
            options: The options.

        Raises:
            Error: If a configuration file is invalid or one of its extensions cannot be
                loaded.
        """
        for process in self._run_on_files(
            ["--print-config", "verbose"], filepaths, repository, options
        ):
            if process.exit_status != 0:
                raise Error(process.output.strip())

            # Only listed as a comment here, although formatting fails.
            extension_errors = re.findall(
                r"^## - \[.+\] error:\n((?:##   .*\n)+)", process.stdout, re.MULTILINE
            )

            if extension_errors:
                raise Error(
                    re.sub(
                        r"^##   ", "", "".join(extension_errors), flags=re.MULTILINE
                    ).strip()
                )

    def _create_result(self, process: ToolProcess) -> Result:
        if process.exit_status == 0:
            return self._pass(process)

        # Finding the files already failed for an invalid configuration file, which has
        # status 1 as well. Status 123 stands for a syntax error.
        return Result(
            Status.Findings if process.exit_status in (1, 123) else Status.Failed,
            process.output,
        )
