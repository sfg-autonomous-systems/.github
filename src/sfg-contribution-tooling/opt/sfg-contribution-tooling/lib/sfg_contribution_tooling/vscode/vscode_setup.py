from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sfg_contribution_tooling import constants, jsonc
from sfg_contribution_tooling.errors import Error, SettingConflictError
from sfg_contribution_tooling.vscode.merge_strategy import MergeStrategy

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sfg_contribution_tooling.language_setup import LanguageSetup


@dataclass
class VsCodeSetup:
    """The settings and extensions that VS Code files get.

    'sections' holds the name and the settings of each language, for the
    '// <name> Settings' comments of a created settings.json. 'settings' holds the
    settings of all of them combined, without append markers. 'strategies' holds the
    merge strategy of each setting by its key path, nested settings included.
    """

    @dataclass
    class SettingOrigin:
        """The merge strategy of a setting and the first language that has it."""

        strategy: MergeStrategy
        language: str

    sections: list[tuple[str, dict[str, Any]]]
    extensions: list[str]
    settings: dict[str, Any]
    strategies: dict[tuple[str, ...], MergeStrategy]

    @classmethod
    def from_raw(
        cls,
        key: str,
        name: str,
        extensions: list[str],
        raw_settings: dict[str, Any],
        settings_key_path: tuple[str, ...],
    ) -> VsCodeSetup:
        """Create the setup of one language, taking the append markers off its keys.

        Args:
            key: Key of the language setup in the data file, used in error messages.
            name: Name of the language, for the comment above its settings.
            extensions: The VS Code extensions of the language.
            raw_settings: The settings as written in the data file.
            settings_key_path: Key path of the settings in the language setup, used in
                error messages.

        Returns:
            The setup of the language.

        Raises:
            Error: If a marker marks a value that is neither an object nor an array,
                or a key is given with and without a marker. The error names the key
                of the language setup but not the data file; the caller adds it.
        """
        strategies: dict[tuple[str, ...], MergeStrategy] = {}
        settings = cls._strip_markers(
            raw_settings, (), strategies, f"{key}: invalid setup", settings_key_path
        )

        return cls([(name, settings)], list(extensions), settings, strategies)

    @classmethod
    def combine(cls, language_setups: Iterable[LanguageSetup]) -> VsCodeSetup:
        """Combine the VS Code setups, failing on settings with conflicting values.

        Appended settings combine their values. Replaced settings must have the same
        value in every language. Extension IDs are case-insensitive, so an extension of
        several languages is added once.

        Args:
            language_setups: Setups whose VS Code setups to combine. Setups without one
                are skipped.

        Returns:
            The combined VS Code setup.

        Raises:
            Error: If two languages give a setting different values, or different
                merge strategies.
        """
        sections: list[tuple[str, dict[str, Any]]] = []
        extensions: dict[str, str] = {}
        settings: dict[str, Any] = {}
        origins: dict[tuple[str, ...], VsCodeSetup.SettingOrigin] = {}

        for language_setup in language_setups:
            if language_setup.vscode is None:
                continue

            sections.extend(language_setup.vscode.sections)

            for extension in language_setup.vscode.extensions:
                extensions.setdefault(extension.lower(), extension)

            for key_path, strategy in language_setup.vscode.strategies.items():
                origin = origins.setdefault(
                    key_path, cls.SettingOrigin(strategy, language_setup.key)
                )

                if origin.strategy != strategy:
                    raise Error(
                        f"{constants.LANGUAGE_SETUPS_FILE}: "
                        f"{jsonc.format_key_path(key_path)}: "
                        f"'{origin.language}' and '{language_setup.key}' "
                        f"differ in the '{constants.APPEND_MARKER}' marker"
                    )

            # The strategies of the language match those combined so far, as checked
            # above.
            try:
                cls._merge(
                    settings,
                    language_setup.vscode.settings,
                    language_setup.vscode.strategies,
                    (),
                    strict=True,
                )
            except SettingConflictError as error:
                raise Error(
                    f"{constants.LANGUAGE_SETUPS_FILE}: "
                    f"{jsonc.format_key_path(error.key_path)}: "
                    f"'{origins[error.key_path].language}' and "
                    f"'{language_setup.key}' have different values"
                ) from None

        strategies = {key_path: origin.strategy for key_path, origin in origins.items()}

        return cls(sections, list(extensions.values()), settings, strategies)

    def merge_into(self, file_settings: dict[str, Any]) -> None:
        """Merge the settings into those of a file, the setup winning every difference.

        Appended settings are added to the existing values. Replaced settings replace
        them.

        Args:
            file_settings: Settings of the file, changed in place.
        """
        self._merge(file_settings, self.settings, self.strategies, (), strict=False)

    def settings_to_string(self) -> str:
        """Serialize a new settings.json with a comment above each language's settings.

        Settings that languages give different values, which are appended settings
        such as 'files.exclude', go under the settings of the first language,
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
    def _strip_markers(
        raw_settings: dict[str, Any],
        key_path: tuple[str, ...],
        strategies: dict[tuple[str, ...], MergeStrategy],
        error_prefix: str,
        raw_key_path: tuple[str, ...],
    ) -> dict[str, Any]:
        """Return the settings without append markers, noting each merge strategy.

        Args:
            raw_settings: Settings as written in the data file, possibly nested.
            key_path: Key path of the settings within all settings.
            strategies: Merge strategy of each key path. Updated with the keys of the
                settings and of their nested objects.
            error_prefix: Start of error messages, naming the language setup.
            raw_key_path: Key path of the settings in the language setup as written,
                markers included, used in error messages.

        Returns:
            A copy of the settings with the markers taken off their keys.

        Raises:
            Error: If a marker marks a value that is neither an object nor an array,
                or a key is given with and without a marker.
        """
        settings: dict[str, Any] = {}

        for raw_key, value in raw_settings.items():
            strategy, key = MergeStrategy.from_key(raw_key)
            value_path = (*key_path, key)
            raw_value_path = (*raw_key_path, raw_key)
            error_start = f"{error_prefix}: {jsonc.format_key_path(raw_value_path)}"

            if key in settings:
                raise Error(
                    f"{error_start}: given with and without the "
                    f"'{constants.APPEND_MARKER}' marker"
                )

            if strategy is MergeStrategy.Append and not isinstance(value, (dict, list)):
                raise Error(
                    f"{error_start}: the '{constants.APPEND_MARKER}' marker needs an "
                    f"object or an array, found {jsonc.describe_type(value)}"
                )

            strategies[value_path] = strategy

            if isinstance(value, dict):
                settings[key] = VsCodeSetup._strip_markers(
                    value, value_path, strategies, error_prefix, raw_value_path
                )
            else:
                settings[key] = copy.deepcopy(value)

        return settings

    @staticmethod
    def _merge(
        target: dict[str, Any],
        source: dict[str, Any],
        strategies: dict[tuple[str, ...], MergeStrategy],
        key_path: tuple[str, ...],
        *,
        strict: bool,
    ) -> None:
        """Merge settings into others by their merge strategies.

        Appended settings are added to. Objects merge key by key. Arrays get the items
        they lack. Replaced settings are replaced.

        Args:
            target: Settings to merge into, changed in place.
            source: Settings to merge.
            strategies: Merge strategy of each key path.
            key_path: Key path of the settings within all settings.
            strict: Whether a different value that cannot be appended fails instead of
                replacing the existing one.

        Raises:
            SettingConflictError: If 'strict' is set and a setting has a different value
                that cannot be appended.
        """
        for key, value in source.items():
            value_path = (*key_path, key)
            strategy = strategies.get(value_path, MergeStrategy.Replace)
            current = target.get(key)

            if key not in target:
                target[key] = copy.deepcopy(value)
            elif (
                strategy is MergeStrategy.Append
                and isinstance(current, dict)
                and isinstance(value, dict)
            ):
                VsCodeSetup._merge(
                    current, value, strategies, value_path, strict=strict
                )
            elif (
                strategy is MergeStrategy.Append
                and isinstance(current, list)
                and isinstance(value, list)
            ):
                current.extend(copy.deepcopy(jsonc.find_missing_items(current, value)))
            elif strict and not jsonc.are_equal(current, value):
                raise SettingConflictError(value_path)
            else:
                target[key] = copy.deepcopy(value)
