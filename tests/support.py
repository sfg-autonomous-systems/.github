"""Helpers for testing the installed sfg-contribution-tooling package."""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path

PROGRAM_NAME = "sfg-contribution-tooling"
INSTALL_PREFIX = Path("/opt/sfg-contribution-tooling")
CONFIG_DIRECTORY = INSTALL_PREFIX / "share" / "config"
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent


class CliTestCase(unittest.TestCase):
    """Runs the command line interface in a temporary directory of its own."""

    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.directory = Path(temporary_directory.name)

    def run_cli(
        self, *args: str, expected_status: int = 0
    ) -> subprocess.CompletedProcess[str]:
        """Run the command line interface in the temporary directory.

        Args:
            *args: Arguments of the command line interface.
            expected_status: Exit status the run must have.

        Returns:
            The finished process, with its output.
        """
        result = subprocess.run(
            [PROGRAM_NAME, *args],
            cwd=self.directory,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            expected_status,
            f"Exit status of '{PROGRAM_NAME} {' '.join(args)}'\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )
        return result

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
