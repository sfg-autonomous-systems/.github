"""Update suite: Merging settings into existing VS Code files, or only checking."""

from __future__ import annotations

import json
import textwrap
import unittest

from tests.support import CliTestCase, override

# Comment markers inside strings must not be mistaken for comments.
SETTINGS_WITH_COMMENTS = textwrap.dedent("""\
    {
        // Line comment with "quotes" and /* a block marker.
        "editor.formatOnSave": true, /* Block comment
        over two lines. */
        "[cmake]": {
            "editor.defaultFormatter": "josetr.cmake-language-support-vscode",
        },
        "example.url": "https://example.com/*not a comment*/", // Trailing comma follows.
    }
""")


class UpdateTest(CliTestCase):
    @override
    def setUp(self) -> None:
        super().setUp()
        self.settings_file = self.directory / ".vscode" / "settings.json"
        self.settings_file.parent.mkdir()

    def test_update_check_reports_outdated_file_without_changing_it(self) -> None:
        """Checking an outdated file exits with status 1 and changes nothing."""
        self.settings_file.write_text('{"editor.formatOnSave": false}\n')
        self.run_cli("update", ".vscode/settings.json", "--check", expected_status=1)

        self.assertEqual(
            self.settings_file.read_text(), '{"editor.formatOnSave": false}\n'
        )

    def test_update_brings_outdated_file_up_to_date(self) -> None:
        """Updating an outdated file makes a following check pass."""
        self.settings_file.write_text('{"editor.formatOnSave": false}\n')
        self.run_cli("update", ".vscode/settings.json")

        self.assertNotEqual(
            self.settings_file.read_text(), '{"editor.formatOnSave": false}\n'
        )
        self.run_cli("update", ".vscode/settings.json", "--check")

    def test_update_is_idempotent(self) -> None:
        """A second update prints nothing and leaves the file unchanged."""
        self.settings_file.write_text('{"editor.formatOnSave": false}\n')
        self.run_cli("update", ".vscode/settings.json")
        content = self.settings_file.read_text()
        result = self.run_cli("update", ".vscode/settings.json")

        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.settings_file.read_text(), content)

    def test_update_drops_comments_but_keeps_every_value(self) -> None:
        """An updated file is plain JSON and keeps every value of the original."""
        self.settings_file.write_text(SETTINGS_WITH_COMMENTS)
        self.run_cli("update", ".vscode/settings.json", "--languages", "python")
        settings = json.loads(self.settings_file.read_text())

        self.assertIs(settings["editor.formatOnSave"], True)
        self.assertEqual(
            settings["[cmake]"],
            {"editor.defaultFormatter": "josetr.cmake-language-support-vscode"},
        )
        self.assertEqual(
            settings["example.url"], "https://example.com/*not a comment*/"
        )

    def test_update_appends_missing_formatter_and_keeps_existing_ones(self) -> None:
        """A formatter entry is appended once; the file's own entries are kept."""
        own_formatter = {"command": "gersemi -", "languages": ["cmake"]}
        self.settings_file.write_text(
            json.dumps({"customLocalFormatters.formatters": [own_formatter]})
        )
        self.run_cli("update", ".vscode/settings.json", "--languages", "xml yaml")
        self.run_cli("update", ".vscode/settings.json", "--languages", "xml")
        formatters = json.loads(self.settings_file.read_text())[
            "customLocalFormatters.formatters"
        ]

        self.assertEqual(formatters[0], own_formatter)
        self.assertEqual(
            [formatter["languages"] for formatter in formatters[1:]],
            [["xml"], ["yaml"]],
        )

    def test_update_check_reports_missing_formatter(self) -> None:
        """Checking names the formatter entry the file lacks, not its own entries."""
        self.settings_file.write_text(
            json.dumps(
                {
                    "customLocalFormatters.formatters": [
                        {"command": "gersemi -", "languages": ["cmake"]}
                    ]
                }
            )
        )
        result = self.run_cli(
            "update",
            ".vscode/settings.json",
            "--languages",
            "xml",
            "--check",
            expected_status=1,
        )

        self.assertIn(
            'customLocalFormatters.formatters: missing {"command"', result.stderr
        )
        self.assertNotIn("gersemi", result.stderr)

    def test_update_keeps_own_settings_in_appended_language_block(self) -> None:
        """A setting of the file's own in a '[python]' block survives an update."""
        self.settings_file.write_text(json.dumps({"[python]": {"editor.rulers": [88]}}))
        self.run_cli("update", ".vscode/settings.json", "--languages", "python")
        settings = json.loads(self.settings_file.read_text())

        self.assertEqual(settings["[python]"]["editor.rulers"], [88])
        self.assertEqual(
            settings["[python]"]["editor.defaultFormatter"], "charliermarsh.ruff"
        )

    def test_update_replaces_setting_without_marker(self) -> None:
        """An array without a merge marker is replaced, not appended to."""
        self.settings_file.write_text(json.dumps({"ruff.path": ["/usr/bin/ruff"]}))
        self.run_cli("update", ".vscode/settings.json", "--languages", "python")
        settings = json.loads(self.settings_file.read_text())

        self.assertEqual(
            settings["ruff.path"], ["/opt/sfg-contribution-tooling/bin/ruff"]
        )


if __name__ == "__main__":
    unittest.main()
