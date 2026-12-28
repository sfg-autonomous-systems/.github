"""Check suite: Reporting the findings of the tools and applying their fixes."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from unittest import mock

from tests.support import INSTALL_PREFIX, PROGRAM_NAME
from tests.tool_samples import (
    GITHUB_OUTPUT_FORMAT,
    REPORTING_COMMANDS,
    SAMPLES,
    ToolsTestCase,
)

FIX_HINT = f"Run '{PROGRAM_NAME} check --fix' to apply any available fixes."


class CheckTest(ToolsTestCase):
    def test_clean_repository_prints_only_the_summary(self) -> None:
        """Without findings, every command passes and only the summary is printed."""
        self.write_samples(has_findings=False)

        for args in ([], ["--diff"]):
            with self.subTest(args=args):
                result = self.run_cli("check", *args)
                self.assertEqual(
                    result.stdout,
                    "== Summary ==\n"
                    + "".join(f"{command:<16}passed\n" for command in SAMPLES),
                )
                self.assertEqual(result.stderr, "")

    def test_each_tool_reports_findings_without_changing_files(self) -> None:
        """Every command has findings, and no file is changed or created."""
        self.write_samples(has_findings=True)
        # Turns on fixes in the configuration file, which must not have an effect.
        ruff_config = self.directory / "ruff.toml"
        ruff_config.write_text(
            "fix = true\nfix-only = true\nunsafe-fixes = true\n"
            + ruff_config.read_text()
        )
        files = self.hash_files()

        for args in ([], ["--diff"], ["--scope", "lint"], ["--scope", "format"]):
            with self.subTest(args=args):
                self.run_cli("check", *args, expected_status=1)
                self.assertEqual(self.hash_files(), files)

        statuses, output = self.run_tools("check", expected_status=1)
        self.assertEqual(statuses, dict.fromkeys(SAMPLES, "findings"))

        for command, (path, _, _) in SAMPLES.items():
            self.assertIn(f"== {command} ==", output)
            self.assertIn(path, output)

    def test_syntax_errors_are_findings(self) -> None:
        """A file that cannot be parsed is a finding, not a failure of the tool."""
        for path, content, commands in (
            ("a.py", "def f(:\n", ["ruff check", "ruff format", "ty"]),
            ("a.json", '{"a":\n', ["dprint"]),
            ("a.cmake", "if(\n", ["gersemi"]),
            ("a.sh", "#!/bin/bash\nif true; then\n", ["shellcheck", "shfmt"]),
        ):
            with self.subTest(path=path):
                self.write_file(path, content)

                for args in ([], ["--diff"]):
                    statuses, _ = self.run_tools(
                        "check", *args, path, expected_status=1
                    )

                    for command in commands:
                        self.assertEqual(statuses[command], "findings")

    def test_invalid_configuration_file_fails_only_its_tool(self) -> None:
        """An invalid configuration file has status 2, and the other tools still run."""
        for name, content, commands in (
            ("ruff.toml", "invalid", ["ruff check", "ruff format"]),
            ("ty.toml", "invalid", ["ty"]),
            (".rumdl.toml", "invalid", ["rumdl"]),
            ("dprint.jsonc", '{ "json": { "invalid": 1 } }\n', ["dprint"]),
            (".gersemirc", "indent: invalid\n", ["gersemi"]),
            (".clang-format", "Invalid: 1\n", ["clang-format"]),
            (".shellcheckrc", "invalid\n", ["shellcheck"]),
        ):
            with self.subTest(name=name):
                self.write_samples(has_findings=False)
                filepath = self.directory / name
                original = filepath.read_text() if filepath.exists() else None

                if name == "dprint.jsonc" and original is not None:
                    content = original.replace('"indentWidth"', '"invalid"', 1)

                filepath.write_text(content)
                statuses, _ = self.run_tools(
                    "check",
                    # The configuration files are also checked by dprint.
                    *([] if commands == ["dprint"] else ["--skip", "dprint"]),
                    expected_status=2,
                )
                self.assertEqual(
                    [
                        command
                        for command, status in statuses.items()
                        if status == "failed"
                    ],
                    commands,
                )

                if original is None:
                    filepath.unlink()
                else:
                    filepath.write_text(original)

    def test_missing_extension_of_gersemi_fails_only_gersemi(self) -> None:
        """The error names the extension, and the other tools still run."""
        self.write_samples(has_findings=False)
        self.write_file(".gersemirc", "extensions: [missing]\n")

        for args in ([], ["--fix"]):
            with self.subTest(args=args):
                statuses, output = self.run_tools("check", *args, expected_status=2)
                self.assertEqual(statuses.pop("gersemi"), "failed")
                self.assertEqual(set(statuses.values()), {"passed"})
                self.assertIn("Missing extension missing", output)

    def test_configuration_files_are_optional(self) -> None:
        """The tools use their defaults. Dprint has none, so it only fails for JSON."""
        (self.directory / ".clang-format").unlink()
        (self.directory / "dprint.jsonc").unlink()
        self.write_file("main.cpp", SAMPLES["clang-format"][1])
        self.write_file("data.json", SAMPLES["dprint"][1])

        statuses, _ = self.run_tools("check", "main.cpp", expected_status=1)
        self.assertEqual(statuses["clang-format"], "findings")
        self.assertEqual(statuses["dprint"], "no files")

        statuses, _ = self.run_tools("check", "data.json", expected_status=2)
        self.assertEqual(statuses["dprint"], "failed")

    def test_scope_and_skip_select_the_tools(self) -> None:
        """The tools of the other scope and the skipped ones do not run."""
        statuses, _ = self.run_tools(
            "check", "--scope", "lint", "--skip", "ty actionlint"
        )
        self.assertEqual(
            [command for command, status in statuses.items() if status != "skipped"],
            ["ruff check", "rumdl", "shellcheck"],
        )
        self.assertIn(
            "unknown tool nope",
            self.run_cli("check", "--skip", "nope", expected_status=2).stderr,
        )

    def test_rumdl_findings_belong_to_scopes(self) -> None:
        """Only findings that can be fixed belong to the format scope."""
        self.write_file("README.md", "# Title\n\n<b>Text</b>\n")
        self.run_cli("check", expected_status=1)
        self.run_cli("check", "--scope", "lint", expected_status=1)
        self.run_cli("check", "--scope", "format")

        self.write_file("README.md", SAMPLES["rumdl"][1])
        result = self.run_cli("check", "--scope", "format", expected_status=1)
        self.assertIn(FIX_HINT, result.stdout)

    def test_hint_is_only_shown_for_tools_that_can_fix(self) -> None:
        """Findings of the tools that only report them do not lead to the hint."""
        for command, (path, content, clean_content) in SAMPLES.items():
            with self.subTest(command=command):
                self.write_file(path, content)
                result = self.run_cli("check", expected_status=1)
                self.assertEqual(
                    FIX_HINT in result.stdout, command not in REPORTING_COMMANDS
                )
                self.write_file(path, clean_content)

    def test_output_format_does_not_change_the_result(self) -> None:
        """The diff and the hint do not depend on the format of the findings."""
        for command, line in (("ruff check", "-import os"), ("rumdl", "+++ README.md")):
            path, content, clean_content = SAMPLES[command]
            self.write_file(path, content)

            with (
                self.subTest(command=command),
                mock.patch.dict(os.environ, GITHUB_OUTPUT_FORMAT),
            ):
                output = self.run_cli("check", expected_status=1).stdout
                self.assertIn("::", output)
                self.assertIn(FIX_HINT, output)
                output = self.run_cli("check", "--diff", expected_status=1).stdout
                self.assertIn(line, output)
                self.assertIn(FIX_HINT, output)

            self.write_file(path, clean_content)

    def test_output_file_of_ruff_is_ignored(self) -> None:
        """Findings are shown instead of written to a file in the repository."""
        self.write_file(*SAMPLES["ruff check"][:2])
        files = self.hash_files()

        with mock.patch.dict(os.environ, {"RUFF_OUTPUT_FILE": "output.txt"}):
            statuses, output = self.run_tools("check", expected_status=1)

        self.assertEqual(statuses["ruff check"], "findings")
        self.assertIn("== ruff check ==\nF401", output)
        self.assertEqual(self.hash_files(), files)

    def test_diff_is_left_out_if_nothing_can_be_fixed(self) -> None:
        """Only the findings are shown, without a message about unsafe fixes."""
        self.write_file(
            "a.py",
            "from __future__ import annotations\n\n\ndef f() -> None:\n    x = 1\n",
        )
        args = ("check", "--scope", "lint")
        self.assertEqual(
            self.run_cli(*args, "--diff", expected_status=1).stdout,
            self.run_cli(*args, expected_status=1).stdout,
        )

    def test_zsh_scripts_are_only_formatted(self) -> None:
        """Shellcheck skips them, but not a bash script with their suffix."""
        (self.directory / ".shellcheckrc").unlink()
        self.write_file("a.zsh", "echo  ${1}\n")
        self.write_file("script", "#!/usr/bin/env zsh\necho  ${1}\n")
        statuses, output = self.run_tools("check", expected_status=1)
        self.assertEqual(statuses["shellcheck"], "no files")
        self.assertIn("== shfmt ==\na.zsh\nscript\n", output)

        self.run_cli("init")
        self.write_file("bash.zsh", SAMPLES["shellcheck"][1])
        statuses, output = self.run_tools("check", expected_status=1)
        self.assertEqual(statuses["shellcheck"], "findings")
        self.assertIn("In bash.zsh line 2", output)
        self.assertNotIn("SC1071", output)

    def test_diff_shows_changes_and_other_findings(self) -> None:
        """The diff contains every change, and other findings are still shown."""
        self.write_samples(has_findings=True)
        self.write_file("syntax.py", "def f(:\n")
        _, output = self.run_tools("check", "--diff", expected_status=1)

        for line in (
            "-import os",
            "+x = [1, 2]",
            "+project(x)",
            "+int x;",
            "+if true; then echo; fi",
            "invalid-syntax",
            "SC2086",
        ):
            self.assertIn(line, output)

    def test_diff_keeps_windows_line_endings(self) -> None:
        """Only the badly formatted line of a file with such line endings is shown."""
        (self.directory / "main.cpp").write_bytes(b"int a;\r\nint  b;\r\nint c;\r\n")
        result = subprocess.run(
            [PROGRAM_NAME, "check", "--diff", "--scope", "format", "main.cpp"],
            cwd=self.directory,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b" int a;\r\n-int  b;\r\n+int b;\r\n int c;\r\n", result.stdout)

    def test_warnings_are_shown_although_the_tool_passes(self) -> None:
        """The warning about an unknown option is printed under its heading."""
        self.write_file("README.md", "# Title\n")

        with (self.directory / ".rumdl.toml").open("a") as file:
            file.write("\n[MD013]\nunknown = 1\n")

        statuses, output = self.run_tools("check")

        self.assertEqual(statuses["rumdl"], "passed")
        self.assertRegex(output, r"(?s)== rumdl ==\n.*Unknown option for rule MD013")

    def test_warnings_of_ruff_are_shown_with_a_diff(self) -> None:
        """Only the summary of the formatter is left out, not a warning next to it."""
        self.write_file("a.py", SAMPLES["ruff format"][2])
        config = self.directory / "ruff.toml"
        config.write_text('ignore = ["E501"]\n' + config.read_text())
        statuses, output = self.run_tools("check", "--diff", "--scope", "format")

        self.assertEqual(statuses["ruff format"], "passed")
        self.assertIn("== ruff format ==\nwarning: ", output)
        self.assertNotIn("already formatted", output)

    def test_commands_of_packages_are_not_reported(self) -> None:
        """Gersemi does not warn about commands it does not know, such as of ament."""
        self.write_file("CMakeLists.txt", "ament_package( )\n")
        output = self.run_cli("check", expected_status=1).stdout
        self.assertNotIn("Warning", output)

        self.assertNotIn("Warning", self.run_cli("check", "--fix").stdout)
        self.assertEqual(self.run_tools("check")[1], "")

    def test_missing_path_is_a_failure(self) -> None:
        """A path that does not exist has status 2, as status 1 stands for findings."""
        result = self.run_cli("check", "missing", expected_status=2)
        self.assertIn("missing: no such file or directory", result.stderr)

    def test_pyflakes_of_the_machine_is_not_used(self) -> None:
        """The findings of actionlint do not depend on the programs in 'PATH'."""
        path, _, clean_content = SAMPLES["actionlint"]
        self.write_file(
            path,
            clean_content.replace("run: ls", "run: import os\n        shell: python"),
        )
        self.write_file(
            "bin/pyflakes", "#!/bin/sh\necho '<stdin>:1:1: Unused import'\nexit 1\n"
        )
        (self.directory / "bin" / "pyflakes").chmod(0o755)

        with mock.patch.dict(
            os.environ, {"PATH": f"{self.directory / 'bin'}:{os.environ['PATH']}"}
        ):
            statuses, _ = self.run_tools("check", path)

        self.assertEqual(statuses["actionlint"], "passed")

    def test_closed_pipe_ends_without_a_traceback(self) -> None:
        """A reader that stops early, such as 'head', causes no error message."""
        for closes_stderr in (False, True):
            with self.subTest(closes_stderr=closes_stderr):
                read_end, write_end = os.pipe()
                os.close(read_end)

                with open(write_end, "wb") as pipe:
                    result = subprocess.run(
                        [PROGRAM_NAME, "check"],
                        cwd=self.directory,
                        stdout=pipe,
                        stderr=pipe if closes_stderr else subprocess.PIPE,
                        check=False,
                    )

                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stderr)

    def test_unexpected_exception_is_a_failure(self) -> None:
        """A bug has a traceback and status 2, as status 1 stands for findings."""
        code = (
            "import sys\n"
            "from unittest import mock\n"
            f"sys.path.insert(0, {str(INSTALL_PREFIX / 'lib')!r})\n"
            "from sfg_contribution_tooling import __main__\n"
            "from sfg_contribution_tooling.commands import check_command\n"
            "sys.argv = ['', 'check']\n"
            "with mock.patch.object(\n"
            "    check_command.CheckCommand, 'run', side_effect=ValueError('Test')\n"
            "):\n"
            "    sys.exit(__main__.main())\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", code],
            cwd=self.directory,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("ValueError: Test", result.stderr)


class CheckFixTest(ToolsTestCase):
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
