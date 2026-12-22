from __future__ import annotations

import textwrap

from sfg_contribution_tooling.commands.tools_command import ToolsCommand


class FixCommand(ToolsCommand):
    """Applies the formatters and the safe fixes of the linters."""

    name = "fix"
    help = "apply the formatters and the safe fixes of the linters"
    description = textwrap.dedent("""\
        Formats files and applies the safe fixes of ruff and the fixes of rumdl. Changes
        files in place. Reports all other findings like the check command.

        Even safe fixes can change behavior in rare cases, such as removing an import
        that is needed for its side effects, so review the changes.

        Exits with status 0 if no findings are left, 1 if findings are left, and 2 if a
        tool failed or a configuration file is missing or invalid.
    """)

    _applies_fixes = True
