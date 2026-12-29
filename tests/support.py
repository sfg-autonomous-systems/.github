"""Helpers for testing the installed sfg-contribution-tooling package."""

from __future__ import annotations

import hashlib
import os
import subprocess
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


PROGRAM_NAME = "sfg-contribution-tooling"
INSTALL_PREFIX = Path("/opt/sfg-contribution-tooling")
CONFIG_DIRECTORY = INSTALL_PREFIX / "share" / "config"
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
# A file with findings for each command of the tools, and the same file without them.
SAMPLES = {
    "ruff check": (
        "lint.py",
        "from __future__ import annotations\n\nimport os\n",
        "from __future__ import annotations\n",
    ),
    "ruff format": (
        "format.py",
        "from __future__ import annotations\n\nx = [1,2]\n",
        "from __future__ import annotations\n\nx = [1, 2]\n",
    ),
    "ty": (
        "types.py",
        'from __future__ import annotations\n\nx: int = "a"\n',
        "from __future__ import annotations\n\nx: int = 1\n",
    ),
    "rumdl": ("README.md", "# Title\n\n\n\nText\n", "# Title\n\nText\n"),
    "dprint": ("data.json", '{"a":1}\n', '{ "a": 1 }\n'),
    "gersemi": ("CMakeLists.txt", "PROJECT( x )\n", "project(x)\n"),
    "clang-format": ("main.cpp", "int  x;\n", "int x;\n"),
    "shellcheck": (
        "lint.sh",
        "#!/usr/bin/env bash\necho ${1}\n",
        '#!/usr/bin/env bash\necho "${1}"\n',
    ),
    "shfmt": (
        "format",
        "#!/usr/bin/env bash\nif true;then echo; fi\n",
        "#!/usr/bin/env bash\nif true; then echo; fi\n",
    ),
    "actionlint": (
        ".github/workflows/ci.yaml",
        "on: push\njobs:\n  a:\n    steps: []\n",
        "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: ls\n",
    ),
}
# The tools whose findings are only reported.
REPORTING_COMMANDS = ("ty", "shellcheck", "actionlint")
# The variables that make the tools create annotations in a workflow.
GITHUB_OUTPUT_FORMAT = {
    "RUFF_OUTPUT_FORMAT": "github",
    "RUMDL_OUTPUT_FORMAT": "github",
}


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

    def write_samples(self, *, has_findings: bool) -> None:
        for path, content, clean_content in SAMPLES.values():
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
