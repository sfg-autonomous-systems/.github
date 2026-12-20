from __future__ import annotations

import enum

from sfg_contribution_tooling import constants


class MergeStrategy(enum.Enum):
    """How a setting from the data file merges with an existing value."""

    # Replaces the existing value.
    Replace = "replace"
    # Adds to the existing value, which is an object or an array. Objects merge key by
    # key. Arrays get the items they lack.
    Append = "append"

    @classmethod
    def from_key(cls, raw_key: str) -> tuple[MergeStrategy, str]:
        """Split a key of the data file into its merge strategy and the setting.

        Args:
            raw_key: The key, possibly starting with the append marker.

        Returns:
            The merge strategy and the key without the marker.
        """
        if raw_key.startswith(constants.APPEND_MARKER):
            return cls.Append, raw_key.removeprefix(constants.APPEND_MARKER)

        return cls.Replace, raw_key
