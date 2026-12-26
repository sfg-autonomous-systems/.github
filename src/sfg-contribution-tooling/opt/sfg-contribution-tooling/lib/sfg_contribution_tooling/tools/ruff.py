from __future__ import annotations

import dataclasses
import json
import re
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.repository import Repository


class Ruff(Tool):
    """Lints and formats Python."""

    _CHECK: ClassVar[str] = "ruff check"
    _FORMAT: ClassVar[str] = "ruff format"

    NAME = "ruff"
    # The formatter runs last, as the fixes of the linter can need formatting.
    COMMANDS: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        _CHECK: frozenset({Tool.Scope.Lint}),
        _FORMAT: frozenset({Tool.Scope.Format}),
    }
    CONFIGURATION_FILES = ("ruff.toml",)

    _SUFFIXES = (".ipynb", ".py", ".pyi")
    _INTERPRETERS = frozenset({"python"})
    _NO_FILES_MESSAGE = "No Python files found"

    def needs_configuration_files(
        self, filepaths: list[Path], repository: Repository
    ) -> bool:
        # A repository is not in Python only because it contains Markdown or a
        # 'pyproject.toml', which ruff checks too.
        return any(self._is_supported(path, repository) for path in filepaths)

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
            and options.shows_diff
            and result.status is self.Status.Findings
        ):
            diff = self.Result.combine(
                self._create_result(process)
                for process in self._run_on_files(
                    [
                        "check",
                        "--no-cache",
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

    def _list_files(self, repository: Repository) -> list[Path]:
        # An invalid configuration file in a submodule would make the search fail.
        exclude_args = [
            argument
            for path in repository.excluded_paths
            for argument in ("--extend-exclude", self._create_pattern(str(path)))
        ]
        process = self._run_search(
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
            repository,
            (0, 2),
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
            *self._parse_paths(process.stdout, repository),
            *(
                path
                for path in repository.files
                if (
                    path.suffix == ".md"
                    and (
                        path in repository.ignored_files
                        or json.dumps(str(repository.root / path), ensure_ascii=False)
                        in included_paths
                    )
                )
                # Ruff only checks scripts without a suffix if they are passed.
                or (not path.suffix and self._is_supported(path, repository))
            ),
        ]

    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if command == self._FORMAT:
            args = ["format", "--diff" if options.shows_diff else "--check"]
        else:
            # The configuration file can turn on fixes, even with '--no-fix' alone.
            # Unsafe fixes are never applied, so they are not offered either.
            args = ["check", "--no-fix", "--no-fix-only", "--no-unsafe-fixes"]

        return [*args, "--no-cache", *self._get_common_args(options)]

    def _get_fix_args(self, command: str, options: Tool.Options) -> list[str]:
        args = (
            ["format"]
            if command == self._FORMAT
            else [
                "check",
                "--fix",
                "--no-fix-only",
                "--no-unsafe-fixes",
                "--show-fixes",
            ]
        )
        return [*args, *self._get_common_args(options)]

    def _names_fixed_files(self, process: Tool.Process) -> bool:
        # The linter lists its fixes by file, but not in all output formats.
        return re.search(r"\bFixed \d+ error", process.plain_stdout) is not None

    def _get_status(self, process: Tool.Process) -> Tool.Status:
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

    def _create_result(self, process: Tool.Process) -> Tool.Result:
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

    @staticmethod
    def _get_common_args(options: Tool.Options) -> list[str]:
        return ["--force-exclude", "--color", options.color]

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
