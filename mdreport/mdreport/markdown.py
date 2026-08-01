"""Pure stdlib string transforms for Markdown primitives.

Leaf module: escaping, headings, bullets, fenced code blocks, and GFM tables.
Imports nothing in-package and only the standard library.
"""

from __future__ import annotations

__all__ = [
    "escape_text",
    "escape_table_cell",
    "heading_line",
    "bullet_line",
    "fence",
    "table_block",
]

# Order matters: backslash MUST be escaped first so the escapes we add for the
# other characters are not themselves re-escaped.
_INLINE_SPECIALS: tuple[str, ...] = ("\\", "*", "_", "`", "[", "]", "#", "|")


def escape_text(text: str) -> str:
    """Escape Markdown-significant inline characters so text renders literally.

    Escapes (in order) backslash first, then ``* _ ` [ ] # |`` by prefixing each
    with a backslash. Idempotent on already-safe text in the sense that text
    containing none of these characters is returned unchanged.

    Args:
        text: The raw inline text to escape.

    Returns:
        The escaped text, safe for literal Markdown rendering.
    """
    for char in _INLINE_SPECIALS:
        text = text.replace(char, "\\" + char)
    return text


def escape_table_cell(text: str) -> str:
    """Escape a value for use inside a GFM table cell.

    Applies :func:`escape_text`, then replaces newlines with ``<br>`` and escapes
    pipe characters as ``\\|`` so the table grid stays intact.

    Args:
        text: The raw cell value.

    Returns:
        The escaped, single-line-safe cell value.
    """
    escaped = escape_text(text)
    escaped = escaped.replace("\r\n", "\n").replace("\r", "\n")
    escaped = escaped.replace("\n", "<br>")
    # Pipes were already escaped by escape_text (``|`` -> ``\|``); the contract
    # names pipe-escaping for cells explicitly, and escape_text fulfils it.
    return escaped


def heading_line(text: str, level: int) -> str:
    """Return a Markdown heading line at the given level.

    Args:
        text: The heading text (already escaped by the caller if desired).
        level: Heading level, must be in 1..6.

    Returns:
        The string ``'{"#" * level} {text}'``.

    Raises:
        ValueError: If ``level`` is not in the range 1..6.
    """
    if level < 1 or level > 6:
        raise ValueError(f"heading level must be in 1..6, got {level}")
    return f"{'#' * level} {text}"


def bullet_line(text: str, indent: int = 0) -> str:
    """Return a Markdown bullet line, optionally indented.

    Args:
        text: The bullet text (already escaped by the caller if desired).
        indent: Number of two-space indentation levels; must be >= 0.

    Returns:
        The string ``'  ' * indent + '- ' + text``.

    Raises:
        ValueError: If ``indent`` is negative.
    """
    if indent < 0:
        raise ValueError(f"bullet indent must be >= 0, got {indent}")
    return "  " * indent + "- " + text


def fence(code: str, language: str = "") -> str:
    """Return a fenced code block with an optional language hint.

    The code body is not escaped. Its trailing newline is normalized so the
    closing fence always sits on its own line.

    Args:
        code: The raw code body.
        language: Optional language identifier for syntax highlighting.

    Returns:
        A triple-backtick fenced code block.
    """
    body = code.rstrip("\n")
    return f"```{language}\n{body}\n```"


def table_block(headers: list[str], rows: list[list[str]]) -> str:
    """Render a GitHub-Flavored Markdown table.

    Produces a header row, a ``---`` separator row, and one row per entry in
    ``rows``. Cells are NOT escaped here; callers must escape beforehand.

    Args:
        headers: Column header values (must be non-empty).
        rows: Data rows; each row's length must equal ``len(headers)``.

    Returns:
        The rendered GFM table as a single string (no trailing newline).

    Raises:
        ValueError: If ``headers`` is empty or any row's length does not match
            ``len(headers)``.
    """
    if not headers:
        raise ValueError("table headers must be non-empty")
    width = len(headers)
    for index, row in enumerate(rows):
        if len(row) != width:
            raise ValueError(
                f"row {index} has {len(row)} cells, expected {width}"
            )

    lines: list[str] = []
    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join("---" for _ in headers) + " |")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)
