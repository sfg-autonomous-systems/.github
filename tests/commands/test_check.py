"""Check suite: Reporting findings, applying fixes and selecting files."""

from __future__ import annotations

import os
import pty
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from tests.support import INSTALL_PREFIX, PROGRAM_NAME, CheckTestCase

# A file with findings for each command of the tools, and the same file without them.
SAMPLES = {
    "ruff check": (
        "lint.py",
        "from __future__ import annotations\n\nimport os\n",
        "from __future__ import annotations\n",
    ),
    "ruff format": (
        "format.py",
        "from __future__ import annotations\n\nx = [1,2]\n",
        "from __future__ import annotations\n\nx = [1, 2]\n",
    ),
    "ty": (
        "types.py",
        'from __future__ import annotations\n\nx: int = "a"\n',
        "from __future__ import annotations\n\nx: int = 1\n",
    ),
    "rumdl": ("README.md", "# Title\n\n\n\nText\n", "# Title\n\nText\n"),
    "dprint": ("data.json", '{"a":1}\n', '{ "a": 1 }\n'),
    "gersemi": ("CMakeLists.txt", "PROJECT( x )\n", "project(x)\n"),
    "clang-format": ("main.cpp", "int  x;\n", "int x;\n"),
    "shellcheck": (
        "lint.sh",
        "#!/usr/bin/env bash\necho ${1}\n",
        '#!/usr/bin/env bash\necho "${1}"\n',
    ),
    "shfmt": (
        "format",
        "#!/usr/bin/env bash\nif true;then echo; fi\n",
        "#!/usr/bin/env bash\nif true; then echo; fi\n",
    ),
    "actionlint": (
        ".github/workflows/ci.yaml",
        "on: push\njobs:\n  a:\n    steps: []\n",
        "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: ls\n",
    ),
}
# The tools whose findings are only reported.
REPORTING_COMMANDS = ("ty", "shellcheck", "actionlint")
# The variables that make the tools create annotations in a workflow.
GITHUB_OUTPUT_FORMAT = {
    "RUFF_OUTPUT_FORMAT": "github",
    "RUMDL_OUTPUT_FORMAT": "github",
}
FIX_HINT = f"Run '{PROGRAM_NAME} check --fix' to apply any available fixes."


class CheckTest(CheckTestCase):
    """Reporting the findings of the tools."""

    def test_clean_repository_prints_only_the_summary(self) -> None:
        """Without findings, every command passes and only the summary is printed."""
        self.write_samples(SAMPLES, has_findings=False)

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
        self.write_samples(SAMPLES, has_findings=True)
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
            self.assertIn(f"== {command} in '.' ==", output)
            self.assertIn(path, output)

    def test_output_is_only_colored_in_a_terminal(self) -> None:
        """The headings and statuses are styled, unless 'NO_COLOR' is set."""
        self.write_file("syntax.json", "{\n")

        for no_color in ("", "1"):
            self.write_file("format.py", SAMPLES["ruff format"][1])
            terminal, output_file = pty.openpty()

            with (
                self.subTest(no_color=no_color),
                open(terminal, "rb", buffering=0) as terminal_file,
                mock.patch.dict(os.environ, {"NO_COLOR": no_color}),
            ):
                # The output is small enough for the buffer of the terminal.
                subprocess.run(
                    [PROGRAM_NAME, "check", "--fix", "--scope", "format"],
                    cwd=self.directory,
                    stdout=output_file,
                    check=False,
                )
                output = terminal_file.read(65536).decode()
                os.close(output_file)

                if no_color:
                    self.assertNotIn("\x1b", output)
                    continue

                for text in (
                    "\x1b[1m== ruff format in '.' ==\x1b[0m",
                    "\x1b[1mChanged files:\x1b[0m",
                    "\x1b[1m== Summary ==\x1b[0m",
                    "ty              \x1b[2mskipped\x1b[0m",
                    "ruff format     \x1b[32mfixed\x1b[0m",
                    "dprint          \x1b[33mfindings\x1b[0m",
                ):
                    self.assertIn(text, output)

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
                self.write_samples(SAMPLES, has_findings=False)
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
        self.write_samples(SAMPLES, has_findings=False)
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
            "unknown tool 'nope'",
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
        self.assertIn("== ruff check in '.' ==\nF401", output)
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
        self.assertIn("== shfmt in '.' ==\na.zsh\nscript\n", output)

        self.run_cli("init")
        self.write_file("bash.zsh", SAMPLES["shellcheck"][1])
        statuses, output = self.run_tools("check", expected_status=1)
        self.assertEqual(statuses["shellcheck"], "findings")
        self.assertIn("In bash.zsh line 2", output)
        self.assertNotIn("SC1071", output)

    def test_diff_shows_changes_and_other_findings(self) -> None:
        """The diff contains every change, and other findings are still shown."""
        self.write_samples(SAMPLES, has_findings=True)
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
        self.assertRegex(
            output, r"(?s)== rumdl in '\.' ==\n.*Unknown option for rule MD013"
        )

    def test_warnings_of_ruff_are_shown_with_a_diff(self) -> None:
        """Only the summary of the formatter is left out, not a warning next to it."""
        self.write_file("a.py", SAMPLES["ruff format"][2])
        config = self.directory / "ruff.toml"
        config.write_text('ignore = ["E501"]\n' + config.read_text())
        statuses, output = self.run_tools("check", "--diff", "--scope", "format")

        self.assertEqual(statuses["ruff format"], "passed")
        self.assertIn("== ruff format in '.' ==\nwarning: ", output)
        self.assertNotIn("already formatted", output)

    def test_missing_path_is_a_failure(self) -> None:
        """A path that does not exist has status 2, as status 1 stands for findings."""
        result = self.run_cli("check", "missing", expected_status=2)
        self.assertIn("'missing' does not exist.", result.stderr)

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

    def test_conda_environment_is_not_a_virtual_environment(self) -> None:
        """Only a conda environment in 'VIRTUAL_ENV' is ignored, not a broken one."""
        self.write_file("a.py", SAMPLES["ty"][2])
        self.write_file("conda/conda-meta/history", "")
        (self.directory / "broken").mkdir()

        for name, status in (("conda", "passed"), ("broken", "failed")):
            with (
                self.subTest(name=name),
                mock.patch.dict(
                    os.environ, {"VIRTUAL_ENV": str(self.directory / name)}
                ),
            ):
                statuses, _ = self.run_tools(
                    "check", "a.py", expected_status=2 if status == "failed" else 0
                )
                self.assertEqual(statuses["ty"], status)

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


class CheckFixTest(CheckTestCase):
    """Applying the fixes of the tools."""

    def test_fixes_are_applied_and_other_findings_reported(self) -> None:
        """Files with fixes match the clean samples, and the others are unchanged."""
        self.write_samples(SAMPLES, has_findings=True)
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

                if not is_reported:
                    self.assertIn(
                        f"== {command} in '.' ==\nChanged files:\n- '{path}'\n", output
                    )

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
        self.assertIn(
            "== ruff format in '.' ==\nChanged files:\n- 'a/changed.py'\n- 'script'\n\n2 files",
            output,
        )
        self.assertIn(
            "== dprint in '.' ==\nChanged files:\n- 'a/changed.json'\n\nError formatting",
            output,
        )
        self.assertNotIn("- 'formatted.", output)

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
                    self.assertIn(
                        f"== {command} in '.' ==\nChanged files:\n- '{directory}{path}'\n",
                        output,
                    )
                    self.assertEqual(
                        (self.directory / directory / path).read_text(), clean_content
                    )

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
        self.write_file("target.cpp", SAMPLES["clang-format"][1])
        # Sorted before its target. Otherwise, the target would already be formatted, so
        # clang-format would not write the link.
        link = self.directory / "link.cpp"
        link.symlink_to("target.cpp")
        self.run_cli("check", "--fix")
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.read_text(), SAMPLES["clang-format"][2])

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
        self.assertIn(
            "== dprint in '.' ==\nChanged files:\n- 'a\nb.json'\n- 'c.json'\n- 'd\n/e.json'\n",
            output,
        )
        self.assertEqual(
            (self.directory / "a\nb.json").read_text(), SAMPLES["dprint"][2]
        )


class CheckPathsTest(CheckTestCase):
    """Selecting the files that the tools check."""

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

            section = output.partition(f"== {command} in '.' ==\n")[2].partition(
                "\n== "
            )[0]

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
        self.write_file("mod/.gersemirc", "indent: invalid\n")

        for args in ([], [path]):
            with self.subTest(args=args):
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
        self.assertIn("== ruff format in 'mod' ==", output)

    def test_headings_name_the_repository_relative_to_the_current_directory(
        self,
    ) -> None:
        """The heading and a path in the output lead to the file from anywhere."""
        self.write_file("a/format.py", SAMPLES["ruff format"][1])

        for directory, args, root in (
            (".", [], "."),
            ("a", [], ".."),
            ("..", [self.directory.name], self.directory.name),
        ):
            with self.subTest(directory=directory):
                result = subprocess.run(
                    [PROGRAM_NAME, "check", "--scope", "format", *args],
                    cwd=self.directory / directory,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                section = result.stdout.partition(f"== ruff format in '{root}' ==\n")[2]
                self.assertIn("a/format.py", section.partition("\n== ")[0])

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

    def test_directories_are_searched_recursively(self) -> None:
        """The files in all subdirectories of a passed directory are checked."""
        self.write_samples_to("", "a/", "a/b/")
        self.assert_checked(expected=["", "a/", "a/b/"])
        self.assert_checked("a", expected=["a/", "a/b/"])

    def test_special_characters_in_paths_are_supported(self) -> None:
        """Characters with a meaning in patterns can be in excluded and passed paths."""
        name = "!a [b]{c},d+e"
        self.write_samples_to(f"{name}/")

        statuses, _ = self.run_tools("check", name, expected_status=1)
        self.assertEqual(statuses.pop("actionlint"), "no files")
        self.assertEqual(set(statuses.values()), {"findings"})

        # Another repository is left out like a submodule.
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
                        section_output = output.partition(f"== {command} in '.' ==\n")[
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
        # GitHub only runs the workflows in the root of a repository.
        path, content, _ = SAMPLES["actionlint"]

        for directory in ("a/", "a/vendored/"):
            self.write_file(f"{directory}{path}", content)

        for directory in ("a", "a/nested"):
            self.run_git("init", "--quiet", directory=directory)

        # The paths in the output are relative to the repository.
        output = self.run_cli("check", expected_status=1).stdout
        self.assertNotIn("ignored/", output)
        self.assertNotIn("nested/", output)
        self.assertNotIn("vendored/", output)

        for command, (path, _, _) in SAMPLES.items():
            section = output.partition(f"== {command} in 'a' ==\n")[2]
            self.assertIn(path, section.partition("\n== ")[0])

    def test_repositories_in_a_workspace_use_their_configuration_files(self) -> None:
        """Files outside of the repositories use those of the workspace."""
        shutil.rmtree(self.directory / ".git")
        self.write_file("types.py", SAMPLES["ty"][1])

        for directory, level in (("a", "ignore"), ("b", "error")):
            self.write_file(
                f"{directory}/ty.toml", f'[rules]\ninvalid-assignment = "{level}"\n'
            )
            self.write_file(f"{directory}/types.py", SAMPLES["ty"][1])
            self.run_git("init", "--quiet", directory=directory)

        output = self.run_cli("check", expected_status=1).stdout
        self.assertIn("== ty in '.' ==", output)
        self.assertNotIn("== ty in 'a' ==", output)
        self.assertIn("== ty in 'b' ==", output)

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
