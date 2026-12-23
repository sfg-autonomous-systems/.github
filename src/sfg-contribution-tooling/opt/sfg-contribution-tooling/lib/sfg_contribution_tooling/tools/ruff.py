from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.tools.python_tool import PythonTool
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.status import Status

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class Ruff(PythonTool):
    """Lints and formats Python."""

    _CHECK: ClassVar[str] = "ruff check"
    _FORMAT: ClassVar[str] = "ruff format"

    name = "ruff"
    # The formatter runs last, as the fixes of the linter can need formatting.
    commands: ClassVar[dict[str, frozenset[Scope]]] = {
        _CHECK: frozenset({Scope.Lint}),
        _FORMAT: frozenset({Scope.Format}),
    }
    configuration_files = ("ruff.toml",)

    # The configuration file can turn on fixes, even with '--no-fix' alone. Unsafe fixes
    # are never applied, so they are not offered either.
    _READ_ONLY_CHECK_ARGS: ClassVar[list[str]] = [
        "check",
        "--no-cache",
        "--no-fix",
        "--no-fix-only",
        "--no-unsafe-fixes",
    ]

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        if command == self._FORMAT:
            return self._run_command(
                [
                    "format",
                    "--no-cache",
                    "--diff" if options.shows_diff else "--check",
                ],
                repository,
                options,
            )

        result = self._run_command(self._READ_ONLY_CHECK_ARGS, repository, options)

        # The diff leaves out all findings that cannot be fixed, even syntax errors.
        # Whether there are others is not clear from the output, as its format varies.
        if options.shows_diff and result.status is Status.Findings:
            diff = self._run_command(
                ["check", "--no-cache", "--no-unsafe-fixes", "--diff"],
                repository,
                options,
            )

            if diff.status is not Status.Passed:
                return Result.combine([result, diff])

        return result

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        if command == self._FORMAT:
            check_args = ["format", "--check", "--no-cache"]
            fix_args = ["format"]
        else:
            check_args = self._READ_ONLY_CHECK_ARGS
            fix_args = [
                "check",
                "--fix",
                "--no-fix-only",
                "--no-unsafe-fixes",
                "--show-fixes",
            ]

        contents = self._read_contents(
            self._find_fixable_files(check_args, repository, options), repository
        )
        result = self._run_command(fix_args, repository, options)
        return self._add_changed_files(result, contents, repository)

    def _find_fixable_files(
        self, args: list[str], repository: Repository, options: Options
    ) -> list[Path]:
        """Find the files that a fix can change.

        The formatter only prints how many it changed, and the linter prints nothing
        about its fixes in some output formats, such as the one for GitHub.

        Args:
            args: Arguments of ruff to check the files without changing them.
            repository: The repository.
            options: The options.

        Returns:
            The files, relative to the repository root. Empty if ruff fails, which the
            fix then reports.

        Raises:
            Error: If ruff cannot be run.
        """
        paths = self._get_paths(repository)

        if not paths:
            return []

        process = self._run_on_paths(
            [*args, "--output-format", "json"],
            paths,
            repository,
            options,
        )
        return list(
            dict.fromkeys(
                Path(finding["filename"]).relative_to(repository.root)
                for finding in json.loads(process.stdout or "[]")
                if finding["fix"]
            )
        )

    def _run_command(
        self, args: list[str], repository: Repository, options: Options
    ) -> Result:
        paths = self._get_paths(repository)

        if not paths:
            return Result(Status.NoFiles)

        process = self._run_on_paths(args, paths, repository, options)
        # The linter lists its fixes by file.
        names_changed_files = (
            re.search(r"\bFixed \d+ error|\([1-9]\d* fixed", process.plain_stdout)
            is not None
        )

        if process.exit_status == 0:
            if "No Python files found" in process.plain_stderr:
                return Result(Status.NoFiles)

            if names_changed_files or re.search(
                r"[1-9]\d* files? reformatted", process.plain_stdout
            ):
                return Result(Status.Fixed, process.output, names_changed_files)

            # With '--diff', the formatter prints its summary to stderr, where it would
            # count as a warning.
            return self._pass(
                dataclasses.replace(
                    process,
                    stderr=re.sub(
                        r"^\d+ files? already formatted\n",
                        "",
                        process.stderr,
                        flags=re.MULTILINE,
                    ),
                )
            )

        if process.exit_status == 1 or self._has_only_syntax_errors(process):
            return Result(Status.Findings, process.output, names_changed_files)

        return Result(Status.Failed, process.output)

    def _run_on_paths(
        self,
        args: list[str],
        paths: list[str],
        repository: Repository,
        options: Options,
    ) -> ToolProcess:
        exclude_args = [
            argument
            for pattern in self._get_exclude_patterns(repository)
            for argument in ("--extend-exclude", pattern)
        ]
        return self._run(
            [
                *args,
                "--force-exclude",
                "--color",
                "always" if options.has_colors else "never",
                *exclude_args,
                "--",
                *paths,
            ],
            repository.root,
            options,
        )

    def _accepts(self, filepath: Path) -> bool:
        # Also formats the Python code blocks in Markdown and checks these configuration
        # files, but a repository is not in Python only because it has some.
        return (
            super()._accepts(filepath)
            or filepath.suffix == ".md"
            or filepath.name in (".ruff.toml", "pyproject.toml", "ruff.toml")
        )

    @staticmethod
    def _escape(character: str) -> str:
        # Splits the patterns at each comma, even at an escaped one.
        return "?" if character == "," else PythonTool._escape(character)

    @staticmethod
    def _has_only_syntax_errors(process: ToolProcess) -> bool:
        """Check whether the formatter only failed because of files it cannot parse.

        It exits with the same status for an invalid configuration file.

        Args:
            process: The finished process.

        Returns:
            Whether syntax errors are the reason.
        """
        return (
            process.exit_status == 2
            and "ruff failed" not in process.plain_stderr
            and (
                "invalid-syntax" in process.plain_stdout
                or "Failed to parse" in process.plain_stderr
            )
        )
