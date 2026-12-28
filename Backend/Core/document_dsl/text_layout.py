"""Use the same font metrics and line breaks for measurement and drawing."""

import math

from reportlab.pdfbase import pdfmetrics


def wrap_text(text: str, *, font: str, size: float, width: float) -> tuple[str, ...]:
    if not math.isfinite(width) or width <= 0:
        raise ValueError("text width must be finite and positive")
    if not math.isfinite(size) or size <= 0:
        raise ValueError("text size must be finite and positive")

    lines: list[str] = []
    for paragraph in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        current = ""
        for word in paragraph.split():
            candidate = f"{current} {word}" if current else word
            if pdfmetrics.stringWidth(candidate, font, size) <= width:
                current = candidate
                continue
            if current:
                lines.append(current)
                if pdfmetrics.stringWidth(word, font, size) <= width:
                    current = word
                    continue
            start = 0
            while True:
                end = _line_end(word, start, font, size, width)
                if end == len(word):
                    current = word[start:]
                    break
                lines.append(word[start:end])
                start = end
        lines.append(current)
    return tuple(lines)


def _line_end(word: str, start: int, font: str, size: float, width: float) -> int:
    """Bracket the next break locally so narrow lines never rescan the whole tail."""
    lower, upper = start, start + 1
    while pdfmetrics.stringWidth(word[start:upper], font, size) <= width:
        if upper == len(word):
            return upper
        lower = upper
        upper = min(len(word), start + 2 * (upper - start))
    if lower == start:
        raise ValueError("a text glyph cannot fit the available width")
    while upper - lower > 1:
        midpoint = (lower + upper) // 2
        if pdfmetrics.stringWidth(word[start:midpoint], font, size) <= width:
            lower = midpoint
        else:
            upper = midpoint
    return lower
