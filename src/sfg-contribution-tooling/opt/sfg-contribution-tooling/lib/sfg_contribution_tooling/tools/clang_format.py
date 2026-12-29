from __future__ import annotations

import difflib
import io
import re
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import files
from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.binary import Binary
    from sfg_contribution_tooling.repository import Repository


class ClangFormat(Tool):
    """Formats C and C++."""

    NAME = "clang-format"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {NAME: {Tool.Scope.Format}}

    # The suffixes of C and C++ in VS Code, without preprocessed files ('.i', '.ii') and
    # files that CMake fills in ('.h.in', '.hpp.in').
    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(
        suffixes=(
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
            ".ino",
            ".ipp",
            ".ixx",
            ".mpp",
            ".mxx",
            ".tpp",
            ".txx",
        ),
    )
    _FINDING_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"^(.+?):\d+:\d+: warning: .*\[-Wclang-format-violations\]$", re.MULTILINE
    )

    @override
    def check(
        self,
        command: str,
        filepaths: list[Path],
        repository: Repository,
        options: Tool.Options,
    ) -> Tool.Result:
        result = super().check(command, filepaths, repository, options)

        if not options.diff or result.status is not self.Status.Findings:
            return result

        # Taken from the output, as clang-format prints nothing for an ignored file, not
        # even when formatting it.
        return self.Result.combine(
            self._create_diff(filename, repository)
            for filename in dict.fromkeys(self._FINDING_PATTERN.findall(result.output))
        )

    @staticmethod
    def _split_lines(text: str) -> list[str]:
        # Unlike 'splitlines', does not split at form feeds and similar characters.
        return io.StringIO(text, newline="\n").readlines()

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if options.fix:
            return ["-i"]

        # The findings are only parsed if the changes are shown.
        has_colors = options.has_colors and not options.diff
        return ["--dry-run", *(["--color"] if has_colors else [])]

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        # Without '-Werror', it exits with status 0 despite findings and with 1 if it
        # fails.
        if process.exit_status != 0:
            return self.Status.Failed

        return (
            self.Status.Findings
            if self._FINDING_PATTERN.search(process.plain_stderr)
            else self.Status.Passed
        )

    def _create_diff(self, filename: str, repository: Repository) -> Tool.Result:
        process = self._binary.run(["--", filename], directory=repository.root)

        if process.exit_status != 0:
            return self.Result(self.Status.Failed, process.output)

        content = files.read_bytes(repository.root / filename).decode(
            errors="surrogateescape"
        )
        lines = [
            line if line.endswith("\n") else f"{line}\n\\ No newline at end of file\n"
            for line in difflib.unified_diff(
                self._split_lines(content),
                self._split_lines(process.stdout),
                fromfile=filename,
                tofile=filename,
            )
        ]
        return self.Result(self.Status.Findings, "".join(lines))
