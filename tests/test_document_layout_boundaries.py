"""Exercise document pagination, printed geometry, and publication failure paths."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from reportlab.lib.colors import black
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph

from Backend.Core import document_dsl as dsl
from Backend.Core import pdf
from Backend.Core.document_dsl import reportlab_backend, reportlab_flowables
from Backend.Core.document_dsl.text_layout import wrap_text


def document(*components):
    return dsl.DocumentSpec(
        "aqa",
        dsl.DocumentRole.QUESTION_PAPER,
        tuple(
            dsl.PageSpec(dsl.PageRole.QUESTION, (component,))
            for component in components
        ),
        dsl.DocumentMetadata("Practice", "Keldin"),
    )


def render(tmp_path, *components):
    plan = dsl.Paginator().layout(document(*components))
    path = tmp_path / "paper.pdf"
    evidence = dsl.ReportLabBackend().render(plan, path)
    assert evidence.page_count == len(plan.pages)
    return pdf.open(path)


def test_pages_preserve_marks_descriptors_diagrams_and_continuation_space(tmp_path):
    with render(
        tmp_path,
        dsl.MarkBox(9),
        dsl.LevelTable((("3", "Detailed analysis", "7–9"),)),
        dsl.Graph("Quantity", "Price", ((0, 1), (1, 0), (2, 0))),
        dsl.Diagram("logic", ("A", "AND", "Q"), ((0, 1), (1, 2))),
        dsl.Diagram("empty", (), ()),
        dsl.ContinuationPage("Working", lines=12),
        dsl.BlankPage(),
    ) as doc:
        marks, levels, graph, diagram, empty, continuation, blank = doc
        assert "9" in marks.get_text().split()
        assert "Detailed analysis" in levels.get_text()
        assert {"Price", "Quantity"} <= set(graph.get_text().split())
        assert len(graph.get_drawings()) == 3
        assert {"A", "AND", "Q"} <= set(diagram.get_text().split())
        assert not empty.get_drawings()
        assert "Working" in continuation.get_text()
        assert len(continuation.get_drawings()) == 12
        assert "BLANK PAGE" in blank.get_text()


def test_continuation_uses_a_whole_page_even_after_a_question(tmp_path):
    spec = document(dsl.QuestionBlock("1", "Explain.", 4))
    page = spec.pages[0]
    spec = replace(
        spec,
        pages=(replace(page, components=(*page.components, dsl.ContinuationPage())),),
    )
    plan = dsl.Paginator().layout(spec)
    assert len(plan.pages) == 2
    assert plan.pages[1].boxes[0].height == plan.profile.content_frame.height
    path = tmp_path / "continued.pdf"
    dsl.ReportLabBackend().render(plan, path)
    with pdf.open(path) as doc:
        assert "Extra space" not in doc[0].get_text()
        assert "Extra space" in doc[1].get_text()
        assert min(stroke["rect"].y0 for stroke in doc[1].get_drawings()) > 48


def test_excess_continuation_rules_never_cross_the_footer():
    with pytest.raises(dsl.PaginationError, match="cannot fit"):
        dsl.Paginator().layout(document(dsl.ContinuationPage(lines=100)))


def test_split_questions_keep_label_clear_and_print_marks_once(tmp_path):
    prompt = "Describe the reason for this change. " * 300
    with render(tmp_path, dsl.QuestionBlock("01.2", prompt, 6)) as doc:
        assert len(doc) >= 3
        text = " ".join(page.get_text() for page in doc)
        assert text.count("[6 marks]") == 1
        assert "[0 marks]" not in text
        assert text.count("Describe") == 300
        for i in range(1, len(doc)):
            words = doc[i].get_text("words")
            (label,) = [word for word in words if word[4] == "continued"]
            prompt_words = [
                w
                for w in words
                if abs(w[1] - label[1]) < 2 and w[4] not in {"continued", "01.2"}
            ]
            assert prompt_words and min(w[0] for w in prompt_words) > label[2]


@pytest.mark.parametrize("edge", [(2, 0), (1, 0), (0, 2), (1, 1)])
def test_connections_do_not_cross_node_labels(tmp_path, edge):
    with render(tmp_path, dsl.Diagram("logic", ("A", "AND", "Q"), (edge,))) as doc:
        drawings = doc[0].get_drawings()
        boxes = [d["rect"] for d in drawings if d["items"][0][0] == "re"]
        lines = [d["rect"] for d in drawings if d["items"][0][0] == "l"]
        assert len(boxes) == 3 and lines
        for line in lines:
            for box in boxes:
                assert (
                    line.x1 <= box.x0 + 0.01
                    or line.x0 >= box.x1 - 0.01
                    or line.y1 <= box.y0 + 0.01
                    or line.y0 >= box.y1 - 0.01
                )


def test_instruction_break_avoids_both_orphans_and_gratuitous_splits():
    profile = dsl.board_profile("aqa")

    def split(items, lines):
        block = dsl.InstructionBlock("Instructions", items)
        available = dsl.Size(
            profile.content_frame.width,
            dsl.Length((lines + 1) * profile.fonts.body.leading.pt + 9),
        )
        return block, block.split(profile, available)

    for items, lines in [
        (("one", "two"), 1),
        (("one", "two"), 4),
        (("one", "two\nthree"), 2),
        (("one", "two", "three"), 2),
    ]:
        block, parts = split(items, lines)
        assert parts == (None, block)
    block, (left, right) = split(("one", "two", "three", "four"), 3)
    assert left.items == block.items[:2]
    assert right.items == block.items[2:]


def test_fragment_boundaries_leave_short_or_fitting_blocks_whole():
    profile = dsl.board_profile("aqa")
    width = profile.content_frame.width
    unit = profile.answer_line_height.pt
    for lines in (2, 7, 14):
        space = dsl.AnswerSpace(7)
        assert space.split(
            profile, dsl.Size(width, dsl.Length(unit * lines + 0.1))
        ) == (None, space)
    assert (
        dsl.AnswerSpace(5).split(profile, dsl.Size(width, dsl.Length(unit * 4.1)))[0]
        is None
    )
    short = dsl.QuestionBlock("1", "Give one reason.", 1)
    long = replace(
        short, prompt="Explain the price change and give three supporting reasons."
    )
    for block, height in [(short, 200), (long, 20), (long, 200)]:
        assert block.split(profile, dsl.Size(width, dsl.Length(height))) == (
            None,
            block,
        )
    assert dsl.SchemeGrid(("Item", "Credit"), ()).column_weights() == (0.5, 0.5)


@pytest.mark.parametrize(
    "make",
    [
        lambda: dsl.Length(-1),
        lambda: dsl.AnswerSpace(0),
        lambda: dsl.AnswerSpace(3, minimum_fragment_lines=0),
        lambda: dsl.ContinuationPage(lines=0),
        lambda: dsl.InstructionBlock(
            "Instructions", ("Read",), minimum_lines_after_heading=0
        ),
        lambda: dsl.AnswerSpace(2, line_height=dsl.Length(0)),
        lambda: dsl.QuestionBlock("1", "Explain", -1),
        lambda: dsl.Table(("a", "b"), (("a",),)),
        lambda: document(),
        lambda: dsl.renderer_contract("aqa", roles=()),
        lambda: dsl.renderer_contract(
            "ocr",
            roles=(dsl.DocumentRole.INSERT,),
            vector_components=("Graph", "Graph"),
        ),
        lambda: wrap_text("a", font="Helvetica", size=8, width=0),
        lambda: wrap_text("a", font="Helvetica", size=float("nan"), width=10),
    ],
)
def test_invalid_primitives_are_rejected(make):
    with pytest.raises(ValueError):
        make()


def test_identity_width_and_operation_budget_are_checked_before_drawing():
    with pytest.raises(KeyError, match="unknown board"):
        dsl.board_profile("missing")
    spec = document(dsl.MarkBox(3, width=dsl.Length(800)))
    with pytest.raises(dsl.PaginationError, match="page width"):
        dsl.Paginator().layout(spec)
    with pytest.raises(dsl.PaginationError, match="watchdog"):
        dsl.Paginator(max_operations=0).layout(spec)


def test_overlong_fraction_preserves_text_without_overflowing_drawing():
    text = "Capital " * 14 + "Employed ÷ Revenue"
    answer = reportlab_flowables._choice_answer(text, ParagraphStyle("formula"), black)
    assert isinstance(answer, Paragraph)
    assert answer.getPlainText() == text


@pytest.mark.parametrize(
    "failure,exception",
    [
        ("budget", ValueError),
        ("timeout", TimeoutError),
        ("invalid_pdf", ValueError),
        ("component", TypeError),
        ("weights", ValueError),
    ],
)
def test_failed_render_preserves_previous_output(
    tmp_path, monkeypatch, failure, exception
):
    path = tmp_path / "previous.pdf"
    path.write_bytes(b"previous")
    backend = dsl.ReportLabBackend()
    plan = dsl.Paginator().layout(
        document(dsl.SchemeGrid(("Question", "Credit"), (("1", "2"),)))
    )
    if failure == "budget":
        backend.max_render_seconds = 0
    elif failure == "timeout":
        clock = iter((0, 32))
        monkeypatch.setattr(
            reportlab_backend, "time", SimpleNamespace(monotonic=lambda: next(clock))
        )
    elif failure == "invalid_pdf":
        invalid = MagicMock()
        invalid.__enter__.return_value.is_pdf = False
        monkeypatch.setattr(reportlab_backend.pdf_engine, "open", lambda _: invalid)
    elif failure == "component":
        page = plan.pages[0]
        box = replace(page.boxes[0], component=object())
        plan = replace(plan, pages=(replace(page, boxes=(box,)),))
    else:
        monkeypatch.setattr(dsl.SchemeGrid, "column_weights", lambda self: (0.5, 0.3))
    with pytest.raises(exception):
        backend.render(plan, path)
    assert list(tmp_path.iterdir()) == [path]
    assert path.read_bytes() == b"previous"


@pytest.mark.parametrize(
    "diagram",
    [
        dsl.Diagram("logic", ("A", "Q"), ((0, 2),)),
        dsl.Diagram("logic", ("X" * 200, "Q"), ((0, 1),)),
    ],
)
def test_invalid_connections_and_unprintable_labels_fail_closed(tmp_path, diagram):
    with pytest.raises(ValueError, match="diagram"):
        render(tmp_path, diagram)
    assert not list(tmp_path.iterdir())
