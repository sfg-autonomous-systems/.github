from __future__ import annotations

import dataclasses
import json
import re
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.binary import Binary
    from sfg_contribution_tooling.repository import Repository


class Ruff(Tool):
    """Lints and formats Python."""

    _CHECK: ClassVar[str] = "ruff check"
    _FORMAT: ClassVar[str] = "ruff format"

    NAME = "ruff"
    # The formatter runs last, as the fixes of the linter can need formatting.
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {
        _CHECK: {Tool.Scope.Lint},
        _FORMAT: {Tool.Scope.Format},
    }

    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(
        suffixes=(".ipynb", ".py", ".pyi"), interpreters=("python",)
    )
    # Makes ruff write its output to a file, even into the repository.
    _ENVIRONMENT_VARIABLES: ClassVar[dict[str, str | None]] = {"RUFF_OUTPUT_FILE": None}

    @override
    def check(
        self,
        command: str,
        filepaths: list[Path],
        repository: Repository,
        options: Tool.Options,
    ) -> Tool.Result:
        result = super().check(command, filepaths, repository, options)

        # The diff leaves out all findings that cannot be fixed, even syntax errors.
        # Whether there are others is not clear from the output, as its format varies.
        if (
            command == self._CHECK
            and options.diff
            and result.status is self.Status.Findings
        ):
            diff = self.Result.combine(
                self._create_result(process)
                for process in self._run(
                    [
                        "check",
                        "--no-unsafe-fixes",
                        "--diff",
                        *self._get_common_args(options),
                    ],
                    filepaths,
                    repository,
                    has_colors=options.has_colors,
                )
            )

            if diff.status is not self.Status.Passed:
                return self.Result.combine([result, diff])

        return result

    @staticmethod
    def _get_common_args(options: Tool.Options) -> list[str]:
        return ["--no-cache", "--force-exclude", "--color", options.color]

    @staticmethod
    def _create_pattern(path: str) -> str:
        """Create a glob pattern that matches a path.

        Args:
            path: The path.

        Returns:
            The pattern. A comma is replaced by a question mark, which also matches any
            other character, as ruff splits patterns even at an escaped one.
        """
        return re.sub(
            r"[^\w./-]",
            lambda match: "?" if match[0] == "," else f"\\{match[0]}",
            path,
        )

    @override
    def _list_candidate_files(self, repository: Repository) -> list[Path]:
        # An invalid configuration file in a submodule would make the search fail.
        exclude_args = [
            argument
            for path in repository.excluded_paths
            for argument in ("--extend-exclude", self._create_pattern(str(path)))
        ]
        process = self._binary.run(
            [
                "check",
                "--show-files",
                "--verbose",
                "--no-cache",
                "--force-exclude",
                *exclude_args,
                "--",
                ".",
            ],
            directory=repository.root,
            allowed_statuses=(0, 2),
        )

        if process.exit_status == 2:
            # Without the debug output, which would hide the error.
            raise Error(
                re.sub(
                    r"^\[.+\]\[DEBUG\] .*\n", "", process.stderr, flags=re.MULTILINE
                ).strip()
            )

        # The list leaves out Markdown, whose Python code blocks ruff formats. Only the
        # debug output names it, with quotes and escape sequences like in JSON.
        included_paths = set(
            re.findall(
                r'Included path via `[\w-]+`: (".*")$', process.stderr, re.MULTILINE
            )
        )
        return [
            *self._parse_output_paths(process.stdout, repository),
            *(
                path
                for path in repository.filepaths
                if (
                    path.suffix == ".md"
                    and (
                        path in repository.ignored_filepaths
                        or json.dumps(str(repository.root / path), ensure_ascii=False)
                        in included_paths
                    )
                )
                # Ruff only checks scripts without a suffix if they are passed.
                or (not path.suffix and self._is_supported_file(path, repository))
            ),
        ]

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if command == self._FORMAT:
            args = ["format"]

            if not options.fix:
                args.append("--diff" if options.diff else "--check")
        elif options.fix:
            args = [
                "check",
                "--fix",
                "--no-fix-only",
                "--no-unsafe-fixes",
                "--show-fixes",
            ]
        else:
            # The configuration file can turn on fixes, even with '--no-fix' alone.
            # Unsafe fixes are never applied, so they are not offered either.
            args = ["check", "--no-fix", "--no-fix-only", "--no-unsafe-fixes"]

        return [*args, *self._get_common_args(options)]

    @override
    def _names_fixed_files(self, process: Binary.Process) -> bool:
        # The linter lists its fixes by file, but not in all output formats.
        return re.search(r"\bFixed \d+ error", process.plain_stdout) is not None

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        # Happens if the configuration file excludes all passed files.
        if process.exit_status == 0 and "No Python files found" in process.plain_stderr:
            return self.Status.NoFiles

        # The formatter exits with the same status for a file it cannot parse as for an
        # invalid configuration file.
        if (
            process.exit_status == 2
            and "ruff failed" not in process.plain_stderr
            and (
                "invalid-syntax" in process.plain_stdout
                or "Failed to parse" in process.plain_stderr
            )
        ):
            return self.Status.Findings

        return super()._get_status(process)

    @override
    def _create_result(self, process: Binary.Process) -> Tool.Result:
        if process.exit_status == 0:
            # With '--diff', the formatter prints its summary to stderr, where it would
            # count as a warning.
            process = dataclasses.replace(
                process,
                stderr=re.sub(
                    r"^\d+ files? already formatted\n",
                    "",
                    process.stderr,
                    flags=re.MULTILINE,
                ),
            )

        return super()._create_result(process)
