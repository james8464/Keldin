# Render AQA Computer Science papers and marking guidance using the shared PDF components.

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from Backend.Core.branding import PDF_WORDMARK, PDF_WORDMARK_DETAIL
from Backend.Core.computer_science_authoring import aqa_cs_solver_item
from Backend.Core.computer_science_reference_solutions import (
    PAPER1_PROGRAM_CHECKS,
)
from Backend.Core.computer_science_reference_solutions import (
    paper1_reference_code as _paper1_reference_code,
)
from Backend.Core.document_dsl import (
    CanvasBarcodeStyle,
    DocumentRole,
    SolidRuleStyle,
    draw_barcode,
    draw_solid_answer_rules,
    renderer_contract,
)
from Backend.Core.exam_cover import CoverProfile, draw_mark_scheme_cover
from Backend.Core.exam_pages import ExamPageProfile, draw_aqa_turn_over, draw_exam_page
from Backend.Core.fonts import register_fonts as _rf
from Backend.Core.generation_date import (
    formatted_generation_date,
    formatted_generation_series,
)
from Backend.Core.open_credit import printed_credit_points
from Backend.Core.preview_presentation import preview_copy
from Backend.Core.subjects.aqa_paper_one_skeleton import read_paper_one_skeleton
from Backend.Core.subjects.computer_science_contracts import (
    AQA_PARITY_STEMS,
    RecursiveTrace,
    aqa_graph_adjacency,
    aqa_parity_table,
    aqa_recursive_trace,
)
from Backend.Core.subjects.sql_contracts import render_sql_schema
from cspapergen.models import (
    PaperBlueprint,
    Question,
    QuestionPart,
    Stimulus,
    candidate_stimulus_data,
)

FONT = "AQAArial"
FONT_BOLD = "AQAArial-Bold"
FONT_MONO = "AQACourier"
RENDERER_CONTRACT = renderer_contract(
    "aqa",
    roles=(DocumentRole.QUESTION_PAPER, DocumentRole.MARK_SCHEME),
    vector_components=("program-trace", "logic-circuit", "statistical-chart"),
)
LEFT = 54
RIGHT = 534
TOP = 770
BOTTOM = 76
RAIL_X = 516
LINE_GAP = 20
ANSWER_RULE_FOOTER_RESERVE = 60
AQA_CS_ANSWER_RULES = SolidRuleStyle(
    left=118,
    right=534,
    gap=LINE_GAP,
    color=colors.HexColor("#404040"),
    width=0.45,
)
AQA_CS_FOOTER_BARCODE = CanvasBarcodeStyle(
    widths=(1, 1, 2, 1, 3, 1, 1, 2, 1, 2, 3, 1, 1, 1, 2, 2, 1, 3),
    repetitions=3,
    height=27,
    bar_y_offset=11,
    gap=1,
    font=FONT,
    font_size=8,
    caption_center_offset=31,
)
AQA_A4 = (595.32, 841.92)
EXTRA_ANSWER_PAGES = 3
PAPER2_ASSEMBLY_QUESTION = 14
PAPER2_QUESTION_PAGE_ALLOCATION = (3, 2, 2, 1, 2, 5, 3, 2, 4, 2, 2, 3, 1, 3)
PAPER2_PART_PAGE_OFFSETS = {
    1: (0, 1, 2),
    2: (0, 0, 1, 1),
    3: (0, 1),
    4: (0,),
    5: (0,),
    6: (1, 1, 2, 3, 4),
    7: (0, 0, 1, 2),
    8: (0,),
    9: (1, 3, 3),
    10: (0, 1),
    11: (0, 0, 1, 1),
    12: (0, 0, 1, 1, 2, 2),
    13: (0,),
    14: (0,),
}
# Section starts for the June 2025 task sequence. Pagination follows the tasks.
PAPER1_SECTIONS = {
    1: ("Section A", "You are advised to spend about 40 minutes on this section."),
    4: ("Section B", "You are advised to spend about 20 minutes on this section."),
    5: ("Section C", "You are advised to spend about 20 minutes on this section."),
    9: ("Section D", "You are advised to spend about 70 minutes on this section."),
}

_rf(FONT, FONT_BOLD, FONT_MONO, default_fallback="Times-Roman")


def render_question_paper(blueprint: PaperBlueprint, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(output_path), pagesize=AQA_A4, pageCompression=0)
    _set_document_metadata(pdf, blueprint, "Question paper")
    _cover_page(pdf, blueprint)
    pdf.showPage()
    state = _QuestionRenderState(page=2, y=724, blueprint=blueprint)
    _draw_question_page_header(pdf, state.page, blueprint)
    if blueprint.paper_number == "1" and blueprint.delivery_mode == "on-screen":
        state = _render_paper1_question_pages(pdf, blueprint, state)
        _finish_question_page(pdf, state)
        pdf.save()
        return
    if blueprint.paper_number == "2":
        state = _render_paper2_question_pages(pdf, blueprint, state)
        pdf.save()
        return
    for index, question in enumerate(blueprint.questions):
        if index:
            state = _new_question_page(pdf, state)
        state = _render_question(
            pdf,
            question,
            state,
            show_answer_space=blueprint.delivery_mode == "written",
        )
    marker_gap, marker_size = 20, 10
    marker_space = 90
    if blueprint.assessment_kind == "question-bank":
        marker_space = marker_gap - pdfmetrics.getDescent(FONT_BOLD, marker_size)
    marker_on_answer_sheet = (
        _is_written_topic_bank(blueprint) and state.y - marker_space < BOTTOM
    )
    if not marker_on_answer_sheet:
        state = _ensure_space(pdf, state, marker_space)
        pdf.setFont(FONT_BOLD, marker_size)
        pdf.drawCentredString(282, state.y - marker_gap, "END OF QUESTIONS")
    _finish_question_page(pdf, state)
    extra_pages = EXTRA_ANSWER_PAGES if blueprint.delivery_mode == "written" else 0
    for index in range(extra_pages):
        _draw_extra_answer_page(
            pdf,
            state.page + 1,
            blueprint,
            legal_notice=index == extra_pages - 1,
            end_of_questions=marker_on_answer_sheet and index == 0,
        )
        state.page += 1
    pdf.save()


def _render_paper2_question_pages(
    pdf: canvas.Canvas,
    blueprint: PaperBlueprint,
    state: _QuestionRenderState,
) -> _QuestionRenderState:
    if len(blueprint.questions) != len(PAPER2_QUESTION_PAGE_ALLOCATION):
        raise ValueError("Paper 2 question count does not match its measured page plan")
    for index, (question, allocation) in enumerate(
        zip(blueprint.questions, PAPER2_QUESTION_PAGE_ALLOCATION, strict=True)
    ):
        if index:
            state = _new_question_page(pdf, state)
        first_page = state.page
        last_page = first_page + allocation - 1
        state = _render_paper2_question(
            pdf,
            question,
            state,
            first_page,
            last_page,
        )
        if state.page > last_page:
            raise ValueError(
                f"Question {question.number} overflowed its {allocation}-page fixed slot"
            )
        if question.number == PAPER2_ASSEMBLY_QUESTION and state.page == last_page:
            raise ValueError("No space left for the assembly instruction reference")
        while state.page < last_page:
            state = _new_question_page(pdf, state, standalone=question.number == 5)
            if question.number == 5:
                _draw_intentionally_blank_page(
                    pdf, state, do_not_write=True, turn_over=True
                )
            elif question.number == PAPER2_ASSEMBLY_QUESTION:
                _draw_assembly_support_page(
                    pdf,
                    state,
                    page_offset=state.page - first_page,
                )
            else:
                _draw_question_continuation(pdf, state, question.number)

    state = _ensure_space(pdf, state, 54)
    pdf.setFont(FONT_BOLD, 10)
    pdf.drawCentredString(282, state.y - 18, "END OF QUESTIONS")
    state = _new_question_page(pdf, state, standalone=True)
    _draw_intentionally_blank_page(pdf, state, do_not_write=True)
    _finish_question_page(pdf, state)
    for index in range(EXTRA_ANSWER_PAGES):
        _draw_extra_answer_page(
            pdf,
            state.page + 1,
            blueprint,
            legal_notice=index == EXTRA_ANSWER_PAGES - 1,
        )
        state.page += 1
    return state


def _render_paper2_question(
    pdf: canvas.Canvas,
    question: Question,
    state: _QuestionRenderState,
    first_page: int,
    last_page: int,
) -> _QuestionRenderState:
    offsets = PAPER2_PART_PAGE_OFFSETS[question.number]
    if len(offsets) != len(question.parts):
        raise ValueError(
            f"Question {question.number} part count does not match its measured page plan"
        )
    _draw_question_ref(pdf, 52, state.y, question.number)
    pdf.setFont(FONT, 11)
    for line in _wrap(question.stem, 78):
        _draw_exam_text(pdf, 118, state.y, line)
        state.y -= 14
    if question.number == PAPER2_ASSEMBLY_QUESTION:
        pdf.drawString(118, state.y, f"Instruction reference: see page {last_page}.")
        state.y -= 14
    state.y -= 8
    stimulus = question.stimulus
    if stimulus and stimulus.kind == "truth_table":
        _draw_truth_source(pdf, question, state, repeated=False)
    elif stimulus:
        state = _render_stimulus(pdf, stimulus, state)
        state.y -= 8

    for part, page_offset in zip(question.parts, offsets, strict=True):
        desired_page = first_page + page_offset
        while state.page < desired_page:
            state = _new_question_page(pdf, state)
            _draw_question_continuation_heading(pdf, state, question.number)
            if stimulus and stimulus.kind == "truth_table":
                if state.page == first_page + 2:
                    _draw_truth_source(pdf, question, state, repeated=True)
                elif state.page == first_page + 1:
                    state = _render_stimulus(pdf, stimulus, state)
                    state.y -= 22
            elif stimulus and stimulus.sql_contract:
                _draw_sql_reference(pdf, state, stimulus, part)
            elif stimulus and stimulus.kind == "bitgrid":
                state = _render_stimulus(pdf, stimulus, state)
                state.y -= 16
        state = _render_part(
            pdf,
            question,
            part,
            state,
            draw_reference=True,
            show_answer_space=True,
        )
        if state.page > last_page:
            raise ValueError(
                f"Question {question.number} overflowed its fixed page range"
            )

    state = _ensure_space(pdf, state, 34)
    _mark_total_box(pdf, question.total_marks, state.y)
    state.y -= 42
    return state


def _draw_sql_reference(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    source: Stimulus,
    part: QuestionPart,
) -> None:
    contract = source.sql_contract
    if contract is None:
        return
    if part.sql_intent_id:
        schema = render_sql_schema(contract).splitlines()[: 2 * len(contract.tables)]
        pdf.setFont(FONT_BOLD, 10)
        pdf.drawString(118, state.y, "Relations and primary keys (repeated)")
        state.y = _draw_code_box(pdf, "\n".join(schema), 118, state.y - 12) - 12
    else:
        for sample in contract.sample_tables:
            table = Stimulus(
                kind="table",
                title=f"{sample.table} rows (repeated)",
                headers=sample.columns,
                rows=[
                    [
                        str(cell).upper() if isinstance(cell, bool) else str(cell)
                        for cell in row
                    ]
                    for row in sample.rows
                ],
            )
            _render_stimulus(pdf, table, state)
            state.y -= 22


def _draw_truth_source(
    pdf: canvas.Canvas,
    question: Question,
    state: _QuestionRenderState,
    *,
    repeated: bool,
) -> None:
    source = question.stimulus
    if not source:
        raise ValueError("A truth table must have its printed input rows")
    prompt = question.parts[0].prompt
    expression = prompt.removeprefix(
        "Complete Figure 1 for the Boolean expression "
    ).removesuffix(".")
    pdf.setFont(FONT_BOLD, 11)
    pdf.drawCentredString(
        313, state.y - 22, "Logic circuit" + (" (repeated)" if repeated else "")
    )
    state.y = _draw_logic_box(pdf, expression, 122, state.y - 48)
    pdf.setFont(FONT, 11)
    if repeated:
        pdf.drawString(118, state.y, "Use these input rows for Question 09.2.")
        state.y -= 32
        _render_stimulus(pdf, source, state)
    else:
        pdf.drawString(
            118,
            state.y,
            "Each input can be either 0 or 1. The value of X depends on all three inputs.",
        )
        pdf.drawString(
            118,
            state.y - 20,
            "Figure 1 on the opposite page shows four tests of this circuit.",
        )
        pdf.drawString(
            118, state.y - 40, "Use the space below for working if you wish."
        )
        state.y -= 65


def _draw_question_continuation_heading(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    question_number: int,
) -> None:
    pdf.setFont(FONT_BOLD, 10)
    pdf.drawCentredString(282, 718, f"Question {question_number} continued")
    state.y = 682


def _draw_assembly_support_page(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    *,
    page_offset: int,
) -> None:
    pdf.setFont(FONT_BOLD, 10.5)
    title = (
        "Program 1 continued"
        if page_offset == 1
        else "Standard assembly language instruction set"
    )
    pdf.drawCentredString(282, 718, title)
    if page_offset == 1:
        rows = [
            ["Section", "Purpose"],
            ["Initialisation", "Set register values and the loop counter"],
            ["Loop", "Compare, branch, shift and update the counter"],
            ["Termination", "Store the final result in memory"],
        ]
    else:
        rows = [
            ["Instruction", "Meaning"],
            ["MOV Rd, operand", "Copy operand into register Rd"],
            ["CMP Rn, operand", "Compare Rn with operand"],
            ["BEQ label", "Branch when the comparison is equal"],
            ["ADD Rd, Rn, operand", "Add Rn and operand; store in Rd"],
            ["LSR Rd, Rn, operand", "Logical shift right"],
            ["STR Rd, address", "Store register value in memory"],
        ]
    stimulus = Stimulus(kind="table", title="", headers=rows[0], rows=rows[1:])
    state.y = _draw_table(pdf, stimulus, 92, 680)
    pdf.setFont(FONT, 9)
    pdf.drawString(
        92,
        state.y - 10,
        "Use this independently written instruction summary when answering "
        f"Question {PAPER2_ASSEMBLY_QUESTION}.",
    )
    state.y -= 24


def _draw_question_continuation(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    question_number: int,
) -> None:
    pdf.setFont(FONT_BOLD, 10)
    pdf.drawCentredString(282, 718, f"Question {question_number} continued")
    draw_solid_answer_rules(
        pdf,
        first_y=680,
        count=25,
        style=AQA_CS_ANSWER_RULES,
    )
    state.y = 160


# Candidate instructions concern the supplied environment and evidence only.
# Keep solution methods and expected outputs in the separate marking document.
_PROGRAM_TASKS = {
    4: (
        "Comparing the algorithms",
        "Use the supplied functions at the start of the Skeleton Program. "
        "Both algorithms sort a list in place. Do not implement either algorithm or run "
        "the command loop. Do not include the time taken to make or copy the data.",
        "Include your program and an example run showing the input size and the output.",
    ),
    9: (
        "Checking an entry",
        "Write a separate function that takes two strings. Use the categories listed "
        "in the Preliminary Material for this version of the program.",
        "Include your function and the test data and expected result requested below.",
    ),
    10: (
        "Processing a value",
        "Use the constants from your copy of the Skeleton Program. Keep the existing "
        "adjusted_value function so that the other commands continue to work.",
        "Include your completed function and the input and result for your test.",
    ),
    11: (
        "Adding a record",
        "Work on a copy of the program. The input rules for the ADD command are "
        "given in Question 09. The supplied data file must remain unchanged.",
        "Include the changed code and the starting data, inputs and expected list "
        "for your test.",
    ),
    12: (
        "Producing a report",
        "Use the REPORT command in your working copy. You may use a separate set of "
        "records when testing the program.",
        "Include your changes, including any new functions, and the test data and "
        "output order requested below.",
    ),
}


def _draw_program_instructions(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    number: int,
) -> None:
    title, setup, evidence = _PROGRAM_TASKS[number]
    for heading, paragraph in ((title, setup), ("Evidence to provide", evidence)):
        pdf.setFont(FONT_BOLD, 11)
        pdf.drawString(118, state.y, heading)
        state.y -= 21
        pdf.setFont(FONT, 11)
        for line in _wrap(paragraph, 72):
            _draw_exam_text(pdf, 118, state.y, line)
            state.y -= 15
        state.y -= 16
    pdf.setFont(FONT_BOLD, 11)
    pdf.drawString(118, state.y, "What you need to do")
    state.y -= 26


def _program_examples(
    pdf: canvas.Canvas, state: _QuestionRenderState, number: int
) -> None:
    """Illustrate representative runs, leaving the assessed test cases open."""

    def example(title: str, headers: list[str], rows: list[list[str]]) -> None:
        table = Stimulus(kind="table", headers=headers, rows=rows)
        pdf.setFont(FONT_BOLD, 10)
        pdf.drawString(118, state.y + 6, title)
        state.y = _draw_table(pdf, table, 118, state.y - 5) - 16

    if number == 4:
        example(
            "Example timings for an input size of 1000",
            ["Trial", "X (seconds)", "Y (seconds)"],
            [
                ["1", "0.00012", "0.01210"],
                ["2", "0.00010", "0.01230"],
                ["3", "0.00011", "0.01200"],
                ["4", "0.00013", "0.01220"],
                ["5", "0.00009", "0.01240"],
            ],
        )
        example(
            "Example output for these timings",
            ["Mean for X (seconds)", "Mean for Y (seconds)", "Faster algorithm"],
            [["0.00011", "0.01220", "X"]],
        )
        pdf.setFont(FONT, 10)
        pdf.drawString(
            118,
            state.y,
            "Your program should use its own timings. These figures are illustrative.",
        )
        state.y -= 32
        return

    source = state.blueprint.questions[10].stimulus
    if not source or source.kind != "external-skeleton":
        return  # Historical versions did not supply a machine-readable program.
    program = read_paper_one_skeleton(candidate_stimulus_data(source))
    first, second, empty = program.categories
    threshold, multiplier = program.threshold, program.multiplier
    if number == 9:
        example(
            "Example calls using strings as inputs",
            ["Category", "Value", "Return value"],
            [
                [f'"  {first.lower()}  "', '"48"', "True"],
                [f'"{second}"', '"4.8"', "False"],
                ['"?"', '"48"', "False"],
            ],
        )
    elif number == 10:
        example(
            f"Examples with THRESHOLD = {threshold} and MULTIPLIER = {multiplier}",
            ["Input string", "Return value"],
            [
                [f'"{threshold - 5}"', str(threshold - 5)],
                [f'"{threshold + 5}"', str((threshold + 5) * multiplier)],
                ['"abc"', "None"],
            ],
        )
    elif number == 11:
        example(
            "Example ADD commands starting with an empty list",
            ["Identifier", "Category", "Value", "List length after ADD"],
            [
                ["701", f'"  {first.lower()}  "', "23", "1"],
                ["702", '"?"', "12", "1"],
                ["703", f'"{second}"', "17", "2"],
            ],
        )
        example(
            "Records in the list after the three commands",
            ["Identifier", "Category", "Value"],
            [["701", first, "23"], ["703", second, "17"]],
        )
    elif number == 12:
        value = threshold + 5
        example(
            "Example input records in list order",
            ["Identifier", "Category", "Value"],
            [["701", first, "16"], ["702", second, "27"], ["703", first, str(value)]],
        )
        example(
            "Example report for these records",
            ["Category", "Adjusted total", "Best identifier"],
            [
                [first, str(16 + value * multiplier), "703"],
                [second, "27", "702"],
                [empty, "0", ""],
            ],
        )
        pdf.setFont(FONT, 10)
        pdf.drawString(
            118,
            state.y,
            f"The adjusted value of record 703 is {value} × {multiplier} = {value * multiplier}.",
        )
        pdf.drawString(
            118,
            state.y - 15,
            f"There is no best identifier for {empty} because it has no records.",
        )
        state.y -= 48


def _render_paper1_question_pages(
    pdf: canvas.Canvas,
    blueprint: PaperBlueprint,
    state: _QuestionRenderState,
) -> _QuestionRenderState:
    if [question.number for question in blueprint.questions] != list(range(1, 13)):
        raise ValueError("Paper 1 question paper requires Questions 1 to 12")
    for question in blueprint.questions:
        # A new source or programming task gets a clean page. Keep short
        # linked tasks together when the remaining space can hold both.
        if question.number != 1 and (
            question.number in PAPER1_SECTIONS
            or question.number in _PROGRAM_TASKS
            or question.number == 3
            or (
                state.y < 560
                and (question.stimulus is not None or question.total_marks >= 6)
            )
        ):
            state = _new_question_page(pdf, state)
        if question.number in PAPER1_SECTIONS:
            _draw_paper1_compact_section_heading(
                pdf, state, *PAPER1_SECTIONS[question.number]
            )
        if question.number in _PROGRAM_TASKS:
            _draw_program_instructions(pdf, state, question.number)
        state = _render_question(
            pdf, question, state, show_answer_space=False, allow_current_page=True
        )

    # Reserve the actual end-label baseline/descent, not an extra response page.
    state = _ensure_space(pdf, state, 18 - pdfmetrics.getDescent(FONT_BOLD, 10))
    pdf.setFont(FONT_BOLD, 10)
    pdf.drawCentredString(282, state.y - 18, "END OF QUESTIONS")
    return state


def _draw_paper1_compact_section_heading(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    title: str,
    timing: str,
) -> None:
    pdf.setFont(FONT_BOLD, 13)
    pdf.drawCentredString(289, 720, title)
    pdf.setFont(FONT, 10)
    pdf.drawCentredString(289, 698, timing)
    pdf.drawCentredString(
        289,
        680,
        "Enter your answers in the supplied Electronic Answer Document.",
    )
    state.y = 650


def _draw_intentionally_blank_page(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    *,
    do_not_write: bool = False,
    turn_over: bool = False,
) -> None:
    state.is_blank = True
    if state.blueprint.delivery_mode == "on-screen":
        pdf.setFont(FONT, 11.04)
        pdf.drawCentredString(291.5, 430, "There are no questions printed on this page")
        state.y = 380
        return
    draw_exam_page(
        pdf,
        ExamPageProfile(
            board="aqa",
            code=state.blueprint.paper_code,
            heading="There are no questions printed on this page",
            variant="blank",
            do_not_write=do_not_write,
            turn_over=turn_over,
        ),
        width=AQA_A4[0],
        height=AQA_A4[1],
        font=FONT,
        bold_font=FONT_BOLD,
        page_number=state.page,
        paint_background=False,
    )
    state.y = 380


def render_mark_scheme(blueprint: PaperBlueprint, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(output_path), pagesize=AQA_A4, pageCompression=0)
    _set_document_metadata(pdf, blueprint, "Mark scheme")
    _mark_scheme_cover(pdf, blueprint)
    pdf.showPage()
    _mark_scheme_intro(pdf, blueprint)
    _finish_mark_scheme_page(pdf)
    _mark_scheme_levels(pdf, blueprint)
    _finish_mark_scheme_page(pdf)
    if blueprint.assessment_kind == "question-bank":
        _render_generic_mark_scheme_pages(pdf, blueprint)
    else:
        _mark_scheme_annotations(pdf, blueprint)
        _finish_mark_scheme_page(pdf)
        _mark_scheme_examiner_notes(pdf, blueprint)
        _finish_mark_scheme_page(pdf)
        if blueprint.paper_number == "1":
            _render_paper1_mark_scheme_pages(pdf, blueprint)
        elif blueprint.paper_number == "2":
            _render_paper2_mark_scheme_pages(pdf, blueprint)
        else:
            _render_generic_mark_scheme_pages(pdf, blueprint)
    _finish_mark_scheme_page(pdf)
    pdf.save()


def _render_generic_mark_scheme_pages(
    pdf: canvas.Canvas,
    blueprint: PaperBlueprint,
) -> None:
    y = _mark_scheme_table_header(pdf, blueprint)
    for question_index, question in enumerate(blueprint.questions):
        if question_index:
            _finish_mark_scheme_page(pdf)
            y = _mark_scheme_table_header(pdf, blueprint)
        for part in question.parts:
            lines = _mark_scheme_lines(part)
            needed = lines.height + _mark_scheme_artifact_height(question, part)
            if y - needed < 70 and part is not question.parts[0]:
                _finish_mark_scheme_page(pdf)
                y = _mark_scheme_table_header(pdf, blueprint)
            if y - needed < 70:
                raise ValueError(
                    f"Question {question.number}.{part.label} marking guidance exceeds a page"
                )
            y = _render_mark_scheme_part(pdf, question, part, y, lines)


def _set_document_metadata(
    pdf: canvas.Canvas,
    blueprint: PaperBlueprint,
    role: str,
) -> None:
    pdf.setTitle(f"{blueprint.paper_code} {blueprint.title} — {role}")
    pdf.setAuthor("Keldin")
    pdf.setCreator("Keldin")
    pdf.setSubject("Independent A-level Computer Science practice material")


def _render_paper1_mark_scheme_pages(
    pdf: canvas.Canvas,
    blueprint: PaperBlueprint,
) -> None:
    if [question.number for question in blueprint.questions] != list(range(1, 13)):
        raise ValueError("Paper 1 mark scheme requires Questions 1 to 12")

    y = _mark_scheme_table_header(pdf, blueprint)
    for question in blueprint.questions:
        # Keep each question's credit, trace and diagrams on the same spread
        # where possible. Avoid stranding the first row below a different task.
        rows = []
        question_height = 0.0
        for part in question.parts:
            lines = _mark_scheme_lines(part)
            needed = lines.height + _mark_scheme_artifact_height(question, part)
            rows.append((part, lines, needed))
            question_height += needed
        if question.number > 1 and y - min(question_height, 620) < 70:
            _finish_mark_scheme_page(pdf)
            y = _mark_scheme_table_header(pdf, blueprint)
        for part, lines, needed in rows:
            if y - needed < 70:
                _finish_mark_scheme_page(pdf)
                y = _mark_scheme_table_header(pdf, blueprint)
            if y - needed < 70:
                raise ValueError(
                    f"Question {question.number}.{part.label} marking guidance exceeds a page"
                )
            y = _render_mark_scheme_part(pdf, question, part, y, lines)

    question_by_number = {question.number: question for question in blueprint.questions}
    for question_number in _PROGRAM_TASKS:
        _finish_mark_scheme_page(pdf)
        _draw_paper1_reference_solution_page(
            pdf,
            blueprint,
            question_by_number[question_number],
        )


def _mark_scheme_artifact_height(question: Question, part: QuestionPart) -> float:
    if question.style_id == "recursive_graph_traversal" and part.label == "3":
        return 153 if _full_cell_matrix(part) is not None else 425
    if question.style_id == "recursive_graph_traversal" and part.label == "5":
        return 192
    if question.style_id == "finite_state_machine" and part.label == "1":
        return 124
    return 0


def _draw_program_checks(pdf: canvas.Canvas, number: int, y: float) -> None:
    pdf.setFont(FONT_BOLD, 11)
    pdf.drawString(55, y, "Checking the solution")
    pdf.setFont(FONT, 10)
    pdf.drawString(
        55,
        y - 16,
        "These examples illustrate the marking points. Accept equivalent valid tests.",
    )
    y -= 30
    rows = (("Test data", "Expected behaviour"), *PAPER1_PROGRAM_CHECKS[number])
    for index, row in enumerate(rows):
        lines = [_wrap(text, 43) for text in row]
        height = 12 * max(map(len, lines)) + 12
        if y - height < 70:
            raise ValueError(
                f"Question {number} solution checks exceed the printable area"
            )
        pdf.setFont(FONT if index else FONT_BOLD, 10)
        pdf.rect(55, y - height, 490, height, stroke=1, fill=0)
        pdf.line(300, y, 300, y - height)
        for column, cell in enumerate(lines):
            for i, line in enumerate(cell):
                pdf.drawString(62 + column * 245, y - 15 - i * 12, line)
        y -= height


def _draw_paper1_reference_solution_page(
    pdf: canvas.Canvas,
    blueprint: PaperBlueprint,
    question: Question,
) -> None:
    _ms_header(pdf, blueprint)
    pdf.setFont(FONT_BOLD, 13)
    pdf.drawString(
        43, 745, f"Question {question.number:02d}: Example Python 3 solution"
    )
    y = 715
    pdf.setFont(FONT, 10)
    for line in _wrap(question.parts[0].prompt, 88):
        pdf.drawString(55, y, line)
        y -= 14
    y -= 10
    code = _paper1_reference_code(
        question.number, record_name=blueprint.program_record_name
    )
    pdf.setFont(FONT_MONO, 10)
    for line in code.splitlines():
        if pdfmetrics.stringWidth(line, FONT_MONO, 10) > 490:
            raise ValueError("Reference program line exceeds the marking column")
        pdf.drawString(62, y, line)
        y -= 13
    _draw_program_checks(pdf, question.number, y - 18)


def _render_paper2_mark_scheme_pages(
    pdf: canvas.Canvas,
    blueprint: PaperBlueprint,
) -> None:
    if [question.number for question in blueprint.questions] != list(range(1, 15)):
        raise ValueError("Paper 2 mark scheme requires Questions 1 to 14")

    y = _mark_scheme_table_header(pdf, blueprint)
    for question in blueprint.questions:
        # Match the board's typography and table geometry, not an unrelated
        # paper's page count. Padding that count repeats already awarded points.
        for part in question.parts:
            lines = _mark_scheme_lines(part)
            needed = lines.height
            if y - needed < 70:
                if part.marking.levels:
                    points = replace(lines, levels=())
                    levels = replace(lines, credit=())
                    if y - points.height >= 70 and 672 - levels.height >= 70:
                        y = _render_mark_scheme_part(pdf, question, part, y, points)
                        _finish_mark_scheme_page(pdf)
                        y = _mark_scheme_table_header(pdf, blueprint)
                        y = _render_mark_scheme_part(
                            pdf,
                            question,
                            part,
                            y,
                            levels,
                            levels_only=True,
                        )
                        continue
                _finish_mark_scheme_page(pdf)
                y = _mark_scheme_table_header(pdf, blueprint)
            if y - needed < 70:
                raise ValueError(
                    f"Question {question.number}.{part.label} marking guidance "
                    "exceeds a page; shorten it or separate its levels guidance"
                )
            y = _render_mark_scheme_part(pdf, question, part, y, lines)


@dataclass(frozen=True, slots=True)
class _MarkSchemeLines:
    credit: tuple[str, ...]
    levels: tuple[str, ...]

    @property
    def height(self) -> int:
        # One heading line plus the same lines that will be drawn.
        return 38 + 15 * (1 + len(self.credit) + len(self.levels))


def _mark_scheme_lines(part: QuestionPart) -> _MarkSchemeLines:
    marking = part.marking
    points = printed_credit_points(marking.model_dump(mode="json"))
    points.extend(f"A. {item}" for item in marking.accept)
    points.extend(f"R. {item}" for item in marking.reject)
    return _MarkSchemeLines(
        credit=tuple(line for point in points for line in _wrap_scheme_text(point)),
        levels=tuple(
            line for item in marking.levels for line in _wrap_scheme_text(item)
        ),
    )


class _QuestionRenderState:
    def __init__(self, page: int, y: float, blueprint: PaperBlueprint) -> None:
        self.page = page
        self.y = y
        self.blueprint = blueprint
        self.is_blank = False


def _cover_title(blueprint: PaperBlueprint) -> str:
    if blueprint.assessment_kind != "question-bank":
        return f"Paper {blueprint.paper_number}"
    # Topic-bank blueprints already carry the syllabus title. Use it on both
    # covers as well as in PDF metadata, without looking up a second syllabus.
    prefix = "A-level COMPUTER SCIENCE "
    suffix = " Question Bank"
    title = blueprint.title
    if title.startswith(prefix) and title.endswith(suffix):
        topic = title.removeprefix(prefix).removesuffix(suffix).strip()
        if topic:
            return f"Topic Question Bank: {topic}"
    return "Topic Question Bank"


def _cover_page(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    _rf("ExamCover-Medium", "ExamCover-SemiBold")
    on_screen = blueprint.delivery_mode == "on-screen"
    pdf.setFont(FONT_BOLD, 27)
    pdf.drawString(40, 768, PDF_WORDMARK)
    pdf.setFont(FONT_BOLD, 10)
    pdf.drawString(40, 752, preview_copy(PDF_WORDMARK_DETAIL))
    pdf.setFont(FONT, 11)
    if on_screen:
        pdf.setLineWidth(0.9)
        pdf.line(40, 722, 545, 722)
    else:
        pdf.rect(40, 564, 504, 166, stroke=1, fill=0)
        pdf.drawString(55, 708, "Please write clearly in block capitals.")
        _candidate_fields(pdf)

    pdf.setFont("ExamCover-Medium", 27.96)
    pdf.drawString(40, 685.92 if on_screen else 535, "A-level")
    pdf.setFont("ExamCover-SemiBold", 27.96)
    pdf.drawString(40, 650.32 if on_screen else 501, "COMPUTER SCIENCE")
    pdf.setFont("ExamCover-Medium", 16)
    pdf.drawString(40, 622.22 if on_screen else 476, _cover_title(blueprint))
    pdf.setLineWidth(2)
    pdf.line(40, 598 if on_screen else 455, 545, 598 if on_screen else 455)
    pdf.setFont(FONT, 11)
    date_y = 571 if on_screen else 438
    date_text = _formatted_exam_date(blueprint)
    pdf.drawString(40, date_y, date_text)
    session_x = max(231, 40 + pdf.stringWidth(date_text, FONT, 11) + 12)
    pdf.drawString(session_x, date_y, blueprint.session)
    hours, minutes = divmod(blueprint.duration_minutes, 60)
    if hours and minutes:
        duration = f"{hours} hour{'s' if hours != 1 else ''} {minutes} minutes"
    elif hours:
        duration = f"{hours} hour{'s' if hours != 1 else ''}"
    else:
        duration = f"{minutes} minutes"
    time_text = f"Time allowed: {duration}"
    pdf.drawRightString(545, date_y, time_text)

    y = 544.5 if on_screen else 410
    material_lines = ["For this paper you must have:"] + [
        f"\u2022 {item}." for item in blueprint.materials
    ]
    y = _cover_section(pdf, y, "Materials", material_lines)
    response_instruction = (
        "\u2022 Enter written answers in the supplied Electronic Answer Document and complete programming tasks in your development environment."
        if blueprint.delivery_mode == "on-screen"
        else "\u2022 You must answer the questions in the spaces provided. Do not write outside the box around each page or on blank pages."
    )
    extra_space_instruction = (
        "\u2022 Save your work frequently and use the question number in every response."
        if blueprint.delivery_mode == "on-screen"
        else "\u2022 If you need extra space for your answer(s), use the lined pages at the end of this book. Write the question number against your answer(s)."
    )
    y = _cover_section(
        pdf,
        y - 8,
        "Instructions",
        [
            "\u2022 Complete your candidate details in the Electronic Answer Document."
            if on_screen
            else "\u2022 Use black ink or black ball-point pen.",
            "\u2022 Save all electronic work using the required filenames."
            if on_screen
            else "\u2022 Fill in the boxes at the top of this page.",
            "\u2022 Answer all questions.",
            response_instruction,
            extra_space_instruction,
            "\u2022 Clearly identify the final answer and test evidence you want to be marked."
            if on_screen
            else "\u2022 Do all rough work in this book. Cross through any work you do not want to be marked.",
        ],
    )
    if not on_screen:
        _examiner_table(pdf, len(blueprint.questions), y_top=390)
    y = _cover_section(
        pdf,
        y - 8,
        "Information",
        [
            "\u2022 The marks for questions are shown in brackets.",
            f"\u2022 The maximum mark for this paper is {blueprint.total_marks}.",
        ],
    )
    advice = (
        [
            "\u2022 Run and test programming answers in Python 3.",
            "\u2022 Keep an unchanged copy of the supplied Skeleton Program.",
            "\u2022 Include concise test evidence where a programming question asks for it.",
        ]
        if blueprint.delivery_mode == "on-screen"
        else [
            "\u2022 In some questions you are required to indicate your answer by completely shading a lozenge alongside the appropriate answer.",
            "\u2022 If you want to change your answer you must cross out your original answer.",
            "\u2022 If you wish to return to an answer previously crossed out, ring the answer you now wish to select.",
        ]
    )
    y = _cover_section(pdf, y - 8, "Advice", advice)

    if on_screen:
        y = _cover_section(
            pdf,
            y - 8,
            "Suggested timings",
            [
                "Section A: 40 min     Section B: 20 min     Section C: 20 min     Section D: 70 min"
            ],
        )
        _cover_section(
            pdf,
            y - 8,
            "At the end of the examination",
            [
                "Check that your Electronic Answer Document contains your final answers and any required program code and test evidence. Save it before closing your files."
            ],
        )
        pdf.setStrokeColor(colors.HexColor("#cccccc"))
        pdf.setLineWidth(0.35)
        pdf.line(38.6, AQA_A4[1] - 773.95, 541.4, AQA_A4[1] - 773.95)
        _draw_on_screen_footer(pdf, blueprint)
        pdf.setFont(FONT_BOLD, 20.04)
        pdf.drawRightString(539, 18.72, blueprint.paper_code)
        return
    draw_barcode(
        pdf,
        x=52,
        y=17,
        caption=f"PRACTICE{blueprint.paper_code.replace('/', '')}01",
        # The source cover spreads its readable caption below the bars.
        # Keep our practice-paper code below the bars so the caption stays readable.
        style=replace(AQA_CS_FOOTER_BARCODE, spread_caption=True),
    )
    pdf.setFont(FONT, 9)
    pdf.drawRightString(535, 35, blueprint.paper_code)


def _candidate_fields(pdf: canvas.Canvas) -> None:
    pdf.setFont(FONT, 10)
    pdf.drawString(55, 680, "Centre number")
    pdf.drawString(312, 680, "Candidate number")
    _small_boxes(pdf, 139, 650, 5)
    _small_boxes(pdf, 414, 650, 4)
    for label, y in (
        ("Surname", 638),
        ("Forename(s)", 612),
        ("Candidate signature", 586),
    ):
        pdf.drawString(55, y, label)
        pdf.line(166, y - 2, 528, y - 2)
    pdf.setFont(FONT, 8.5)
    pdf.drawString(166, 568, "I declare this is my own work.")


def _small_boxes(pdf: canvas.Canvas, x: float, y: float, count: int) -> None:
    for index in range(count):
        pdf.rect(x + index * 28.5, y, 28.5, 28, stroke=1, fill=0)


def _cover_section(
    pdf: canvas.Canvas, y: float, heading: str, lines: list[str]
) -> float:
    pdf.setFont(FONT_BOLD, 11)
    pdf.drawString(40, y, heading)
    y -= 16
    pdf.setFont(FONT, 10)
    for line in lines:
        for wrapped in _wrap(line, 82):
            pdf.drawString(40, y, wrapped)
            y -= 14
    return y


def _examiner_table(pdf: canvas.Canvas, count: int, y_top: float = 470) -> None:
    x = 450
    y = y_top
    row_height = 18
    header_height = 22
    bottom = y - row_height * (count + 2)
    pdf.setFillColor(colors.HexColor("#dddddd"))
    pdf.rect(x, y, 100, header_height, stroke=1, fill=1)
    pdf.rect(x + 50, bottom, 50, y - bottom, stroke=0, fill=1)
    pdf.setFillColor(colors.black)
    pdf.rect(x, bottom, 100, y - bottom, stroke=1, fill=0)
    pdf.line(x + 50, bottom, x + 50, y)
    pdf.setFont(FONT_BOLD, 9)
    pdf.drawCentredString(x + 50, y + 7, "For Examiner's Use")
    pdf.line(x, y - row_height, x + 100, y - row_height)
    pdf.drawString(x + 7, y - 13, "Question")
    pdf.drawString(x + 59, y - 13, "Mark")
    pdf.setFont(FONT, 9)
    for index in range(1, count + 1):
        row_y = y - row_height * (index + 1)
        pdf.line(x, row_y, x + 100, row_y)
        pdf.drawCentredString(x + 25, row_y + 5, str(index))
    pdf.setFont(FONT_BOLD, 9)
    pdf.drawString(x + 8, bottom + 5, "TOTAL")


def _draw_question_page_header(
    pdf: canvas.Canvas, page: int, blueprint: PaperBlueprint
) -> None:
    if blueprint.delivery_mode == "on-screen":
        pdf.setFont(FONT, 11.04)
        pdf.drawCentredString(291.5, AQA_A4[1] - 39, str(page))
        pdf.setStrokeColor(colors.Color(0.533, 0.533, 0.533))
        pdf.setLineWidth(0.5)
        pdf.line(44.75, AQA_A4[1] - 53.25, 538, AQA_A4[1] - 53.25)
        pdf.setStrokeColor(colors.black)
        return
    pdf.setFont(FONT, 10)
    pdf.drawCentredString(297, 805, str(page))
    frame_right = 539
    warning_centre = (frame_right + AQA_A4[0] - 5 * mm) / 2
    pdf.setFont(FONT, 7)
    pdf.drawCentredString(warning_centre, 780, "Do not write")
    pdf.drawCentredString(warning_centre, 769, "outside the")
    pdf.drawCentredString(warning_centre, 758, "box")
    if page == 2:
        pdf.setFont(FONT, 11)
        pdf.drawCentredString(289, 768, "Answer all questions.")
        pdf.setFont(FONT, 7)
    pdf.setLineWidth(0.7)
    pdf.rect(39, 76, 500, 713, stroke=1, fill=0)
    pdf.line(39, 751, frame_right, 751)


def _draw_question_page_footer(
    pdf: canvas.Canvas, page: int, blueprint: PaperBlueprint
) -> None:
    if blueprint.delivery_mode == "on-screen":
        _draw_on_screen_footer(pdf, blueprint)
        return
    draw_barcode(
        pdf,
        x=52,
        y=17,
        caption=f"{page:02d}",
        style=AQA_CS_FOOTER_BARCODE,
    )
    pdf.drawRightString(539, 28, f"Keldin / {blueprint.paper_code}")


def _draw_on_screen_footer(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    pdf.setFillColor(colors.black)
    pdf.setFont(FONT, 6.96)
    pdf.drawString(
        50.76, 17.82, f"Keldin / {blueprint.paper_code} / Unofficial practice"
    )


def _draw_traversal_graph(pdf: canvas.Canvas, stimulus: Stimulus, y: float) -> float:
    adjacency = aqa_graph_adjacency(candidate_stimulus_data(stimulus))
    positions = {
        vertex: (190 + 123 * (index % 3), y - 25 - 85 * (index // 3))
        for index, vertex in enumerate(adjacency)
    }
    pdf.saveState()
    pdf.setLineWidth(1.1)
    for vertex, neighbours in adjacency.items():
        for other in neighbours:
            if vertex < other:
                pdf.line(*positions[vertex], *positions[other])
    pdf.setFont(FONT, 11)
    for vertex, (x, cy) in positions.items():
        pdf.setFillColor(colors.white)
        pdf.circle(x, cy, 15, fill=1)
        pdf.setFillColor(colors.black)
        pdf.drawCentredString(x, cy - 4, str(vertex))
    pdf.restoreState()
    return y - 155


def _draw_graph_workspace(pdf: canvas.Canvas, part: QuestionPart, y: float) -> float:
    if part.label == "3" and len(part.response_slots) == 36:
        # Use numerical axes even when the listing follows the diagram layout.
        pdf.setFont(FONT_BOLD, 10)
        pdf.drawCentredString(313, y + 8, "Adjacency matrix")
        _draw_indexed_matrix(pdf, 236, y - 3, 22, [[""] * 6 for _ in range(6)])
        return y - 188
    if part.label == "5":
        pdf.setFont(FONT, 10)
        pdf.drawString(
            118, y + 8, "Use this space for rough work. You may not need all the rows."
        )
        table = Stimulus(
            kind="table",
            headers=["Call number", "Current vertex", "Change to visited"],
            rows=[["", "", ""] for _ in range(6)],
        )
        y = _draw_table(pdf, table, 118, y - 3)
        pdf.setFont(FONT, 10)
        pdf.drawString(118, y - 11, "Return value of the initial call")
        pdf.line(260, y - 13, 357, y - 13)
        return y - 34
    return y


def _render_question(
    pdf: canvas.Canvas,
    question: Question,
    state: _QuestionRenderState,
    *,
    show_answer_space: bool,
    allow_current_page: bool = False,
) -> _QuestionRenderState:
    if state.y < 520 and not allow_current_page:
        state = _new_question_page(pdf, state)
    start_height = 80
    if state.blueprint.delivery_mode == "on-screen":
        # Keep the owner with its initial source and first response prompt.
        # Match the existing emitters' actual advances; written slots stay unchanged.
        start_height = 14 * len(_wrap(question.stem, 78)) + 8
        if question.stimulus and question.stimulus.kind != "external-skeleton":
            stimulus = question.stimulus
            start_height += _stimulus_height(stimulus) + 8
            if (
                question.style_id == "recursive_graph_traversal"
                and not show_answer_space
                and state.blueprint.assessment_kind == "full-paper"
            ):
                start_height += 155
        first = question.parts[0]
        prompt = first.prompt.replace("{q}", f"{question.number:02d}")
        first_height = 14 * len(_wrap(prompt, 58 if len(question.parts) != 1 else 70))
        first_height += 60 + 20 * len(first.options)
        start_height += max(92, first_height)
        if question.number in _PROGRAM_TASKS and start_height > state.y - BOTTOM:
            raise ValueError(
                "On-screen programming prompt must fit with its instructions"
            )
        if start_height > 724 - BOTTOM:
            raise ValueError(
                "On-screen initial question source/prompt exceeds one page"
            )
    state = _ensure_space(pdf, state, start_height)
    _draw_question_ref(pdf, 52, state.y, question.number)
    pdf.setFont(FONT, 11)
    single_part = len(question.parts) == 1
    if (
        question.stem.strip()
        or show_answer_space
        or not single_part
        or question.stimulus
    ):
        for line in _wrap(question.stem, 78):
            _draw_exam_text(pdf, 118, state.y, line)
            state.y -= 14
        state.y -= 8
    on_screen = (
        not show_answer_space and state.blueprint.assessment_kind == "full-paper"
    )
    graph_task = on_screen and question.style_id == "recursive_graph_traversal"
    if question.stimulus:
        if graph_task:
            state.y = _draw_traversal_graph(pdf, question.stimulus, state.y)
        state = _render_stimulus(pdf, question.stimulus, state, question.number)
        state.y -= 8
    for part in question.parts:
        if graph_task and part.label == "3":
            state = _new_question_page(pdf, state)
            _draw_question_continuation_heading(pdf, state, question.number)
        state = _render_part(
            pdf,
            question,
            part,
            state,
            draw_reference=not single_part,
            show_answer_space=show_answer_space,
        )
        if graph_task:
            state.y = _draw_graph_workspace(pdf, part, state.y)
        if on_screen and question.number in _PROGRAM_TASKS and part.label == "1":
            if question.number in (4, 12):
                state = _new_question_page(pdf, state)
                _draw_question_continuation_heading(pdf, state, question.number)
            _program_examples(pdf, state, question.number)
    written_bank = _is_written_topic_bank(state.blueprint)
    if state.blueprint.delivery_mode == "on-screen":
        # The last part already reserved the end marker. Do not start a
        # separate page for a written-paper totals box that is never drawn.
        return state
    if not written_bank:
        state = _ensure_space(pdf, state, 34)
    # The bank total box can move up the empty rail without crossing the rules.
    mark_box_y = max(state.y, BOTTOM + 42) if written_bank else state.y
    _mark_total_box(pdf, question.total_marks, mark_box_y)
    state.y -= 42
    return state


def _render_part(
    pdf: canvas.Canvas,
    question: Question,
    part: QuestionPart,
    state: _QuestionRenderState,
    *,
    draw_reference: bool = True,
    show_answer_space: bool = True,
) -> _QuestionRenderState:
    line_count = _answer_line_count(part)
    if part.sql_intent_id and state.blueprint.assessment_kind == "full-paper":
        # A statement needs room for its clauses alongside the printed schema.
        line_count = max(part.answer_lines, 2 * part.marks + 4)
    wrap_width = 58 if draw_reference else 70
    prompt_lines = _wrap(
        part.prompt.replace("{q}", f"{question.number:02d}"), wrap_width
    )
    response_is_in_stimulus = (
        question.style_id == "software_classification" and part.label == "1"
    )
    minimum_space = 92
    written_bank = _is_written_topic_bank(state.blueprint)
    written_answer = written_bank and show_answer_space
    trace_table = (
        written_answer
        and part.task_operation == "trace"
        and (
            len(part.response_slots) == 4
            or part.response_slots == ["arguments", "returns"]
        )
    )
    graph_task = written_answer and question.style_id == "data_structures_graph"
    vertices = "ABCD"
    matrix_rows = ""
    if graph_task:
        matrix_rows = "".join(v for v in vertices if f"row-{v}" in part.response_slots)
    cell = 22
    matrix_space = (len(matrix_rows) + 1) * cell + LINE_GAP if matrix_rows else 0
    if written_answer and line_count and not response_is_in_stimulus:
        # Keep traces and short graph tasks together. Longer prose answers
        # may continue once at least one rule fits below the prompt.
        rules = line_count if trace_table or graph_task else 1
        minimum_space = max(
            minimum_space,
            14 * len(prompt_lines)
            + 12
            + matrix_space
            + rules * LINE_GAP
            + ANSWER_RULE_FOOTER_RESERVE,
        )
    if not show_answer_space:
        # Prompt, choices, inter-part space and the final end label.
        minimum_space = 14 * len(prompt_lines) + 60 + 20 * len(part.options)
    state = _ensure_space(pdf, state, minimum_space)
    if draw_reference:
        _draw_question_ref(pdf, 52, state.y, question.number, part.label)
    pdf.setFont(FONT, 11)
    prompt_y = state.y
    for line in prompt_lines:
        _draw_exam_text(pdf, 118, prompt_y, line)
        prompt_y -= 14
    pdf.setFont(FONT_BOLD, 10)
    # On-screen marks sit below the prompt, clear of long code identifiers.
    mark_y = prompt_y + 14 if show_answer_space else prompt_y - 2
    pdf.drawRightString(
        534, mark_y, f"[{part.marks} mark{'s' if part.marks != 1 else ''}]"
    )
    state.y = mark_y - 26
    if matrix_rows:
        _draw_indexed_matrix(
            pdf,
            (118 + RIGHT - (len(vertices) + 1) * cell) / 2,
            state.y,
            cell,
            [[""] * len(vertices) for _ in matrix_rows],
            columns=vertices,
            row_labels=matrix_rows,
        )
        state.y -= matrix_space
    continuation_label = None
    if written_bank:
        reference = f"{question.number:02d}"
        if draw_reference:
            reference += f".{part.label}"
        continuation_label = f"Question {reference} continued"
    if part.options:
        for option in part.options:
            _lozenge(pdf, 124, state.y + 1)
            pdf.setFont(FONT_BOLD, 10)
            pdf.drawString(140, state.y, option.label)
            pdf.setFont(FONT, 10)
            pdf.drawString(160, state.y, option.text)
            state.y -= 20
    elif question.style_id == "truth_table_completion" and part.label == "1":
        pdf.setFont(FONT_BOLD, 10)
        pdf.drawString(118, state.y, "Space for working")
        state.y -= 24
        state = _answer_lines_paginated(pdf, state, part.answer_lines)
    elif response_is_in_stimulus:
        state.y -= 8
    elif not show_answer_space:
        # The section heading states the response location once.
        state.y -= 20
    elif trace_table:
        _draw_trace_table(pdf, state.y, part, (line_count - 1) * LINE_GAP)
        state.y -= line_count * LINE_GAP
    elif part.answer_unit:
        state = _answer_lines_paginated(
            pdf, state, line_count, continuation_label=continuation_label
        )
        pdf.setFont(FONT, 10)
        pdf.drawString(338, state.y + LINE_GAP, "Answer")
        pdf.line(382, state.y + LINE_GAP - 2, 455, state.y + LINE_GAP - 2)
        pdf.drawString(460, state.y + LINE_GAP, part.answer_unit)
    else:
        state = _answer_lines_paginated(
            pdf, state, line_count, continuation_label=continuation_label
        )
    state.y -= 6 if not show_answer_space else 14
    return state


def _bit_field_width(source: Stimulus) -> float | None:
    """Non-binary legacy rows use the ordinary table layout."""
    if len(source.rows) != 1:
        return None
    fields = source.rows[0]
    if not fields or len(fields) != len(source.headers):
        raise ValueError("Bit fields must match their column headers")
    if not all(re.fullmatch("[01]+", bits) for bits in fields):
        return None
    width = min(32.0, 390 / sum(map(len, fields)))
    if width < pdfmetrics.stringWidth("0", FONT_MONO, 12) or any(
        pdfmetrics.stringWidth(title, FONT_BOLD, 10) > len(bits) * width - 4
        for title, bits in zip(source.headers, fields, strict=True)
    ):
        raise ValueError("Bit field labels or digits exceed their available width")
    return width


def _printed_code(stimulus: Stimulus) -> str:
    if stimulus.sql_contract is not None:
        return render_sql_schema(stimulus.sql_contract)
    return stimulus.code


def _stimulus_height(stimulus: Stimulus) -> int:
    """Count the title and the full vertical advance of the chosen drawing routine."""
    kind = stimulus.kind
    if kind == "external-skeleton":
        return 0
    if kind == "bitgrid" and _bit_field_width(stimulus) is not None:
        return 18 + 68
    if kind in {"table", "bitgrid", "packet", "truth_table", "fsm"}:
        _, heights, _ = _table_layout(stimulus)
        height = 18 + sum(heights) + 8 + (104 if kind == "fsm" else 0)
        if height > 724 - BOTTOM:
            raise ValueError("Table stimulus does not fit inside one question page")
        return height
    if kind == "code":
        return 18 + 28 + 14 * max(1, len(_printed_code(stimulus).splitlines()))
    if kind == "classification":
        return 18 + 202 + 12 * sum(len(_wrap(note, 82)) for note in stimulus.lines)
    advances = {"logic": 224, "erd": 74, "network": 132, "optical": 182}
    return 18 + advances.get(kind, 13 * len(stimulus.lines))


def _render_stimulus(
    pdf: canvas.Canvas,
    stimulus: Stimulus,
    state: _QuestionRenderState,
    number: int | None = None,
) -> _QuestionRenderState:
    needed = _stimulus_height(stimulus)
    if not needed:
        return state
    if needed > 724 - BOTTOM:
        raise ValueError("Stimulus does not fit inside one question page")
    state = _ensure_space(pdf, state, needed)
    pdf.setFont(FONT_BOLD, 10)
    pdf.drawCentredString(282, state.y, stimulus.title)
    state.y -= 18
    if stimulus.kind == "bitgrid":
        state.y = _draw_bit_fields(pdf, stimulus, state.y)
    elif stimulus.kind in {"table", "packet", "truth_table"}:
        state.y = _draw_table(pdf, stimulus, 118, state.y)
    elif stimulus.kind == "code":
        state.y = _draw_code_box(pdf, _printed_code(stimulus), 118, state.y)
    elif stimulus.kind == "logic":
        state.y = _draw_logic_box(pdf, stimulus.diagram, 118, state.y)
    elif stimulus.kind == "erd":
        state.y = _draw_erd(pdf, stimulus.diagram, 118, state.y)
    elif stimulus.kind == "network":
        state.y = _draw_network_diagram(pdf, stimulus.diagram, 118, state.y)
    elif stimulus.kind == "classification":
        state.y = _draw_classification_diagram(pdf, stimulus, 118, state.y)
    elif stimulus.kind == "optical":
        state.y = _draw_optical_diagram(pdf, stimulus.diagram, 118, state.y)
    elif stimulus.kind == "fsm":
        state.y = _draw_fsm_stimulus(pdf, stimulus, 118, state.y, number)
    else:
        for line in stimulus.lines:
            _draw_exam_text(pdf, 118, state.y, line)
            state.y -= 13
    return state


def _table_cell_lines(
    value: str, font: str, width: float, size: int
) -> tuple[str, ...]:
    if pdfmetrics.stringWidth(value, font, size) <= width:
        return (value,)
    # Do not change significant spacing to make a cell fit. Existing short cells
    # retain their literal text; longer prose may break only between its words.
    if value != " ".join(value.split()):
        raise ValueError("Table cell cannot wrap without changing its spacing")
    lines: list[str] = []
    current = ""
    for word in value.split(" "):
        if pdfmetrics.stringWidth(word, font, size) > width:
            raise ValueError("Table cell contains a word wider than its column")
        candidate = f"{current} {word}" if current else word
        if current and pdfmetrics.stringWidth(candidate, font, size) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return tuple(lines)


def _table_layout(
    stimulus: Stimulus,
) -> tuple[list[list[tuple[str, ...]]], list[int], float]:
    cols = len(stimulus.headers)
    if not cols or any(len(row) > cols for row in stimulus.rows):
        raise ValueError("Table cells must have corresponding column headers")
    col_w = 390 / cols
    if col_w <= 8:
        raise ValueError("Table columns are too narrow for their text padding")
    truth = stimulus.kind == "truth_table"
    size, cell_height, leading = (11, 30, 13) if truth else (8, 20, 10)
    rows: list[list[tuple[str, ...]]] = []
    heights: list[int] = []
    for index, values in enumerate([stimulus.headers, *stimulus.rows]):
        font = FONT_BOLD if index == 0 else FONT
        lines = [
            _table_cell_lines(
                values[column] if column < len(values) else "", font, col_w - 8, size
            )
            for column in range(cols)
        ]
        rows.append(lines)
        heights.append(cell_height + leading * (max(map(len, lines)) - 1))
    return rows, heights, col_w


def _draw_bit_fields(pdf: canvas.Canvas, source: Stimulus, top: float) -> float:
    width = _bit_field_width(source)
    if width is None:
        return _draw_table(pdf, source, 118, top)
    fields = source.rows[0]
    x = 313 - sum(map(len, fields)) * width / 2
    pdf.saveState()
    for title, bits in zip(source.headers, fields, strict=True):
        span = width * len(bits)
        pdf.setFillColor(colors.HexColor("#eeeeee"))
        pdf.rect(x, top - 22, span, 22, fill=1)
        pdf.setFillColor(colors.black)
        pdf.setFont(FONT_BOLD, 10)
        pdf.drawCentredString(x + span / 2, top - 15, title)
        pdf.setFont(FONT_MONO, 12)
        for i, bit in enumerate(bits):
            pdf.rect(x + i * width, top - 50, width, 28)
            pdf.drawCentredString(x + (i + 0.5) * width, top - 40, bit)
        pdf.setLineWidth(1.4)
        pdf.rect(x, top - 50, span, 50)
        pdf.setLineWidth(0.6)
        x += span
    pdf.restoreState()
    return top - 68


def _draw_table(pdf: canvas.Canvas, stimulus: Stimulus, x: float, y: float) -> float:
    rows, heights, col_w = _table_layout(stimulus)
    if y - sum(heights) - 8 < BOTTOM:
        raise ValueError("Table does not fit above the question-page footer")
    pdf.setFillColor(colors.HexColor("#f4f4f4"))
    pdf.rect(x, y - heights[0], 390, heights[0], stroke=0, fill=1)
    pdf.setFillColor(colors.black)
    for r_index, row in enumerate(rows):
        row_h = heights[r_index]
        for c_index, lines in enumerate(row):
            pdf.rect(x + c_index * col_w, y - row_h, col_w, row_h, stroke=1, fill=0)
            pdf.setFont(FONT_BOLD if r_index == 0 else FONT, 8)
            for line_index, line in enumerate(lines):
                if stimulus.kind == "truth_table":
                    pdf.setFont(FONT_BOLD if r_index == 0 else FONT, 11)
                    pdf.drawCentredString(
                        x + (c_index + 0.5) * col_w, y - 19 - 13 * line_index, line
                    )
                else:
                    pdf.drawString(
                        x + c_index * col_w + 4, y - 14 - line_index * 10, line
                    )
        y -= row_h
    return y - 8


def _draw_fsm_stimulus(
    pdf: canvas.Canvas,
    stimulus: Stimulus,
    x: float,
    y: float,
    number: int | None = None,
) -> float:
    state_y = y - 54
    states = {
        "S0": (x + 56, state_y),
        "S1": (x + 195, state_y),
        "S2": (x + 334, state_y),
    }
    _draw_arrow(pdf, x + 2, state_y, x + 34, state_y)
    _draw_arrow(pdf, x + 80, state_y + 8, x + 171, state_y + 8, "1")
    toggle = int(["S1 (accept)", "S1", "S2"] in stimulus.rows)
    _draw_arrow(pdf, x + 219, state_y + 8, x + 310, state_y + 8, str(toggle))
    _draw_arrow(pdf, x + 310, state_y - 8, x + 219, state_y - 8, str(toggle))

    for label, (cx, cy) in states.items():
        pdf.circle(cx, cy, 22, stroke=1, fill=0)
        if label == "S1":
            pdf.circle(cx, cy, 18, stroke=1, fill=0)
        pdf.setFont(FONT_BOLD, 9)
        pdf.drawCentredString(cx, cy - 3, label)

    for state in ("S1", "S2"):
        _draw_fsm_self_loop(pdf, *states[state], str(1 - toggle))
    pdf.setFont(FONT, 8)
    pdf.drawCentredString(
        x + 195, state_y - 34, f"Figure {number}" if number else "Finite-state machine"
    )

    return _draw_table(pdf, stimulus, x, state_y - 50)


def _draw_fsm_self_loop(pdf: canvas.Canvas, cx: float, cy: float, label: str) -> None:
    width = 14
    edge_y = cy + math.sqrt(22**2 - width**2)
    control_y = cy + 54
    end_x = cx + width
    right_control = cx + 43
    pdf.bezier(
        cx - width, edge_y, cx - 43, control_y, right_control, control_y, end_x, edge_y
    )
    _draw_arrowhead(
        pdf, end_x, edge_y, math.atan2(edge_y - control_y, end_x - right_control)
    )
    pdf.setFont(FONT, 8)
    pdf.drawCentredString(cx, cy + 51, label)


def _draw_arrow(
    pdf: canvas.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    label: str = "",
) -> None:
    pdf.line(x1, y1, x2, y2)
    _draw_arrowhead(pdf, x2, y2, math.atan2(y2 - y1, x2 - x1))
    if label:
        pdf.setFont(FONT, 8)
        pdf.drawCentredString((x1 + x2) / 2, (y1 + y2) / 2 + 8, label)


def _draw_arrowhead(pdf: canvas.Canvas, x: float, y: float, angle: float) -> None:
    for offset in (-0.5, 0.5):
        pdf.line(
            x, y, x - 8 * math.cos(angle + offset), y - 8 * math.sin(angle + offset)
        )


def _draw_code_box(pdf: canvas.Canvas, code: str, x: float, y: float) -> float:
    lines = code.splitlines() or [code]
    width = 360
    gutter = 28
    h = 20 + 14 * len(lines)
    pdf.setFillColor(colors.HexColor("#f7f7f7"))
    pdf.rect(x, y - h, width, h, stroke=1, fill=1)
    pdf.setFillColor(colors.black)
    pdf.line(x + gutter, y, x + gutter, y - h)
    pdf.setFont(FONT_MONO, 8.5)
    cursor = y - 18
    for index, line in enumerate(lines, start=1):
        pdf.drawRightString(x + gutter - 7, cursor, str(index))
        # Do not silently drop the tail of a statement or a Boolean operator.
        pdf.saveState()
        pdf.translate(x + gutter + 8, cursor)
        available = width - gutter - 16
        text_width = pdfmetrics.stringWidth(line, FONT_MONO, 8.5)
        if text_width > available:
            pdf.scale(available / text_width, 1)
        _draw_exam_text(pdf, 0, 0, line)
        pdf.restoreState()
        cursor -= 14
    return y - h - 8


def _draw_logic_box(pdf: canvas.Canvas, expression: str, x: float, y: float) -> float:
    # Each input wire ends on the actual outline of its gate, including XOR.
    pdf.saveState()
    pdf.translate(x, y - 100)
    pdf.setLineWidth(1)
    pdf.setFont(FONT, 11)

    def wire(start: float, sy: float, end: float, ey: float) -> None:
        mid = (start + end) / 2
        pdf.lines([(start, sy, mid, sy), (mid, sy, mid, ey), (mid, ey, end, ey)])

    def gate(
        name: str, gx: float, cy: float, *pins: tuple[float, float]
    ) -> tuple[float, float]:
        left = gx
        right = gx + 54
        if name == "NOT":
            pdf.lines(
                [
                    (gx, cy - 15, gx, cy + 15),
                    (gx, cy + 15, right, cy),
                    (right, cy, gx, cy - 15),
                ]
            )
            wire(*pins[0], left, cy)
        else:
            if name in {"AND", "NAND"}:
                pdf.lines(
                    [
                        (gx, cy - 20, gx, cy + 20),
                        (gx, cy + 20, gx + 34, cy + 20),
                        (gx, cy - 20, gx + 34, cy - 20),
                    ]
                )
                pdf.arc(gx + 14, cy - 20, right, cy + 20, -90, 180)
            else:
                for offset in [0, -6] if name == "XOR" else [0]:
                    start = gx + offset
                    pdf.bezier(
                        start,
                        cy - 20,
                        start + 16,
                        cy - 20 / 3,
                        start + 16,
                        cy + 20 / 3,
                        start,
                        cy + 20,
                    )
                for side in (-1, 1):
                    edge = cy + 20 * side
                    pdf.bezier(gx, edge, gx + 28, edge, gx + 42, edge, right, cy)
                left += 9  # Cubic curve at t = 0.25 and 0.75
            wire(*pins[0], left, cy + 10)
            wire(*pins[1], left, cy - 10)
        if name in {"NOT", "NAND", "NOR"}:
            pdf.circle(right + 4, cy, 4)
            right += 8
        return right, cy

    a, b, c = (24, 64), (24, 0), (24, -64)
    for label, (_, cy) in zip("ABC", (a, b, c), strict=True):
        pdf.drawString(6, cy - 4, label)
    if expression == "A · (B + C̅)":
        inverted = gate("NOT", 57, -64, c)
        first = gate("OR", 158, -32, b, inverted)
        result = gate("AND", 268, 0, a, first)
    elif re.fullmatch(r"\(A [·⊕⊼⊽] B\) [·+⊕] C", expression):
        first_name, second_name = _logic_gate_names(expression)
        first = gate(first_name, 124, 32, a, b)
        result = gate(second_name, 268, 0, first, c)
    else:
        raise ValueError("Unsupported circuit expression")
    pdf.line(*result, 358, 0)
    pdf.drawString(365, -4, "X")
    pdf.restoreState()
    return y - 224


def _logic_gate_names(expression: str) -> list[str]:
    symbols = {
        "⊼": "NAND",
        "⊽": "NOR",
        "⊕": "XOR",
        "̅": "NOT",
        "¬": "NOT",
        "·": "AND",
        ".": "AND",
        "+": "OR",
    }
    return [symbols[character] for character in expression if character in symbols]


def _draw_erd(pdf: canvas.Canvas, diagram: str, x: float, y: float) -> float:
    names = ["CUSTOMER", "ORDER", "ORDER_ITEM", "PRODUCT"]
    cursor = x
    for idx, name in enumerate(names):
        pdf.rect(cursor, y - 42, 72, 30, stroke=1, fill=0)
        pdf.setFont(FONT_BOLD, 8)
        pdf.drawCentredString(cursor + 36, y - 31, name)
        if idx < len(names) - 1:
            pdf.line(cursor + 72, y - 27, cursor + 98, y - 27)
        cursor += 98
    pdf.setFont(FONT, 8)
    pdf.drawString(x, y - 60, diagram)
    return y - 74


def _draw_network_diagram(
    pdf: canvas.Canvas, diagram: str, x: float, y: float
) -> float:
    nodes = _network_nodes(diagram, x, y)
    for start, end in [
        ("Client", "Switch"),
        ("Laptop", "Switch"),
        ("Switch", "Router"),
        ("Router", "Server"),
    ]:
        if start in nodes and end in nodes:
            sx, sy = nodes[start]
            ex, ey = nodes[end]
            pdf.line(sx, sy, ex, ey)
    for label, (cx, cy) in nodes.items():
        pdf.setFillColor(colors.white)
        if label in {"Switch", "Router"}:
            pdf.rect(cx - 22, cy - 12, 44, 24, stroke=1, fill=1)
        else:
            pdf.roundRect(cx - 26, cy - 14, 52, 28, 4, stroke=1, fill=1)
        pdf.setFillColor(colors.black)
        pdf.setFont(FONT, 7.5)
        pdf.drawCentredString(cx, cy - 3, label)
    pdf.setFont(FONT, 8)
    pdf.drawString(x, y - 118, "Network diagram")
    return y - 132


def _draw_classification_diagram(
    pdf: canvas.Canvas,
    stimulus: Stimulus,
    x: float,
    y: float,
) -> float:
    data = candidate_stimulus_data(stimulus)
    links = data["links"]
    notes = data["lines"]
    if not isinstance(links, list) or len(links) < 4 or not isinstance(notes, list):
        raise ValueError("Incomplete classification diagram")
    application_one, application_two = links[2]["child"], links[3]["child"]
    # Draw box labels from top to bottom to match the printed layout.
    boxes = {
        application_one: (x + 258, y - 26, 112, 34),
        "1": (x + 110, y - 55, 112, 34),
        application_two: (x + 258, y - 70, 112, 34),
        "Software": (x, y - 104, 76, 34),
        "2": (x + 258, y - 126, 112, 34),
        "System software": (x + 110, y - 155, 112, 34),
        "Translators": (x + 258, y - 170, 112, 34),
    }
    for link in links:
        start, end = link["parent"], link["child"]
        sx, sy, sw, sh = boxes[start]
        ex, ey, _ew, eh = boxes[end]
        middle = (sx + sw + ex) / 2
        pdf.line(sx + sw, sy + sh / 2, middle, sy + sh / 2)
        pdf.line(middle, sy + sh / 2, middle, ey + eh / 2)
        pdf.line(middle, ey + eh / 2, ex, ey + eh / 2)
        pdf.line(ex - 4, ey + eh / 2 + 3, ex, ey + eh / 2)
        pdf.line(ex - 4, ey + eh / 2 - 3, ex, ey + eh / 2)
    for label, (bx, by, width, height) in boxes.items():
        pdf.rect(bx, by, width, height, stroke=1, fill=0)
        pdf.setFont(
            FONT_BOLD if label in {"Software", "1", "System software"} else FONT, 9.5
        )
        for line_index, line in enumerate(_wrap(label, 19)):
            pdf.drawCentredString(
                bx + width / 2,
                by + height / 2 + 3 - line_index * 10,
                line,
            )
    note_y = y - 190
    pdf.setFont(FONT, 9)
    for note in notes:
        for line in _wrap(note, 82):
            pdf.drawString(x, note_y, line)
            note_y -= 12
    return note_y - 12


def _draw_optical_diagram(
    pdf: canvas.Canvas,
    diagram: str,
    x: float,
    y: float,
) -> float:
    pdf.setFont(FONT, 8.5)
    pdf.drawString(x + 10, y - 16, f"Optical medium for {diagram}")
    pdf.circle(x + 190, y - 86, 66, stroke=1, fill=0)
    pdf.circle(x + 190, y - 86, 12, stroke=1, fill=0)
    pdf.arc(x + 138, y - 132, x + 242, y - 40, 20, 290)
    pdf.arc(x + 150, y - 120, x + 230, y - 52, 20, 290)
    pdf.line(x + 30, y - 154, x + 145, y - 104)
    pdf.line(x + 30, y - 154, x + 145, y - 73)
    pdf.setFont(FONT, 8)
    pdf.drawString(x + 2, y - 164, "laser")
    pdf.drawString(x + 250, y - 68, "spiral track")
    pdf.drawString(x + 250, y - 90, "pits and lands")
    return y - 182


def _network_nodes(diagram: str, x: float, y: float) -> dict[str, tuple[float, float]]:
    if diagram == "mesh-wan":
        return {
            "Client": (x + 36, y - 42),
            "Laptop": (x + 36, y - 86),
            "Switch": (x + 140, y - 64),
            "Router": (x + 238, y - 64),
            "Server": (x + 330, y - 64),
        }
    if diagram == "star-lan":
        return {
            "Client": (x + 44, y - 40),
            "Laptop": (x + 44, y - 90),
            "Switch": (x + 178, y - 64),
            "Router": (x + 290, y - 64),
            "Server": (x + 342, y - 104),
        }
    return {
        "Client": (x + 40, y - 64),
        "Laptop": (x + 40, y - 104),
        "Switch": (x + 152, y - 84),
        "Router": (x + 252, y - 84),
        "Server": (x + 340, y - 84),
    }


def _ensure_space(
    pdf: canvas.Canvas, state: _QuestionRenderState, height: float
) -> _QuestionRenderState:
    if state.y - height >= BOTTOM:
        return state
    return _new_question_page(pdf, state)


def _new_question_page(
    pdf: canvas.Canvas, state: _QuestionRenderState, *, standalone: bool = False
) -> _QuestionRenderState:
    _finish_question_page(pdf, state, turn_over=True)
    pdf.showPage()
    state.page += 1
    state.y = 724
    state.is_blank = False
    if not standalone:
        _draw_question_page_header(pdf, state.page, state.blueprint)
    return state


def _finish_question_page(
    pdf: canvas.Canvas, state: _QuestionRenderState, *, turn_over: bool = False
) -> None:
    on_screen = state.blueprint.delivery_mode == "on-screen"
    if turn_over and not state.is_blank and (not on_screen or state.page % 2):
        draw_aqa_turn_over(pdf, font=FONT)
    # Write footer text after the questions, without changing its printed location.
    if on_screen or not state.is_blank:
        _draw_question_page_footer(pdf, state.page, state.blueprint)


def _draw_question_ref(
    pdf: canvas.Canvas, x: float, y: float, number: int, part_label: str | None = None
) -> None:
    # Centre the reference cells on the first line of the prompt.
    y += 13
    digits = list(f"{number:02d}")
    cursor = x
    pdf.setFont(FONT_BOLD, 10)
    for digit in digits:
        pdf.rect(cursor, y - 16, 17, 16, stroke=1, fill=0)
        pdf.drawCentredString(cursor + 8.5, y - 12, digit)
        cursor += 17
    if part_label is not None:
        pdf.setFont(FONT_BOLD, 12)
        pdf.drawCentredString(cursor + 5, y - 13.6, ".")
        cursor += 10
        pdf.setFont(FONT_BOLD, 10)
        pdf.rect(cursor, y - 16, 17, 16, stroke=1, fill=0)
        pdf.drawCentredString(cursor + 8.5, y - 12, str(part_label))


def _answer_line_count(part: QuestionPart) -> int:
    if part.options:
        return 0
    if part.answer_unit:
        return max(
            part.answer_lines,
            5 if part.marks == 1 else 7 if part.marks == 2 else part.marks * 3,
        )
    if part.marks == 1:
        return max(part.answer_lines, 4)
    if part.marks == 2:
        return max(part.answer_lines, 7)
    if part.marks == 3:
        return max(part.answer_lines, 10)
    if part.marks == 4:
        return max(part.answer_lines, 15)
    if part.marks <= 6:
        return max(part.answer_lines, 20)
    if part.marks < 12:
        return max(part.answer_lines, 26)
    return max(part.answer_lines, 42)


def _is_written_topic_bank(blueprint: PaperBlueprint) -> bool:
    return (
        blueprint.assessment_kind == "question-bank"
        and blueprint.delivery_mode == "written"
    )


def _draw_trace_table(
    pdf: canvas.Canvas, top: float, part: QuestionPart, height: float
) -> None:
    # The two named-call traces ask for four results. The recursive trace
    # also has four rows, including the empty list, and awards credit for the
    # arguments themselves. Leave both columns blank in the writing area.
    left = "Argument" if "arguments" in part.response_slots else "Function call"
    header = 24
    row_height = (height - header) / 4
    width = (RIGHT - 118) / 2
    pdf.saveState()
    pdf.setFont(FONT_BOLD, 11)
    for column, label in enumerate((left, "Returned value")):
        x = 118 + column * width
        pdf.setFillColor(colors.HexColor("#f4f4f4"))
        pdf.rect(x, top - header, width, header, fill=1)
        pdf.setFillColor(colors.black)
        pdf.drawCentredString(x + width / 2, top - 16, label)
        for row in range(1, 5):
            pdf.rect(x, top - header - row * row_height, width, row_height)
    pdf.restoreState()


def _answer_lines_paginated(
    pdf: canvas.Canvas,
    state: _QuestionRenderState,
    count: int,
    *,
    continuation_label: str | None = None,
) -> _QuestionRenderState:
    remaining = count
    while remaining:
        # The first rule sits at the cursor. A rule exactly at the reserved
        # boundary still fits, including on pages with a fixed source layout.
        available = 1 + int(
            (state.y - (BOTTOM + ANSWER_RULE_FOOTER_RESERVE)) // LINE_GAP
        )
        if available <= 0:
            state = _new_question_page(pdf, state)
            if continuation_label:
                pdf.setFont(FONT_BOLD, 10)
                pdf.drawString(118, state.y, continuation_label)
                state.y -= 24
            continue
        lines = min(remaining, available)
        draw_solid_answer_rules(
            pdf,
            first_y=state.y,
            count=lines,
            style=AQA_CS_ANSWER_RULES,
        )
        state.y -= lines * LINE_GAP
        remaining -= lines
    return state


def _lozenge(pdf: canvas.Canvas, x: float, y: float) -> None:
    pdf.roundRect(x, y - 5, 11, 8, 4, stroke=1, fill=0)


def _mark_total_box(pdf: canvas.Canvas, marks: int, y: float) -> None:
    pdf.rect(547, y - 42, 32, 42, stroke=1, fill=0)
    pdf.line(551, y - 18, 575, y - 18)
    pdf.setFont(FONT_BOLD, 10)
    pdf.drawCentredString(563, y - 32, str(marks))


def _draw_extra_answer_page(
    pdf: canvas.Canvas,
    page: int,
    blueprint: PaperBlueprint,
    *,
    legal_notice: bool,
    end_of_questions: bool = False,
) -> None:
    pdf.showPage()
    draw_exam_page(
        pdf,
        ExamPageProfile(
            board="aqa",
            code=blueprint.paper_code,
            heading="Additional page, if required",
            variant="additional",
            legal_notice=legal_notice,
            end_of_questions=end_of_questions,
        ),
        width=AQA_A4[0],
        height=AQA_A4[1],
        font=FONT,
        bold_font=FONT_BOLD,
        page_number=page,
        include_footer=True,
        paint_background=False,
    )


def _mark_scheme_cover(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    draw_mark_scheme_cover(
        pdf,
        CoverProfile(
            board="aqa",
            subject="Computer Science",
            code=blueprint.paper_code,
            paper_title=_cover_title(blueprint),
            duration=(
                f"{blueprint.duration_minutes // 60} hours "
                f"{blueprint.duration_minutes % 60} minutes"
            ),
            total_marks=blueprint.total_marks,
        ),
        width=AQA_A4[0],
        height=AQA_A4[1],
        font=FONT,
        bold_font=FONT_BOLD,
    )


def _mark_scheme_intro(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    _ms_header(pdf, blueprint)
    y = 754
    pdf.setFont(FONT, 10)
    paragraphs = [
        (
            "This independent mark scheme supports consistent marking of Keldin's A-level Computer Science topic question bank."
            if blueprint.assessment_kind == "question-bank"
            else f"This independent mark scheme supports consistent marking of Keldin's A-level Computer Science Paper {blueprint.paper_number} practice assessment."
        ),
        "Apply the guidance positively. Award credit for what a response demonstrates, and do not deduct marks for an omission unless the question or guidance explicitly requires that element.",
        "The listed answers describe responses that are likely to earn credit. They are not exhaustive. Credit a technically correct alternative when it answers the precise question and is consistent with the stated scenario.",
        "Judge each response against the published marking guidance rather than against another candidate's work. The same standard must be applied throughout the script.",
        "Where a point is followed by an explanation, award the explanation mark only when the reasoning is technically valid and linked to the point made. Do not award the same mark twice for equivalent wording.",
        "Accept established technical terminology, unambiguous pseudocode and logically equivalent expressions. Minor spelling or grammatical errors should not prevent credit when the intended technical meaning is clear.",
        "For calculations, accept a correct answer obtained from valid working. If an earlier arithmetic error is carried forward consistently, award subsequent method marks where the method remains valid.",
        "For context-based questions, award application marks only when the response uses the named system, data or stakeholder to establish the relevant consequence. A generic statement that could apply unchanged to any scenario is not contextual application.",
        "For programming and algorithm questions, judge the logic of the whole response. Equivalent control structures, identifiers and data representations should be credited when they preserve the required behaviour.",
        "For diagram and table questions, labels must be sufficiently clear to establish the intended relationship. Neatness is not assessed unless ambiguity prevents the response from being interpreted.",
        "A response that contradicts an otherwise valid point cannot receive credit for that point. Ignore additional material only where it does not undermine or contradict the credited answer.",
        "This document is independent practice material. It is not produced, endorsed or approved by an examination board.",
    ]
    for paragraph in paragraphs:
        for line in _wrap(paragraph, 92):
            pdf.drawString(55, y, line)
            y -= 14
        y -= 10


def _mark_scheme_levels(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    _ms_header(pdf, blueprint)
    y = 754
    pdf.setFont(FONT_BOLD, 13)
    has_levels = any(
        part.marking.levels for q in blueprint.questions for part in q.parts
    )
    pdf.drawString(
        55,
        y,
        "Level of response marking instructions"
        if has_levels
        else "Point-based marking instructions",
    )
    y -= 26
    pdf.setFont(FONT, 10)
    paragraphs = [
        "Apply holistic instructions only to parts with explicitly declared levels. For every other part, use its stated creditworthy points and allocations up to the printed maximum.",
        "Begin with the lowest descriptor and work upwards. Select the highest level for which the response meets the descriptor as a whole; a response does not need to satisfy every phrase perfectly.",
        "Read the complete response before assigning a level. Isolated strengths or weaknesses should not outweigh the overall quality and consistency of the answer.",
        "A response may contain characteristics from adjacent levels. Use best fit: decide which descriptor most closely represents the answer, then use the mark within that level to reflect how securely it is met.",
        "Use the top of a level when the response meets the descriptor consistently, the middle when it meets it reasonably well, and the bottom when it only just satisfies the descriptor.",
        "Accurate knowledge alone is insufficient for the highest level where the question requires analysis or evaluation. The response must use that knowledge to address the particular issue or scenario.",
        "Developed analysis contains connected reasoning: a technical point is explained, its consequence is established and the consequence is related to the question.",
        "A balanced response considers material arguments on more than one side. Balance does not require equal space, but competing considerations must be treated seriously.",
        "A justified conclusion follows from the reasoning and evidence in the response. A conclusion that merely repeats the question or states an unsupported preference is not developed evaluation.",
        "Indicative content suggests valid routes through the question. It is not a checklist, and candidates may reach the highest level using different technically sound material.",
        "Do not cap a response because it uses terminology or examples different from those in the indicative content. Apply a cap only where the level descriptor itself is not met.",
        "When a response is on a boundary, consider precision, depth, relevance to the scenario and the extent to which its reasoning remains coherent from start to finish.",
        "If no part of a response is creditworthy, award zero. A blank response should be recorded as not attempted rather than as an attempted response worth zero.",
    ]
    if not has_levels:
        paragraphs = [
            "Award marks using the creditworthy points and allocations stated for each part, up to its printed maximum.",
            "Do not infer a level or mark band from a question's tariff or assessment objective.",
            "Credit technically correct equivalent solutions that meet the stated requirements. Do not award the same mark twice for equivalent wording.",
        ]
    for paragraph in paragraphs:
        for line in _wrap(paragraph, 94):
            pdf.drawString(55, y, line)
            y -= 14
        y -= 10


def _mark_scheme_annotations(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    _ms_header(pdf, blueprint)
    y = 754
    pdf.setFont(FONT_BOLD, 13)
    pdf.drawString(55, y, "Annotation used in the mark scheme")
    y -= 28
    pdf.setFont(FONT, 10)
    rows = [
        (";", "single mark point"),
        ("//", "alternative response"),
        ("A.", "acceptable creditworthy answer"),
        ("R.", "reject answer as not creditworthy"),
        ("NE.", "not enough for credit"),
        ("I.", "ignore"),
        ("ECF", "error carried forward"),
        ("MAX", "maximum mark available"),
        ("AO1", "knowledge and understanding"),
        ("AO2", "application and analysis"),
        ("AO3", "programming or practical problem solving"),
    ]
    for code, meaning in rows:
        pdf.setFont(FONT_BOLD, 10)
        pdf.drawString(70, y, code)
        pdf.setFont(FONT, 10)
        pdf.drawString(120, y, meaning)
        y -= 22
    y -= 10
    pdf.setFont(FONT_BOLD, 11)
    pdf.drawString(55, y, "Using the guidance")
    y -= 22
    pdf.setFont(FONT, 10)
    notes = [
        "A semicolon separates independently creditworthy points.",
        "Alternatives separated by // are different ways of earning the same mark.",
        "An acceptable answer illustrates wording that may be credited; it does not exclude an equivalent response.",
        "A rejected answer identifies a specific misconception or an answer that does not meet the question.",
        "Where a maximum is stated, stop awarding marks when that maximum has been reached.",
        "Apply error carried forward only when the later method is valid for the candidate's earlier result.",
    ]
    for note in notes:
        for line in _wrap(note, 88):
            pdf.drawString(70, y, line)
            y -= 14
        y -= 4


def _mark_scheme_examiner_notes(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    _ms_header(pdf, blueprint)
    y = 754
    pdf.setFont(FONT_BOLD, 12)
    pdf.drawString(55, y, "To Examiners:")
    y -= 28
    pdf.setFont(FONT, 10)
    paragraphs = [
        "A mark of 0 should be awarded where a candidate has attempted a question but failed to write anything creditworthy.",
        "Insert a hyphen when a candidate has not attempted a question, so that a distinction can be made between no response and nothing creditworthy.",
        "This mark scheme contains the correct responses candidates are most likely to give. Other valid responses are possible and should be credited.",
        "Where a candidate makes a valid point and then contradicts it, do not award the mark for that point.",
    ]
    for paragraph in paragraphs:
        for line in _wrap(paragraph, 94):
            pdf.drawString(
                70,
                y,
                "\u2022 " + line if line == _wrap(paragraph, 94)[0] else "  " + line,
            )
            y -= 14
        y -= 8


def _mark_scheme_table_header(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> float:
    _ms_header(pdf, blueprint)
    y = AQA_A4[1] - 85
    pdf.setFont(FONT_BOLD, 11)
    pdf.rect(43, y - 29, 513, 29, stroke=1, fill=0)
    for x in (71, 100, 511):
        pdf.line(x, y - 29, x, y)
    pdf.drawString(49, y - 12, "Qu")
    pdf.drawString(80, y - 12, "Pt")
    pdf.drawCentredString(305, y - 12, "Marking guidance")
    pdf.drawCentredString(533, y - 12, "Total")
    pdf.drawCentredString(533, y - 24, "marks")
    return y - 44


def _render_mark_scheme_part(
    pdf: canvas.Canvas,
    question: Question,
    part: QuestionPart,
    y: float,
    lines: _MarkSchemeLines,
    *,
    levels_only: bool = False,
) -> float:
    start_y = y
    pdf.setFont(FONT_BOLD, 11)
    pdf.drawString(49, y, f"{question.number:02d}")
    pdf.drawString(80, y, "" if levels_only else part.label)
    if not levels_only:
        pdf.drawRightString(548, y, str(part.marks))
    pdf.setFont(FONT_BOLD, 11)
    heading = (
        "Extended response levels" if levels_only else f"All marks {part.marking.ao}"
    )
    pdf.drawString(105, y, heading)
    y -= 15
    pdf.setFont(FONT, 11)
    for line in lines.credit:
        _draw_exam_text(pdf, 105, y, line)
        y -= 15
    for line in lines.levels:
        pdf.drawString(105, y, line)
        y -= 15
    if not levels_only:
        y = _draw_mark_scheme_answer_artifact(pdf, question, part, y)
    bottom = y - 5
    top = start_y + 10
    pdf.rect(43, bottom, 513, top - bottom, stroke=1, fill=0)
    for x in (71, 100, 511):
        pdf.line(x, bottom, x, top)
    return min(start_y - 34, y - 18)


def _draw_mark_scheme_answer_artifact(
    pdf: canvas.Canvas,
    question: Question,
    part: QuestionPart,
    y: float,
) -> float:
    if question.style_id == "recursive_graph_traversal" and part.label == "3":
        return _draw_adjacency_matrix_answers(
            pdf, y - 5, matrix=_full_cell_matrix(part)
        )
    if question.style_id == "recursive_graph_traversal" and part.label == "5":
        item = aqa_cs_solver_item(
            question.model_dump(mode="json"),
            part.model_dump(mode="json"),
            candidate_stimulus_data(question.stimulus),
        )
        trace = aqa_recursive_trace(item)
        return _draw_recursive_trace_answer(pdf, y - 5, trace) if trace else y
    if question.style_id == "finite_state_machine" and part.label == "1":
        return _draw_transition_table_answer(
            pdf, y - 5, AQA_PARITY_STEMS.index(question.stem)
        )
    return y


def _full_cell_matrix(part: QuestionPart) -> list[list[str]] | None:
    slots = {f"r{row}c{column}" for row in range(1, 7) for column in range(1, 7)}
    if set(part.response_slots) != slots:
        return None
    answers = part.marking.closed_answers
    if (
        len(part.response_slots) != len(slots)
        or set(answers) != slots
        or any(values not in (["0"], ["1"]) for values in answers.values())
    ):
        raise ValueError("Full-cell matrix answers must bind every binary cell")
    return [
        [answers[f"r{row}c{column}"][0] for column in range(1, 7)]
        for row in range(1, 7)
    ]


def _draw_indexed_matrix(
    pdf: canvas.Canvas,
    x: float,
    top: float,
    cell: int,
    values: list[list[str]],
    *,
    columns: str = "123456",
    row_labels: str = "123456",
) -> None:
    rows = [
        ["", *columns],
        *[[label, *row] for label, row in zip(row_labels, values, strict=True)],
    ]
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            header = r == 0 or c == 0
            x0, y0 = x + c * cell, top - (r + 1) * cell
            pdf.setFillColor(colors.HexColor("#d9d9d9") if header else colors.white)
            pdf.rect(x0, y0, cell, cell, stroke=1, fill=1)
            pdf.setFillColor(colors.black)
            pdf.setFont(FONT_BOLD if header else FONT, 10 if cell > 16 else 8)
            pdf.drawCentredString(x0 + cell / 2, y0 + cell / 2 - 3, value)


def _draw_adjacency_matrix_answers(
    pdf: canvas.Canvas, y: float, *, matrix: list[list[str]] | None = None
) -> float:
    edges = {(1, 2), (1, 4), (2, 3), (2, 5), (3, 6), (4, 5), (5, 6)}
    cell = 16
    size = cell * 7
    matrices = [
        ("Completed adjacency matrix", False),
        ("Alternative valid matrix", False),
        ("Alternative lower-triangle representation", True),
    ]
    if matrix is not None:
        matrices = matrices[:1]
    x = 245
    cursor = y
    for matrix_index, (title, lower_triangle_only) in enumerate(matrices):
        pdf.setFont(FONT, 9)
        pdf.drawString(145, cursor, title)
        top = cursor - 9
        if matrix is None:
            # Older tasks also accept the reversed ordering or a lower triangle.
            order = range(6, 0, -1) if matrix_index == 1 else range(1, 7)
            values = [
                [
                    ""
                    if lower_triangle_only and row < col
                    else str(int((min(row, col), max(row, col)) in edges))
                    for col in order
                ]
                for row in order
            ]
        else:
            values = matrix
        _draw_indexed_matrix(pdf, x, top, cell, values)
        cursor -= size + 24
    if matrix is None:
        pdf.setFont(FONT, 8)
        pdf.drawString(
            145,
            cursor + 8,
            "Award 1 mark for symmetry and 1 mark for every edge represented once.",
        )
    return cursor - 4


def _draw_recursive_trace_answer(
    pdf: canvas.Canvas, y: float, trace: RecursiveTrace
) -> float:
    def visited(count: int) -> str:
        return "{" + ", ".join(map(str, sorted(trace.additions[:count]))) + "}"

    rows = [
        (
            f"{current} / {trace.target}",
            visited(index),
            visited(index + 1),
            str(trace.found) if index == 0 else "",
        )
        for index, current in enumerate(trace.calls)
    ]
    widths = [90, 110, 125, 50]
    headers = ["Current / target", "visited on entry", "visited after step", "Returns"]
    row_height = 24
    x = 125
    pdf.setFont(FONT_BOLD, 9)
    for column, header in enumerate(headers):
        x0 = x + sum(widths[:column])
        pdf.setFillColor(colors.HexColor("#d9d9d9"))
        pdf.rect(x0, y - row_height, widths[column], row_height, stroke=1, fill=1)
        pdf.setFillColor(colors.black)
        pdf.drawString(x0 + 4, y - 16, header)
    pdf.setFont(FONT_MONO, 8)
    for row_index, row in enumerate(rows, start=1):
        for column, value in enumerate(row):
            x0 = x + sum(widths[:column])
            y0 = y - (row_index + 1) * row_height
            pdf.rect(x0, y0, widths[column], row_height, stroke=1, fill=0)
            pdf.drawString(x0 + 4, y0 + 8, value)
    return y - row_height * (len(rows) + 1) - 12


def _draw_transition_table_answer(pdf: canvas.Canvas, y: float, toggle: int) -> float:
    rows = [
        tuple("reject" if value == "-" else value for value in row)
        for row in aqa_parity_table(toggle)
    ]
    widths = [132, 105, 105]
    headers = ["Current state", "Input 0", "Input 1"]
    row_height = 25
    x = 125
    for row_index, row in enumerate([headers, *rows]):
        for column, value in enumerate(row):
            x0 = x + sum(widths[:column])
            y0 = y - (row_index + 1) * row_height
            pdf.setFillColor(
                colors.HexColor("#d9d9d9") if row_index == 0 else colors.white
            )
            pdf.rect(x0, y0, widths[column], row_height, stroke=1, fill=1)
            pdf.setFillColor(colors.black)
            pdf.setFont(FONT_BOLD if row_index == 0 else FONT, 8.5)
            pdf.drawString(x0 + 4, y0 + 8, value)
    return y - row_height * 4 - 12


def _ms_header(pdf: canvas.Canvas, blueprint: PaperBlueprint) -> None:
    pdf.setFont(FONT, 11)
    pdf.drawRightString(
        556,
        794,
        "MARK SCHEME \u2013 A-LEVEL COMPUTER SCIENCE \u2013 "
        f"{blueprint.paper_code} \u2013 {formatted_generation_series().upper()}",
    )
    pdf.setLineWidth(0.6)
    pdf.line(0, 774, 553, 774)
    pdf.line(0, 51, 553, 51)


def _finish_mark_scheme_page(pdf: canvas.Canvas) -> None:
    pdf.setFillColor(colors.black)
    pdf.setFont(FONT, 8)
    pdf.drawString(43, 35, str(pdf.getPageNumber()))
    pdf.showPage()


def _formatted_exam_date(blueprint: PaperBlueprint) -> str:
    return formatted_generation_date()


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > width and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


# Wrap 11 pt guidance to the measured 400 pt printable column.
def _wrap_scheme_text(text: str) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if pdfmetrics.stringWidth(candidate, FONT, 11) <= 400:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        while pdfmetrics.stringWidth(word, FONT, 11) > 400:
            cut = 1
            while (
                cut < len(word)
                and pdfmetrics.stringWidth(word[: cut + 1], FONT, 11) <= 400
            ):
                cut += 1
            lines.append(word[:cut])
            word = word[cut:]
        current = word
    if current:
        lines.append(current)
    return lines or [""]


# Original vector Boolean glyphs, with accessible Unicode ActualText.
#
# Bundled Arial-compatible fonts do not contain these three operators. Keep
# the symbols and their meaning instead of silently painting .notdef blanks.
def _draw_exam_text(pdf: canvas.Canvas, x: float, y: float, text: str) -> None:
    font, size_pt = pdf._fontname, pdf._fontsize
    for chunk in re.split(r"([⊕⊼⊽]|[A-Z]̅)", text):
        if re.fullmatch("[A-Z]̅", chunk):
            width = pdfmetrics.stringWidth(chunk[0], font, size_pt)
            pdf.saveState()
            pdf.addLiteral(f"/Span << /ActualText <FEFF{ord(chunk[0]):04X}0305> >> BDC")
            pdf.drawString(x, y, chunk[0])
            pdf.setLineWidth(0.7)
            pdf.line(x, y + size_pt * 0.84, x + width, y + size_pt * 0.84)
            pdf.addLiteral("EMC")
            pdf.restoreState()
            x += width
            continue
        if chunk not in {"⊕", "⊼", "⊽"}:
            pdf.drawString(x, y, chunk)
            x += pdfmetrics.stringWidth(chunk, font, size_pt)
            continue
        width, size = 9.0, 7.0
        pdf.saveState()
        pdf.addLiteral(f"/Span << /ActualText <FEFF{ord(chunk):04X}> >> BDC")
        # The space supplies a selectable text box; the vectors supply the ink.
        pdf.drawString(x, y, "  ")
        pdf.setLineWidth(0.7)
        if chunk == "⊕":
            pdf.circle(x + width / 2, y + size / 2, size / 2, stroke=1, fill=0)
            pdf.line(x + 2, y + size / 2, x + width - 2, y + size / 2)
            pdf.line(x + width / 2, y + 1, x + width / 2, y + size - 1)
        else:
            low, high = (0, size - 1) if chunk == "⊼" else (size - 1, 0)
            pdf.line(x + 1, y + low, x + width / 2, y + high)
            pdf.line(x + width / 2, y + high, x + width - 1, y + low)
            pdf.line(x + 1, y + size + 1, x + width - 1, y + size + 1)
        pdf.addLiteral("EMC")
        pdf.restoreState()
        x += width
