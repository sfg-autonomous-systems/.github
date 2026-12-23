from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from sfg_contribution_tooling.tools.result import Result
from sfg_contribution_tooling.tools.scope import Scope
from sfg_contribution_tooling.tools.searching_tool import SearchingTool
from sfg_contribution_tooling.tools.status import Status

if TYPE_CHECKING:
    from sfg_contribution_tooling.repository import Repository
    from sfg_contribution_tooling.tools.options import Options
    from sfg_contribution_tooling.tools.tool_process import ToolProcess


class Rumdl(SearchingTool):
    """Lints and formats Markdown.

    It does not separate the two. Findings it can fix belong to the format scope, and
    all findings belong to the lint scope.
    """

    name = "rumdl"
    commands: ClassVar[dict[str, frozenset[Scope]]] = {
        name: frozenset({Scope.Lint, Scope.Format})
    }
    configuration_files = (".rumdl.toml",)
    suffixes = frozenset(
        {".markdown", ".md", ".mdown", ".mdx", ".mkd", ".mkdn", ".qmd", ".rmd"}
    )

    def check(self, command: str, repository: Repository, options: Options) -> Result:
        if Scope.Lint not in options.scopes:
            # Always shows the changes, as there is no other output for this scope.
            return self._run_command(
                ["fmt", "--check", "--no-cache"], repository, options
            )

        return self._run_command(
            ["check", "--no-cache", *(["--diff"] if options.shows_diff else [])],
            repository,
            options,
        )

    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        contents = self._read_contents(
            self._find_files_with_findings(repository, options), repository
        )
        # Unlike 'check --fix', 'fmt' ignores the findings that are left.
        result = self._run_command(
            ["check", "--fix"] if Scope.Lint in options.scopes else ["fmt"],
            repository,
            options,
        )
        return self._add_changed_files(result, contents, repository)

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

    def _find_files_with_findings(
        self, repository: Repository, options: Options
    ) -> list[Path]:
        """Find the files that a fix can change.

        In some output formats, such as the one for GitHub, rumdl prints nothing about
        its fixes.

        Args:
            repository: The repository.
            options: The options.

        Returns:
            The files, relative to the repository root. Empty if rumdl fails, which the
            fix then reports.

        Raises:
            Error: If rumdl cannot be run.
        """
        paths = self._get_paths(repository)

        if not paths:
            return []

        process = self._run_on_paths(
            ["check", "--no-cache", "--output-format", "json"],
            paths,
            repository,
            options,
        )

        if process.exit_status not in (0, 1):
            return []

        return list(
            dict.fromkeys(
                Path(finding["file"]) for finding in json.loads(process.stdout or "[]")
            )
        )

    def _run_command(
        self, args: list[str], repository: Repository, options: Options
    ) -> Result:
        paths = self._get_paths(repository)

        if not paths:
            return Result(Status.NoFiles)

        process = self._run_on_paths(args, paths, repository, options)
        names_changed_files = (
            re.search(r"^Fixed: ", process.plain_stdout, re.MULTILINE) is not None
        )

        if process.exit_status == 0:
            if re.search(
                r"No markdown files (found|left) to check", process.plain_stderr
            ):
                return Result(Status.NoFiles)

            if names_changed_files:
                return Result(Status.Fixed, process.output, names_changed_files)

            return self._pass(process)

        if process.exit_status == 1:
            return Result(Status.Findings, process.output, names_changed_files)

        return Result(Status.Failed, process.output)

    def _run_on_paths(
        self,
        args: list[str],
        paths: list[str],
        repository: Repository,
        options: Options,
    ) -> ToolProcess:
        return self._run(
            [
                *args,
                "--color",
                "always" if options.has_colors else "never",
                *self._get_exclude_args(repository, options),
                "--",
                *paths,
            ],
            repository.root,
            options,
        )

    def _get_exclude_args(self, repository: Repository, options: Options) -> list[str]:
        """Get the arguments that leave out the excluded paths.

        They replace the exclusions of the configuration file, so those are added.

        Args:
            repository: The repository.
            options: The options.

        Returns:
            The arguments, which are empty if no path is excluded.
        """
        if not self._get_excluded_paths(repository):
            return []

        # For a single directory, rumdl takes the exclusions from the configuration file
        # closest to it, otherwise from the one in the repository root.
        directory = (
            repository.root / repository.directories[0]
            if len(repository.directories) == 1 and not repository.explicit_files
            else repository.root
        )
        process = self._run(["config", "--output", "json"], directory, options)

        # An invalid configuration file is reported by the command itself.
        if process.exit_status != 0:
            return []

        config = json.loads(process.stdout)["global"]
        excluded_paths = [
            path
            for path in self._get_excluded_paths(repository)
            # Only checks files of other types if the configuration file includes them.
            if config["include"] or self._is_supported(path) or path.is_dir()
        ]
        excludes = [*config["exclude"], *self._group_patterns(excluded_paths)]
        # The value is TOML, whose strings can be written as in JSON.
        return [
            "--config",
            f"global.exclude={json.dumps(excludes, ensure_ascii=False)}",
        ]

    def _group_patterns(self, paths: list[Path]) -> list[str]:
        """Create one pattern per directory for the paths in it.

        All patterns are a single argument, which Linux limits to 128 KB. Without
        recursion, thousands of files in the same directory can be excluded.

        Args:
            paths: The absolute paths.

        Returns:
            The patterns.
        """
        names: dict[Path, list[str]] = {}

        for path in paths:
            names.setdefault(path.parent, []).append(self._create_pattern(path.name))

        return [
            f"{self._create_pattern(os.path.join(parent, ''))}{{{','.join(children)}}}"
            for parent, children in names.items()
        ]

    @staticmethod
    def _get_text_args(rules: list[str], options: list[str]) -> list[str]:
        return [
            "--stdin",
            "--no-config",
            "--enable",
            ",".join(rules),
            *(argument for option in options for argument in ("--config", option)),
        ]
