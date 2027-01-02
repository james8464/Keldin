"""Printed evidence and page budgets for AQA Economics."""

from itertools import pairwise
from pathlib import Path

import pytest
from aqaecongen import render_pdf as renderer
from aqaecongen.generator import VISUAL_SPECS
from aqaecongen.written_tasks import PROFILES
from reportlab.graphics.shapes import Drawing, Line, PolyLine, String
from reportlab.platypus import Paragraph, Table

from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedPaper,
    GeneratedQuestion,
    GeneratedSection,
)


def question(number: int, marks: int = 1) -> GeneratedQuestion:
    return GeneratedQuestion(
        rule_id="index",
        number=str(number),
        marks=marks,
        kind="data_response",
        command_word="Calculate",
        topic_id="4.1",
        prompt="Calculate the change in the index.",
        mark_scheme=["Use the initial value.", "Show the percentage change."],
    )


def context_paper() -> GeneratedPaper:
    questions = [question(n, marks) for n, marks in enumerate((2, 4, 9, 25), 1)]
    option = GeneratedOption(id="c", title="Context 1", questions=questions)
    return GeneratedPaper(
        paper_id="paper_1",
        paper_code="7136/1",
        title="Economics",
        duration_minutes=120,
        total_marks=80,
        seed=7,
        sections=[
            GeneratedSection(
                id="a", title="Context", instructions="", options=[option]
            ),
            GeneratedSection(id="b", title="Essays", instructions="", options=[]),
        ],
    )


def test_no_standalone_sources_for_paper_one(tmp_path: Path) -> None:
    path = tmp_path / "unused" / "sources.pdf"
    with pytest.raises(ValueError, match="only Paper 3"):
        renderer.render_source_booklet(context_paper(), path)
    assert not path.parent.exists()


def test_oversized_opening_splits_before_second_question() -> None:
    paper = context_paper()
    opening = paper.sections[0].options[0].questions[:2]
    for item in opening:
        item.mark_scheme = ["Credit an explanation of higher prices. " * 75]
    pages = renderer._paper_one_two_mark_scheme_pages(paper)
    assert len(pages) == 9
    assert renderer._scheme_page_fits(pages[3])
    assert renderer._scheme_page_fits(pages[4])
    assert not renderer._scheme_page_fits(pages[3] + pages[4])
    heading = pages[3][0]
    assert isinstance(heading, Paragraph)
    assert heading.getPlainText() == "Context 1 · Total: 40 marks"


def test_unsplittable_point_reports_question_number() -> None:
    item = question(7)
    item.mark_scheme = ["Unbroken guidance. " * 500]
    with pytest.raises(ValueError, match="question 7 exceeds the page budget"):
        renderer._scheme_question_pages(item)


def test_non_level_notes_do_not_create_empty_rows() -> None:
    table = renderer._question_level_table(
        ["Indicative content", "Level 1 (1-2): Supply & demand"]
    )
    assert len(table._cellvalues) == 2
    assert [cell.getPlainText() for cell in table._cellvalues[1]] == [
        "Level 1",
        "Supply & demand",
        "1-2",
    ]


def test_non_essay_title_and_chart_precede_questions() -> None:
    option = GeneratedOption(
        id="c",
        title="Context 1: Prices & costs",
        chart_title="Price index",
        chart_labels=["2023", "2024", "2025"],
        chart_values=[100, 110, 105],
        questions=[question(1)],
    )
    parts = renderer._written_option(option)
    assert isinstance(parts[0], Paragraph)
    assert parts[0].getPlainText() == option.title
    assert isinstance(parts[2], Drawing)
    assert parts[2].width > 0 and parts[2].height > 0


@pytest.mark.parametrize(
    ("topic", "labels"),
    [
        ("4.1", {"Price", "Quantity", "D", "S"}),
        ("4.2", {"Price level", "Real output", "AD", "SRAS"}),
    ],
)
def test_unshifted_diagrams_label_both_axes_and_curves(
    topic: str, labels: set[str]
) -> None:
    item = question(3)
    item.topic_id = topic
    diagram = renderer._mcq_visual(item)
    assert isinstance(diagram, Drawing)
    text = [node for node in diagram.contents if isinstance(node, String)]
    assert {node.text for node in text} == {"Figure 3", *labels}
    assert text == sorted(text, key=lambda node: (-node.y, node.x))


def assert_labels_clear_of_lines(diagram: Drawing) -> None:
    labels = [node for node in diagram.contents if isinstance(node, String)]
    assert labels == sorted(labels, key=lambda node: (-node.y, node.x))
    for node in diagram.contents:
        if isinstance(node, Line):
            points = [(node.x1, node.y1), (node.x2, node.y2)]
        elif isinstance(node, PolyLine):
            points = list(zip(node.points[::2], node.points[1::2], strict=True))
        else:
            continue
        for start, end in pairwise(points):
            (x1, y1), (x2, y2) = sorted((start, end))
            for label in labels:
                left, bottom, right, top = label.getBounds()
                if right < x1 or left > x2:
                    continue
                # Clip each segment to the label's horizontal extent.
                low, high = y1, y2
                if x2 != x1:
                    slope = (y2 - y1) / (x2 - x1)
                    low = y1 + slope * (max(left, x1) - x1)
                    high = y1 + slope * (min(right, x2) - x1)
                assert max(low, high) < bottom or min(low, high) > top, label.text


@pytest.mark.parametrize("number", VISUAL_SPECS)
def test_equilibrium_labels_clear_the_printed_curves(number: int) -> None:
    topic, curve, direction, _ = VISUAL_SPECS[number]
    diagram = renderer._economic_diagram(
        topic, str(number), {"curve": curve, "direction": direction}
    )
    assert_labels_clear_of_lines(diagram)


@pytest.mark.parametrize("topic", PROFILES)
def test_written_diagram_labels_clear_the_printed_curves(topic: str) -> None:
    diagram = renderer._economic_diagram(topic, "3", PROFILES[topic].diagram_contract)
    assert_labels_clear_of_lines(diagram)


@pytest.mark.parametrize(
    ("operation", "inputs", "unit", "headers", "values"),
    [
        (
            "index_percentage_change",
            {"initial": "102.5", "final": "110.4"},
            "percent",
            ["Initial value", "Final value"],
            ["102.5", "110.4"],
        ),
        (
            "index_percentage_increase",
            {"base": "120", "rate_percent": "8"},
            "index",
            ["Base value", "Percentage change"],
            ["120", "+8%"],
        ),
        (
            "index_percentage_decrease",
            {"base": "120", "rate_percent": "8"},
            "index",
            ["Base value", "Percentage change"],
            ["120", "−8%"],
        ),
    ],
)
def test_index_table_matches_public_inputs(
    operation: str,
    inputs: dict[str, str],
    unit: str,
    headers: list[str],
    values: list[str],
) -> None:
    item = question(5)
    item.authoring_context["selected_response_contract"] = {
        "version": "selected-response-v1",
        "operation": operation,
        "inputs": inputs,
        "unit": unit,
        "decimal_places": 1,
    }
    table = renderer._mcq_visual(item)
    assert isinstance(table, Table)
    assert table._cellvalues == [
        ["Indicator", *headers],
        ["Selected economic index", *values],
    ]
