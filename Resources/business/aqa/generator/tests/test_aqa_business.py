from __future__ import annotations

import random
import re
from copy import deepcopy
from dataclasses import replace
from itertools import pairwise, permutations, product
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from aqabizgen.cli import _select_sales_period, generate_package
from aqabizgen.configs import RULES, load_rule
from aqabizgen.financials import (
    FinancialPosition,
    format_number,
    restructuring_printed_rows,
)
from aqabizgen.generator import (
    MARKETS,
    _written_question,
    build_paper,
    sales_periods,
    validate_paper,
)
from aqabizgen.render_pdf import (
    _chart,
    _cover_profile,
    _paper_two_grouped_bar_chart,
    render_mark_scheme,
)
from aqabizgen.source_figures import market_chart_values
from aqabizgen.syllabus import load_syllabus
from pypdf import PdfReader

from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _candidate_question,
    _checkpointed_review,
    _demand_item,
    _difficulty_candidate,
    _independently_validate_candidate,
    _Task,
    _tasks,
)
from Backend.Core.assessment_package import _extract_items
from Backend.Core.assessment_prompts import business_financial_source, task_source
from Backend.Core.candidate_identity import candidate_review_content
from Backend.Core.exam_blueprints import (
    resolve_question_rules,
    validate_generated_paper,
    validate_rule,
)
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.model_review import (
    _public_task_operation_evidence,
    require_difficulty_review,
    validate_saved_difficulty_evidence,
)
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.subjects.business_analysis import (
    AQA_BUSINESS_CUSTOMER_RETENTION_SCOPE,
    AQA_BUSINESS_FISCAL_SCOPE,
    AQA_BUSINESS_INNOVATION_HR_SCOPE,
    AQA_BUSINESS_MARKET_SHARE_SCOPE,
    business_evaluation_work,
)
from Backend.Core.subjects.selected_response import solve_selected_response
from tests.generator_fixtures import OfflineClient

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(ROOT / "data" / "syllabus.json")


def test_fiscal_policy_uses_blind_conditional_analysis_and_checks_credit():
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26091805)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == "19")
    assert task.question.topic_id == "business-7"

    class Editor(OfflineClient):
        compact_local_ollama = True

        def __init__(self):
            self.prompts = []

        def generate_request(self, request):
            assert request.operation == "review"
            self.prompts.append(request.prompt)
            if "profit margins rise or fall" in request.prompt:
                direction = "rise" if "raising margins" in request.prompt else "fall"
            else:
                direction = "rise"
            return {"direction": direction}

    editor = Editor()
    solution = _independently_validate_candidate(task, task.question, client=editor)
    assert not editor.prompts
    assert solution.verified_scope == AQA_BUSINESS_FISCAL_SCOPE
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert len(solution.steps) == 4
    assert "fulfils the additional orders" in solution.answer
    assert "taxable wage bill stays the same" in solution.answer
    assert not solution.mark_points_exhaustive
    result = _checkpointed_review(
        task, task.question, editor, "AQA A-level Business", solution, None
    )
    assert result.approved
    assert len(editor.prompts) == 4

    rows = [
        row.model_copy(
            update={"text": row.text.replace("reducing margins", "raising margins")}
        )
        for row in task.question.structured_mark_scheme
    ]
    changed = task.question.model_copy(update={"structured_mark_scheme": rows})
    result = _checkpointed_review(
        task, changed, editor, "AQA A-level Business", solution, None
    )
    assert not result.approved
    assert "raising margins" in result.marking_issues[0]

    class DemandReviewer(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert request.operation == "difficulty"
            assert all(step in request.prompt for step in solution.steps)
            return {"verdict": "pass", "failed_checks": []}

    target = build_item_demand_target(
        _demand_item(task), profile_for("aqa/business", "1")
    )
    projection = _difficulty_candidate(task, task.question)
    demand = require_difficulty_review(
        DemandReviewer(),
        item_id=task.id,
        subject="AQA A-level Business",
        target=target,
        candidate=projection,
        specification={},
        canonical_solution=solution,
    )
    assert demand.approved and demand.reasoning_steps == 4
    validate_saved_difficulty_evidence(
        demand.model_dump(mode="json"), target, item_id=task.id, candidate=projection
    )


def test_customer_retention_evaluation_keeps_the_printed_outcome_and_evidence():
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26094605)
    task = next(
        candidate
        for candidate in _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
        if candidate.question.number == "21"
    )
    question = task.question
    public = question.model_dump(
        include={"prompt", "marks", "kind", "command_word", "assessment_objectives"}
    )
    public["subject"] = "business_aqa"
    solver = IndependentSolver()
    solution = solver.solve_if_deterministic(public, [])
    assert solution is not None
    assert len(solution.steps) == 6
    assert "repeat orders" in solution.answer
    assert "£14m" in solution.answer
    assert "6.9%" in solution.answer
    assert "5 years" in solution.answer
    assert "workforce planning" in solution.answer.casefold()
    assert "employee turnover" not in solution.answer.casefold()
    assert question.authoring_context["preserve_prompt"] is True
    assert reconcile_solution(solution, question).passed

    class NoModel(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            pytest.fail("The live solver must derive this printed case without a model")

    production_solution = _independently_validate_candidate(
        task, question, client=NoModel()
    )
    assert production_solution.answer == solution.answer
    assert production_solution.solution_source == "deterministic-candidate-inputs"

    class Editor(OfflineClient):
        compact_local_ollama = True
        outcome = "customer_retention"

        def generate_request(self, request):
            assert request.operation == "review"
            if request.prompt.startswith("Which outcome"):
                assert "motivation and engagement" in request.prompt
                assert "workforce planning and objectives" in request.prompt
                return {"outcome": self.outcome}
            assert "Comparative judgement:" in request.prompt
            return {"judging": "open"}

    editor = Editor()
    arguments = (
        task,
        question,
        editor,
        "AQA A-level Business",
        production_solution,
        None,
    )
    assert _checkpointed_review(*arguments).approved
    editor.outcome = "staff_retention"
    assert not _checkpointed_review(*arguments).approved

    class DemandReviewer(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert request.operation == "difficulty"
            assert "compare both printed strategies" in request.prompt
            assert question.prompt in request.prompt
            return {"verdict": "pass", "failed_checks": []}

    target = build_item_demand_target(
        _demand_item(task), profile_for("aqa/business", "1")
    )
    projection = _difficulty_candidate(task, question)
    demand = require_difficulty_review(
        DemandReviewer(),
        item_id=task.id,
        subject="AQA A-level Business",
        target=target,
        candidate=projection,
        specification={},
        canonical_solution=solution,
    )
    assert demand.approved and demand.reasoning_steps == 6
    validate_saved_difficulty_evidence(
        demand.model_dump(mode="json"), target, item_id=task.id, candidate=projection
    )

    changed = public | {
        "prompt": public["prompt"].replace("customer retention", "staff retention")
    }
    assert solver.solve_if_deterministic(changed, []) is None


@pytest.mark.parametrize(
    ("number", "scope", "budget", "measure"),
    [
        ("22", AQA_BUSINESS_CUSTOMER_RETENTION_SCOPE, "£5m", "repeat purchases"),
        ("23", AQA_BUSINESS_MARKET_SHARE_SCOPE, "£2m", "relative to the market"),
        ("24", AQA_BUSINESS_CUSTOMER_RETENTION_SCOPE, "£10m", "repeat purchases"),
    ],
)
def test_business_essay_routes_follow_each_printed_objective(
    number, scope, budget, measure
):
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26094605)
    task = next(
        candidate
        for candidate in _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
        if candidate.question.number == number
    )
    question = task.question

    class NoModel(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            pytest.fail("Derive the essay routes using the printed question only")

    solution = _independently_validate_candidate(task, question, client=NoModel())
    assert solution.verified_scope == scope
    assert budget in solution.answer
    assert measure in solution.answer
    assert question.authoring_context["preserve_prompt"] is True
    assert reconcile_solution(solution, question).passed


def test_business_essay_routes_cover_the_generated_case_space():
    outcomes = (
        "operating profit",
        "market share",
        "long-term cash flow",
        "customer retention",
    )
    for topic in SYLLABUS.topics:
        for (driver, comparator), market, outcome in product(
            permutations(topic.points, 2), MARKETS, outcomes
        ):
            prompt = (
                f"A business operating in {market} recorded revenue growth of −2.0% last year "
                f"and has an investment budget of £12m. Evaluate whether prioritising {driver} "
                f"rather than {comparator} is likely to be the better way to improve {outcome} "
                "over the next 6 years."
            )
            work = business_evaluation_work(prompt)
            assert work is not None, (driver, comparator, market, outcome)
            _, steps = work
            assert len(steps) == len(set(steps)) == 6
            assert all(
                value in " ".join(steps) for value in ("−2.0%", "£12m", "6 years")
            )


def test_accessible_tourism_essay_keeps_the_unnamed_case_and_profit_objective():
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26094705)
    task = next(
        task
        for task in _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
        if task.question.number == "21"
    )
    question = task.question
    solution = _independently_validate_candidate(task, question, client=OfflineClient())
    assert question.authoring_context["preserve_prompt"] is True
    assert "accessible transport" in solution.answer
    assert "opportunity cost" in solution.answer
    assert "operating profit" in solution.answer
    assert "36.8%" in solution.answer and "£9m" in solution.answer

    class Editor(OfflineClient):
        compact_local_ollama = True
        outcome = "operating_profit"
        judging = "open"

        def generate_request(self, request):
            if request.prompt.startswith("Which outcome"):
                assert "improve operating profit" not in request.prompt
                assert "link it to operating profit" in request.prompt
                return {"outcome": self.outcome}
            return {"judging": self.judging}

    editor = Editor()
    arguments = (task, question, editor, "AQA A-level Business", solution, None)
    assert _checkpointed_review(*arguments).approved
    editor.judging = "fixed"
    assert not _checkpointed_review(*arguments).approved
    editor.outcome = "market_share"
    editor.judging = "open"
    assert not _checkpointed_review(*arguments).approved


def test_innovation_analysis_distinguishes_hiring_and_training_credit():
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26091805)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == "20")

    class Editor(OfflineClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert request.operation == "review"
            if (
                "training" in request.prompt.casefold()
                or "retraining" in request.prompt.casefold()
            ):
                return {"action": "train"}
            return {"action": "hire"}

    editor = Editor()
    solution = _independently_validate_candidate(task, task.question, client=editor)
    assert task.question.topic_id == "business-6"
    assert "manual assembly with robots" in task.question.prompt
    assert "robot programmers" in solution.answer
    assert any("program and test" in line for line in task.question.mark_scheme)
    assert any(
        "operate the robots safely" in line for line in task.question.mark_scheme
    )
    assert solution.verified_scope == AQA_BUSINESS_INNOVATION_HR_SCOPE
    assert len(solution.steps) == 4
    assert not solution.mark_points_exhaustive
    assert _checkpointed_review(
        task, task.question, editor, "AQA A-level Business", solution, None
    ).approved
    mutated = [
        row.model_copy(
            update={"text": row.text.replace("recruit staff", "provide training")}
        )
        for row in task.question.structured_mark_scheme
    ]
    changed = task.question.model_copy(update={"structured_mark_scheme": mutated})
    assert not _checkpointed_review(
        task, changed, editor, "AQA A-level Business", solution, None
    ).approved


def test_sales_period_uses_printed_years_and_replays(tmp_path, monkeypatch):
    class Designer(OfflineClient):
        compact_local_ollama = True
        requests = 0

        def generate_request(self, request):
            assert request.operation == "authoring_component"
            assert "2022 = 91.8" in request.prompt and "2024 = 106.7" in request.prompt
            assert "Answer:" not in request.prompt
            options = request.schema["properties"]["period"]["enum"]
            assert "2021 to 2025" not in options
            assert "2022 to 2024" in options
            self.requests += 1
            return {"period": "2022 to 2024"}

    class BeforeReview(Exception):
        pass

    selected = []

    def capture(paper, **kwargs):
        selected.append(paper)
        raise BeforeReview

    monkeypatch.setattr("Backend.Core.family_adapter.generate_unique_paper", capture)
    client = Designer()
    for _ in range(2):
        with pytest.raises(BeforeReview):
            generate_package(
                paper="2",
                seed=26080106,
                output_dir=tmp_path,
                client=client,
                dry_run=False,
                syllabus_path=ROOT / "data" / "syllabus.json",
                checkpoint_path=tmp_path / "resume.json",
            )
    assert client.requests == 1
    assert selected[0] == selected[1]
    original = build_paper(RULES["paper_2"], SYLLABUS, 26080106)
    question = selected[0].sections[1].options[0].questions[0]
    assert "from 2022 to 2024" in question.prompt
    assert question.authoring_context["calculation_variables"] == {
        "start": 91.8,
        "end": 106.7,
    }
    assert question.mark_scheme[1:3] == [
        "Substitution: (106.7 − 91.8) ÷ 91.8 × 100.",
        "Answer: 16.2%.",
    ]
    assert question.assessment_objectives == {"AO1": 3}
    assert reconcile_solution(IndependentSolver().solve(question, []), question).passed
    original.sections[1].options[0].questions[0] = question
    assert selected[0] == original


def test_sales_periods_skip_uninformative_comparisons_and_other_papers():
    assert sales_periods([92, 92, 100, 92, 104]) == {"2022 to 2023": (92, 100)}
    client = OfflineClient()
    for name in ("paper_1", "paper_2", "paper_3"):
        rule = RULES[name]
        paper = build_paper(rule, SYLLABUS, 26080106)
        if name == "paper_2":
            paper.sections[1].options[0].chart_values = [87.0] * 5
        assert _select_sales_period(paper, rule, SYLLABUS, client) is paper
    with pytest.raises(ValueError, match="requires the current"):
        build_paper(RULES["paper_1"], SYLLABUS, 20, sales_period="2022 to 2023")


@pytest.mark.parametrize(
    "value", [None, [], "2025 to 2022", "2020 to 2022", "2021 to 2025"]
)
def test_sales_period_rejects_unknown_or_reversed_years(value):
    class Designer(OfflineClient):
        def generate_request(self, request):
            return {"period": value}

    rule = RULES["paper_2"]
    paper = build_paper(rule, SYLLABUS, 26080106)
    with pytest.raises(ValueError, match="listed sales period"):
        _select_sales_period(paper, rule, SYLLABUS, Designer())
    if value is not None:
        with pytest.raises(ValueError, match="Invalid comparison period"):
            build_paper(rule, SYLLABUS, paper.seed, sales_period=value)


def test_fixed_business_calculation_reviewer_receives_its_printed_chart():
    paper = build_paper(RULES["paper_2"], SYLLABUS, 270134)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    assert task.question.number == "01.1"
    assert task.question.source_dependency == "figure"
    review_content = candidate_review_content(
        _difficulty_candidate(task, task.question)
    )
    source = review_content["parent_source"]
    assert source["chart_title"] == task.option.chart_title
    assert source["chart_labels"] == task.option.chart_labels
    assert source["chart_values"] == task.option.chart_values
    assert f"{task.option.id}:chart" in {row["id"] for row in source["evidence"]}


@pytest.mark.parametrize("seed", [20, 270134, 26080106, 101, 87, 204])
def test_market_growth_cannot_earn_business_sales_credit(seed: int) -> None:
    option = build_paper(RULES["paper_2"], SYLLABUS, seed).sections[0].options[0]
    market = market_chart_values(option)
    sales = option.chart_values
    market_growth = 100 * (market[-1] - market[0]) / market[0]
    sales_growth = 100 * (sales[-1] - sales[0]) / sales[0]
    assert len(market) == len(sales) == len(option.chart_labels)
    assert abs(market_growth - sales_growth) >= 5
    assert all(value > 0 for value in market)


@pytest.mark.parametrize("values", [[], [0.0] * 5, [float("nan")] * 5, [100.0] * 6])
def test_market_comparison_rejects_invalid_indices(values: list[float]) -> None:
    option = build_paper(RULES["paper_2"], SYLLABUS, 20).sections[0].options[0]
    option.chart_values = values
    with pytest.raises(ValueError, match="five positive"):
        market_chart_values(option)


def test_market_comparison_requires_a_question() -> None:
    option = build_paper(RULES["paper_2"], SYLLABUS, 20).sections[0].options[0]
    option.questions.clear()
    with pytest.raises(ValueError, match="case question"):
        market_chart_values(option)


def test_saved_business_chart_retains_its_original_market_series() -> None:
    paper = build_paper(
        RULES["paper_2"],
        SYLLABUS,
        26080106,
        case_revision="business-paper2-case-marking-v8",
    )
    option = paper.sections[0].options[0]
    assert market_chart_values(option) == [
        round(value * 5.4, 1) for value in option.chart_values
    ]


def test_opening_business_review_source_identifies_both_rendered_series():
    paper = build_paper(RULES["paper_2"], SYLLABUS, 270134)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    source = candidate_review_content(_difficulty_candidate(task, task.question))[
        "parent_source"
    ]
    texts = {
        shape.text
        for shape in _paper_two_grouped_bar_chart(task.option).contents
        if hasattr(shape, "text")
    }
    chart = source.get("printed_index_chart")
    assert chart is not None
    assert (
        chart["title"] == f"Market value and {task.option.title} sales (index values)"
    )
    assert chart["title"] in texts
    assert chart["years"] == task.option.chart_labels
    market, sales = chart["series"]
    assert market["label"] == "Market value index" and market["label"] in texts
    assert market["values_are_labels"] is False
    assert market["values"] == market_chart_values(task.option)
    assert sales["label"] == "Business sales index" and sales["label"] in texts
    assert sales["values_are_labels"] is True
    assert sales["values"] == task.option.chart_values
    assert all(f"{value:.1f}" in texts for value in sales["values"])


def test_fixed_chart_credit_is_not_issued_for_replaced_mark_guidance():
    paper = build_paper(RULES["paper_2"], SYLLABUS, 270134)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    changed = task.question.model_copy(
        update={"mark_scheme": ["Do not consult the chart."]}
    )
    candidate = _difficulty_candidate(task, changed)
    assert _public_task_operation_evidence(candidate).verified_operations == []


@pytest.mark.parametrize(
    "change",
    ["none", "years", "source", "market", "marking", "standalone", "unlocked"],
)
def test_bound_index_calculation_proves_contextualisation(change):
    paper = build_paper(RULES["paper_2"], SYLLABUS, 270134)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    content = candidate_review_content(_difficulty_candidate(task, task.question))
    if change == "years":
        content["part"]["prompt"] = content["part"]["prompt"].replace("2021", "2022")
    elif change == "source":
        content["parent_source"]["chart_values"][0] = 100
    elif change == "market":
        content["parent_source"]["printed_index_chart"]["series"][0]["values"][0] += 1
    elif change == "marking":
        content["part"]["structured_mark_scheme"] = []
    elif change == "standalone":
        content["part"]["source_dependency"] = "none"
    elif change == "unlocked":
        content["part"]["authoring_context"]["preserve_prompt"] = False

    result = _public_task_operation_evidence(content)
    assert result.verified_operations == (["contextualise"] if change == "none" else [])
    assert result.schema_version == (2 if change == "none" else 1)


def test_chart_evidence_preserves_reviewer_decision_and_rechecks_the_source():
    paper = build_paper(RULES["paper_2"], SYLLABUS, 270134)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    candidate = _difficulty_candidate(task, task.question)
    target = build_item_demand_target(
        _demand_item(task), profile_for("aqa/business", "2")
    )
    assert set(target.required_cognitive_operations) == {"transform", "contextualise"}
    response = {
        "approved": True,
        "estimated_demand": target.demand_band,
        "reasoning_steps": target.minimum_reasoning_steps,
        "tariff_fit": True,
        "command_word_fit": True,
        "context_fit": True,
        "profile_fit": True,
        "observed_cognitive_operations": ["transform"],
        "cognitive_operations_fit": True,
        "reasoning_range_fit": True,
        "shortcut_resistant": True,
        "timing_fit": True,
        "scaffolding_fit": True,
        "estimated_minutes": target.expected_minutes_min,
        "issues": [],
    }

    def check(review_candidate=candidate):
        return require_difficulty_review(
            SimpleNamespace(generate_json=lambda _prompt: response.copy()),
            item_id=task.id,
            subject="AQA A-level Business",
            target=target,
            candidate=review_candidate,
            specification={},
        )

    result = check()
    assert result.observed_cognitive_operations == ["transform"]
    receipt = result.model_dump(mode="json")
    validate_saved_difficulty_evidence(
        receipt, target, item_id=task.id, candidate=candidate
    )
    blueprint = paper.model_dump(mode="json")
    raw = blueprint["sections"][0]["options"][0]["questions"][0]
    raw["authoring_context"]["difficulty_evidence"] = receipt
    exported = _extract_items(blueprint, subject="business_aqa", paper_number="2")[0]
    validate_saved_difficulty_evidence(
        exported["difficulty_evidence"],
        target,
        item_id=task.id,
        candidate=exported["difficulty_candidate_projection"],
    )
    changed = candidate.model_copy(deep=True)
    changed.review_content["parent_source"]["chart_values"][0] = 100
    with pytest.raises(ValueError, match="does not match the current candidate"):
        validate_saved_difficulty_evidence(
            receipt, target, item_id=task.id, candidate=changed
        )
    legacy = candidate.model_copy(deep=True)
    legacy.review_content["parent_source"].pop("printed_index_chart")
    response["observed_cognitive_operations"] = ["transform", "contextualise"]
    historical = check(legacy).model_dump(mode="json")
    assert historical["public_task_operation_evidence"]["schema_version"] == 1
    validate_saved_difficulty_evidence(
        historical, target, item_id=task.id, candidate=candidate
    )
    historical["observed_cognitive_operations"] = ["transform"]
    with pytest.raises(ValueError, match="contextualise"):
        validate_saved_difficulty_evidence(
            historical, target, item_id=task.id, candidate=candidate
        )
    response["context_fit"] = False
    with pytest.raises(ValueError, match="context check failed"):
        check()


def _marks(paper_id: str) -> list[int]:
    return [
        question.marks
        for section in RULES[paper_id].sections
        for _ in range(section.option_count)
        for question in section.questions
    ]


def test_gross_profit_authoring_cannot_swap_cost_and_revenue() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26080105)
    (option, question) = next(
        (option, question)
        for option in paper.sections[0].options
        for question in option.questions
        if question.number == "05"
    )
    result = _candidate_question(
        _Task(key=(0, 0, 0), question=question, option=option, topic=object()),
        {
            "prompt": "A firm spends £23m on the goods it sells and earns £14m in revenue. Work out the gross profit."
        },
        client=SimpleNamespace(provider="test", model="synthetic"),
        policy=GenerationPolicy(),
    )
    assert result.prompt == question.prompt
    assert result.choices == question.choices
    assert result.correct_choice == question.correct_choice


def test_current_rules_and_printed_mark_sequences() -> None:
    for rule in RULES.values():
        validate_rule(rule, SYLLABUS.topic_ids)
    assert _marks("paper_1") == [1] * 15 + [4, 4, 9, 9, 9] + [25] * 4
    assert _marks("paper_2") == [3, 4, 9, 16, 3, 6, 9, 16, 9, 9, 16]
    assert _marks("paper_3") == [12, 12, 16, 16, 20, 24]


@pytest.mark.parametrize("seed", [270130, 7, 12, 25])
def test_paper_two_has_three_distinct_compulsory_businesses(seed) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed=seed)
    cases = [option for section in paper.sections for option in section.options]
    assert len(cases) == len({case.title for case in cases}) == 3
    assert all(
        case.chart_title == f"Business sales index for {case.title}" for case in cases
    )


def test_rules_use_official_assessment_objective_allocations() -> None:
    paper_1 = RULES["paper_1"]
    section_b = paper_1.sections[1].questions
    assert [question.assessment_objectives for question in section_b] == [
        {"AO1": 1, "AO2": 3},
        {"AO1": 1, "AO2": 3},
        {"AO1": 2, "AO2": 3, "AO3": 4},
        {"AO1": 2, "AO2": 3, "AO3": 4},
        {"AO1": 2, "AO2": 3, "AO3": 4},
    ]
    assert paper_1.sections[2].questions[0].assessment_objectives == {
        "AO1": 5,
        "AO2": 4,
        "AO3": 6,
        "AO4": 10,
    }
    assert RULES["paper_3"].sections[0].questions[-1].assessment_objectives == {
        "AO1": 5,
        "AO2": 4,
        "AO3": 6,
        "AO4": 9,
    }


def test_paper_one_calculations_share_source_data_with_mark_scheme() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    current_ratio, roce = option.questions[:2]
    financials = FinancialPosition.from_chart_values(option.chart_values)

    assert current_ratio.rule_id == "current_ratio"
    assert roce.rule_id == "roce_calculation"
    assert current_ratio.command_word == roce.command_word == "Calculate"
    assert current_ratio.kind == roce.kind == "calculation"
    assert f"{format_number(financials.current_ratio)}:1" in " ".join(
        current_ratio.mark_scheme
    )
    assert (
        f"£{format_number(financials.operating_profit_at_twelve_percent)}m"
        in " ".join(roce.mark_scheme)
    )
    assert [
        point.assessment_objective for point in current_ratio.structured_mark_scheme
    ] == [
        "AO1",
        "AO2",
        "AO2",
        "AO2",
    ]
    assert current_ratio.authoring_context["preserve_prompt"] is True
    assert roce.authoring_context["source_data"]["capital_employed"] == (
        financials.capital_employed
    )
    assert roce.authoring_context["verified_answers"]["operating_profit"] == (
        financials.operating_profit_at_twelve_percent
    )


@pytest.mark.parametrize("number", ["16", "17"])
def test_paper_one_review_uses_the_printed_financial_statement(number):
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26080105)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(item for item in tasks if item.question.number == number)
    option = task.option
    expected = FinancialPosition.from_chart_values(option.chart_values).printed_rows(
        option.title
    )
    assert business_financial_source(task) == tuple(
        " | ".join(cell for cell in row if cell) for row in expected if any(row)
    )
    changed = option.model_copy(
        update={"chart_values": [value + 10 for value in option.chart_values]}
    )
    with pytest.raises(ValueError, match="printed financial statement"):
        business_financial_source(replace(task, option=changed))

    target = build_item_demand_target(
        _demand_item(task), profile_for("aqa/business", "1")
    )
    evidence = require_difficulty_review(
        SimpleNamespace(
            compact_local_ollama=True,
            generate_json=lambda _prompt: {"verdict": "pass", "failed_checks": []},
        ),
        item_id=task.id,
        subject="AQA A-level Business",
        target=target,
        candidate=_difficulty_candidate(task, task.question),
        specification={},
        canonical_solution=IndependentSolver().solve(task.question, []),
    )
    extracted = _extract_items(
        paper.model_dump(mode="json"), subject="business_aqa", paper_number="1"
    )
    item = next(item for item in extracted if item["prompt"] == task.question.prompt)
    validate_saved_difficulty_evidence(
        evidence.model_dump(),
        target,
        item_id=task.id,
        candidate=item["difficulty_candidate_projection"],
    )
    assert evidence.reasoning_steps == 4
    assert evidence.independent_solution_steps == 2


def test_paper_one_analysis_uses_only_the_printed_source_for_each_question():
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26080105)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    sources = {
        task.question.number: task_source(task)
        for task in tasks
        if task.question.number in {"18", "19", "20"}
    }
    assert sources["18"]["evidence"] == [
        {
            "id": "Restructuring table",
            "text": "\n".join(
                " | ".join(row)
                for row in restructuring_printed_rows(
                    paper.sections[1].options[0].chart_values
                )
            ),
        }
    ]
    assert all("stimulus" not in source for source in sources.values())
    assert all("evidence" not in sources[number] for number in ("19", "20"))
    assert all("title" not in sources[number] for number in ("19", "20"))


def test_capacity_decision_rewards_either_conclusion_with_scenario_evidence():
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080107)
    question = paper.sections[0].options[0].questions[-1]
    assert question.number == "06"
    judgement = next(
        row for row in question.mark_scheme if row.startswith("AO4, judgement:")
    )
    assert "either conclusion supported by a comparison of the scenarios" in judgement
    assert "investing now" in judgement and "staging investment" in judgement


def test_financial_position_is_balanced_from_displayed_source_values() -> None:
    financials = FinancialPosition.from_chart_values([100, 100, 100, 100, 100])

    assert financials.current_assets == 177
    assert financials.non_current_assets == 335
    assert financials.payables == 66
    assert financials.non_current_liabilities == 229
    assert financials.total_equity == 217
    assert financials.current_assets + financials.non_current_assets == 512
    assert (
        financials.payables
        + financials.non_current_liabilities
        + financials.total_equity
        == 512
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1.125, "1.13"), (-1.125, "-1.13"), (2.675, "2.68"), (2.0, "2"), (-0.004, "0")],
)
def test_financial_answer_format_matches_half_up_contract(value, expected):
    assert format_number(value) == expected


def test_paper_one_enriches_from_validated_timing_without_mutating_the_rule():
    rule = load_rule("1")
    for section in rule.sections:
        for question in section.questions:
            question.expected_minutes = None
            question.intended_demand = None
    original = rule.model_copy(deep=True)
    first = build_paper(rule, SYLLABUS, 26094607)
    assert rule == original
    assert first == build_paper(rule, SYLLABUS, 26094607)
    validate_rule(original, SYLLABUS.topic_ids)
    assert first == build_paper(original, SYLLABUS, 26094607)
    for section in first.sections:
        for option in section.options:
            for question in option.questions:
                if question.kind != "multiple_choice":
                    assert (
                        question.authoring_context["completion_time_minutes"]
                        == question.expected_minutes
                    )
                    assert question.expected_minutes == round(
                        rule.duration_minutes * question.marks / rule.total_marks, 2
                    )


def test_paper_one_replay_keeps_legacy_authoring_times_unchanged():
    paper = build_paper(load_rule("1"), SYLLABUS, 26094607)
    # The original first build had correct question timings but empty authoring times.
    for section in paper.sections:
        for option in section.options:
            for question in option.questions:
                if question.kind != "multiple_choice":
                    question.authoring_context["completion_time_minutes"] = None
    original = paper.model_dump_json()
    validate_paper(paper, load_rule("1"), SYLLABUS)
    assert paper.model_dump_json() == original


def test_analysis_validates_source_without_building_unrelated_calculations(monkeypatch):
    from aqabizgen import generator

    def unexpected(*args):
        pytest.fail(
            "Unrelated financial calculations should not run for an analysis task"
        )

    monkeypatch.setattr(generator, "percentage_change_context", unexpected)
    monkeypatch.setattr(FinancialPosition, "from_chart_values", unexpected)
    rule = RULES["paper_1"].sections[1].questions[2]

    def generate(values):
        return _written_question(
            rule, "18", SYLLABUS.topics[0], "Audit Cycles", 1, values, random.Random(0)
        )

    assert generate([100, 90, 80, 70, 60]).rule_id == "analysis_1"
    for invalid in (
        [100, 90],
        [100, -1, 80, 70, 60],
        [100, float("nan"), 80, 70, 60],
        [0, 90, 80, 70, 60],
    ):
        with pytest.raises(ValueError):
            generate(invalid)


def test_halfway_current_ratio_agrees_with_its_independent_numeric_contract():
    import random

    from aqabizgen.generator import _written_question

    from Backend.Core.independent_solver import require_solution_matches_scheme

    question = _written_question(
        RULES["paper_1"].sections[1].questions[0],
        "16",
        SYLLABUS.topics[0],
        "Owned Fixture Ltd",
        1,
        [425, 500, 500, 1091, 400],
        random.Random(0),
    )
    raw = question.model_dump(mode="json")
    raw["id"] = "owned-current-ratio"
    solution = IndependentSolver().solve(raw, [])
    assert solution.numeric_results["current_ratio"] == 1.125
    require_solution_matches_scheme(solution, raw)
    assert "Answer: 1.13:1" in "\n".join(question.mark_scheme)


def test_financial_position_rejects_an_unbalanced_direct_value() -> None:
    with pytest.raises(ValueError, match="must balance"):
        FinancialPosition(
            inventories=100,
            receivables=42,
            cash=35,
            payables=66,
            non_current_assets=335,
            non_current_liabilities=229,
            total_equity=1,
        )


@pytest.mark.parametrize(
    "field",
    [
        "inventories",
        "receivables",
        "cash",
        "payables",
        "non_current_assets",
        "non_current_liabilities",
    ],
)
def test_financial_position_rejects_balanced_negative_assets_or_liabilities(
    field: str,
) -> None:
    amounts = dict(
        inventories=100,
        receivables=42,
        cash=35,
        payables=66,
        non_current_assets=335,
        non_current_liabilities=229,
    )
    amounts[field] = -1
    equity = (
        amounts["inventories"]
        + amounts["receivables"]
        + amounts["cash"]
        + amounts["non_current_assets"]
        - amounts["payables"]
        - amounts["non_current_liabilities"]
    )
    with pytest.raises(ValueError, match="non-negative"):
        FinancialPosition(**amounts, total_equity=equity)


def test_financial_position_allows_negative_equity_but_refuses_undefined_ratio() -> (
    None
):
    insolvent = FinancialPosition(
        inventories=10,
        receivables=0,
        cash=0,
        payables=20,
        non_current_assets=0,
        non_current_liabilities=0,
        total_equity=-10,
    )
    assert insolvent.current_ratio == 0.5
    assert insolvent.total_equity == -10
    debt_free = FinancialPosition.from_chart_values([100, 100, 100, 0, 100])
    assert debt_free.payables == 0
    with pytest.raises(
        ValueError, match="current ratio requires positive current liabilities"
    ):
        _ = debt_free.current_ratio


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_financial_position_rejects_non_finite_chart_values(value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        FinancialPosition.from_chart_values([100, 100, value, 100, 100])


def test_financial_position_rejects_infinite_balanced_direct_amounts() -> None:
    with pytest.raises(ValueError, match="finite"):
        FinancialPosition(
            inventories=float("inf"),
            receivables=0,
            cash=0,
            payables=0,
            non_current_assets=0,
            non_current_liabilities=0,
            total_equity=float("inf"),
        )


@pytest.mark.parametrize(
    "values",
    [
        [100, 100, 100, 0, 100],
        [-0.1, 100, 100, 100, 100],
        [100, 100, float("inf"), 100, 100],
        [100, 100, float("nan"), 100, 100],
    ],
)
def test_business_public_validation_refuses_invalid_financial_chart(
    values: list[float],
) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26092845)
    paper.sections[1].options[0].chart_values = values
    from aqabizgen.cli import ADAPTER

    assert ADAPTER.validate is not None
    with pytest.raises(
        ValueError, match=r"positive current liabilities|non-negative|finite"
    ):
        ADAPTER.validate(paper, RULES["paper_1"], SYLLABUS)


def test_business_invalid_financial_data_is_refused_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from aqabizgen import cli

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26092845)
    paper.sections[1].options[0].chart_values = [100, 100, 100, 0, 100]
    monkeypatch.setattr(cli, "build_paper", lambda *_args: paper)
    output = tmp_path / "not-created"
    with pytest.raises(ValueError, match="positive current liabilities"):
        generate_package(
            paper="1",
            syllabus_path=ROOT / "data" / "syllabus.json",
            output_dir=output,
            seed=26092845,
            dry_run=True,
        )
    assert not output.exists()


def test_business_roce_validation_rejects_zero_capital_but_allows_negative_capital() -> (
    None
):
    from aqabizgen.cli import ADAPTER

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26092845)
    option = paper.sections[1].options[0]
    option.chart_values = [66, 0, 0, 100, 0]
    financials = FinancialPosition.from_chart_values(option.chart_values)
    assert financials.current_ratio == 1
    assert financials.capital_employed == 0
    assert ADAPTER.validate is not None
    with pytest.raises(ValueError, match="ROCE requires nonzero capital employed"):
        ADAPTER.validate(paper, RULES["paper_1"], SYLLABUS)

    option.chart_values = [10, 0, 0, 100, 0]
    financials = FinancialPosition.from_chart_values(option.chart_values)
    assert financials.total_equity == financials.capital_employed == -56
    assert financials.operating_profit_at_twelve_percent == pytest.approx(-6.72)
    ADAPTER.validate(paper, RULES["paper_1"], SYLLABUS)


def test_business_financial_domain_preserves_generated_values_and_calculation_routes() -> (
    None
):
    for seed in [26092845, *range(20)]:
        for rule in RULES.values():
            paper = build_paper(rule, SYLLABUS, seed)
            validate_paper(paper, rule, SYLLABUS)
            if rule.id != "paper_1":
                continue
            financials = FinancialPosition.from_chart_values(
                paper.sections[1].options[0].chart_values
            )
            assert (
                financials.capital_employed
                == financials.non_current_assets + financials.net_current_assets
            )
            assert financials.current_ratio > 0
            if seed == 26092845:
                assert financials.capital_employed == 496
                assert financials.operating_profit_at_twelve_percent == pytest.approx(
                    59.52
                )


def test_paper_one_cover_uses_candidate_section_totals() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26092845)

    assert _cover_profile(paper).mark_rows == (
        ("A", 15),
        ("B", 35),
        ("C", 25),
        ("D", 25),
    )


def test_paper_two_calculations_name_the_displayed_sales_series() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 123)
    calculations = [
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.kind == "calculation"
    ]

    assert calculations
    assert all("business sales index" in question.prompt for question in calculations)
    assert all("2021 to 2025" in question.prompt for question in calculations)


def test_paper_two_index_credit_matches_the_chart_and_review_criteria():
    from Backend.Core.assessment_prompts import review_prompt

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080106)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    charts = [task for task in tasks if task.question.rule_id == "calculate"]
    assert [task.question.number for task in charts] == ["01.1", "02.1"]
    for task, series_count, objectives in zip(
        charts, [2, 1], [("AO1", "AO2", "AO1"), ("AO1", "AO1", "AO1")], strict=True
    ):
        question = task.question
        assert question.topic_id == "business-5"
        chart = candidate_review_content(_difficulty_candidate(task, question))[
            "parent_source"
        ]["printed_index_chart"]
        assert len(chart["series"]) == series_count
        assert (
            tuple(
                row.assessment_objective
                for row in question.structured_mark_scheme
                if row.marks
            )
            == objectives
        )
        guidance = " ".join(question.mark_scheme)
        assert ("rather than market values" in guidance) == (series_count == 2)
        assert ("initial value as the denominator" in guidance) == (series_count == 1)
        review = review_prompt([task], [question], subject="AQA A-level Business")
        assert "June 2025 mark scheme" in review and "actual chart" in review
        assert reconcile_solution(
            IndependentSolver().solve(question, []), question
        ).passed
    assert "June 2025 mark scheme" not in review_prompt(
        [tasks[1]], [tasks[1].question], subject="AQA A-level Business"
    )


def test_paper_two_seed_twenty_percentage_change_reconciles() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 20)
    option = paper.sections[0].options[0]
    question = option.questions[0]
    assert option.chart_values == [80.0, 81.6, 87.3, 96.0, 101.8]
    solution = IndependentSolver().solve(question, [])

    assert solution.answer_slots == {"percentage_change": "27.3%"}
    result = reconcile_solution(solution, question)
    assert result.passed, result.issues


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_2", "paper_3"])
def test_method_credit_is_reserved_for_business_calculations(paper_id: str) -> None:
    paper = build_paper(RULES[paper_id], SYLLABUS, 20)
    for section in paper.sections:
        for option in section.options:
            for question in option.questions:
                if question.marks < 4:
                    continue
                calculation = question.kind == "calculation"
                rules = question.authoring_context.get("follow_through_rules")
                assert bool(rules) == calculation, question.number
                printed = " ".join(question.mark_scheme)
                assert ("later method marks" in printed) == calculation
                assert "Do not award the same developed point twice" in printed
                if not calculation:
                    for ao, marks in question.assessment_objectives.items():
                        assert f"{ao} = {marks}" in printed


def test_paper_one_analysis_uses_the_printed_nine_mark_bands() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 20)
    tasks = paper.sections[1].options[0].questions[2:]
    assert [q.number for q in tasks] == ["18", "19", "20"]
    for question in tasks:
        top = next(line for line in question.mark_scheme if line.startswith("Level 3"))
        if question.number == "18":
            assert "case evidence" in top
            assert (
                question.authoring_context["level_policy_id"]
                == "aqa-business-9-mark-analysis"
            )
        else:
            assert "specific business examples" in top
            assert (
                question.authoring_context["level_policy_id"]
                == "aqa-business-9-mark-standalone"
            )
        assert [
            line.split(":", 1)[0]
            for line in question.mark_scheme
            if line.startswith("Level ")
        ] == ["Level 3 (7–9)", "Level 2 (4–6)", "Level 1 (1–3)", "Level 0 (0)"]


@pytest.mark.parametrize(
    ("paper_id", "revision"),
    [
        ("paper_2", "business-paper2-case-marking-v5"),
        ("paper_3", "business-paper3-synoptic-marking-v3"),
    ],
)
def test_saved_business_cases_keep_their_original_credit(
    paper_id: str, revision: str
) -> None:
    paper = build_paper(RULES[paper_id], SYLLABUS, 20, case_revision=revision)
    question = paper.sections[0].options[0].questions[1]
    assert question.kind == "analysis"
    assert "later method marks" in question.mark_scheme[-1]
    assert question.authoring_context["follow_through_rules"]


def test_business_typed_calculations_keep_only_item_specific_numeric_guidance() -> None:
    for paper_id in ("paper_1", "paper_2"):
        paper = build_paper(RULES[paper_id], SYLLABUS, 20)
        for section in paper.sections:
            for option in section.options:
                for question in option.questions:
                    scheme = " ".join(question.mark_scheme)
                    if question.kind != "calculation":
                        if (
                            question.kind != "multiple_choice"
                            and not question.authoring_context.get(
                                "item_specific_mark_scheme"
                            )
                        ):
                            assert "AO1:" in scheme
                        continue
                    assert (
                        question.authoring_context.get("item_specific_mark_scheme")
                        is True
                    )
                    assert "AO1:" not in scheme
                    assert "workforce" not in scheme.casefold()
                    assert "motivation" not in scheme.casefold()
                    assert "Marker check: reward a valid alternative route" in scheme
                    assert reconcile_solution(
                        IndependentSolver().solve(question, []), question
                    ).passed
                    if question.rule_id == "calculate":
                        assert "Method:" in scheme
                        assert "Award method credit" in scheme
                        if question.number == "01.1":
                            assert "Answer: 27.3%." in scheme
                    else:
                        assert "Substitution" in scheme
                        assert "Do not award the same developed point twice" in scheme


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (80, 81, "1.3%"),
        (80, 85.8, "7.3%"),
        (80, 74.2, "−7.3%"),
        (80, 85.7, "7.1%"),
        (80, 85.9, "7.4%"),
        (80, 88, "10.0%"),
        (80, 80, "0.0%"),
        (10000, 9999, "0.0%"),
    ],
)
def test_business_growth_display_uses_the_same_rounding_as_numeric_contract(
    start: float, end: float, expected: str
) -> None:
    values = [start, start, start, start, end]
    calculation = _written_question(
        RULES["paper_2"].sections[0].questions[0],
        "01.1",
        SYLLABUS.topics[0],
        "Audit Cycles",
        1234,
        values,
        random.Random(0),
    )
    essay = _written_question(
        RULES["paper_1"].sections[2].questions[0],
        "21",
        SYLLABUS.topics[0],
        "Audit Cycles",
        1234,
        values,
        random.Random(0),
    )
    solution = IndependentSolver().solve(calculation, [])

    assert solution.answer_slots == {"percentage_change": expected}
    assert reconcile_solution(solution, calculation).passed
    assert essay.authoring_context["task_context"]["revenue_growth"] == expected
    assert expected in essay.prompt
    assert any(expected in point for point in essay.mark_scheme)


def test_paper_two_bar_chart_prints_exact_sales_operands() -> None:
    option = build_paper(RULES["paper_2"], SYLLABUS, 20).sections[0].options[0]
    drawing = _paper_two_grouped_bar_chart(option)
    texts = [shape.text for shape in drawing.contents if hasattr(shape, "text")]

    for value in option.chart_values:
        assert f"{value:.1f}" in texts


def test_paper_two_first_calculation_declares_the_chart_index_units() -> None:
    option = build_paper(RULES["paper_2"], SYLLABUS, 26080106).sections[0].options[0]
    question = next(q for q in option.questions if q.number == "01.1")
    drawing = _paper_two_grouped_bar_chart(option)
    labels = {shape.text for shape in drawing.contents if hasattr(shape, "text")}

    assert question.authoring_context["calculation_input_units"] == {
        "start": "index",
        "end": "index",
    }
    assert "Business sales index" in labels
    assert "sales index" in question.prompt


def test_paper_two_later_chart_names_the_question_sales_series() -> None:
    option = build_paper(RULES["paper_2"], SYLLABUS, 20).sections[1].options[0]
    drawing = _chart(option)
    texts = [shape.text for shape in drawing.contents if hasattr(shape, "text")]

    assert f"Business sales index for {option.title}" in texts


@pytest.mark.parametrize(
    "values",
    [
        [80, 90, 100, 110, 120],
        [120, 110, 100, 90, 80],
        [120, 100, 80, 100, 120],
        [100, 100, 100, 100, 100],
        None,
    ],
    ids=["ascending", "descending", "valley", "flat", "builtin-seed20"],
)
@pytest.mark.parametrize("offset", [0, 6], ids=["plain", "source-booklet"])
def test_business_line_chart_value_labels_clear_curve_axis_and_title(
    values: list[float] | None,
    offset: int,
) -> None:
    from reportlab.graphics.shapes import PolyLine, String
    from reportlab.pdfbase.pdfmetrics import getAscentDescent, stringWidth

    option = build_paper(RULES["paper_2"], SYLLABUS, 20).sections[1].options[0]
    if values is not None:
        option.chart_values = values
    drawing = _chart(option, offset=offset)
    curve = next(shape for shape in drawing.contents if isinstance(shape, PolyLine))
    points = list(zip(curve.points[::2], curve.points[1::2], strict=True))
    title = next(
        shape
        for shape in drawing.contents
        if isinstance(shape, String) and shape.text == option.chart_title
    )
    title_bottom = title.y + getAscentDescent(title.fontName, title.fontSize)[1]
    displayed_values = (
        [round(value * (1 + (offset - 1) * 0.03), 1) for value in option.chart_values]
        if offset
        else option.chart_values
    )
    value_texts = {f"{value:.1f}" for value in displayed_values}
    labels = [
        shape
        for shape in drawing.contents
        if isinstance(shape, String) and shape.text in value_texts
    ]
    assert len(labels) == len(points)
    assert labels == sorted(labels, key=lambda label: (-label.y, label.x))
    for index, label in enumerate(sorted(labels, key=lambda label: label.x)):
        width = stringWidth(label.text, label.fontName, label.fontSize)
        anchor = label.textAnchor
        left = label.x - (
            width if anchor == "end" else width / 2 if anchor == "middle" else 0
        )
        right = left + width
        ascent, descent = getAscentDescent(label.fontName, label.fontSize)
        bottom, top = label.y + descent, label.y + ascent
        assert 0 <= left < right <= drawing.width
        assert top < title_bottom
        if index == 0:
            assert anchor == "start"
            assert left > points[0][0]
        elif index == len(labels) - 1:
            assert anchor == "end"
            assert right < points[-1][0]
        else:
            assert anchor == "middle"
            assert label.x == points[index][0]
        # Check intersections against the actual vector geometry, not a label
        # placement helper: each straight segment reaches its extrema at the
        # clipped horizontal endpoints of the label rectangle.
        for (x1, y1), (x2, y2) in pairwise(points):
            lo, hi = max(left, x1), min(right, x2)
            if lo <= hi:
                curve_heights = [
                    y1 + (x - x1) / (x2 - x1) * (y2 - y1) for x in (lo, hi)
                ]
                assert bottom >= max(curve_heights) + label.fontSize / 2 - 1e-9


def test_multi_seed_validity_and_uniqueness() -> None:
    for rule in RULES.values():
        first = build_paper(rule, SYLLABUS, 123)
        same = build_paper(rule, SYLLABUS, 123)
        different = build_paper(rule, SYLLABUS, 456)
        validate_generated_paper(first, rule, SYLLABUS.topic_ids)
        assert first.model_dump() == same.model_dump()
        assert first.model_dump() != different.model_dump()


def test_paper_one_essays_bind_a_comparative_decision_to_visible_evidence() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26092845)
    essays = [
        option.questions[0]
        for section in paper.sections[2:]
        for option in section.options
    ]

    assert len(essays) == 4
    for question in essays:
        context = question.authoring_context["task_context"]
        required_prompt_terms = question.authoring_context["required_prompt_terms"]
        required_mark_scheme_terms = question.authoring_context[
            "required_mark_scheme_terms"
        ]
        prompt = question.prompt.casefold()
        marking = " ".join(question.mark_scheme).casefold()

        assert context["driver"] != context["comparator"]
        assert " rather than " in prompt
        assert "most important influence" not in prompt
        assert all(term.casefold() in prompt for term in required_prompt_terms)
        assert all(term.casefold() in marking for term in required_mark_scheme_terms)
        assert context["market"].casefold() in marking
        assert context["objective"].casefold() in marking
        assert any(
            "intermediate effect" in point.casefold() for point in question.mark_scheme
        )
        assert any(
            "comparative judgement" in point.casefold()
            for point in question.mark_scheme
        )


def test_mcq_choices_are_distinct() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    questions = [option.questions[0] for option in paper.sections[0].options]
    assert len(questions) == 15
    assert all(len(set(question.choices)) == 4 for question in questions)


def test_question_13_contract_matches_the_rendered_performance_table() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    option = paper.sections[0].options[12]
    question = option.questions[0]

    assert question.number == "13"
    contract = question.authoring_context["selected_response_contract"]
    assert contract["operation"] == "performance_statements"
    assert contract["rows"][0] == {
        "label": "Capacity utilisation",
        "target": "90",
        "actual": "88",
        "better_when": "higher",
    }
    assert question.authoring_context["preserve_prompt"] is True
    assert question.authoring_context["preserve_mark_scheme"] is True


def _candidate_objectives(paper_id: str) -> dict[str, int]:
    totals = {f"AO{index}": 0 for index in range(1, 5)}
    rule = RULES[paper_id]
    for section in rule.sections:
        for option_index in range(1, section.answer_options + 1):
            for question in resolve_question_rules(section, option_index):
                for objective, marks in question.assessment_objectives.items():
                    totals[objective] += marks
    return totals


def test_business_one_varies_mcq_work_and_preserves_other_paper_budgets() -> None:
    assert _candidate_objectives("paper_1") == {
        "AO1": 27,
        "AO2": 29,
        "AO3": 24,
        "AO4": 20,
    }
    assert _candidate_objectives("paper_2") == {
        "AO1": 24,
        "AO2": 27,
        "AO3": 28,
        "AO4": 21,
    }
    assert _candidate_objectives("paper_3") == {
        "AO1": 19,
        "AO2": 19,
        "AO3": 31,
        "AO4": 31,
    }


def test_written_routes_export_actual_task_and_source_dependencies() -> None:
    expected = {
        "paper_1": {
            "16": ("transform", "figure"),
            "17": ("transform", "figure"),
            "18": ("analyse", "figure"),
            "19": ("analyse", "none"),
            "20": ("analyse", "none"),
            "21": ("judge", "none"),
            "22": ("judge", "none"),
            "23": ("judge", "none"),
            "24": ("judge", "none"),
        },
        "paper_2": {
            "01.1": ("transform", "figure"),
            "01.2": ("explain", "external"),
            "01.3": ("analyse", "external"),
            "01.4": ("judge", "external"),
            "02.1": ("transform", "figure"),
            "02.2": ("explain", "external"),
            "02.3": ("analyse", "external"),
            "02.4": ("judge", "external"),
            "03.1": ("analyse", "external"),
            "03.2": ("analyse", "external"),
            "03.3": ("judge", "external"),
        },
        "paper_3": {
            "01": ("analyse", "external"),
            "02": ("analyse", "external"),
            "03": ("judge", "external"),
            "04": ("judge", "external"),
            "05": ("judge", "external"),
            "06": ("judge", "external"),
        },
    }

    for paper_id, expected_items in expected.items():
        paper = build_paper(RULES[paper_id], SYLLABUS, 26090101)
        validate_generated_paper(paper, RULES[paper_id], SYLLABUS.topic_ids)
        generated = {
            question.number: (question.task_operation, question.source_dependency)
            for section in paper.sections
            for option in section.options
            for question in option.questions
            if question.kind != "multiple_choice"
        }
        assert generated == expected_items

        for section in paper.sections:
            for option in section.options:
                for question in option.questions:
                    if question.kind != "multiple_choice":
                        question.task_operation = None
                        question.source_dependency = None
        validate_generated_paper(paper, RULES[paper_id], SYLLABUS.topic_ids)
        hydrated = {
            question.number: (question.task_operation, question.source_dependency)
            for section in paper.sections
            for option in section.options
            for question in option.questions
            if question.kind != "multiple_choice"
        }
        assert hydrated == expected_items

        exported = _extract_items(
            paper.model_dump(mode="json"),
            subject="Business",
            paper_number=paper_id[-1],
        )
        exported_metadata = {
            str(item["id"]).split("@", 1)[0]: (
                item["task_operation"],
                item["source_dependency"],
            )
            for item in exported
            if item["kind"] != "multiple_choice"
        }
        assert exported_metadata == expected_items


def test_fixed_business_mcqs_have_one_typed_source_for_task_key_and_renderer() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    questions = {
        int(option.questions[0].number): option.questions[0]
        for option in paper.sections[0].options
    }
    expected_topics = {
        6: "business-4",
        7: "business-5",
        10: "business-4",
        12: "business-10",
        13: "business-7",
    }
    for number, topic_id in expected_topics.items():
        question = questions[number]
        assert question.topic_id == topic_id
        assert "selected_response_contract" in question.authoring_context
        assert question.source_dependency in {"stem", "figure"}

    assert "strategic drift" not in questions[12].prompt.casefold()
    assert "relationship shown" in questions[12].prompt.casefold()
    assert questions[15].topic_id == questions[12].topic_id
    assert "Strategic drift" not in questions[15].choices
    assert "Organisational culture" in questions[15].choices
    assert all(
        not option.chart_title and not option.chart_values
        for option in paper.sections[0].options
    )


def test_question_12_requires_the_candidate_visible_table() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = paper.sections[0].options[11].questions[0]
    prompt = question.prompt.casefold()
    assert all(word not in prompt for word in ("rapid", "slow", "high", "low"))

    without_source = question.model_dump(mode="json")
    without_source["authoring_context"].pop("selected_response_contract")
    assert solve_selected_response(without_source) is None

    changed_source = deepcopy(question.model_dump(mode="json"))
    changed_source["authoring_context"]["selected_response_contract"]["inputs"].update(
        {"external_change": "high", "strategic_change": "high"}
    )
    changed_solution = solve_selected_response(changed_source)
    assert changed_solution is not None
    assert changed_solution["answer"] == "Strategic fit"


def test_business_selected_responses_are_independently_derived_and_fail_closed() -> (
    None
):
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    questions = {
        int(option.questions[0].number): option.questions[0]
        for option in paper.sections[0].options
    }
    for number in (5, 6, 7, 10, 12, 13):
        question = questions[number]
        raw = question.model_dump(mode="json")
        raw["correct_choice"] = (question.correct_choice + 1) % 4
        solution = IndependentSolver().solve(raw, [])
        assert solution.answer == question.choices[question.correct_choice]
        assert solution.solution_source == "deterministic-candidate-inputs"

    malformed = questions[7].model_dump(mode="json")
    correct = questions[7].correct_choice
    malformed["choices"][correct] += " or £4m"
    with pytest.raises(ValueError, match="exactly one semantic option"):
        IndependentSolver().solve(malformed, [])

    tied = questions[10].model_dump(mode="json")
    tied["authoring_context"]["selected_response_contract"]["rows"][0].update(
        {"output": "840", "employees": "40"}
    )
    with pytest.raises(ValueError, match="one highest row"):
        IndependentSolver().solve(tied, [])
    assert (
        "high external change and low strategic change"
        not in questions[12].prompt.casefold()
    )


def test_generated_validation_rejects_normalized_duplicate_mcq_choices() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = paper.sections[0].options[4].questions[0]
    question.choices[1] = f" {question.choices[0].upper()} "

    with pytest.raises(ValueError, match="four distinct choices"):
        validate_generated_paper(paper, RULES["paper_1"], SYLLABUS.topic_ids)


@pytest.mark.parametrize("seed", [20, 123, 83])
def test_paper_two_mark_scheme_breaks_do_not_create_empty_body_pages(
    tmp_path: Path,
    seed: int,
) -> None:
    from reportlab.lib.units import mm

    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    path = tmp_path / "paper-two-scheme.pdf"
    render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        for index, page in enumerate(document):
            if index == 0:  # The cover is not a marking-content page.
                continue
            body = page.get_text(
                clip=fitz.Rect(0, 25 * mm, page.rect.width, page.rect.height - 18 * mm)
            )
            assert body.strip(), f"Header/footer-only physical page {index + 1}"
        pages = [" ".join(page.get_text().split()) for page in document]
        positions = []
        for section in paper.sections:
            for option in section.options:
                for question in option.questions:
                    # Check the credit on the page belonging to this task.
                    task = re.sub(r"\s+", " ", f"{question.number} {question.prompt}")
                    (page_index,) = (i for i, page in enumerate(pages) if task in page)
                    positions.append(page_index)
                    for point in question.mark_scheme:
                        # The printed columns read level, descriptor, then marks.
                        expected = re.sub(
                            r"^(Level \d+) \(([\d–]+)\): (.+)$", r"\1 \3 \2", point
                        )
                        assert " ".join(expected.split()) in pages[page_index]
        assert positions == sorted(positions)


def test_packages_render_current_page_geometry(tmp_path: Path) -> None:
    # Paper 2 gives each question its own credit table.
    # Paper 3 separates each evaluation's bands from its indicative credit.
    expected_scheme_pages = {"1": 23, "2": 20, "3": 14}
    for paper, expected_pages in (("1", 32), ("2", 24), ("3", 28)):
        paths = generate_package(
            paper=paper,
            syllabus_path=ROOT / "data" / "syllabus.json",
            output_dir=tmp_path / paper,
            seed=123,
        )
        expected_roles = (
            {"question_paper", "source_booklet", "mark_scheme"}
            if paper == "3"
            else {"question_paper", "mark_scheme"}
        )
        expected_roles.add("assessment_package")
        assert paths.keys() == expected_roles
        assert len(PdfReader(paths["question_paper"]).pages) == expected_pages
        if paper == "2":
            first_case = (
                build_paper(RULES["paper_2"], SYLLABUS, 123).sections[0].options[0]
            )
            chart_page = (
                PdfReader(paths["question_paper"]).pages[2].extract_text() or ""
            )
            assert "01.1" in chart_page
            for value in first_case.chart_values:
                assert f"{value:.1f}" in chart_page
        scheme_pages = PdfReader(paths["mark_scheme"]).pages
        assert len(scheme_pages) == expected_scheme_pages[paper]
        scheme_text = [page.extract_text() or "" for page in scheme_pages]
        assert all(text.strip() for text in scheme_text)
        if paper == "3":
            assert len(PdfReader(paths["source_booklet"]).pages) == 8
            assert "General marking guidance" in scheme_text[1]
            assert "Selecting a level of response" in scheme_text[2]
            assert "Assessment objectives by question" in scheme_text[3]
            assert "Independent practice material" in scheme_text[3]
        else:
            assert "Independent practice material" in scheme_text[-1]


def test_mark_schemes_print_task_owned_credit_once(tmp_path: Path) -> None:
    paper_one = build_paper(RULES["paper_1"], SYLLABUS, 26092845)
    paper_one_paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path / "paper-1",
        seed=26092845,
    )
    paper_one_text = re.sub(
        r"\s+",
        " ",
        " ".join(
            page.extract_text() or ""
            for page in PdfReader(paper_one_paths["mark_scheme"]).pages
        ),
    )
    essays = [
        option.questions[0]
        for section in paper_one.sections[2:]
        for option in section.options
    ]
    for question in essays:
        context = question.authoring_context["task_context"]
        route = (
            f"Comparative judgement: decide between {context['driver']} and "
            f"{context['comparator']}"
        )
        assert paper_one_text.count(route) == 1

    paper_two_paths = generate_package(
        paper="2",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path / "paper-2",
        seed=123,
    )
    scheme_pages = [
        " ".join((page.extract_text() or "").split())
        for page in PdfReader(paper_two_paths["mark_scheme"]).pages
    ]
    paper_two_text = " ".join(scheme_pages)
    paper_two = build_paper(RULES["paper_2"], SYLLABUS, 123)
    pages = [text for text in scheme_pages if "application and judgement" in text]
    assert len(pages) == 3
    for page, (number, fact, check) in zip(
        pages,
        [
            ("01.4", "payment within 14 days", "larger orders"),
            ("02.4", "first orders for six weeks", "full price"),
            ("03.3", "cover only part of demand", "volume discount"),
        ],
        strict=True,
    ):
        assert f"Question {number} application and judgement" in page
        assert fact in page
        assert check in page.split("Judgement Check")[1]
    for section in paper_two.sections:
        for option in section.options:
            for question in (item for item in option.questions if item.marks == 9):
                credited_evidence = next(
                    point
                    for point in question.mark_scheme
                    if point.startswith("AO2 (Extract")
                )
                assert paper_two_text.count(credited_evidence) == 1


def test_paper_three_reserves_blank_leaf_and_three_additional_pages(
    tmp_path: Path,
) -> None:
    paths = generate_package(
        paper="3",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    pages = PdfReader(paths["question_paper"]).pages
    assert "separate source booklet" in pages[1].extract_text()
    for index, marks in zip(
        (1, 4, 7, 10, 13, 17), (12, 12, 16, 16, 20, 24), strict=True
    ):
        assert f"[{marks} marks]" in pages[index].extract_text()
        assert "Extra space" in pages[index + 1].extract_text()
    assert "END OF QUESTIONS" in pages[23].extract_text()
    assert "There are no questions printed on this page" in (
        pages[24].extract_text() or ""
    )
    assert all(
        "Additional page, if required" in (pages[index].extract_text() or "")
        for index in (25, 26, 27)
    )


def test_paper_two_matches_section_transitions_and_final_answer_leaves(
    tmp_path: Path,
) -> None:
    paths = generate_package(
        paper="2",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    pages = PdfReader(paths["question_paper"]).pages
    for index in (1, 9, 15):
        case = pages[index].extract_text() or ""
        assert all(f"Extract {number}." in case for number in (1, 2, 3))
    assert "END OF QUESTIONS" in pages[20].extract_text()
    for index in (8, 14, 21):
        assert "DO NOT WRITE ON THIS PAGE" in (pages[index].extract_text() or "")
    assert all(
        "Additional page, if required" in (pages[index].extract_text() or "")
        for index in (22, 23)
    )


def test_paper_one_uses_measured_question_and_answer_page_plan(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )
    pages = PdfReader(paths["question_paper"]).pages
    assert "change in the break-even point" in (pages[3].extract_text() or "")
    assert "Financial data" in (pages[4].extract_text() or "")
    assert "Extract from accounts of" in (pages[9].extract_text() or "")
    assert "Average span of control" in (pages[11].extract_text() or "")
    assert "There are no questions printed on this page" in (
        pages[27].extract_text() or ""
    )
    assert "Additional page, if required" in (pages[28].extract_text() or "")
    assert "Independent practice material" in (pages[31].extract_text() or "")

    scheme_pages = PdfReader(paths["mark_scheme"]).pages
    scheme_text = "\n".join(page.extract_text() or "" for page in scheme_pages)
    assert "Objective Test Answers" in scheme_text
    assert "Current assets" in scheme_text
    assert "Section C" in scheme_text
    assert "Section D" in scheme_text
    assert "Question 24 marking guidance" in scheme_text
    option = build_paper(RULES["paper_1"], SYLLABUS, 123).sections[1].options[0]
    financials = FinancialPosition.from_chart_values(option.chart_values)
    assert f"{format_number(financials.current_ratio)}:1" in scheme_text
    assert (
        f"£{format_number(financials.operating_profit_at_twelve_percent)}m"
        in scheme_text
    )
    assert "AO1 = 5, AO2 = 4, AO3 = 6 and AO4 = 10" in scheme_text


def test_paper_one_mcq_labels_and_question_text_stay_inside_print_geometry(
    tmp_path: Path,
) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=26090101,
    )

    with fitz.open(paths["question_paper"]) as document:
        cover = document[0].get_text("words")
        grid = [word for word in cover if 693 < word[1] < 711]
        assert [word[4] for word in grid] == [
            "Question",
            "Section",
            "A",
            *(str(q) for q in range(16, 25)),
            "TOTAL",
        ]
        assert all(a[2] < b[0] for a, b in pairwise(grid))
        # The examiner's mark row stays blank beyond its heading.
        assert [word[4] for word in cover if 711 < word[1] < 739] == ["Mark"]
        from Backend.Core import pdf
        from Backend.Core.pdf_validation import _reading_order_score

        with pdf.open(paths["question_paper"]) as rendered:
            assert _reading_order_score(rendered[0]) >= 0.95
            assert _reading_order_score(rendered[10]) >= 0.95
        assert "CORRECT METHOD" in document[1].get_text()
        assert "WRONG METHODS" in document[1].get_text()
        lines = [
            drawing["rect"]
            for drawing in document[16].get_drawings()
            if drawing["rect"].width > 439 and drawing["rect"].height < 1
        ]
        assert len(lines) == 27
        assert [line.y0 for line in lines] == pytest.approx(
            [79.5 + 25.75 * index for index in range(27)], abs=0.25
        )
        assert all(92 < line.x0 < 93 and 532 < line.x1 < 534 for line in lines)
        financial_page = document[4]
        words = financial_page.get_text("words")
        diversification = next(word for word in words if word[4] == "Diversification")
        label = next(
            word
            for word in words
            if word[4] == "A" and abs(word[1] - diversification[1]) < 1
        )
        # On 7132/1 the label and answer start at 92.6 and 106.8 pt.
        assert label[0] == pytest.approx(92.6, abs=1)
        assert diversification[0] == pytest.approx(106.8, abs=1)
        assert diversification[0] - label[2] >= 5

        strategy_page = document[6]
        strategy_text = strategy_page.get_text()
        assert (
            "Which measure records employees leaving during a period?" in strategy_text
        )
        first_prompt_word = next(
            word
            for word in strategy_page.get_text("words")
            if word[4] == "Which" and word[1] < 100
        )
        assert first_prompt_word[0] == pytest.approx(label[0], abs=0.25)
        body_drawings = [
            drawing["rect"]
            for drawing in strategy_page.get_drawings()
            if 40 < drawing["rect"].y0 < 800
        ]
        assert body_drawings
        assert min(rect.x0 for rect in body_drawings) >= 39.58


def test_business_review_exposes_the_printed_multiple_choice_tables():
    from Backend.Core.assessment_prompts import _editorial_review_inputs

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080105)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    tables = {}
    figures = {}
    for task in tasks:
        if task.question.kind == "multiple_choice":
            source, _ = _editorial_review_inputs(task, task.question)
            if "printed_figure" in source:
                figures[int(task.question.number)] = source["printed_figure"]
            if "printed_table" in source:
                tables[int(task.question.number)] = source["printed_table"]
    assert set(figures) == {6}
    assert all(
        any(line.startswith(label + ":") for line in figures[6])
        for label in ("M", "N", "TR1", "TC1", "TR2", "TC2")
    )
    assert set(tables) == {7, 10, 12, 13}
    assert tables[7] == [
        ["Financial data", "£m"],
        ["Sales revenue", "20"],
        ["Cost of sales", "6"],
        ["Operating expenses", "4"],
        ["Taxation", "7"],
    ]
    assert tables[10][0] == ["Factory", "Output", "Employees"]
    assert tables[12][0] == ["Evidence", "Observed rate of change"]
    assert tables[13][0] == ["Measure of performance", "Target", "Actual"]


def test_paper_two_distinguishes_units_sold_from_revenue() -> None:
    from Backend.Core.business_scheme_content import BUSINESS_PAPER_TWO_MARKET_SERIES

    current = build_paper(RULES["paper_2"], SYLLABUS, 26080106)
    saved = build_paper(
        RULES["paper_2"],
        SYLLABUS,
        26080106,
        case_revision=BUSINESS_PAPER_TWO_MARKET_SERIES,
    )
    first = current.sections[0].options[0].stimulus[0]
    assert "Aster Cycles competes in the cargo bike accessories market" in first
    assert "selling price is £62, compared with a unit cost of £18" in first
    assert "cargo bicycle market" in saved.sections[0].options[0].stimulus[0]
    for new, old in zip(current.sections, saved.sections, strict=True):
        case, prior = new.options[0], old.options[0]
        assert "revenue growth" in case.stimulus[0]
        assert (
            "business sales index tracks the number of units sold" in case.stimulus[0]
        )
        assert "units sold" not in prior.stimulus[0]
        assert (
            case.chart_title
            == prior.chart_title
            == f"Business sales index for {case.title}"
        )
        assert case.chart_labels == prior.chart_labels
        assert case.chart_values == prior.chart_values
        assert market_chart_values(case) == market_chart_values(prior)
