# Draw question-paper and mark-scheme covers using measured board layouts.

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable

from Backend.Core.branding import APP_NAME, PDF_WORDMARK, PDF_WORDMARK_DETAIL
from Backend.Core.document_dsl import Cover
from Backend.Core.fonts import register_fonts
from Backend.Core.generation_date import (
    formatted_generation_date,
    formatted_generation_series,
)
from Backend.Core.preview_presentation import preview_copy


@dataclass(frozen=True)
class CoverProfile:
    board: str
    subject: str
    code: str
    paper_title: str
    duration: str
    total_marks: int
    candidate_fields: bool = True
    materials: tuple[str, ...] = ()
    instructions: tuple[str, ...] = ()
    information: tuple[str, ...] = ()
    mark_rows: tuple[tuple[str, int], ...] = ()
    subject_label: str | None = None
    title_font_size: float = 27.0
    mark_scheme_series: str | None = None
    materials_intro: str | None = None
    examiner_questions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.mark_rows and (
            any(
                type(marks) is not int or marks <= 0 for _label, marks in self.mark_rows
            )
            or len({label for label, _marks in self.mark_rows}) != len(self.mark_rows)
            or sum(marks for _label, marks in self.mark_rows) != self.total_marks
        ):
            raise ValueError(
                "Cover section marks must be positive and sum to the paper total without duplicate sections."
            )


# Fixed-grid, board-shaped front page without copying protected artwork.
class QuestionPaperCover(Flowable):
    def __init__(
        self,
        profile: CoverProfile,
        *,
        font: str,
        bold_font: str,
    ) -> None:
        super().__init__()
        self.profile = profile
        self.font = font
        self.bold_font = bold_font
        register_fonts("ExamCover-Medium", "ExamCover-SemiBold")
        self.width = 167 * mm
        self.height = 235 * mm

    # Return the renderer-neutral representation used for qualification.
    @property
    def component(self) -> Cover:
        return Cover(
            title=self.profile.subject,
            subtitle=self.profile.paper_title,
            code=self.profile.code,
        )

    def draw(self) -> None:
        if self.profile.board == "ocr":
            self._draw_ocr()
        else:
            self._draw_aqa()

    def drawOn(self, canv: Canvas, x: float, y: float, _sW: float = 0) -> None:
        # Board covers have a page grid, not a position relative to the body
        # frame (whose padding differs between the specialist renderers).
        page_width, page_height = canv._pagesize
        canv.saveState()
        canv.setFillColor(colors.white)
        canv.rect(0, 0, page_width, page_height, stroke=0, fill=1)
        if self.profile.board == "ocr":
            super().drawOn(canv, 0, 0)
        else:
            left = 41.04 if self.profile.candidate_fields else 48.0
            self.width = 545.64 - left
            super().drawOn(canv, left, page_height - self.height - 54.0)
        canv.restoreState()

    def _draw_aqa(self) -> None:
        pdf = self.canv
        top = self.height
        booklet = (
            self.profile.subject.lower() == "economics"
            and not self.profile.candidate_fields
        )
        pdf.saveState()
        pdf.setFillColor(colors.HexColor("#141414"))
        self._wordmark(0, top - 22, PDF_WORDMARK, PDF_WORDMARK_DETAIL)
        if booklet:
            # The 2025 Economics booklet has no candidate form or barcode.
            # Keep its separator rails independent of the branding artwork.
            pdf.setLineWidth(0.96)
            pdf.line(-5.4, top - 65.52, 499.2, top - 65.52)

        if self.profile.candidate_fields:
            self._candidate_box(top)
        y = top - ((312.36 if self.profile.candidate_fields else 150.0) - 54.0)
        pdf.setFont("ExamCover-Medium", self.profile.title_font_size)
        pdf.drawString(0, y, "A-level")
        y -= 36.12 if self.profile.candidate_fields else 38.16
        pdf.setFont("ExamCover-SemiBold", self.profile.title_font_size)
        pdf.drawString(
            0,
            y,
            self.profile.subject_label or self.profile.subject.upper(),
        )
        y -= 28.68 if self.profile.candidate_fields else 25.32
        pdf.setFont("ExamCover-Medium", 16)
        pdf.drawString(0, y, self.profile.paper_title)
        y -= 26.82
        pdf.setLineWidth(3.0)
        pdf.line(0, y, self.width, y)
        y -= 27.18 if self.profile.candidate_fields else 22.74

        date = formatted_generation_date()
        duration = f"Time allowed: {self.profile.duration}"
        # A long month name must not collide with the timing or session.
        size = 15 if self.profile.candidate_fields else 13
        pdf.setFont(self.font, size)
        pdf.drawString(0, y, date)
        start = pdf.stringWidth(date)
        end = self.width - pdf.stringWidth(duration)
        pdf.drawCentredString((start + end) / 2, y, "Practice")
        pdf.drawRightString(self.width, y, duration)
        y -= 27.6
        if self.profile.mark_rows and not self.profile.examiner_questions:
            self._examiner_table(y)
        y = self._sections(y)
        if self.profile.examiner_questions:
            self._question_grid()
        # The cover's content origin is not the page's footer origin.
        frame_bottom = pdf._pagesize[1] - self.height - 54.0
        if booklet:
            pdf.setStrokeColor(colors.HexColor("#b3b3b3"))
            pdf.setLineWidth(0.5)
            pdf.line(-2.85, top + 54 - 762.35, 498.85, top + 54 - 762.35)
            pdf.setFont(self.bold_font, 20.04)
            # Arial's descenders extend below the source Open Sans metrics;
            # keep the complete footer inside the 5mm printable region.
            pdf.drawRightString(499.2, top + 54 - 823.2, self.profile.code)
            pdf.setFont(self.font, 6.96)
            pdf.drawString(8.88, top + 54 - 825.36, "Independent unofficial practice")
        elif self.profile.candidate_fields:
            # Keep the document identifier apart from candidate instructions.
            page_top = self.height + 54.0
            pdf.setStrokeColor(colors.HexColor("#aaaaaa"))
            pdf.setLineWidth(0.5)
            pdf.line(0, page_top - 773.9, self.width, page_top - 773.9)
            _draw_cover_barcode(
                pdf,
                self.profile.code,
                x=7,
                y=23 - frame_bottom,
                target_width=176.7,
                bar_height=28.0,
            )
            # Keep even the 20pt identifier's glyph box inside the 5mm margin.
            footer_baseline = 20 - frame_bottom
            pdf.setFont(self.font, 7)
            pdf.drawString(
                self.width - 206, footer_baseline, "Unofficial independent practice"
            )
            pdf.setFont(self.bold_font, 20)
            pdf.drawRightString(self.width, footer_baseline, self.profile.code)
        else:
            self._barcode(17 - frame_bottom)
            pdf.setFont(self.font, 5.8)
            pdf.drawRightString(
                self.width,
                18 - frame_bottom,
                f"{self.profile.code}  •  UNOFFICIAL PRACTICE",
            )
        pdf.restoreState()

    def _draw_ocr(self) -> None:
        pdf = self.canv
        top = pdf._pagesize[1]
        left, right = 94.96, 537.5
        pdf.saveState()
        pdf.setFillColor(colors.black)
        _draw_ocr_heading_pattern(pdf, left, top)
        pdf.setFont(self.bold_font, 30)
        pdf.drawString(left, top - 80, PDF_WORDMARK)
        pdf.setFont(self.font, 8)
        pdf.drawString(left, top - 95, preview_copy("Independent unofficial practice"))
        pdf.setFont(self.bold_font, 20)
        pdf.drawString(left, top - 124.26, formatted_generation_date())
        pdf.setFont(self.bold_font, 16)
        pdf.drawString(left, top - 150.26, f"A Level {self.profile.subject.title()}")
        pdf.setFont(self.bold_font, 14)
        pdf.drawString(left, top - 176.26, self.profile.code)
        pdf.setFont(self.font, 14)
        pdf.drawString(155.5, top - 176.26, self.profile.paper_title)
        pdf.setFont(self.bold_font, 11)
        pdf.drawString(left, top - 197.26, f"Time allowed: {self.profile.duration}")

        pdf.setLineWidth(0.5)
        pdf.setFillColor(colors.white)
        pdf.roundRect(left, top - 328.6, 223.4, 118.6, 5, stroke=1, fill=1)
        pdf.setFillColor(colors.black)
        pdf.setFont(self.bold_font, 9)
        pdf.drawString(101.13, top - 223.49, "Materials")
        pdf.setFont(self.font, 9)
        y = top - 234.49
        for item in self.profile.materials:
            pdf.drawString(101.13, y, "•")
            for line in _wrap(item, self.font, 9, 198):
                pdf.drawString(112.13, y, line)
                y -= 11

        _draw_cover_barcode(
            pdf, self.profile.code, x=378, y=top - 320, target_width=141, bar_height=25
        )
        pdf.setFont(self.font, 7)
        pdf.drawCentredString(448.5, top - 327, "  ".join(self.profile.code))
        pdf.saveState()
        pdf.translate(48, top - 338)
        pdf.rotate(90)
        _draw_cover_barcode(
            pdf,
            f"practice-{self.profile.code}",
            x=0,
            y=0,
            target_width=114,
            bar_height=21,
        )
        pdf.drawCentredString(57, 23, "P R A C T I C E")
        pdf.restoreState()

        # OCR uses a two-name, no-signature identity panel. Sharing the AQA
        # signature form changed both its geometry and its required fields.
        pdf.roundRect(left, top - 467.8, right - left, 130.4, 12, stroke=1, fill=0)
        pdf.setFont(self.font, 11)
        pdf.drawString(103.13, top - 359.11, "Please write clearly in black ink.")
        pdf.setFont(self.bold_font, 11)
        pdf.drawString(270, top - 359.11, "Do not write in the barcodes.")
        pdf.setFont(self.font, 11)
        pdf.drawString(103.13, top - 385.45, "Centre number")
        pdf.drawString(326.37, top - 385.45, "Candidate number")
        for start, count in ((182.6, 5), (421.0, 4)):
            for index in range(count):
                pdf.rect(
                    start + index * 26.3, top - 396.3, 26.3, 25.9, stroke=1, fill=0
                )
        for label, baseline in (("First name(s)", 424.78), ("Last name", 451.12)):
            pdf.drawString(103.13, top - baseline, label)
            pdf.line(182.6, top - baseline - 3, 528.4, top - baseline - 3)

        y = top - 484.81
        for heading, items in (
            ("INSTRUCTIONS", self.profile.instructions),
            (
                "INFORMATION",
                (
                    f"The total mark for this paper is {self.profile.total_marks}.",
                    "The marks for each question are shown in brackets [ ].",
                    *self.profile.information,
                ),
            ),
            ("ADVICE", ("Read each question carefully before you start your answer.",)),
        ):
            pdf.setFont(self.bold_font, 11)
            pdf.drawString(left, y, heading)
            y -= 13
            pdf.setFont(self.font, 11)
            for item in items:
                pdf.drawString(left, y, "•")
                for line in _wrap(item, self.font, 11, right - left - 14):
                    pdf.drawString(left + 14, y, line)
                    y -= 13
            y -= 13
        pdf.setFont(self.font, 8)
        pdf.drawString(left, top - 779.5, f"{APP_NAME} • Independent practice")
        pdf.setFont(self.bold_font, 10)
        pdf.drawRightString(right, top - 779.5, "Turn over")
        pdf.restoreState()

    def _wordmark(self, x: float, y: float, first: str, second: str) -> None:
        pdf = self.canv
        pdf.setFont(self.bold_font, 27)
        pdf.drawString(x, y, first)
        pdf.setFont(self.bold_font, 10)
        pdf.drawString(x, y - 5 * mm, preview_copy(second))

    def _candidate_box(self, top: float) -> None:
        pdf = self.canv
        y = top - 59.5
        box_height = 164.4
        pdf.setLineWidth(0.45)
        pdf.rect(0, y - box_height, self.width, box_height, stroke=1, fill=0)
        pdf.setFont(self.font, 11)
        label_x = 15.6
        pdf.drawString(label_x, y - 23, "Please write clearly in block capitals.")
        row_y = y - 55.8
        pdf.drawString(label_x, row_y, "Centre number")
        self._digit_boxes(98, row_y - 7, 5)
        pdf.drawString(271, row_y, "Candidate number")
        self._digit_boxes(373, row_y - 7, 4)
        writing_left = 125.8
        for label, offset in (
            ("Surname", 39.7),
            ("Forename(s)", 65.3),
            ("Candidate signature", 91.2),
        ):
            baseline = row_y - offset
            pdf.drawString(label_x, baseline, label)
            pdf.line(writing_left, baseline - 2.5, self.width - 17.2, baseline - 2.5)
        pdf.setFont(self.font, 9.5)
        pdf.drawString(writing_left, row_y - 104.5, "I declare this is my own work.")

    def _digit_boxes(self, x: float, y: float, count: int) -> None:
        cell = 28.35
        self.canv.rect(x, y, count * cell, cell, stroke=1, fill=0)
        for index in range(1, count):
            edge = x + index * cell
            self.canv.line(edge, y, edge, y + cell)

    def _question_grid(self) -> None:
        # Keep the long question list below the candidate instructions so
        # reading across the page never inserts scores into the directions.
        pdf = self.canv
        labels = ("Question", *self.profile.examiner_questions, "TOTAL")
        widths = [
            max(31, pdfmetrics.stringWidth(label, self.bold_font, 9) + 10)
            for label in labels
        ]
        extra = (self.width - sum(widths)) / len(widths)
        top = self.height + 54 - 693
        pdf.saveState()
        pdf.setLineWidth(0.5)
        pdf.setFillColor(colors.HexColor("#d9d9d9"))
        pdf.rect(0, top - 18, self.width, 18, stroke=0, fill=1)
        pdf.setFillColor(colors.black)
        pdf.setFont(self.bold_font, 10)
        pdf.drawString(0, top + 6, "For Examiner's Use")
        pdf.rect(0, top - 46, self.width, 46)
        pdf.line(0, top - 18, self.width, top - 18)
        x = 0.0
        pdf.setFont(self.bold_font, 9)
        for label, width in zip(labels, widths, strict=True):
            if x:
                pdf.line(x, top, x, top - 46)
            pdf.drawCentredString(x + (width + extra) / 2, top - 12, label)
            x += width + extra
        pdf.drawCentredString((widths[0] + extra) / 2, top - 35, "Mark")
        pdf.restoreState()

    def _examiner_table(self, y: float) -> None:
        pdf = self.canv
        labels = tuple(label for label, _ in self.profile.mark_rows)
        x = self.width - 100
        top = y + 10
        row = 17.04
        bottom = top - (len(labels) + 3) * row - 5
        pdf.saveState()
        pdf.setLineWidth(0.5)
        pdf.setFillColor(colors.HexColor("#d9d9d9"))
        pdf.rect(x, top - row, 100, row, stroke=0, fill=1)
        pdf.rect(x + 50, bottom, 50, top - row - bottom, stroke=0, fill=1)
        pdf.rect(x, bottom, 50, row + 5, stroke=0, fill=1)
        pdf.setFillColor(colors.black)
        pdf.rect(x, bottom, 100, top - bottom)
        pdf.line(x, top - row, x + 100, top - row)
        pdf.line(x + 50, top - row, x + 50, bottom)
        pdf.setFont(self.font, 9)
        pdf.drawCentredString(x + 50, top - 12, "For Examiner's Use")
        pdf.drawCentredString(x + 25, top - row - 12, "Section")
        pdf.drawCentredString(x + 75, top - row - 12, "Mark")
        for index, label in enumerate(labels, start=2):
            baseline = top - index * row
            pdf.line(x, baseline, x + 100, baseline)
            pdf.drawCentredString(x + 25, baseline - 12, label)
        pdf.line(x, bottom + row + 5, x + 100, bottom + row + 5)
        pdf.setFont(self.bold_font, 10)
        pdf.drawCentredString(x + 25, bottom + 7, "TOTAL")
        pdf.restoreState()

    def _sections(self, y: float) -> float:
        section_data: tuple[tuple[str, tuple[str, ...]], ...] = (
            ("Materials", self.profile.materials),
            ("Instructions", self.profile.instructions),
            (
                "Information",
                (
                    f"The maximum mark for this paper is {self.profile.total_marks}.",
                    *self.profile.information,
                ),
            ),
        )
        if not self.profile.candidate_fields:
            section_data += (
                (
                    "Advice",
                    (
                        "Read each question carefully before you start your answer.",
                        "Check your answers if you have time at the end.",
                    ),
                ),
            )
        for heading, lines in section_data:
            if not lines:
                continue
            self.canv.setFont(self.bold_font, 12)
            self.canv.drawString(0, y, heading)
            y -= 5 * mm
            self.canv.setFont(self.font, 11)
            if heading == "Materials" and self.profile.materials_intro:
                self.canv.drawString(0, y, self.profile.materials_intro)
                y -= 4.7 * mm
            for line in lines:
                available_width = (
                    self.width - 44 * mm
                    if self.profile.mark_rows and not self.profile.examiner_questions
                    else self.width - 5 * mm
                )
                text_x = 11.4 if self.profile.candidate_fields else 3 * mm
                if self.profile.candidate_fields:
                    available_width -= text_x
                for line_index, wrapped in enumerate(
                    _wrap(line, self.font, 11, available_width)
                ):
                    if self.profile.candidate_fields:
                        if line_index == 0:
                            self.canv.drawString(0, y, "•")
                        self.canv.drawString(text_x, y, wrapped)
                    else:
                        self.canv.drawString(
                            text_x, y, f"{'• ' if line_index == 0 else '  '}{wrapped}"
                        )
                    y -= 4.7 * mm
            y -= 13
        return y

    def _barcode(self, y: float, *, x: float = 0) -> None:
        bits = "".join(
            f"{byte:08b}"
            for byte in hashlib.sha256(self.profile.code.encode("utf-8")).digest()[:10]
        )
        cursor = x
        for index, bit in enumerate(bits):
            width = 0.55 if index % 3 else 0.9
            if bit == "1":
                self.canv.rect(cursor, y, width, 10 * mm, stroke=0, fill=1)
            cursor += width + 0.45


class MarkSchemeCover(Flowable):
    def __init__(
        self,
        profile: CoverProfile,
        *,
        font: str,
        bold_font: str,
    ) -> None:
        super().__init__()
        self.profile = profile
        self.font = font
        self.bold_font = bold_font
        self.width = 167 * mm
        self.height = 235 * mm

    def drawOn(
        self,
        canv: Canvas,
        x: float,
        y: float,
        _sW: float = 0,
    ) -> None:
        del x, y, _sW
        width, height = canv._pagesize
        draw_mark_scheme_cover(
            canv,
            self.profile,
            width=width,
            height=height,
            font=self.font,
            bold_font=self.bold_font,
        )

    def draw(self) -> None:
        # ``drawOn`` deliberately works in page coordinates.
        return None


def draw_mark_scheme_cover(
    pdf: Canvas,
    profile: CoverProfile,
    *,
    width: float,
    height: float,
    font: str,
    bold_font: str,
) -> None:
    pdf.saveState()
    pdf.setFillColor(colors.white)
    pdf.rect(0, 0, width, height, stroke=0, fill=1)
    pdf.setFillColor(colors.HexColor("#141414"))
    if profile.board == "ocr":
        _draw_ocr_mark_scheme_cover(
            pdf,
            profile,
            height=height,
            font=font,
            bold_font=bold_font,
        )
    else:
        _draw_aqa_mark_scheme_cover(
            pdf,
            profile,
            height=height,
            font=font,
            bold_font=bold_font,
        )
    pdf.restoreState()


def _draw_aqa_mark_scheme_cover(
    pdf: Canvas,
    profile: CoverProfile,
    *,
    height: float,
    font: str,
    bold_font: str,
) -> None:
    register_fonts("ExamCover-Medium", "ExamCover-SemiBold")
    left = 46.8
    pdf.setFont(bold_font, 28)
    pdf.drawString(left, height - 109.1, PDF_WORDMARK)
    pdf.setFont(bold_font, 11)
    pdf.drawString(left, height - 131.5, preview_copy(PDF_WORDMARK_DETAIL))
    pdf.setLineWidth(0.5)
    pdf.line(41.9, height - 147.6, 552.9, height - 147.6)

    # June 2025 source baselines, not font-dependent extraction bounding boxes.
    baselines = (190.28, 227.84, 265.94, 294.56, 323.60, 349.82, 377.12)
    if profile.subject.lower() == "economics":
        baselines = (
            (189.86, 228.02, 266.90, 296.33, 329.33, 356.57, 383.69)
            if profile.code == "7136/3"
            else (190.28, 228.32, 259.58, 290.30, 323.30, 350.54, 377.84)
        )
    rows = (
        ("A-level", "ExamCover-SemiBold", 28),
        (profile.subject.upper(), "ExamCover-SemiBold", 28),
        (profile.code, "ExamCover-SemiBold", 28),
        (profile.paper_title, "ExamCover-Medium", 16),
        ("Mark scheme", "ExamCover-SemiBold", 14),
        (
            profile.mark_scheme_series or formatted_generation_series(),
            "ExamCover-SemiBold"
            if profile.subject.lower() == "computer science"
            else "ExamCover-Medium",
            14,
        ),
        ("Version: 1.0 • Unofficial independent practice", font, 11),
    )
    for (text, face, size), baseline in zip(rows, baselines, strict=True):
        pdf.setFont(face, size)
        pdf.drawString(left, height - baseline, text)
    pdf.setStrokeColor(colors.black)
    pdf.setLineWidth(3)
    pdf.line(44.4, height - baselines[3] - 11.1, 552.9, height - baselines[3] - 11.1)
    pdf.setLineWidth(0.48)
    pdf.line(41.88, height - baselines[5] - 10.62, 552.9, height - baselines[5] - 10.62)

    _draw_cover_barcode(
        pdf,
        profile.code,
        x=47.9,
        y=height - 782.3,
        target_width=176.7,
        bar_height=34.0,
    )


def _draw_ocr_mark_scheme_cover(
    pdf: Canvas,
    profile: CoverProfile,
    *,
    height: float,
    font: str,
    bold_font: str,
) -> None:
    left = 59.5
    pdf.setFillColor(colors.HexColor("#1f315f"))
    pdf.setFont(bold_font, 28)
    pdf.drawString(left, height - 58.1, PDF_WORDMARK)
    pdf.setFont(bold_font, 11)
    pdf.drawString(left, height - 79.2, preview_copy(PDF_WORDMARK_DETAIL))
    pdf.setFillColor(colors.HexColor("#141414"))

    rows = (
        ("GCE", 18, 160.7),
        (profile.subject.title(), 18, 214.1),
        (f"{profile.code}: {profile.paper_title}", 16, 255.5),
        ("A Level", 14, 304.6),
        (f"Mark Scheme for {formatted_generation_series()}", 18, 360.9),
    )
    for text, size, baseline in rows:
        pdf.setFont(bold_font, size)
        pdf.drawString(left, height - baseline, text)

    pdf.setFont(font, 8)
    pdf.drawString(
        left,
        height - 824.5,
        f"{APP_NAME} • Independent unofficial practice",
    )


# A light vector tint behind the OCR title. Decorative strokes keep the
# pattern out of the extracted text and avoid embedding a full-page image.
def _draw_ocr_heading_pattern(pdf: Canvas, left: float, top: float) -> None:
    pdf.saveState()
    pdf.setLineWidth(2.5)
    pdf.setDash(1.3, 0.8)
    for row in range(24):
        pdf.setStrokeGray(0.98 - 0.012 * row)
        y = top - 128 - row * 6.4
        wave = pdf.beginPath()
        wave.moveTo(left, y)
        for cycle in range(10):
            x = left + cycle * 42
            wave.curveTo(x + 14, y + 7, x + 28, y - 7, x + 42, y)
        pdf.drawPath(wave)
    pdf.restoreState()


def _draw_cover_barcode(
    pdf: Canvas,
    value: str,
    *,
    x: float,
    y: float,
    target_width: float,
    bar_height: float,
) -> None:
    bits = "".join(
        f"{byte:08b}" for byte in hashlib.sha256(value.encode("utf-8")).digest()[:10]
    )
    modules = [1.0 if index % 3 else 1.6 for index in range(len(bits))]
    gap = 0.8
    scale = target_width / (sum(modules) + gap * (len(bits) - 1))
    cursor = x
    guard_width = 1.2 * scale
    pdf.rect(x, y, guard_width, bar_height, stroke=0, fill=1)
    for bit, module in zip(bits, modules, strict=True):
        bar_width = module * scale
        if bit == "1":
            pdf.rect(cursor, y, bar_width, bar_height, stroke=0, fill=1)
        cursor += bar_width + gap * scale
    pdf.rect(
        x + target_width - guard_width,
        y,
        guard_width,
        bar_height,
        stroke=0,
        fill=1,
    )


def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    result: list[str] = []
    line = words[0]
    for word in words[1:]:
        candidate = f"{line} {word}"
        if pdfmetrics.stringWidth(candidate, font, size) <= width:
            line = candidate
        else:
            result.append(line)
            line = word
    result.append(line)
    return result


def aqa_question_cover(
    profile: CoverProfile, font: str, bold_font: str
) -> list[Flowable]:
    return [QuestionPaperCover(profile, font=font, bold_font=bold_font)]


def ocr_question_cover(
    profile: CoverProfile, font: str, bold_font: str
) -> list[Flowable]:
    return [QuestionPaperCover(profile, font=font, bold_font=bold_font)]


def mark_scheme_cover(
    profile: CoverProfile, font: str, bold_font: str
) -> list[Flowable]:
    return [MarkSchemeCover(profile, font=font, bold_font=bold_font)]
