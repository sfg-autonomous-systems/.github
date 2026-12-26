from __future__ import annotations

import abc
import enum
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants, files
from sfg_contribution_tooling.errors import Error

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from sfg_contribution_tooling.repository import Repository


class Tool(abc.ABC):
    """A packaged tool, run on a repository or on text.

    The tools run in the repository root, so that each finds its own configuration file
    and prints paths relative to it.
    """

    class Scope(enum.Enum):
        """What a tool checks, as chosen by the '--scope' option."""

        Lint = "lint"
        Format = "format"

    class Status(enum.Enum):
        """The status of a tool in the summary, from the least to the most important."""

        Skipped = "skipped"
        NoFiles = "no files"
        Passed = "passed"
        Fixed = "fixed"
        Findings = "findings"
        Failed = "failed"

    @dataclass(frozen=True)
    class Options:
        """The options of the check command that change how the tools are called."""

        scopes: frozenset[Tool.Scope]
        # Whether to show the changes a fix would make.
        shows_diff: bool
        has_colors: bool

        @property
        def color(self) -> str:
            """The value for the '--color' option that several tools have."""
            return "always" if self.has_colors else "never"

    @dataclass
    class Result:
        """The result of running a tool."""

        status: Tool.Status
        # Only the output worth showing, so it is empty if there is nothing to report.
        output: str = ""

        @classmethod
        def combine(cls, results: Iterable[Tool.Result]) -> Tool.Result:
            """Combine the results of several runs of the same tool.

            Args:
                results: The results.

            Returns:
                The most important status with the output of all runs, or the status for
                no files if there are no results.
            """
            results = list(results)
            return cls(
                max(
                    (result.status for result in results),
                    key=list(Tool.Status).index,
                    default=Tool.Status.NoFiles,
                ),
                "".join(result.output for result in results),
            )

    @dataclass
    class Process:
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

    NAME: ClassVar[str]
    # The commands of the tool that run one after another, by their name in the output,
    # with the scopes they belong to.
    COMMANDS: ClassVar[dict[str, frozenset[Scope]]]
    # The configuration files the tool needs in the repository root.
    CONFIGURATION_FILES: ClassVar[tuple[str, ...]] = ()
    # Whether a fix changes files, instead of only reporting the findings.
    CAN_FIX: ClassVar[bool] = True

    # The files of the tool: the ends of their names and their whole names, both in
    # lowercase, and the interpreters in the shebangs of scripts without a suffix.
    _SUFFIXES: ClassVar[tuple[str, ...]] = ()
    _FILENAMES: ClassVar[frozenset[str]] = frozenset()
    _INTERPRETERS: ClassVar[frozenset[str]] = frozenset()

    # What the exit statuses of the tool stand for. All others are failures.
    _STATUSES: ClassVar[dict[int, Status]] = {0: Status.Passed, 1: Status.Findings}
    # Printed with exit status 0 if the configuration file excludes all passed files.
    _NO_FILES_MESSAGE: ClassVar[str | None] = None

    # Limits the arguments of one call, as Linux allows about 2 MB including the
    # environment.
    _MAX_ARGUMENTS_SIZE: ClassVar[int] = 1_000_000
    # Limits the files of one call, for tools whose run time grows with their square.
    _MAX_FILES: ClassVar[int] = sys.maxsize

    @property
    def binary(self) -> Path:
        return constants.BINARY_DIRECTORY / self.NAME

    def find_files(self, repository: Repository) -> list[Path]:
        """Find the files to run the tool on.

        Args:
            repository: The repository.

        Returns:
            The files of the repository that the tool supports and its configuration
            does not exclude, relative to the root.

        Raises:
            Error: If the tool searches the files itself and fails.
        """
        listed = {
            *self._list_files(repository),
            # Left out by the tools that search the files themselves.
            *(
                path
                for path in repository.ignored_files
                if self._is_supported(path, repository)
            ),
        }
        return [path for path in repository.files if path in listed]

    def needs_configuration_files(
        self, filepaths: list[Path], repository: Repository
    ) -> bool:
        """Check whether the configuration files are required for the found files.

        Args:
            filepaths: The files found for the tool, relative to the repository root.
            repository: The repository.

        Returns:
            Whether a missing configuration file is an error.
        """
        return bool(filepaths)

    def check(
        self,
        command: str,
        filepaths: list[Path],
        repository: Repository,
        options: Options,
    ) -> Result:
        """Check files without changing them.

        Args:
            command: One of the commands of the tool.
            filepaths: The files, relative to the repository root.
            repository: The repository.
            options: The options.

        Returns:
            The result.

        Raises:
            Error: If the tool cannot be run.
        """
        return self.Result.combine(
            self._create_result(process)
            for process in self._run_on_files(
                self._get_check_args(command, options),
                filepaths,
                repository,
                has_colors=options.has_colors,
            )
        )

    def fix(
        self,
        command: str,
        filepaths: list[Path],
        repository: Repository,
        options: Options,
    ) -> Result:
        """Fix what can be fixed safely and report what is left.

        Names the changed files in front of the output, unless the tool does so itself.

        Args:
            command: One of the commands of the tool.
            filepaths: The files, relative to the repository root.
            repository: The repository.
            options: The options.

        Returns:
            The result.

        Raises:
            Error: If the tool cannot be run or a file cannot be read.
        """
        if not self.CAN_FIX:
            return self.check(command, filepaths, repository, options)

        contents = {
            filepath: files.read_bytes(repository.root / filepath)
            for filepath in self._find_fixable_files(filepaths, repository)
        }
        processes = list(
            self._run_on_files(
                self._get_fix_args(command, options),
                filepaths,
                repository,
                has_colors=options.has_colors,
            )
        )
        result = self.Result.combine(map(self._create_result, processes))
        changed_files = [
            filepath
            for filepath, content in contents.items()
            if files.read_bytes(repository.root / filepath) != content
        ]

        if not changed_files:
            return result

        names = (
            ""
            if any(map(self._names_fixed_files, processes))
            else "".join(f"{filepath}\n" for filepath in changed_files)
        )
        return self.Result(
            self.Status.Fixed if result.status is self.Status.Passed else result.status,
            names + "".join(process.output for process in processes),
        )

    @abc.abstractmethod
    def _get_check_args(self, command: str, options: Options) -> list[str]:
        """Get the arguments that check files without changing them.

        Args:
            command: One of the commands of the tool.
            options: The options.

        Returns:
            The arguments in front of the files.
        """

    def _get_fix_args(self, command: str, options: Options) -> list[str]:
        """Get the arguments that fix files. Only called if the tool can fix.

        Args:
            command: One of the commands of the tool.
            options: The options.

        Returns:
            The arguments in front of the files.
        """
        raise NotImplementedError

    def _list_files(self, repository: Repository) -> list[Path]:
        """List the files of the tool, which can include some outside the passed paths.

        Args:
            repository: The repository.

        Returns:
            The files, relative to the repository root.

        Raises:
            Error: If the tool searches the files itself and fails.
        """
        return [
            path for path in repository.files if self._is_supported(path, repository)
        ]

    def _is_supported(self, filepath: Path, repository: Repository) -> bool:
        name = filepath.name.lower()
        return (
            name.endswith(self._SUFFIXES)
            or name in self._FILENAMES
            or (
                bool(self._INTERPRETERS)
                and not filepath.suffix
                and not self._INTERPRETERS.isdisjoint(
                    self._read_shebang(repository.root / filepath)
                )
            )
        )

    def _find_fixable_files(
        self, filepaths: list[Path], repository: Repository
    ) -> list[Path]:
        """Find the files a fix can change, which are read before and after it.

        Args:
            filepaths: The files to fix, relative to the repository root.
            repository: The repository.

        Returns:
            All of the files, unless the tool overrides this.
        """
        return filepaths

    def _names_fixed_files(self, process: Process) -> bool:
        """Check whether the output of a fix already names the files it changed."""
        return False

    def _create_argument(self, filepath: Path) -> str:
        """Create the argument that passes a file to the tool."""
        return str(filepath)

    def _get_status(self, process: Process) -> Status:
        if (
            process.exit_status == 0
            and self._NO_FILES_MESSAGE is not None
            and self._NO_FILES_MESSAGE in process.plain_stderr
        ):
            return self.Status.NoFiles

        return self._STATUSES.get(process.exit_status, self.Status.Failed)

    def _create_result(self, process: Process) -> Result:
        status = self._get_status(process)

        # Without findings, the output is only worth showing if there are warnings.
        if status is self.Status.NoFiles or (
            status is self.Status.Passed and not process.plain_stderr.strip()
        ):
            return self.Result(status)

        return self.Result(status, process.output)

    def _run(
        self, args: list[str], directory: Path, *, has_colors: bool = False
    ) -> Process:
        """Run the tool in a directory.

        Args:
            args: Arguments of the tool.
            directory: Directory to run the tool in.
            has_colors: Whether the output is colored.

        Returns:
            The finished process.

        Raises:
            Error: If the tool cannot be run.
        """
        removed_variables = (
            "NO_COLOR",
            "FORCE_COLOR",
            "CLICOLOR",
            "CLICOLOR_FORCE",
            # Makes ruff write its output to a file, even into the repository.
            "RUFF_OUTPUT_FILE",
        )
        environment = {
            name: value
            for name, value in os.environ.items()
            if name not in removed_variables
        }
        # The output is captured, so the tools cannot see whether it ends up in a
        # terminal.
        environment["FORCE_COLOR" if has_colors else "NO_COLOR"] = "1"

        try:
            result = subprocess.run(
                [str(self.binary), *args],
                cwd=directory,
                env=environment,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise Error(f"{self.binary}: {files.describe_error(error)}") from None

        # Not decoded by 'subprocess', which would also convert the line endings. Keeps
        # invalid bytes, as the names of files can contain them.
        return self.Process(
            result.returncode,
            result.stdout.decode(errors="surrogateescape"),
            result.stderr.decode(errors="surrogateescape"),
        )

    def _run_search(
        self,
        args: list[str],
        repository: Repository,
        allowed_statuses: tuple[int, ...] = (0,),
    ) -> Process:
        """Run the tool to find files or to validate its configuration.

        Args:
            args: Arguments of the tool.
            repository: The repository.
            allowed_statuses: Exit statuses that do not mean the tool failed.

        Returns:
            The finished process.

        Raises:
            Error: If the tool cannot be run or fails.
        """
        process = self._run(args, repository.root)

        if process.exit_status not in allowed_statuses:
            # Without the files found so far, if the error is printed separately.
            raise Error(process.stderr.strip() or process.output.strip())

        return process

    def _run_on_files(
        self,
        args: list[str],
        filepaths: list[Path],
        repository: Repository,
        *,
        has_colors: bool = False,
    ) -> Iterator[Process]:
        """Run the tool on files, several times if there are too many for one call.

        Args:
            args: Arguments of the tool in front of the files.
            filepaths: The files, relative to the repository root.
            repository: The repository.
            has_colors: Whether the output is colored.

        Yields:
            The finished processes.

        Raises:
            Error: If the tool cannot be run.
        """
        chunk: list[str] = []
        size = 0

        for argument in map(self._create_argument, filepaths):
            # Each argument also takes up a pointer and a terminating null byte.
            argument_size = len(os.fsencode(argument)) + 9

            if chunk and (
                len(chunk) == self._MAX_FILES
                or size + argument_size > self._MAX_ARGUMENTS_SIZE
            ):
                yield self._run(
                    [*args, "--", *chunk], repository.root, has_colors=has_colors
                )
                chunk = []
                size = 0

            chunk.append(argument)
            size += argument_size

        if chunk:
            yield self._run(
                [*args, "--", *chunk], repository.root, has_colors=has_colors
            )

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
            raise Error(f"{self.NAME} failed: {result.stderr.strip()}")

        return result.stdout

    @staticmethod
    def _read_shebang(filepath: Path) -> set[str]:
        """Read the names of the programs in the shebang of a script.

        Args:
            filepath: The path of the file.

        Returns:
            The names without directories and versions, such as 'env' and 'python'.
            Empty if there is no shebang or the file cannot be read.
        """
        try:
            with filepath.open("rb") as file:
                first_line = file.readline(256)
        except OSError:
            return set()

        if not first_line.startswith(b"#!"):
            return set()

        return {
            word.rpartition("/")[2].rstrip("0123456789.")
            for word in first_line[2:].decode(errors="replace").split()
        }

    @staticmethod
    def _parse_paths(output: str, repository: Repository) -> list[Path]:
        """Parse the output of a tool that prints one absolute path per line.

        Args:
            output: The output.
            repository: The repository the paths are in.

        Returns:
            The paths, relative to the repository root.
        """
        root = os.path.join(repository.root, "")
        # A path can contain newlines itself.
        return [
            Path(path).relative_to(repository.root)
            for path in re.split(rf"\n(?={re.escape(root)})", output.removesuffix("\n"))
            if path.startswith(root)
        ]
