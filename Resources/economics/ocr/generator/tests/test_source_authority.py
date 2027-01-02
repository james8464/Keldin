from __future__ import annotations

import hashlib
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pymupdf as fitz
import pytest
from ocregen import render_pdf as renderer
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.syllabus import load_syllabus
from ocregen.themes_cases import FIGURE_READINGS_LAYOUT
from reportlab.pdfbase import pdfmetrics

from Backend.Core.ai_assessment import (
    _difficulty_candidate,
    _independently_validate_candidate,
    _tasks,
)
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.assessment_package import _extract_items, whole_paper_review_items
from Backend.Core.assessment_prompts import demand_item, review_prompt, task_source
from Backend.Core.exam_blueprints import is_level_budget, validate_rule
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.mark_scheme_quality import validate_mark_scheme_item
from Backend.Core.model_review import (
    require_difficulty_review,
    review_ocr_macro_essay,
    review_ocr_policy_evaluation,
    validate_saved_difficulty_evidence,
)
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.subjects.economics_contracts import OCR_ECONOMICS_IDENTIFICATION_SCOPE
from Backend.Core.subjects.ocr_macro_essays import (
    OCR_MACRO_ESSAY_SCOPE,
    build_ocr_macro_essay,
)
from tests.generator_fixtures import OfflineClient, json_array

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(ROOT / "data/syllabus.json")
# Seed 123 includes the Paper 2 credit, percentage change and Paper 3 explanation repairs.
BASELINE = {
    # Regional data, distinct intervals and Section B diagram requirements.
    "paper_1": "d7eaae973e0ee2110c905e5eec042682b3ccb9d02ca86bc49fdc9da186c76036",
    "paper_2": "fce2f4d6c1089750b52fd42b9cbbda7098dcf34e55617131b5a6e18d6c1a1397",
    # Q9 tests rival responses without supplying the ferry case's reasoning.
    "paper_3": "233c57c741f7429bf168649d4e14e5ebb3b44fd05de2a2ea43405cbf721a2db6",
}


def _questions(paper):
    return [q for s in paper.sections for o in s.options for q in o.questions]


@pytest.mark.parametrize("live", [False, True])
def test_national_activity_is_distinct_from_the_three_regional_surveys(live):
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080115, live=live)
    case = paper.sections[0].options[0]
    assert (
        case.chart_title
        == "Figure 1: National activity index for food-delivery platforms (2020 = 100)"
    )
    assert case.chart_labels == ["2021", "2022", "2023", "2024", "2025"]
    assert len(case.stimulus) == 3
    for index, extract in enumerate(case.stimulus, 1):
        assert f"Region {index}, 2021–2025" in extract
    for question in case.questions[2:4]:
        figure = question.authoring_context["figure"]
        assert case.chart_title == "Figure 1: " + figure["title"]
        assert figure["labels"] == case.chart_labels
        assert figure["series"][0]["values"] == case.chart_values
    items = _extract_items(
        paper.model_dump(mode="json"), subject="economics_ocr", paper_number="1"
    )
    for item in items[2:4]:
        assert item["evidence_ids"] == ["Figure 1"]
        validate_mark_scheme_item(item)


@pytest.mark.parametrize("seed", [0, 1, 3, 4, 5, 8])
def test_micro_preview_uses_the_same_policy_and_activity_evidence_as_live(seed):
    def evaluations(live):
        paper = build_paper(RULES["paper_1"], SYLLABUS, seed, live=live)
        return _questions(paper)[4:6]

    policy, activity = evaluations(False)
    assert policy.source_references == ["Extract 1"]
    assert activity.source_references == ["Extract 2", "Extract 3"]
    for preview, live in zip((policy, activity), evaluations(True), strict=True):
        assert preview.prompt == live.prompt
        assert preview.mark_scheme == live.mark_scheme
    guidance = renderer._extended_diagram_page(activity)
    assert "Question 1(e)" in guidance[0].getPlainText()
    assert "optional" in guidance[-1].getPlainText()


def test_macro_opening_receipts_reconstruct_named_sources_at_export():
    class Reviewer(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            if "choice" in request.schema["properties"]:
                return {"choice": "A"}
            return {"verdict": "pass", "failed_checks": []}

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26091816)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    profile = profile_for("ocr/economics", "2")
    blueprint = paper.model_dump(mode="json")
    questions = blueprint["sections"][0]["options"][0]["questions"]
    for index, task in enumerate(tasks[:6]):
        solution = _independently_validate_candidate(
            task, task.question, client=OfflineClient()
        )
        review = require_difficulty_review(
            Reviewer(),
            item_id=task.id,
            subject="OCR A-level Economics",
            target=build_item_demand_target(demand_item(task), profile),
            candidate=_difficulty_candidate(task, task.question),
            specification={},
            canonical_solution=solution,
        )
        questions[index]["authoring_context"]["difficulty_evidence"] = (
            review.model_dump(mode="json")
        )
    items = _extract_items(blueprint, subject="economics_ocr", paper_number="2")[:6]
    for item in items:
        target = build_item_demand_target(item, profile)
        validate_saved_difficulty_evidence(
            item["difficulty_evidence"],
            target,
            item_id=item["id"],
            candidate=item["difficulty_candidate_projection"],
        )
    item = items[-1]
    with pytest.raises(ValueError, match="verified workload"):
        validate_saved_difficulty_evidence(
            {**item["difficulty_evidence"], "reasoning_steps": 1},
            build_item_demand_target(item, profile),
            item_id=item["id"],
            candidate=item["difficulty_candidate_projection"],
        )


def test_macro_essay_editor_rejects_the_wrong_printed_condition():
    essay = build_ocr_macro_essay("macro-1", 1)

    class Editor(OfflineClient):
        def generate_request(self, request):
            assert request.operation == "review"
            if "premise" in request.schema["properties"]:
                wrong = essay.premise_options[1 - essay.premise_index]
                assert wrong not in essay.prompt
                return {"premise": wrong}
            return {"choice": "A"}

    result = review_ocr_macro_essay(
        Editor(),
        stem=essay.prompt,
        indicative_judgement="Credit a supported judgement in either direction.",
    )
    assert not result.approved and result.source_issues


@pytest.mark.parametrize("seed", [26091816, 26094216])
def test_macro_essay_propositions_keep_the_full_open_evaluation(seed):
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    for task in tasks[6:]:
        question = task.question
        assert question.marks == 25
        assert question.assessment_objectives == {
            "AO1": 6,
            "AO2": 6,
            "AO3": 6,
            "AO4": 7,
        }
        assert question.source_references == []
        assert question.source_dependency == "none"
        assert question.authoring_context["preserve_prompt"]
        solution = _independently_validate_candidate(
            task, question, client=OfflineClient()
        )
        assert solution.verified_scope == OCR_MACRO_ESSAY_SCOPE
        assert not solution.mark_points_exhaustive
        assert len(solution.steps) == 5
        assert solution.steps[2] in question.mark_scheme[2]
        assert "either direction" in question.mark_scheme[4]
        incorrect_credit = question.model_copy(
            update={
                "mark_scheme": question.mark_scheme[:2] + question.mark_scheme[3:],
                "structured_mark_scheme": [
                    row
                    for row in question.structured_mark_scheme
                    if solution.steps[2] not in row.text
                ],
            }
        )
        assert not reconcile_solution(solution, incorrect_credit).passed

        class Reviewer(OfflineClient):
            compact_local_ollama = True

            def __init__(self, stem, judgement):
                self.stem = stem
                self.judgement = judgement

            def generate_request(self, request):
                assert self.stem in request.prompt
                assert self.judgement not in request.prompt
                return {"choice": "A"}

        result = require_difficulty_review(
            Reviewer(question.prompt, solution.steps[-1]),
            item_id=task.id,
            subject="OCR A-level Economics",
            target=build_item_demand_target(
                demand_item(task), profile_for("ocr/economics", "2")
            ),
            candidate=_difficulty_candidate(task, question),
            specification={},
            canonical_solution=solution,
        )
        assert result.approved and result.reasoning_steps == 5
        assert result.estimated_minutes == 37.5


@pytest.mark.parametrize("seed", [26091816, 26093816])
def test_macro_policy_evaluation_names_one_source_and_keeps_written_review(seed):
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    identification, *_, task = tasks[:5]
    question = task.question
    assert question.number == "1(e)"
    assert question.marks == 8
    assert question.assessment_objectives == {"AO1": 1, "AO2": 1, "AO3": 3, "AO4": 3}
    assert question.source_references == ["Extract 1"]
    assert "improve resource allocation" in question.prompt
    theory = task_source(task)["evidence"]
    assert theory == [{"id": "Extract 1", "text": task.option.stimulus[0]}]
    assert (
        identification.question.structured_mark_scheme[0].text.split(": ", 1)[1]
        not in question.prompt
    )
    header, data = review_prompt(
        [task], [question], subject="OCR A-level Economics"
    ).split("\nREVIEW_DATA=")
    assert "distractor" not in header and "keyed answer" not in header
    packet = json.loads(data)[0]["question"]
    assert "choices" not in packet and "correct_choice" not in packet
    assert any("supported judgement" in line for line in question.mark_scheme)

    class BlindSolver(OfflineClient):
        def generate_request(self, request):
            pytest.fail(
                "The policy and its evidence suffice for independent derivation"
            )

    canonical = _independently_validate_candidate(task, question, client=BlindSolver())
    assert canonical.evidence_ids == ["Extract 1"]
    assert canonical.solution_source == "deterministic-candidate-inputs"
    assert len(canonical.steps) == 4 and not canonical.mark_points_exhaustive

    class Editor(OfflineClient):
        responses = iter(("A", "B"))

        def generate_request(self, request):
            assert request.operation == "review"
            return {"choice": next(self.responses)}

    result = review_ocr_policy_evaluation(
        Editor(),
        indicative_judgement=question.mark_scheme[4],
        independent_judgement=canonical.steps[-1],
    )
    assert not result.approved and result.factual_issues


@pytest.mark.parametrize("seed", [1, 4, 17, 26, 123, 26091816, 26093816])
def test_macro_activity_evaluation_uses_both_printed_sources(seed):
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = tasks[5]
    question = task.question
    assert question.number == "1(f)" and question.marks == 12
    assert question.source_references == ["Extract 2", "Extract 3"]
    sources = task_source(task)["evidence"]
    assert [record["text"] for record in json_array(sources)] == task.option.stimulus[
        1:
    ]
    solution = _independently_validate_candidate(task, question, client=OfflineClient())
    assert solution.evidence_ids == ["Extract 2", "Extract 3"]
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert len(solution.steps) == 5 and not solution.mark_points_exhaustive

    class Reviewer(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert "weigh two competing explanations" in request.prompt
            return {"choice": "A"}

    difficulty = require_difficulty_review(
        Reviewer(),
        item_id=task.id,
        subject="OCR A-level Economics",
        target=build_item_demand_target(
            demand_item(task), profile_for("ocr/economics", "2")
        ),
        candidate=_difficulty_candidate(task, question),
        specification={},
        canonical_solution=solution,
    )
    assert difficulty.approved and difficulty.reasoning_steps == 5
    assert difficulty.estimated_minutes == 18


@pytest.mark.parametrize(
    ("index", "source", "expected", "reasoning_steps"),
    [(2, "Figure 1", "opposite directions", 2), (3, "Table 1", "area B", 3)],
)
def test_macro_relationships_derive_marking_from_the_named_source(
    index, source, expected, reasoning_steps
):
    class NoModel(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            pytest.fail("The printed figures suffice for independent derivation")

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26091816)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[index]
    question = task.question
    solution = _independently_validate_candidate(task, question, client=NoModel())
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.evidence_ids == [source]
    assert expected in solution.answer
    assert len(solution.steps) == reasoning_steps
    assert not solution.mark_points_exhaustive
    wrong_credit = question.structured_mark_scheme[0].model_copy(
        update={"text": "The data show no relationship."}
    )
    changed = question.model_copy(
        update={
            "structured_mark_scheme": [
                wrong_credit,
                *question.structured_mark_scheme[1:],
            ]
        }
    )
    assert not reconcile_solution(solution, changed).passed

    field = source.split()[0].lower()
    changed_source = question.model_copy(
        update={"authoring_context": question.authoring_context | {field: {}}}
    )
    with pytest.raises(ValueError, match="changed its printed"):
        _independently_validate_candidate(task, changed_source, client=NoModel())

    class WorkloadReviewer(OfflineClient):
        compact_local_ollama = True
        classification = "A"

        def generate_request(self, request):
            assert question.prompt.split(". ")[-1] in request.prompt
            assert expected not in request.prompt
            return {"choice": self.classification}

    target = build_item_demand_target(
        demand_item(task), profile_for("ocr/economics", "2")
    )
    review = require_difficulty_review(
        WorkloadReviewer(),
        item_id=task.id,
        subject="OCR A-level Economics",
        target=target,
        candidate=_difficulty_candidate(task, question),
        specification={},
        canonical_solution=solution,
    )
    assert review.approved and review.reasoning_steps == reasoning_steps
    rejected = WorkloadReviewer()
    rejected.classification = "B"
    with pytest.raises(GenerationEvidenceError) as veto:
        require_difficulty_review(
            rejected,
            item_id=task.id,
            subject="OCR A-level Economics",
            target=target,
            candidate=_difficulty_candidate(task, question),
            specification={},
            canonical_solution=solution,
        )
    assert veto.value.details["kind"] == "reference_demand_rejection"
    assert veto.value.details["item_id"] == task.id
    assert veto.value.details["failures"] == [
        "reviewer rejected the workload without identifying a failed check"
    ]
    with pytest.raises(ValueError, match="missing the verified workload trace"):
        require_difficulty_review(
            NoModel(),
            item_id=task.id,
            subject="OCR A-level Economics",
            target=target,
            candidate=_difficulty_candidate(task, question),
            specification={},
            canonical_solution=solution.model_copy(
                update={"steps": ["Invented working"]}
            ),
        )


def test_macro_whole_paper_review_uses_the_named_public_data():
    paper = build_paper(RULES["paper_2"], SYLLABUS, 139)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    review = whole_paper_review_items(paper, subject="economics_ocr", paper_number="2")
    historical = whole_paper_review_items(
        paper, subject="economics_ocr", paper_number="2", policy="whole-paper-review-v2"
    )
    for task, item, old_item in zip(
        tasks[1:4], review[1:4], historical[1:4], strict=True
    ):
        (identifier,) = task.question.source_references
        # The percentage-change item shares the chart owned by part (c),
        # while its item-level numerical contract supplies the two operands.
        evidence_task = tasks[2] if identifier == "Figure 1" else task
        evidence = {
            entry["id"]: entry["text"]
            for entry in json_array(task_source(evidence_task)["evidence"])
        }
        source = f"{identifier}: {evidence[identifier]}"
        assert item.context == (source,)
        assert source not in old_item.context
        assert item.mark_scheme == old_item.mark_scheme
    assert review[0] == historical[0]
    assert review[4:] == historical[4:]


@pytest.mark.parametrize("seed", [0, 3, 123, 139, 26080120])
def test_macro_relationship_questions_have_public_evidence(seed, tmp_path):
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    questions = _questions(paper)
    figure_question, table_question = questions[2:4]
    assert figure_question.source_references == ["Figure 1"]
    assert table_question.source_references == ["Table 1"]
    figure = figure_question.authoring_context["figure"]
    table = table_question.authoring_context["table"]
    assert len(figure["series"]) == 2
    assert len(table["rows"]) == 5
    assert questions[1].authoring_context["figure"] == figure
    first, second = (row["values"] for row in figure["series"])
    direction = (first[-1] - first[0]) * (second[-1] - second[0])
    expected = (
        "same direction"
        if direction > 0
        else ("opposite directions" if direction < 0 else "ends unchanged")
    )
    assert expected in figure_question.structured_mark_scheme[0].text
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    for task, reference in zip(tasks[2:4], ["Figure 1", "Table 1"], strict=True):
        evidence = {
            entry["id"]: entry["text"]
            for entry in json_array(task_source(task)["evidence"])
        }
        assert reference in evidence
        if reference == "Table 1":
            assert json.loads(evidence[reference]) == [
                table["headings"],
                *table["rows"],
            ]
    assert [row["label"] for row in figure["series"]] == [
        "Real output per head",
        "Real household consumption per head",
    ]
    for question in (figure_question, table_question):
        assert question.authoring_context["item_specific_mark_scheme"] is True
        assert len(question.structured_mark_scheme) == question.marks
        assert all(
            "coherent economic mechanism" not in row.text.lower()
            for row in question.structured_mark_scheme
        )
    output = tmp_path / "macro-paper.pdf"
    renderer.render_question_paper(paper, output)
    with fitz.open(output) as document:
        assert len(document) == 20
        figure_page, table_page = (
            " ".join(document[index].get_text().split()) for index in (1, 2)
        )
    assert "Fig. 1" in figure_page and table["title"] in table_page
    for series in figure["series"]:
        assert series["label"] in figure_page
    for header in table["headings"]:
        assert header in table_page
    scheme_output = tmp_path / "macro-scheme.pdf"
    renderer.render_mark_scheme(paper, scheme_output)
    with fitz.open(scheme_output) as document:
        scheme = " ".join(" ".join(page.get_text().split()) for page in document)
    assert figure_question.structured_mark_scheme[0].text in scheme
    assert table_question.structured_mark_scheme[2].text in scheme


def test_macro_figure_calculation_uses_printed_endpoints_and_calibrated_demand():
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26091816)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(item for item in tasks if item.question.number == "1(b)")
    question = task.question
    solution = _independently_validate_candidate(task, question, client=OfflineClient())
    assert solution.answer_slots == {"percentage_change": "1.3%"}
    changed = question.model_copy(
        update={
            "authoring_context": question.authoring_context
            | {"calculation_variables": {"start": 100.0, "end": 99.1}}
        }
    )
    with pytest.raises(ValueError, match="immutable numeric source contract"):
        _independently_validate_candidate(task, changed, client=OfflineClient())

    class Reviewer(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert "129.0" in request.prompt and "130.7" in request.prompt
            return {"verdict": "pass", "failed_checks": []}

    target = build_item_demand_target(
        demand_item(task), profile_for("ocr/economics", "2")
    )
    result = require_difficulty_review(
        Reviewer(),
        item_id=task.id,
        subject="OCR A-level Economics",
        target=target,
        candidate=_difficulty_candidate(task, question),
        specification={},
        canonical_solution=solution,
    )
    assert (
        result.approved
        and result.reasoning_steps == 2
        and result.estimated_minutes == 1.5
    )


@pytest.mark.parametrize("seed", [0, 3, 4, 7, 13, 123, 270100])
def test_macro_identification_credits_two_distinct_extract_details(seed):
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    task = next(
        task
        for task in _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
        if task.question.rule_id == "identification"
    )
    question = task.question
    assert question.marks == 2
    assert question.source_dependency == "external"
    assert question.assessment_objectives == {"AO2": 2}
    assert question.source_references == ["Extract 1"]
    source = task.option.stimulus[0]
    assert source.startswith("Extract 1:")
    assert "Extract 1" in question.prompt
    points = [point for point in question.structured_mark_scheme if point.marks]
    assert [(point.assessment_objective, point.marks) for point in points] == [
        ("AO2", 1),
        ("AO2", 1),
    ]
    policy = points[0].text.removeprefix("Award 1 mark for the proposed policy: ")
    limitation = points[1].text.removeprefix(
        "Award 1 mark for one evidence limitation: "
    )
    assert f"Policy-makers considered {policy}" in source
    assert f"However, {limitation}" in source
    target = build_item_demand_target(
        demand_item(task), profile_for("ocr/economics", "2")
    )
    assert target.required_cognitive_operations == ["contextualise"]
    validate_mark_scheme_item(question.model_dump(mode="json"))
    solution = _independently_validate_candidate(task, question, client=OfflineClient())
    assert solution.verified_scope == OCR_ECONOMICS_IDENTIFICATION_SCOPE
    assert solution.evidence_ids == ["Extract 1"]
    assert solution.mark_points == [point.text for point in points]
    changed = points[0].model_copy(update={"text": "Award 1 mark for an import tax."})
    assert not reconcile_solution(
        solution,
        {"structured_mark_scheme": [changed.model_dump(), points[1].model_dump()]},
    ).passed
    records = [
        EvidenceRecord.model_validate(record)
        for record in json_array(task_source(task)["evidence"])
        if record["id"] != "Extract 1"
    ]
    with pytest.raises(ValueError, match="requires one exact printed Extract 1"):
        IndependentSolver().solve_if_deterministic(
            {"subject": "economics_ocr", "prompt": question.prompt, "marks": 2}, records
        )

    class Reviewer(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert "two distinct facts" in request.prompt
            assert policy in request.prompt and limitation in request.prompt
            return {"verdict": "pass", "failed_checks": []}

    checked = require_difficulty_review(
        Reviewer(),
        item_id=task.id,
        subject="OCR A-level Economics",
        target=target,
        candidate=_difficulty_candidate(task, question),
        specification={},
        canonical_solution=solution,
    )
    assert checked.approved and checked.reasoning_steps == 2
    for rule_id, expected in (
        ("relationship_3", ["AO1", "AO1", "AO2"]),
        ("relationship_4", ["AO1", "AO1", "AO2", "AO2"]),
    ):
        explanation = next(row for row in _questions(paper) if row.rule_id == rule_id)
        marks = [point for point in explanation.structured_mark_scheme if point.marks]
        assert [point.assessment_objective for point in marks] == expected
        assert [point.marks for point in marks] == [1] * explanation.marks
        assert [point.text for point in marks] == explanation.mark_scheme[
            : len(expected)
        ]
        validate_mark_scheme_item(explanation.model_dump(mode="json"))


@pytest.mark.parametrize(
    ("seed", "topic", "knowledge", "trend"),
    [
        (0, "micro-6", "private installation costs", "fell"),
        (1, "micro-2", "demand curve", "rose"),
        (8, "micro-6", "private installation costs", "ended unchanged"),
        (11, "micro-2", "demand curve", "fell"),
        (123, "micro-2", "demand curve", "rose"),
    ],
)
def test_extract_explanation_allocates_knowledge_and_application_to_different_work(
    seed, topic, knowledge, trend
):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    question = next(q for q in _questions(paper) if q.rule_id == "extract_1_explain")
    assert question.topic_id == topic
    points = [point for point in question.structured_mark_scheme if point.marks]
    assert [(point.assessment_objective, point.marks) for point in points] == [
        ("AO1", 1),
        ("AO2", 1),
        ("AO2", 1),
    ]
    assert knowledge in points[0].text
    assert "for the mechanism mark" in points[0].do_not_accept[0]
    assert "figure-reading mark is independent" in points[0].do_not_accept[0]
    figure = question.authoring_context["figure"]
    start, *_, end = figure["series"][0]["values"]
    assert "Figure 1.1" in points[1].text and trend in points[1].text
    assert f"{start:g}" in points[1].text and f"{end:g}" in points[1].text
    assert "Extract 1" in points[2].text
    assert "link" in points[2].text.lower()
    assert "Extract 1" in question.prompt and "Figure 1.1" in question.prompt
    assert "Use figures." in question.prompt
    assert question.authoring_context["item_specific_mark_scheme"] is True
    assert "if any" in question.prompt
    quality = validate_mark_scheme_item(
        {
            **question.model_dump(mode="json"),
            "id": question.number,
            "evidence_ids": question.source_references,
        }
    )
    assert quality.has_evidence_binding and quality.has_credit_limits


def _plain(value):
    if isinstance(value, (list, tuple)):
        return [text for part in value for text in _plain(part)]
    return [value.getPlainText() if hasattr(value, "getPlainText") else str(value)]


def _compact(text):
    return re.sub(r"\s+", "", text)


@pytest.fixture(params=list(RULES), scope="module")
def paper_and_pdfs(request, tmp_path_factory):
    assert Path(renderer.__file__).resolve() == ROOT / "ocregen/render_pdf.py"
    paper = build_paper(RULES[request.param], SYLLABUS, 123)
    snapshot = paper.model_dump(mode="json")
    directory = tmp_path_factory.mktemp(request.param)
    question_path = directory / "questions.pdf"
    scheme_path = directory / "scheme.pdf"
    renderer.render_question_paper(paper, question_path)
    renderer.render_mark_scheme(paper, scheme_path)
    assert paper.model_dump(mode="json") == snapshot
    return paper, question_path, scheme_path


def test_existing_source_levels_are_the_only_printed_bands(paper_and_pdfs):
    paper, _, path = paper_and_pdfs
    for question in _questions(paper):
        table = renderer._scheme_block(question)[0]
        printed = _plain(table._cellvalues)
        source = list(
            dict.fromkeys(
                [
                    *question.mark_scheme,
                    *(
                        point.text
                        for point in question.structured_mark_scheme
                        if not is_level_budget(point)
                    ),
                ]
            )
        )
        for point in source:
            position = question.correct_choice
            expected = (
                f"Option {'ABCD'[position]}: {point}"
                if question.authoring_context.get("app_owned_choice_position") is True
                and position is not None
                and point == question.choices[position]
                else point
            )
            if question.scheme_mode == "points" and question.marks > 1:
                for credit in question.structured_mark_scheme:
                    if credit.text == point and credit.marks:
                        expected = f"{point} ({credit.marks})"
            assert expected in printed, (question.number, point)
        expected_levels = [point for point in source if point.startswith("Level ")]
        actual_levels = [point for point in printed if point.startswith("Level ")]
        assert actual_levels == expected_levels, question.number
        if expected_levels:
            credited: list[int] = []
            for point in expected_levels:
                band = re.match(r"Level \d+ \((\d+)[–-](\d+)\)", point)
                if band:
                    credited.extend(range(int(band[1]), int(band[2]) + 1))
            assert sorted(credited) == list(range(1, question.marks + 1))
    with fitz.open(path) as document:
        text = _compact("\n".join(page.get_text() for page in document))
    if paper.paper_id == "paper_3":
        assert text.count("Level3(11–15):") == 2
        assert "Level2(5–8):" in text
        assert "Level4(" not in text
        assert "Level3(9–12marks):" not in text


def test_actual_cover_matches_compulsory_and_optional_sections(paper_and_pdfs):
    paper, path, _ = paper_and_pdfs
    compulsory = all(s.answer_options == len(s.options) for s in paper.sections)
    expected = (
        "Answer all questions."
        if compulsory
        else "Answer all questions in Section A and one question in Sections B and C."
    )
    with fitz.open(path) as document:
        cover = " ".join(document[0].get_text().split())
    assert expected in cover
    if compulsory:
        assert "Sections B and C" not in cover


def test_printed_level_budget_is_a_single_summary(paper_and_pdfs):
    paper, _, path = paper_and_pdfs
    expected = 0
    for question in _questions(paper):
        if question.scheme_mode != "levels":
            continue
        expected += 1
        printed = _plain(renderer._scheme_block(question)[0]._cellvalues)
        allocation = ", ".join(
            f"{objective} {marks}"
            for objective, marks in question.assessment_objectives.items()
        )
        assert printed.count(f"Best-fit allocation: {allocation}.") == 1
        assert not any("allocation within the levels grid" in row for row in printed)
    with fitz.open(path) as document:
        text = " ".join(" ".join(page.get_text().split()) for page in document)
    assert text.count("Best-fit allocation:") == expected


def test_annotation_credit_label_is_legible_text_in_actual_pdf(paper_and_pdfs):
    _, _, path = paper_and_pdfs
    with fitz.open(path) as document:
        page = next(
            page for page in document if "ANNOTATION CONVENTIONS" in page.get_text()
        )
        labels = page.search_for("Tick")
        meaning = page.search_for("Creditworthy point")
        assert len(labels) == len(meaning) == 1
        assert labels[0].x1 < meaning[0].x0
        assert labels[0].y0 == pytest.approx(meaning[0].y0, abs=1)
    table = renderer._annotation_conventions_page()[-1]
    assert _plain([row[0] for row in table._cellvalues[1:]]) == [
        "Tick",
        "DEV",
        "APP",
        "EVAL",
        "J",
        "BOD",
        "ECF",
        "REP",
        "CON",
        "MAX",
        "0",
        "NR",
    ]


def test_assessed_scheme_has_no_spacer_only_page_before_appendices(paper_and_pdfs):
    _, _, path = paper_and_pdfs
    with fitz.open(path) as document:
        for index in range(10, len(document) - 1):
            page = document[index]
            body = page.get_text(clip=fitz.Rect(30, 45, 800, page.rect.height - 35))
            assert re.search(r"[A-Za-z]", body), index + 1


def test_compulsory_cover_selection_is_not_a_paper_id_switch():
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    for section in paper.sections:
        section.answer_options = len(section.options)
    assert "Answer all questions." in renderer._cover_profile(paper).instructions


@pytest.mark.parametrize(
    "allocation", [{}, {"AO1": 1}, {"AO9": 2}, {"AO1": True, "AO2": 1}]
)
def test_missing_or_invalid_legacy_ao_metadata_is_not_guessed(allocation):
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = _questions(paper)[0].model_copy(
        update={"assessment_objectives": allocation}
    )
    with pytest.raises(ValueError, match="validated AO allocation"):
        renderer._assessment_allocation(question)


def test_ao_rows_and_actual_pdf_use_exact_validated_allocations(paper_and_pdfs):
    paper, _, path = paper_and_pdfs
    questions = _questions(paper)
    table = renderer._assessment_objectives_page(paper, questions)[-1]
    rows = table._cellvalues
    source_groups = [[q] for q in questions]
    if paper.paper_id == "paper_3":
        source_groups = [questions[:30], *[[q] for q in questions[30:]]]
    else:
        source_groups = [[q] for q in questions[:6]] + [[questions[6]], [questions[8]]]
    for row, group in zip(rows[1:-1], source_groups, strict=True):
        expected = [
            sum(q.assessment_objectives.get(ao, 0) for q in group)
            for ao in ("AO1", "AO2", "AO3", "AO4")
        ]
        assert [int(value or 0) for value in row[1:5]] == expected, row[0]
    with fitz.open(path) as document:
        grid = _compact(document[-2].get_text())
    if paper.paper_id == "paper_3":
        assert "1–30157830" in grid


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("live", [False, True])
def test_quantitative_grid_counts_actual_tasks_across_all_papers(seed, live):
    from Backend.Core.subjects.economics_contracts import ocr_trade_adjustment_choice

    def credits(paper):
        rows = renderer._assessment_objectives_page(paper, _questions(paper))[
            -1
        ]._cellvalues
        return [int(row[-1].strip("()") or 0) for row in rows[1:]]

    micro, macro, themes = (
        build_paper(RULES[key], SYLLABUS, seed, live=live)
        for key in ("paper_1", "paper_2", "paper_3")
    )
    assert credits(themes) == [9, 2, 2, 0, 1, 1, 0, 2, 0, 17]
    assert sum(credits(p)[-1] for p in (micro, macro, themes)) >= 48

    # A trade question earns its quantitative mark only after the numerical
    # task is present. A placeholder or a changed distractor is insufficient.
    trade = _questions(themes)[22]
    trade.prompt, trade.choices = ocr_trade_adjustment_choice("strong")
    assert credits(themes)[-1] == 18
    trade.choices[-1] = "Insufficient information"
    assert credits(themes)[-1] == 17


def test_chart_title_does_not_invent_a_base_year(paper_and_pdfs):
    paper, path, _ = paper_and_pdfs
    if paper.paper_id != "paper_3":
        return
    with fitz.open(path) as document:
        text = "\n".join(page.get_text() for page in document)
    assert "2019 = 100" not in text
    assert "index points" in text
    figures = [
        q.authoring_context["figure"] for q in paper.sections[1].options[0].questions
    ]
    assert any(
        series["values"][0] != 100 for figure in figures for series in figure["series"]
    )
    for figure in figures:
        assert "2019 = 100" not in figure["title"]
        assert "index points" in figure["title"]


def test_entire_blueprint_matches_reference_after_normalising_format_and_timing(
    paper_and_pdfs,
):
    paper, _, _ = paper_and_pdfs
    data = paper.model_dump(mode="json")
    for section in data["sections"]:
        for option in section["options"]:
            for question in option["questions"]:
                if question["kind"] != "multiple_choice":
                    expected = round(
                        paper.duration_minutes * question["marks"] / paper.total_marks,
                        2,
                    )
                    assert (
                        question["authoring_context"]["completion_time_minutes"]
                        == question["expected_minutes"]
                        == expected
                    )
                    # The pre-repair cold build enriched before rule validation;
                    # only this diagnosed timing field was incorrectly None.
                    question["authoring_context"]["completion_time_minutes"] = None
    if paper.paper_id == "paper_3":
        for section in data["sections"]:
            for option in section["options"]:
                if "(index points)" in option["chart_title"]:
                    option["chart_title"] = option["chart_title"].replace(
                        "(index points)", "(2019 = 100)"
                    )
                extract = ""
                if section["id"] == "B":
                    old_observation = "some island residents switched to remote work"
                    observation = (
                        "some island residents switched to remote work. The index does not "
                        "distinguish residents from visitors or identify why journeys changed"
                    )
                    extract = option["stimulus"][0]
                    assert extract.count(observation) == 1
                    option["stimulus"][0] = extract.replace(
                        observation, old_observation
                    )
                for question in option["questions"]:
                    context = question["authoring_context"]
                    if question["number"] in {"31", "32", "33"}:
                        assert context["extract_text"] == extract
                        context["extract_text"] = option["stimulus"][0]
                    if question["number"] == "33":
                        evaluation = (
                            "AO4, evaluation: Spare midday seats make gains more likely for flexible "
                            "travellers than for residents tied to peak departures. Without compensation, "
                            "lost sailings could outweigh fare savings if revenue falls below operating costs."
                        )
                        previous = (
                            "AO4, evaluation: People with fixed work or school hours cannot change travel times. "
                            "If revenue falls below operating costs, sailings may be withdrawn, reducing access despite cheaper tickets."
                        )
                        for lines in (
                            question["mark_scheme"],
                            context["observable_mark_points"],
                        ):
                            assert lines[3] == evaluation
                            lines[3] = previous
                        row = question["structured_mark_scheme"][7]
                        assert row["text"] == evaluation
                        row["text"] = previous
                    if question["number"] == "31":
                        # Verify the complete replacement before replaying the
                        # historical wording and the word budget derived from it.
                        prefix = (
                            "Using Figure 1.1 and the information in Extract 1, "
                            "calculate the percentage change in the "
                        )
                        assert question["prompt"] == (
                            f"{prefix}Ferry journeys index from 2019 to 2023. Give a signed percentage "
                            "to one decimal place."
                        )
                        assert context["max_prompt_words"] == 33
                        question["prompt"] = (
                            f"{prefix}primary index. Give your answer to one decimal place."
                        )
                        context["max_prompt_words"] = 27
                    if question["number"] == "32":
                        prefix = "Award 1 mark for a relevant economic mechanism. For example: "
                        current = prefix + (
                            "Easier access shifts the demand curve for ferry journeys to the right, "
                            "increasing journeys demanded at an unchanged fare."
                        )
                        previous_mechanism = prefix + (
                            "At an unchanged fare, better connections or a change in the need "
                            "to travel can shift the demand curve for ferry journeys."
                        )
                        for lines in (
                            question["mark_scheme"],
                            context["observable_mark_points"],
                        ):
                            assert lines[0] == current
                            lines[0] = previous_mechanism
                        knowledge_row = question["structured_mark_scheme"][0]
                        assert knowledge_row["text"] == current
                        knowledge_row["text"] = previous_mechanism
                    figure = context.get("figure")
                    if figure:
                        # The trusted review binding carries the unchanged printed source ID.
                        assert (
                            context.pop("bound_extract_id")
                            == question["source_references"][0]
                        )
                        assert figure["title"].endswith("(index points)")
                        assert (
                            figure.pop("reading_table_layout") == FIGURE_READINGS_LAYOUT
                        )
                        figure["title"] = figure["title"].replace(
                            "(index points)", "(2019 = 100)"
                        )
        # Keep both historical grids intact. Verify all current fields before
        # replaying the exact wording and budgets of the superseded tasks.
        assert hashlib.sha256(
            json.dumps(data, sort_keys=True).encode()
        ).hexdigest() == (
            "9d4c6c3c2d64337cd95de0eeae95bc51d54883108c0527c634f566622426b68e"
        )
        compared = next(
            q
            for section in data["sections"]
            for option in section["options"]
            for q in option["questions"]
            if q["rule_id"] == "extract_2_compare"
        )
        compared["prompt"] = (
            "Using Figure 2.1, compare the overall change from 2019 to 2023 "
            "in the export volume index with the freight cost index."
        )
        previous = [
            "In Figure 2.1, the export volume index increases by 14.2 index points, from 89.0 to 103.2.",
            "The Freight cost index decreases by 1.2 index points, from 118.0 to 116.8.",
            "The indices move in opposite directions. Their signed changes differ by 15.4 index points.",
        ]
        compared["mark_scheme"][:3] = previous
        compared["authoring_context"].update(
            max_prompt_words=24, observable_mark_points=previous
        )
        for row, text in zip(
            compared["structured_mark_scheme"][:3], previous, strict=True
        ):
            row["text"] = text
        paired = next(
            q
            for section in data["sections"]
            for option in section["options"]
            for q in option["questions"]
            if q["rule_id"] == "extract_2_identify"
        )
        definition = "Award 1 mark for knowing that an inverse relationship means one variable increases as the other decreases."
        paired["structured_mark_scheme"][0]["text"] = definition
        paired["mark_scheme"][0] = definition
        paired["authoring_context"]["observable_mark_points"][0] = definition
        # The historical digest below still covers all unchanged fields.
        assert hashlib.sha256(
            json.dumps(data, sort_keys=True).encode()
        ).hexdigest() == (
            "381e2d1acae3558bad764bab003f602e32fad2e7e79075917273ff83e77daa80"
        )
        paired["prompt"] = (
            "Using Figure 2.1, identify the relationship between movements in the export volume "
            "index and the freight cost index from 2019 to 2020. Support your answer with figures for both indices."
        )
        knowledge, application = paired["structured_mark_scheme"]
        knowledge.update(
            text="Award 1 mark for identifying the relationship: the export volume index rose and the freight cost index fell.",
            allow=["Accept equivalent wording that gives the correct relationship."],
            do_not_accept=[
                "For the relationship mark only: isolated numbers or an unsupported causal claim."
            ],
        )
        application.update(
            text="Award 1 mark for numerical evidence from 2019 to 2020: export volume index, 89 to 94.4; freight cost index, 118 to 116.",
            allow=[
                "Award this mark independently. Accept the correct signed change in index points for each series."
            ],
            do_not_accept=[],
        )
        paired["mark_scheme"][:2] = [knowledge["text"], application["text"]]
        paired["authoring_context"].update(
            max_prompt_words=33, observable_mark_points=paired["mark_scheme"][:2]
        )
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    assert digest == BASELINE[paper.paper_id]


@pytest.mark.parametrize("paper_id", list(RULES))
def test_cold_warm_and_repeated_builds_match_without_mutating_rule(paper_id):
    cold = RULES[paper_id].model_copy(deep=True)
    for section in cold.sections:
        for rules in [section.questions, *section.question_overrides.values()]:
            for question in rules:
                # These are the declared optional defaults in the built-in rules.
                question.expected_minutes = None
                question.intended_demand = None
    warm = cold.model_copy(deep=True)
    validate_rule(warm, SYLLABUS.topic_ids)
    cold_snapshot = cold.model_dump(mode="json")
    warm_snapshot = warm.model_dump(mode="json")
    first = build_paper(cold, SYLLABUS, 123).model_dump(mode="json")
    repeated = build_paper(cold, SYLLABUS, 123).model_dump(mode="json")
    prevalidated = build_paper(warm, SYLLABUS, 123).model_dump(mode="json")
    assert first == repeated == prevalidated
    assert cold.model_dump(mode="json") == cold_snapshot
    assert warm.model_dump(mode="json") == warm_snapshot


def test_nondefault_rule_timing_and_demand_are_preserved():
    rule = RULES["paper_1"].model_copy(deep=True)
    rule.sections[0].questions[0].expected_minutes = 7.25
    rule.sections[0].questions[0].intended_demand = "high"
    snapshot = rule.model_dump(mode="json")
    paper = build_paper(rule, SYLLABUS, 123)
    question = _questions(paper)[0]
    assert question.expected_minutes == 7.25
    assert question.authoring_context["completion_time_minutes"] == 7.25
    assert question.intended_demand == "high"
    assert rule.model_dump(mode="json") == snapshot


def test_invalid_rule_is_rejected_without_mutating_its_defaults():
    rule = RULES["paper_1"].model_copy(deep=True)
    rule.total_marks += 1
    snapshot = rule.model_dump(mode="json")
    with pytest.raises(ValueError, match="candidate marks total"):
        build_paper(rule, SYLLABUS, 123)
    assert rule.model_dump(mode="json") == snapshot


def test_actual_seed_fifteen_half_tie_matches_typed_answer_and_print(tmp_path):
    paper = build_paper(RULES["paper_1"], SYLLABUS, 15)
    question = next(q for q in _questions(paper) if q.kind == "calculation")
    assert question.authoring_context["calculation_variables"] == {
        "start": 88.0,
        "end": 86.9,
    }
    assert "Correct answer: −1.3%." in question.mark_scheme
    solution = IndependentSolver().solve(question, [])
    assert reconcile_solution(solution, question).passed
    incorrect = question.model_copy(update={"mark_scheme": ["Correct answer: -1.2%."]})
    assert not reconcile_solution(solution, incorrect).passed
    path = tmp_path / "half-tie-scheme.pdf"
    renderer.render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        text = _compact("\n".join(page.get_text() for page in document))
    assert "Correctanswer:−1.3%." in text


def test_first_128_legal_seeds_use_exact_half_up_calculation():
    checked = 0
    for seed in range(128):
        for rule in RULES.values():
            paper = build_paper(rule, SYLLABUS, seed)
            for question in _questions(paper):
                if question.kind != "calculation":
                    continue
                checked += 1
                values = question.authoring_context["calculation_variables"]
                start, end = (Decimal(str(values[key])) for key in ("start", "end"))
                expected = ((end - start) / start * 100).quantize(
                    Decimal("0.1"), rounding=ROUND_HALF_UP
                )
                printed = [point.replace("−", "-") for point in question.mark_scheme]
                assert f"Correct answer: {expected:.1f}%." in printed
                assert any(point.endswith(f"= {expected:.1f}%.") for point in printed)
    assert checked == 384


@pytest.fixture(params=[True, False])
def shifted_diagram(request):
    compact = request.param
    paper = build_paper(RULES["paper_1"], SYLLABUS, 15)
    question = next(q for q in _questions(paper) if q.kind == "diagram_analysis")
    # Keep the external-cost geometry test independent of the new short
    # question; the historic MPC/MSC drawing still serves other items.
    question = question.model_copy(
        update={"topic_id": "micro-6", "authoring_context": {}}
    )
    drawing = renderer.Drawing(
        98 * renderer.mm if compact else 245 * renderer.mm,
        70 * renderer.mm if compact else 76 * renderer.mm,
    )
    geometry = dict(
        x0=18 if compact else 388,
        y0=18 if compact else 38,
        width=235 if compact else 250,
        height=63 if compact else 145,
        compact=compact,
    )
    renderer._add_economics_diagram(drawing, question, shifted=True, **geometry)
    return drawing, question, geometry


def test_shifted_guide_ends_at_actual_drawn_curve_intersection(shifted_diagram):
    drawing, _, geometry = shifted_diagram
    lines = [part for part in drawing.contents if isinstance(part, renderer.Line)]
    demand = next(line for line in lines if line.x2 > line.x1 and line.y2 < line.y1)
    supplies = [line for line in lines if line.x2 > line.x1 and line.y2 > line.y1]
    # At a given output the social cost curve must sit above private cost.
    private, shifted_supply = supplies
    assert shifted_supply.x1 < private.x1
    assert shifted_supply.y2 > private.y1 + (shifted_supply.x2 - private.x1) * (
        private.y2 - private.y1
    ) / (private.x2 - private.x1)
    guide = next(
        line for line in lines if line.x1 == line.x2 and line.x1 != geometry["x0"]
    )
    for curve in (demand, shifted_supply):
        y = curve.y1 + (guide.x1 - curve.x1) * (curve.y2 - curve.y1) / (
            curve.x2 - curve.x1
        )
        assert guide.y2 == pytest.approx(y, abs=1e-8)


def test_shifted_labels_clear_curves_and_each_other(shifted_diagram):
    drawing, question, geometry = shifted_diagram
    labels = [
        part
        for part in drawing.contents
        if isinstance(part, renderer.String) and part.text in {"MPC", "MSC", "E1"}
    ]
    assert len(labels) == 3
    bounds = []
    for label in labels:
        ascent, descent = pdfmetrics.getAscentDescent(label.fontName, label.fontSize)
        box = fitz.Rect(
            label.x,
            label.y + descent,
            label.x
            + pdfmetrics.stringWidth(label.text, label.fontName, label.fontSize),
            label.y + ascent,
        )
        assert fitz.Rect(0, 0, drawing.width, drawing.height).contains(box)
        for part in drawing.contents:
            if not isinstance(part, renderer.Line) or part.x2 <= part.x1:
                continue
            left, right = max(box.x0, part.x1), min(box.x1, part.x2)
            if left > right:
                continue
            ys = [
                part.y1 + (x - part.x1) * (part.y2 - part.y1) / (part.x2 - part.x1)
                for x in (left, right)
            ]
            half_stroke = part.strokeWidth / 2
            assert max(ys) + half_stroke < box.y0 or min(ys) - half_stroke > box.y1, (
                label.text
            )
        bounds.append(box)
    for index, box in enumerate(bounds):
        assert not any(box.intersects(other) for other in bounds[index + 1 :])
    # The unshifted diagram's established label position must remain unchanged.
    unshifted = renderer.Drawing(drawing.width, drawing.height)
    renderer._add_economics_diagram(unshifted, question, shifted=False, **geometry)
    label = next(
        part
        for part in unshifted.contents
        if isinstance(part, renderer.String) and part.text == "MPC"
    )
    inset = 10 if geometry["compact"] else 18
    assert (label.x, label.y) == (
        geometry["x0"] + geometry["width"] - inset + 1,
        geometry["y0"] + geometry["height"] - inset - 2,
    )


@pytest.mark.parametrize(
    ("comparison", "inverse"), [(80, True), (90, False), (100, False)]
)
def test_paired_indices_separate_knowledge_from_application(comparison, inverse):
    from ocregen.generator import _extract_relationship_credit

    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080117)
    question = next(q for q in _questions(paper) if q.number == "35")
    quality = validate_mark_scheme_item(
        {
            **question.model_dump(mode="json"),
            "id": question.number,
            "evidence_ids": question.source_references,
        }
    )
    assert quality.has_evidence_binding and quality.has_credit_limits
    assert all(
        ref in question.structured_mark_scheme[1].text
        for ref in question.source_references
    )
    figure = question.authoring_context["figure"]
    figure["series"][0]["values"][:2] = [110, 120]
    figure["series"][1]["values"][:2] = [90, comparison]
    prompt, (knowledge, application) = _extract_relationship_credit(figure)
    assert prompt.startswith("Identify what an inverse relationship means.")
    assert "figures for both indices" in prompt
    assert knowledge.assessment_objective == "AO1" and knowledge.marks == 1
    assert "one variable increases as the other decreases" in knowledge.text
    assert application.assessment_objective == "AO2" and application.marks == 1
    assert (
        "110 to 120" in application.text and f"90 to {comparison}" in application.text
    )
    assert ("do not show" in application.text) == (not inverse)
    assert "both signed changes" in application.allow[0]


@pytest.mark.parametrize("seed", [0, 26080117])
def test_index_change_uses_the_exact_printed_series_and_interval(seed, tmp_path):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    question = next(q for q in _questions(paper) if q.number == "31")
    figure = question.authoring_context["figure"]
    (series,) = figure["series"]
    first, *_, last = figure["labels"]
    assert f"{series['label']} from {first} to {last}" in question.prompt
    assert series["label"].lower() in question.authoring_context["extract_text"].lower()
    assert "primary index" not in question.prompt

    path = tmp_path / "paper.pdf"
    renderer.render_question_paper(paper, path)
    with fitz.open(path) as document:
        text = " ".join(" ".join(page.get_text() for page in document).split())
    assert question.prompt in text


@pytest.mark.parametrize(
    ("seed", "first_measure", "second_measure", "first_change", "second_change"),
    [
        (
            26080117,
            "quantity of goods and services sold abroad",
            "price of transporting goods",
            "decreases by 1.1",
            "increases by 9.9",
        ),
        (
            0,
            "maximum sustainable output",
            "unfilled posts",
            "increases by 12.6",
            "increases by 10.0",
        ),
    ],
)
def test_comparison_distinguishes_knowledge_of_measures_from_readings(
    seed, first_measure, second_measure, first_change, second_change
):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    question = next(q for q in _questions(paper) if q.number == "34")
    assert "compare what" in question.prompt and "measure" in question.prompt
    assert "overall change from 2019 to 2023 in index points" in question.prompt
    first, second, applied = [p for p in question.structured_mark_scheme if p.marks]
    assert first.assessment_objective == second.assessment_objective == "AO1"
    assert first_measure in first.text and second_measure in second.text
    assert applied.assessment_objective == "AO2"
    assert "Figure 2.1" in applied.text
    assert first_change in applied.text and second_change in applied.text
    assert "Endpoints alone earn no mark" in applied.text
    quality = validate_mark_scheme_item(
        {
            **question.model_dump(mode="json"),
            "id": question.number,
            "evidence_ids": question.source_references,
        }
    )
    assert quality.has_evidence_binding


@pytest.mark.parametrize(
    ("seed", "expected", "opposite"),
    [
        (0, "Higher private installation costs", "Lower private installation costs"),
        (4, "Lower private installation costs", "Higher private installation costs"),
        (1, "to the right", "to the left"),
        (26080117, "to the left", "to the right"),
    ],
)
def test_first_mechanism_mark_tracks_the_direction_of_the_chart(
    seed, expected, opposite
):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    q = next(q for q in _questions(paper) if q.number == "32")
    mechanism, reading, application = [p for p in q.structured_mark_scheme if p.marks]
    assert expected in mechanism.text and opposite not in mechanism.text
    assert mechanism.assessment_objective == "AO1"
    if seed == 26080117:
        assert "fell" in reading.text and "Remote work" in application.text
        assert "better connections" not in mechanism.text


def test_offsetting_mechanisms_for_unchanged_uptake():
    paper = build_paper(RULES["paper_3"], SYLLABUS, 8)
    q = next(q for q in _questions(paper) if q.number == "32")
    mechanism = q.structured_mark_scheme[0].text
    assert "Lower private installation costs" in mechanism
    assert "Higher private installation costs" in mechanism
    assert "opposing effects" in mechanism


def test_ferry_policy_distinguishes_aggregate_journeys_from_resident_access():
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080117)
    q = next(q for q in _questions(paper) if q.number == "33")
    extract = q.authoring_context["extract_text"]
    assert "annual number of passenger journeys" in extract
    assert (
        "does not distinguish residents from visitors or identify why journeys changed"
        in extract
    )
    assert (
        "more likely for flexible travellers than for residents tied to peak departures"
        in q.mark_scheme[3]
    )
    assert "outweigh fare savings" in q.mark_scheme[3]
    assert "remote work" not in " ".join(q.mark_scheme)
