from __future__ import annotations

import enum

from sfg_contribution_tooling import constants


class MergeStrategy(enum.Enum):
    """How a setting from the language setups file merges with an existing value."""

    # Replaces the existing value.
    Replace = "replace"
    # Appends to the existing value.
    Append = "append"

    @classmethod
    def split_key(cls, raw_key: str) -> tuple[MergeStrategy, str]:
        """Split a key of the language setups file into its merge strategy and setting.

        Args:
            raw_key: The key, possibly starting with the append marker.

        Returns:
            The merge strategy and the key without the marker.
        """
        if raw_key.startswith(constants.APPEND_MARKER):
            return cls.Append, raw_key.removeprefix(constants.APPEND_MARKER)

        return cls.Replace, raw_key
