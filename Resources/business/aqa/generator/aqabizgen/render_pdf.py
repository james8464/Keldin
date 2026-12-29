# Render AQA Business papers and marking guidance using the shared PDF components.

from __future__ import annotations

from functools import partial
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepInFrame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from aqabizgen.financials import FinancialPosition, restructuring_printed_rows
from aqabizgen.paper_two_cases import CASE_EVALUATIONS
from aqabizgen.source_figures import (
    BreakEvenFigure,
    chart_values,
    printed_index_chart,
    source_chart_title,
    source_table_rows,
)
from Backend.Core.business_scheme_content import (
    BUSINESS_CASE_SOURCE_REVISION,
    BUSINESS_GRID_REVISIONS,
    BUSINESS_PAPER_THREE_FULL_MARKING,
    BUSINESS_PAPER_TWO_FULL_MARKING,
    BUSINESS_PAPER_TWO_VOLUME,
    business_ao_summary,
    business_level_cells,
    business_printed_credit_lines,
    business_scheme_generation_series,
    is_business_level_line,
    uses_business_paper_two_case_marking,
    uses_business_scheme_policy,
)
from Backend.Core.document_dsl import (
    AQAQuestionHeaderFactory,
    DocumentRole,
    SingleCellPanelFactory,
    aqa_lozenge,
    aqa_mcq_intro,
    aqa_section_intro,
    flowable_question_block,
    independent_practice_page,
    page_sequence,
    renderer_contract,
)
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedPaper,
    GeneratedQuestion,
)
from Backend.Core.exam_cover import (
    CoverProfile,
    aqa_question_cover,
    mark_scheme_cover,
)
from Backend.Core.exam_pages import (
    ExamPage,
    ExamPageProfile,
    aqa_answer_frame,
    draw_aqa_answer_footer,
    draw_aqa_answer_frame,
    draw_aqa_scheme_folio,
    draw_aqa_scheme_header,
    use_standalone_exam_page_template,
)
from Backend.Core.fonts import register_fonts
from Backend.Core.generation_date import formatted_generation_date
from Backend.Core.mark_scheme_front_matter import aqa_front_matter_pages
from Backend.Core.preview_presentation import preview_paragraph
from Backend.Core.reportlab_theme import AQAAnswerLines as AnswerLines
from Backend.Core.reportlab_theme import themed_table_class
from Backend.Core.subjects.selected_response import (
    SelectedResponseContract,
    business_selected_response_printed_table,
)
from Backend.Core.vector_charts import time_series_chart

AQA_A4 = (595.32, 841.92)
PAGE_WIDTH, PAGE_HEIGHT = AQA_A4
INK = colors.HexColor("#161616")
GREY = colors.HexColor("#eeeeee")
FONT = "AQAArial"
FONT_BOLD = "AQAArial-Bold"
register_fonts(FONT, FONT_BOLD)
Table = themed_table_class(Table, FONT)
RENDERER_CONTRACT = renderer_contract(
    "aqa",
    roles=(
        DocumentRole.QUESTION_PAPER,
        DocumentRole.MARK_SCHEME,
        DocumentRole.SOURCE_BOOKLET,
    ),
    vector_components=("accounting-table", "economic-curve", "statistical-chart"),
)


def render_question_paper(paper: GeneratedPaper, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _document(path, paper, "Question paper")
    story: list[Flowable] = aqa_question_cover(_cover_profile(paper), FONT, FONT_BOLD)
    if paper.paper_id == "paper_1":
        story.extend(_paper_one_pages(paper))
    elif paper.paper_id == "paper_2":
        story.extend(_paper_two_pages(paper))
    else:
        story.extend(_paper_three_pages(paper))
    doc.build(
        use_standalone_exam_page_template(story, template="aqa-business-practice-leaf")
    )


def render_source_booklet(paper: GeneratedPaper, path: Path) -> None:
    if paper.paper_id != "paper_3":
        raise ValueError("only AQA Business Paper 3 has a source booklet")
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _document(path, paper, "Source booklet")
    option = paper.sections[0].options[0]
    story: list[Flowable] = [
        Spacer(1, 12 * mm),
        Paragraph(preview_paragraph("A-level Business"), STYLES["kicker"]),
        Paragraph("Independent practice source booklet", STYLES["title"]),
        Paragraph(
            f"{escape(paper.paper_code)} · {escape(paper.title)}", STYLES["subtitle"]
        ),
        Paragraph(formatted_generation_date(), STYLES["subtitle"]),
        Spacer(1, 8 * mm),
        _box(
            "Use these independently written fictional sources for all questions. "
            "This booklet contains no official AQA text or branding."
        ),
    ]
    for index, extract in enumerate(option.stimulus, start=1):
        story.extend(
            [
                PageBreak(),
                _banner(f"Extract {index}"),
                Spacer(1, 5 * mm),
                Paragraph(escape(extract), STYLES["extract"]),
                Spacer(1, 7 * mm),
                _source_table(option, index),
                Spacer(1, 8 * mm),
                _chart(option, offset=index),
                Spacer(1, 6 * mm),
                Paragraph(
                    "Source note: all organisations, quotations, figures and events "
                    "on this page are independently invented for practice.",
                    STYLES["small"],
                ),
            ]
        )
    story.extend(
        [
            PageBreak(),
            Paragraph("Notes", STYLES["centre_bold"]),
            AnswerLines(),
        ]
    )
    doc.build(story)


def render_mark_scheme(
    paper: GeneratedPaper,
    path: Path,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _document(path, paper, "Mark scheme")
    if paper.paper_id == "paper_3" and all(
        question.authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
        in BUSINESS_PAPER_THREE_FULL_MARKING
        for section in paper.sections
        for option in section.options
        for question in option.questions
    ):
        doc.build(_synoptic_mark_scheme(paper))
        return
    case_marking = uses_business_paper_two_case_marking(paper)
    front_matter = (
        _business_case_front_matter_pages(
            heading_style=STYLES["heading"],
            body_style=STYLES["scheme_full"],
        )
        if case_marking
        else aqa_front_matter_pages(
            "business",
            heading_style=STYLES["kicker"],
            body_style=STYLES["body"],
            compact=paper.paper_id == "paper_3" and uses_business_scheme_policy(paper),
        )
    )
    story: list[Flowable] = [
        *mark_scheme_cover(_cover_profile(paper), FONT, FONT_BOLD),
        PageBreak(),
        *front_matter,
    ]
    if paper.paper_id == "paper_1":
        pages = _paper_one_mark_scheme_pages(paper)
        for index, page in enumerate(pages):
            story.extend(page)
            if index < len(pages) - 1:
                story.append(PageBreak())
        doc.build(story)
    else:
        questions = [
            question
            for section in paper.sections
            for option in section.options
            for question in option.questions
        ]
        if case_marking:
            for question in questions:
                story.extend(_scheme_block(question))
                story.append(PageBreak())
        else:
            for section in paper.sections:
                story.extend([_banner(f"Section {section.id}"), Spacer(1, 4 * mm)])
                for option in section.options:
                    for question in option.questions:
                        story.extend(_scheme_block(question))
                # A trailing spacer can spill alone onto a page before this break.
                if isinstance(story[-1], Spacer) and uses_business_scheme_policy(paper):
                    story.pop()
                story.append(PageBreak())
        story.pop()
        if case_marking:
            continuation_questions = [
                question
                for question in questions
                if question.command_word == "Evaluate"
            ]
        else:
            continuation_count = {"paper_2": 5, "paper_3": 3}[paper.paper_id]
            continuation_questions = sorted(
                (question for question in questions if question.marks >= 9),
                key=lambda question: (-question.marks, question.number),
            )[:continuation_count]
        for question in continuation_questions:
            story.extend(
                [
                    PageBreak(),
                    *_assessment_route_page(
                        question,
                        f"Question {question.number} application and judgement",
                    ),
                ]
            )
        story.extend(
            [
                PageBreak(),
                *_assessment_objectives_page(paper, questions),
                PageBreak(),
                *_independent_practice_page(),
            ]
        )
        doc.build(story)


def _business_case_front_matter_pages(
    *, heading_style, body_style, synoptic: bool = False
) -> list[Flowable]:
    """Give markers a practical checklist before the question-specific credit."""

    def text_rows(*rows: str) -> list[Paragraph]:
        return [Paragraph(row, body_style) for row in rows]

    def practice(title, introduction, rows, extra) -> list[Flowable]:
        table = Table(
            [["Check", "How to apply it"], *[text_rows(*row) for row in rows]],
            colWidths=[43 * mm, 124 * mm],
        )
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#161616")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("FONTNAME", (0, 0), (-1, 0), heading_style.fontName),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        return [
            Paragraph(title, heading_style),
            *text_rows(introduction),
            Spacer(1, 5 * mm),
            table,
            Spacer(1, 5 * mm),
            *text_rows(*extra),
            PageBreak(),
        ]

    guides = [
        *practice(
            "General marking guidance",
            "Read each answer in full before making a decision. Award credit for the knowledge, application and reasoning the candidate has shown. Use the marking entry for the precise question and record marks independently across the paper.",
            [
                (
                    "Credit a valid alternative",
                    "Accept a different explanation, example or calculation if it addresses the same requirement. The indicative points describe ways to earn credit. An unexpected approach should be checked against the task and its evidence.",
                ),
                (
                    "Use the whole response",
                    "A later sentence may explain the relevance of an earlier example. Read those parts together if the connection is clear. Credit the demonstrated reasoning once wherever it appears.",
                ),
                (
                    "Check the case",
                    "A named company alone is not application. Check that the selected fact, constraint or relationship has a role in the explanation. Candidates can paraphrase an extract or use an equivalent description.",
                ),
                (
                    "Separate questions",
                    "Do not move credit between questions because a topic is similar. Apply each question’s own case, command word and allocation. Give an unanswered item zero.",
                ),
                (
                    "Record the mark",
                    "Check the question number and the available marks before recording the award. Recheck any calculation of the total after marking all sections.",
                ),
            ],
            (
                "If a candidate offers two versions of an argument, assess the reasoning they have actually supported. Treat a repeated point as one contribution, even if it is worded differently in the second version.",
            ),
        ),
        *practice(
            "Selecting a level of response",
            "For an item assessed by levels, use its printed descriptors to place the response. The levels reflect how well the knowledge, contextual application, causal reasoning and, where required, judgement work together.",
            [
                (
                    "Identify the demand",
                    "Start with what the command asks the candidate to do. An analysis explains how an effect arises. An evaluation also weighs the arguments and uses evidence to reach a supported conclusion.",
                ),
                (
                    "Use the best-fit descriptor",
                    "Compare the response with the descriptors as a whole. A strong point in one paragraph can sit alongside limited reasoning elsewhere. Use the level that best represents the complete answer.",
                ),
                (
                    "Choose a mark within the level",
                    "Place sustained, accurate and contextual reasoning nearer the top of the selected range. Place narrower or less consistent work lower within the range.",
                ),
                (
                    "Assess causal reasoning",
                    "Look for the intermediate effect between the decision and the outcome. A claim that something improves performance needs a reason explaining what changes, for whom and under which condition.",
                ),
                (
                    "Assess supported judgement",
                    "Credit a conclusion that follows from the case and the answer. Compare the relative size, likelihood or timing of the competing effects where these matter to the decision.",
                ),
            ],
            (
                "A candidate may reach a different decision from the example. Use the strength and relevance of the arguments to assess the judgement. Conditions qualify a conclusion when they explain what would change it.",
            ),
        ),
    ]
    if synoptic:
        return guides
    return [
        *guides,
        *practice(
            "Marking checks by task type",
            "Use the appropriate check before awarding the final mark for each item. Apply the individual tariff and the evidence named in the question.",
            [
                (
                    "Calculations",
                    "Check the input series, the years or dates and the operation. Where the scheme awards separate method credit, check the candidate’s method even if the final figure is wrong.",
                ),
                (
                    "Percentage change",
                    "The difference between two index values is an index-point change. Dividing by the initial index and converting to a percentage gives percentage change. Check precision and direction against the question.",
                ),
                (
                    "Short explanations",
                    "Check whether the business concept is used accurately and the case fact is explained. A quoted figure or a copied sentence alone does not establish a causal link.",
                ),
                (
                    "Analysis",
                    "Look for a chain from the stated decision through an intermediate effect to the named outcome. Distinguish a supported conditional effect from a claim that the outcome is certain.",
                ),
                (
                    "Evaluation",
                    "Check that the judgement addresses the proposition in the question. An argument can depend on a constraint, implementation cost or missing fact if the candidate explains why it changes the choice.",
                ),
            ],
            (
                "Before completing the script, check that each item’s method rules, level descriptors and maximum mark have been applied. Use the assessment-objective grid to check the totals.",
            ),
        ),
    ]


def _synoptic_mark_scheme(paper: GeneratedPaper) -> list[Flowable]:
    questions = paper.sections[0].options[0].questions
    story: list[Flowable] = [
        *mark_scheme_cover(_cover_profile(paper), FONT, FONT_BOLD),
        PageBreak(),
        *_business_case_front_matter_pages(
            heading_style=STYLES["heading"],
            body_style=STYLES["scheme_full"],
            synoptic=True,
        ),
        *_assessment_objectives_page(
            paper, questions, heading="Assessment objectives by question"
        ),
        Spacer(1, 5 * mm),
        Paragraph("Independent practice material", STYLES["heading"]),
        Paragraph(
            "Created by Keldin for private revision. This mark scheme is not produced, "
            "endorsed or approved by AQA. Use the source booklet supplied with this paper.",
            STYLES["scheme_full"],
        ),
    ]
    for question in questions:
        credit = business_printed_credit_lines(question)
        story.append(PageBreak())
        if question.command_word == "Evaluate":
            last_band = max(
                i for i, line in enumerate(credit) if is_business_level_line(line)
            )
            story.extend(_scheme_block(question, credit=credit[: last_band + 1]))
            story.append(PageBreak())
            credit = credit[last_band + 1 :]
        story.extend(_scheme_block(question, credit=credit))
    return story


def _paper_one_mark_scheme_pages(paper: GeneratedPaper) -> list[list[Flowable]]:
    multiple_choice, section_b, section_c, section_d = paper.sections
    mcq_questions = [option.questions[0] for option in multiple_choice.options]
    question_16, question_17, question_18, question_19, question_20 = section_b.options[
        0
    ].questions
    question_21, question_22 = [option.questions[0] for option in section_c.options]
    question_23, question_24 = [option.questions[0] for option in section_d.options]
    question_24_continuation = _twenty_five_mark_continuation(
        question_24,
        "Question 24 marking guidance",
    )
    question_24_evaluation = _assessment_route_page(
        question_24,
        "Question 24 evaluation and judgement",
    )
    question_24_evaluation.extend(
        [
            Spacer(1, 14 * mm),
            Paragraph("Independent practice material", STYLES["small"]),
            Paragraph(
                "Created by Keldin for private revision. This mark scheme is not "
                "produced, endorsed or approved by AQA or any examination board.",
                STYLES["small"],
            ),
        ]
    )
    return [
        _objective_test_answers(mcq_questions),
        [
            Paragraph("Section B", STYLES["kicker"]),
            Spacer(1, 4 * mm),
            _financial_position_extract(section_b.options[0]),
            Spacer(1, 5 * mm),
            *_question_block(question_16),
        ],
        _calculation_marking_page(
            question_16,
            include_question=False,
        ),
        _calculation_marking_page(
            question_17,
            include_question=True,
        ),
        [
            _restructuring_table(section_b.options[0]),
            Spacer(1, 5 * mm),
            *_question_block(question_18),
            *_nine_mark_levels(question_18),
        ],
        _indicative_content_page(question_18, "Question 18 marking guidance"),
        [
            *_question_block(question_19),
            *_nine_mark_levels(question_19),
        ],
        _indicative_content_page(question_19, "Question 19 marking guidance"),
        [
            *_question_block(question_20),
            *_nine_mark_levels(question_20),
            Spacer(1, 5 * mm),
            *_indicative_points(question_20),
        ],
        [
            Paragraph("Section C", STYLES["kicker"]),
            Spacer(1, 4 * mm),
            *_question_block(question_21),
            *_twenty_five_mark_levels(question_21, high_levels=True),
        ],
        _twenty_five_mark_continuation(question_21, "Lower-level descriptors"),
        _assessment_route_page(question_21, "Question 21 assessment map"),
        [
            *_question_block(question_22),
            *_twenty_five_mark_levels(question_22, high_levels=True),
        ],
        _twenty_five_mark_continuation(question_22, "Question 22 marking guidance"),
        [
            Paragraph("Section D", STYLES["kicker"]),
            Spacer(1, 4 * mm),
            *_question_block(question_23),
            *_twenty_five_mark_levels(question_23, high_levels=True),
        ],
        _twenty_five_mark_continuation(question_23, "Question 23 marking guidance"),
        [
            *_question_block(question_24),
            *_twenty_five_mark_levels(question_24, high_levels=True),
        ],
        question_24_continuation,
        question_24_evaluation,
    ]


def _objective_test_answers(
    questions: list[GeneratedQuestion],
) -> list[Flowable]:
    rows: list[list[object]] = [["Question number", "Answer"]]
    for question in questions:
        choice_index = question.correct_choice or 0
        rows.append(
            [
                question.number,
                f"{'ABCD'[choice_index]}  {question.choices[choice_index]}",
            ]
        )
    table = Table(rows, colWidths=[35 * mm, 132 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.45, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("FONT", (0, 0), (-1, 0), FONT_BOLD),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [
        Paragraph("Section A", STYLES["kicker"]),
        Paragraph("Objective Test Answers", STYLES["heading"]),
        Spacer(1, 4 * mm),
        table,
        Spacer(1, 4 * mm),
        Paragraph("Total for this section: 15 marks", STYLES["answer"]),
    ]


def _calculation_marking_page(
    question: GeneratedQuestion,
    *,
    include_question: bool,
) -> list[Flowable]:
    credited_points = [
        point for point in question.structured_mark_scheme if point.marks
    ]
    answer = credited_points[-1].text.replace("Answer:", "Answer =")
    result: list[Flowable] = []
    if include_question:
        result.extend(_question_block(question))
    result.extend(
        [
            Paragraph(business_ao_summary(question), STYLES["small"]),
            Spacer(1, 5 * mm),
            Paragraph(
                f"{escape(answer)} ({question.marks} marks)",
                STYLES["body"],
            ),
            Spacer(1, 5 * mm),
            Paragraph("Broken down as follows:", STYLES["body"]),
            Spacer(1, 4 * mm),
        ]
    )
    for point in credited_points[:-1]:
        mark_label = "mark" if point.marks == 1 else "marks"
        result.extend(
            [
                Paragraph(
                    f"Award {point.marks} {mark_label}: {escape(point.text)}",
                    STYLES["body"],
                ),
                Spacer(1, 4 * mm),
            ]
        )
    result.extend(
        [
            Paragraph(
                "Award the final mark for the correct answer. Accept a "
                "consistently rounded equivalent with the correct unit or ratio "
                "notation.",
                STYLES["body"],
            ),
            Spacer(1, 5 * mm),
            Paragraph(
                "NB. Own figure rule applies where the method is valid but an "
                "arithmetic error is carried through. If there is no creditworthy "
                "calculation, award up to 1 mark for the correct formula.",
                STYLES["body"],
            ),
        ]
    )
    return result


def _nine_mark_levels(question: GeneratedQuestion) -> list[Flowable]:
    rows = [
        ["Level", "Descriptor", "Marks"],
        [
            "3",
            Paragraph(
                "Developed analysis uses accurate knowledge and relevant application "
                "to form a coherent chain of reasoning.",
                STYLES["small"],
            ),
            "7–9",
        ],
        [
            "2",
            Paragraph(
                "Some relevant application and linked analysis, although development "
                "or focus is uneven.",
                STYLES["small"],
            ),
            "4–6",
        ],
        [
            "1",
            Paragraph(
                "Limited knowledge or application with isolated analytical links.",
                STYLES["small"],
            ),
            "1–3",
        ],
        ["0", "No creditworthy material.", "0"],
    ]
    table = Table(
        rows,
        colWidths=[18 * mm, 129 * mm, 20 * mm],
        rowHeights=[9 * mm, 22 * mm, 22 * mm, 22 * mm, 10 * mm],
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.45, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("FONT", (0, 0), (-1, 0), FONT_BOLD),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 1), (0, -1), "CENTER"),
                ("ALIGN", (2, 1), (2, -1), "CENTER"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [
        Paragraph(business_ao_summary(question), STYLES["small"]),
        Spacer(1, 4 * mm),
        table,
    ]


def _twenty_five_mark_levels(
    question: GeneratedQuestion,
    *,
    high_levels: bool,
) -> list[Flowable]:
    levels = (
        [
            (
                "5",
                "Excellent analysis and sustained, balanced evaluation with a fully supported judgement.",
                "21–25",
            ),
            (
                "4",
                "Good developed analysis and relevant evaluation with a supported judgement.",
                "16–20",
            ),
            (
                "3",
                "Sound analysis and some evaluation, with uneven context or balance.",
                "11–15",
            ),
        ]
        if high_levels
        else [
            ("2", "Limited analytical chains and weak or generic evaluation.", "6–10"),
            ("1", "Isolated relevant points or unsupported assertions.", "1–5"),
            ("0", "No creditworthy material.", "0"),
        ]
    )
    rows: list[list[object]] = [["Level", "Descriptor", "Marks"]]
    rows.extend(
        [
            [level, Paragraph(descriptor, STYLES["small"]), marks]
            for level, descriptor, marks in levels
        ]
    )
    descriptor_heights = (
        [9 * mm, 30 * mm, 30 * mm, 30 * mm]
        if high_levels
        else [9 * mm, 30 * mm, 30 * mm, 18 * mm]
    )
    table = Table(
        rows,
        colWidths=[18 * mm, 129 * mm, 20 * mm],
        rowHeights=descriptor_heights,
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.45, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("FONT", (0, 0), (-1, 0), FONT_BOLD),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 1), (0, -1), "CENTER"),
                ("ALIGN", (2, 1), (2, -1), "CENTER"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return [
        Paragraph(business_ao_summary(question), STYLES["small"]),
        Spacer(1, 4 * mm),
        table,
    ]


def _indicative_points(
    question: GeneratedQuestion,
    *,
    limit: int = 6,
) -> list[Flowable]:
    points = question.authoring_context.get("observable_mark_points")
    if not isinstance(points, list) or not all(
        isinstance(point, str) for point in points
    ):
        points = question.mark_scheme
    return [Paragraph(f"• {escape(point)}", STYLES["body"]) for point in points[:limit]]


def _indicative_content_page(
    question: GeneratedQuestion,
    heading: str,
) -> list[Flowable]:
    return [
        Paragraph(escape(heading), STYLES["heading"]),
        Spacer(1, 4 * mm),
        Paragraph(
            "The demands of this question are to apply accurate business knowledge, "
            "develop connected reasoning and answer the precise issue set.",
            STYLES["body"],
        ),
        Spacer(1, 5 * mm),
        *_indicative_points(question, limit=10),
    ]


def _assessment_route_page(
    question: GeneratedQuestion,
    heading: str,
) -> list[Flowable]:
    context = question.authoring_context.get("task_context")
    if (
        question.authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
        == BUSINESS_PAPER_TWO_VOLUME
        and (case := CASE_EVALUATIONS.get(question.number)) is not None
    ):
        context = {
            f"Extract {case.extract}": case.facts,
            "judgement_check": case.judgement_check,
        }
    rows: list[list[object]] = [["Assessment feature", "Question-specific evidence"]]
    if isinstance(context, dict):
        rows.extend(
            [
                [
                    str(key).replace("_", " ").title(),
                    Paragraph(escape(str(value)), STYLES["scheme_small"]),
                ]
                for key, value in context.items()
            ]
        )
    rows.extend(
        [
            [
                "Assessment objectives",
                ", ".join(
                    f"{objective}: {marks}"
                    for objective, marks in question.assessment_objectives.items()
                    if marks
                ),
            ],
            ["Printed marks", str(question.marks)],
            ["Expected working time", f"{question.expected_minutes:g} minutes"],
        ]
    )
    table = Table(rows, colWidths=[51 * mm, 116 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [
        Paragraph(escape(heading), STYLES["heading"]),
        Spacer(1, 4 * mm),
        Paragraph(escape(question.prompt), STYLES["body"]),
        Spacer(1, 5 * mm),
        table,
        Spacer(1, 5 * mm),
        Paragraph(
            "Use this map to check that the awarded level reflects the complete "
            "question-specific case and mark allocation. The indicative credit appears "
            "once in the preceding marking entry.",
            STYLES["small"],
        ),
    ]


def _twenty_five_mark_continuation(
    question: GeneratedQuestion,
    heading: str,
) -> list[Flowable]:
    return [
        Paragraph(escape(heading), STYLES["heading"]),
        Spacer(1, 4 * mm),
        *_twenty_five_mark_levels(question, high_levels=False),
        Spacer(1, 6 * mm),
        *_indicative_points(question, limit=8),
    ]


def _assessment_objectives_page(
    paper: GeneratedPaper,
    questions: list[GeneratedQuestion],
    *,
    heading: str = "Assessment objectives grid",
) -> list[Flowable]:
    rows = [["Question", "Marks", "Assessment focus"]]
    for question in questions:
        focus = ", ".join(
            f"{objective}: {marks}"
            for objective, marks in question.assessment_objectives.items()
            if marks
        )
        rows.append([question.number, str(question.marks), focus])
    table = Table(rows, colWidths=[38 * mm, 25 * mm, 104 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [
        Paragraph(escape(heading), STYLES["heading"]),
        Spacer(1, 4 * mm),
        table,
        Spacer(1, 5 * mm),
        Paragraph(
            f"The candidate paper maximum is {paper.total_marks}. Verify the question "
            "subtotals and the selected level before recording the final mark.",
            STYLES["body"],
        ),
    ]


def _paper_one_pages(paper: GeneratedPaper) -> list[Flowable]:
    mcq, section_b, section_c, section_d = paper.sections
    pages: list[list[Flowable]] = []
    mcq_ranges = [(0, 2), (2, 5), (5, 6), (6, 8), (8, 10), (10, 12), (12, 14), (14, 15)]
    for start, stop in mcq_ranges:
        content: list[Flowable] = []
        if start == 0:
            content.extend(aqa_mcq_intro(mcq, INK))
        for option in mcq.options[start:stop]:
            question = option.questions[0]
            content.append(
                _question_headers.multiple_choice(question, _mcq_context(question))
            )
        pages.append(content)
    case = section_b.options[0]
    question_16, question_17, question_18, question_19, question_20 = case.questions
    pages.extend(
        [
            [
                *_intro(section_b),
                Paragraph(
                    "Questions 16 and 17 are based on the data below.",
                    STYLES["body"],
                ),
                Spacer(1, 3 * mm),
                _financial_position_extract(case),
                Spacer(1, 4 * mm),
                *_question_block(question_16),
                Paragraph("Answer", STYLES["small"]),
                AnswerLines(1),
                Paragraph("Working", STYLES["small"]),
                AnswerLines(7),
            ],
            [
                *_question_block(question_17),
                Spacer(1, 4 * mm),
                Paragraph("Answer", STYLES["small"]),
                AnswerLines(2),
                Paragraph("Working", STYLES["small"]),
                AnswerLines(7),
                Spacer(1, 16 * mm),
                Paragraph("Turn over for the next question", STYLES["centre_bold"]),
            ],
            [
                _restructuring_table(case),
                Spacer(1, 5 * mm),
                *_question_block(question_18),
                AnswerLines(),
            ],
            [
                Paragraph("Extra space", STYLES["small"]),
                AnswerLines(24),
                Spacer(1, 8 * mm),
                Paragraph("Turn over for the next question", STYLES["centre_bold"]),
            ],
            [*_question_block(question_19), AnswerLines()],
            [*_question_block(question_20), AnswerLines()],
            [*_intro(section_c), *_choice_prompts(section_c)],
        ]
    )
    pages.extend([[AnswerLines()] for _ in range(5)])
    pages.append([*_intro(section_d), *_choice_prompts(section_d)])
    pages.extend([[AnswerLines()] for _ in range(4)])
    pages.append([AnswerLines(reserve=90)])
    pages.extend(
        [
            _no_questions_page(paper_code=paper.paper_code),
            _additional_answer_page(paper.paper_code),
            _additional_answer_page(paper.paper_code),
            _additional_answer_page(paper.paper_code),
            _no_questions_page(paper_code=paper.paper_code, include_legal_notice=True),
        ]
    )
    assert len(pages) == 31
    return _page_sequence(pages)


def _case_instructions(*lines: str) -> list[Flowable]:
    height = 24 * len(lines) + 7
    heading = Drawing(486, height)
    for index, text in enumerate(lines):
        heading.add(
            String(
                243,
                height - 14 - index * 24,
                text,
                fontName=FONT,
                fontSize=11,
                textAnchor="middle",
                fillColor=INK,
            )
        )
    heading.add(Line(-6, 0, 492, 0, strokeWidth=0.5, strokeColor=INK))
    return [heading, Spacer(1, 12)]


def _case_reading_page(
    option: GeneratedOption, number: str, *, first: bool
) -> list[Flowable]:
    # Keep the three numbered extracts together, including for longer live cases.
    intro = (
        _case_instructions("Answer all questions in the spaces provided.")
        if first
        else []
    )
    indent = 46.9 if first else 68.5
    body = [
        Paragraph(
            "Read the case study and answer the questions that follow.", STYLES["body"]
        ),
        Spacer(1, 10),
        Paragraph(escape(option.title), STYLES["centre_bold"]),
    ]
    for extract in option.stimulus:
        body.extend([Spacer(1, 12), Paragraph(escape(extract), STYLES["body"])])
    return [
        *intro,
        Table(
            [
                [
                    _question_headers.question_reference(number),
                    KeepInFrame(486 - indent, 638 if first else 680, body),
                ]
            ],
            colWidths=[indent, 486 - indent],
            hAlign="LEFT",
            style=TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            ),
        ),
    ]


def _paper_two_pages(paper: GeneratedPaper) -> list[Flowable]:
    case_lines = partial(AnswerLines, gutter=68.5)
    case_marking = uses_business_paper_two_case_marking(paper)
    pages: list[list[Flowable]] = []
    for section_index, section in enumerate(paper.sections):
        option = section.options[0]
        questions = option.questions
        pages.extend(
            [
                _case_reading_page(option, section.id, first=section_index == 0),
                [
                    _paper_two_grouped_bar_chart(option)
                    if section_index == 0
                    else _chart(option),
                    Spacer(1, 16),
                    _question_headers.prompt_with_tariff(questions[0], indent=68.5),
                    *(
                        [
                            case_lines(10),
                            Spacer(1, 12),
                            _question_headers.prompt_with_tariff(
                                questions[1], indent=68.5
                            ),
                        ]
                        if len(questions) == 4
                        else []
                    ),
                    case_lines(),
                ],
            ]
        )
        # The final two prompts are always the analysis and evaluation tasks.
        for question in questions[-2:]:
            pages.append(
                [
                    _question_headers.prompt_with_tariff(question, indent=68.5),
                    case_lines(),
                ]
            )
        continuation = (3, 1, 2)[section_index]
        for index in range(continuation):
            heading = [Paragraph("Extra space", STYLES["body"])] if index == 0 else []
            last = (
                section_index == len(paper.sections) - 1 and index == continuation - 1
            )
            pages.append([*heading, case_lines(reserve=90 if last else 0)])
        if section_index < 2:
            pages.append(
                _no_questions_page(
                    paper_code=paper.paper_code,
                    direction="Turn over for the next question"
                    if case_marking
                    else None,
                    turn_over=case_marking,
                )
            )
    pages.append(
        _no_questions_page(
            paper_code=paper.paper_code,
            direction="Additional answer space is on the next two pages"
            if case_marking
            else None,
        )
    )
    pages.extend([_additional_answer_page(paper.paper_code) for _ in range(2)])
    assert len(pages) == 23
    return _page_sequence(pages)


def _paper_three_pages(paper: GeneratedPaper) -> list[Flowable]:
    option = paper.sections[0].options[0]
    # Question starts on 7132/3 are pages 2, 5, 8, 11, 14 and 18.
    allocations = (3, 3, 3, 3, 4, 7)
    pages: list[list[Flowable]] = []
    for question, allocation in zip(option.questions, allocations, strict=True):
        intro = (
            []
            if pages
            else _case_instructions(
                "Answer all questions.",
                "Read the case study in the separate source booklet.",
            )
        )
        pages.append(
            [
                *intro,
                _question_headers.prompt_with_tariff(question, indent=46.9),
                AnswerLines(),
            ]
        )
        pages.append(
            [Spacer(1, 24), Paragraph("Extra space", STYLES["body"]), AnswerLines()]
        )
        pages.extend([[AnswerLines()] for _ in range(allocation - 2)])
    pages[-1] = [AnswerLines(reserve=90)]
    pages.append(_no_questions_page(paper_code=paper.paper_code))
    pages.extend([_additional_answer_page(paper.paper_code) for _ in range(3)])
    assert len(pages) == 27
    return _page_sequence(pages)


def _choice_prompts(section) -> list[Flowable]:
    option_numbers = [option.questions[0].number for option in section.options]
    result: list[Flowable] = [
        Paragraph(
            "Shade the lozenge below to indicate which optional question you have answered.",
            STYLES["body"],
        ),
        Spacer(1, 3 * mm),
        Table(
            [
                [
                    Paragraph(
                        f"<b>Question {option_numbers[0]}</b>",
                        STYLES["body"],
                    ),
                    _lozenge(),
                    Spacer(1, 10 * mm),
                    Paragraph(
                        f"<b>Question {option_numbers[1]}</b>",
                        STYLES["body"],
                    ),
                    _lozenge(),
                ],
            ],
            colWidths=[40 * mm, 18 * mm, 14 * mm, 40 * mm, 18 * mm],
            style=TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("PADDING", (0, 0), (-1, -1), 2),
                ]
            ),
        ),
        Spacer(1, 5 * mm),
    ]
    for index, option in enumerate(section.options):
        if index:
            result.extend(
                [
                    Spacer(1, 7 * mm),
                    Paragraph("OR", STYLES["centre_bold"]),
                    Spacer(1, 7 * mm),
                ]
            )
        result.extend(_question_block(option.questions[0]))
    return result


def _financial_position_extract(option: GeneratedOption) -> Table:
    financials = FinancialPosition.from_chart_values(option.chart_values)
    table = Table(
        financials.printed_rows(option.title),
        colWidths=[50 * mm, 21 * mm, 21 * mm],
        rowHeights=[9 * mm, *([8 * mm] * 12)],
        style=TableStyle(
            [
                ("SPAN", (0, 0), (-1, 0)),
                ("FONT", (0, 0), (-1, 1), FONT_BOLD),
                ("ALIGN", (0, 0), (-1, 1), "CENTER"),
                ("ALIGN", (1, 2), (-1, -1), "RIGHT"),
                ("BOX", (1, 1), (-1, 1), 0.5, INK),
                ("GRID", (0, 2), (-1, -1), 0.5, INK),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        ),
    )
    table.hAlign = "CENTER"
    return table


def _restructuring_table(option: GeneratedOption) -> Table:
    table = Table(
        restructuring_printed_rows(option.chart_values),
        colWidths=[72 * mm, 40 * mm, 40 * mm],
        rowHeights=[10 * mm] * 4,
        style=TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, INK),
                ("FONT", (0, 0), (-1, 0), FONT_BOLD),
                ("ALIGN", (1, 1), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        ),
    )
    table.hAlign = "CENTER"
    return table


def _mcq_context(question: GeneratedQuestion) -> list[Flowable]:
    number = int(
        "".join(character for character in question.number if character.isdigit())
    )
    raw_contract = question.authoring_context.get("selected_response_contract")
    if not isinstance(raw_contract, dict):
        return []
    contract = SelectedResponseContract.model_validate(raw_contract)
    if number == 6:
        return [_break_even_diagram(contract), Spacer(1, 3 * mm)]
    rows = business_selected_response_printed_table(number, contract)
    if not rows:
        return []
    column_widths = {
        7: (72, 28),
        10: (48, 35, 35),
        12: (70, 58),
        13: (70, 30, 30),
    }
    return [
        _compact_data_table(rows, [width * mm for width in column_widths[number]]),
        Spacer(1, 3 * mm),
    ]


def _compact_data_table(rows: list[list[str]], widths: list[float]) -> Table:
    table = Table(rows, colWidths=widths, rowHeights=[7 * mm] * len(rows))
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.45, INK),
                ("FONT", (0, 0), (-1, 0), FONT_BOLD),
                ("ALIGN", (1, 1), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    table.hAlign = "CENTER"
    return table


def _break_even_diagram(contract: SelectedResponseContract) -> Drawing:
    drawing = Drawing(155 * mm, 62 * mm)
    x0, y0, width, height = 75, 25, 330, 120
    figure = BreakEvenFigure.from_contract(contract)
    labels = [
        String(
            x0,
            y0 + height + 18,
            "Figure 1: change in the break-even point",
            fontName=FONT_BOLD,
            fontSize=9,
        ),
        String(x0 - 50, y0 + height - 4, "Costs /", fontName=FONT, fontSize=8),
        String(x0 - 50, y0 + height - 14, "revenue", fontName=FONT, fontSize=8),
        String(x0 + width - 30, y0 - 18, "Output", fontName=FONT, fontSize=8),
    ]

    def point(output: float, amount: float) -> tuple[float, float]:
        return (
            x0 + width * output / figure.maximum_output,
            y0 + height * amount / figure.maximum_value,
        )

    def add_line(start_amount: float, rate: float, label: str) -> None:
        start = point(0, start_amount)
        end = point(figure.maximum_output, start_amount + rate * figure.maximum_output)
        drawing.add(Line(*start, *end, strokeColor=INK))
        labels.append(String(end[0] + 3, end[1] - 2, label, fontName=FONT, fontSize=7))

    drawing.add(Line(x0, y0, x0, y0 + height, strokeColor=INK))
    drawing.add(Line(x0, y0, x0 + width, y0, strokeColor=INK))
    for label, start, rate in figure.lines:
        add_line(start, rate, label)
    for label, output, amount in figure.intersections:
        x, y = point(output, amount)
        labels.append(String(x + 4, y + 4, label, fontName=FONT_BOLD, fontSize=8))
    for label in sorted(labels, key=lambda text: (-text.y, text.x)):
        drawing.add(label)
    return drawing


def _no_questions_page(
    *,
    paper_code: str = "7132",
    include_legal_notice: bool = False,
    direction: str | None = None,
    turn_over: bool = False,
) -> list[Flowable]:
    return [
        ExamPage(
            ExamPageProfile(
                board="aqa",
                code=paper_code,
                heading=direction or "There are no questions printed on this page",
                variant="blank",
                legal_notice=include_legal_notice,
                do_not_write=True,
                turn_over=turn_over,
                gutter_warning=direction is not None,
            ),
            font=FONT,
            bold_font=FONT_BOLD,
            paint_background=False,
        )
    ]


def _additional_answer_page(paper_code: str) -> list[Flowable]:
    return [
        ExamPage(
            ExamPageProfile(
                board="aqa",
                code=paper_code,
                heading="Additional page, if required",
                variant="additional",
            ),
            font=FONT,
            bold_font=FONT_BOLD,
            paint_background=False,
        )
    ]


def _case_marking_table(question: GeneratedQuestion, credit: list[str]) -> Table:
    """Keep the tariff and its question together, ruling only the level descriptors."""
    style = STYLES["scheme_full"]
    right = ParagraphStyle("tariff", parent=style, alignment=TA_RIGHT)
    rows = [
        [
            Paragraph(
                f"<b>{escape(question.number)}</b> {escape(question.prompt)}", style
            ),
            "",
            Paragraph(f"<b>{question.marks}</b>", right),
        ]
    ]
    rules = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("SPAN", (0, 0), (1, 0)),
        ("BOX", (0, 0), (-1, 0), 0.6, INK),
        ("LINEBEFORE", (2, 0), (2, 0), 0.45, INK),
        ("TOPPADDING", (0, 0), (-1, 0), 8),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]
    for index, line in enumerate(credit, 1):
        cells = business_level_cells(line)
        if cells:
            level, descriptor, marks = cells
            heading = level == "Level"
            rows.append(
                [
                    Paragraph(f"<b>{level}</b>", style),
                    Paragraph(
                        f"<b>{descriptor}</b>" if heading else escape(descriptor), style
                    ),
                    Paragraph(f"<b>{marks}</b>", right),
                ]
            )
            rules.extend(
                [
                    ("GRID", (0, index), (-1, index), 0.5, INK),
                    ("VALIGN", (0, index), (-1, index), "MIDDLE"),
                    ("TOPPADDING", (0, index), (-1, index), 8),
                    ("BOTTOMPADDING", (0, index), (-1, index), 8),
                ]
            )
            continue
        rules.append(("SPAN", (0, index), (2, index)))
        text = escape(line)
        if line.startswith("Marks for this question:"):
            summary, _, boundary = text.partition(". ")
            text = f"<b>{summary}.</b> {boundary}"
            rules.extend(
                [
                    ("TOPPADDING", (0, index), (-1, index), 12),
                    ("BOTTOMPADDING", (0, index), (-1, index), 12),
                ]
            )
        else:
            if (
                line.startswith(("AO", "Marker check:", "Method:", "Answer:"))
                and ": " in line
            ):
                label, body = text.split(": ", 1)
                text = f"<b>{label}:</b> {body}"
            text = "• " + text
            if index == 1 or credit[index - 2].startswith("Level "):
                rules.append(("TOPPADDING", (0, index), (-1, index), 14))
        rows.append([Paragraph(text, style), "", ""])
    return Table(
        rows,
        colWidths=[22 * mm, 128 * mm, 20 * mm],
        repeatRows=1,
        hAlign="LEFT",
        style=TableStyle(rules),
    )


def _scheme_block(
    question: GeneratedQuestion, *, credit: list[str] | None = None
) -> list[Flowable]:
    if credit is None:
        credit = business_printed_credit_lines(question)
    if (
        question.authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
        in BUSINESS_GRID_REVISIONS
    ):
        return [_case_marking_table(question, credit)]
    case_marking = question.authoring_context.get(BUSINESS_CASE_SOURCE_REVISION) in {
        *BUSINESS_PAPER_TWO_FULL_MARKING,
        *BUSINESS_PAPER_THREE_FULL_MARKING,
    }
    style = STYLES["scheme_full" if case_marking else "scheme_small"]
    rows = [
        [
            Paragraph(
                f"<b>{escape(question.number)}</b> {escape(question.prompt)}",
                style,
            ),
            str(question.marks),
        ]
    ]
    rows.extend(
        [
            [
                Paragraph(
                    f"• {escape(point)}",
                    style,
                ),
                "",
            ]
            for point in credit
        ]
    )
    table = Table(
        rows,
        colWidths=[157.5 * mm, 12.5 * mm] if case_marking else [155 * mm, 12 * mm],
        repeatRows=1,
        hAlign="LEFT" if case_marking else "CENTER",
    )
    table.setStyle(
        TableStyle(
            [
                (
                    "GRID",
                    (0, 0),
                    (-1, -1),
                    0.55 if case_marking else 0.4,
                    INK if case_marking else colors.grey,
                ),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [table] if case_marking else [table, Spacer(1, 4 * mm)]


def _source_table(option: GeneratedOption, index: int) -> Table:
    rows = source_table_rows(option, index)
    table = Table(rows, colWidths=[60 * mm, 32 * mm, 32 * mm, 32 * mm])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, INK),
                ("BACKGROUND", (0, 0), (-1, 0), GREY),
                ("FONT", (0, 0), (-1, 0), FONT_BOLD),
                ("ALIGN", (1, 1), (-1, -1), "CENTER"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def _chart(option: GeneratedOption, offset: int = 0) -> Drawing:
    return time_series_chart(
        source_chart_title(option, offset),
        option.chart_labels,
        [chart_values(option, offset)],
        height=45 * mm,
    )


def _paper_two_grouped_bar_chart(option: GeneratedOption) -> Drawing:
    chart = printed_index_chart(option, grouped=True)
    return time_series_chart(
        chart["title"],
        chart["years"],
        [row["values"] for row in chart["series"]],
        legend=[row["label"] for row in chart["series"]],
        height=64 * mm,
        bar_labels=tuple(row["values_are_labels"] for row in chart["series"]),
    )


def _cover_profile(paper: GeneratedPaper) -> CoverProfile:
    selection_instructions = (
        ("Answer all questions.",)
        if paper.sections
        and all(
            section.answer_options == len(section.options) for section in paper.sections
        )
        else (
            "Answer all questions in Sections A and B.",
            "Answer one question from each optional section where instructed.",
        )
    )
    return CoverProfile(
        board="aqa",
        subject="Business",
        title_font_size=27.96,
        code=paper.paper_code,
        paper_title=f"Paper {paper.paper_id[-1]}  {paper.title}",
        duration="2 hours",
        total_marks=paper.total_marks,
        mark_scheme_series=business_scheme_generation_series(paper),
        materials_intro="You will need:",
        materials=("A calculator.", "The separate source booklet.")
        if paper.paper_id == "paper_3"
        else ("A calculator.",),
        instructions=(
            "Use black ink or black ball-point pen.",
            "Fill in the boxes at the top of this page.",
            *selection_instructions,
            "Answer in the spaces provided. Do not write outside the box around each page or on blank pages.",
            "Use the lined pages at the end for extra space. Label each answer with its question number. Cross through any rough work you do not want marked.",
        ),
        information=("The marks for questions are shown in brackets.",),
        examiner_questions=tuple(
            label
            for section in paper.sections
            for label in (
                ["Section A"]
                if paper.paper_id == "paper_1" and section.id == "A"
                else [
                    q.number.lstrip("0")
                    for option in section.options
                    for q in option.questions
                ]
            )
        ),
        mark_rows=tuple(
            (
                section.id,
                section.require_candidate_marks(),
            )
            for section in paper.sections
        ),
    )


def _document(path: Path, paper: GeneratedPaper, kind: str) -> BaseDocTemplate:
    top_margin = 25 * mm if kind == "Mark scheme" else 19 * mm
    doc = BaseDocTemplate(
        str(path),
        pagesize=AQA_A4,
        leftMargin=18 * mm,
        rightMargin=17 * mm,
        topMargin=top_margin,
        bottomMargin=18 * mm,
        title=f"{paper.paper_code} {paper.title} — {kind}",
        author="Keldin",
        subject="Independent A-level Business practice material",
    )
    frame = (
        aqa_answer_frame(PAGE_HEIGHT)
        if kind == "Question paper"
        else Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body")
    )

    def record_exam_page(flowable) -> None:
        # Standalone answer leaves paint and own their own footer.
        if isinstance(flowable, ExamPage):
            doc._standalone_exam_page = doc.page

    doc.afterFlowable = record_exam_page
    doc.addPageTemplates(
        PageTemplate(
            id="aqa-business-practice",
            frames=[frame],
            onPage=lambda canvas, value: _chrome(canvas, value, paper.paper_code, kind),
            onPageEnd=lambda canvas, value: _page_footer(
                canvas, value, paper.paper_code, kind
            ),
        )
    )
    if kind == "Question paper":
        doc.addPageTemplates(
            PageTemplate(
                id="aqa-business-practice-leaf",
                frames=[frame],
                autoNextPageTemplate="aqa-business-practice",
                onPage=lambda canvas, value: _chrome(
                    canvas, value, paper.paper_code, kind, standalone=True
                ),
            )
        )
    return doc


def _chrome(canvas, doc, code: str, kind: str, *, standalone: bool = False) -> None:
    if kind in {"Question paper", "Mark scheme"}:
        if doc.page > 1:
            if kind == "Mark scheme":
                draw_aqa_scheme_header(canvas, "BUSINESS", code)
            else:
                draw_aqa_answer_frame(canvas, doc.page, standalone=standalone)
        return
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#aaaaaa"))
    canvas.line(
        18 * mm, PAGE_HEIGHT - 13 * mm, PAGE_WIDTH - 17 * mm, PAGE_HEIGHT - 13 * mm
    )
    canvas.setFont(FONT, 7.5)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.drawString(18 * mm, PAGE_HEIGHT - 10 * mm, f"{code} · {kind}")
    canvas.restoreState()


def _page_footer(canvas, doc, code: str, kind: str) -> None:
    if kind == "Mark scheme":
        if doc.page > 1:
            draw_aqa_scheme_folio(canvas, doc.page)
    elif kind == "Question paper":
        if doc.page > 1 and getattr(doc, "_standalone_exam_page", None) != doc.page:
            draw_aqa_answer_footer(
                canvas,
                doc.page,
                code,
                last_question={"7132/1": 27, "7132/2": 21, "7132/3": 24}.get(code),
            )
    else:
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.setFont(FONT, 7.5)
        canvas.drawRightString(PAGE_WIDTH - 17 * mm, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()


_base = getSampleStyleSheet()
STYLES = {
    "body": ParagraphStyle(
        "body", parent=_base["BodyText"], fontName=FONT, fontSize=11, leading=14
    ),
    "small": ParagraphStyle(
        "small", parent=_base["BodyText"], fontName=FONT, fontSize=9.2, leading=12
    ),
    "scheme_small": ParagraphStyle(
        "scheme_small",
        parent=_base["BodyText"],
        fontName=FONT,
        fontSize=8.1,
        leading=9.7,
    ),
    "scheme_full": ParagraphStyle(
        "scheme_full",
        parent=_base["BodyText"],
        fontName=FONT,
        fontSize=11,
        leading=13,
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
        fontSize=12,
        leading=15,
        textColor=colors.white,
    ),
    "instruction": ParagraphStyle(
        "instruction", parent=_base["BodyText"], fontName=FONT, fontSize=11, leading=14
    ),
    "option": ParagraphStyle(
        "option",
        parent=_base["Heading3"],
        fontName=FONT_BOLD,
        fontSize=11.5,
        leading=15,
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
        fontSize=9.5,
        leading=13,
        alignment=TA_RIGHT,
    ),
    "answer": ParagraphStyle(
        "answer",
        parent=_base["BodyText"],
        fontName=FONT_BOLD,
        fontSize=9.5,
        leading=12,
        alignment=TA_RIGHT,
    ),
    "centre_bold": ParagraphStyle(
        "centre",
        parent=_base["Heading3"],
        fontName=FONT_BOLD,
        fontSize=10.5,
        leading=14,
        alignment=TA_CENTER,
    ),
}
_question_headers = AQAQuestionHeaderFactory(
    body_style=STYLES["body"],
    marks_style=STYLES["marks"],
    bold_font=FONT_BOLD,
    ink=INK,
    table_class=Table,
)
_question_table = _question_headers.question_table
_banner = SingleCellPanelFactory(
    paragraph_style=STYLES["banner"],
    width=167 * mm,
    background=INK,
    padding=7,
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
_page_sequence = page_sequence
_intro = partial(aqa_section_intro, styles=STYLES, ink=INK, table_class=Table)
_question_block = partial(
    flowable_question_block, question_table=_question_table, spacing_mm=3.0
)
_independent_practice_page = partial(independent_practice_page, styles=STYLES)
_lozenge = partial(aqa_lozenge, INK)
