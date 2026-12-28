"""Check paths suite: Selecting the files that the tools check."""

from __future__ import annotations

import os
import re
import shutil
import unittest
from unittest import mock

from tests.tool_samples import SAMPLES, ToolsTestCase


class CheckPathsTest(ToolsTestCase):
    def assert_checked(self, *args: str, expected: list[str]) -> None:
        """Assert that every tool checks exactly the samples in some directories.

        Args:
            *args: Arguments of the check command.
            expected: The directories, relative to the temporary directory.
        """
        result = self.run_cli("check", *args, expected_status=1 if expected else 0)
        output = result.stdout.replace(f"{self.directory.resolve()}/", "")

        for command, (path, _, _) in SAMPLES.items():
            # Only checked in the repository root.
            if command == "actionlint":
                continue

            section = output.partition(f"== {command} ==\n")[2].partition("\n== ")[0]

            for directory in ("", "a/", "a/b/", "a/mod/", "mod/", "ignored/"):
                with self.subTest(args=args, command=command, directory=directory):
                    self.assertEqual(
                        any(
                            # The path follows a space or starts a line.
                            f"{start}{directory}{path}" in f"\n{section}"
                            for start in ("\n", " ")
                        ),
                        directory in expected,
                    )

    def write_samples_to(self, *directories: str) -> None:
        for command, (path, content, _) in SAMPLES.items():
            if command != "actionlint":
                for directory in directories:
                    self.write_file(f"{directory}{path}", content)

    def add_submodule(self) -> None:
        self.write_samples_to("source/")
        self.run_git("init", "--quiet", directory="source")
        self.run_git("add", ".", directory="source")
        self.run_git("commit", "--quiet", "--message", "Test", directory="source")
        self.run_git("submodule", "add", "./source", "mod")
        self.write_file(".gitignore", "source\nignored\n")

    def test_submodules_and_ignored_files_are_left_out(self) -> None:
        """Only the submodule is skipped, not a directory with the same name."""
        self.add_submodule()
        self.write_samples_to("", "a/mod/", "ignored/")
        self.assert_checked(expected=["", "a/mod/"])

    def test_configuration_of_gersemi_in_submodule_is_ignored(self) -> None:
        """An invalid one there does not affect the files of the repository."""
        self.add_submodule()
        path, content, clean_content = SAMPLES["gersemi"]

        for configuration in (
            "indent: invalid\n",
            "definitions: [missing.cmake]\n",
            "extensions: [missing]\n",
        ):
            self.write_file("mod/.gersemirc", configuration)

            for args in ([], [path]):
                with self.subTest(configuration=configuration, args=args):
                    self.write_file(path, content)
                    statuses, _ = self.run_tools(
                        "check", "--skip", "dprint", *args, expected_status=1
                    )
                    self.assertEqual(statuses["gersemi"], "findings")

                    statuses, _ = self.run_tools(
                        "check", "--fix", "--skip", "dprint", *args
                    )
                    self.assertEqual(statuses["gersemi"], "fixed")
                    self.assertEqual((self.directory / path).read_text(), clean_content)

    def test_path_in_submodule_uses_the_submodule(self) -> None:
        """A path in a submodule is checked with the configuration of the submodule."""
        self.add_submodule()
        self.run_cli("init", "mod")
        statuses, output = self.run_tools(
            "check", ".", "mod/format.py", expected_status=1
        )
        self.assertEqual(statuses["ruff format"], "findings")
        self.assertEqual(statuses["shfmt"], "no files")
        self.assertIn("== ruff format in mod ==", output)

    def test_symlinks_into_submodules_are_not_followed(self) -> None:
        """A link into a submodule is skipped, even if it is not checked out."""
        self.add_submodule()

        for path, _, _ in SAMPLES.values():
            (self.directory / f"link_{path.replace('/', '_')}").symlink_to(
                f"mod/{path}"
            )

        for is_checked_out in (True, False):
            with self.subTest(is_checked_out=is_checked_out):
                if not is_checked_out:
                    self.run_git("submodule", "deinit", "--force", "mod")
                    self.assertFalse((self.directory / "link_types.py").exists())

                self.assert_checked(expected=[])

    def test_passed_symlinks_are_skipped(self) -> None:
        """A passed link to a file is skipped, even a broken one, but not the others."""
        self.write_file("a.py", SAMPLES["ruff format"][1])
        self.write_file("b.py", SAMPLES["ruff format"][1])
        (self.directory / "link.py").symlink_to("b.py")
        (self.directory / "broken.py").symlink_to("missing.py")

        statuses, output = self.run_tools(
            "check", "link.py", "broken.py", "a.py", expected_status=1
        )
        self.assertEqual(statuses["ruff format"], "findings")
        self.assertIn("a.py", output)
        self.assertNotIn("b.py", output)

        statuses, _ = self.run_tools("check", "link.py", "broken.py")
        self.assertEqual(set(statuses.values()), {"no files"})

        # A link to a directory still stands for the directory.
        self.write_file("directory/a.py", SAMPLES["ruff format"][1])
        (self.directory / "link").symlink_to("directory")
        self.run_cli("check", "link", expected_status=1)

    def test_exclusions_of_rumdl_are_kept_with_submodules(self) -> None:
        """Excluding the submodule does not replace the configured exclusions."""
        self.add_submodule()
        self.write_samples_to("a/")
        config = self.directory / ".rumdl.toml"
        config.write_text(
            config.read_text().replace("[global]", '[global]\nexclude = ["{a,x}/**"]')
        )
        statuses, _ = self.run_tools("check", expected_status=1)
        self.assertEqual(statuses["rumdl"], "no files")

    def test_directories_are_searched_recursively(self) -> None:
        """The files in all subdirectories of a passed directory are checked."""
        self.write_samples_to("", "a/", "a/b/")
        self.assert_checked(expected=["", "a/", "a/b/"])
        self.assert_checked("a", expected=["a/", "a/b/"])

    def test_special_characters_in_paths(self) -> None:
        """Characters with a meaning in patterns can be in excluded and passed paths."""
        name = "!a [b]{c},d+e"
        self.write_samples_to(f"{name}/")

        statuses, _ = self.run_tools("check", name, expected_status=1)
        self.assertEqual(statuses.pop("actionlint"), "no files")
        self.assertEqual(set(statuses.values()), {"findings"})

        # Another repository is left out like a submodule. If ruff did not exclude it,
        # it would fail because of the invalid configuration file.
        self.write_file(f"{name}/ruff.toml", "invalid")
        self.run_git("init", "--quiet", directory=name)
        self.run_git("add", ".", directory=name)
        self.run_git("commit", "--quiet", "--message", "Test", directory=name)
        self.assert_checked(expected=[])

    def test_wildcards_in_passed_paths_match_only_themselves(self) -> None:
        """Passed paths are not patterns, which would match other files or none."""
        content = SAMPLES["dprint"][1]

        for path in ("a?/b/c.json", "ab/c.json", "c*.json", "cx.json"):
            self.write_file(path, content)

        for args, expected, other in (
            (["a?"], "a?/b/c.json", "ab/c.json"),
            (["a?/b/c.json"], "a?/b/c.json", "ab/c.json"),
            (["c*.json"], "c*.json", "cx.json"),
        ):
            with self.subTest(args=args):
                statuses, output = self.run_tools("check", *args, expected_status=1)
                self.assertEqual(statuses["dprint"], "findings")
                self.assertIn(expected, output)
                self.assertNotIn(other, output)

    def test_names_that_are_not_valid_unicode_are_not_skipped(self) -> None:
        """The tools that support such names check the files."""
        for command in ("gersemi", "clang-format", "shellcheck", "shfmt"):
            path, content, _ = SAMPLES[command]
            self.write_file(f"\udcff/\udcff_{path}", content)

        # Its sample is only recognized by its whole name.
        self.write_file("\udcff/a.cmake", SAMPLES["gersemi"][1])

        for args in ([], ["--diff"]):
            statuses, _ = self.run_tools(
                "check", *args, "--skip", "dprint", expected_status=1
            )

            for command in ("gersemi", "clang-format", "shellcheck", "shfmt"):
                with self.subTest(command=command, args=args):
                    self.assertEqual(statuses[command], "findings")

    def test_exclusions_do_not_match_similar_paths(self) -> None:
        """Special characters in an excluded path only match themselves."""
        name = "!a [b]{c}*?^'\"#$~+d"
        similar_name = re.sub(r"\W", "_", name)
        self.write_samples_to(f"{name}/", f"{similar_name}/")
        # Another repository is left out like a submodule. If ruff did not exclude it,
        # it would fail because of the invalid configuration file.
        self.write_file(f"{name}/ruff.toml", "invalid")
        self.run_git("init", "--quiet", directory=name)
        self.run_git("add", ".", directory=name)
        self.run_git("commit", "--quiet", "--message", "Test", directory=name)

        statuses, output = self.run_tools("check", expected_status=1)
        self.assertEqual(statuses.pop("actionlint"), "no files")
        self.assertEqual(set(statuses.values()), {"findings"})
        self.assertIn(similar_name, output)
        self.assertNotIn(name, output)

    def test_passed_files_are_checked_only_by_the_tools_of_their_language(self) -> None:
        """Every sample can be passed at once, as by a pre-commit hook."""
        self.write_samples_to("", "a/")
        self.assert_checked(
            *(
                path
                for command, (path, _, _) in SAMPLES.items()
                if command != "actionlint"
            ),
            expected=[""],
        )

    def test_python_scripts_without_suffix_are_checked(self) -> None:
        """They are found by their shebang, in directories and if they are passed."""
        self.write_file(
            "bin/script", '#!/usr/bin/env python3\nx: int = "a"\ny = [1,2]\n'
        )
        self.write_file("bin/other", SAMPLES["shfmt"][2])

        for args in ([], ["bin"], ["bin/script", "bin/other"]):
            with self.subTest(args=args):
                statuses, output = self.run_tools("check", *args, expected_status=1)

                for command in ("ruff check", "ruff format", "ty"):
                    self.assertEqual(statuses[command], "findings")

                self.assertNotIn("bin/other", output)

    def test_code_blocks_in_markdown_are_checked(self) -> None:
        """Ruff formats Python in Markdown, whether or not the file is passed."""
        self.write_file("README.md", "# Title\n\n```python\nx = [1,2]\n```\n")

        for args in ([], ["README.md"]):
            statuses, _ = self.run_tools("check", *args, expected_status=1)
            self.assertEqual(statuses["ruff format"], "findings")
            self.assertEqual(statuses["ty"], "no files")

        config = self.directory / "ruff.toml"
        config.write_text(f'include = ["src"]\n{config.read_text()}')

        for args in ([], ["README.md"]):
            statuses, _ = self.run_tools("check", *args)
            self.assertEqual(statuses["ruff format"], "no files")

    def test_include_settings_apply_to_directories_and_passed_files(self) -> None:
        """They add files of other types and leave out those that do not match."""
        for name, section, commands, include, content in (
            (
                "ruff.toml",
                "[lint]",
                ("ruff check", "ruff format"),
                'include = ["a/*.py", "*.txt"]\n[lint]',
                "import os\nx = [1,2]\n",
            ),
            (
                ".rumdl.toml",
                "[global]",
                ("rumdl",),
                '[global]\ninclude = ["a/*.md", "*.txt"]',
                SAMPLES["rumdl"][1],
            ),
            (
                "ty.toml",
                "[rules]",
                ("ty",),
                '[src]\ninclude = ["a"]\n[rules]',
                SAMPLES["ty"][1],
            ),
        ):
            suffix = ".md" if name == ".rumdl.toml" else ".py"
            paths = [f"a/file{suffix}", f"b/file{suffix}", "b/file.txt"]
            included_paths = paths[:1] if name == "ty.toml" else paths[::2]
            config = self.directory / name
            original = config.read_text()
            config.write_text(original.replace(section, include, 1))

            for path in paths:
                self.write_file(path, content)

            for args in ([], ["a", "b"], paths):
                statuses, output = self.run_tools("check", *args, expected_status=1)

                for command in commands:
                    with self.subTest(command=command, args=args):
                        self.assertEqual(statuses[command], "findings")
                        section_output = output.partition(f"== {command} ==\n")[
                            2
                        ].partition("\n== ")[0]
                        self.assertEqual(
                            [path for path in paths if path in section_output],
                            included_paths,
                        )

            # Nothing is left if only files that do not match are passed.
            statuses, _ = self.run_tools(
                "check", "--skip", "dprint", paths[1], expected_status=0
            )

            for command in commands:
                self.assertEqual(statuses[command], "no files")

            config.write_text(original)

            for path in paths:
                (self.directory / path).unlink()

    def test_files_that_git_ignores_are_only_checked_if_passed(self) -> None:
        """All tools check them then, even if they are committed."""
        self.write_file(".gitignore", "ignored\n")
        self.write_samples_to("ignored/")
        paths = [
            f"ignored/{path}"
            for command, (path, _, _) in SAMPLES.items()
            if command != "actionlint"
        ]
        statuses, _ = self.run_tools("check", "ignored")
        self.assertEqual(set(statuses.values()), {"no files"})

        for is_committed in (False, True):
            with self.subTest(is_committed=is_committed):
                if is_committed:
                    self.run_git("add", "--force", "ignored")

                statuses, _ = self.run_tools("check", *paths, expected_status=1)
                self.assertEqual(statuses.pop("actionlint"), "no files")
                self.assertEqual(set(statuses.values()), {"findings"})

    def test_ignore_file_of_gersemi_applies_to_passed_directories(self) -> None:
        """The one in the root applies, even if only a directory below it is passed."""
        path, content, _ = SAMPLES["gersemi"]
        self.write_file(".ignore", "a/ignored\n")
        self.write_file(f"a/{path}", content)
        self.write_file(f"a/ignored/{path}", content)

        for args in ([], ["a"]):
            with self.subTest(args=args):
                statuses, output = self.run_tools("check", *args, expected_status=1)
                self.assertEqual(statuses["gersemi"], "findings")
                self.assertNotIn("ignored", output)

        statuses, _ = self.run_tools("check", "a/ignored")
        self.assertEqual(statuses["gersemi"], "no files")

    def test_gersemi_only_checks_hidden_directories_if_passed(self) -> None:
        """Its search leaves them out, unless it starts in one."""
        path, content, _ = SAMPLES["gersemi"]
        self.write_file(f".hidden/a/{path}", content)
        self.assertEqual(self.run_tools("check")[0]["gersemi"], "no files")

        for args in (
            [".hidden"],
            [".hidden/a"],
            [".", ".hidden"],
            [f".hidden/a/{path}"],
        ):
            with self.subTest(args=args):
                statuses, _ = self.run_tools("check", *args, expected_status=1)
                self.assertEqual(statuses["gersemi"], "findings")

    def test_exclusions_apply_to_passed_files(self) -> None:
        """The exclusions of each tool also apply to files passed by a hook."""
        self.write_samples_to("a/")

        for name, old, new in (
            ("ruff.toml", "[lint]", 'extend-exclude = ["a"]\n[lint]'),
            ("ty.toml", "[rules]", '[src]\nexclude = ["a"]\n[rules]'),
            (".rumdl.toml", "[global]", '[global]\nexclude = ["a"]'),
            ("dprint.jsonc", "{", '{ "excludes": ["a"],'),
        ):
            config = self.directory / name
            config.write_text(config.read_text().replace(old, new, 1))

        self.write_file(".clang-format-ignore", "a/*\n")
        self.write_file(".ignore", "a\n")

        with (self.directory / ".editorconfig").open("a") as file:
            file.write("\n[a/**]\nignore = true\n")

        paths = [
            f"a/{path}"
            for command, (path, _, _) in SAMPLES.items()
            if command != "actionlint"
        ]

        for args in ([], ["--diff"]):
            self.assert_checked("--skip", "dprint", *args, expected=[])
            self.assert_checked(*args, *paths, expected=[])

    def test_directory_without_git_is_checked(self) -> None:
        """Git is not required, and the current directory counts as the root."""
        shutil.rmtree(self.directory / ".git")
        self.write_samples_to("", "a/", "a/b/")
        self.assert_checked(expected=["", "a/", "a/b/"])
        self.assert_checked("a", expected=["a/", "a/b/"])

    def test_repositories_in_a_workspace_are_checked(self) -> None:
        """They need no configuration files, and their ignored files are left out."""
        shutil.rmtree(self.directory / ".git")
        self.write_samples_to("a/", "a/ignored/", "a/nested/")
        self.write_file("a/.gitignore", "ignored\n")
        # Ruff would fail if it searched the nested repository.
        self.write_file("a/nested/ruff.toml", "invalid")
        # GitHub only runs the workflows in the root of a repository.
        path, content, _ = SAMPLES["actionlint"]

        for directory in ("a/", "a/vendored/"):
            self.write_file(f"{directory}{path}", content)

        for directory in ("a", "a/nested"):
            self.run_git("init", "--quiet", directory=directory)

        self.assert_checked(expected=["a/"])
        output = self.run_cli("check", "--scope", "lint", expected_status=1).stdout
        self.assertIn(f"\na/{path}:", output)
        self.assertNotIn(f"a/vendored/{path}", output)

    def test_workflows_in_subdirectories_are_skipped(self) -> None:
        """GitHub does not run them, so they are not even checked if passed."""
        _, content, _ = SAMPLES["actionlint"]
        path = ".github/workflows/nested/ci.yaml"
        self.write_file(path, content)

        for paths in ([], [path]):
            with self.subTest(paths=paths):
                statuses, _ = self.run_tools("check", "--scope", "lint", *paths)
                self.assertEqual(statuses["actionlint"], "no files")

    def test_variables_of_a_git_hook_are_ignored(self) -> None:
        """The variables git sets for a hook do not redirect the search for files."""
        self.add_submodule()
        self.run_cli("init", "mod")

        with mock.patch.dict(
            os.environ,
            {"GIT_DIR": str(self.directory / ".git"), "GIT_INDEX_FILE": ".git/index"},
        ):
            statuses, _ = self.run_tools("check", "mod", expected_status=1)

        self.assertEqual(statuses["shfmt"], "findings")

    def test_broken_repository_is_a_failure(self) -> None:
        """A failure of git is not mistaken for a directory without git."""
        self.write_file("a/.git", "gitdir: missing\n")
        result = self.run_cli("check", "a", expected_status=2)
        self.assertIn("git failed", result.stderr)


if __name__ == "__main__":
    unittest.main()
