"""Block model for Markdown reports.

Defines an abstract :class:`Block` base plus a set of frozen dataclass block
types. Each block renders itself to Markdown via the leaf primitives in
:mod:`mdreport.markdown`, without emitting any inter-block separator blank
lines (separation is the renderer's responsibility).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from mdreport import markdown

__all__ = [
    "Block",
    "Heading",
    "Paragraph",
    "BulletList",
    "Table",
    "CodeBlock",
    "KeyValues",
]


class Block(ABC):
    """Abstract base for a single Markdown report block.

    Subclasses render themselves to Markdown without trailing separator blank
    lines; joining blocks together is the renderer's job.
    """

    @abstractmethod
    def render(self) -> str:
        """Return this block's Markdown, with no trailing separator blank lines."""
        raise NotImplementedError


@dataclass(frozen=True)
class Heading(Block):
    """A Markdown heading at a given level (1..6)."""

    text: str
    level: int

    def render(self) -> str:
        """Render the escaped heading text at this block's level.

        Returns:
            The heading line.

        Raises:
            ValueError: If ``level`` is not in the range 1..6.
        """
        return markdown.heading_line(markdown.escape_text(self.text), self.level)


@dataclass(frozen=True)
class Paragraph(Block):
    """A single paragraph of escaped inline text."""

    text: str

    def render(self) -> str:
        """Render the escaped paragraph text, preserving internal newlines.

        Returns:
            The escaped text as a single block.
        """
        return markdown.escape_text(self.text)


@dataclass(frozen=True)
class BulletList(Block):
    """An unordered list rendered as one bullet per item."""

    items: tuple[str, ...]

    def render(self) -> str:
        """Render each escaped item as a bullet line, joined by newlines.

        Returns:
            The bulleted list as a single string.
        """
        return "\n".join(
            markdown.bullet_line(markdown.escape_text(item)) for item in self.items
        )


@dataclass(frozen=True)
class Table(Block):
    """A GFM table whose cells are escaped before rendering."""

    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    def render(self) -> str:
        """Escape every cell, then render the GFM table.

        Returns:
            The rendered GFM table.

        Raises:
            ValueError: If ``headers`` is empty or any row's length does not
                match ``len(headers)``.
        """
        headers = [markdown.escape_table_cell(cell) for cell in self.headers]
        rows = [
            [markdown.escape_table_cell(cell) for cell in row] for row in self.rows
        ]
        return markdown.table_block(headers, rows)


@dataclass(frozen=True)
class CodeBlock(Block):
    """A fenced code block with an optional language hint."""

    code: str
    language: str = ""

    def render(self) -> str:
        """Render the (unescaped) code body as a fenced block.

        Returns:
            The fenced code block.
        """
        return markdown.fence(self.code, self.language)


@dataclass(frozen=True)
class KeyValues(Block):
    """A bulleted key/value list with bold keys, in insertion order."""

    pairs: tuple[tuple[str, str], ...]

    def render(self) -> str:
        """Render one bullet per pair as ``- **{key}**: {value}``.

        Both key and value are escaped. Insertion order is preserved.

        Returns:
            The key/value bullets joined by newlines.
        """
        return "\n".join(
            markdown.bullet_line(
                f"**{markdown.escape_text(key)}**: {markdown.escape_text(value)}"
            )
            for key, value in self.pairs
        )
