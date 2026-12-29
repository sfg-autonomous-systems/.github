"""Sample files for testing the commands that run the tools."""

from __future__ import annotations

from tests.support import CliTestCase, override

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


class ToolsTestCase(CliTestCase):
    """Runs the check command in a git repository with the shipped configuration."""

    @override
    def setUp(self) -> None:
        super().setUp()
        self.run_git("init", "--quiet")
        self.run_cli("init")

    def write_samples(self, *, has_findings: bool) -> None:
        for path, content, clean_content in SAMPLES.values():
            self.write_file(path, content if has_findings else clean_content)

    def run_tools(
        self, *args: str, expected_status: int = 0
    ) -> tuple[dict[str, str], str]:
        """Run the command line interface and read its summary.

        Args:
            *args: Arguments of the command line interface.
            expected_status: Exit status the run must have.

        Returns:
            The status of each command in the summary, and the output in front of it.
        """
        output, _, summary = self.run_cli(
            *args, expected_status=expected_status
        ).stdout.partition("== Summary ==\n")
        return (
            {
                line[:16].strip(): line[16:]
                for line in summary.partition("\n\n")[0].splitlines()
            },
            output,
        )
