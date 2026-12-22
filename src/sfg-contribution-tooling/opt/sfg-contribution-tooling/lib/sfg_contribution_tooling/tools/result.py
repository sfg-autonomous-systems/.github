from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


class Status(enum.Enum):
    """The status of a tool in the summary, from the least to the most important."""

    Skipped = "skipped"
    NoFiles = "no files"
    Passed = "passed"
    Fixed = "fixed"
    Findings = "findings"
    Failed = "failed"


@dataclass
class Result:
    """The result of running a tool."""

    status: Status
    # Only the output worth showing, so it is empty if the tool has nothing to report.
    output: str = ""
    # Whether 'fix' would change files.
    has_fixes: bool = False

    @classmethod
    def combine(cls, results: Iterable[Result]) -> Result:
        """Combine the results of several runs of the same tool.

        Args:
            results: The results.

        Returns:
            The most important status with the output of all runs, or the status for no
            files if there are no results.
        """
        results = list(results)
        order = list(Status)

        return cls(
            max(
                (result.status for result in results),
                key=order.index,
                default=Status.NoFiles,
            ),
            "".join(result.output for result in results),
            any(result.has_fixes for result in results),
        )
