from __future__ import annotations


class Error(Exception):
    """An error that ends the command with a message instead of a traceback."""


class UnexpectedTypeError(Error):
    """A section or one of its parents has the wrong JSON type."""


class InvalidValueError(Error):
    """A value of the language setups file is invalid.

    'key_path' leads to the value from where the error was raised. Callers that
    catch it can add their own keys in front with 'prefixed' and raise it again.
    'reason' completes a sentence that starts with the key path, such as 'is missing'.
    """

    def __init__(self, key_path: tuple[str, ...], reason: str) -> None:
        super().__init__(reason)
        self.key_path = key_path
        self.reason = reason

    def prefixed(self, *keys: str) -> InvalidValueError:
        return InvalidValueError((*keys, *self.key_path), self.reason)


class SettingConflictError(Error):
    """A setting has different values that cannot be appended to each other."""

    def __init__(self, key_path: tuple[str, ...]) -> None:
        super().__init__(".".join(key_path))
        self.key_path = key_path
