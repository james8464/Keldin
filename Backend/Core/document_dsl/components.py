# Measure document components and delegate their drawing to a renderer.

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field, replace
from itertools import accumulate
from typing import Protocol

from reportlab.pdfbase import pdfmetrics

from Backend.Core.branding import PDF_WORDMARK
from Backend.Core.document_dsl.model import BoardProfile, Length, Size
from Backend.Core.document_dsl.text_layout import wrap_text


class Component(Protocol):
    keep_together: bool

    def measure(self, profile: BoardProfile, available: Size) -> Size: ...

    def split(
        self,
        profile: BoardProfile,
        available: Size,
    ) -> tuple[Component | None, Component | None]: ...


def _text_lines(text: str, profile: BoardProfile, width: float) -> int:
    font = profile.fonts.body
    return len(wrap_text(text, font=font.name, size=font.size.pt, width=width))


class BaseComponent:
    keep_together = True

    def split(self, profile: BoardProfile, available: Size):  # type: ignore[no-untyped-def]
        del profile, available
        return None, self


@dataclass(frozen=True)
class Cover(BaseComponent):
    title: str
    subtitle: str
    code: str
    board_label: str = PDF_WORDMARK
    keep_together: bool = True

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        del profile
        return Size(
            available.width, Length(min(available.height.pt, Length.mm(105).pt))
        )


@dataclass(frozen=True)
class InstructionBlock(BaseComponent):
    heading: str
    items: tuple[str, ...]
    minimum_lines_after_heading: int = 2
    keep_together: bool = True

    def __post_init__(self) -> None:
        if self.minimum_lines_after_heading < 1:
            raise ValueError("headings require at least one body line")

    @property
    def minimum_fragment_height(self) -> Length:
        return Length(12.4 * (1 + self.minimum_lines_after_heading) + 6)

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        bullet_width = pdfmetrics.stringWidth(
            "• ", profile.fonts.body.name, profile.fonts.body.size.pt
        )
        lines = 1 + sum(
            _text_lines(item, profile, available.width.pt - 12 - bullet_width)
            for item in self.items
        )
        return Size(available.width, Length(lines * profile.fonts.body.leading.pt + 8))

    def split(self, profile: BoardProfile, available: Size):  # type: ignore[no-untyped-def]
        capacity = int((available.height.pt - 8) // profile.fonts.body.leading.pt) - 1
        if capacity < self.minimum_lines_after_heading or len(self.items) < 2:
            return None, self
        bullet_width = pdfmetrics.stringWidth(
            "• ", profile.fonts.body.name, profile.fonts.body.size.pt
        )
        width = available.width.pt - 12 - bullet_width
        counts = [_text_lines(item, profile, width) for item in self.items]
        total = sum(counts)
        if total <= capacity:
            return None, self
        # Each fragment repeats the heading, so both sides need enough text.
        limit = min(capacity, total - self.minimum_lines_after_heading)
        cumulative = list(accumulate(counts))
        cut = bisect_right(cumulative, limit)
        if not cut or cumulative[cut - 1] < self.minimum_lines_after_heading:
            return None, self
        return replace(self, items=self.items[:cut]), replace(
            self, items=self.items[cut:]
        )


@dataclass(frozen=True)
class QuestionBlock(BaseComponent):
    number: str
    prompt: str
    marks: int
    allow_split: bool = True
    keep_together: bool = True
    continues: bool = False

    def __post_init__(self) -> None:
        if self.marks < 0:
            raise ValueError("marks cannot be negative")

    def prompt_inset(self, profile: BoardProfile) -> float:
        font = profile.fonts.bold
        return max(42, pdfmetrics.stringWidth(self.number, font.name, font.size.pt) + 8)

    def prompt_width(self, profile: BoardProfile, width: float) -> float:
        return width - self.prompt_inset(profile) - 73

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        lines = _text_lines(
            self.prompt, profile, self.prompt_width(profile, available.width.pt)
        )
        return Size(
            available.width, Length(max(28, lines * profile.fonts.body.leading.pt + 10))
        )

    def split(self, profile: BoardProfile, available: Size):  # type: ignore[no-untyped-def]
        if not self.allow_split:
            return None, self
        words = self.prompt.split()
        if len(words) < 8:
            return None, self
        target_lines = int((available.height.pt - 10) // profile.fonts.body.leading.pt)
        if target_lines < 2:
            return None, self
        width = self.prompt_width(profile, available.width.pt)
        used: list[str] = []
        for word in words:
            candidate = " ".join((*used, word))
            if _text_lines(candidate, profile, width) > target_lines:
                break
            used.append(word)
        if not used or len(used) == len(words):
            return None, self
        first = replace(self, prompt=" ".join(used), marks=0, continues=True)
        rest = replace(
            self,
            number=self.number.removesuffix(" continued") + " continued",
            prompt=" ".join(words[len(used) :]),
        )
        return first, rest


@dataclass(frozen=True)
class AnswerSpace(BaseComponent):
    lines: int
    line_height: Length | None = None
    minimum_fragment_lines: int = 3
    keep_together: bool = False

    def __post_init__(self) -> None:
        if self.lines < 1:
            raise ValueError("answer space must contain at least one line")
        if self.line_height is not None and self.line_height.pt <= 0:
            raise ValueError("answer line height must be positive")
        if self.minimum_fragment_lines < 1:
            raise ValueError("minimum fragment size must be positive")

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        height = self.line_height or profile.answer_line_height
        return Size(available.width, Length(self.lines * height.pt))

    def split(self, profile: BoardProfile, available: Size):  # type: ignore[no-untyped-def]
        height = self.line_height or profile.answer_line_height
        capacity = int(available.height.pt // height.pt)
        if capacity >= self.lines:
            return None, self
        first = min(capacity, self.lines - self.minimum_fragment_lines)
        if first < self.minimum_fragment_lines:
            return None, self
        return replace(self, lines=first), replace(self, lines=self.lines - first)


@dataclass(frozen=True)
class MarkBox(BaseComponent):
    marks: int
    width: Length = field(default_factory=lambda: Length.mm(13))
    height: Length = field(default_factory=lambda: Length.mm(8))
    keep_together: bool = True

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        del profile, available
        return Size(self.width, self.height)


@dataclass(frozen=True)
class RuleSet(AnswerSpace):
    pass


@dataclass(frozen=True)
class Table(BaseComponent):
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    row_height: Length = field(default_factory=lambda: Length.mm(8))
    keep_together: bool = True

    def __post_init__(self) -> None:
        if not self.headers or any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("table rows must match non-empty headers")

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        column_widths = tuple(
            available.width.pt * weight for weight in self.column_weights()
        )
        maximum_lines = max(
            len(
                wrap_text(
                    str(value),
                    font=profile.fonts.body.name,
                    size=8,
                    width=column_widths[column_index] - 8,
                )
            )
            for row in (self.headers, *self.rows)
            for column_index, value in enumerate(row)
        )
        effective_row_height = max(
            self.row_height.pt,
            maximum_lines * 9 + 6,
        )
        return Size(
            available.width,
            Length((1 + len(self.rows)) * effective_row_height),
        )

    def column_weights(self) -> tuple[float, ...]:
        weight = 1 / len(self.headers)
        return tuple(weight for _ in self.headers)


@dataclass(frozen=True)
class Graph(BaseComponent):
    x_label: str
    y_label: str
    series: tuple[tuple[float, float], ...]
    height: Length = field(default_factory=lambda: Length.mm(70))
    keep_together: bool = True

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        del profile
        return Size(available.width, self.height)


@dataclass(frozen=True)
class Diagram(BaseComponent):
    kind: str
    nodes: tuple[str, ...]
    edges: tuple[tuple[int, int], ...]
    height: Length = field(default_factory=lambda: Length.mm(55))
    keep_together: bool = True

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        del profile
        return Size(available.width, self.height)


@dataclass(frozen=True)
class SourcePanel(BaseComponent):
    title: str
    body: str
    keep_together: bool = True

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        lines = _text_lines(self.body, profile, available.width.pt - 16)
        return Size(
            available.width, Length((lines + 2) * profile.fonts.body.leading.pt + 12)
        )


@dataclass(frozen=True)
class ContinuationPage(BaseComponent):
    heading: str = "Extra space"
    lines: int = 24
    keep_together: bool = True

    def __post_init__(self) -> None:
        if self.lines < 1:
            raise ValueError("a continuation page requires at least one line")

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        del available
        frame = profile.content_frame
        # Keep the heading, rules and one line of space below the last rule.
        return Size(frame.width, max(frame.height, Length(36 + 12 * self.lines)))


@dataclass(frozen=True)
class BlankPage(BaseComponent):
    message: str = "BLANK PAGE"
    keep_together: bool = True

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        del available
        return profile.content_frame.size


@dataclass(frozen=True)
class SchemeGrid(Table):
    def column_weights(self) -> tuple[float, ...]:
        if len(self.headers) == 3:
            return (0.14, 0.74, 0.12)
        return super().column_weights()


@dataclass(frozen=True)
class LevelTable(BaseComponent):
    levels: tuple[tuple[str, str, str], ...]
    row_height: Length = field(default_factory=lambda: Length.mm(12))
    keep_together: bool = True

    def measure(self, profile: BoardProfile, available: Size) -> Size:
        column_widths = tuple(
            available.width.pt * weight for weight in self.column_weights()
        )
        maximum_lines = max(
            len(
                wrap_text(
                    str(value),
                    font=profile.fonts.body.name,
                    size=8,
                    width=column_widths[index] - 8,
                )
            )
            for row in (("Level", "Descriptor", "Marks"), *self.levels)
            for index, value in enumerate(row)
        )
        effective_row_height = max(
            self.row_height.pt,
            maximum_lines * 9 + 6,
        )
        return Size(
            available.width, Length((1 + len(self.levels)) * effective_row_height)
        )

    def column_weights(self) -> tuple[float, float, float]:
        return (0.14, 0.72, 0.14)
