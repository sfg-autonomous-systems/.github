"""Update suite: merging settings into existing VS Code files, or only checking."""

from __future__ import annotations

import json
import textwrap
import unittest

from tests.support import CliTestCase

# Comment markers inside strings must not be mistaken for comments.
SETTINGS_WITH_COMMENTS = textwrap.dedent("""\
    {
        // Line comment with "quotes" and /* a block marker
        "editor.formatOnSave": true, /* Block comment
        over two lines */
        "[cmake]": {
            "editor.defaultFormatter": "josetr.cmake-language-support-vscode",
        },
        "example.url": "https://example.com/*not a comment*/", // Trailing comma follows.
    }
""")


class UpdateTest(CliTestCase):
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

    def test_update_rerun_changes_nothing(self) -> None:
        """A second update prints nothing and leaves the file unchanged."""
        self.settings_file.write_text('{"editor.formatOnSave": false}\n')
        self.run_cli("update", ".vscode/settings.json")
        content = self.settings_file.read_text()
        result = self.run_cli("update", ".vscode/settings.json")

        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.settings_file.read_text(), content)

    def test_update_check_reads_comments_and_trailing_commas(self) -> None:
        """Checking accepts line and block comments and trailing commas."""
        self.settings_file.write_text(SETTINGS_WITH_COMMENTS)
        self.run_cli(
            "update", ".vscode/settings.json", "--languages", "cmake", "--check"
        )

    def test_update_drops_comments_but_keeps_comment_markers_in_strings(self) -> None:
        """An updated file is plain JSON, with comment markers in strings kept."""
        self.settings_file.write_text(SETTINGS_WITH_COMMENTS)
        self.run_cli("update", ".vscode/settings.json", "--languages", "python")
        settings = json.loads(self.settings_file.read_text())

        self.assertEqual(
            settings["example.url"], "https://example.com/*not a comment*/"
        )


if __name__ == "__main__":
    unittest.main()
