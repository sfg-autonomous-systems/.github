from __future__ import annotations

import re
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.binary import Binary
    from sfg_contribution_tooling.repository import Repository


class Dprint(Tool):
    """Formats Dockerfiles, JSON, TOML, XML and YAML."""

    NAME = "dprint"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {NAME: {Tool.Scope.Format}}

    # The files of the shipped configuration file.
    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(
        suffixes=(
            ".dockerfile",
            ".json",
            ".jsonc",
            ".launch",
            ".sdf",
            ".srdf",
            ".toml",
            ".urdf",
            ".world",
            ".xacro",
            ".xml",
            ".yaml",
            ".yml",
        ),
        filenames=("dockerfile",),
    )
    _MAX_FILES_PER_CALL = 1000
    # Git already selected the files. Otherwise, it would also leave out ignored files
    # that are committed or passed.
    _FILE_ARGS: ClassVar[list[str]] = ["--no-gitignore"]
    _LIST_ARGS: ClassVar[list[str]] = [
        "check",
        "--incremental=false",
        "--list-different",
        *_FILE_ARGS,
    ]

    @override
    def _list_candidate_files(self, repository: Repository) -> list[Path]:
        if not repository.filepaths:
            return []

        # The exit status for an invalid configuration file is otherwise the same as for
        # a syntax error. The first run also compiles the plugins, whose messages would
        # look like warnings.
        process = self._binary.run(
            ["output-resolved-config"], directory=repository.root
        )

        if process.exit_status != 0:
            # Has no defaults, but that only matters if there is anything to format.
            if (
                "No config file found" in process.stderr
                and not super()._list_candidate_files(repository)
            ):
                return []

            raise Error(process.stderr.strip())

        # Its configuration file selects the files, even among passed ones.
        return list(repository.filepaths)

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if options.fix:
            return ["fmt", *self._FILE_ARGS]

        if options.diff:
            return ["check", "--incremental=false", *self._FILE_ARGS]

        return self._LIST_ARGS

    @override
    def _find_fixable_files(
        self, filepaths: list[Path], repository: Repository
    ) -> list[Path]:
        # The passed files are of any type, so reading all of them could take long. The
        # order of the output varies.
        return sorted(
            path
            for process in self._run(self._LIST_ARGS, filepaths, repository)
            for path in self._parse_output_paths(process.stdout, repository)
        )

    @override
    def _create_file_argument(self, filepath: Path) -> str:
        path = str(filepath)

        # Only paths with these two characters are taken for patterns.
        if re.search(r"[*?]", path):
            # Does not support backslashes in patterns, so the question mark also
            # matches any other character.
            path = re.sub(
                r"[^\w./!^-]",
                lambda match: "?" if match[0] == "\\" else f"[{match[0]}]",
                path,
            )

        # Without the prefix, a path starting with an exclamation mark would be
        # excluded.
        return f"./{path}"

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        if process.exit_status == 1 and (
            "Error formatting " not in process.plain_stderr
            # Printed for an invalid configuration file in a subdirectory.
            or "Error initializing" in process.plain_stderr
        ):
            return self.Status.Failed

        # The configuration file excludes all passed files.
        if process.exit_status == 14:
            return self.Status.NoFiles

        # Files are not formatted.
        if process.exit_status == 20:
            return self.Status.Findings

        return super()._get_status(process)
