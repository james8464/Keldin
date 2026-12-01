from pathlib import Path

import pymupdf
import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme, render_question_paper
from ocregen.syllabus import load_syllabus

from Backend.Core.assessment_package import _extract_items, whole_paper_review_items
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


def test_review_distinguishes_the_supplied_case_fact_from_the_assessed_judgement():
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    review = whole_paper_review_items(paper, subject="economics_ocr", paper_number="3")
    decision = next(item for item in review if item.id.startswith("38@"))
    chart_reading = next(item for item in review if item.id.startswith("32@"))
    supplied = "The incumbent holds all eight morning departure slots at the only vehicle berth."

    assert any(supplied in extract for extract in decision.context)
    assert supplied not in decision.mark_scheme
    assert "credible threat of entry" in decision.mark_scheme
    assert "binding entry barrier" in decision.mark_scheme
    assert "88 to 98.6" in chart_reading.mark_scheme
    old_review = whole_paper_review_items(
        paper,
        subject="economics_ocr",
        paper_number="3",
        policy="whole-paper-review-v2",
    )
    assert supplied in next(
        item.mark_scheme for item in old_review if item.id.startswith("38@")
    )


def test_review_keeps_an_ao2_claim_that_is_not_the_literal_supplied_fact():
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[1].options[0].questions[7]
    original = next(row for row in question.mark_scheme if row.startswith("AO2 ("))
    false_claim = "AO2 (Extract 3): The incumbent holds six morning departure slots."
    question.mark_scheme = [
        false_claim if row == original else row for row in question.mark_scheme
    ]
    question.structured_mark_scheme = [
        row.model_copy(update={"text": false_claim}) if row.text == original else row
        for row in question.structured_mark_scheme
    ]
    review = whole_paper_review_items(paper, subject="economics_ocr", paper_number="3")
    assert false_claim in next(
        item.mark_scheme for item in review if item.id.startswith("38@")
    )


@pytest.mark.parametrize("seed", [0, 1])
def test_review_changes_only_the_role_of_supplied_evidence(seed: int) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    review = whole_paper_review_items(paper, subject="economics_ocr", paper_number="3")
    for number in ("33", "36", "38"):
        question = next(
            q for q in paper.sections[1].options[0].questions if q.number == number
        )
        item = next(
            candidate for candidate in review if candidate.id.startswith(f"{number}@")
        )
        row = next(
            point
            for point in question.structured_mark_scheme
            if point.text.startswith("AO2 (")
        )
        _, _, fact = row.text.partition("): ")
        assert any(fact in extract for extract in item.context)
        assert fact not in item.mark_scheme
        assert row.text in question.mark_scheme

        # If the row actually carries a mark, an answer check must still see it.
        index = question.structured_mark_scheme.index(row)
        question.structured_mark_scheme[index] = row.model_copy(update={"marks": 1})
        marked_review = whole_paper_review_items(
            paper, subject="economics_ocr", paper_number="3"
        )
        marked_item = next(
            candidate for candidate in marked_review if candidate.id == item.id
        )
        assert row.text in marked_item.mark_scheme
        question.structured_mark_scheme[index] = row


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
