from __future__ import annotations

import re
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.repository import Repository


class Dprint(Tool):
    """Formats Dockerfiles, JSON, TOML, XML and YAML."""

    name = "dprint"
    commands: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        name: frozenset({Tool.Scope.Format})
    }
    configuration_files = ("dprint.jsonc",)

    # The files of the shipped configuration file.
    _SUFFIXES = (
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
    )
    _FILENAMES = frozenset({"dockerfile"})
    _STATUSES: ClassVar[dict[int, Tool.Status]] = {
        **Tool._STATUSES,
        14: Tool.Status.NoFiles,
        20: Tool.Status.Findings,
    }
    _MAX_FILES = 1000
    # The passed files are already without those that git ignores. Otherwise, it would
    # also leave out ignored files that are committed.
    _FILE_ARGS: ClassVar[list[str]] = ["--no-gitignore"]
    _LIST_ARGS: ClassVar[list[str]] = [
        "check",
        "--incremental=false",
        "--list-different",
        *_FILE_ARGS,
    ]

    def needs_configuration_files(
        self, filepaths: list[Path], repository: Repository
    ) -> bool:
        return any(self._is_supported(path, repository) for path in filepaths)

    def check(
        self,
        command: str,
        filepaths: list[Path],
        repository: Repository,
        options: Tool.Options,
    ) -> Tool.Result:
        self._validate_configuration(repository)
        return super().check(command, filepaths, repository, options)

    def fix(
        self,
        command: str,
        filepaths: list[Path],
        repository: Repository,
        options: Tool.Options,
    ) -> Tool.Result:
        self._validate_configuration(repository)
        return super().fix(command, filepaths, repository, options)

    def format_text(self, text: str, filename: str) -> str:
        """Format text with the shipped configuration file.

        Args:
            text: The text.
            filename: Name of the file, which selects the plugin. Pass the bare name, as
                a path could match the includes or excludes of 'dprint.jsonc' and skip
                the file.

        Returns:
            The formatted text.

        Raises:
            Error: If dprint cannot be run or fails.
        """
        return self._run_on_text(
            [
                "fmt",
                "--stdin",
                filename,
                "--config",
                str(constants.CONFIG_DIRECTORY / "dprint.jsonc"),
            ],
            text,
        )

    def _list_files(self, repository: Repository) -> list[Path]:
        # Its configuration file selects the files, even among passed ones.
        return repository.files

    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if options.shows_diff:
            return ["check", "--incremental=false", *self._FILE_ARGS]

        return self._LIST_ARGS

    def _get_fix_args(self, command: str, options: Tool.Options) -> list[str]:
        return ["fmt", *self._FILE_ARGS]

    def _find_fixable_files(
        self, filepaths: list[Path], repository: Repository
    ) -> list[Path]:
        # The passed files are of any type, so reading all of them could take long. The
        # order of the output varies.
        return sorted(
            path
            for process in self._run_on_files(self._LIST_ARGS, filepaths, repository)
            for path in self._parse_paths(process.plain_stdout, repository)
        )

    def _create_argument(self, filepath: Path) -> str:
        path = str(filepath)

        # Only paths with these two characters are taken for patterns.
        if re.search(r"[*?]", path):
            path = re.sub(r"[^\w./!^-]", self._escape, path)

        # Without the prefix, a path starting with an exclamation mark would be
        # excluded.
        return f"./{path}"

    def _get_status(self, process: Tool.Process) -> Tool.Status:
        if process.exit_status == 1 and (
            "Error formatting " not in process.plain_stderr
            # Printed for an invalid configuration file in a subdirectory.
            or "Error initializing" in process.plain_stderr
        ):
            return self.Status.Failed

        return super()._get_status(process)

    def _validate_configuration(self, repository: Repository) -> None:
        """Check the configuration file in the repository root.

        The exit status for an invalid one is otherwise the same as for a syntax error.
        The first run also compiles the plugins, whose messages would look like
        warnings.

        Args:
            repository: The repository.

        Raises:
            Error: If the configuration file is invalid.
        """
        self._run_search(["output-resolved-config"], repository)

    @staticmethod
    def _escape(match: re.Match[str]) -> str:
        # Does not support backslashes in patterns, so the question mark also matches
        # any other character.
        return "?" if match[0] == "\\" else f"[{match[0]}]"
