from __future__ import annotations

import json
from typing import Any

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.tools import process


def fix(text: str, rules: list[str], options: list[str] | None = None) -> str:
    """Fix Markdown with some rules of the shipped rumdl.

    Args:
        text: The Markdown.
        rules: The only rules to run.
        options: Options of the rules, e.g. 'MD054.full=false'.

    Returns:
        The fixed Markdown.

    Raises:
        Error: If rumdl cannot be run or fails.
    """
    return _run("fmt", text, rules, options or [], [])


def check(
    text: str, rules: list[str], options: list[str] | None = None
) -> list[dict[str, Any]]:
    """Check Markdown with some rules of the shipped rumdl.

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
        _run("check", text, rules, options or [], ["--output-format", "json"])
    )


def _run(
    command: str, text: str, rules: list[str], options: list[str], extra_args: list[str]
) -> str:
    args = [command, "--stdin", "--no-config", "--enable", ",".join(rules)]

    for option in options:
        args += ["--config", option]

    # Only the check exits with status 1, if it reports anything.
    return process.run(
        constants.RUMDL_BINARY,
        [*args, *extra_args],
        text,
        (0, 1) if command == "check" else (0,),
    )
