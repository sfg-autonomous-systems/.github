from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, Any

from sfg_contribution_tooling import constants, files, jsonc
from sfg_contribution_tooling.binary import Binary
from sfg_contribution_tooling.errors import Error, UnexpectedTypeError
from sfg_contribution_tooling.vscode.file_kind import FileKind
from sfg_contribution_tooling.vscode.merge_strategy import MergeStrategy

if TYPE_CHECKING:
    from pathlib import Path

    from sfg_contribution_tooling.vscode.vscode_setup import VsCodeSetup


class VsCodeFile:
    """A 'settings.json', 'extensions.json' or 'devcontainer.json' file.

    Keeps the whole document and only changes its settings and extensions sections, as a
    'devcontainer.json' or a 'settings.json' holds much more than those.
    """

    def __init__(
        self, filepath: Path, kind: FileKind, data: Any, has_comments: bool
    ) -> None:
        self.filepath = filepath
        self.kind = kind
        self.data = data
        self.has_comments = has_comments

        # The formatted text to write, set when the file is created or merged.
        self._text: str | None = None
        self._is_new = False

    @classmethod
    def load(cls, filepath: Path) -> VsCodeFile:
        kind = FileKind.from_path(filepath)

        text = files.read_text(filepath)

        # VS Code accepts an empty file as one without any settings or extensions.
        if not text.strip():
            text = "{}"

        try:
            data, has_comments = jsonc.parse(text)
        except Error as error:
            raise Error(
                f"'{os.path.relpath(filepath)}' cannot be parsed: {error}."
            ) from None

        return cls(filepath, kind, data, has_comments)

    @classmethod
    def create(cls, filepath: Path, vscode_setup: VsCodeSetup) -> VsCodeFile:
        """Build a new 'settings.json' or 'extensions.json' in memory from the setup.

        Args:
            filepath: Where the file is to be written. Its name sets the kind of file.
            vscode_setup: Setup providing the settings or extensions.

        Returns:
            The file, formatted and ready to write.

        Raises:
            Error: If the file is not named 'settings.json' or 'extensions.json', or
                dprint cannot be run or fails.
        """
        kind = FileKind.from_path(filepath)

        match kind:
            case FileKind.Settings:
                text = vscode_setup.settings_to_string()
            case FileKind.Extensions:
                text = vscode_setup.extensions_to_string()
            case FileKind.Devcontainer:
                raise Error(f"'{os.path.relpath(filepath)}' cannot be created.")

        data, _ = jsonc.parse(text)
        file = cls(filepath, kind, data, has_comments=False)
        file._text = file._format(text)
        file._is_new = True

        return file

    def find_differences(self, vscode_setup: VsCodeSetup) -> list[str]:
        """List the settings and extensions the file lacks or sets differently.

        Differences are full sentences that name the key and the file.

        Args:
            vscode_setup: Setup to compare the file with.

        Returns:
            The differences, or only the type error if the file or one of its sections
            or their parents has another type.
        """
        try:
            settings, extensions = self._get_sections(create=False)
        except UnexpectedTypeError as error:
            return [str(error)]

        differences = []

        if settings is not None and self.kind.settings_key_path is not None:
            differences.extend(
                self._find_setting_differences(
                    settings,
                    vscode_setup.settings,
                    (),
                    self.kind.settings_key_path,
                    vscode_setup,
                )
            )

        if extensions is not None and self.kind.extensions_key_path is not None:
            key_path = jsonc.format_key_path(self.kind.extensions_key_path)
            differences.extend(
                f"'{key_path}' in '{os.path.relpath(self.filepath)}' lacks '{extension}'."
                for extension in self._find_missing_extensions(extensions, vscode_setup)
            )

        return differences

    def merge_from(self, vscode_setup: VsCodeSetup) -> None:
        """Merge the setup into the sections, the setup winning every difference.

        Appended settings are added to the existing values. Replaced settings replace
        them.

        Args:
            vscode_setup: Setup to merge into the file.

        Raises:
            Error: If the file or one of its sections or their parents has another type,
                or dprint cannot be run or fails.
        """
        settings, extensions = self._get_sections(create=True)

        if settings is not None:
            vscode_setup.merge_into(settings)

        if extensions is not None:
            extensions.extend(self._find_missing_extensions(extensions, vscode_setup))

        self._text = self._format(jsonc.dump(self.data) + "\n")

    def report(self, differences: list[str]) -> None:
        for difference in differences:
            print(difference, file=sys.stderr)

    def write(self) -> None:
        """Write the file if it was created or merged, noting any comments it lost.

        Raises:
            Error: If the file cannot be written.
        """
        if self._text is None:
            return

        if self._is_new:
            files.write(self.filepath, self._text, "Created")
        else:
            note = " and removed its comments" if self.has_comments else ""
            files.write(self.filepath, self._text, "Updated", note)

    @staticmethod
    def _find_missing_extensions(
        extensions: list[Any], vscode_setup: VsCodeSetup
    ) -> list[str]:
        present = {
            extension.lower() for extension in extensions if isinstance(extension, str)
        }
        return [
            extension
            for extension in vscode_setup.extensions
            if extension.lower() not in present
        ]

    def _find_setting_differences(
        self,
        file_settings: dict[str, Any],
        reference_settings: dict[str, Any],
        setting_key_path: tuple[str, ...],
        file_key_path: tuple[str, ...],
        vscode_setup: VsCodeSetup,
    ) -> list[str]:
        """List the settings that are missing or differ in value.

        Appended settings are compared by what the file lacks. Objects are compared key
        by key, arrays item by item. Replaced settings are compared as a whole.

        Args:
            file_settings: Settings of the file.
            reference_settings: Settings to compare with.
            setting_key_path: Key path of the settings within all settings, which looks
                up their merge strategies.
            file_key_path: Key path of the settings in the file, which the keys in the
                differences start with.
            vscode_setup: Setup holding the merge strategies.

        Returns:
            The differences as full sentences.
        """
        differences = []

        for key, value in reference_settings.items():
            value_path = (*setting_key_path, key)
            subject = (
                f"'{jsonc.format_key_path((*file_key_path, key))}' in "
                f"'{os.path.relpath(self.filepath)}'"
            )
            strategy = vscode_setup.strategies.get(value_path, MergeStrategy.Replace)
            current = file_settings.get(key)

            if key not in file_settings:
                differences.append(f"{subject} is missing.")
            elif (
                strategy is MergeStrategy.Append
                and isinstance(current, dict)
                and isinstance(value, dict)
            ):
                differences.extend(
                    self._find_setting_differences(
                        current, value, value_path, (*file_key_path, key), vscode_setup
                    )
                )
            elif (
                strategy is MergeStrategy.Append
                and isinstance(current, list)
                and isinstance(value, list)
            ):
                differences.extend(
                    f"{subject} lacks '{jsonc.format_value(item)}'."
                    for item in jsonc.find_missing_items(current, value)
                )
            elif not jsonc.are_equal(current, value):
                differences.append(
                    f"{subject} is '{jsonc.format_value(current)}', "
                    f"but should be '{jsonc.format_value(value)}'."
                )

        return differences

    def _get_sections(
        self, create: bool
    ) -> tuple[dict[str, Any] | None, list[Any] | None]:
        """Return the settings object and the extensions array of the file.

        Args:
            create: Whether to add missing sections and their missing parents.

        Returns:
            The settings object and the extensions array, each None if the kind of file
            does not have it. A missing section that is not added is returned empty.

        Raises:
            UnexpectedTypeError: If the file is not an object, or a section or one of
                its parents has another type.
        """
        if not isinstance(self.data, dict):
            raise UnexpectedTypeError(
                f"'{os.path.relpath(self.filepath)}' must contain an object, "
                f"not {jsonc.describe_type(self.data)}."
            )

        settings = None
        extensions = None

        if self.kind.settings_key_path is not None:
            settings = self._get_section(self.kind.settings_key_path, dict, create)

        if self.kind.extensions_key_path is not None:
            extensions = self._get_section(self.kind.extensions_key_path, list, create)

        return settings, extensions

    def _get_section(
        self, key_path: tuple[str, ...], section_type: type, create: bool
    ) -> Any:
        """Return the section at the key path, checking its type and parent types.

        Args:
            key_path: Keys leading to the section.
            section_type: Expected type of the section. Its parents must be objects.
            create: Whether to add a missing section and its missing parents.

        Returns:
            The section. A missing section that is not added is returned empty.

        Raises:
            UnexpectedTypeError: If the section or one of its parents has another type.
        """
        section: Any = self.data

        for depth, key in enumerate(key_path):
            expected_type = section_type if depth == len(key_path) - 1 else dict

            if key not in section:
                value = expected_type()

                if create:
                    section[key] = value
            else:
                value = section[key]

                if not isinstance(value, expected_type):
                    raise UnexpectedTypeError(
                        f"'{jsonc.format_key_path(key_path[: depth + 1])}' in "
                        f"'{os.path.relpath(self.filepath)}' must be "
                        f"{jsonc.describe_type(expected_type())}, "
                        f"not {jsonc.describe_type(value)}."
                    )

            section = value

        return section

    def _format(self, text: str) -> str:
        """Format the text with the packaged dprint, so it matches format on save.

        Args:
            text: JSON text of the file.

        Returns:
            The formatted text.

        Raises:
            Error: If dprint cannot be run or fails.
        """
        try:
            process = Binary("dprint").run(
                [
                    "fmt",
                    "--stdin",
                    # Pass the filename to tell dprint which plugin to use. Not the
                    # whole path, as dprint would then apply the includes and excludes
                    # of the configuration file.
                    self.filepath.name,
                    "--config",
                    str(constants.CONFIG_DIRECTORY / "dprint.jsonc"),
                ],
                text=text,
                allowed_statuses=(0,),
            )
        except Error as error:
            raise Error(
                f"'{os.path.relpath(self.filepath)}' cannot be formatted: {error}"
            ) from None

        return process.stdout
