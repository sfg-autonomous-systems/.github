from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.binary import Binary
    from sfg_contribution_tooling.repository import Repository


class Gersemi(Tool):
    """Formats CMake."""

    NAME = "gersemi"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {NAME: {Tool.Scope.Format}}

    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(
        suffixes=(".cmake", ".cmake.in"),
        filenames=("cmakelists.txt", "cmakelists.txt.in"),
    )
    # In other locales, it fails to print the names of files that are not valid UTF-8.
    _ENVIRONMENT_VARIABLES: ClassVar[dict[str, str | None]] = {"LC_ALL": "C.UTF-8"}
    # Without definitions, it warns about every command of a package, such as those of
    # ament, even if nothing is left to format.
    _WARNING_ARGS: ClassVar[list[str]] = ["--no-warn-about-unknown-commands"]

    @override
    def _list_candidate_files(self, repository: Repository) -> list[Path]:
        """Let gersemi find the files, so that it applies its ignore files.

        It only applies them when it searches a directory, and only below it. The search
        therefore always starts in the repository root.

        Args:
            repository: The repository.

        Returns:
            The files, relative to the repository root.

        Raises:
            Error: If gersemi fails, such as for an invalid configuration file of one
                of the files.
        """
        supported_filepaths = super()._list_candidate_files(repository)

        if not supported_filepaths:
            return []

        # The search leaves out hidden directories unless they are passed, even for a
        # passed file in one.
        passed_directories = [
            *repository.directories,
            *(path.parent for path in repository.explicit_filepaths),
        ]
        hidden_directories = [
            str(directory)
            for directory in dict.fromkeys(passed_directories)
            if any(part.startswith(".") for part in directory.parts)
        ]
        # Lists the files each configuration applies to as comments. The search also
        # goes through submodules, so an empty configuration file keeps it from reading
        # theirs, which could be invalid.
        process = self._binary.run(
            [
                "--config",
                os.devnull,
                "--print-config",
                "verbose",
                "--",
                ".",
                *hidden_directories,
            ],
            directory=repository.root,
            allowed_statuses=(0,),
        )
        found_filepaths = {
            Path(path).relative_to(repository.root)
            for path in re.findall(r"^## - (.+)$", process.stdout, re.MULTILINE)
        }
        filepaths = [
            path
            for path in supported_filepaths
            if path in found_filepaths or path in repository.explicit_ignored_filepaths
        ]
        self._validate_configuration(filepaths, repository)
        return filepaths

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if options.fix:
            return ["--in-place", *self._WARNING_ARGS]

        return [
            "--check",
            "--no-cache",
            *self._WARNING_ARGS,
            *(["--diff"] if options.diff else []),
        ]

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        # Stands for a syntax error.
        if process.exit_status == 123:
            return self.Status.Findings

        # An invalid configuration file has status 1 like findings, but finding the
        # files already fails for it.
        return super()._get_status(process)

    def _validate_configuration(
        self, filepaths: list[Path], repository: Repository
    ) -> None:
        """Check the configuration files that apply to the files.

        When formatting, the exit status for an invalid one is the same as for findings.

        Args:
            filepaths: The files, relative to the repository root.
            repository: The repository.

        Raises:
            Error: If a configuration file is invalid or one of its extensions cannot be
                loaded.
        """
        for process in self._run(["--print-config", "verbose"], filepaths, repository):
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
