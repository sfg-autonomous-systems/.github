from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from sfg_contribution_tooling.tools.tool import Tool

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository


class Rumdl(Tool):
    """Lints and formats Markdown.

    It does not separate the two. Findings it can fix belong to the format scope, and
    all findings belong to the lint scope.
    """

    NAME = "rumdl"
    COMMANDS: ClassVar[dict[str, frozenset[Tool.Scope]]] = {
        NAME: frozenset({Tool.Scope.Lint, Tool.Scope.Format})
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

    def fix_text(
        self, text: str, rules: list[str], options: list[str] | None = None
    ) -> str:
        """Fix Markdown with some rules, without a configuration file.

        Args:
            text: The Markdown.
            rules: The only rules to run.
            options: Options of the rules, e.g. 'MD054.full=false'.

        Returns:
            The fixed Markdown.

        Raises:
            Error: If rumdl cannot be run or fails.
        """
        return self._run_on_text(
            ["fmt", *self._get_text_args(rules, options or [])], text
        )

    def check_text(
        self, text: str, rules: list[str], options: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """Check Markdown with some rules, without a configuration file.

        Args:
            text: The Markdown.
            rules: The only rules to run.
            options: Options of the rules, e.g. 'MD054.inline=false'.

        Returns:
            The warnings, as rumdl writes them in JSON.

        Raises:
            Error: If rumdl cannot be run or fails.
        """
        return json.loads(
            self._run_on_text(
                [
                    "check",
                    *self._get_text_args(rules, options or []),
                    "--output-format",
                    "json",
                ],
                text,
                # Exits with status 1 if it reports anything.
                (0, 1),
            )
        )

    def _list_files(self, repository: Repository) -> list[Path]:
        # Has no option that lists the files, but names them in its verbose output. A
        # single rule is enough for that, which keeps it fast.
        process = self._run_search(
            ["check", "--no-cache", "--verbose", "--enable", "MD012", "--", "."],
            repository,
            # Exits with status 1 if it reports anything.
            (0, 1),
        )
        return [
            Path(path)
            for path in re.findall(
                r"^Processing file: (.+)$", process.stdout, re.MULTILINE
            )
        ]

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

    def _names_fixed_files(self, process: Tool.Process) -> bool:
        # Not in all output formats, such as the one for GitHub.
        return re.search(r"^Fixed: ", process.plain_stdout, re.MULTILINE) is not None

    def _get_status(self, process: Tool.Process) -> Tool.Status:
        # Happens for a single file next to a configuration file that excludes it, which
        # rumdl only applies to that file alone.
        if (
            process.exit_status == 0
            and "No markdown files left to check" in process.plain_stderr
        ):
            return self.Status.NoFiles

        return super()._get_status(process)

    @staticmethod
    def _get_text_args(rules: list[str], options: list[str]) -> list[str]:
        return [
            "--stdin",
            "--no-config",
            "--enable",
            ",".join(rules),
            *(argument for option in options for argument in ("--config", option)),
        ]
