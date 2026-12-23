from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.searching_tool import SearchingTool
from sfg_contribution_tooling.tools.status import Status

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class Dprint(SearchingTool):
    """Formats Dockerfiles, JSON, TOML, XML and YAML."""

    name = "dprint"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {name: frozenset({Scope.Format})}
    configuration_files = ("dprint.jsonc",)
    # The files of the shipped configuration file.
    suffixes = frozenset(
        {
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
        }
    )
    filenames = frozenset({"dockerfile"})

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        return self._run_command(
            [
                "check",
                "--incremental=false",
                *([] if options.shows_diff else ["--list-different"]),
            ],
            repository,
            options,
        )

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        # Formatting only prints how many files it changed.
        process = self._run_on_paths(
            ["check", "--incremental=false", "--list-different"], repository, options
        )
        # Prints one absolute path per line in a varying order. A path can contain
        # newlines itself.
        root = re.escape(os.path.join(repository.root, ""))
        contents = self._read_contents(
            sorted(
                Path(path).relative_to(repository.root)
                for path in re.split(
                    rf"\n(?={root})", process.plain_stdout.removesuffix("\n")
                )
                if path
            ),
            repository,
        )
        result = self._run_command(["fmt"], repository, options)
        return self._add_changed_files(result, contents, repository)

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

    def _get_paths(self, repository: Repository) -> list[str]:
        # Its configuration file decides on the types of the passed files. Without the
        # prefix, a path starting with an exclamation mark would be excluded.
        return [
            *(
                self._create_path(str(path), suffix="/**/*")
                for path in repository.directories
            ),
            *(self._create_path(str(path)) for path in repository.explicit_files),
        ]

    def _create_path(self, path: str, suffix: str = "") -> str:
        # Only paths with these two characters are taken for patterns. An escaped
        # directory needs the suffix, as it is no longer recognized as one.
        if re.search(r"[*?]", path):
            path = f"{self._create_pattern(path)}{suffix}"

        return f"./{path}"

    @staticmethod
    def _escape(character: str) -> str:
        # Does not support backslashes in patterns. These two would negate the brackets,
        # and are only special at the start of a pattern.
        if character in "!^":
            return character

        return "?" if character == "\\" else f"[{character}]"

    def _run_command(
        self, args: list[str], repository: Repository, options: Options
    ) -> Result:
        # Reports an invalid configuration file, whose status is otherwise the same as
        # for a syntax error. The first run also compiles the plugins, whose messages
        # would look like warnings.
        process = self._run(["output-resolved-config"], repository.root, options)

        if process.exit_status != 0:
            return Result(Status.Failed, process.output)

        process = self._run_on_paths(args, repository, options)

        if process.exit_status == 0:
            if re.search(r"Formatted \d+ file", process.plain_stdout):
                return Result(Status.Fixed, process.output)

            return self._pass(process)

        if process.exit_status == 14:
            return Result(Status.NoFiles)

        if process.exit_status == 20 or self._has_only_syntax_errors(process):
            return Result(Status.Findings, process.output)

        return Result(Status.Failed, process.output)

    def _run_on_paths(
        self, args: list[str], repository: Repository, options: Options
    ) -> ToolProcess:
        patterns = self._get_exclude_patterns(repository)
        return self._run(
            [
                *args,
                *(["--excludes", *patterns] if patterns else []),
                "--",
                *self._get_paths(repository),
            ],
            repository.root,
            options,
        )

    @staticmethod
    def _has_only_syntax_errors(process: ToolProcess) -> bool:
        return (
            process.exit_status == 1
            and "Error formatting " in process.plain_stderr
            # Printed for an invalid configuration file in a subdirectory.
            and "Error initializing" not in process.plain_stderr
        )
