from pathlib import Path

import pymupdf
import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme, render_question_paper
from ocregen.syllabus import load_syllabus

from Backend.Core.assessment_package import _extract_items
from Backend.Core.mark_scheme_quality import validate_mark_scheme_item
from Backend.Core.shared_source_scope import bound_extract_scope

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


@pytest.mark.parametrize("seed", [0, 17, 39, 68, 123, 140])
def test_themes_evaluations_test_distinct_micro_and_macro_topics(seed: int) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    questions = paper.sections[1].options[0].questions
    evaluated_topics = {
        question.topic_id
        for question in questions
        if question.number in {"33", "36", "38"}
    }

    assert len(evaluated_topics) == 3, evaluated_topics
    assert {topic.split("-", 1)[0] for topic in evaluated_topics} == {"micro", "macro"}


@pytest.mark.parametrize(
    ("seed", "number", "policy", "outcome"),
    [
        (0, "33", "installation rebate", "household heating emissions"),
        (0, "36", "training grant", "productive capacity"),
        (0, "38", "rural wage supplement", "more installers available in remote areas"),
        (1, "33", "off-peak fare cap", "island residents’ access to ferry travel"),
        (1, "36", "export consolidation hub", "regional export volumes"),
        (1, "38", "reserved berth window", "competition on the ferry route"),
    ],
)
def test_extended_decision_matches_the_printed_case_and_guidance(
    seed: int, number: str, policy: str, outcome: str
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    option = paper.sections[1].options[0]
    question = next(item for item in option.questions if item.number == number)
    printed_extract = option.stimulus[{"33": 0, "36": 1, "38": 2}[number]]

    for term in (policy, outcome):
        assert term in printed_extract
        assert term in question.prompt
    assert policy in " ".join(question.mark_scheme)
    assert question.authoring_context["preserve_prompt"] is True
    assert question.authoring_context["preserve_mark_scheme"] is True


@pytest.mark.parametrize("seed", [0, 1])
def test_case_items_pass_the_same_marking_gate_as_published_papers(seed: int) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    items = _extract_items(
        paper.model_dump(mode="json"), subject="economics_ocr", paper_number="3"
    )
    for item in items[30:]:
        validate_mark_scheme_item(item)


@pytest.mark.parametrize("seed", [0, 1, 39, 68, 123, 140])
def test_extracts_direct_candidates_to_figures_without_transcribing_results(
    seed: int,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    option = paper.sections[1].options[0]
    for index, number in enumerate(("31", "34", "37")):
        question = next(item for item in option.questions if item.number == number)
        figure = question.authoring_context["figure"]
        extract = option.stimulus[index]
        for series in figure["series"]:
            start, *_, end = series["values"]
            asserted_result = f"changed from {start:g} to {end:g} index points"
            assert asserted_result not in extract
        assert f"Figure {figure['number']}" in extract
        scope = bound_extract_scope(question.model_dump(), option.model_dump())
        assert scope is not None
        assert scope.extract_text == extract


def test_ferry_question_pdf_keeps_the_endpoint_values_in_the_figure(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    path = tmp_path / "question-paper.pdf"
    render_question_paper(paper, path)
    with pymupdf.open(path) as document:
        pages = [" ".join(page.get_text().split()) for page in document]
    text = " ".join(pages)
    assert "ferry journeys index changed from 88 to 98.6" not in text
    data = next(page for page in pages if "Figure 1.1 data" in page)
    assert "Ferry journeys index 88" in data
    assert "98.6" in data
    assert "Figure 3.1 data" in text
    assert "new bus connections improved access to the ferry terminal" in text


def test_legacy_pdf_replay_keeps_its_original_figure_layout(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    for question in paper.sections[1].options[0].questions:
        question.authoring_context["figure"].pop("reading_table_layout", None)
    path = tmp_path / "historical-question-paper.pdf"
    render_question_paper(paper, path)
    with pymupdf.open(path) as document:
        pages = [page.get_text() for page in document]
    assert len(pages) == 28
    assert "Figure 1.1 data" not in "".join(pages)
    assert "Figure 2.1 data" in pages[19]
    assert "Figure 3.1 data" not in "".join(pages)
    assert "37 Using Figure 3.1" in pages[23]
    assert "[2]" in pages[23]


def test_case_scheme_does_not_supply_an_unasked_for_exchange_rate_diagram(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, path)
    with pymupdf.open(path) as document:
        text = "\n".join(page.get_text() for page in document)
    assert "Question 36 diagram guidance" not in text
    assert "foreign demand responds" in " ".join(text.split())


def test_case_reasoning_prints_in_the_wider_answer_column(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, path)
    with pymupdf.open(path) as document:
        positions = [
            (rect.x0, page.rect.width)
            for page in document
            for rect in page.search_for("AO3, one analysis")
        ]
    assert len(positions) == 3
    assert all(x < width / 2 for x, width in positions)
