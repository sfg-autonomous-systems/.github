"""Init suite: Creating configuration and VS Code files, keeping existing ones."""

from __future__ import annotations

import json
import subprocess
import unittest

from tests.support import CONFIG_DIRECTORY, CliTestCase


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
            f"Warning: 'ruff.toml' differs from '{CONFIG_DIRECTORY / 'ruff.toml'}'.",
            result.stderr,
        )
        self.assertEqual(ruff_config.read_text(), content)

    def test_init_creates_agents_md_only_with_option(self) -> None:
        """'AGENTS.md' is created with '--agents-md', and not by default."""
        self.run_cli("init")
        self.assertFalse((self.directory / "AGENTS.md").exists())

        self.run_cli("init", "--agents-md")
        self.assertEqual(
            (self.directory / "AGENTS.md").read_bytes(),
            (CONFIG_DIRECTORY / "AGENTS.md").read_bytes(),
        )

    def test_init_merges_excluded_files_of_several_languages(self) -> None:
        """The files.exclude entries of Python and Markdown are merged."""
        self.run_cli("init", "--languages", "python markdown")
        settings = json.loads(
            (self.directory / ".vscode" / "settings.json").read_text()
        )

        self.assertEqual(
            settings["files.exclude"],
            {"**/.ruff_cache": True, "**/.rumdl_cache": True},
        )

    def test_init_appends_formatters_of_several_languages(self) -> None:
        """The formatter entries of JSON and XML are combined."""
        self.run_cli("init", "--languages", "json xml")
        settings = json.loads(
            (self.directory / ".vscode" / "settings.json").read_text()
        )

        self.assertEqual(
            [
                entry["languages"]
                for entry in settings["customLocalFormatters.formatters"]
            ],
            [["json", "jsonc"], ["xml"]],
        )

    def test_cmake_formatter_command_formats_stdin(self) -> None:
        """The command of the CMake settings formats stdin, reading no file."""
        self.run_cli("init", "--languages", "cmake")
        settings = json.loads(
            (self.directory / ".vscode" / "settings.json").read_text()
        )
        (formatter,) = settings["customLocalFormatters.formatters"]
        filepath = self.directory / "with space" / "CMakeLists.txt"

        # Custom Local Formatters replaces '${file}' and runs the command in a shell.
        result = subprocess.run(
            formatter["command"].replace("${file}", str(filepath)),
            shell=True,
            input="PROJECT( example )\nament_package( )\n",
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "project(example)\nament_package()\n")


if __name__ == "__main__":
    unittest.main()
