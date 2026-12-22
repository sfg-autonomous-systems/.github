from __future__ import annotations

import enum


class Scope(enum.Enum):
    """What a tool checks, as chosen by the '--scope' option."""

    Lint = "lint"
    Format = "format"
