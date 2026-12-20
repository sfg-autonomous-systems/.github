from __future__ import annotations


class Error(Exception):
    """An error that ends the command with a message instead of a traceback."""


class UnexpectedTypeError(Error):
    """A section or one of its parents has the wrong JSON type."""


class SettingConflictError(Error):
    """A setting has different values that cannot be appended to each other."""

    def __init__(self, key_path: tuple[str, ...]) -> None:
        super().__init__(".".join(key_path))
        self.key_path = key_path
