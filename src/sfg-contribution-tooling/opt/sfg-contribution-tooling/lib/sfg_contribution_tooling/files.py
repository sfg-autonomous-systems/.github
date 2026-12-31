from __future__ import annotations

import os
from pathlib import Path

from sfg_contribution_tooling.errors import Error


def describe_error(error: Exception) -> str:
    """Return the reason of a file error without the path.

    The path is not included because it is already printed in the message.

    Args:
        error: The error raised when accessing the file.

    Returns:
        The message of the operating system if there is one, otherwise the error as a
        string.
    """
    if isinstance(error, OSError) and error.strerror:
        return error.strerror

    return str(error)


def read_bytes(filepath: Path) -> bytes:
    try:
        return filepath.read_bytes()
    except OSError as error:
        raise Error(
            f"'{os.path.relpath(filepath)}' cannot be read: {describe_error(error)}."
        ) from None


def read_text(filepath: Path) -> str:
    try:
        return filepath.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Error(
            f"'{os.path.relpath(filepath)}' cannot be read: {describe_error(error)}."
        ) from None


def read_shebang(filepath: Path) -> set[str]:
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


def write(filepath: Path, content: str | bytes, verb: str, note: str = "") -> None:
    """Write the file, creating its directory.

    Prints a sentence with the verb, the path relative to the current directory and the
    note.

    Args:
        filepath: File to write.
        content: Bytes, or text to write as UTF-8.
        verb: Word starting the printed sentence, such as 'Created'.
        note: Text to print after the path, without a period.

    Raises:
        Error: If the directory or the file cannot be written.
    """
    try:
        filepath.parent.mkdir(parents=True, exist_ok=True)

        if isinstance(content, bytes):
            filepath.write_bytes(content)
        else:
            filepath.write_text(content, encoding="utf-8")
    except OSError as error:
        raise Error(
            f"'{os.path.relpath(filepath)}' cannot be written: {describe_error(error)}."
        ) from None

    print(f"{verb} '{os.path.relpath(filepath)}'{note}.")
