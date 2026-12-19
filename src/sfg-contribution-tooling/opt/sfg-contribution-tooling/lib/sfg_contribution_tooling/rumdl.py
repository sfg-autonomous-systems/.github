from __future__ import annotations

import json
import subprocess
from typing import Any

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.errors import Error


def _run(
    command: str,
    text: str,
    rules: list[str],
    options: list[str],
    extra_args: list[str],
) -> str:
    """Run the shipped rumdl on Markdown, ignoring any rumdl configuration around.

    Args:
        command: Either "fmt", which prints the fixed Markdown, or "check".
        text: The Markdown.
        rules: The only rules to run.
        options: Options of the rules.
        extra_args: Further arguments.

    Returns:
        The output of rumdl.

    Raises:
        Error: If rumdl fails.
    """
    args = [
        str(constants.RUMDL_BINARY),
        command,
        "--stdin",
        "--no-config",
        "--enable",
        ",".join(rules),
    ]

    for option in options:
        args += ["--config", option]

    result = subprocess.run(
        [*args, *extra_args],
        input=text,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )

    # Only the check exits with status 1, if it reports anything.
    if result.returncode not in ((0, 1) if command == "check" else (0,)):
        raise Error(f"rumdl failed with status {result.returncode}: {result.stderr}")

    return result.stdout


def fix(text: str, rules: list[str], options: list[str] | None = None) -> str:
    """Fix Markdown with some rules of the shipped rumdl.

    Args:
        text: The Markdown.
        rules: The only rules to run.
        options: Options of the rules, e.g. "MD054.full=false".

    Returns:
        The fixed Markdown.

    Raises:
        Error: If rumdl fails.
    """
    return _run("fmt", text, rules, options or [], [])


def check(
    text: str, rules: list[str], options: list[str] | None = None
) -> list[dict[str, Any]]:
    """Check Markdown with some rules of the shipped rumdl.

    Args:
        text: The Markdown.
        rules: The only rules to run.
        options: Options of the rules, e.g. "MD054.inline=false".

    Returns:
        The warnings, as rumdl writes them in JSON.

    Raises:
        Error: If rumdl fails.
    """
    return json.loads(
        _run("check", text, rules, options or [], ["--output-format", "json"])
    )
