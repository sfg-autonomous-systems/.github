"""Check fix suite: Applying the fixes of the tools."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from tests.support import (
    GITHUB_OUTPUT_FORMAT,
    REPORTING_COMMANDS,
    SAMPLES,
    CheckTestCase,
)


class CheckFixTest(CheckTestCase):
    def test_fixes_are_applied_and_other_findings_reported(self) -> None:
        """Files with fixes match the clean samples, and the others are unchanged."""
        self.write_samples(has_findings=True)
        statuses, output = self.run_tools("check", "--fix", expected_status=1)

        for command, (path, content, clean_content) in SAMPLES.items():
            with self.subTest(command=command):
                is_reported = command in REPORTING_COMMANDS
                self.assertEqual(
                    statuses[command], "findings" if is_reported else "fixed"
                )
                self.assertEqual(
                    (self.directory / path).read_text(),
                    content if is_reported else clean_content,
                )

        # These tools do not name the files they change.
        for command in ("ruff format", "dprint", "gersemi", "clang-format"):
            self.assertIn(f"== {command} ==\n{SAMPLES[command][0]}\n", output)

    def test_only_changed_files_are_named(self) -> None:
        """Neither formatted files nor those with syntax errors are named."""
        config = self.directory / "ruff.toml"
        config.write_text('extend-include = ["script"]\n' + config.read_text())

        for path, content in (
            ("a/changed.py", SAMPLES["ruff format"][1]),
            ("formatted.py", SAMPLES["ruff format"][2]),
            ("script", SAMPLES["ruff format"][1]),
            ("syntax.py", "def f(:\n"),
            ("a/changed.json", SAMPLES["dprint"][1]),
            ("formatted.json", SAMPLES["dprint"][2]),
            ("syntax.json", "{\n"),
        ):
            self.write_file(path, content)

        statuses, output = self.run_tools(
            "check", "--fix", "--scope", "format", expected_status=1
        )
        self.assertEqual(statuses["ruff format"], "findings")
        self.assertEqual(statuses["dprint"], "findings")
        self.assertIn("== ruff format ==\na/changed.py\nscript\n2 files", output)
        self.assertIn("== dprint ==\na/changed.json\nError formatting", output)
        self.assertNotIn("\nformatted.", output)

    def test_output_format_does_not_change_the_result(self) -> None:
        """Changed files are noticed and named in a format that leaves them out."""
        for args, directory in (([], ""), (["directory"], "directory/")):
            for command in ("ruff check", "ruff format", "rumdl"):
                path, content, clean_content = SAMPLES[command]
                self.write_file(f"{directory}{path}", content)

                with (
                    self.subTest(command=command, args=args),
                    mock.patch.dict(os.environ, GITHUB_OUTPUT_FORMAT),
                ):
                    statuses, output = self.run_tools("check", "--fix", *args)
                    self.assertEqual(statuses[command], "fixed")
                    self.assertIn(f"== {command} ==\n{directory}{path}\n", output)
                    self.assertEqual(
                        (self.directory / directory / path).read_text(), clean_content
                    )

    def test_output_file_of_ruff_is_ignored(self) -> None:
        """Fixes are noticed, and no file is written to the repository."""
        path, content, clean_content = SAMPLES["ruff check"]
        self.write_file(path, content)

        with mock.patch.dict(os.environ, {"RUFF_OUTPUT_FILE": "output.txt"}):
            statuses, output = self.run_tools("check", "--fix")

        self.assertEqual(statuses["ruff check"], "fixed")
        self.assertIn(path, output)
        self.assertEqual((self.directory / path).read_text(), clean_content)
        self.assertFalse((self.directory / "output.txt").exists())

    def test_second_fix_changes_nothing(self) -> None:
        """After fixing everything, every tool passes, and no caches are left."""
        for command, (path, content, _) in SAMPLES.items():
            if command not in REPORTING_COMMANDS:
                self.write_file(path, content)

        self.run_cli("check", "--fix")
        statuses, output = self.run_tools("check", "--fix", "--skip", "actionlint")

        self.assertEqual(output, "")
        self.assertEqual(statuses.pop("actionlint"), "skipped")
        self.assertEqual(set(statuses.values()), {"passed"})
        # Outside of git, dprint would report the files in them.
        self.assertEqual(list(self.directory.glob(".*_cache")), [])

    def test_unsafe_fixes_are_only_reported(self) -> None:
        """Unsafe fixes of ruff are not applied, even if the configuration has them."""
        config = self.directory / "ruff.toml"
        config.write_text("unsafe-fixes = true\n" + config.read_text())
        content = (
            "from __future__ import annotations\n\n\ndef f() -> None:\n    x = 1\n"
        )
        self.write_file("a.py", content)
        self.run_cli("check", "--fix", "--scope", "lint", expected_status=1)
        self.assertEqual((self.directory / "a.py").read_text(), content)

    def test_scope_selects_the_fixes(self) -> None:
        """Only the fixes of the chosen scope are applied."""
        content = "from __future__ import annotations\n\nimport os\n\nx = [1,2]\n"
        self.write_file("a.py", content)
        self.run_cli("check", "--fix", "--scope", "format")
        self.assertEqual(
            (self.directory / "a.py").read_text(), content.replace("1,2", "1, 2")
        )
        self.run_cli("check", "--fix", "--scope", "lint")
        self.assertNotIn("import os", (self.directory / "a.py").read_text())

    def test_symlinks_are_kept(self) -> None:
        """A symlink is not replaced by a formatted copy of its target."""
        self.write_file("a.cpp", SAMPLES["clang-format"][1])
        link = self.directory / "link.cpp"
        link.symlink_to("a.cpp")
        self.run_cli("check", "--fix")
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.read_text(), SAMPLES["clang-format"][2])

    def test_symlinks_into_submodules_are_not_followed(self) -> None:
        """A linked file in a submodule is unchanged, as it belongs to the submodule."""
        self.write_file("source/a.py", SAMPLES["ruff format"][1])
        self.run_git("init", "--quiet", directory="source")
        # Without its configuration files, the tools would fail in the submodule.
        self.run_cli("init", directory="source")
        self.run_git("add", ".", directory="source")
        self.run_git("commit", "--quiet", "--message", "Test", directory="source")
        self.run_git("submodule", "add", "./source", "mod")
        self.write_file(".gitignore", "source\n")
        (self.directory / "a.py").symlink_to("mod/a.py")

        for args in ([], ["a.py"]):
            with self.subTest(args=args):
                self.run_cli("check", "--fix", *args)
                self.assertEqual(
                    (self.directory / "mod" / "a.py").read_text(),
                    SAMPLES["ruff format"][1],
                )

    def test_newline_in_name_is_supported(self) -> None:
        """Files with such names are fixed and named like any other."""
        for path in ("a\nb.json", "c.json", "d\n/e.json"):
            self.write_file(path, SAMPLES["dprint"][1])

        for path in ("a\nb.sh", "a\rb.sh", "a\fb.sh"):
            self.write_file(path, SAMPLES["shfmt"][1])

        statuses, output = self.run_tools("check", "--fix")
        self.assertEqual(statuses["dprint"], "fixed")
        self.assertEqual(statuses["shellcheck"], "passed")
        self.assertEqual(statuses["shfmt"], "fixed")
        self.assertIn("== dprint ==\na\nb.json\nc.json\nd\n/e.json\n", output)
        self.assertEqual(
            (self.directory / "a\nb.json").read_text(), SAMPLES["dprint"][2]
        )


if __name__ == "__main__":
    unittest.main()
