from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling.compatibility import override
from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.binary import Binary
    from sfg_contribution_tooling.repository import Repository


class Rumdl(Tool):
    """Lints and formats Markdown.

    It does not separate the two. Findings it can fix belong to the format scope, and
    all findings belong to the lint scope.
    """

    NAME = "rumdl"
    COMMANDS: ClassVar[dict[str, set[Tool.Scope]]] = {
        NAME: {Tool.Scope.Lint, Tool.Scope.Format}
    }

    # Only used for passed files that git ignores, as rumdl finds all others itself.
    _SUPPORTED_FILE_TYPES = Tool.SupportedFileTypes(
        suffixes=(
            ".markdown",
            ".md",
            ".mdown",
            ".mdx",
            ".mkd",
            ".mkdn",
            ".qmd",
            ".rmd",
        ),
    )

    @override
    def _list_candidate_files(self, repository: Repository) -> list[Path]:
        # Has no option that lists the files, but names them in its verbose output. A
        # single rule is enough for that, which keeps it fast.
        process = self._binary.run(
            ["check", "--no-cache", "--verbose", "--enable", "MD012", "--", "."],
            directory=repository.root,
            # Exits with status 1 if it reports anything.
            allowed_statuses=(0, 1),
        )
        return [
            Path(path)
            for path in re.findall(
                r"^Processing file: (.+)$", process.stdout, re.MULTILINE
            )
        ]

    @override
    def _get_check_args(self, command: str, options: Tool.Options) -> list[str]:
        if options.fix:
            # Unlike 'check --fix', 'fmt' ignores the findings that are left.
            args = ["check", "--fix"] if Tool.Scope.Lint in options.scopes else ["fmt"]
        elif Tool.Scope.Lint not in options.scopes:
            # Always shows the changes, as there is no other output for this scope.
            args = ["fmt", "--check"]
        else:
            args = ["check", *(["--diff"] if options.diff else [])]

        # Outside of git, dprint would check the files of the cache.
        return [*args, "--no-cache", "--color", options.color]

    @override
    def _names_fixed_files(self, process: Binary.Process) -> bool:
        # Not in all output formats, such as the one for GitHub.
        return re.search(r"^Fixed: ", process.plain_stdout, re.MULTILINE) is not None

    @override
    def _get_status(self, process: Binary.Process) -> Tool.Status:
        # Happens for a single file next to a configuration file that excludes it, which
        # rumdl only applies to that file alone.
        if (
            process.exit_status == 0
            and "No markdown files left to check" in process.plain_stderr
        ):
            return self.Status.NoFiles

        return super()._get_status(process)
