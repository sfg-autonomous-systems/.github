from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sfg_contribution_tooling.tools.status import Status

if TYPE_CHECKING:
    from collections.abc import Iterable


@dataclass
class Result:
    """The result of running a tool."""

    status: Status
    # Only the output worth showing, so it is empty if the tool has nothing to report.
    output: str = ""
    # Whether the output already names the files that 'fix' changed.
    names_changed_files: bool = False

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
            any(result.names_changed_files for result in results),
        )
