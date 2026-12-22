from __future__ import annotations

import enum


class Status(enum.Enum):
    """The status of a tool in the summary, from the least to the most important."""

    Skipped = "skipped"
    NoFiles = "no files"
    Passed = "passed"
    Fixed = "fixed"
    Findings = "findings"
    Failed = "failed"
