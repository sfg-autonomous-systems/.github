from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sfg_contribution_tooling import jsonc
from sfg_contribution_tooling.configuration_files import ConfigurationFiles
from sfg_contribution_tooling.errors import Error, InvalidValueError
from sfg_contribution_tooling.vscode.vscode_setup import VsCodeSetup


@dataclass
class LanguageSetup:
    """The configuration files and IDE setups of one entry of the data file."""

    key: str
    name: str
    configuration_files: ConfigurationFiles
    vscode: VsCodeSetup | None

    @classmethod
    def from_raw(cls, key: str, raw_setup: Any) -> LanguageSetup:
        """Create the setup from raw data, raising an Error if it is invalid.

        Args:
            key: Key of the setup in the data file.
            raw_setup: The setup as parsed from the data file.

        Returns:
            The setup, with a VS Code setup only if the raw setup has 'ides.vscode'.

        Raises:
            Error: If the setup is invalid. The error names the key but not the data
                file; the caller adds it.
        """
        try:
            name = cls._get_value(raw_setup, ("name",), str)
            configuration_files = cls._get_value(
                raw_setup, ("configurationFiles",), list
            )
            raw_vscode_setup = None
            vscode_setup = None

            if cls._get_value(raw_setup, ("ides",), dict, required=False) is not None:
                raw_vscode_setup = cls._get_value(
                    raw_setup, ("ides", "vscode"), dict, required=False
                )

            if raw_vscode_setup is not None:
                try:
                    extensions = cls._get_value(raw_vscode_setup, ("extensions",), list)
                    raw_settings = cls._get_value(raw_vscode_setup, ("settings",), dict)
                except InvalidValueError as error:
                    raise error.prefixed("ides", "vscode") from None

                try:
                    vscode_setup = VsCodeSetup.from_raw(name, extensions, raw_settings)
                except InvalidValueError as error:
                    raise error.prefixed("ides", "vscode", "settings") from None
        except InvalidValueError as error:
            location = (
                f"{jsonc.format_key_path(error.key_path)}: " if error.key_path else ""
            )
            raise Error(f"{key}: invalid setup: {location}{error.reason}") from None

        return cls(key, name, ConfigurationFiles(configuration_files), vscode_setup)

    @staticmethod
    def _get_value(
        raw_value: Any,
        key_path: tuple[str, ...],
        value_type: type,
        *,
        required: bool = True,
    ) -> Any:
        """Return the value at the key path of a raw object.

        The parents of the value must have been checked before.

        Args:
            raw_value: The object as parsed from the data file.
            key_path: Keys leading to the value.
            value_type: Expected type of the value.
            required: Whether a missing value is an error.

        Returns:
            The value, or None if it is missing and not required.

        Raises:
            InvalidValueError: If the raw value is not an object, a required value is
                missing, or the value has another type or is an array with items other
                than strings. Its key path starts within the raw value.
        """
        if not isinstance(raw_value, dict):
            raise InvalidValueError(
                (), f"expected an object, found {jsonc.describe_type(raw_value)}"
            )

        value: Any = raw_value

        for path_key in key_path:
            if path_key not in value:
                if required:
                    raise InvalidValueError(key_path, "missing")

                return None

            value = value[path_key]

        if not isinstance(value, value_type):
            found = jsonc.describe_type(value)
        elif isinstance(value, list) and not all(
            isinstance(item, str) for item in value
        ):
            found = "an array with other items than strings"
        else:
            return value

        raise InvalidValueError(
            key_path, f"expected {jsonc.describe_type(value_type())}, found {found}"
        )
