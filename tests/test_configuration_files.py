"""Configuration files suite: 'init' creates the files that 'check' requires."""

from __future__ import annotations

import importlib
import sys
import unittest

from tests.support import INSTALL_PREFIX, CliTestCase

# The installed package is not on the module search path, so it is imported from its
# installation directory.
sys.path.insert(0, str(INSTALL_PREFIX / "lib"))
constants = importlib.import_module("sfg_contribution_tooling.constants")
language_setups = importlib.import_module("sfg_contribution_tooling.language_setups")

# A file of each language.
FILENAMES = {
    "c-cpp": "main.cpp",
    "cmake": "CMakeLists.txt",
    "dockerfile": "Dockerfile",
    "github-actions": ".github/workflows/ci.yaml",
    "json": "data.json",
    "markdown": "README.md",
    "python": "main.py",
    "shell": "main.sh",
    "toml": "data.toml",
    "xml": "data.xml",
    "yaml": "data.yaml",
}


class ConfigurationFilesTest(CliTestCase):
    def test_check_requires_exactly_the_files_of_init(self) -> None:
        """For each language, the tools need the files in the language setups file."""
        setups = language_setups.LanguageSetups.read(constants.LANGUAGE_SETUPS_FILE)
        self.assertEqual(sorted(setups.get_selectable_keys()), sorted(FILENAMES))

        for setup in setups:
            if setup is setups.general:
                self.assertEqual(setup.configuration_files.names, [])
                continue

            with self.subTest(language=setup.key):
                path = f"{setup.key}/{FILENAMES[setup.key]}"
                self.write_file(path, "")
                # A workflow is also a YAML file, which is a language of its own.
                args = ["--skip", "dprint"] if setup.key == "github-actions" else []
                output = self.run_cli(
                    "check",
                    *args,
                    FILENAMES[setup.key],
                    directory=setup.key,
                    expected_status=2 if setup.configuration_files.names else None,
                ).stdout
                missing = {
                    name
                    for line in output.splitlines()
                    if ": missing, " in line
                    for name in line.removeprefix("Error: ")
                    .partition(": missing, ")[0]
                    .split(", ")
                }
                self.assertEqual(missing, set(setup.configuration_files.names))


if __name__ == "__main__":
    unittest.main()
