"""Language setups suite: Reading the merge markers of the data file."""

from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests.support import INSTALL_PREFIX

# The installed package is not on the module search path, so it is imported from its
# installation directory.
sys.path.insert(0, str(INSTALL_PREFIX / "lib"))
errors = importlib.import_module("sfg_contribution_tooling.errors")
language_setups = importlib.import_module("sfg_contribution_tooling.language_setups")
vscode_setup = importlib.import_module("sfg_contribution_tooling.vscode.vscode_setup")


def make_setup(settings: dict[str, Any]) -> dict[str, Any]:
    """Return a language setup with the VS Code settings and nothing else.

    Args:
        settings: The VS Code settings of the setup.

    Returns:
        The raw language setup.
    """
    return {
        "name": "Example",
        "configurationFiles": [],
        "ides": {"vscode": {"extensions": [], "settings": settings}},
    }


class LanguageSetupsTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.data_file = Path(temporary_directory.name) / "language-setups.jsonc"

    def read(self, **settings_by_language: dict[str, Any]) -> Any:
        """Write a data file with a setup per language and read it.

        Args:
            **settings_by_language: The VS Code settings of each language.

        Returns:
            The language setups read from the file.
        """
        raw_setups = {"general": make_setup({})} | {
            language: make_setup(settings)
            for language, settings in settings_by_language.items()
        }
        self.data_file.write_text(json.dumps(raw_setups))
        return language_setups.LanguageSetups.read(self.data_file)

    def assert_read_fails(self, message: str, **settings: dict[str, Any]) -> None:
        with self.assertRaises(errors.Error) as context:
            self.read(**settings)

        self.assertIn(message, str(context.exception))

    def test_markers_are_taken_off_the_keys(self) -> None:
        """Marked keys, nested ones included, are read without their marker."""
        setups = self.read(
            first={">>[python]": {">>editor.codeActionsOnSave": {"a": "explicit"}}}
        )
        combined = vscode_setup.VsCodeSetup.combine(setups)

        self.assertEqual(
            combined.settings,
            {"[python]": {"editor.codeActionsOnSave": {"a": "explicit"}}},
        )
        self.assertTrue(combined.appends(("[python]", "editor.codeActionsOnSave")))

    def test_appended_arrays_combine_without_repeating_items(self) -> None:
        """Arrays marked to append combine, each item once."""
        setups = self.read(
            first={">>formatters": [{"languages": ["a"]}]},
            second={">>formatters": [{"languages": ["a"]}, {"languages": ["b"]}]},
        )
        combined = vscode_setup.VsCodeSetup.combine(setups)

        self.assertEqual(
            combined.settings["formatters"],
            [{"languages": ["a"]}, {"languages": ["b"]}],
        )

    def test_objects_without_marker_must_match(self) -> None:
        """Objects without a marker are not merged, so differing ones conflict."""
        self.assert_read_fails(
            "'first' and 'second' have different values",
            first={"files.exclude": {"a": True}},
            second={"files.exclude": {"b": True}},
        )

    def test_differing_markers_fail(self) -> None:
        """A key marked in one language and not in another fails."""
        self.assert_read_fails(
            "'first' and 'second' differ in the '>>' marker",
            first={">>files.exclude": {"a": True}},
            second={"files.exclude": {"a": True}},
        )

    def test_differing_nested_markers_fail(self) -> None:
        """Markers of nested keys must match too."""
        self.assert_read_fails(
            "[python].editor.codeActionsOnSave: 'first' and 'second' differ",
            first={">>[python]": {">>editor.codeActionsOnSave": {"a": "explicit"}}},
            second={">>[python]": {"editor.codeActionsOnSave": {"a": "explicit"}}},
        )

    def test_marker_on_scalar_fails(self) -> None:
        """Only objects and arrays can be appended to."""
        self.assert_read_fails(
            "ides.vscode.settings.>>editor.formatOnSave: the '>>' marker needs an "
            "object or an array, found a boolean",
            first={">>editor.formatOnSave": True},
        )

    def test_key_with_and_without_marker_fails(self) -> None:
        """A key given both with and without a marker fails."""
        self.assert_read_fails(
            "given with and without the '>>' marker",
            first={"files.exclude": {"a": True}, ">>files.exclude": {"b": True}},
        )

    def test_marker_without_key_fails(self) -> None:
        """A marker alone is not a key."""
        self.assert_read_fails(
            "missing the key after the marker", first={">>": {"a": True}}
        )


if __name__ == "__main__":
    unittest.main()
