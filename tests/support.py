"""Helpers for testing the installed sfg-contribution-tooling package."""

from __future__ import annotations

import hashlib
import importlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from typing_extensions import override
else:
    # Not imported from the package, as type checkers cannot find the installed one.
    _MethodType = TypeVar("_MethodType")

    def override(method: _MethodType) -> _MethodType:
        """Mark a method as an override, like 'typing.override' in Python 3.12."""
        return method


# Not taken from the constants of the package, as it is needed to find them.
# Configuration files also rely on this exact path.
INSTALL_PREFIX = Path("/opt/sfg-contribution-tooling")

# The installed package is not on the module search path, so it is imported from its
# installation directory.
sys.path.insert(0, str(INSTALL_PREFIX / "lib"))
constants = importlib.import_module("sfg_contribution_tooling.constants")

PROGRAM_NAME: str = constants.PROGRAM_NAME
BINARY_DIRECTORY: Path = constants.BINARY_DIRECTORY
CONFIG_DIRECTORY: Path = constants.CONFIG_DIRECTORY
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent


class CliTestCase(unittest.TestCase):
    """Runs the command line interface in a temporary directory of its own."""

    @override
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.directory = Path(temporary_directory.name)

    def run_cli(
        self, *args: str, directory: str = ".", expected_status: int | None = 0
    ) -> subprocess.CompletedProcess[str]:
        """Run the command line interface.

        Args:
            *args: Arguments of the command line interface.
            directory: Directory to run it in, relative to the temporary directory.
            expected_status: Exit status the run must have, or None to accept any.

        Returns:
            The finished process, with its output.
        """
        result = subprocess.run(
            [PROGRAM_NAME, *args],
            cwd=self.directory / directory,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertIn(
            result.returncode,
            (result.returncode if expected_status is None else expected_status,),
            f"Exit status of '{PROGRAM_NAME} {' '.join(args)}'\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )
        return result

    def run_git(self, *args: str, directory: str = ".") -> None:
        """Run git in a directory, independent of the configuration of the user.

        Args:
            *args: Arguments of git.
            directory: Directory, relative to the temporary directory.
        """
        subprocess.run(
            [
                "git",
                "-c",
                "protocol.file.allow=always",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                *args,
            ],
            cwd=self.directory / directory,
            env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull},
            capture_output=True,
            check=True,
        )

    def write_file(self, path: str, content: str) -> None:
        """Write a file, creating its directory.

        Args:
            path: Path of the file, relative to the temporary directory.
            content: Content of the file.
        """
        filepath = self.directory / path
        filepath.parent.mkdir(parents=True, exist_ok=True)
        filepath.write_text(content)

    def hash_files(self) -> dict[str, str]:
        """Hash every file in the temporary directory.

        Returns:
            The SHA-256 hash of each file, by its path relative to the directory.
        """
        return {
            str(filepath.relative_to(self.directory)): hashlib.sha256(
                filepath.read_bytes()
            ).hexdigest()
            for filepath in sorted(self.directory.rglob("*"))
            if filepath.is_file()
        }


class CheckTestCase(CliTestCase):
    """Runs the check command in a git repository with the shipped configuration."""

    @override
    def setUp(self) -> None:
        super().setUp()
        self.run_git("init", "--quiet")
        self.run_cli("init")

    def write_samples(
        self, samples: dict[str, tuple[str, str, str]], *, has_findings: bool
    ) -> None:
        """Write the sample file of each command.

        Args:
            samples: Path, content with findings and clean content, by command.
            has_findings: Whether to write the content with findings.
        """
        for path, content, clean_content in samples.values():
            self.write_file(path, content if has_findings else clean_content)

    def run_tools(
        self, *args: str, expected_status: int = 0
    ) -> tuple[dict[str, str], str]:
        """Run the command line interface and read its summary.

        Args:
            *args: Arguments of the command line interface.
            expected_status: Exit status the run must have.

        Returns:
            The status of each command in the summary, and the output in front of it.
        """
        output, _, summary = self.run_cli(
            *args, expected_status=expected_status
        ).stdout.partition("== Summary ==\n")
        return (
            {
                line[:16].strip(): line[16:]
                for line in summary.partition("\n\n")[0].splitlines()
            },
            output,
        )
