from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sfg_contribution_tooling.tools.scope import Scope


@dataclass(frozen=True)
class Options:
    """The options of 'check' and 'fix' that change how the tools are called."""

    scopes: frozenset[Scope]
    # Whether 'check' shows the changes 'fix' would make.
    shows_diff: bool
    has_colors: bool
