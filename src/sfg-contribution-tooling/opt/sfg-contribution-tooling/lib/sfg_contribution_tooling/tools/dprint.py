from __future__ import annotations

from sfg_contribution_tooling import constants
from sfg_contribution_tooling.tools import process


def format(text: str, filename: str) -> str:
    """Format text with the shipped dprint and its shipped configuration.

    Args:
        text: The text.
        filename: Name of the file, which selects the plugin. Pass the bare name, as
            a path could match the includes or excludes of 'dprint.jsonc' and skip the
            file.

    Returns:
        The formatted text.

    Raises:
        Error: If dprint cannot be run or fails.
    """
    return process.run(
        constants.DPRINT_BINARY,
        [
            "fmt",
            "--stdin",
            filename,
            "--config",
            str(constants.CONFIG_DIRECTORY / "dprint.jsonc"),
        ],
        text,
    )
