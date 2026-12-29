"""Features of newer Python versions than the oldest supported one."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    # Type checkers include the types of this package, so it need not be installed.
    from typing_extensions import override  # pyright: ignore[reportMissingModuleSource]
else:
    _MethodType = TypeVar("_MethodType")

    def override(method: _MethodType) -> _MethodType:
        """Mark a method as an override, like 'typing.override' in Python 3.12."""
        return method


__all__ = ["override"]
