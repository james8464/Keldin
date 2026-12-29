from __future__ import annotations

import random
from copy import deepcopy
from pathlib import Path

import pymupdf as fitz
import pytest
from aqaecongen import generator, render_pdf
from aqaecongen.cli import generate_package
from aqaecongen.configs import RULES
from aqaecongen.investigation import investigation_for
from aqaecongen.syllabus import load_syllabus
from aqaecongen.written_tasks import PROFILES
from reportlab.graphics.shapes import Line, PolyLine, String

from Backend.Core.ai_assessment import (
    _checkpointed_review,
    _difficulty_candidate,
    _independently_validate_candidate,
    _tasks,
)
from Backend.Core.answer_projection import without_private_answer_keys
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.assessment_package import _extract_items, write_assessment_package
from Backend.Core.assessment_prompts import demand_item
from Backend.Core.assessment_quality import content_similarity
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.layout_conformance import conform_generated_documents
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.model_review import (
    require_difficulty_review,
    validate_saved_difficulty_evidence,
)
from Backend.Core.pdf_validation import _reading_order_score
from Backend.Core.preview_presentation import preview_presentation
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.solver_prompts import build_solver_prompt
from tests.generator_fixtures import OfflineClient

SYLLABUS_PATH = Path(__file__).parents[1] / "data/syllabus.json"
SYLLABUS = load_syllabus(SYLLABUS_PATH)


def test_paper_one_emits_chart_labels_and_mark_tariffs_in_reading_order(tmp_path):
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, 26091802)
    for role, render in (
        ("questions", render_pdf.render_question_paper),
        ("scheme", render_pdf.render_mark_scheme),
    ):
        output = tmp_path / f"{role}.pdf"
        render(paper, output)
        with fitz.open(output) as document:
            assert all(_reading_order_score(page) >= 0.95 for page in document)


def test_opportunity_cost_review_binds_the_two_steps_to_printed_output():
    blueprint = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[0]
    question = task.question

    class Reviewer(OfflineClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert question.prompt in prompt
            if "Audit this one-mark" in prompt:
                assert "Identify product Y" in prompt
                assert "Subtract the later quantity" in prompt
                return {"verdict": "pass", "failed_checks": []}
            assert "Verified answer: 12 units of product Y" in prompt
            return {"verdict": "sound", "issue": ""}

    reviewer = Reviewer()
    solution = _independently_validate_candidate(task, question, client=reviewer)
    assert solution.answer == "12 units of product Y"
    assert len(solution.steps) == 2
    assert _checkpointed_review(
        task, question, reviewer, "AQA A-level Economics", solution, None
    ).approved
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/economics", "3")
    )
    candidate = _difficulty_candidate(task, question)
    result = require_difficulty_review(
        reviewer,
        item_id=task.id,
        subject="AQA A-level Economics",
        target=target,
        candidate=candidate,
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == 2
    assert result.estimated_minutes == 1.5
    receipt = result.model_dump(mode="json")
    validate_saved_difficulty_evidence(
        receipt, target, item_id=task.id, candidate=candidate
    )
    changed = question.model_copy(
        update={"prompt": question.prompt.replace("68 units", "67 units")}
    )
    with pytest.raises(ValueError):
        validate_saved_difficulty_evidence(
            receipt,
            target,
            item_id=task.id,
            candidate=_difficulty_candidate(task, changed),
        )


@pytest.mark.parametrize(
    ("index", "answer"),
    [
        (
            5,
            "More of one product must be sacrificed to produce an extra unit of another",
        ),
        (7, "Using a simple rule of thumb because information is costly"),
        (11, "Total expenditure on the product rises"),
        (15, "Marginal cost crosses average cost at the minimum of average cost"),
        (17, "Low sunk costs for firms entering and leaving"),
        (20, "A powerful employer can hold wages below the competitive level"),
        (21, "The curve moves closer to the line of equality"),
        (22, "The output where social marginal cost equals social marginal benefit"),
        (25, "Real GDP per head"),
        (26, "It becomes larger"),
        (27, "Actual output exceeds the economy's sustainable trend"),
        (28, "Credit-financed consumption and investment weaken"),
    ],
)
def test_paper_three_concept_solution_uses_options_without_the_key(index, answer):
    blueprint = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    question = blueprint.sections[0].options[index].questions[0]
    public = without_private_answer_keys(question.model_dump(mode="json"))
    public["choices"].reverse()
    solution = IndependentSolver().solve_if_deterministic(
        {**public, "subject": "economics_aqa"}, []
    )
    assert solution is not None
    assert solution.answer == answer


@pytest.mark.parametrize(
    ("elasticity", "verb"), [("elastic", "fall"), ("inelastic", "rise")]
)
def test_expenditure_choice_accepts_modal_verb_but_not_two_correct_options(
    elasticity, verb
):
    paper = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    item = without_private_answer_keys(
        paper.sections[0].options[11].questions[0].model_dump(mode="json")
    )
    item["prompt"] = item["prompt"].replace("inelastic", elasticity)
    answer = f"Total expenditure must {verb}"
    item["choices"] = [
        answer,
        "Supply increases",
        "Quantity demanded rises",
        "Demand shifts to the left",
    ]
    solver = IndependentSolver()
    solution = solver.solve_if_deterministic({**item, "subject": "economics_aqa"}, [])
    assert solution is not None and solution.answer == answer
    item["choices"][1] = f"Total expenditure on the product {verb}s"
    with pytest.raises(ValueError, match="one correct"):
        solver.solve_if_deterministic({**item, "subject": "economics_aqa"}, [])


@pytest.mark.parametrize(
    ("number", "alternative"),
    [
        (6, "The next extra unit costs more forgone output"),
        (26, "Inflation-adjusted GDP per person"),
    ],
)
def test_retrieval_rejects_a_second_true_choice(number, alternative):
    paper = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    question = paper.sections[0].options[number - 1].questions[0]
    public = without_private_answer_keys(question.model_dump(mode="json"))
    public["choices"][(question.correct_choice + 1) % 4] = alternative
    with pytest.raises(ValueError, match="distractors"):
        IndependentSolver().solve_if_deterministic(
            {**public, "subject": "economics_aqa"}, []
        )


@pytest.mark.parametrize(
    ("number", "original", "replacement"),
    [
        (5, "rises", "falls"),
        (15, "falls", "rises"),
        (30, "180.0 to 200.0", "200.0 to 180.0"),
    ],
)
def test_index_choice_rejects_printed_changes_that_contradict_the_source(
    number, original, replacement
):
    paper = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    question = paper.sections[0].options[number - 1].questions[0]
    item = without_private_answer_keys(question.model_dump(mode="json"))
    solver = IndependentSolver()
    solution = solver.solve_if_deterministic(item, [])
    assert (
        solution is not None
        and solution.answer == question.choices[question.correct_choice]
    )
    assert original in item["prompt"]
    item["prompt"] = item["prompt"].replace(original, replacement)
    with pytest.raises(ValueError, match="printed index"):
        solver.solve_if_deterministic(item, [])


def test_index_increase_requires_a_higher_final_reading():
    paper = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    item = without_private_answer_keys(
        paper.sections[0].options[29].questions[0].model_dump(mode="json")
    )
    values = item["authoring_context"]["selected_response_contract"]["inputs"]
    values["final"] = values["initial"]
    with pytest.raises(ValueError, match="printed index must rise"):
        IndependentSolver().solve_if_deterministic(item, [])


@pytest.mark.parametrize(
    ("number", "field", "value"),
    [(5, "rate_percent", "15.01"), (30, "final", "179.0")],
)
def test_fixed_index_rejects_unprinted_precision_and_impossible_rises(
    number, field, value
):
    paper = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    question = paper.sections[0].options[number - 1].questions[0]
    item = without_private_answer_keys(question.model_dump(mode="json"))
    inputs = item["authoring_context"]["selected_response_contract"]["inputs"]
    if field == "final":
        item["prompt"] = item["prompt"].replace(inputs[field], value)
    inputs[field] = value
    with pytest.raises(ValueError, match="printed index"):
        IndependentSolver().solve_if_deterministic(item, [])


@pytest.mark.parametrize(
    ("paper", "seed", "option", "premise"),
    [
        ("1", 26091802, 0, "raises output per worker and lowers unit costs"),
        ("1", 26091802, 1, "offers better value than buyers previously believed"),
        ("2", 26091803, 1, "Autonomous investment has increased"),
    ],
)
def test_extract_explanation_derives_causal_steps_only_with_the_printed_premise(
    paper, seed, option, premise
):
    blueprint = generator.build_paper(RULES[f"paper_{paper}"], SYLLABUS, seed)
    group = blueprint.sections[0].options[option]
    question = group.questions[1]
    public = question.model_dump(include={"number", "prompt", "kind", "marks"})
    public["subject"] = "economics_aqa"
    source = EvidenceRecord(id="Extract A", text=group.stimulus[0])
    assert premise in source.text

    solver = IndependentSolver()
    solution = solver.solve_if_deterministic(public, [source])
    assert solution is not None
    assert solution.evidence_ids == ["Extract A"]
    assert len(solution.steps) == 3
    altered = source.model_copy(
        update={"text": source.text.replace(premise, "has changed")}
    )
    assert solver.solve_if_deterministic(public, [altered]) is None


@pytest.mark.parametrize(
    ("paper", "seed", "option", "proposal"),
    [
        ("1", 26091802, 0, "a time-limited investment allowance"),
        ("1", 26091802, 1, "a verified comparison service"),
        ("2", 26091803, 1, "a temporary programme of high-return public investment"),
    ],
)
def test_discussion_solution_depends_on_the_printed_policy_proposal(
    paper, seed, option, proposal
):
    blueprint = generator.build_paper(RULES[f"paper_{paper}"], SYLLABUS, seed)
    tasks = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(item for item in tasks if item.key == (0, option, 3))

    class CompactLocal(OfflineClient):
        compact_local_ollama = True

    solution = _independently_validate_candidate(
        task, task.question, client=CompactLocal()
    )
    assert solution.evidence_ids == ["Extract A", "Extract C"]
    assert len(solution.steps) == 6
    _, _, extract = task.option.stimulus[:3]
    assert proposal in extract
    sources = [
        EvidenceRecord(id="Extract A", text=task.option.stimulus[0]),
        EvidenceRecord(
            id="Extract C", text=extract.replace(proposal, "an unspecified policy")
        ),
    ]
    public = without_private_answer_keys(task.question.model_dump(mode="json"))
    assert (
        IndependentSolver().solve_if_deterministic(
            {**public, "subject": "economics_aqa"}, sources
        )
        is None
    )


def test_multiplier_investigation_uses_changes_in_both_printed_series():
    blueprint = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[30]

    class CompactLocal(OfflineClient):
        compact_local_ollama = True

    solution = _independently_validate_candidate(
        task, task.question, client=CompactLocal()
    )
    assert solution.evidence_ids == ["Extract A", "Extract B"]
    assert "£48 million per year" in solution.steps[1]
    assert "£72 million per year" in solution.steps[2]
    assert "ratio of 1.50" in solution.steps[2]
    assert "cannot identify the causal multiplier" in solution.steps[-1]


def test_trade_investigation_uses_signed_changes_from_the_insert():
    blueprint = generator.build_paper(RULES["paper_3"], SYLLABUS, 26091804)
    tasks = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})

    class CompactLocal(OfflineClient):
        compact_local_ollama = True

    investigation, explanation, recommendation = [
        _independently_validate_candidate(task, task.question, client=CompactLocal())
        for task in tasks[-3:]
    ]
    assert (
        investigation.evidence_ids
        == explanation.evidence_ids
        == ["Extract A", "Extract B"]
    )
    assert recommendation.evidence_ids == [
        "Extract A",
        "Extract B",
        "Extract C",
        "Extract D",
    ]
    assert "changes by -10 points" in investigation.steps[1]
    assert "+28 million pounds per year" in investigation.steps[2]
    assert "cannot establish that depreciation caused them" in investigation.steps[-1]
    assert "elasticities must exceed one" in explanation.steps[1]
    assert "no causal exchange-rate effect" in recommendation.steps[3]


def test_paper_three_multiplier_explanation_and_recommendation_keep_the_case():
    blueprint = generator.build_paper(RULES["paper_3"], SYLLABUS, 26080104)
    tasks = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})

    class CompactLocal(OfflineClient):
        compact_local_ollama = True

    explanation, recommendation = [
        _independently_validate_candidate(task, task.question, client=CompactLocal())
        for task in tasks[-2:]
    ]
    assert explanation.evidence_ids == ["Extract A", "Extract B"]
    assert "Use evidence from the source insert" in tasks[-2].question.prompt
    assert recommendation.evidence_ids == [
        "Extract A",
        "Extract B",
        "Extract C",
        "Extract D",
    ]
    assert any(
        "£48 million" in step and "£72 million" in step for step in recommendation.steps
    )
    assert any("Lower interest rates" in step for step in recommendation.steps)
    assert "Delay or choose" in recommendation.steps[-1]


def test_alternative_index_questions_use_distinct_cases_without_changing_seeded_data():
    blueprint = generator.build_paper(RULES["paper_2"], SYLLABUS, 26080103)
    first, second = blueprint.sections[0].options
    assert first.chart_title != second.chart_title
    assert first.chart_values == [82.0, 78.7, 85.0, 80.8, 82.4]
    assert second.chart_values == [88.0, 91.5, 97.0, 102.8, 106.9]
    first_prompt, second_prompt = first.questions[0].prompt, second.questions[0].prompt
    assert content_similarity(first_prompt, second_prompt) < 0.84


@pytest.mark.parametrize(
    ("paper", "seed"), [("paper_1", 26080102), ("paper_2", 26080103)]
)
@pytest.mark.parametrize(
    ("index", "steps", "minutes"), [(8, 5, "22.5"), (9, 6, "37.5")]
)
def test_theory_essay_has_verified_reasoning_without_a_case(
    paper, seed, index, steps, minutes
):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, seed)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[index]
    question = task.question

    class Reviewer(OfflineClient):
        compact_local_ollama = True
        credit = "reasoning"
        quote = next(
            point.text
            for point in question.structured_mark_scheme
            if point.marks
            and (
                point.assessment_objective == "AO3"
                if index == 8
                else "judgement" in point.text
            )
        )

        def generate_json(self, prompt):
            if prompt.startswith("Audit"):
                assert question.prompt in prompt
                assert minutes in prompt
                return {"verdict": "pass", "failed_checks": []}
            if "Classify judging" in prompt:
                assert question.prompt in prompt
                assert "for or against the view" in prompt
                return {"judging": "open"}
            if "Classify this mark criterion" in prompt:
                assert self.quote in prompt
                assert all(
                    point.text not in prompt
                    for point in question.structured_mark_scheme
                    if point.assessment_objective == "AO1"
                )
                return {"credit": self.credit}
            assert "criterion_number" in prompt
            return {
                "criterion_number": next(
                    (
                        int(line.split(".", 1)[0])
                        for line in prompt.splitlines()
                        if line.endswith(". " + self.quote)
                    ),
                    0,
                )
            }

    reviewer = Reviewer()
    solution = _independently_validate_candidate(task, question, client=reviewer)
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert not solution.evidence_ids
    assert len(solution.steps) == steps
    assert _checkpointed_review(
        task, question, reviewer, "AQA A-level Economics", solution, None
    ).approved
    reviewer.credit = "recall"
    if index == 9:
        reviewer.quote = "An invented criterion"
    assert not _checkpointed_review(
        task, question, reviewer, "AQA A-level Economics", solution, None
    ).approved
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/economics", paper[-1])
    )
    result = require_difficulty_review(
        reviewer,
        item_id=task.id,
        subject="AQA A-level Economics",
        target=target,
        candidate=_difficulty_candidate(task, question),
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == steps


@pytest.mark.parametrize(
    ("paper", "seed", "index", "condition"),
    [
        ("paper_1", 26080102, 3, "a monopsony"),
        ("paper_1", 26080102, 7, "entry is credible and customers can switch"),
        ("paper_2", 26080103, 3, "a supply disruption"),
        ("paper_2", 26080103, 7, "near capacity"),
        ("paper_2", 26080104, 7, "existing contracts delay the response"),
    ],
)
def test_discussion_preserves_proposition_and_reviews_independent_case_reasoning(
    paper, seed, index, condition
):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, seed)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[index]
    question = task.question

    class Reviewer(OfflineClient):
        compact_local_ollama = True
        judgement = "open"

        def generate_json(self, prompt):
            if "Audit this printed 25-mark task" in prompt:
                assert question.prompt in prompt
                assert "37.5 minutes" in prompt
                return {"verdict": "pass", "failed_checks": []}
            if "criterion_number" in prompt:
                assert f"4. {question.mark_scheme[3]}" in prompt
                return {"criterion_number": 4}
            assert question.prompt in prompt
            assert "for or against the view" in prompt
            return {"judging": self.judgement}

    reviewer = Reviewer()
    solution = _independently_validate_candidate(task, question, client=reviewer)
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.evidence_ids == ["Extract A", "Extract C"]
    assert len(solution.steps) == 6
    assert condition in solution.answer
    changed = question.model_copy(update={"prompt": "Discuss a different policy."})
    with pytest.raises(ValueError, match="changed the printed proposition"):
        _independently_validate_candidate(task, changed, client=reviewer)

    assert _checkpointed_review(
        task, question, reviewer, "AQA A-level Economics", solution, None
    ).approved
    reviewer.judgement = "fixed"
    assert not _checkpointed_review(
        task, question, reviewer, "AQA A-level Economics", solution, None
    ).approved
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/economics", paper[-1])
    )
    projection = _difficulty_candidate(task, question)
    result = require_difficulty_review(
        reviewer,
        item_id=task.id,
        subject="AQA A-level Economics",
        target=target,
        candidate=projection,
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == 6
    validate_saved_difficulty_evidence(
        result.model_dump(mode="json"), target, item_id=task.id, candidate=projection
    )


@pytest.mark.parametrize(
    ("paper", "seed"), [("paper_1", 26080102), ("paper_2", 26080103)]
)
def test_examiner_diagram_is_only_available_to_the_mark_scheme(paper, seed):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, seed)
    question = blueprint.sections[0].options[0].questions[2]
    effect = question.authoring_context["written_diagram_contract"]["effect"]
    blind_item = without_private_answer_keys(question.model_dump(mode="json"))
    prompt = build_solver_prompt(blind_item, [], [])
    assert question.prompt in prompt
    assert "written_diagram_contract" not in prompt
    assert effect not in prompt
    assert question.authoring_context["written_diagram_contract"]["effect"] == effect


def test_depreciation_explanation_derives_adjustment_timing_from_the_extract():
    blueprint = generator.build_paper(RULES["paper_2"], SYLLABUS, 26080104)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[5]

    class CompactLocal(OfflineClient):
        compact_local_ollama = True

    solution = _independently_validate_candidate(
        task, task.question, client=CompactLocal()
    )
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.evidence_ids == ["Extract A"]
    assert len(solution.steps) == 3
    assert "Before renewal" in solution.steps[1]
    assert "If export supply can grow" in solution.steps[2]


@pytest.mark.parametrize(
    ("paper", "seed", "direction", "assumption"),
    [
        ("paper_1", 26080102, "right", "unchanged upward-sloping labour supply"),
        (
            "paper_2",
            26080103,
            "left",
            "unchanged upward-sloping short-run aggregate supply",
        ),
    ],
)
def test_diagram_review_derives_the_shift_from_the_printed_case(
    paper, seed, direction, assumption
):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, seed)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[2]
    question = task.question
    solution = _independently_validate_candidate(task, question, client=OfflineClient())
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.evidence_ids == ["Extract A"]
    assert direction in solution.answer
    assert assumption in solution.answer

    class Reviewer(OfflineClient):
        compact_local_ollama = True
        outcome = "rise" if direction == "right" else "fall"

        def generate_json(self, prompt):
            if "Audit the workload" in prompt:
                assert question.prompt in prompt
                assert assumption in prompt
                return {"verdict": "pass", "failed_checks": []}
            assert question.mark_scheme[1] in prompt
            return {"direction": self.outcome}

    reviewer = Reviewer()
    assert _checkpointed_review(
        task, question, reviewer, "AQA A-level Economics", solution, None
    ).approved
    reviewer.outcome = "fall" if direction == "right" else "rise"
    assert not _checkpointed_review(
        task, question, reviewer, "AQA A-level Economics", solution, None
    ).approved
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/economics", paper[-1])
    )
    projection = _difficulty_candidate(task, question)
    result = require_difficulty_review(
        reviewer,
        item_id=task.id,
        subject="AQA A-level Economics",
        target=target,
        candidate=projection,
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == 3
    validate_saved_difficulty_evidence(
        result.model_dump(mode="json"), target, item_id=task.id, candidate=projection
    )

    question.authoring_context["written_diagram_contract"]["direction"] = "outward"
    with pytest.raises(ValueError, match="diagram credit disagrees"):
        _independently_validate_candidate(task, question, client=OfflineClient())


@pytest.mark.parametrize(
    ("seed", "topic", "affected_outcomes", "marking_evidence"),
    [
        (1, "4.1.4", "equilibrium price and quantity", "both equilibria"),
        (1, "4.1.7", "the distribution of disposable income", "line of equality"),
        (3, "4.1.1", "production possibilities", "both frontiers"),
    ],
)
def test_diagram_task_asks_for_the_outcome_its_scheme_assesses(
    seed, topic, affected_outcomes, marking_evidence
):
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=seed)
    question = next(
        option.questions[2]
        for option in paper.sections[0].options
        if option.questions[2].topic_id == topic
    )
    assert f"is likely to affect {affected_outcomes}" in question.prompt
    assert question.authoring_context["preserve_prompt"] is True
    assert question.authoring_context["preserve_mark_scheme"] is True
    top_level = next(point for point in question.mark_scheme if "top level" in point)
    assert marking_evidence in top_level
    if topic != "4.1.4":
        assert "equilibria" not in top_level


def test_price_comparison_source_justifies_the_consumer_demand_shift():
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=0)
    option = next(
        option
        for option in paper.sections[0].options
        if option.questions[2].topic_id == "4.1.2"
    )
    assert "better value than buyers previously believed" in " ".join(option.stimulus)
    assert "favourable new information about value" in option.questions[2].prompt


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_3"])
def test_mark_scheme_paginates_long_item_guidance(tmp_path, paper_id):
    paper = generator.build_paper(RULES[paper_id], SYLLABUS, seed=72)
    question = paper.sections[1].options[0].questions[-1]
    expected = []
    for index, credit in enumerate(question.structured_mark_scheme[:8]):
        for field, label in (("allow", "Allow"), ("do_not_accept", "Do not accept")):
            instruction = (
                f"Evidence marker {index} {label}. "
                "The argument must distinguish the transmission channel and compare "
                "distributional effects with the short-run aggregate outcome. "
                "The final judgement should be supported by evidence from the case."
            )
            setattr(credit, field, [instruction])
            expected.append(f"{label}: {instruction}")
    assert len(expected) == 16
    path = tmp_path / "scheme.pdf"
    with preview_presentation(True):
        render_pdf.render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        text = " ".join(" ".join(page.get_text() for page in document).split())
        page_count = document.page_count
    assert all(instruction in text for instruction in expected)
    paper_number = paper_id[-1]
    package = write_assessment_package(
        paper,
        tmp_path / "assessment.json",
        subject="economics_aqa",
        paper_number=paper_number,
        preview=True,
        provider=None,
        model=None,
    )
    report = conform_generated_documents(
        "economics_aqa",
        paper_number,
        {"mark_scheme": path, "assessment_package": package},
    )["mark_scheme"]
    assert report["actual_page_count"] == page_count
    assert report["rendered_scheme_matches_blueprint"] is True


def test_marker_instructions_on_structured_credit_are_printed(tmp_path):
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=72)
    question = paper.sections[0].options[0].questions[3]
    credit = question.structured_mark_scheme[0]
    credit.alternatives = ["An evidence-based rival policy."]
    credit.allow = ["Use the output band <Q> & show evidence."]
    credit.do_not_accept = ["An unsupported claim about all consumers."]
    credit.ignore = ["A repeated example without further analysis."]
    credit.depends_on = ["A causal explanation grounded in the extract."]
    path = tmp_path / "scheme.pdf"
    render_pdf.render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        text = " ".join(" ".join(page.get_text() for page in document).split())
    for instruction in (
        "Accept: An evidence-based rival policy.",
        "Allow: Use the output band <Q> & show evidence.",
        "Do not accept: An unsupported claim about all consumers.",
        "Ignore: A repeated example without further analysis.",
        "Depends on: A causal explanation grounded in the extract.",
    ):
        assert instruction in text


def test_paper_two_mark_scheme_reads_footer_after_guidance(tmp_path):
    paths = generate_package(
        paper="2", output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=26080103
    )
    with fitz.open(paths["mark_scheme"]) as document:
        assert "Page 1" not in document[0].get_text().splitlines()
        assert document[0].get_text().splitlines()[-1] != "1"
        # The scheme uses a bare folio, alternating on the outside edge.
        for index in (1, 2):
            page = document[index]
            lines = page.get_text().splitlines()
            assert lines[-1] == str(index + 1)
            x0, y0, x1, _, number, *_ = page.get_text("words")[-1]
            assert number == lines[-1]
            assert y0 == pytest.approx(page.rect.height - 44, abs=1)
            outside_margin = x0 if index == 1 else page.rect.width - x1
            assert outside_margin == pytest.approx(42.5, abs=1)
        assert "Marking guidance" in document[1].get_text().splitlines()[:-1]


def test_income_inequality_investigation_has_two_relevant_comparisons():
    paper = generator.build_paper(RULES["paper_3"], SYLLABUS, seed=1422981550)
    case = next(section.options[0] for section in paper.sections if section.id == "B")
    question = case.questions[0]
    assert question.number == "31"
    assert "disposable-income inequality" in question.prompt
    extract_b = case.stimulus[1]
    credit = "\n".join(question.mark_scheme)
    for indicator in ("Gini coefficient", "poorest fifth"):
        assert indicator in extract_b
        assert indicator in credit
    assert "does not by itself demonstrate causation" in credit
    assert "and state whether it supports the proposition" not in credit
    assert "and state whether it supports the proposition" not in "\n".join(
        case.questions[1].mark_scheme
    )


@pytest.mark.parametrize("seed", [3, 11, 29])
@pytest.mark.parametrize("topic", SYLLABUS.topics, ids=lambda topic: topic.id)
def test_every_investigation_owns_its_printed_comparisons_and_credit(topic, seed):
    rule = RULES["paper_3"]
    section = next(section for section in rule.sections if section.id == "B")
    case, next_number = generator._build_written_option(
        rule,
        generator.resolve_question_rules(section, 1),
        section.id,
        1,
        31,
        topic,
        random.Random(seed),
    )
    case_id = int(case.title.rsplit("(", maxsplit=1)[1][:-1])
    expected = investigation_for(topic.id, case_id)
    assert next_number == 34
    assert len(set(expected.observations)) == 2
    assert expected.source_text in case.stimulus[1]
    assert expected.evaluation not in " ".join(case.stimulus)
    assert expected.evaluation in " ".join(case.questions[0].mark_scheme)
    assert "Bank lending criteria and electricity tariffs changed" in case.stimulus[3]
    assert "association does not by itself establish causation" not in case.stimulus[3]
    assert all(
        point in " ".join(case.questions[0].mark_scheme)
        for point in expected.marking_points
    )
    assert all(
        "activity index changed" not in " ".join(q.mark_scheme)
        for q in case.questions[1:]
    )
    assert [q.marks for q in case.questions] == [10, 15, 25]
    awarded = {
        p.assessment_objective: p.text
        for p in case.questions[0].structured_mark_scheme
        if p.marks
    }
    assert all(observation in awarded["AO2"] for observation in expected.observations)
    assert "Explain the economic mechanism" in awarded["AO3"]
    assert "Reach a supported judgement" in awarded["AO4"]


def test_income_inequality_comparisons_are_printed_in_insert_and_scheme(tmp_path):
    paths = generate_package(
        paper="3", output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=1422981550
    )
    conform_generated_documents("economics_aqa", "3", paths)
    evidence = investigation_for("4.1.7", 4874)
    for role in ("source_booklet", "mark_scheme"):
        with fitz.open(paths[role]) as document:
            text = " ".join(" ".join(page.get_text() for page in document).split())
            assert all(observation in text for observation in evidence.observations)
            assert evidence.limitation in text
            assert (evidence.evaluation in text) == (role == "mark_scheme")


@pytest.mark.parametrize("paper", ["1", "2"])
def test_context_mark_scheme_has_no_empty_guidance_continuations(tmp_path, paper):
    paths = generate_package(
        paper=paper, output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=72
    )
    with fitz.open(paths["mark_scheme"]) as document:
        pages = [" ".join(page.get_text().split()) for page in document]
    continuations = [page for page in pages if "Guidance page 2 of 2." in page]
    assert sum("Expected diagram" in page for page in continuations) == 2
    assert all("Expected diagram" in page or "•" in page for page in continuations)
    report = conform_generated_documents("economics_aqa", paper, paths)
    assert report["mark_scheme"]["checked_parts"] == 14


def test_context_mark_scheme_rejects_a_duplicated_page(tmp_path):
    paths = generate_package(
        paper="1", output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=72
    )
    tampered = tmp_path / "tampered.pdf"
    with fitz.open(paths["mark_scheme"]) as document:
        document.delete_page(7)
        document.copy_page(4, to=7)
        document.save(tampered)
    paths["mark_scheme"] = tampered
    with pytest.raises(LayoutConformanceError, match="marking content"):
        conform_generated_documents("economics_aqa", "1", paths)


@pytest.mark.parametrize("paper", ["1", "2"])
def test_expected_diagram_stays_inside_the_answer_column(tmp_path, paper):
    paths = generate_package(
        paper=paper, output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=123
    )
    with fitz.open(paths["mark_scheme"]) as document:
        diagrams = [page for page in document if "Expected diagram" in page.get_text()]
        assert len(diagrams) == 2
        for page in diagrams:
            paths = page.get_drawings()
            vertical_grid = sorted(
                {
                    path["rect"].x0
                    for path in paths
                    if path["width"] == 0.5
                    and path["rect"].width == 0
                    and path["rect"].height > 100
                }
            )
            assert len(vertical_grid) == 4
            answer_right = vertical_grid[-2]
            axes = [
                path["rect"]
                for path in paths
                if path["rect"].height == 0 and 200 < path["rect"].width < 400
            ]
            assert axes
            assert all(axis.x1 < answer_right for axis in axes)


def test_seeded_public_calculation_agrees_with_its_output_contract():
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=72)
    before = deepcopy(paper.model_dump(mode="json"))
    option = paper.sections[0].options[0]
    question = option.questions[0]
    assert option.chart_values == [88.0, 99.4, 112.3, 113.4, 111.1]
    assert question.authoring_context["calculation_variables"] == {
        "start": 88.0,
        "end": 111.1,
    }
    assert "((111.1 − 88.0) ÷ 88.0) × 100" in question.mark_scheme[0]
    solution = IndependentSolver().solve(question.model_dump(mode="json"), [])
    assert solution.answer_slots == {"percentage_change": "26.3%"}
    assert reconcile_solution(solution, question).passed
    assert "Correct answer: 26.3%." in question.mark_scheme
    exported = _extract_items(before, subject="economics_aqa", paper_number="1")[0]
    assert "Correct answer: 26.3%." in exported["mark_scheme"]
    assert reconcile_solution(solution, exported).passed
    stale = question.model_copy(update={"mark_scheme": ["Correct answer: 26.2%."]})
    assert not reconcile_solution(solution, stale).passed
    assert paper.model_dump(mode="json") == before


@pytest.mark.parametrize(
    ("paper", "seed"), [("paper_1", 26080102), ("paper_2", 26080103)]
)
def test_offline_index_editor_checks_printed_endpoints_and_signed_credit(paper, seed):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, seed)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[0]
    question = task.question
    solution = _independently_validate_candidate(task, question, client=OfflineClient())

    class Editor(OfflineClient):
        compact_local_ollama = True
        issue = ""

        def generate_json(self, prompt):
            assert question.prompt in prompt
            assert f"2024 = {task.option.chart_values[0]}" in prompt
            assert f"2028 = {task.option.chart_values[-1]}" in prompt
            assert solution.answer_slots["percentage_change"] in prompt
            assert "direction in words" in prompt
            assert "declared-numeric-outputs-only" not in prompt
            return {"verdict": "defect" if self.issue else "sound", "issue": self.issue}

    editor = Editor()

    def review():
        return _checkpointed_review(
            task, question, editor, "AQA A-level Economics", solution, None
        )

    assert review().approved
    editor.issue = "The marking does not credit a valid method."
    assert review().issues == [editor.issue]

    class DemandReviewer(OfflineClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert "reading the dated figures" in prompt
            assert "three-minute allocation" in prompt
            assert "Select the printed 2024 index" in prompt
            assert solution.answer_slots["percentage_change"] not in prompt
            return {"verdict": "pass", "failed_checks": []}

    projection = _difficulty_candidate(task, question)
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/economics", paper[-1])
    )
    result = require_difficulty_review(
        DemandReviewer(),
        item_id=task.id,
        subject="AQA A-level Economics",
        target=target,
        candidate=projection,
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == 2
    assert result.independent_solution_steps == 1
    assert result.public_task_operation_evidence is not None
    assert result.public_task_operation_evidence.verified_operations == [
        "transform",
        "contextualise",
    ]
    evidence = result.model_dump(mode="json")
    validate_saved_difficulty_evidence(
        evidence, target, item_id=task.id, candidate=projection
    )
    with pytest.raises(ValueError, match="disagrees with verified workload"):
        validate_saved_difficulty_evidence(
            {**evidence, "reasoning_steps": 1},
            target,
            item_id=task.id,
            candidate=projection,
        )
    task.option.chart_values[-1] += 1
    with pytest.raises(ValueError, match="differs from the printed index"):
        _independently_validate_candidate(task, question, client=OfflineClient())


def test_offline_economics_solver_sees_only_printed_case_facts():
    blueprint = generator.build_paper(RULES["paper_2"], SYLLABUS, seed=3)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[1]
    question = task.question
    credit = question.structured_mark_scheme[0].text
    quote = "Real GDP has risen faster than population"
    mechanism = "Aggregate output has grown faster than the number of people, so real output per person has risen."
    consequence = "This suggests higher average material living standards. Unpaid work and the distribution of income remain unmeasured."

    class Solver(OfflineClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert question.prompt in prompt
            assert quote in prompt
            assert "the activity index" not in prompt.casefold()
            assert "Extract B" not in prompt
            assert credit not in prompt
            return {
                "extract_quote": quote,
                "mechanism": mechanism,
                "consequence": consequence,
            }

    solution = _independently_validate_candidate(task, question, client=Solver())
    assert solution.answer == " ".join((quote, mechanism, consequence))
    assert solution.evidence_ids == ["Extract A"]
    assert reconcile_solution(solution, question).passed


@pytest.mark.parametrize(
    ("paper", "seed"), [("paper_1", 26080102), ("paper_2", 26080103)]
)
def test_offline_case_trace_is_independently_derived_from_extract_a(paper, seed):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, seed)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[1]

    class NoModel(OfflineClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            pytest.fail("The supported public causal trace should be derived in code")

    solution = _independently_validate_candidate(task, task.question, client=NoModel())
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.evidence_ids == ["Extract A"]
    assert len(solution.steps) == 3

    class Editor(OfflineClient):
        compact_local_ollama = True
        outcome = ""

        def generate_json(self, prompt):
            assert task.question.structured_mark_scheme[0].text in prompt
            return {"outcome": self.outcome}

    editor = Editor()
    expected = "increase" if paper == "paper_1" else "decrease"
    for outcome in (expected, "unclear"):
        editor.outcome = outcome
        review = _checkpointed_review(
            task, task.question, editor, "AQA A-level Economics", solution, None
        )
        assert review.approved is (outcome == expected)


@pytest.mark.parametrize(
    ("start", "end", "answer"),
    [
        (80.0, 80.6, "0.8%"),
        (80.0, 79.4, "−0.8%"),
        (100.0, 105.0, "5.0%"),
        (100.0, 100.0, "0.0%"),
    ],
)
def test_calculation_and_indicative_content_share_the_numeric_display(
    start, end, answer
):
    topic = next(topic for topic in SYLLABUS.topics if topic.id == "4.1.3")
    profile = PROFILES[topic.id]
    values = [start, end]
    question = generator._written_question(
        RULES["paper_1"].sections[0].questions[0],
        "1",
        topic,
        "rail freight",
        1234,
        values,
        random.Random(1),
        is_data=True,
        paper_id="paper_1",
        task_profile=profile,
    )
    solution = IndependentSolver().solve(question.model_dump(mode="json"), [])
    assert solution.answer_slots == {"percentage_change": answer}
    assert f"Correct answer: {answer}." in question.mark_scheme
    indicative = generator._paper_three_indicative_content(
        topic,
        "rail freight",
        1234,
        values,
        "demand",
        include_evaluation=False,
    )
    assert f"equivalent to {answer}," in indicative[0]
    assert values == [start, end]


def _on_curve(point, curve):
    x1, y1, x2, y2 = curve.points
    x, y = point
    assert (x - x1) * (y2 - y1) == pytest.approx((y - y1) * (x2 - x1))
    assert min(x1, x2) <= x <= max(x1, x2)
    assert min(y1, y2) <= y <= max(y1, y2)


def test_externality_guides_show_original_and_new_social_optima():
    contract = deepcopy(PROFILES["4.1.8"].diagram_contract)
    before = deepcopy(contract)
    drawing = render_pdf._economic_diagram("4.1.8", "3", contract)
    msb, mpc, original_msc, new_msc = [
        item for item in drawing.contents if isinstance(item, PolyLine)
    ]
    guides = [
        item
        for item in drawing.contents
        if isinstance(item, Line) and item.strokeDashArray == [3, 3]
    ]
    assert len(guides) == 3
    new_social, original_social, market = guides
    assert new_social.x1 < original_social.x1 < market.x1
    for guide, cost in (
        (new_social, new_msc),
        (original_social, original_msc),
        (market, mpc),
    ):
        assert guide.x1 == guide.x2
        assert guide.y1 == 28
        _on_curve((guide.x2, guide.y2), msb)
        _on_curve((guide.x2, guide.y2), cost)
    labels = {item.text: item for item in drawing.contents if isinstance(item, String)}
    assert labels["Qs2"].x + 7 == new_social.x1
    assert labels["Qs1"].x + 7 == original_social.x1
    assert labels["Qm"].x + 7 == market.x1
    assert {"MSB", "MPC", "MSC1", "MSC2", "Qs1", "Qs2", "Qm"} <= labels.keys()
    assert contract == before


def test_generated_expected_diagram_uses_the_bound_source_without_mutation(monkeypatch):
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=6)
    before = deepcopy(paper.model_dump(mode="json"))
    question = paper.sections[0].options[1].questions[2]
    assert question.topic_id == "4.1.8" and question.kind == "diagram_analysis"
    original = render_pdf._economic_diagram
    captured = []

    def capture(topic_id, number, visual):
        drawing = original(topic_id, number, visual)
        captured.append(drawing)
        return drawing

    monkeypatch.setattr(render_pdf, "_economic_diagram", capture)
    render_pdf._scheme_question_page(question, segment=2, segment_count=2)
    assert len(captured) == 1
    curves = [item for item in captured[0].contents if isinstance(item, PolyLine)]
    guides = [
        item
        for item in captured[0].contents
        if isinstance(item, Line) and item.strokeDashArray == [3, 3]
    ]
    for guide, cost in zip(guides, (curves[3], curves[2], curves[1]), strict=True):
        _on_curve((guide.x2, guide.y2), curves[0])
        _on_curve((guide.x2, guide.y2), cost)
    assert paper.model_dump(mode="json") == before


@pytest.mark.parametrize(
    ("first", "second", "message"),
    [
        ([0, 0, 1, 1], [0, 1, 1, 2], "no unique intersection"),
        ([0, 0, 1, 1], [2, 0, 2, 1], "outside drawn segments"),
    ],
)
def test_intersection_refuses_non_intersecting_segments(first, second, message):
    with pytest.raises(ValueError, match=message):
        render_pdf._line_intersection(first, second)


@pytest.mark.parametrize(
    ("topic_id", "first_curve"),
    [
        ("4.1.1", [86, 129, 168, 120, 248, 96, 316, 59]),
        ("4.1.7", [78, 28, 358, 133]),
        ("4.1.3", [133, 44, 353, 132]),
        ("4.1.6", [133, 44, 353, 132]),
        ("4.2.2", [133, 44, 353, 132]),
        ("4.2.5", [133, 130, 353, 44]),
    ],
)
def test_other_economic_diagram_kinds_keep_their_curve_operations(
    topic_id, first_curve
):
    contract = deepcopy(PROFILES[topic_id].diagram_contract)
    before = deepcopy(contract)
    drawing = render_pdf._economic_diagram(topic_id, "3", contract)
    curves = [item for item in drawing.contents if isinstance(item, PolyLine)]
    assert curves[0].points == first_curve
    assert not any(
        isinstance(item, Line) and item.strokeDashArray == [3, 3]
        for item in drawing.contents
    )
    assert contract == before


@pytest.mark.parametrize(
    ("paper", "seed"), [("paper_1", 26080102), ("paper_2", 26080103)]
)
def test_index_review_includes_the_printed_case_and_chart(paper, seed):
    from Backend.Core.assessment_prompts import _editorial_review_inputs

    blueprint = generator.build_paper(RULES[paper], SYLLABUS, seed)
    tasks = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})
    calculations = [task for task in tasks if task.question.rule_id == "calculation"]
    assert len(calculations) == 2
    for task in calculations:
        source, _ = _editorial_review_inputs(task, task.question)
        assert source["chart_values"] == task.option.chart_values
        assert source["chart_labels"] == task.option.chart_labels
        assert source["evidence"] == [
            {"id": "Extract A", "text": task.option.stimulus[0]}
        ]
        task.option.chart_values[0] += 1
        with pytest.raises(ValueError, match="differs from the printed index"):
            _editorial_review_inputs(task, task.question)
        task.option.chart_values[0] -= 1
        task.option.stimulus.append(task.option.stimulus[0])
        with pytest.raises(ValueError, match="one printed Extract A"):
            _editorial_review_inputs(task, task.question)


@pytest.mark.parametrize("paper", ["paper_1", "paper_2"])
def test_evaluation_credit_separates_knowledge_application_analysis_and_judgement(
    paper,
):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, 26080103)
    evaluated = set()
    for section in blueprint.sections:
        for option in section.options:
            for question in option.questions:
                if question.marks != 25:
                    continue
                rows = {
                    point.assessment_objective: point.text
                    for point in question.structured_mark_scheme
                    if point.marks
                }
                analysis, counterargument, judgement = PROFILES[
                    question.topic_id
                ].evaluation_points
                assert rows["AO1"].startswith("Demonstrate accurate knowledge")
                assert rows["AO2"].startswith("Apply ")
                assert rows["AO3"] == analysis
                assert counterargument in rows["AO4"] and judgement in rows["AO4"]
                evaluated.add(
                    "extracts" if "from the extracts" in rows["AO2"] else "example"
                )
    assert evaluated == {"extracts", "example"}


@pytest.mark.parametrize("paper", ["paper_1", "paper_2", "paper_3"])
def test_analysis_credit_requires_application_and_preserves_both_causal_steps(paper):
    blueprint = generator.build_paper(RULES[paper], SYLLABUS, 26080104)
    checked = set()
    for section in blueprint.sections:
        for option in section.options:
            for question in option.questions:
                rows = {
                    point.assessment_objective: point.text
                    for point in question.structured_mark_scheme
                    if point.marks
                }
                if question.marks == 15:
                    checked.add(15)
                    knowledge, mechanism, result = PROFILES[
                        question.topic_id
                    ].analysis_points
                    assert rows["AO1"] == knowledge
                    assert (
                        "source insert" if paper == "paper_3" else "example"
                    ) in rows["AO2"]
                    assert mechanism in rows["AO3"] and result in rows["AO3"]
                if question.command_word == "Recommend":
                    checked.add(25)
                    assert "extracts" in rows["AO2"]
                    assert PROFILES[question.topic_id].recommendation in rows["AO4"]
    assert checked == ({15, 25} if paper == "paper_3" else {15})


def test_living_standards_example_compares_one_economy_over_time():
    blueprint = generator.build_paper(RULES["paper_2"], SYLLABUS, 26080103)
    task = _tasks(blueprint, {topic.id: topic for topic in SYLLABUS.topics})[8]
    assert "over time" in task.question.prompt
    assert any(
        point.assessment_objective == "AO2" and "over a decade" in point.text
        for point in task.question.structured_mark_scheme
    )


def test_standalone_explanation_keeps_examples_optional_and_excludes_judgement():
    from Backend.Core.assessment_prompts import generation_prompt

    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, 26080102)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    for task in tasks[-2:]:
        question = task.question
        prompt = generation_prompt(
            [task], subject="Economics", seed=paper.seed, attempt=1, previous_failure=""
        )
        solver = build_solver_prompt(question.model_dump(mode="json"), [], [])
        explain = question.marks == 15
        assert ("standalone 15-mark explanation" in prompt) == explain
        assert (
            "Do not assume the command requires an evaluative judgement" in solver
        ) == explain


def test_redistribution_explanation_credits_a_chain_without_requiring_a_diagram():
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, 26080102)
    question = next(
        task.question
        for task in _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
        if task.question.number == "11"
    )
    from Backend.Core.subjects.economics_contracts import aqa_economics_theory_steps

    assert question.prompt.startswith("Explain how income inequality")
    steps = aqa_economics_theory_steps(question.prompt)
    assert steps and any("cash transfers" in step for step in steps)
    assert "progressive taxation" in question.prompt and "benefits" in question.prompt
    assert "AO4" not in question.assessment_objectives
    credit = " ".join(point.text for point in question.structured_mark_scheme)
    assert "higher income share for poorer households" in credit
    assert "may illustrate the change but is optional" in credit


def test_data_response_does_not_reveal_diagram_outcomes_or_credit():
    paper = generator.build_paper(RULES["paper_2"], SYLLABUS, 26080103)
    first, second = paper.sections[0].options
    assert "higher interest rates affect" in first.questions[1].prompt
    case = second.questions[1]
    assert case.number == "6"
    assert "affects real output and cyclical unemployment" in case.prompt
    assert (
        "affects real output and cyclical unemployment"
        in case.authoring_context["required_prompt_terms"]
    )
    printed = " ".join([case.prompt, *second.stimulus])
    for conclusion in (
        "reduces real output",
        "raises cyclical unemployment",
        "rising cyclical unemployment",
        "unpaid work",
    ):
        assert conclusion not in printed
    assert "raising demand-deficient unemployment" in " ".join(case.mark_scheme)
    assert "reducing real output" in " ".join(second.questions[2].mark_scheme)
    for option in (first, second):
        public = option.questions[1].model_dump(
            include={"number", "prompt", "kind", "marks"}
        )
        public["subject"] = "economics_aqa"
        evidence = EvidenceRecord(id="Extract A", text=option.stimulus[0])
        solution = IndependentSolver().solve_if_deterministic(public, [evidence])
        assert solution is not None and solution.evidence_ids == ["Extract A"]
        assert len(solution.steps) == 3
    assert "raise cyclical unemployment" in solution.steps[-1]


def test_authored_demand_explanation_leaves_both_outcomes_to_the_candidate():
    from Backend.Core.ai_assessment import GenerationPolicy, _candidate_question

    paper = generator.build_paper(RULES["paper_2"], SYLLABUS, 26080103)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(t for t in tasks if t.question.number == "6")

    def candidate(phrase):
        return _candidate_question(
            task,
            {
                "prompt": f"Explain how weaker aggregate demand {phrase} in Freymark, using evidence from Extract A.",
                "mark_scheme": [],
            },
            client=OfflineClient(),
            policy=GenerationPolicy(),
        )

    with pytest.raises(ValueError, match="required"):
        candidate("reduces real output and raises cyclical unemployment")
    accepted = candidate("affects real output and cyclical unemployment")
    assert accepted.structured_mark_scheme == task.question.structured_mark_scheme


def test_inflation_policy_comparison_is_supported_by_the_printed_case():
    paper = generator.build_paper(RULES["paper_2"], SYLLABUS, 26080103)
    task = next(
        t
        for t in _tasks(paper, {t.id: t for t in SYLLABUS.topics})
        if t.question.number == "4"
    )
    activity, prices, policy, borrowers = task.option.stimulus
    assert "December 2028" in activity and "productive capacity" in activity
    assert "4%" in prices and "2% target for nine months" in prices
    assert "full order books" in prices and "freight charges" in prices
    assert "in addition to the December rise" in policy
    assert "within two years" in policy and "public purchases" in policy
    assert "freight terminal" in policy and "variable-rate loans" in borrowers
    assert "preceded the December decision" in borrowers
    rows = {
        p.assessment_objective: p.text
        for p in task.question.structured_mark_scheme
        if p.marks
    }
    assert "demand and cost pressures" in rows["AO2"]
    assert "two-year inflation objective" in rows["AO4"]
