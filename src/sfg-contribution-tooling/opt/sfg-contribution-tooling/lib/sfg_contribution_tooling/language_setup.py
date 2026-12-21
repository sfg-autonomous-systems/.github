from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sfg_contribution_tooling import jsonc
from sfg_contribution_tooling.configuration_files import ConfigurationFiles
from sfg_contribution_tooling.errors import Error, InvalidValueError
from sfg_contribution_tooling.vscode.vscode_setup import VsCodeSetup


@dataclass
class LanguageSetup:
    """The parsed language setup.

    The VS Code setup is only present if the raw language setup has an 'ides.vscode'
    entry.
    """

    key: str
    name: str
    configuration_files: ConfigurationFiles
    vscode: VsCodeSetup | None

    @classmethod
    def from_raw(cls, key: str, raw_setup: Any) -> LanguageSetup:
        """Create the parsed setup from the raw setup.

        Args:
            key: Key of the setup corresponding to the raw setup.
            raw_setup: The raw setup.

        Returns:
            The parsed setup.

        Raises:
            Error: If the setup is invalid.
        """
        # Keys leading to the object being read. This is used to augment
        # the key path of errors raised.
        key_path: tuple[str, ...] = ()

        try:
            name = cls._get_value(raw_setup, "name", str)
            configuration_files = ConfigurationFiles(
                cls._get_value(raw_setup, "configurationFiles", list)
            )
            raw_ides = cls._get_value(raw_setup, "ides", dict, required=False)

            if raw_ides is None:
                return cls(key, name, configuration_files, None)

            key_path = (*key_path, "ides")
            raw_vscode_setup = cls._get_value(raw_ides, "vscode", dict, required=False)

            if raw_vscode_setup is None:
                return cls(key, name, configuration_files, None)

            key_path = (*key_path, "vscode")
            extensions = cls._get_value(raw_vscode_setup, "extensions", list)
            raw_settings = cls._get_value(raw_vscode_setup, "settings", dict)

            key_path = (*key_path, "settings")
            vscode_setup = VsCodeSetup.from_raw(name, extensions, raw_settings)
        except InvalidValueError as error:
            error_key_path = jsonc.format_key_path((*key_path, *error.key_path))
            raise Error(
                f"{key}: invalid setup: {f'{error_key_path}: ' if error_key_path else ''}{error.reason}"
            ) from None

        return cls(key, name, configuration_files, vscode_setup)

    @staticmethod
    def _get_value(
        raw_value: Any,
        key: str,
        value_type: type,
        *,
        required: bool = True,
    ) -> Any:
        """Return the value at the key of a raw object.

        Args:
            raw_value: The object as read from the language setups file.
            key: Key leading to the value.
            value_type: Expected type of the value.
            required: Whether a missing value is an error.

        Returns:
            The read value, or None if it is missing and not required.

        Raises:
            InvalidValueError: If the raw value is invalid, or if the value is required
                but missing.
        """
        if not isinstance(raw_value, dict):
            raise InvalidValueError(
                (), f"expected an object, found {jsonc.describe_type(raw_value)}"
            )

        value: Any = raw_value

        if key not in value:
            if required:
                raise InvalidValueError((key,), "missing")

            return None

        value = value[key]

        if not isinstance(value, value_type):
            found = jsonc.describe_type(value)
        elif isinstance(value, list) and not all(
            isinstance(item, str) for item in value
        ):
            found = "an array with other items than strings"
        else:
            return value

        raise InvalidValueError(
            (key,), f"expected {jsonc.describe_type(value_type())}, found {found}"
        )
