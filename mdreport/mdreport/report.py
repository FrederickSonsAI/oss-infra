"""The :class:`MdReport` facade.

A fluent builder that accumulates ordered blocks and renders them
deterministically. Each block-appending method is chainable (returns ``self``);
:meth:`MdReport.render` is the terminal operation that joins every block with
exactly one blank line and a single trailing newline.
"""

from __future__ import annotations

from mdreport import markdown
from mdreport.blocks import (
    Block,
    BulletList,
    CodeBlock,
    Heading,
    KeyValues,
    Paragraph,
    Table,
)

__all__ = ["MdReport"]


class MdReport:
    """Fluent Markdown report builder.

    Accumulates an ordered list of :class:`~mdreport.blocks.Block` instances via
    chainable methods, each returning ``self``. The terminal :meth:`render`
    joins them deterministically into a single Markdown string.
    """

    def __init__(self) -> None:
        """Initialize with an empty ordered list of blocks."""
        self._blocks: list[Block] = []

    def heading(self, text: str, level: int = 1) -> "MdReport":
        """Append a heading block.

        Args:
            text: The heading text.
            level: Heading level; must be in 1..6.

        Returns:
            ``self`` for fluent chaining.

        Raises:
            ValueError: If ``level`` is not in the range 1..6.
        """
        if level < 1 or level > 6:
            raise ValueError(f"heading level must be in 1..6, got {level}")
        self._blocks.append(Heading(text, level))
        return self

    def paragraph(self, text: str) -> "MdReport":
        """Append a paragraph block.

        Args:
            text: The paragraph text.

        Returns:
            ``self`` for fluent chaining.
        """
        self._blocks.append(Paragraph(text))
        return self

    def bullet_list(self, items: list[str]) -> "MdReport":
        """Append a bullet-list block.

        Args:
            items: The bullet items; must be non-empty.

        Returns:
            ``self`` for fluent chaining.

        Raises:
            ValueError: If ``items`` is empty.
        """
        if not items:
            raise ValueError("bullet_list items must be non-empty")
        self._blocks.append(BulletList(tuple(items)))
        return self

    def table(self, rows: list[list[str]], headers: list[str]) -> "MdReport":
        """Append a table block.

        Args:
            rows: Data rows; each row's length must equal ``len(headers)``.
            headers: Column headers; must be non-empty.

        Returns:
            ``self`` for fluent chaining.

        Raises:
            ValueError: If ``headers`` is empty or any row's length does not
                match ``len(headers)``.
        """
        if not headers:
            raise ValueError("table headers must be non-empty")
        width = len(headers)
        for index, row in enumerate(rows):
            if len(row) != width:
                raise ValueError(
                    f"row {index} has {len(row)} cells, expected {width}"
                )
        self._blocks.append(
            Table(tuple(headers), tuple(tuple(row) for row in rows))
        )
        return self

    def code_block(self, code: str, language: str = "") -> "MdReport":
        """Append a fenced code block.

        Args:
            code: The raw code body.
            language: Optional language identifier.

        Returns:
            ``self`` for fluent chaining.
        """
        self._blocks.append(CodeBlock(code, language))
        return self

    def key_values(self, pairs: dict[str, str]) -> "MdReport":
        """Append a key/value block, preserving dict insertion order.

        Args:
            pairs: Mapping of keys to values; insertion order is preserved.

        Returns:
            ``self`` for fluent chaining.
        """
        self._blocks.append(KeyValues(tuple(pairs.items())))
        return self

    def render(self) -> str:
        """Render all blocks in order.

        Blocks are joined by exactly one blank line (``\\n\\n``) with a single
        trailing newline. An empty report renders to the empty string.

        Returns:
            The full Markdown document.
        """
        if not self._blocks:
            return ""
        return "\n\n".join(block.render() for block in self._blocks) + "\n"
