"""Geometry and failure boundaries for the AQA computing renderer."""

from io import BytesIO
from itertools import pairwise

import pytest
from cspapergen import render_pdf as layout
from cspapergen.generator import build_paper1_blueprint, build_paper2_blueprint
from cspapergen.models import MultipleChoiceOption, Stimulus
from cspapergen.syllabus import load_syllabus
from pypdf import PdfReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas


@pytest.fixture
def paper1():
    return build_paper1_blueprint(load_syllabus(), seed=42)[0]


@pytest.fixture
def paper2():
    return build_paper2_blueprint(load_syllabus(), seed=42)


@pytest.fixture
def pdf():
    return Canvas(BytesIO(), pagesize=layout.AQA_A4)


def pages(pdf):
    return PdfReader(BytesIO(pdf.getpdfdata())).pages


@pytest.mark.parametrize(
    "source,height,labels",
    [
        (Stimulus(kind="logic", diagram="(A · B) + C"), 242, ["A", "B", "C", "X"]),
        (
            Stimulus(kind="optical", diagram="DVD"),
            200,
            ["DVD", "laser", "spiral track", "pits and lands"],
        ),
        (
            Stimulus(kind="erd", diagram="Orders"),
            92,
            ["CUSTOMER", "ORDER_ITEM", "PRODUCT", "Orders"],
        ),
        (Stimulus(kind="code", code="print(1)\n" * 15), 256, ["print(1)"]),
        (
            Stimulus(kind="notes", lines=["First"] * 14 + ["Last"]),
            213,
            ["First", "Last"],
        ),
        (
            Stimulus(kind="bitgrid", headers=["A", "B"], rows=[["01", "11"]]),
            86,
            ["A", "B"],
        ),
        *[
            (
                Stimulus(kind="network", diagram=kind),
                150,
                ["Client", "Switch", "Laptop", "Router", "Server"],
            )
            for kind in ("mesh-wan", "star-lan", "other")
        ],
    ],
)
@pytest.mark.parametrize("short", [0, 1])
def test_complete_figure_moves_only_when_it_would_hit_footer(
    pdf, paper2, source, height, labels, short
):
    state = layout._QuestionRenderState(2, layout.BOTTOM + height - short, paper2)
    layout._render_stimulus(
        pdf, source.model_copy(update={"title": "Owned figure"}), state
    )
    assert state.page == 2 + short
    assert state.y == (724 - height if short else layout.BOTTOM)
    rendered = pages(pdf)
    assert len(rendered) == 1 + short
    if short:
        assert "Owned figure" not in rendered[0].extract_text()
    text = rendered[-1].extract_text()
    assert "Owned figure" in text
    assert all(label in text for label in labels)


@pytest.mark.parametrize(
    "source",
    [
        Stimulus(kind="bitgrid", headers=["Binary"], rows=[[]]),
        Stimulus(kind="bitgrid", headers=["A", "B"], rows=[["00"]]),
        Stimulus(kind="bitgrid", headers=["Long field name"], rows=[["0"]]),
        Stimulus(kind="code", code="line\n" * 44),
        Stimulus(kind="table", headers=["Key"], rows=[["v"]] * 32),
        Stimulus(kind="table", headers=["A"] * 49),
        Stimulus(kind="table", headers=["Key"], rows=[["repeated  spacing " * 12]]),
        Stimulus(kind="notes", lines=["line"] * 49),
        Stimulus(kind="classification", diagram="Browser|Editor", lines=["notes"] * 40),
    ],
)
def test_oversize_or_malformed_source_rejected_before_any_ink(pdf, paper2, source):
    state = layout._QuestionRenderState(2, 724, paper2)
    with pytest.raises(ValueError):
        layout._render_stimulus(pdf, source, state)
    assert (state.page, state.y) == (2, 724)
    assert not pages(pdf)


def test_truth_table_wraps_using_actual_font_and_distinct_baselines(pdf):
    heading = "Initial state before the next input value"
    source = Stimulus(
        kind="truth_table", headers=[heading, "B", "X"], rows=[["0", "1", ""]]
    )
    rows, heights, width = layout._table_layout(source)
    lines = rows[0][0]
    assert len(lines) > 1 and " ".join(lines) == heading
    assert all(stringWidth(line, layout.FONT_BOLD, 11) <= width - 8 for line in lines)
    bottom = layout._draw_table(pdf, source, 118, 700)
    assert bottom == 700 - sum(heights) - 8
    positions = {}

    def remember(text, _cm, tm, _font, _size):
        if text.strip() in lines:
            positions[text.strip()] = tm[5]

    pages(pdf)[0].extract_text(visitor_text=remember)
    assert set(positions) == set(lines)
    for a, b in pairwise(lines):
        assert positions[a] - positions[b] >= 12
    assert positions[lines[-1]] > 700 - heights[0]


def test_program_and_source_are_kept_with_their_prompts(pdf, paper1):
    for number, error in ((1, "initial question"), (4, "programming prompt")):
        question = paper1.questions[number - 1]
        question.stem = "Long candidate text " * 300
        state = layout._QuestionRenderState(2, 724, paper1)
        with pytest.raises(ValueError, match=error):
            layout._render_question(pdf, question, state, show_answer_space=False)
    assert not pages(pdf)


def test_graph_and_adjacency_list_move_with_the_prompt(pdf, paper1):
    state = layout._QuestionRenderState(2, 500, paper1)
    question = paper1.questions[2]
    question.parts = question.parts[:1]
    question.stem = "Study this graph."
    question.parts[0].prompt = "Identify the starting vertex."
    question.stimulus.title = "Vertex listing"
    layout._render_question(
        pdf, question, state, show_answer_space=False, allow_current_page=True
    )
    result = pages(pdf)
    assert len(result) == 2
    assert "Study this graph." not in result[0].extract_text()
    text = result[1].extract_text()
    for item in (question.stem, question.stimulus.title, question.parts[0].prompt):
        assert item in text


def test_legacy_bitgrid_and_code_box_preserve_all_source_text(pdf, paper2):
    state = layout._QuestionRenderState(2, 724, paper2)
    table = Stimulus(kind="bitgrid", headers=["Input"], rows=[["unknown"]])
    layout._render_stimulus(pdf, table, state)
    line = "input = " + ("A" * 120) + " + finalToken"
    layout._render_stimulus(pdf, Stimulus(kind="code", code=line), state)
    text = pages(pdf)[0].extract_text()
    assert "Input" in text and "unknown" in text and line in text


def test_multiple_choice_retains_order_without_printing_key(pdf, paper2):
    question = paper2.questions[3]
    part = question.parts[0]
    part.options = [
        MultipleChoiceOption(label="A", text="Compiler"),
        MultipleChoiceOption(label="B", text="Assembler"),
    ]
    part.correct_option = "B"
    part.marking.points = ["private key"]
    assert layout._answer_line_count(part) == 0
    state = layout._QuestionRenderState(2, 380, paper2)
    layout._render_question(pdf, question, state, show_answer_space=True)
    text = pages(pdf)[1].extract_text()
    assert text.index("Compiler") < text.index("Assembler")
    assert "private key" not in text


@pytest.mark.parametrize("paper", ["paper1", "paper2"])
def test_truncated_full_paper_and_mark_scheme_are_both_rejected(
    tmp_path, request, paper
):
    blueprint = request.getfixturevalue(paper)
    blueprint.questions.pop()
    for render in (layout.render_question_paper, layout.render_mark_scheme):
        output = tmp_path / "incomplete.pdf"
        with pytest.raises(ValueError, match=r"question count|requires Questions"):
            render(blueprint, output)
        assert not output.exists()


@pytest.mark.parametrize("paper", ["paper1", "paper2"])
def test_oversized_credit_is_rejected_instead_of_clipped(pdf, request, paper):
    blueprint = request.getfixturevalue(paper)
    blueprint.questions[0].parts[0].marking.accept = ["A detailed alternative."] * 50
    render = (
        layout._render_paper1_mark_scheme_pages
        if paper == "paper1"
        else layout._render_paper2_mark_scheme_pages
    )
    with pytest.raises(ValueError, match="marking guidance exceeds a page"):
        render(pdf, blueprint)


def test_scheme_breaks_before_next_part_without_losing_credit(pdf, paper2):
    paper2.questions = paper2.questions[:1]
    question = paper2.questions[0]
    question.parts = question.parts[:2]
    for part, marker in zip(question.parts, ("Alpha", "Beta"), strict=True):
        part.marking.accept = [f"{marker} alternative {i}" for i in range(22)]
    layout._render_generic_mark_scheme_pages(pdf, paper2)
    first, second = pages(pdf)
    assert "Alpha alternative 21" in first.extract_text()
    assert "Beta alternative 0" not in first.extract_text()
    assert "Beta alternative 21" in second.extract_text()


def test_overlong_identifiers_wrap_without_truncation():
    token = "LongName123" * 45
    lines = layout._wrap_scheme_text(token)
    assert "".join(lines) == token
    assert all(stringWidth(line, layout.FONT, 11) <= 400 for line in lines)


def test_example_solution_limits(pdf, paper1):
    with pytest.raises(ValueError, match="checks exceed"):
        layout._draw_program_checks(pdf, 4, 104)
    paper1.program_record_name = "Record" * 24
    with pytest.raises(ValueError, match="line exceeds"):
        layout._draw_paper1_reference_solution_page(pdf, paper1, paper1.questions[10])


def test_fixed_slot_rejects_extra_parts_and_overflow(pdf, paper2):
    question = paper2.questions[3]
    state = layout._QuestionRenderState(2, 724, paper2)
    part = question.parts.pop()
    with pytest.raises(ValueError, match="part count"):
        layout._render_paper2_question(pdf, question, state, 2, 2)
    part.answer_lines = 42
    question.parts.append(part)
    with pytest.raises(ValueError, match="fixed page range"):
        layout._render_paper2_question(pdf, question, state, 2, 2)


def test_spare_page_keeps_question_identity_and_instructions(pdf, paper2):
    state = layout._QuestionRenderState(2, 724, paper2)
    layout._draw_question_continuation(pdf, state, 8)
    assert state.y >= layout.BOTTOM
    pdf.showPage()
    layout._draw_assembly_support_page(pdf, state, page_offset=1)
    first, second = pages(pdf)
    assert "Question 8 continued" in first.extract_text()
    text = second.extract_text()
    for heading in ("Program 1 continued", "Initialisation", "Loop", "Termination"):
        assert heading in text


def test_missing_historical_examples_do_not_invent_a_source(pdf, paper1):
    state = layout._QuestionRenderState(2, 724, paper1)
    paper1.questions[10].stimulus = None
    layout._program_examples(pdf, state, 9)
    layout._draw_sql_reference(
        pdf, state, Stimulus(kind="code"), paper1.questions[0].parts[0]
    )
    assert state.y == 724
    assert not pages(pdf)


def test_missing_truth_rows_and_unknown_operators_are_rejected(pdf, paper2):
    state = layout._QuestionRenderState(2, 724, paper2)
    question = paper2.questions[8]
    question.stimulus = None
    with pytest.raises(ValueError, match="printed input rows"):
        layout._draw_truth_source(pdf, question, state, repeated=False)
    with pytest.raises(ValueError, match="Unsupported circuit expression"):
        layout._render_stimulus(pdf, Stimulus(kind="logic", diagram="A ? B"), state)


def test_screen_blank_page_has_no_writing_instructions(pdf, paper1):
    state = layout._QuestionRenderState(2, 724, paper1)
    layout._draw_intentionally_blank_page(pdf, state, do_not_write=True)
    assert state.is_blank
    assert (
        pages(pdf)[0].extract_text().strip()
        == "There are no questions printed on this page"
    )


def test_bank_cover_fallback_and_whole_hour_duration(pdf, paper2):
    paper2.assessment_kind = "question-bank"
    paper2.duration_minutes = 60
    paper2.title = "Short legacy title"
    assert layout._cover_title(paper2) == "Topic Question Bank"
    layout._cover_page(pdf, paper2)
    assert "Time allowed: 1 hour" in pages(pdf)[0].extract_text()


def test_single_assembly_task_keeps_both_reference_pages(pdf, paper2, monkeypatch):
    paper2.questions = paper2.questions[-1:]
    paper2.questions[0].parts[0].answer_lines = 1
    paper2.questions[0].parts[0].marks = 1
    monkeypatch.setattr(layout, "PAPER2_QUESTION_PAGE_ALLOCATION", (3,))
    state = layout._QuestionRenderState(2, 724, paper2)
    layout._render_paper2_question_pages(pdf, paper2, state)
    rendered = pages(pdf)
    assert "Program 1 continued" in rendered[1].extract_text()
    assert "Standard assembly language instruction set" in rendered[2].extract_text()


@pytest.mark.parametrize("lines", [1, 28])
def test_paper_two_slot_includes_total_and_any_continuation(
    pdf, paper2, monkeypatch, lines
):
    question = paper2.questions[3]
    question.stem = "Check the answer."
    question.parts[0].prompt = "Show your working."
    question.parts[0].answer_lines = lines
    paper2.questions = [question]
    state = layout._QuestionRenderState(2, 724, paper2)
    if lines == 1:
        monkeypatch.setattr(layout, "PAPER2_QUESTION_PAGE_ALLOCATION", (2,))
        layout._render_paper2_question_pages(pdf, paper2, state)
        assert "Question 4 continued" in pages(pdf)[1].extract_text()
    else:
        monkeypatch.setattr(layout, "PAPER2_QUESTION_PAGE_ALLOCATION", (1,))
        with pytest.raises(ValueError, match="overflowed"):
            layout._render_paper2_question_pages(pdf, paper2, state)


def test_legacy_paper_number_uses_generic_scheme(tmp_path, paper2):
    paper2.paper_number = "legacy"
    paper2.questions = paper2.questions[3:4]
    path = tmp_path / "scheme.pdf"
    layout.render_mark_scheme(paper2, path)
    assert "Mark" in PdfReader(path).pages[-1].extract_text()
