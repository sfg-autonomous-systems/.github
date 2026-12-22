from __future__ import annotations

import difflib
import io
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import files
from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.status import Status
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class ClangFormat(Tool):
    """Formats C and C++."""

    name = "clang-format"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {name: frozenset({Scope.Format})}
    configuration_files = (".clang-format",)

    # The suffixes of C and C++ in VS Code, without those of preprocessed files and
    # templates.
    _SUFFIXES: ClassVar[frozenset[str]] = frozenset(
        {
            ".c",
            ".c++",
            ".c++m",
            ".cc",
            ".ccm",
            ".cpp",
            ".cppm",
            ".cxx",
            ".cxxm",
            ".h",
            ".h++",
            ".hh",
            ".hpp",
            ".hxx",
            ".inl",
            ".ipp",
            ".ixx",
            ".tpp",
            ".txx",
        }
    )

    def has_files(self, repository: Repository) -> bool:
        return bool(self._find_files(repository))

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        # Without '-Werror', the status tells findings apart from failures.
        return Result.combine(
            self._create_check_result(process, repository, options)
            for process in self._run_on_files(
                ["--dry-run", *(["--color"] if options.has_colors else [])],
                self._find_files(repository),
                repository,
                options,
            )
        )

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        filepaths = self._find_files(repository)
        contents = {
            filepath: files.read_bytes(repository.root / filepath)
            for filepath in filepaths
        }
        result = Result.combine(
            self._pass(process)
            if process.exit_status == 0
            else Result(Status.Failed, process.output)
            for process in self._run_on_files(["-i"], filepaths, repository, options)
        )
        return self._add_changed_files(result, contents, repository)

    @classmethod
    def _find_files(cls, repository: Repository) -> list[Path]:
        return [
            filepath
            for filepath in repository.files
            if filepath.suffix.lower() in cls._SUFFIXES
        ]

    def _create_check_result(
        self, process: ToolProcess, repository: Repository, options: Options
    ) -> Result:
        if process.exit_status != 0:
            return Result(Status.Failed, process.output)

        # Taken from the output, as clang-format prints nothing for an ignored file, not
        # even when formatting it.
        filenames = dict.fromkeys(
            re.findall(
                r"^(.+?):\d+:\d+: warning: .*\[-Wclang-format-violations\]$",
                process.plain_stderr,
                re.MULTILINE,
            )
        )

        if not filenames:
            return self._pass(process)

        if not options.shows_diff:
            return Result(Status.Findings, process.output, has_fixes=True)

        return Result.combine(
            self._create_diff(filename, repository, options) for filename in filenames
        )

    def _create_diff(
        self, filename: str, repository: Repository, options: Options
    ) -> Result:
        process = self._run(["--", filename], repository.root, options)

        if process.exit_status != 0:
            return Result(Status.Failed, process.output)

        content = files.read_bytes(repository.root / filename).decode(errors="replace")
        lines = [
            line if line.endswith("\n") else f"{line}\n\\ No newline at end of file\n"
            for line in difflib.unified_diff(
                self._split_lines(content),
                self._split_lines(process.stdout),
                fromfile=filename,
                tofile=filename,
            )
        ]
        return Result(Status.Findings, "".join(lines), has_fixes=True)

    @staticmethod
    def _split_lines(text: str) -> list[str]:
        # Unlike 'splitlines', does not split at form feeds and similar characters.
        return io.StringIO(text, newline="\n").readlines()
