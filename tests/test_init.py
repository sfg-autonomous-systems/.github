"""Init suite: Creating configuration and VS Code files, keeping existing ones."""

from __future__ import annotations

import unittest
from typing import Any

from tests.support import CONFIG_DIRECTORY, CliTestCase, read_settings


class InitTest(CliTestCase):
    def test_init_is_idempotent(self) -> None:
        """A second init in a set-up directory prints nothing and changes no file."""
        self.run_cli("init")
        files = self.hash_files()
        result = self.run_cli("init")

        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.hash_files(), files)

    def test_init_keeps_differing_configuration_file_and_names_its_reference(
        self,
    ) -> None:
        """A differing configuration file is kept, and its reference is named."""
        self.run_cli("init", "--languages", "python")
        ruff_config = self.directory / "ruff.toml"

        with ruff_config.open("a") as file:
            file.write('target-version = "py310"\n')

        content = ruff_config.read_text()
        result = self.run_cli("init", "--languages", "python")

        self.assertIn(
            f"ruff.toml: differs from {CONFIG_DIRECTORY / 'ruff.toml'}", result.stderr
        )
        self.assertEqual(ruff_config.read_text(), content)

    def test_init_creates_agents_md_only_with_option(self) -> None:
        """AGENTS.md is created with --agents-md, and not by default."""
        self.run_cli("init")
        self.assertFalse((self.directory / "AGENTS.md").exists())

        self.run_cli("init", "--agents-md")
        self.assertEqual(
            (self.directory / "AGENTS.md").read_bytes(),
            (CONFIG_DIRECTORY / "AGENTS.md").read_bytes(),
        )

    def test_init_merges_excluded_files_of_several_languages_into_general_settings(
        self,
    ) -> None:
        """The files.exclude entries of Python and Markdown merge under General."""
        self.run_cli("init", "--languages", "python markdown")
        settings, sections = read_settings(self.directory / ".vscode" / "settings.json")

        self.assertEqual(sections["files.exclude"], "General")
        self.assertEqual(
            settings["files.exclude"],
            {"**/.ruff_cache": True, "**/.rumdl_cache": True},
        )

    def test_init_appends_formatters_of_several_languages_into_general_settings(
        self,
    ) -> None:
        """The formatter entries of JSON and XML append under General."""
        self.run_cli("init", "--languages", "json xml")
        settings, sections = read_settings(self.directory / ".vscode" / "settings.json")

        self.assertEqual(sections["customLocalFormatters.formatters"], "General")
        self.assertEqual(
            [
                entry["languages"]
                for entry in settings["customLocalFormatters.formatters"]
            ],
            [["json", "jsonc"], ["xml"]],
        )

    def test_init_writes_no_merge_markers(self) -> None:
        """No key of the created settings.json, nested ones included, has a marker."""
        self.run_cli("init")
        settings, _ = read_settings(self.directory / ".vscode" / "settings.json")

        self.assertEqual(
            [key for key in collect_keys(settings) if key.startswith(">>")], []
        )


def collect_keys(value: Any) -> list[str]:
    """Return the keys of an object and of the objects nested in it.

    Args:
        value: JSON value to collect the keys of.

    Returns:
        The keys, or none if the value is not an object.
    """
    if not isinstance(value, dict):
        return []

    return [
        collected
        for key, item in value.items()
        for collected in [key, *collect_keys(item)]
    ]


if __name__ == "__main__":
    unittest.main()
