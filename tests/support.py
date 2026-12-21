"""Helpers for testing the installed sfg-contribution-tooling package."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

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


def read_settings(filepath: Path) -> tuple[dict[str, Any], dict[str, str]]:
    """Read a 'settings.json' created by init, with the section of each setting.

    A created file has a "// <name> Settings" comment above the first setting of each
    language and no other comments.

    Args:
        filepath: The 'settings.json' to read.

    Returns:
        The settings, and the name of the section each top-level setting is in.

    Raises:
        ValueError: If a setting is written more than once.
    """
    lines = filepath.read_text().splitlines()
    sections: dict[str, str] = {}
    section = ""

    for line in lines:
        if line.startswith("    // ") and line.endswith(" Settings"):
            section = line.removeprefix("    // ").removesuffix(" Settings")
        elif line.startswith('    "'):
            key, _ = json.JSONDecoder().raw_decode(line.strip())

            if key in sections:
                raise ValueError(f"{filepath}: '{key}' is written more than once")

            sections[key] = section

    settings = json.loads(
        "\n".join(line for line in lines if not line.lstrip().startswith("//"))
    )
    return settings, sections
