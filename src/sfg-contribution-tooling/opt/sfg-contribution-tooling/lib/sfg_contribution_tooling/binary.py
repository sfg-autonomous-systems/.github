from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from sfg_contribution_tooling import constants, files
from sfg_contribution_tooling.errors import Error

if TYPE_CHECKING:
    from pathlib import Path


class Binary:
    """A packaged binary."""

    @dataclass(frozen=True)
    class Process:
        """A finished process of a binary."""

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

    def __init__(
        self, name: str, environment_variables: dict[str, str | None] | None = None
    ) -> None:
        """Create a binary.

        Args:
            name: The name of the file.
            environment_variables: The environment variables to set for the binary, or
                to hide from it if the value is 'None'. Those for colors are always
                handled.
        """
        self._name = name
        self._environment_variables = environment_variables or {}

    def run(
        self,
        args: list[str],
        *,
        directory: Path | None = None,
        text: str | None = None,
        has_colors: bool = False,
        allowed_statuses: tuple[int, ...] | None = None,
    ) -> Process:
        """Run the binary.

        Args:
            args: The arguments.
            directory: The directory to run it in, or None for the current one.
            text: The text to pass on stdin, or None for no input.
            has_colors: Whether the output is colored.
            allowed_statuses: The exit statuses that do not mean it failed, or None to
                accept any.

        Returns:
            The finished process.

        Raises:
            Error: If the binary cannot be run or exits with another status.
        """
        path = constants.BINARY_DIRECTORY / self._name

        try:
            result = subprocess.run(
                [str(path), *args],
                cwd=directory,
                env=self._create_environment(has_colors),
                stdin=subprocess.DEVNULL if text is None else None,
                input=None if text is None else text.encode(),
                capture_output=True,
                check=False,
            )
        except OSError as error:
            raise Error(
                f"'{path}' cannot be run: {files.describe_error(error)}."
            ) from None

        # Not decoded by 'subprocess', which would also convert the line endings. Keeps
        # invalid bytes, as the names of files can contain them.
        process = self.Process(
            result.returncode,
            result.stdout.decode(errors="surrogateescape"),
            result.stderr.decode(errors="surrogateescape"),
        )

        if allowed_statuses is not None and process.exit_status not in allowed_statuses:
            message = process.stderr.strip() or process.output.strip()
            raise Error(f"{self._name} failed: {message}")

        return process

    def _create_environment(self, has_colors: bool) -> dict[str, str]:
        variables = {
            **os.environ,
            "NO_COLOR": None,
            "FORCE_COLOR": None,
            "CLICOLOR": None,
            "CLICOLOR_FORCE": None,
            # The output is captured, so the binary cannot see whether it ends up in a
            # terminal.
            "FORCE_COLOR" if has_colors else "NO_COLOR": "1",
            **self._environment_variables,
        }
        return {name: value for name, value in variables.items() if value is not None}
