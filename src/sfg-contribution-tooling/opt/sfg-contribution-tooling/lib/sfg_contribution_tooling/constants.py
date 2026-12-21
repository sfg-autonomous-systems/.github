from __future__ import annotations

from pathlib import Path

PROGRAM_NAME = "sfg-contribution-tooling"

# The build script replaces the placeholder with the version of the package.
VERSION = "0.0.0"

# The package is installed to <prefix>/lib/sfg_contribution_tooling.
INSTALL_PREFIX = Path(__file__).resolve().parents[2]
LANGUAGE_SETUPS_FILE = INSTALL_PREFIX / "share" / "language-setups.jsonc"
CONFIG_DIRECTORY = INSTALL_PREFIX / "share" / "config"
DOCS_DIRECTORY = INSTALL_PREFIX / "share" / "docs"
DPRINT_BINARY = INSTALL_PREFIX / "bin" / "dprint"
RUMDL_BINARY = INSTALL_PREFIX / "bin" / "rumdl"

# The key of the language setup in the language setups file that is always set up.
GENERAL_LANGUAGE_KEY = "general"
# Marks a setting in the language setups file whose value is appended to instead of
# replaced.
APPEND_MARKER = ">>"

# Links in the docs to repository files that are not installed point here.
REPOSITORY_URL = "https://github.com/sfg-autonomous-systems/.github/blob/main"
