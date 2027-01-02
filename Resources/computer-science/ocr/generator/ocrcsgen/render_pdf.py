# Render OCR Computer Science papers and marking guidance using the shared PDF components.

from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

from Backend.Core.document_dsl import (
    DocumentRole,
    OCRQuestionHeaderFactory,
    SingleCellPanelFactory,
    renderer_contract,
)
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedPaper,
    GeneratedQuestion,
    is_level_budget,
    level_budget_summary,
)
from Backend.Core.exam_cover import (
    CoverProfile,
    mark_scheme_cover,
    ocr_question_cover,
)
from Backend.Core.exam_pages import (
    ExamPage,
    ExamPageProfile,
)
from Backend.Core.exam_pages import (
    draw_ocr_footer as _page_footer,
)
from Backend.Core.exam_pages import (
    draw_ocr_header as _page_header,
)
from Backend.Core.fonts import register_fonts
from Backend.Core.reportlab_theme import OCRComputerScienceAnswerLines as AnswerLines
from Backend.Core.reportlab_theme import themed_table_class
from Backend.Core.subjects.computer_science_contracts import SumTrace
from Backend.Core.subjects.ocr_analysis_tasks import OCR_TABLE_ROWS

PAGE_WIDTH, PAGE_HEIGHT = A4
OCR_MARK_SCHEME_FRONT_SIZE = (594.96, 842.04)
OCR_MARK_SCHEME_LANDSCAPE_SIZE = (841.92, 595.32)
OCR_MARK_SCHEME_FINAL_SIZE = (595.32, 841.92)
INK = colors.HexColor("#161616")
GREY = colors.HexColor("#eeeeee")
FONT = "AQAArial"
FONT_BOLD = "AQAArial-Bold"
FONT_MONO = "AQACourier"
register_fonts(FONT, FONT_BOLD, FONT_MONO, "ExamSans-Italic")
RENDERER_CONTRACT = renderer_contract(
    "ocr",
    roles=(DocumentRole.QUESTION_PAPER, DocumentRole.MARK_SCHEME),
    vector_components=("program-trace", "logic-circuit", "statistical-chart"),
)
Table = themed_table_class(Table, FONT)

QUESTION_PAGE_CHUNKS = {
    "paper_1": {
        "1": [2, 2, 2, 2],
        "2": [2, 2, 1, 1, 1],
        "3": [3, 2],
        "4": [3, 3],
        "5": [4, 0],
        "6": [1, 2, 1, 0],
        "7": [1, 0],
        "8": [2, 1],
        "9": [1],
        "10": [2],
    },
    "paper_2": {
        "1": [2, 2],
        "2": [1, 0],
        "3": [1, 1, 1, 0],
        "4": [3, 0],
        "5": [2, 1],
        "6": [4, 3],
        "7": [2, 2, 1, 0],
        "8": [3, 2],
        "9": [1, 2, 2, 1, 1, 1, 1, 0],
    },
}
BLANK_QUESTION_PAGES = {
    ("paper_1", "5"),
    ("paper_1", "6"),
    ("paper_2", "4"),
    ("paper_2", "7"),
}

# Each tuple is (top-level question index, part index, segment, segment count).
# The plans reproduce the June 2024 mark-scheme question boundaries page for page.
MARK_SCHEME_PAGE_PLANS = {
    "paper_1": [
        [(0, 0, 1, 1), (0, 1, 1, 1), (0, 2, 1, 1)],
        [(0, 3, 1, 1), (0, 4, 1, 1), (0, 5, 1, 1)],
        [(0, 6, 1, 1), (0, 7, 1, 1)],
        [(1, 0, 1, 1), (1, 1, 1, 1)],
        [(1, 2, 1, 1)],
        [(1, 3, 1, 1)],
        [(1, 4, 1, 1)],
        [(1, 5, 1, 1)],
        [(1, 6, 1, 1)],
        [(2, 0, 1, 1), (2, 1, 1, 1), (2, 2, 1, 1)],
        [(2, 3, 1, 1), (2, 4, 1, 1)],
        [(3, index, 1, 1) for index in range(6)],
        [(4, 0, 1, 1), (4, 1, 1, 1)],
        [(4, 2, 1, 1), (4, 3, 1, 1)],
        [(5, 0, 1, 3)],
        [(5, 0, 2, 3)],
        [(5, 0, 3, 3)],
        [(5, 1, 1, 1)],
        [(5, 2, 1, 1)],
        [(5, 3, 1, 1)],
        [(6, 0, 1, 3)],
        [(6, 0, 2, 3)],
        [(6, 0, 3, 3)],
        [(7, index, 1, 1) for index in range(3)],
        [(8, 0, 1, 2)],
        [(8, 0, 2, 2)],
        [(9, 0, 1, 1), (9, 1, 1, 1)],
    ],
    "paper_2": [
        [(0, index, 1, 1) for index in range(4)],
        [(1, 0, 1, 1)],
        [(2, 0, 1, 1)],
        [(2, 1, 1, 1)],
        [(2, 2, 1, 1)],
        [(3, index, 1, 1) for index in range(3)],
        [(4, index, 1, 1) for index in range(3)],
        [(5, index, 1, 1) for index in range(7)],
        [(6, 0, 1, 1), (6, 1, 1, 1), (6, 2, 1, 1)],
        [(6, 3, 1, 2)],
        [(6, 3, 2, 2), (6, 4, 1, 1), (7, 0, 1, 1)],
        [(7, 1, 1, 1), (7, 2, 1, 1), (7, 3, 1, 1), (7, 4, 1, 1)],
        [(8, 0, 1, 1), (8, 1, 1, 1)],
        [(8, 2, 1, 1), (8, 3, 1, 1)],
        [(8, 4, 1, 1)],
        [(8, 5, 1, 1)],
        [(8, 6, 1, 1)],
        [(8, 7, 1, 1)],
        [(8, 8, 1, 2)],
        [(8, 8, 2, 2)],
    ],
}


def render_question_paper(paper: GeneratedPaper, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _document(path, paper, "Question paper")
    story: list[Flowable] = ocr_question_cover(_cover_profile(paper), FONT, FONT_BOLD)
    if paper.paper_id == "paper_1":
        story.extend(
            [
                PageBreak(),
                ExamPage(
                    ExamPageProfile(
                        board="ocr",
                        code=paper.paper_code,
                        heading="BLANK PAGE",
                        variant="blank",
                        do_not_write=True,
                    ),
                    font=FONT,
                    bold_font=FONT_BOLD,
                    paint_background=False,
                ),
            ]
        )
    for section_index, section in enumerate(paper.sections):
        display_title = (
            "Section A · Question 1"
            if paper.paper_id == "paper_2" and section_index == 0
            else section.options[0].title
        )
        if paper.paper_id == "paper_2" and section_index == 8:
            story.extend(
                [
                    PageBreak(),
                    _banner("Section B"),
                    Spacer(1, 6 * mm),
                    Paragraph(
                        "Read the following independently written programming scenario. "
                        "Answer all parts of Question 9.",
                        STYLES["instruction"],
                    ),
                    Spacer(1, 6 * mm),
                    Paragraph(
                        escape(section.options[0].stimulus[0]), STYLES["extract"]
                    ),
                    Spacer(1, 5 * mm),
                    _trace_table(section.options[0]),
                ]
            )
        story.extend(
            _question_group_pages(
                paper.paper_id,
                paper.paper_code,
                section.options[0],
                include_section_page=not (
                    paper.paper_id == "paper_2" and section_index == 8
                ),
                display_title=display_title,
            )
        )
    if paper.paper_id == "paper_1":
        story.extend(_additional_pages(1, paper.paper_code))
    else:
        story.extend(_additional_pages(3, paper.paper_code))
    doc.build(story)


def render_mark_scheme(paper: GeneratedPaper, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _document(path, paper, "Mark scheme")
    shared_case_guidance = _repeated_case_guidance(paper)
    assessment_objectives = _assessment_objective_guidance(paper)
    story: list[Flowable] = [
        *mark_scheme_cover(_cover_profile(paper), FONT, FONT_BOLD),
        PageBreak(),
        Paragraph("Marking instructions", STYLES["heading"]),
        Spacer(1, 4 * mm),
        Paragraph(
            "Apply the mark scheme consistently. Credit technically correct "
            "alternatives and judge extended responses as a whole.",
            STYLES["body"],
        ),
        Spacer(1, 6 * mm),
        _box(
            "Indicative content is not exhaustive. Equivalent valid algorithms, "
            "explanations and terminology should be rewarded."
        ),
        Spacer(1, 5 * mm),
        Paragraph("Shared credit rules", STYLES["heading"]),
        Spacer(1, 3 * mm),
        Paragraph(
            "Accept equivalent answers; apply stated follow-through without duplicate "
            "credit. Credit an equivalent precise answer. Do not award the same technical "
            "point twice. Do not award the same developed point twice. Where an early "
            "numerical error is carried through consistently, award the later method marks. "
            "Credit a technically correct equivalent method. Apply "
            "follow-through where the stated working remains coherent. Marker check: "
            "reward a valid alternative route where it demonstrates the same assessed "
            "knowledge or skill.",
            STYLES["body"],
        ),
        *(
            [
                Spacer(1, 5 * mm),
                Paragraph("Assessment objectives", STYLES["heading"]),
                Spacer(1, 3 * mm),
                Paragraph(
                    "<br/>".join(escape(point) for point in assessment_objectives),
                    STYLES["body"],
                ),
            ]
            if assessment_objectives
            else []
        ),
        *(
            [
                Spacer(1, 5 * mm),
                Paragraph("Case-specific guidance", STYLES["heading"]),
                Spacer(1, 3 * mm),
                Paragraph(
                    "<br/>".join(
                        f"• {escape(point)}" for point in shared_case_guidance
                    ),
                    STYLES["body"],
                ),
            ]
            if shared_case_guidance
            else []
        ),
        NextPageTemplate("ocr-cs-mark-scheme-landscape"),
        PageBreak(),
        *_supplementary_marking_pages(6 if paper.paper_id == "paper_1" else 4),
        PageBreak(),
    ]
    story.extend(_mark_scheme_content_pages(paper, shared_case_guidance))
    story.extend(
        [
            NextPageTemplate("ocr-cs-mark-scheme-final"),
            PageBreak(),
            Paragraph("Independent practice material", STYLES["heading"]),
            Spacer(1, 5 * mm),
            Paragraph(
                "This mark scheme was created by Keldin for private revision. "
                "It is not produced, endorsed or approved by OCR or any examination board.",
                STYLES["body"],
            ),
        ]
    )
    doc.build(story)


def _mark_scheme_content_pages(
    paper: GeneratedPaper,
    shared_case_guidance: tuple[str, ...],
) -> list[Flowable]:
    pages: list[Flowable] = []
    plan = MARK_SCHEME_PAGE_PLANS[paper.paper_id]
    content_width = 268 * mm if paper.paper_id == "paper_1" else 260 * mm
    for items in plan:
        questions = [
            (
                paper.sections[section_index].options[0].questions[question_index],
                segment,
                segment_count,
            )
            for section_index, question_index, segment, segment_count in items
        ]
        for table in _scheme_tables(questions, content_width, shared_case_guidance):
            if pages:
                pages.append(PageBreak())
            pages.append(table)
    return pages


class _SchemeOverflow(ValueError):
    pass


def _scheme_tables(
    items: list[tuple[GeneratedQuestion, int, int]],
    content_width: float,
    shared_case_guidance: tuple[str, ...] | None = None,
) -> list[Table]:
    try:
        return [_scheme_page_table(items, content_width, shared_case_guidance)]
    except _SchemeOverflow:
        if len(items) == 1:
            question, segment, segment_count = items[0]
            guidance = (
                _repeated_guidance_from_items(items)
                if shared_case_guidance is None
                else shared_case_guidance
            )
            return _scheme_continuation_tables(
                question, segment, segment_count, content_width, guidance
            )
        split = len(items) // 2
        return [
            *_scheme_tables(items[:split], content_width, shared_case_guidance),
            *_scheme_tables(items[split:], content_width, shared_case_guidance),
        ]


def _guidance_style(content_width: float) -> ParagraphStyle:
    # H446/01 uses italic notes. H446/02 has a narrower 9 pt guidance column.
    return STYLES["guidance_one" if content_width == 268 * mm else "guidance_two"]


def _scheme_page_table(
    items: list[tuple[GeneratedQuestion, int, int]],
    content_width: float,
    shared_case_guidance: tuple[str, ...] | None = None,
) -> Table:
    if shared_case_guidance is None:
        shared_case_guidance = _repeated_guidance_from_items(items)
    rows: list[list[Paragraph]] = []
    item_count = len(items)
    for question, segment, segment_count in items:
        rows.append(
            [
                Paragraph(
                    escape(question.number) + (" continued" if segment > 1 else ""),
                    STYLES["scheme_small"],
                ),
                _scheme_answer(question, segment, segment_count, item_count),
                Paragraph(
                    str(question.marks) if segment == 1 else "",
                    STYLES["scheme_small_centre"],
                ),
                Paragraph(
                    _scheme_guidance(
                        question,
                        segment,
                        segment_count,
                        shared_case_guidance,
                    ),
                    _guidance_style(content_width),
                ),
            ]
        )
    return _build_scheme_table(rows, content_width)


def _scheme_column_widths(content_width: float) -> list[float]:
    # Landscape scheme. Reserve a full column for the examiner guidance
    # and keep the answer measure close to the H446 printed grid.
    paper_one = content_width == 268 * mm
    question_width = (36 if paper_one else 21) * mm
    mark_width = (24 if paper_one else 17) * mm
    guidance_width = (89 if paper_one else 70) * mm
    answer_width = content_width - question_width - mark_width - guidance_width
    return [question_width, answer_width, mark_width, guidance_width]


def _scheme_maximum_body() -> float:
    # Leave space for the landscape frame margins, padding and table header.
    return OCR_MARK_SCHEME_LANDSCAPE_SIZE[1] - 37 * mm - 12 - 8 * mm


def _build_scheme_table(rows: list[list[Paragraph]], content_width: float) -> Table:
    body_height = 148 * mm
    widths = _scheme_column_widths(content_width)
    needed = [
        max(
            cell.wrap(width - 8, body_height)[1] + 7
            for cell, width in zip(row, widths, strict=True)
        )
        for row in rows
    ]
    body_height = max(body_height, sum(needed))
    if body_height > _scheme_maximum_body():
        raise _SchemeOverflow(
            "OCR scheme content needs a content-preserving continuation"
        )
    spare = body_height - sum(needed)
    row_heights = [8 * mm, *(height + spare / len(rows) for height in needed)]
    headings = [
        Paragraph(label, STYLES["scheme_header"])
        for label in ("Question", "Answer", "Mark", "Guidance")
    ]
    table = Table(
        [headings, *rows],
        colWidths=widths,
        rowHeights=row_heights,
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#777777")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7e7e7")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (2, 1), (2, -1), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                # Keep the mark and guidance blocks after the answer baseline
                # even when PDF text coordinates differ by floating-point noise.
                ("TOPPADDING", (2, 1), (-1, -1), 4.1),
                ("BOTTOMPADDING", (2, 1), (-1, -1), 2.9),
                # Align the smaller H446/02 notes after the 11 pt mark.
                ("TOPPADDING", (3, 1), (-1, -1), 4.5),
                ("BOTTOMPADDING", (3, 1), (-1, -1), 2.5),
            ]
        )
    )
    return table


def _scheme_continuation_tables(
    question: GeneratedQuestion,
    segment: int,
    segment_count: int,
    content_width: float,
    shared_guidance: tuple[str, ...],
) -> list[Table]:
    """Split long cells at laid-out line boundaries, not at arbitrary characters."""
    _, answer_width, _, guidance_width = _scheme_column_widths(content_width)
    height = _scheme_maximum_body() - 7
    style = STYLES["scheme_small"]
    answer: Paragraph | None = _scheme_answer(question, segment, segment_count, 1)
    guidance: Paragraph | None = Paragraph(
        _scheme_guidance(question, segment, segment_count, shared_guidance),
        _guidance_style(content_width),
    )

    def take(
        section: Paragraph | None, width: float
    ) -> tuple[Paragraph, Paragraph | None]:
        if section is None:
            return Paragraph("", STYLES["scheme_small"]), None
        style = section.style
        if section.wrap(width, height)[1] <= height:
            return section, None
        # A page footer must never interrupt a condition such as "Allow"
        # and its qualifying evidence. Prefer whole bullets. Only a single
        # oversized paragraph needs ReportLab's line-based fallback.
        if section.text and "<br/>" in section.text:
            bullets = section.text.split("<br/>")
            low, high = 0, len(bullets)
            while low + 1 < high:
                mid = (low + high) // 2
                candidate = Paragraph("<br/>".join(bullets[:mid]), style)
                if candidate.wrap(width, height)[1] <= height:
                    low = mid
                else:
                    high = mid
            if low:
                return (
                    Paragraph("<br/>".join(bullets[:low]), style),
                    Paragraph("<br/>".join(bullets[low:]), style),
                )
        parts = section.split(width, height)
        if len(parts) != 2 or parts[0].wrap(width, height)[1] > height:
            raise _SchemeOverflow("OCR marking guidance cannot be split safely")
        return parts[0], parts[1]

    tables: list[Table] = []
    while answer is not None or guidance is not None:
        if len(tables) >= 16:
            raise _SchemeOverflow(
                "OCR marking guidance exceeds the continuation budget"
            )
        first = segment == 1 and not tables
        answer_page, answer = take(answer, answer_width - 8)
        guidance_page, guidance = take(guidance, guidance_width - 8)
        row = [
            Paragraph(escape(question.number) + ("" if first else " continued"), style),
            answer_page,
            Paragraph(
                str(question.marks) if first else "", STYLES["scheme_small_centre"]
            ),
            guidance_page,
        ]
        tables.append(_build_scheme_table([row], content_width))
    return tables


def _scheme_answer(
    question: GeneratedQuestion,
    segment: int,
    segment_count: int,
    item_count: int,
) -> Paragraph:
    points = _credited_scheme_points(question)
    if question.authoring_context.get("cs_input_contract"):
        # Closed outputs are exhaustive, not illustrative bullets: truncating a
        # trace or conversion can remove the only published final answer.
        selected = _observable_credit_points(question) or points
    elif segment_count > 1:
        chunk_size = max(1, math.ceil(len(points) / segment_count))
        start = (segment - 1) * chunk_size
        selected = points[start : start + chunk_size]
    else:
        # Specific credited features are not an indicative sample: a prose or
        # programming rubric must be as complete as a closed numeric answer.
        selected = _observable_credit_points(question) or points
    conditions = list(
        dict.fromkeys(
            f"{label}: {value}"
            for point in question.structured_mark_scheme
            for label, values in (
                ("Accept", point.alternatives),
                ("Allow", point.allow),
                ("Do not accept", point.do_not_accept),
                ("Ignore", point.ignore),
                ("Depends on", point.depends_on),
            )
            for value in values
        )
    )
    if conditions:
        start = (segment - 1) * len(conditions) // segment_count
        end = segment * len(conditions) // segment_count
        selected = [*selected, *conditions[start:end]]
    prompt = (
        escape(question.prompt)
        if segment == 1
        else "<b>Indicative content continued</b>"
    )
    if item_count > 1 or question.authoring_context.get("cs_input_contract"):
        # The candidate has the full source. A scheme's closed answer must not
        # be squeezed out by repeating that source/question in every row.
        prompt = ""
    bullets = "<br/>".join(f"• {escape(point)}" for point in selected)
    return Paragraph(
        f"{prompt}<br/>{bullets}" if prompt else bullets,
        STYLES["scheme_small"],
    )


def _scheme_guidance(
    question: GeneratedQuestion,
    segment: int,
    segment_count: int,
    shared_case_guidance: tuple[str, ...],
) -> str:
    guidance = [
        _assessment_objective_label(point.text)
        for point in question.structured_mark_scheme
        if point.credit_type == "guidance"
        and not _is_shared_guidance(point.text)
        and point.text not in shared_case_guidance
    ]
    allocation = level_budget_summary(question.structured_mark_scheme)
    if segment == 1 and allocation:
        guidance.append(allocation)
    elif segment == 1 and question.kind in {"short_answer", "analysis", "table"}:
        points = [point for point in question.structured_mark_scheme if point.marks]
        if len(points) == question.marks and all(point.marks == 1 for point in points):
            guidance.append(
                "Award one mark for a correct response."
                if question.marks == 1
                else f"Award one mark per distinct point, up to {question.marks} marks."
            )
            if question.kind == "table":
                guidance.append(
                    "Each entry must describe the component or process in its own row."
                )
            elif question.kind == "analysis":
                guidance.append(
                    "Credit the stated effect only where the response explains how it arises."
                )
            else:
                guidance.append(
                    "Accept an equivalent technical description in the candidate’s own words."
                )
    if segment_count > 1:
        guidance.append(f"Indicative content segment {segment} of {segment_count}.")
    return "<br/>".join(escape(point) for point in guidance)


# Keep credit-bearing content in the answer column, once and in full.
def _credited_scheme_points(question: GeneratedQuestion) -> list[str]:
    points = [
        point.text
        for point in question.structured_mark_scheme
        if point.credit_type != "guidance" and not is_level_budget(point)
    ]
    return points or question.mark_scheme


# Keep a closed answer exhaustive while excluding examiner-only notes.
def _observable_credit_points(question: GeneratedQuestion) -> list[str]:
    observed = question.authoring_context.get("observable_mark_points") or []
    guidance = {
        point.text
        for point in question.structured_mark_scheme
        if point.credit_type == "guidance" or is_level_budget(point)
    }
    return [point for point in observed if point not in guidance]


def _is_shared_guidance(text: str) -> bool:
    value = text.casefold()
    return value.startswith(
        ("marker check:", "do not award the same developed point twice")
    )


# Keep an AO allocation beside its question while defining it once up front.
def _assessment_objective_label(text: str) -> str:
    return text.partition(":")[0] if text.casefold().startswith("ao") else text


# Collect the authoritative AO definitions used by this paper in first-use order.
def _assessment_objective_guidance(paper: GeneratedPaper) -> tuple[str, ...]:
    seen: set[str] = set()
    definitions: list[str] = []
    for section in paper.sections:
        for option in section.options:
            for question in option.questions:
                for point in question.structured_mark_scheme:
                    if (
                        point.credit_type == "guidance"
                        and point.text.casefold().startswith("ao")
                        and point.text not in seen
                    ):
                        seen.add(point.text)
                        definitions.append(point.text)
    return tuple(definitions)


# Move repeated scenario-specific instructions to the scheme introduction.
def _repeated_case_guidance(paper: GeneratedPaper) -> tuple[str, ...]:
    counts: dict[str, int] = {}
    order: list[str] = []
    for section in paper.sections:
        for option in section.options:
            for question in option.questions:
                for point in question.structured_mark_scheme:
                    if (
                        point.credit_type != "guidance"
                        or _is_shared_guidance(point.text)
                        or point.text.casefold().startswith("ao")
                    ):
                        continue
                    if point.text not in counts:
                        order.append(point.text)
                        counts[point.text] = 0
                    counts[point.text] += 1
    return tuple(point for point in order if counts[point] > 1)


# Provide the same compact fallback for direct table-level consumers.
def _repeated_guidance_from_items(
    items: list[tuple[GeneratedQuestion, int, int]],
) -> tuple[str, ...]:
    counts: dict[str, int] = {}
    order: list[str] = []
    for question, _segment, _segment_count in items:
        for point in question.structured_mark_scheme:
            if (
                point.credit_type != "guidance"
                or _is_shared_guidance(point.text)
                or point.text.casefold().startswith("ao")
            ):
                continue
            if point.text not in counts:
                order.append(point.text)
                counts[point.text] = 0
            counts[point.text] += 1
    return tuple(point for point in order if counts[point] > 1)


def _supplementary_marking_pages(count: int) -> list[Flowable]:
    topics = [
        (
            "Applying the mark scheme",
            "Read the whole response before awarding a mark. Match each credited point "
            "to the question set and do not award the same idea twice.",
            "Where a candidate carries an earlier error through consistently, award later "
            "method marks when the reasoning remains technically sound.",
            (
                "Representations",
                "A candidate writes 0x2F when asked for the hexadecimal equivalent of 47. The prefix identifies the base. Accept 2F with or without that prefix. If the task explicitly asks for eight binary digits, the hexadecimal value alone does not meet the stated format.",
            ),
            (
                "Independent marks",
                "An answer explains that cache memory is faster than main memory and so reduces the time spent fetching frequently used data. Credit the property and its consequence separately if the item rewards both. Repeating that the cache is quick does not explain the consequence.",
            ),
        ),
        (
            "Algorithms and program code",
            "Accept equivalent pseudocode, structured English or program code when the "
            "logic is unambiguous and fulfils the stated requirements.",
            "Check boundary conditions, validation, loop termination, data types and the "
            "consistency of identifiers before awarding full technical credit.",
            (
                "Trace tables",
                "A guard tests whether a value is greater than a limit. Test a value equal to the limit before deciding that a candidate’s use of a greater-than-or-equal comparison is interchangeable. On equality the two versions take different branches.",
            ),
            (
                "Equivalent solutions",
                "To total values meeting a condition, a candidate may use a counted loop or iterate directly over the values. Both approaches can receive full credit if they initialise once, test every value, update the accumulator only when required and return the correct result. Check any explicit restriction on the method.",
            ),
        ),
        (
            "Extended responses",
            "Place the response in the level that best describes it as a whole, then use "
            "the quality of technical evidence and judgement to select a mark.",
            "A balanced answer need not give equal space to every view, but its conclusion "
            "must follow from the reasoning and the supplied context.",
            (
                "Application",
                "A claim that more cores will make a system faster is an assertion. A developed response distinguishes independent jobs that can run together from sequential updates that must wait. The candidate may use a queue of incoming records to explain why the distinction matters.",
            ),
            (
                "Evaluation",
                "A recommendation can favour a simpler sequential solution. Credit a justification that weighs coordination costs against the size of the workload. A candidate could compare completion times for identical input and check that both systems produce the same ordered results.",
            ),
        ),
        None,  # The annotations table occupies this page.
        (
            "Levels of response",
            "Start at the highest level and work down until the response meets the "
            "descriptor. Use the response as a whole rather than counting isolated points.",
            "Use technical accuracy, application, development and the quality of the "
            "conclusion to decide where within the selected level the mark should sit.",
            (
                "Selecting a band",
                "Look for a chain of reasoning that connects an accurate technical claim to a consequence for a named user or process. A list of terms may show knowledge. It does not by itself establish the effect of a design choice in the case.",
            ),
            (
                "Choosing a mark",
                "A response at the upper end sustains accurate reasoning across the issue and justifies its conclusion. Where one link is assumed, identify the missing explanation. Judge how much this weakens the response before deciding its position in the band.",
            ),
        ),
        (
            "Quality assurance",
            "Check every part, transferred total and level decision before completing the "
            "script. Apply the same threshold to equivalent answers throughout the cohort.",
            "Where an alternative answer is technically valid, record why it meets the "
            "question demand and award it consistently whenever the same reasoning occurs.",
            (
                "Checking a script",
                "Revisit any answer that continues on an additional page. Match the question number and combine related work before awarding the final mark. If a valid later explanation develops an earlier sentence, assess the two together.",
            ),
            (
                "Transferring marks",
                "Compare the sum of part marks with the maximum for the question. For a trace with a separate final output mark, check that this award was counted once. Record a zero for an attempted response with no credit separately from a missing response.",
            ),
        ),
    ]
    pages: list[Flowable] = []
    for index, topic in enumerate(topics[:count]):
        if index:
            pages.append(PageBreak())
        if topic is None:
            pages.extend(_annotation_conventions_page())
            continue
        title, first, second, *examples = topic
        if index == 1:
            pages.extend(
                [
                    Paragraph(
                        "MARKING INSTRUCTIONS CONTINUED",
                        STYLES["centre_bold"],
                    ),
                    Spacer(1, 4 * mm),
                ]
            )
        pages.extend(
            [
                Paragraph(title, STYLES["heading"]),
                Spacer(1, 5 * mm),
                Paragraph(first, STYLES["body"]),
                Spacer(1, 5 * mm),
                Paragraph(second, STYLES["body"]),
            ]
        )
        for heading, example in examples:
            pages.extend(
                [
                    Spacer(1, 7 * mm),
                    Paragraph(heading, STYLES["heading"]),
                    Spacer(1, 2 * mm),
                    Paragraph(example, STYLES["body"]),
                ]
            )
    return pages


def _annotation_conventions_page() -> list[Flowable]:
    entries = [
        ("Tick", "Correct response", "A distinct technically correct point."),
        ("×", "Incorrect response", "A response that cannot be credited."),
        ("BOD", "Benefit of doubt", "Meaning is clear despite minor imprecision."),
        ("NBOD", "No benefit of doubt", "The response remains ambiguous."),
        (
            "ECF",
            "Error carried forward",
            "Later working follows an earlier error consistently.",
        ),
        ("REP", "Repeated point", "Do not award the same idea twice."),
        ("CON", "Contradiction", "Withhold credit where a valid point is reversed."),
        ("L1", "Level 1", "Limited technical knowledge or development."),
        ("L2", "Level 2", "Sound knowledge with some developed reasoning."),
        ("L3", "Level 3", "Detailed, accurate and well-supported reasoning."),
    ]
    rows: list[list[object]] = [
        [
            Paragraph("Annotation", STYLES["scheme_header"]),
            Paragraph("Meaning", STYLES["scheme_header"]),
            Paragraph("Use", STYLES["scheme_header"]),
        ],
        *[
            [
                Paragraph(code, STYLES["scheme_small_centre"]),
                Paragraph(meaning, STYLES["scheme_small"]),
                Paragraph(use, STYLES["scheme_small"]),
            ]
            for code, meaning, use in entries
        ],
    ]
    table = Table(rows, colWidths=[28 * mm, 68 * mm, 164 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#777777")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7e7e7")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return [
        Paragraph("11. ANNOTATIONS", STYLES["heading"]),
        Spacer(1, 4 * mm),
        table,
    ]


def _question_group_pages(
    paper_id: str,
    paper_code: str,
    option: GeneratedOption,
    *,
    include_section_page: bool,
    display_title: str | None = None,
) -> list[Flowable]:
    title = option.title if display_title is None else display_title
    chunk_sizes = QUESTION_PAGE_CHUNKS[paper_id][option.id.removeprefix("Q")]
    chunks: list[list[GeneratedQuestion]] = []
    cursor = 0
    for size in chunk_sizes:
        chunks.append(option.questions[cursor : cursor + size])
        cursor += size
    if cursor != len(option.questions):
        raise ValueError(f"page allocation does not cover {option.title}")

    result: list[Flowable] = []
    for chunk_index, questions in enumerate(chunks):
        if chunk_index or include_section_page:
            result.append(PageBreak())
        if not questions:
            if (paper_id, option.id.removeprefix("Q")) in BLANK_QUESTION_PAGES:
                result.extend(
                    [
                        ExamPage(
                            ExamPageProfile(
                                board="ocr",
                                code=paper_code,
                                heading="BLANK PAGE",
                                variant="blank",
                                do_not_write=True,
                            ),
                            font=FONT,
                            bold_font=FONT_BOLD,
                            paint_background=False,
                        ),
                    ]
                )
            else:
                is_final_paper_two_page = (
                    paper_id == "paper_2"
                    and option.id == "Q9"
                    and chunk_index == len(chunks) - 1
                )
                result.extend(
                    [
                        Paragraph(
                            f"{escape(title)} answer continued",
                            STYLES["centre_bold"],
                        ),
                        Spacer(1, 4 * mm),
                        AnswerLines(29 if is_final_paper_two_page else 34),
                    ]
                )
                if is_final_paper_two_page:
                    result.extend(
                        [
                            Spacer(1, 5 * mm),
                            Paragraph(
                                "END OF QUESTION PAPER",
                                STYLES["centre_bold"],
                            ),
                        ]
                    )
            continue
        if chunk_index == 0:
            result.extend([_banner(title), Spacer(1, 3 * mm)])
            if include_section_page:
                result.extend(
                    [
                        Paragraph(escape(option.stimulus[0]), STYLES["extract"]),
                        Spacer(1, 3 * mm),
                    ]
                )
                topic_id = questions[0].topic_id
                if topic_id in {
                    "systems-1",
                    "systems-2",
                    "systems-4",
                    "systems-5",
                    "algorithms-2",
                    "algorithms-4",
                    "algorithms-5",
                }:
                    result.extend(
                        [
                            Preformatted(option.stimulus[1], STYLES["code"]),
                            Spacer(1, 2 * mm),
                        ]
                    )
                else:
                    result.extend([_trace_table(option), Spacer(1, 2 * mm)])
                if any(q.kind == "trace" for q in option.questions):
                    result.extend([_trace_table(option), Spacer(1, 2 * mm)])
        else:
            result.extend(
                [
                    Paragraph(f"{escape(title)} continued", STYLES["centre_bold"]),
                    Spacer(1, 4 * mm),
                ]
            )
        for question in questions:
            result.extend(_question_block(question))
    return result


def _question_block(question: GeneratedQuestion) -> list[Flowable]:
    line_count = min(18, question.marks + (5 if question.marks >= 6 else 2))
    # Place marks at the end of the last prompt line, including wrapped prompts.
    header = _question_table(question)
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (1, 0), (1, 0), "BOTTOM"),
                ("BOTTOMPADDING", (1, 0), (1, 0), 2.5),
            ]
        )
    )
    return [
        header,
        Spacer(1, 2 * mm),
        *_response_space(question, line_count),
        Spacer(1, 4 * mm),
    ]


def _response_space(
    question: GeneratedQuestion,
    line_count: int,
) -> list[Flowable]:
    if question.kind == "trace":
        source = SumTrace.model_validate(
            question.authoring_context["cs_input_contract"]
        )
        iterations = len(source.values)
        rows = [["Iteration", "total after iteration"]]
        rows.extend([[str(index), ""] for index in range(1, iterations + 1)])
        table = Table(
            rows,
            colWidths=[35 * mm, 130 * mm],
            rowHeights=[8 * mm, *([7 * mm] * iterations)],
        )
        table.setStyle(_response_table_style())
        return [
            table,
            Spacer(1, 2 * mm),
            Paragraph("Final output: ................................", STYLES["body"]),
        ]
    if question.kind == "table":
        if labels := OCR_TABLE_ROWS.get(question.prompt):
            table = Table(
                [["Feature", "Response"], *[[label, ""] for label in labels]],
                colWidths=[47 * mm, 118 * mm],
                rowHeights=[9 * mm, *([15 * mm] * len(labels))],
            )
            table.setStyle(_response_table_style())
            return [table]
        rows = [["Feature", "First technology", "Second technology"]]
        rows.extend([["", "", ""] for _ in range(4)])
        table = Table(
            rows,
            colWidths=[55 * mm, 55 * mm, 55 * mm],
            rowHeights=[9 * mm, *([11 * mm] * 4)],
        )
        table.setStyle(_response_table_style())
        return [table]
    if question.kind == "diagram":
        table = Table(
            [[""]],
            colWidths=[165 * mm],
            rowHeights=[56 * mm],
            style=TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.55, INK),
                ]
            ),
        )
        return [table]
    if question.kind == "programming":
        row_count = min(12, max(6, question.marks + 3))
        rows = [[str(index), ""] for index in range(1, row_count + 1)]
        table = Table(
            rows,
            colWidths=[12 * mm, 153 * mm],
            rowHeights=[6.5 * mm] * row_count,
        )
        style = [
            ("BOX", (0, 0), (-1, -1), 0.5, INK),
            ("LINEAFTER", (0, 0), (0, -1), 0.45, INK),
            ("ALIGN", (0, 0), (0, -1), "RIGHT"),
            ("FONTNAME", (0, 0), (0, -1), FONT_MONO),
            ("FONTSIZE", (0, 0), (0, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("PADDING", (0, 0), (-1, -1), 2),
        ]
        for row in range(row_count):
            style.append(("LINEBELOW", (1, row), (1, row), 0.35, colors.grey))
        table.setStyle(TableStyle(style))
        return [table]
    return [AnswerLines(line_count)]


def _response_table_style() -> TableStyle:
    return TableStyle(
        [
            ("GRID", (0, 0), (-1, -1), 0.5, INK),
            ("BACKGROUND", (0, 0), (-1, 0), GREY),
            ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (0, 1), (0, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("PADDING", (0, 0), (-1, -1), 3),
        ]
    )


def _trace_table(option: GeneratedOption) -> Table:
    rows = [
        [
            Paragraph(escape(option.chart_title), STYLES["small_bold"]),
            *option.chart_labels,
        ],
        ["Value", *[f"{value:.0f}" for value in option.chart_values]],
    ]
    table = Table(
        rows,
        colWidths=[
            40 * mm,
            *([125 * mm / len(option.chart_values)] * len(option.chart_values)),
        ],
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, INK),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _additional_pages(count: int, paper_code: str) -> list[Flowable]:
    pages: list[Flowable] = []
    for index in range(count):
        pages.extend(
            [
                PageBreak(),
                *_additional_answer_page(
                    paper_code,
                    continuation=index > 0,
                    include_legal_notice=index == count - 1,
                ),
            ]
        )
    return pages


def _additional_answer_page(
    paper_code: str,
    *,
    continuation: bool,
    include_legal_notice: bool,
) -> list[Flowable]:
    final_blank = continuation and include_legal_notice
    return [
        ExamPage(
            ExamPageProfile(
                board="ocr",
                code=paper_code,
                heading=(
                    "BLANK PAGE"
                    if final_blank
                    else ""
                    if continuation
                    else "EXTRA ANSWER SPACE"
                ),
                variant=(
                    "blank"
                    if final_blank
                    else "continuation"
                    if continuation
                    else "additional"
                ),
                legal_notice=include_legal_notice,
                do_not_write=final_blank,
            ),
            font=FONT,
            bold_font=FONT_BOLD,
            paint_background=False,
        )
    ]


def _cover_profile(paper: GeneratedPaper) -> CoverProfile:
    return CoverProfile(
        board="ocr",
        subject="Computer Science",
        code=paper.paper_code,
        paper_title=paper.title,
        duration="2 hours 30 minutes",
        total_marks=paper.total_marks,
        materials=(
            "You may use a ruler (cm/mm).",
            "You may use an HB pencil.",
            "No calculators are permitted.",
        ),
        instructions=(
            "Use black ink. You can use an HB pencil for graphs and diagrams.",
            "Answer all questions.",
            "Write your answers in the spaces provided. If you use extra space at the end, "
            "label each answer with its question number.",
        ),
        information=(
            "The quality of extended responses will be assessed where indicated.",
            "This is independently authored and is not produced or endorsed by OCR.",
        ),
    )


def _document(path: Path, paper: GeneratedPaper, kind: str) -> BaseDocTemplate:
    if kind == "Question paper":
        left_margin = 17.5 * mm
        right_margin = 17.5 * mm
    elif paper.paper_id == "paper_1":
        left_margin = 15 * mm
        right_margin = 14 * mm
    else:
        left_margin = 20 * mm
        right_margin = 17 * mm
    page_size = OCR_MARK_SCHEME_FRONT_SIZE if kind == "Mark scheme" else A4
    doc = BaseDocTemplate(
        str(path),
        pagesize=page_size,
        leftMargin=left_margin,
        rightMargin=right_margin,
        topMargin=19 * mm,
        bottomMargin=18 * mm,
        title=f"{paper.paper_code} {paper.title} — {kind}",
        author="Keldin",
        subject="Independent A-level Computer Science practice material",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body")

    if kind == "Question paper":

        def record_question_end(flowable) -> None:
            if (
                isinstance(flowable, Paragraph)
                and flowable.getPlainText() == "END OF QUESTION PAPER"
            ):
                doc._question_paper_end_page = doc.page

        doc.afterFlowable = record_question_end

    def draw_header(canvas, value) -> None:
        _page_header(canvas, value, paper.paper_code, kind)

    def draw_footer(canvas, value) -> None:
        _page_footer(canvas, value, paper.paper_code, kind)

    chrome_callbacks = {"onPage": draw_header, "onPageEnd": draw_footer}
    templates = [
        PageTemplate(
            id="ocr-cs-practice",
            frames=[frame],
            **chrome_callbacks,
        )
    ]
    if kind == "Mark scheme":
        width, height = OCR_MARK_SCHEME_LANDSCAPE_SIZE
        landscape_frame = Frame(
            left_margin,
            18 * mm,
            width - left_margin - right_margin,
            height - 37 * mm,
            id="mark-scheme-body",
        )
        templates.append(
            PageTemplate(
                id="ocr-cs-mark-scheme-landscape",
                frames=[landscape_frame],
                pagesize=OCR_MARK_SCHEME_LANDSCAPE_SIZE,
                **chrome_callbacks,
            )
        )
        final_width, final_height = OCR_MARK_SCHEME_FINAL_SIZE
        final_frame = Frame(
            left_margin,
            18 * mm,
            final_width - left_margin - right_margin,
            final_height - 37 * mm,
            id="mark-scheme-final-body",
        )
        templates.append(
            PageTemplate(
                id="ocr-cs-mark-scheme-final",
                frames=[final_frame],
                pagesize=OCR_MARK_SCHEME_FINAL_SIZE,
                **chrome_callbacks,
            )
        )
    doc.addPageTemplates(templates)
    return doc


_base = getSampleStyleSheet()
STYLES = {
    "body": ParagraphStyle(
        "body", parent=_base["BodyText"], fontName=FONT, fontSize=11, leading=14
    ),
    "small": ParagraphStyle(
        "small", parent=_base["BodyText"], fontName=FONT, fontSize=9.2, leading=12
    ),
    "small_bold": ParagraphStyle(
        "small-bold",
        parent=_base["BodyText"],
        fontName=FONT_BOLD,
        fontSize=9.2,
        leading=12,
    ),
    "heading": ParagraphStyle(
        "heading", parent=_base["Heading3"], fontName=FONT_BOLD, fontSize=11, leading=14
    ),
    "kicker": ParagraphStyle(
        "kicker", parent=_base["Heading2"], fontName=FONT_BOLD, fontSize=15, leading=18
    ),
    "title": ParagraphStyle(
        "title", parent=_base["Title"], fontName=FONT_BOLD, fontSize=23, leading=27
    ),
    "subtitle": ParagraphStyle(
        "subtitle", parent=_base["Heading2"], fontName=FONT, fontSize=14, leading=18
    ),
    "banner": ParagraphStyle(
        "banner",
        parent=_base["Heading2"],
        fontName=FONT_BOLD,
        fontSize=11,
        leading=14,
        textColor=INK,
        alignment=TA_CENTER,
    ),
    "instruction": ParagraphStyle(
        "instruction",
        parent=_base["BodyText"],
        fontName=FONT_BOLD,
        fontSize=11,
        leading=14,
    ),
    "extract": ParagraphStyle(
        "extract",
        parent=_base["BodyText"],
        fontName=FONT,
        fontSize=9.3,
        leading=12,
        borderWidth=0.4,
        borderColor=colors.grey,
        borderPadding=5,
    ),
    "marks": ParagraphStyle(
        "marks",
        parent=_base["BodyText"],
        fontName=FONT_BOLD,
        fontSize=10.5,
        leading=14,
        alignment=TA_RIGHT,
    ),
    "code": ParagraphStyle(
        "code",
        parent=_base["Code"],
        fontName=FONT_MONO,
        fontSize=8.8,
        leading=11,
        backColor=colors.HexColor("#f4f4f4"),
        borderWidth=0.4,
        borderColor=colors.grey,
        borderPadding=5,
    ),
    "centre": ParagraphStyle(
        "centre",
        parent=_base["BodyText"],
        fontName=FONT,
        fontSize=10.5,
        leading=14,
        alignment=TA_CENTER,
    ),
    "centre_bold": ParagraphStyle(
        "centre-bold",
        parent=_base["Heading3"],
        fontName=FONT_BOLD,
        fontSize=10.5,
        leading=14,
        alignment=TA_CENTER,
    ),
    "scheme_header": ParagraphStyle(
        "scheme-header",
        parent=_base["BodyText"],
        fontName=FONT_BOLD,
        fontSize=11,
        leading=13,
    ),
    "scheme_small": ParagraphStyle(
        "scheme-small",
        parent=_base["BodyText"],
        fontName=FONT,
        fontSize=11,
        leading=13,
    ),
    "guidance_one": ParagraphStyle(
        "guidance-one",
        fontName="ExamSans-Italic",
        fontSize=11,
        leading=13,
    ),
    "guidance_two": ParagraphStyle(
        "guidance-two",
        fontName=FONT,
        fontSize=9,
        leading=11,
    ),
    "scheme_small_centre": ParagraphStyle(
        "scheme-small-centre",
        parent=_base["BodyText"],
        fontName=FONT,
        fontSize=11,
        leading=13,
        alignment=TA_CENTER,
    ),
}
_question_table = OCRQuestionHeaderFactory(
    body_style=STYLES["body"],
    marks_style=STYLES["marks"],
    table_class=Table,
).question_table
_banner = SingleCellPanelFactory(
    paragraph_style=STYLES["banner"],
    width=165 * mm,
    background=colors.white,
    padding=2,
    table_class=Table,
).panel
_box = SingleCellPanelFactory(
    paragraph_style=STYLES["body"],
    width=150 * mm,
    background=colors.HexColor("#f7f7f7"),
    padding=8,
    border_width=0.6,
    border_color=INK,
    table_class=Table,
).panel
