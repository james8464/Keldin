# Keep table fonts and answer rules consistent across ReportLab renderers.

from __future__ import annotations

import math
from typing import Any

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, TableStyle


# Return a Table subclass whose raw string cells use the controlled font.
#
# ReportLab otherwise silently draws raw table values in built-in Helvetica,
# even when every Paragraph and canvas operation uses the board font.
def themed_table_class[TableType](
    base: type[TableType], font_name: str
) -> type[TableType]:

    class ThemedTable(base):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), font_name)]))

    ThemedTable.__name__ = f"{base.__name__}_{font_name.replace('-', '_')}"
    return ThemedTable


# Shared, measured answer-line primitive used by every board renderer.
class AnswerLineFlowable(Flowable):
    def __init__(
        self,
        count: int,
        *,
        width_mm: float = 167,
        spacing_mm: float = 6,
        colour: str = "#777777",
        line_width: float = 0.5,
        dashed: bool = True,
    ) -> None:
        if type(count) is not int or count < 1:
            raise ValueError("answer lines require a positive count")
        if not all(
            math.isfinite(value) and value > 0
            for value in (spacing_mm, width_mm, line_width)
        ):
            raise ValueError("answer-line geometry must be positive")
        super().__init__()
        self.count = count
        self.line_count = count
        self.spacing = spacing_mm * mm
        self.width = width_mm * mm
        self.height = count * self.spacing
        self.colour = colors.HexColor(colour)
        self.rule_width = line_width
        self.dashed = dashed

    def draw(self) -> None:
        self.canv.setStrokeColor(self.colour)
        self.canv.setLineWidth(self.rule_width)
        if self.dashed:
            self.canv.setDash(1, 1.7)
        for index in range(self.count):
            y = self.height - (index + 1) * self.spacing
            self.canv.line(0, y, self.width, y)
        if self.dashed:
            self.canv.setDash()


class AQAAnswerLines(AnswerLineFlowable):
    """Use the printed pitch within a reserved working area or to the foot of the page."""

    def __init__(
        self,
        count: int | None = None,
        *,
        reserve: float = 0,
        pitch: float = 25.75,
        gutter: float = 46.9,
    ) -> None:
        if not math.isfinite(pitch) or pitch <= 0:
            raise ValueError("answer-line pitch must be finite and positive")
        if not all(math.isfinite(value) and value >= 0 for value in (reserve, gutter)):
            raise ValueError(
                "answer-line reserve and gutter must be finite and non-negative"
            )
        self.pitch = pitch
        self.gutter = gutter
        self.fill_remaining = count is None
        self.reserve = reserve
        super().__init__(
            1 if count is None else count,
            spacing_mm=6,
            colour="#424242",
            line_width=0.35,
            dashed=False,
        )

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        if self.fill_remaining:
            self.height = max(self.pitch, availHeight - self.reserve)
        self.width = availWidth
        return self.width, self.height

    def draw(self) -> None:
        # A filled rule retains the sub-point weight at low preview resolutions.
        # The pitch and left edge follow the paper's question number column.
        self.canv.setFillColor(self.colour)
        pitch = self.pitch
        count = max(1, int((self.height + 5) / pitch))
        if not self.fill_remaining and self.count <= 2:
            count = self.count
            pitch = self.spacing
        first = min(
            19.5 if self.fill_remaining else pitch, self.height - (count - 1) * pitch
        )
        for index in range(count):
            y = self.height - first - index * pitch
            self.canv.rect(
                self.gutter,
                y - self.rule_width / 2,
                self.width - self.gutter,
                self.rule_width,
                stroke=0,
                fill=1,
            )


class AQACompactAnswerLines(AnswerLineFlowable):
    def __init__(self, count: int) -> None:
        super().__init__(count, width_mm=165, spacing_mm=6.2, colour="#666666")


# OCR dotted writing rules inside the existing allocated answer area.
#
# Reviewed 2024 H446/02 p29 and H460/01 p17 use Arial 11 full stops,
# #231f20 ink and 26.004pt baseline pitch, not pale dashed vector strokes.
# Legacy count/spacing still determines the area, so matching the printed
# ruling pitch does not move questions or create extra pages.
class OCRAnswerLines(AnswerLineFlowable):
    def __init__(
        self, count: int, *, spacing_mm: float = 6.0, width_mm: float = 167
    ) -> None:
        super().__init__(
            count,
            width_mm=width_mm,
            spacing_mm=spacing_mm,
            colour="#231f20",
            dashed=False,
        )

    def draw(self) -> None:
        from reportlab.pdfbase.pdfmetrics import stringWidth

        from Backend.Core.fonts import register_fonts

        register_fonts("AQAArial", "AQAArial-Bold")
        self.canv.setFont("AQAArial", 11)
        self.canv.setFillColor(self.colour)
        dots = "." * int(self.width / stringWidth(".", "AQAArial", 11))
        pitch = 26.0
        rows = max(1, int(self.height / pitch))
        first_offset = min(self.height, pitch)
        for index in range(rows):
            self.canv.drawString(0, self.height - first_offset - index * pitch, dots)


class OCRComputerScienceAnswerLines(OCRAnswerLines):
    def __init__(self, count: int) -> None:
        super().__init__(count, width_mm=165, spacing_mm=4.7)
