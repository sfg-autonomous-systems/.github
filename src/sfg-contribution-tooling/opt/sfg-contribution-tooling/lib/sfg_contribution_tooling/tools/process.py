from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from sfg_contribution_tooling import files
from sfg_contribution_tooling.errors import Error

if TYPE_CHECKING:
    from pathlib import Path


def run(
    binary: Path, args: list[str], text: str, allowed_statuses: tuple[int, ...] = (0,)
) -> str:
    """Run a shipped tool on text.

    Args:
        binary: Path of the tool.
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
            [str(binary), *args],
            input=text,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as error:
        raise Error(f"{binary}: {files.describe_error(error)}") from None

    if result.returncode not in allowed_statuses:
        raise Error(f"{binary.name} failed: {result.stderr.strip()}")

    return result.stdout
