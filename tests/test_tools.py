"""Tools suite: The packaged binaries and dprint plugins run on the installed system."""

from __future__ import annotations

import json
import subprocess
import unittest

from tests.support import CONFIG_DIRECTORY, INSTALL_PREFIX, CliTestCase


class ToolsTest(unittest.TestCase):
    def test_each_tool_reports_its_version(self) -> None:
        """Every binary in the package runs and prints its version."""
        tools = sorted((INSTALL_PREFIX / "bin").iterdir())

        self.assertTrue(tools, "The package should install binaries.")

        for tool in tools:
            with self.subTest(tool=tool.name):
                result = subprocess.run(
                    [tool, "--version"], capture_output=True, text=True, check=False
                )

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotEqual(result.stdout.strip(), "")

    def test_dprint_loads_every_plugin_of_the_reference_config(self) -> None:
        """The reference dprint config names only plugins that the package installs."""
        result = subprocess.run(
            [
                INSTALL_PREFIX / "bin" / "dprint",
                "output-resolved-config",
                "--config",
                CONFIG_DIRECTORY / "dprint.jsonc",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)


class FormatterCommandTest(CliTestCase):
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
