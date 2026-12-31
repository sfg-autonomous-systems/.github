from __future__ import annotations

import enum


class Style(enum.Enum):
    """A style of text in a terminal, with the code of its escape sequence."""

    Bold = 1
    Dim = 2
    Red = 31
    Green = 32
    Yellow = 33

    def apply(self, text: str, *, has_colors: bool) -> str:
        """Style a text.

        Args:
            text: The text.
            has_colors: Whether the output is colored.

        Returns:
            The styled text, or the unchanged text if the output is not colored.
        """
        return f"\x1b[{self.value}m{text}\x1b[0m" if has_colors else text
