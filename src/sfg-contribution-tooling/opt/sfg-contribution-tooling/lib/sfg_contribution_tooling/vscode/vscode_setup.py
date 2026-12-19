from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sfg_contribution_tooling import constants, jsonc
from sfg_contribution_tooling.errors import Error

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sfg_contribution_tooling.language_setup import LanguageSetup

# Marks a setting in the data file whose value is appended to instead of replaced.
APPEND_MARKER = ">>"


@dataclass
class VsCodeSetup:
    """The settings and extensions that VS Code files get.

    'sections' holds the name and the settings of each language, for the
    '// <name> Settings' comments of a created settings.json. 'settings' holds the
    settings of all of them combined, without merge markers. 'markers' tells for the
    key path of each setting, nested ones included, whether it was marked to append.
    """

    sections: list[tuple[str, dict[str, Any]]]
    extensions: list[str]
    settings: dict[str, Any]
    markers: dict[tuple[str, ...], bool]

    @classmethod
    def from_raw(
        cls, name: str, extensions: list[str], raw_settings: dict[str, Any]
    ) -> VsCodeSetup:
        """Create the setup of one language, taking the merge markers off its settings.

        Args:
            name: Name of the language, for the comment above its settings.
            extensions: The VS Code extensions of the language.
            raw_settings: The settings as written in the data file.

        Returns:
            The setup of the language.

        Raises:
            Error: If a merge marker is invalid. The error starts with the key path of
                the setting within the settings; the caller adds what precedes it.
        """
        markers: dict[tuple[str, ...], bool] = {}
        settings = cls._take_markers(raw_settings, (), markers)

        return cls([(name, settings)], list(extensions), settings, markers)

    @classmethod
    def combine(cls, language_setups: Iterable[LanguageSetup]) -> VsCodeSetup:
        """Combine the VS Code setups, failing on settings with conflicting values.

        Settings marked to append combine their values: objects key by key, arrays by
        adding the items that are missing. Other settings must have the same value in
        every language. Extension IDs are case-insensitive, so an extension of several
        languages is added once.

        Args:
            language_setups: Setups whose VS Code setups to combine. Setups without one
                are skipped.

        Returns:
            The combined VS Code setup.

        Raises:
            Error: If two languages give a setting different values, or mark it
                differently.
        """
        sections: list[tuple[str, dict[str, Any]]] = []
        extensions: dict[str, str] = {}
        settings: dict[str, Any] = {}
        markers: dict[tuple[str, ...], bool] = {}
        # The first language that has each setting, nested ones included.
        origins: dict[tuple[str, ...], str] = {}

        for language_setup in language_setups:
            if language_setup.vscode is None:
                continue

            sections.extend(language_setup.vscode.sections)

            for extension in language_setup.vscode.extensions:
                extensions.setdefault(extension.lower(), extension)

            for key_path, appends in language_setup.vscode.markers.items():
                if key_path not in markers:
                    markers[key_path] = appends
                    origins[key_path] = language_setup.key
                elif markers[key_path] != appends:
                    raise Error(
                        f"{constants.LANGUAGE_SETUPS_FILE}: "
                        f"{jsonc.format_key_path(key_path)}: "
                        f"'{origins[key_path]}' and '{language_setup.key}' "
                        f"differ in the '{APPEND_MARKER}' marker"
                    )

            try:
                merge_settings(
                    settings, language_setup.vscode.settings, markers, strict=True
                )
            except SettingConflictError as error:
                raise Error(
                    f"{constants.LANGUAGE_SETUPS_FILE}: "
                    f"{jsonc.format_key_path(error.key_path)}: "
                    f"'{origins[error.key_path]}' and '{language_setup.key}' "
                    "have different values"
                ) from None

        return cls(sections, list(extensions.values()), settings, markers)

    def settings_to_string(self) -> str:
        """Serialize a new settings.json with a comment above each language's settings.

        Settings that languages give different values, which are settings marked to
        append such as 'files.exclude', go under the settings of the first language,
        which is the general one. A setting that several languages repeat with the same
        value goes under the first of them.

        Returns:
            The text of the file, ending with a line break.
        """
        values: dict[str, list[Any]] = {}

        for _, settings in self.sections:
            for key, value in settings.items():
                values.setdefault(key, []).append(value)

        first_settings = self.sections[0][1] if self.sections else {}
        first_keys = {
            key
            for key, key_values in values.items()
            if key in first_settings
            or any(not jsonc.are_equal(value, key_values[0]) for value in key_values)
        }
        written_keys = set(first_keys)
        ordered_settings: dict[str, Any] = {}
        comments: dict[str, str] = {}

        for index, (name, settings) in enumerate(self.sections):
            if index == 0:
                keys = [key for key in self.settings if key in first_keys]
            else:
                keys = [key for key in settings if key not in written_keys]
                written_keys.update(keys)

            if not keys:
                continue

            comments[keys[0]] = f"{name} Settings"
            ordered_settings.update((key, self.settings[key]) for key in keys)

        return jsonc.dump(ordered_settings, comments=comments) + "\n"

    def extensions_to_string(self) -> str:
        return jsonc.dump({"recommendations": self.extensions}) + "\n"

    @staticmethod
    def _take_markers(
        raw_settings: dict[str, Any],
        key_path: tuple[str, ...],
        markers: dict[tuple[str, ...], bool],
    ) -> dict[str, Any]:
        """Return the settings without merge markers, noting which keys had one.

        Args:
            raw_settings: Settings as written in the data file, possibly nested.
            key_path: Key path of the settings within all settings.
            markers: Whether each key path was marked to append. Updated with the keys
                of the settings and of their nested objects.

        Returns:
            A copy of the settings with the markers taken off their keys.

        Raises:
            Error: If a marker marks a value that is neither an object nor an array,
                or a key is given with and without a marker.
        """
        settings: dict[str, Any] = {}

        for raw_key, value in raw_settings.items():
            appends = raw_key.startswith(APPEND_MARKER)
            key = raw_key.removeprefix(APPEND_MARKER)
            value_path = (*key_path, key)
            formatted_path = jsonc.format_key_path((*key_path, raw_key))

            if key in settings:
                raise Error(
                    f"{formatted_path}: given with and without the "
                    f"'{APPEND_MARKER}' marker"
                )

            if appends and not isinstance(value, (dict, list)):
                raise Error(
                    f"{formatted_path}: the '{APPEND_MARKER}' marker needs an object "
                    f"or an array, found {jsonc.describe_type(value)}"
                )

            markers[value_path] = appends

            if isinstance(value, dict):
                settings[key] = VsCodeSetup._take_markers(value, value_path, markers)
            else:
                settings[key] = copy.deepcopy(value)

        return settings


class SettingConflictError(Exception):
    """A setting has different values that cannot be appended to each other."""

    def __init__(self, key_path: tuple[str, ...]) -> None:
        super().__init__(jsonc.format_key_path(key_path))
        self.key_path = key_path


def merge_settings(
    target: dict[str, Any],
    source: dict[str, Any],
    markers: dict[tuple[str, ...], bool],
    key_path: tuple[str, ...] = (),
    *,
    strict: bool = False,
) -> None:
    """Merge settings into others by their merge markers.

    Settings marked to append are added to: objects key by key, arrays by adding the
    items they lack. Other settings are replaced.

    Args:
        target: Settings to merge into, changed in place.
        source: Settings to merge.
        markers: Whether each key path is marked to append.
        key_path: Key path of the settings within all settings.
        strict: Whether a different value that cannot be appended fails instead of
            replacing the existing one.

    Raises:
        SettingConflictError: If 'strict' is set and a setting has a different value
            that cannot be appended.
    """
    for key, value in source.items():
        value_path = (*key_path, key)
        appends = markers.get(value_path, False)

        if key not in target:
            target[key] = copy.deepcopy(value)
        elif appends and isinstance(target[key], dict) and isinstance(value, dict):
            merge_settings(target[key], value, markers, value_path, strict=strict)
        elif appends and isinstance(target[key], list) and isinstance(value, list):
            target[key].extend(
                copy.deepcopy(jsonc.find_missing_items(target[key], value))
            )
        elif strict and not jsonc.are_equal(target[key], value):
            raise SettingConflictError(value_path)
        else:
            target[key] = copy.deepcopy(value)
