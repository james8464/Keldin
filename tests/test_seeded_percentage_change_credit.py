import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from aqabizgen.cli import ADAPTER as BUSINESS_ADAPTER
from aqabizgen.configs import RULES as BUSINESS_RULES
from aqabizgen.generator import build_paper as build_business
from aqabizgen.syllabus import load_syllabus as load_business_syllabus
from ocregen.cli import ADAPTER as OCR_ADAPTER
from ocregen.configs import RULES as OCR_RULES
from ocregen.generator import build_paper as build_ocr
from ocregen.render_pdf import render_mark_scheme
from ocregen.syllabus import load_syllabus as load_ocr_syllabus

from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _checkpointed_review,
    _demand_item,
    _difficulty_candidate,
    _generate_batch,
    _independently_validate_candidate,
    _tasks,
)
from Backend.Core.assessment_prompts import review_question_payload
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.model_review import (
    require_difficulty_review,
    validate_saved_difficulty_evidence,
)
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from tests.support.fixtures import OfflineAssessmentClient, RequestOnlyClient

BUSINESS = load_business_syllabus(
    Path("Resources/business/aqa/generator/data/syllabus.json")
)
OCR = load_ocr_syllabus(Path("Resources/economics/ocr/generator/data/syllabus.json"))


def _award_rows(question):
    payload: dict[str, Any] = review_question_payload(question)
    return [row for row in payload["structured_mark_scheme"] if row["marks"]]


def test_business_sales_index_editor_reviews_the_printed_rounding_instruction():
    paper = build_business(BUSINESS_RULES["paper_2"], BUSINESS, 26094606)
    task = next(
        candidate
        for candidate in _tasks(paper, {topic.id: topic for topic in BUSINESS.topics})
        if candidate.question.number == "01.1"
    )
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )

    class Editor(OfflineAssessmentClient):
        compact_local_ollama = True
        decimal_places = "one"

        def generate_request(self, request):
            assert request.operation == "review"
            assert question.prompt in request.prompt
            assert "Answer:" not in request.prompt
            return {
                "requested_result": "percentage_change",
                "decimal_places": self.decimal_places,
            }

    editor = Editor()
    arguments = (task, question, editor, BUSINESS_ADAPTER.subject_label, solution, None)
    assert _checkpointed_review(*arguments).approved
    editor.decimal_places = "two"
    assert not _checkpointed_review(*arguments).approved


def test_business_sales_index_difficulty_counts_chart_selection_calculation_and_rounding():
    paper = build_business(BUSINESS_RULES["paper_2"], BUSINESS, 26094606)
    task = _tasks(paper, {topic.id: topic for topic in BUSINESS.topics})[0]
    candidate = _difficulty_candidate(task, task.question)
    solution = _independently_validate_candidate(
        task, task.question, client=OfflineAssessmentClient()
    )
    target = build_item_demand_target(
        _demand_item(task), profile_for("aqa/business", "2")
    ).model_copy(update={"minimum_reasoning_steps": 3, "maximum_reasoning_steps": 4})

    class Reviewer(RequestOnlyClient):
        compact_local_ollama = True

        def __init__(self):
            self.failed_checks = []

        def generate_request(self, request):
            assert request.operation == "difficulty"
            assert "labelled sales index" in request.prompt
            assert "round" in request.prompt.casefold()
            return {
                "verdict": "reject" if self.failed_checks else "pass",
                "failed_checks": self.failed_checks,
            }

    reviewer = Reviewer()

    def review(canonical_solution=solution):
        return require_difficulty_review(
            reviewer,
            item_id=task.id,
            subject=BUSINESS_ADAPTER.subject_label,
            target=target,
            candidate=candidate,
            specification={},
            canonical_solution=canonical_solution,
        )

    result = review()
    assert result.approved and result.reasoning_steps == 3
    assert result.estimated_minutes == pytest.approx(3.6)
    validate_saved_difficulty_evidence(
        result.model_dump(mode="json"),
        target,
        item_id=task.id,
        candidate=json.loads(
            json.dumps(candidate.model_dump(mode="json"), sort_keys=True)
        ),
    )
    with pytest.raises(ValueError, match="missing the verified workload trace"):
        review(solution.model_copy(update={"steps": []}))
    reviewer.failed_checks = ["context"]
    with pytest.raises(ValueError, match="context"):
        review()


@pytest.mark.parametrize(
    ("seed", "section", "start", "end", "answer", "substitution_ao"),
    [
        (123, 0, "82.0", "89.2", "8.8%", "AO2"),
        (15, 0, "93.0", "115.8", "24.5%", "AO2"),
        (20, 0, "80.0", "101.8", "27.3%", "AO2"),
        (15, 1, "103.0", "92.9", "−9.8%", "AO1"),
    ],
)
def test_business_calculation_credits_distinct_formula_substitution_and_accuracy(
    seed, section, start, end, answer, substitution_ao
):
    paper = build_business(BUSINESS_RULES["paper_2"], BUSINESS, seed)
    option = paper.sections[section].options[0]
    assert [option.chart_values[0], option.chart_values[-1]] == [
        float(start),
        float(end),
    ]
    question = option.questions[0]
    awards = _award_rows(question)
    assert len(awards) == 3
    formula, substitution, accuracy = awards
    assert (formula["marks"], substitution["marks"], accuracy["marks"]) == (1, 1, 1)
    assert formula["assessment_objective"] == accuracy["assessment_objective"] == "AO1"
    assert substitution["assessment_objective"] == substitution_ao
    assert start not in formula["text"] and end not in formula["text"]
    assert "initial index" in formula["text"] and "final index" in formula["text"]
    assert f"({end} − {start}) ÷ {start} × 100" in substitution["text"]
    assert accuracy["credit_type"] == "answer"
    assert accuracy["text"] == f"Answer: {answer}."
    assert reconcile_solution(IndependentSolver().solve(question, []), question).passed


@pytest.mark.parametrize(
    ("seed", "start", "end", "answer"),
    [(123, 74.0, 93.3, "26.1%"), (15, 72.0, 74.9, "4.0%"), (20, 73.0, 71.9, "−1.5%")],
)
def test_ocr_one_mark_calculation_requires_the_answer_not_the_method(
    seed, start, end, answer
):
    paper = build_ocr(OCR_RULES["paper_2"], OCR, seed)
    question = paper.sections[0].options[0].questions[1]
    series = question.authoring_context["figure"]["series"][0]["values"]
    assert [series[0], series[-1]] == [start, end]
    assert question.authoring_context["calculation_variables"] == {
        "start": start,
        "end": end,
    }
    (award,) = _award_rows(question)
    assert (award["marks"], award["assessment_objective"], award["credit_type"]) == (
        1,
        "AO2",
        "answer",
    )
    assert award["text"] == f"Correct answer: {answer}."
    assert not award["depends_on"]
    assert reconcile_solution(IndependentSolver().solve(question, []), question).passed


@pytest.mark.parametrize(
    ("paper_id", "section", "question_index", "answer"),
    [("paper_1", 0, 2, "−1.3%"), ("paper_3", 1, 0, "−10.0%")],
)
def test_ocr_two_mark_calculation_keeps_one_partial_method_mark(
    paper_id, section, question_index, answer
):
    paper = build_ocr(OCR_RULES[paper_id], OCR, 15)
    question = paper.sections[section].options[0].questions[question_index]
    method, result = _award_rows(question)
    assert (method["marks"], result["marks"]) == (1, 1)
    assert method["assessment_objective"] == result["assessment_objective"] == "AO2"
    assert (method["credit_type"], result["credit_type"]) == ("point", "answer")
    assert "%" not in method["text"]
    assert result["text"] == f"Correct answer: {answer}."
    assert reconcile_solution(IndependentSolver().solve(question, []), question).passed


def test_ocr_printed_scheme_confirms_answer_only_credit(tmp_path):
    paper = build_ocr(OCR_RULES["paper_2"], OCR, 15)
    path = tmp_path / "mark-scheme.pdf"
    render_mark_scheme(paper, path)
    with pymupdf.open(path) as document:
        pages = [" ".join(page.get_text().split()) for page in document]

    item_page = next(page for page in pages if "Correct answer: 4.0%." in page)
    assert "Award 1 mark for the correct answer, even without working." in item_page
    assert "Do not award a mark for method alone." in item_page
    assert "equivalent answer with working" not in item_page
    assert "calculation only when the response shows a valid method" not in " ".join(
        pages
    )


@pytest.mark.parametrize(
    ("subject", "paper_number", "question_number", "compact", "review_operation"),
    [
        ("business_aqa", "2", "01.1", False, "batch_review"),
        ("economics_ocr", "1", "1(c)(i)", False, "review"),
        ("economics_ocr", "2", "1(b)", False, "review"),
        ("economics_ocr", "3", "31", False, "batch_review"),
        ("economics_ocr", "3", "31", True, "review"),
    ],
)
def test_locked_calculation_passes_release_gates_before_model_review(
    subject, paper_number, question_number, compact, review_operation
):
    adapter, syllabus = (
        (BUSINESS_ADAPTER, BUSINESS)
        if subject == "business_aqa"
        else (OCR_ADAPTER, OCR)
    )
    paper = adapter.build(adapter.load_rule(paper_number), syllabus, 123)
    tasks = _tasks(paper, {topic.id: topic for topic in syllabus.topics})
    task = next(task for task in tasks if task.question.number == question_number)

    class ReachedReview(RuntimeError):
        pass

    class OfflineClient(OfflineAssessmentClient):
        compact_local_ollama = compact

        def generate_request(self, request):
            raise ReachedReview(request.operation)

    with pytest.raises(ReachedReview, match=rf"^{review_operation}$"):
        _generate_batch(
            [task],
            client=OfflineClient(),
            subject=adapter.subject_label,
            seed=123,
            policy=GenerationPolicy(
                require_independent_solution=True, require_difficulty_review=True
            ),
            progress=None,
            demand_profile=profile_for(adapter.id, paper_number),
        )


@pytest.mark.parametrize(
    ("left", "right", "inverse"),
    [
        (111.8, 100.8, True),
        (113, 98, True),
        (113, 100, False),
        (111, 98, False),
        (112, 100, False),
        (111, 99, False),
    ],
)
def test_inverse_relationship_uses_the_first_two_printed_observations(
    left, right, inverse
):
    from Backend.Core.assessment_contracts import EvidenceRecord
    from Backend.Core.independent_solver import _solve_inverse_indices

    prompt = (
        "Identify what an inverse relationship means. Using Figure 2.1, state whether the "
        "export volume index and the freight cost index show this relationship from 2019 to 2020. "
        "Support your answer with figures for both indices."
    )
    figure = {
        "number": "2.1",
        "labels": ["2019", "2020", "2021"],
        "series": [
            {"label": "Export volume index", "values": [112, left, 130]},
            {"label": "Freight cost index", "values": [99, right, 101]},
        ],
    }
    source = EvidenceRecord(id="Figure 2.1", text=json.dumps(figure))
    solution = _solve_inverse_indices(prompt, [source])
    finding = "show" if inverse else "do not show"
    assert f"These changes {finding} an inverse relationship." in solution["answer"]
    assert solution["evidence_ids"] == ["Figure 2.1"]
    assert len(solution["mark_points"]) == 2
    for sources in ([], [source, source]):
        with pytest.raises(ValueError, match=r"Figure 2[.]1"):
            _solve_inverse_indices(prompt, sources)
    with pytest.raises(ValueError, match=r"Figure 2[.]1"):
        _solve_inverse_indices(prompt.replace("2020", "2021"), [source])


def test_synoptic_inverse_answer_is_independent_of_model_arithmetic():
    paper = OCR_ADAPTER.build(OCR_ADAPTER.load_rule("3"), OCR, 26080117, live=True)
    tasks = _tasks(paper, {topic.id: topic for topic in OCR.topics})
    task = next(t for t in tasks if t.question.number == "35")
    solution = _independently_validate_candidate(
        task, task.question, client=OfflineAssessmentClient()
    )
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert "-0.2 index points" in solution.answer
    assert "+1.8 index points" in solution.answer
    assert "These changes show an inverse relationship." in solution.answer
