from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sfg_contribution_tooling import constants, jsonc
from sfg_contribution_tooling.errors import (
    Error,
    InvalidValueError,
    SettingConflictError,
)
from sfg_contribution_tooling.vscode.merge_strategy import MergeStrategy

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sfg_contribution_tooling.language_setup import LanguageSetup


@dataclass
class VsCodeSetup:
    """The settings and extensions that VS Code files get."""

    # The VS Code extensions of all languages.
    extensions: list[str]
    # The settings of all languages merged by their strategies, without append markers.
    settings: dict[str, Any]
    # The merge strategy of each setting by its key path, nested settings included.
    strategies: dict[tuple[str, ...], MergeStrategy]

    @classmethod
    def from_raw(
        cls, extensions: list[str], raw_settings: dict[str, Any]
    ) -> VsCodeSetup:
        """Create the setup of one language, taking the append markers off its keys.

        Args:
            extensions: The VS Code extensions of the language.
            raw_settings: The settings as written in the language setups file.

        Returns:
            The setup of the language.

        Raises:
            InvalidValueError: If a marker marks a value that is neither an object nor
                an array, or a key is given with and without a marker. Its key path
                starts within the settings.
        """
        # The merge strategy of each setting by its key path, nested settings included.
        strategies: dict[tuple[str, ...], MergeStrategy] = {}
        settings = cls._strip_markers(raw_settings, (), strategies)

        return cls(list(extensions), settings, strategies)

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

        @dataclass
        class SettingOrigin:
            strategy: MergeStrategy
            language: str

        extensions: dict[str, str] = {}
        settings: dict[str, Any] = {}
        # The merge strategy and first language of each setting by its key path,
        # nested settings included.
        origins: dict[tuple[str, ...], SettingOrigin] = {}

        for language_setup in language_setups:
            if language_setup.vscode is None:
                continue

            for extension in language_setup.vscode.extensions:
                extensions.setdefault(extension.lower(), extension)

            for key_path, strategy in language_setup.vscode.strategies.items():
                origin = origins.setdefault(
                    key_path, SettingOrigin(strategy, language_setup.key)
                )

                if origin.strategy != strategy:
                    raise Error(
                        f"'{origin.language}' and '{language_setup.key}' "
                        f"differ in the '{constants.APPEND_MARKER}' marker of "
                        f"'{jsonc.format_key_path(key_path)}' in "
                        f"'{constants.LANGUAGE_SETUPS_FILE}'."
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
                    f"'{origins[error.key_path].language}' and "
                    f"'{language_setup.key}' have different values for "
                    f"'{jsonc.format_key_path(error.key_path)}' in "
                    f"'{constants.LANGUAGE_SETUPS_FILE}'."
                ) from None

        strategies = {key_path: origin.strategy for key_path, origin in origins.items()}

        return cls(list(extensions.values()), settings, strategies)

    def merge_into(self, file_settings: dict[str, Any]) -> None:
        """Merge the settings into those of a file, the setup winning every difference.

        Appended settings are added to the existing values. Replaced settings replace
        them.

        Args:
            file_settings: Settings of the file, changed in place.
        """
        self._merge(file_settings, self.settings, self.strategies, (), strict=False)

    def settings_to_string(self) -> str:
        return jsonc.dump(self.settings) + "\n"

    def extensions_to_string(self) -> str:
        return jsonc.dump({"recommendations": self.extensions}) + "\n"

    @staticmethod
    def _strip_markers(
        raw_settings: dict[str, Any],
        key_path: tuple[str, ...],
        strategies: dict[tuple[str, ...], MergeStrategy],
    ) -> dict[str, Any]:
        """Return the settings without append markers, noting each merge strategy.

        Args:
            raw_settings: Settings as written in the language setups file, possibly
                nested.
            key_path: Key path of the settings within all settings.
            strategies: Merge strategy of each key path. Updated with the keys of the
                settings and of their nested objects.

        Returns:
            A copy of the settings with the markers taken off their keys.

        Raises:
            InvalidValueError: If a marker marks a value that is neither an object nor
                an array, or a key is given with and without a marker. Its key path
                starts within the raw settings and keeps the markers.
        """
        settings: dict[str, Any] = {}

        for raw_key, value in raw_settings.items():
            strategy, key = MergeStrategy.split_key(raw_key)

            if key in settings:
                raise InvalidValueError(
                    (raw_key,),
                    f"is given with and without the '{constants.APPEND_MARKER}' marker",
                )

            if strategy is MergeStrategy.Append and not isinstance(value, (dict, list)):
                raise InvalidValueError(
                    (raw_key,),
                    f"has the '{constants.APPEND_MARKER}' marker, so it must be an "
                    f"object or an array, not {jsonc.describe_type(value)}",
                )

            value_path = (*key_path, key)
            strategies[value_path] = strategy

            if not isinstance(value, dict):
                settings[key] = copy.deepcopy(value)
                continue

            try:
                settings[key] = VsCodeSetup._strip_markers(
                    value, value_path, strategies
                )
            except InvalidValueError as error:
                raise error.prefixed(raw_key) from None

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
