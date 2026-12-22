from __future__ import annotations

import abc
import enum
import os
import re
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants, files
from sfg_contribution_tooling.errors import Error
from sfg_contribution_tooling.tools.result import Result, Status

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from sfg_contribution_tooling.repository import Repository


class Scope(enum.Enum):
    """What a tool checks, as chosen by the '--scope' option."""

    Lint = "lint"
    Format = "format"


@dataclass(frozen=True)
class Options:
    """The options of 'check' and 'fix' that change how the tools are called."""

    scopes: frozenset[Scope]
    # Whether 'check' shows the changes 'fix' would make.
    shows_diff: bool
    has_colors: bool


@dataclass
class ToolProcess:
    """A finished process of a tool."""

    exit_status: int
    stdout: str
    stderr: str

    # The escape sequences of colors and of the links some tools print with them.
    _ESCAPE_SEQUENCE: ClassVar[re.Pattern[str]] = re.compile(
        r"\x1b\[[0-9;]*[A-Za-z]|\x1b\]8;[^\x1b\x07]*(?:\x1b\\|\x07)"
    )

    @property
    def output(self) -> str:
        return "".join(
            text if text.endswith("\n") else f"{text}\n"
            for text in (self.stdout.strip("\n"), self.stderr.strip("\n"))
            if text.strip()
        )

    @property
    def plain_stdout(self) -> str:
        return self._ESCAPE_SEQUENCE.sub("", self.stdout)

    @property
    def plain_stderr(self) -> str:
        return self._ESCAPE_SEQUENCE.sub("", self.stderr)


class Tool(abc.ABC):
    """A packaged tool, run on a repository or on text.

    The tools run in the repository root, so that each finds its own configuration file
    and prints paths relative to it.
    """

    name: ClassVar[str]
    # The commands of the tool that run one after another, by their name in the output,
    # with the scopes they belong to.
    commands: ClassVar[dict[str, frozenset[Scope]]]
    # The configuration files the tool needs in the repository root.
    configuration_files: ClassVar[tuple[str, ...]] = ()

    # Limits the arguments of one call, as Linux allows about 2 MB including the
    # environment.
    _MAX_ARGUMENTS_SIZE: ClassVar[int] = 1_000_000

    @property
    def binary(self) -> Path:
        return constants.BINARY_DIRECTORY / self.name

    @abc.abstractmethod
    def has_files(self, repository: Repository) -> bool:
        """Check whether the repository contains files of the languages of the tool.

        Does not consider the configuration file of the tool, which may be missing.

        Args:
            repository: The repository.

        Returns:
            Whether there are such files.

        Raises:
            Error: If finding the files fails.
        """

    @abc.abstractmethod
    def check(self, command: str, repository: Repository, options: Options) -> Result:
        """Check the repository without changing any file.

        Args:
            command: One of the commands of the tool.
            repository: The repository.
            options: The options.

        Returns:
            The result.

        Raises:
            Error: If the tool cannot be run.
        """

    @abc.abstractmethod
    def fix(self, command: str, repository: Repository, options: Options) -> Result:
        """Fix what can be fixed safely and report what is left.

        Args:
            command: One of the commands of the tool.
            repository: The repository.
            options: The options.

        Returns:
            The result.

        Raises:
            Error: If the tool cannot be run.
        """

    def _run(self, args: list[str], directory: Path, options: Options) -> ToolProcess:
        """Run the tool in a directory.

        Args:
            args: Arguments of the tool.
            directory: Directory to run the tool in.
            options: The options.

        Returns:
            The finished process.

        Raises:
            Error: If the tool cannot be run.
        """
        color_variables = ("NO_COLOR", "FORCE_COLOR", "CLICOLOR", "CLICOLOR_FORCE")
        environment = {
            name: value
            for name, value in os.environ.items()
            if name not in color_variables
        }
        # The output is captured, so the tools cannot see whether it ends up in a
        # terminal.
        environment["FORCE_COLOR" if options.has_colors else "NO_COLOR"] = "1"

        try:
            result = subprocess.run(
                [str(self.binary), *args],
                cwd=directory,
                env=environment,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as error:
            raise Error(f"{self.binary}: {files.describe_error(error)}") from None

        return ToolProcess(result.returncode, result.stdout, result.stderr)

    def _run_on_files(
        self,
        args: list[str],
        filepaths: list[Path],
        repository: Repository,
        options: Options,
    ) -> Iterator[ToolProcess]:
        """Run the tool on files, several times if there are too many for one call.

        Args:
            args: Arguments of the tool in front of the files.
            filepaths: The files, relative to the repository root.
            repository: The repository.
            options: The options.

        Yields:
            The finished processes.

        Raises:
            Error: If the tool cannot be run.
        """
        chunk: list[str] = []
        size = 0

        for filepath in map(str, filepaths):
            # Each argument also takes up a pointer and a terminating null byte.
            argument_size = len(os.fsencode(filepath)) + 9

            if chunk and size + argument_size > self._MAX_ARGUMENTS_SIZE:
                yield self._run([*args, "--", *chunk], repository.root, options)
                chunk = []
                size = 0

            chunk.append(filepath)
            size += argument_size

        if chunk:
            yield self._run([*args, "--", *chunk], repository.root, options)

    def _run_on_text(
        self, args: list[str], text: str, allowed_statuses: tuple[int, ...] = (0,)
    ) -> str:
        """Run the tool on text.

        Args:
            args: Arguments of the tool.
            text: Text to pass on stdin.
            allowed_statuses: Exit statuses that do not mean the tool failed.

        Returns:
            The output of the tool.

        Raises:
            Error: If the tool cannot be run or fails.
        """
        try:
            result = subprocess.run(
                [str(self.binary), *args],
                input=text,
                capture_output=True,
                encoding="utf-8",
                check=False,
            )
        except OSError as error:
            raise Error(f"{self.binary}: {files.describe_error(error)}") from None

        if result.returncode not in allowed_statuses:
            raise Error(f"{self.name} failed: {result.stderr.strip()}")

        return result.stdout

    @staticmethod
    def _pass(process: ToolProcess) -> Result:
        """Create the result of a tool that found nothing, showing only its warnings."""
        return Result(
            Status.Passed, process.output if process.plain_stderr.strip() else ""
        )

    @staticmethod
    def _add_changed_files(
        result: Result, contents: dict[Path, bytes], repository: Repository
    ) -> Result:
        """Add the changed files to the result of a tool that does not name them.

        Args:
            result: The result of the tool.
            contents: The files with their contents before running the tool, relative to
                the repository root.
            repository: The repository.

        Returns:
            The result with the changed files in front of its output.

        Raises:
            Error: If a file cannot be read.
        """
        changed_files = [
            filepath
            for filepath, content in contents.items()
            if files.read_bytes(repository.root / filepath) != content
        ]
        return Result(
            Status.Fixed
            if changed_files and result.status is Status.Passed
            else result.status,
            "".join(f"{filepath}\n" for filepath in changed_files) + result.output,
        )
