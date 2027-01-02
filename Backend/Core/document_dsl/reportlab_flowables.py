# Build reusable ReportLab page and question furniture.

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Ellipse, Line, Rect, String
from reportlab.lib.colors import Color
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Flowable, PageBreak, Paragraph, Spacer, Table, TableStyle


class QuestionHeaderData(Protocol):
    number: str
    prompt: str
    marks: int


class MultipleChoiceData(QuestionHeaderData, Protocol):
    choices: list[str]


class SectionHeaderData(Protocol):
    id: str
    instructions: str


# Flatten explicit pages while preserving the leading-break contract.
def page_sequence(pages: Iterable[Sequence[Flowable]]) -> list[Flowable]:

    result: list[Flowable] = []
    for page in pages:
        result.append(PageBreak())
        result.extend(page)
    return result


# Build the measured AQA section heading shared by AQA families.
def aqa_section_intro(
    section: SectionHeaderData,
    *,
    styles: Mapping[str, ParagraphStyle],
    ink: Color,
    table_class: type[Table] = Table,
) -> list[Flowable]:

    return [
        table_class(
            [
                [
                    Paragraph(
                        f"<b>Section {escape(section.id)}</b>", styles["centre_bold"]
                    )
                ],
                [Paragraph(escape(section.instructions), styles["instruction"])],
            ],
            colWidths=[167 * mm],
            style=TableStyle(
                [
                    ("LINEBELOW", (0, -1), (-1, -1), 0.65, ink),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            ),
        ),
        Spacer(1, 4 * mm),
    ]


# Return the neutral-branding page shared by AQA mark schemes.
def independent_practice_page(
    *,
    styles: Mapping[str, ParagraphStyle],
) -> list[Flowable]:

    return [
        Spacer(1, 205 * mm),
        Paragraph("Independent practice material", styles["heading"]),
        Spacer(1, 3 * mm),
        Paragraph(
            "Created by Keldin for private revision. This mark scheme is not "
            "produced, endorsed or approved by AQA or any examination board.",
            styles["small"],
        ),
    ]


# Return the measured AQA option-selection lozenge.
def aqa_lozenge(ink: Color) -> Drawing:

    drawing = Drawing(25, 15)
    drawing.add(Rect(1, 1, 22, 13, strokeColor=ink, fillColor=None, strokeWidth=0.7))
    drawing.add(
        Ellipse(12, 7.5, 4, 2.2, strokeColor=ink, fillColor=None, strokeWidth=0.6)
    )
    return drawing


def aqa_mcq_intro(
    section: SectionHeaderData, ink: Color, *, compact: bool = False
) -> list[Flowable]:
    """The first objective-test page includes a full-size, illustrated response key."""
    guide_height = 156.7 if compact else 161.5
    guide = Drawing(486, guide_height)
    guide.add(
        Rect(
            0,
            0,
            486,
            guide_height,
            rx=26.125,
            ry=26.125,
            strokeColor=ink,
            strokeWidth=0.35,
            fillColor=None,
        )
    )
    for x, y, size, instruction in (
        (10, 136, 11, "Choose one answer for each multiple-choice question."),
        (
            10,
            111,
            11,
            "Fill the oval beside your chosen answer completely in black ink.",
        ),
        (10, 86, 7, "CORRECT METHOD"),
        (155, 86, 7, "WRONG METHODS"),
        (
            10,
            60,
            11,
            "To change your answer, cross out the original box and fill a different oval.",
        ),
        (10, 34, 11, "To choose a crossed-out answer again, ring the whole box"),
        (10, 20, 11, "as shown."),
    ):
        guide.add(
            String(x, y, instruction, fontName="AQAArial", fontSize=size, fillColor=ink)
        )
    for state, x, y in (
        ("chosen", 92, 81),
        ("tick", 224, 81),
        ("cross", 246, 81),
        ("partial", 268, 81),
        ("outside", 290, 81),
        ("cancelled", 427, 55),
        ("restored", 66, 14),
    ):
        box = aqa_lozenge(ink)
        if state in {"chosen", "cancelled", "restored"}:
            box.add(Ellipse(12, 7.5, 4, 2.2, fillColor=ink, strokeColor=None))
        if state in {"cancelled", "restored"}:
            box.add(Line(0, 0, 24, 15, strokeColor=ink))
            box.add(Line(0, 15, 24, 0, strokeColor=ink))
        if state == "restored":
            box.add(Ellipse(12, 7.5, 15, 10.5, fillColor=None, strokeColor=ink))
        elif state == "tick":
            box.add(Line(8, 8, 11, 4, strokeColor=ink))
            box.add(Line(11, 4, 18, 12, strokeColor=ink))
        elif state == "cross":
            box.add(Line(8, 4, 16, 11, strokeColor=ink))
            box.add(Line(8, 11, 16, 4, strokeColor=ink))
        elif state in {"partial", "outside"}:
            box.add(
                Ellipse(
                    11 if state == "partial" else 19,
                    7.5,
                    1.8,
                    1.8,
                    fillColor=ink,
                    strokeColor=None,
                )
            )
        box.translate(x, y)
        guide.add(box)
    heading = Drawing(486, 49 if compact else 56)
    heading.add(
        String(
            243,
            heading.height - 15,
            f"Section {section.id}",
            fontName="AQAArial-Bold",
            fontSize=11,
            fillColor=ink,
            textAnchor="middle",
        )
    )
    heading.add(
        String(
            243,
            heading.height - (34 if compact else 41),
            section.instructions,
            fontName="AQAArial",
            fontSize=11,
            fillColor=ink,
            textAnchor="middle",
        )
    )
    heading.add(
        Line(-6, 0, 492, 0, strokeColor=Color(0.53, 0.53, 0.53), strokeWidth=0.45)
    )
    return [heading, Spacer(1, 14 if compact else 12), guide, Spacer(1, 20)]


def _choice_answer(text: str, style: ParagraphStyle, ink: Color) -> Paragraph | Drawing:
    """Set simple accounting ratios as fractions, preserving complex expressions verbatim."""
    numerator, division, lower = text.partition(" ÷ ")
    denominator, multiply, factor = lower.partition(" × ")
    if not (
        division
        and numerator
        and denominator
        and numerator.replace(" ", "").isalpha()
        and denominator.replace(" ", "").isalpha()
        and (not multiply or factor.isdecimal())
    ):
        return Paragraph(escape(text), style)
    face, size = style.fontName, style.fontSize
    width = max(stringWidth(t, face, size) for t in (numerator, denominator)) + 6
    suffix = multiply + factor
    overall = width + stringWidth(suffix, face, size)
    if overall > 350:
        return Paragraph(escape(text), style)
    drawing = Drawing(overall, 40)
    for y, part in ((25, numerator), (8, denominator)):
        drawing.add(
            String(
                width / 2,
                y,
                part,
                fontName=face,
                fontSize=size,
                fillColor=ink,
                textAnchor="middle",
            )
        )
    drawing.add(Line(0, 20, width, 20, strokeWidth=0.55, strokeColor=ink))
    if suffix:
        drawing.add(
            String(width, 16, suffix, fontName=face, fontSize=size, fillColor=ink)
        )
    return drawing


# Pair a family-profiled question header with measured trailing space.
def flowable_question_block(
    question: QuestionHeaderData,
    *,
    question_table: Callable[[QuestionHeaderData], Flowable],
    spacing_mm: float = 4.0,
) -> list[Flowable]:

    return [question_table(question), Spacer(1, spacing_mm * mm)]


# Measured AQA question-number, prompt, and tariff flowables.
@dataclass(frozen=True)
class AQAQuestionHeaderFactory:
    body_style: ParagraphStyle
    marks_style: ParagraphStyle
    bold_font: str
    ink: Color
    vertical_padding: float | None = None
    table_class: type[Table] = Table

    def question_table(self, question: QuestionHeaderData) -> Table:
        mark_label = "mark" if question.marks == 1 else "marks"
        commands: list[tuple[object, ...]] = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ]
        if self.vertical_padding is not None:
            commands.extend(
                [
                    ("TOPPADDING", (0, 0), (-1, -1), self.vertical_padding),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), self.vertical_padding),
                ]
            )
        # Keep the tariff below the stem's first text block despite the
        # different body and tariff font metrics.
        top_padding = 3 if self.vertical_padding is None else self.vertical_padding
        commands.extend(
            [
                ("TOPPADDING", (2, 0), (2, 0), top_padding + 0.5),
                # Raise the complete reference box without changing the row height.
                ("TOPPADDING", (0, 0), (0, 0), top_padding - 1),
                ("BOTTOMPADDING", (0, 0), (0, 0), top_padding + 1),
            ]
        )
        return self.table_class(
            [
                [
                    self.question_reference(question.number),
                    Paragraph(escape(question.prompt), self.body_style),
                    Paragraph(f"[{question.marks} {mark_label}]", self.marks_style),
                ]
            ],
            colWidths=[14 * mm, 134 * mm, 19 * mm],
            style=TableStyle(commands),
        )

    def multiple_choice(
        self,
        question: MultipleChoiceData,
        context: Sequence[Flowable] = (),
        *,
        indent: float = 46.9,
    ) -> Flowable:
        # Keep the tariff below the stem. The boxes form one vertical column
        # just beyond the longest answer, including when a choice wraps.
        style = self.body_style
        answers = [
            _choice_answer(choice, style, self.ink) for choice in question.choices
        ]
        longest = max(
            a.width
            if isinstance(a, Drawing)
            else stringWidth(a.getPlainText(), style.fontName, style.fontSize)
            for a in answers
        )
        answer_width = min(366, max(144, longest + 18))
        label = ParagraphStyle("letter", parent=style, fontName=self.bold_font)
        cells = [
            [Paragraph(letter, label), answer, aqa_lozenge(self.ink)]
            for letter, answer in zip("ABCD", answers, strict=True)
        ]
        options = self.table_class(
            cells,
            colWidths=[14.2, answer_width, 25],
            hAlign="LEFT",
            style=TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (1, 0), (1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 6.67),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6.67),
                ]
            ),
        )
        block = self.prompt_with_tariff(
            question, indent=indent, context=context, after=(Spacer(1, 12), options)
        )
        block.spaceAfter = 21
        return block

    def prompt_with_tariff(
        self,
        question: QuestionHeaderData,
        *,
        indent: float,
        context: Sequence[Flowable] = (),
        after: Sequence[Flowable] = (),
    ) -> Table:
        """Align the marks below the prompt on papers with a full-width stem."""
        unit = "mark" if question.marks == 1 else "marks"
        return self.table_class(
            [
                [
                    self.question_reference(question.number),
                    [
                        Paragraph(escape(question.prompt), self.body_style),
                        *context,
                        Paragraph(f"[{question.marks} {unit}]", self.marks_style),
                        *after,
                    ],
                ]
            ],
            colWidths=[indent, 486 - indent],
            hAlign="LEFT",
            style=TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (0, 0), 0),
                    ("BOTTOMPADDING", (0, 0), (0, 0), 1),
                ]
            ),
        )

    def question_reference(self, number: str) -> Table:
        if number.isascii() and number.isdecimal() and len(number) <= 2:
            cells = list(number.zfill(2))
            widths = [5.5 * mm, 5.5 * mm]
        else:
            # Keep compound labels intact within the same total header width.
            cells = [number]
            widths = [11 * mm]
        return self.table_class(
            [cells],
            colWidths=widths,
            rowHeights=[5.5 * mm],
            style=TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.55, self.ink),
                    ("FONT", (0, 0), (-1, -1), self.bold_font, 9),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    # Centre the digit tops against the adjacent prompt. The
                    # fixed box and surrounding row retain their original height.
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            ),
        )


# Measured OCR question-number, prompt, and tariff flowables.
@dataclass(frozen=True)
class OCRQuestionHeaderFactory:
    body_style: ParagraphStyle
    marks_style: ParagraphStyle
    extended_response_threshold: int | None = None
    mark_column_width: float = 12 * mm
    table_class: type[Table] = Table

    def question_table(
        self,
        question: QuestionHeaderData,
        *,
        show_marks: bool = True,
    ) -> Table:
        display_number = question.number
        if (
            self.extended_response_threshold is not None
            and question.marks >= self.extended_response_threshold
        ):
            display_number = f"{display_number}*"
        return self.table_class(
            [
                [
                    Paragraph(
                        f"<b>{escape(display_number)}</b> {escape(question.prompt)}",
                        self.body_style,
                    ),
                    Paragraph(
                        f"[{question.marks}]" if show_marks else "",
                        self.marks_style,
                    ),
                ]
            ],
            colWidths=[167 * mm - self.mark_column_width, self.mark_column_width],
            style=TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            ),
        )


# Create measured section banners and information panels.
@dataclass(frozen=True)
class SingleCellPanelFactory:
    paragraph_style: ParagraphStyle
    width: float
    background: Color
    padding: float | None = None
    horizontal_padding: float | None = None
    vertical_padding: float | None = None
    border_width: float | None = None
    border_color: Color | None = None
    table_class: type[Table] = Table

    def panel(self, text: str) -> Table:
        commands: list[tuple[object, ...]] = [
            ("BACKGROUND", (0, 0), (-1, -1), self.background)
        ]
        if self.padding is not None:
            commands.append(("PADDING", (0, 0), (-1, -1), self.padding))
        if self.horizontal_padding is not None:
            commands.extend(
                [
                    ("LEFTPADDING", (0, 0), (-1, -1), self.horizontal_padding),
                    ("RIGHTPADDING", (0, 0), (-1, -1), self.horizontal_padding),
                ]
            )
        if self.vertical_padding is not None:
            commands.extend(
                [
                    ("TOPPADDING", (0, 0), (-1, -1), self.vertical_padding),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), self.vertical_padding),
                ]
            )
        if self.border_width is not None and self.border_color is not None:
            commands.append(
                ("BOX", (0, 0), (-1, -1), self.border_width, self.border_color)
            )
        return self.table_class(
            [[Paragraph(escape(text), self.paragraph_style)]],
            colWidths=[self.width],
            style=TableStyle(commands),
        )
