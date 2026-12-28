import re
from collections import Counter
from pathlib import Path

import pytest
from aqaaccountgen import cli
from aqaaccountgen.cli import _LIVE_ADAPTER, ADAPTER
from aqaaccountgen.configs import RULES
from aqaaccountgen.generator import build_paper
from aqaaccountgen.marking_policy import printed_mcq_rows
from aqaaccountgen.syllabus import load_syllabus

from Backend.Core.ai_assessment import (
    _independently_validate_candidate,
    _tasks,
    _validate_checkpoint_item,
)
from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    identity_for_blueprint,
)
from Backend.Core.assessment_package import _extract_items
from Backend.Core.assessment_prompts import demand_item
from Backend.Core.exam_blueprints import app_owns_choice_credit
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.subjects.accounting_selected_response import derive_accounting_choice
from tests.support.fixtures import OfflineAssessmentClient
from tests.support.solver_responses import complete_solver_response


@pytest.mark.parametrize("seed", [123, 270100, 270101])
def test_live_paper_two_owns_balanced_answer_positions_and_verifiable_keys(seed):
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(RULES["paper_2"], syllabus, seed)
    tasks = _tasks(paper, {topic.id: topic for topic in syllabus.topics})
    choices = [item for item in tasks if item.question.kind == "multiple_choice"]
    assert len(choices) == 10
    counts = Counter(item.question.correct_choice for item in choices)
    assert set(counts) == {0, 1, 2, 3}
    assert sorted(counts.values()) == [2, 2, 3, 3]
    for task in choices:
        question = task.question
        key = question.correct_choice
        assert key is not None
        answer = question.choices[key]
        public = question.model_dump(
            exclude={"mark_scheme", "structured_mark_scheme", "correct_choice"}
        )
        assert IndependentSolver().solve(public, []).answer == answer
        assert not app_owns_choice_credit(question)
        assert (
            f"Option {'ABCD'[key]}: {answer.removesuffix('.')}"
            == printed_mcq_rows([question])[0][1]
        )
        _validate_checkpoint_item(task, question)


@pytest.mark.parametrize("seed", [123, 270100, 270101])
def test_live_paper_two_q06_checks_standard_costs_without_cueing_later_variances(seed):
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    rule = RULES["paper_2"]
    live, preview = [
        adapter.build(rule, syllabus, seed) for adapter in (_LIVE_ADAPTER, ADAPTER)
    ]
    questions = {
        q.rule_id: q for section in live.sections for q in section.options[0].questions
    }
    choice = questions["mcq_6"]
    assert (choice.number, choice.topic_id, choice.marks) == ("06", "accounting-11", 1)
    assert choice.assessment_objectives == {"AO1": 1}
    task = next(
        task
        for task in _tasks(live, {topic.id: topic for topic in syllabus.topics})
        if task.question.number == "06"
    )
    target = build_item_demand_target(
        demand_item(task), profile_for(_LIVE_ADAPTER.id, "2")
    )
    assert target.response_mode == "selected-response"
    assert target.requires_data_transformation
    flattened = _extract_items(
        live.model_dump(mode="json"), subject=_LIVE_ADAPTER.id, paper_number="2"
    )
    exported = next(item for item in flattened if item["id"].startswith("06@"))
    assert exported["task_operation"] == "transform"
    assert (
        build_item_demand_target(exported, profile_for(_LIVE_ADAPTER.id, "2")) == target
    )
    assert "next quarter" in choice.prompt
    assert all(fact in choice.prompt for fact in ("£18", "£2,100", "100 units", "£34"))
    printed_amounts = set(re.findall(r"£[\d,]+", choice.prompt))
    assert set(choice.choices) - printed_amounts == {"£13", "£16", "£21"}
    assert not any(
        term in " ".join(choice.choices).casefold()
        for term in ("variance", "favourable", "adverse")
    )
    public = choice.model_dump(
        mode="json", exclude={"correct_choice", "mark_scheme", "structured_mark_scheme"}
    )
    answer = IndependentSolver().solve(public, []).answer
    assert answer == "£21"
    assert choice.choices[choice.correct_choice] == answer
    public["prompt"] = choice.prompt.replace("100 units", "200 units")
    with pytest.raises(ValueError, match="visible wording differs"):
        IndependentSolver().solve(public, [])
    public["prompt"] = choice.prompt
    public["choices"] = ["£18", "£21", "£13", "£35"]
    with pytest.raises(ValueError, match="public classification domain"):
        IndependentSolver().solve(public, [])
    public["choices"] = choice.choices
    public["prompt"] = (
        "Which description identifies a standard production cost per unit?"
    )
    with pytest.raises(ValueError, match="visible wording differs"):
        IndependentSolver().solve(public, [])
    for section in preview.sections:
        for question in section.options[0].questions:
            if question.rule_id == "variance_2":
                current = questions[question.rule_id]
                assert current.number == question.number == "14.2"
                assert current.marks == question.marks == 8
                assert current.assessment_objectives == question.assessment_objectives
                old = question.authoring_context["source_data"]
                new = current.authoring_context["source_data"]
                for key in (
                    "standard_hourly_rate",
                    "actual_hours",
                    "budgeted_fixed_overhead",
                ):
                    assert new[key] == old[key]
                assert (
                    new["actual_wages"]
                    == old["actual_hours"] * old["actual_hourly_rate"]
                )
                assert (
                    new["standard_minutes_per_unit"] * new["output_units"]
                    == old["standard_hours"] * 60
                )
                assert new["actual_fixed_overhead"] < new["budgeted_fixed_overhead"]


@pytest.mark.parametrize(
    "fault", [None, "no_credit", "key", "invoice", "quantity", "quantity_unit"]
)
@pytest.mark.parametrize("parallel", [False, True])
def test_paper_two_checks_fixed_items_before_model_authoring(tmp_path, fault, parallel):
    class FirstRequest(RuntimeError):
        pass

    calls = []

    class Client:
        model = "test"
        provider = "test"
        supports_parallel_generation = parallel

        def generate_request(self, request):
            calls.append(request.operation)
            raise FirstRequest(request.operation)

    original = _LIVE_ADAPTER.build

    def build(rule, syllabus, seed):
        paper = original(rule, syllabus, seed)
        if fault is not None:
            question = next(
                item.question
                for item in _tasks(
                    paper, {topic.id: topic for topic in syllabus.topics}
                )
                if item.question.rule_id
                == ("mcq_6" if fault == "key" else "variance_1")
            )
            if fault == "no_credit":
                question.structured_mark_scheme = []
                question.mark_scheme = []
            elif fault == "key":
                assert question.correct_choice is not None
                question.correct_choice = (question.correct_choice + 1) % 4
            elif fault == "invoice":
                question.prompt = question.prompt.replace("Invoice B:", "Invoice C:")
            elif fault in {"quantity", "quantity_unit"}:

                def wrong_quantity(text):
                    wrong = "999 kg" if fault == "quantity" else "9,100 lb"
                    return text.replace("= 9,100 kg", f"= {wrong}")

                question.mark_scheme = [
                    wrong_quantity(text) for text in question.mark_scheme
                ]
                question.structured_mark_scheme = [
                    point.model_copy(update={"text": wrong_quantity(point.text)})
                    for point in question.structured_mark_scheme
                ]
        return paper

    from dataclasses import replace

    adapter = replace(_LIVE_ADAPTER, build=build)
    if fault is not None:
        diagnostic = {
            "no_credit": r"14\.1",
            "key": "independent solution",
            "invoice": "printed invoice",
            "quantity": "total_quantity_purchased",
            "quantity_unit": "total_quantity_purchased",
        }[fault]
        expected_error: type[Exception] = ValueError
    else:
        expected_error = FirstRequest
        diagnostic = "batch_review"
    with pytest.raises(expected_error, match=diagnostic):
        cli.run_family_adapter(
            adapter,
            paper="2",
            syllabus_path=Path("Resources/accounting/aqa/generator/data/syllabus.json"),
            output_dir=tmp_path,
            seed=123,
            model="test",
            ollama_url="http://127.0.0.1:11434",
            dry_run=False,
            client=Client(),
        )
    assert calls == ([] if fault is not None else ["batch_review"])


@pytest.mark.parametrize("seed", [123, 270100, 270101])
def test_live_price_variance_uses_both_invoices_and_binds_the_printed_facts(seed):
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(RULES["paper_2"], syllabus, seed)
    questions = {
        q.rule_id: q for section in paper.sections for q in section.options[0].questions
    }
    question = questions["variance_1"]
    assert question.marks == 4 and question.assessment_objectives == {"AO2": 4}
    assert "Invoice A:" in question.prompt and "Invoice B:" in question.prompt
    data = question.authoring_context["source_data"]
    actual = data["invoice_a_total"] + data["invoice_b_total"]
    standard = data["standard_price_per_kg"] * (
        data["invoice_a_quantity_kg"] + data["invoice_b_quantity_kg"]
    )
    solution = IndependentSolver().solve(question, [])
    assert solution.numeric_results == {
        "total_quantity_purchased": data["invoice_a_quantity_kg"]
        + data["invoice_b_quantity_kg"],
        "actual_purchase_cost": actual,
        "standard_cost_for_actual_quantity": standard,
        "direct_material_price_variance": standard - actual,
    }
    assert reconcile_solution(solution, question).passed
    old_total = f"£{data['invoice_b_total']:,}"
    tampered = question.model_copy(
        update={"prompt": question.prompt.replace(old_total, "£1")}
    )
    with pytest.raises(ValueError, match="printed invoice"):
        IndependentSolver().solve(tampered, [])
    for dependent in ("variance_3", "variance_4"):
        assert questions[dependent].authoring_context["source_data"] == data
        assert questions[dependent].authoring_context["source_question"] == "14.1"


def test_preview_keeps_its_accounting_identity():
    assert ADAPTER.prompt_version == "ai-assessment-v17-accounting-prime-entry"


@pytest.mark.parametrize("paper", [1, 2])
def test_contextual_standard_cost_preserves_compatible_checkpoints(tmp_path, paper):
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    blueprint = _LIVE_ADAPTER.build(RULES[f"paper_{paper}"], syllabus, 123)
    tasks = _tasks(blueprint, {topic.id: topic for topic in syllabus.topics})
    unchanged, changed = tasks[3], tasks[5]
    old_question = changed.question.model_copy(
        update={
            "prompt": "Which description identifies a standard production cost per unit?"
        }
    )
    identity_fields = {"provider": "ollama", "model": "qwen3:4b"}
    identity = identity_for_blueprint(
        blueprint, **identity_fields, prompt_version=_LIVE_ADAPTER.prompt_version
    )
    previous_identity = identity_for_blueprint(
        blueprint,
        **identity_fields,
        prompt_version=_LIVE_ADAPTER.prompt_version,
    )
    if paper == 2:
        # A previous Paper 2 blueprint has a different hash, but the same policy.
        previous_identity = previous_identity.model_copy(
            update={"blueprint_sha256": "a" * 64}
        )
    path = tmp_path / "checkpoint.json"
    saved = AssessmentCheckpointStore(path, previous_identity)
    saved.save_item(unchanged.id, unchanged.question)
    if paper == 2:
        saved.save_item(changed.id, old_question)
    resumed = AssessmentCheckpointStore(path, identity)
    retained = resumed.load_item(unchanged.id)
    assert retained == unchanged.question
    _validate_checkpoint_item(unchanged, retained)
    if paper == 2:
        stale = resumed.load_item(changed.id)
        assert stale == old_question
        with pytest.raises(ValueError, match="immutable preserved prompt"):
            _validate_checkpoint_item(changed, stale)


@pytest.mark.parametrize(
    ("preview", "expected"), [(True, ADAPTER), (False, _LIVE_ADAPTER)]
)
def test_accounting_credit_is_selected_only_for_live_generation(
    monkeypatch, tmp_path, preview, expected
):
    def run(adapter, *, dry_run, **_):
        assert adapter is expected
        assert dry_run is preview
        return {}

    monkeypatch.setattr(cli, "run_family_adapter", run)
    cli.generate_package(
        paper="1",
        syllabus_path=tmp_path / "spec.json",
        output_dir=tmp_path,
        dry_run=preview,
    )


@pytest.mark.parametrize(
    ("paper_id", "model_written"),
    [
        ("paper_1", set()),
        ("paper_2", set()),
    ],
)
def test_only_unlocked_accounting_choices_use_app_owned_credit(paper_id, model_written):
    syllabus = load_syllabus(
        Path(__file__).resolve().parents[1]
        / "Resources/accounting/aqa/generator/data/syllabus.json"
    )
    topics = {topic.id: topic for topic in syllabus.topics}
    preview = ADAPTER.build(RULES[paper_id], syllabus, 270100)
    live = _LIVE_ADAPTER.build(RULES[paper_id], syllabus, 270100)
    assert not any(
        app_owns_choice_credit(task.question) for task in _tasks(preview, topics)
    )
    live_tasks = _tasks(live, topics)
    assert {
        task.question.number
        for task in live_tasks
        if app_owns_choice_credit(task.question)
    } == model_written
    for task in live_tasks:
        task.question.authoring_context.pop("app_owned_choice_credit", None)
    live_raw, preview_raw = [paper.model_dump(mode="json") for paper in (live, preview)]
    if paper_id == "paper_1":
        live_first, preview_first = [
            paper["sections"][0]["options"][0]["questions"][0]
            for paper in (live_raw, preview_raw)
        ]
        assert live_first["number"] == preview_first["number"] == "01"
        assert live_first["topic_id"] == preview_first["topic_id"] == "accounting-3"
        assert (
            live_first["assessment_objectives"]
            == preview_first["assessment_objectives"]
        )
        assert (
            live_first["authoring_context"]["selected_response_contract"]["operation"]
            == "prime_entry_book"
        )
        public = {
            k: v
            for k, v in live_first.items()
            if k not in {"mark_scheme", "structured_mark_scheme", "correct_choice"}
        }
        assert (
            IndependentSolver().solve(public, []).answer
            == live_first["choices"][live_first["correct_choice"]]
        )
        live_raw["sections"][0]["options"][0]["questions"][0] = preview_first
        live_questions, preview_questions = [
            paper["sections"][0]["options"][0]["questions"]
            for paper in (live_raw, preview_raw)
        ]
        for index, operation in (
            (1, "gross_profit_margin_formula"),
            (2, "accruals_concept"),
            (4, "gearing_finance"),
            (9, "professional_integrity"),
        ):
            live_recall, preview_recall = (
                live_questions[index],
                preview_questions[index],
            )
            for field in (
                "number",
                "topic_id",
                "assessment_objectives",
                "prompt",
                "marks",
            ):
                assert live_recall[field] == preview_recall[field]
            assert (
                live_recall["source_dependency"]
                == preview_recall["source_dependency"]
                == "none"
            )
            assert set(live_recall["choices"]) == set(preview_recall["choices"])
            assert (
                live_recall["choices"][live_recall["correct_choice"]]
                == preview_recall["choices"][preview_recall["correct_choice"]]
            )
            assert (
                live_recall["authoring_context"]["selected_response_contract"][
                    "operation"
                ]
                == operation
            )
            live_questions[index] = preview_recall
        assert live_questions[3]["number"] == preview_questions[3]["number"] == "04"
        assert live_questions[3]["topic_id"] == preview_questions[3]["topic_id"]
        assert (
            live_questions[3]["assessment_objectives"]
            == preview_questions[3]["assessment_objectives"]
        )
        live_questions[3] = preview_questions[3]
    else:
        live_questions, preview_questions = [
            paper["sections"][0]["options"][0]["questions"]
            for paper in (live_raw, preview_raw)
        ]
        assert live_questions[5]["number"] == preview_questions[5]["number"] == "06"
        assert (
            live_questions[5]["authoring_context"]["selected_response_contract"][
                "operation"
            ]
            == "planned_standard_production_cost"
        )
        assert (
            preview_questions[5]["authoring_context"]["selected_response_contract"][
                "operation"
            ]
            == "material_variance_classification"
        )
        live_questions[5] = preview_questions[5]
        live_ethics, preview_ethics = live_questions[9], preview_questions[9]
        assert live_ethics["prompt"] == preview_ethics["prompt"]
        assert set(live_ethics["choices"]) == set(preview_ethics["choices"])
        assert (
            live_ethics["choices"][live_ethics["correct_choice"]]
            == preview_ethics["choices"][preview_ethics["correct_choice"]]
        )
        assert (
            live_ethics["authoring_context"]["selected_response_contract"]["operation"]
            == "paper_two_recall"
        )
        live_questions[9] = preview_ethics
        for index, (current, baseline) in enumerate(
            zip(live_questions[:10], preview_questions[:10], strict=True)
        ):
            if index in {0, 1, 2, 6, 7, 8}:
                assert current["prompt"] == baseline["prompt"]
                assert (
                    current["choices"][current["correct_choice"]]
                    == baseline["choices"][baseline["correct_choice"]]
                )
                assert (
                    current["assessment_objectives"]
                    == baseline["assessment_objectives"]
                )
                assert (
                    current["authoring_context"]["selected_response_contract"][
                        "operation"
                    ]
                    == "paper_two_recall"
                )
                live_questions[index] = baseline
                continue
            if index == 5:
                continue
            current_key, baseline_key = (
                current["correct_choice"],
                baseline["correct_choice"],
            )
            assert current["choices"][current_key] == baseline["choices"][baseline_key]
            assert set(current["choices"]) == set(baseline["choices"])
            # Only the label and order may move; the credited value is unchanged.
            old_label = f"Option {'ABCD'[current_key]}:"
            new_label = f"Option {'ABCD'[baseline_key]}:"
            for name in ("mark_scheme", "structured_mark_scheme"):
                assert len(current[name]) == len(baseline[name])
            assert [
                text.replace(old_label, new_label, 1) for text in current["mark_scheme"]
            ] == baseline["mark_scheme"]
            assert [
                {**row, "text": row["text"].replace(old_label, new_label, 1)}
                for row in current["structured_mark_scheme"]
            ] == baseline["structured_mark_scheme"]
            current["authoring_context"].pop("app_owned_choice_position", None)
            for name in (
                "choices",
                "correct_choice",
                "mark_scheme",
                "structured_mark_scheme",
            ):
                current[name] = baseline[name]
        live_written, preview_written = [
            paper["sections"][1]["options"][0]["questions"]
            for paper in (live_raw, preview_raw)
        ]
        for index, question in enumerate(live_written):
            if question["rule_id"] in {
                "variance_1",
                "variance_2",
                "variance_3",
                "variance_4",
                "costing_2",
            }:
                assert question["number"] == preview_written[index]["number"]
                assert question["marks"] == preview_written[index]["marks"]
                live_written[index] = preview_written[index]
    if paper_id == "paper_1":
        live_adjustment, preview_adjustment = [
            next(
                question
                for section in raw["sections"]
                for option in section["options"]
                for question in option["questions"]
                if question["rule_id"] == "company_adjustment"
            )
            for raw in (live_raw, preview_raw)
        ]
        expected_prompt = (
            preview_adjustment["prompt"]
            .replace(
                "income statement to the employees of ",
                "income statement from 14.1 to ",
            )
            .removesuffix(".")
            + "'s employees."
        )
        assert live_adjustment["prompt"] == expected_prompt
        live_adjustment["prompt"] = preview_adjustment["prompt"]
        baseline = preview_adjustment["authoring_context"]
        context = live_adjustment["authoring_context"]
        for field in ("preserve_prompt", "preserve_mark_scheme"):
            assert context.pop(field) is True
            if field in baseline:
                context[field] = baseline[field]
        assert context["max_prompt_words"] == baseline["max_prompt_words"] + 1
        context["max_prompt_words"] = baseline["max_prompt_words"]
    # The two live Section A tasks have independently tested wording, working
    # and credit. Everything outside their specific content must still match.
    rule = "explain_trade" if paper_id == "paper_1" else "contribution"
    current, baseline = [
        next(
            q
            for q in raw["sections"][0]["options"][0]["questions"]
            if q["rule_id"] == rule
        )
        for raw in (live_raw, preview_raw)
    ]
    if rule == "explain_trade":
        assert "double entry" in current["prompt"] and "100 cases" in baseline["prompt"]
        assert current["assessment_objectives"] == {"AO1": 6}
        specific = {"grouped_level_policy"}
    else:
        assert "split of production costs" in current["prompt"]
        assert "Variable cost is" in baseline["prompt"]
        assert (
            current["authoring_context"]["verified_answers"]
            == baseline["authoring_context"]["verified_answers"]
        )
        specific = {"source_data", "numeric_input_contract"}
    for field in ("prompt", "mark_scheme", "structured_mark_scheme"):
        assert current[field] != baseline[field]
        current[field] = baseline[field]
    for field in specific | {
        "observable_mark_points",
        "accounting_source_content",
        "max_prompt_words",
    }:
        assert (
            current["authoring_context"][field] != baseline["authoring_context"][field]
        )
        current["authoring_context"][field] = baseline["authoring_context"][field]
    live_investment = live_raw["sections"][2]["options"][0]["questions"][1]
    assert live_investment["rule_id"] == "decision_2"
    assert live_investment["authoring_context"].pop("preserve_prompt") is True
    assert live_raw == preview_raw


def test_paper_two_does_not_supply_the_standard_cost_or_the_inspection_driver():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, 270100)
    cost = paper.sections[0].options[0].questions[5]
    assert cost.choices[cost.correct_choice] == "£21"
    assert "£21 " not in cost.prompt
    assert "£2,100" in cost.prompt and "100 units" in cost.prompt
    contract = cost.authoring_context["selected_response_contract"]
    assert "£2,100 ÷ 100 = £21 per unit." in derive_accounting_choice(contract).steps
    driver = next(
        question
        for question in paper.sections[1].options[0].questions
        if question.rule_id == "costing_2"
    )
    assert driver.marks == 1
    assert "same number of items" in driver.prompt
    assert "take longer to check" in driver.prompt
    assert "inspection time" not in driver.prompt.casefold()
    assert "inspection time" in " ".join(driver.mark_scheme).casefold()


@pytest.mark.parametrize("quantity", ["0", "1", "2.5", "101"])
def test_standard_unit_cost_rejects_invalid_or_inexact_output(quantity):
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, 270100)
    choice = paper.sections[0].options[0].questions[5]
    contract = choice.authoring_context["selected_response_contract"]
    contract["inputs"]["planned_quantity"] = quantity
    with pytest.raises(ValueError, match="Planned"):
        derive_accounting_choice(contract)


def test_historical_standard_unit_cost_retains_its_choice_domain():
    contract = {
        "version": "accounting-selected-response-v1",
        "subject": "accounting",
        "operation": "planned_standard_production_cost",
        "unit": "GBP",
        "inputs": {
            "previous_unit_cost": "18",
            "planned_unit_cost": "21",
            "planned_total_cost": "63000",
            "unit_price": "34",
        },
    }
    working = derive_accounting_choice(contract)
    assert working.answer == "£21"
    assert working.classification_choices == ("£18", "£21", "£63,000", "£34")


def test_live_q04_derives_both_liquidity_definitions_without_a_draft_key():
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    topics = {topic.id: topic for topic in syllabus.topics}
    selected = set()
    for seed in range(18):
        paper = _LIVE_ADAPTER.build(RULES["paper_1"], syllabus, seed)
        q = next(t.question for t in _tasks(paper, topics) if t.question.number == "04")
        assert q.prompt != "Which ratio measures short-term liquidity?"
        assert q.topic_id == "accounting-8"
        assert q.marks == 1
        assert q.authoring_context["preserve_prompt"] is True
        assert q.authoring_context["selected_response_contract"]["operation"] == (
            "liquidity_ratio_definition"
        )
        public = q.model_dump(
            exclude={"correct_choice", "mark_scheme", "structured_mark_scheme"}
        )
        answer = IndependentSolver().solve(public, []).answer
        assert q.correct_choice is not None
        assert answer == q.choices[q.correct_choice]
        selected.add(answer)
    assert selected == {"Current ratio", "Liquid capital ratio (acid test ratio)"}


@pytest.mark.parametrize("key", ["accounting_source_content", "grouped_level_policy"])
def test_blind_solver_never_receives_accounting_private_credit(key):
    prompts = []

    class Client:
        def generate_json(self, prompt):
            prompts.append(prompt)
            return complete_solver_response(
                {
                    "answer": "Public reasoning",
                    "steps": ["Use public facts."],
                    "mark_points": ["Public reasoning"],
                }
            )

    IndependentSolver(Client()).solve(
        {
            "id": "private-accounting-canary",
            "kind": "explain",
            "marks": 6,
            "assessment_objectives": {"AO1": 6},
            "prompt": "Explain two reasons for using control accounts.",
            "authoring_context": {
                key: {"text": "PRIVATE_CREDIT_CANARY"},
                "source_data": {
                    "credit": "PUBLIC_CREDIT_COLUMN",
                    "nested": [
                        {key: {"text": "NESTED_CREDIT_CANARY"}, "public": "PUBLIC_FACT"}
                    ],
                },
            },
        },
        [],
    )
    assert len(prompts) == 1
    assert "PRIVATE_CREDIT_CANARY" not in prompts[0]
    assert "NESTED_CREDIT_CANARY" not in prompts[0]
    assert "PUBLIC_CREDIT_COLUMN" in prompts[0]
    assert "PUBLIC_FACT" in prompts[0]


@pytest.mark.parametrize(
    "key",
    ["accounting_source_content", "grouped_level_policy", "accounting_marking_policy"],
)
def test_changed_private_credit_policy_is_rejected_before_model_use(key):
    syllabus = load_syllabus(
        Path(__file__).resolve().parents[1]
        / "Resources/accounting/aqa/generator/data/syllabus.json"
    )
    paper = build_paper(RULES["paper_1"], syllabus, 270100)
    task = next(
        task
        for task in _tasks(paper, {topic.id: topic for topic in syllabus.topics})
        if task.question.number == "11"
    )
    candidate = task.question.model_copy(deep=True)
    candidate.authoring_context[key] = "PRIVATE_REPLACEMENT"

    class Client(OfflineAssessmentClient):
        def generate_json(self, _prompt):
            raise AssertionError("changed private marking contract reached the model")

    with pytest.raises(ValueError, match="immutable numeric source contract"):
        _independently_validate_candidate(task, candidate, client=Client())


@pytest.mark.parametrize("adapter", [ADAPTER, _LIVE_ADAPTER], ids=["preview", "live"])
@pytest.mark.parametrize("seed", [123, 26080100])
def test_accounting_series_uses_distinct_choice_questions(adapter, seed):
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    topics = {topic.id: topic for topic in syllabus.topics}
    prompts = set()
    for paper in (1, 2):
        form = adapter.build(RULES[f"paper_{paper}"], syllabus, seed + paper - 1)
        choices = [
            task.question
            for task in _tasks(form, topics)
            if task.question.kind == "multiple_choice"
        ]
        assert len(choices) == 10
        for question in choices:
            prompt = " ".join(question.prompt.casefold().split())
            assert prompt not in prompts
            prompts.add(prompt)
    for index, topic, answer in [
        (1, "accounting-8", "Profit from operations"),
        (2, "accounting-8", "Rate of inventory turnover"),
        (9, "accounting-18", "Objectivity"),
    ]:
        item = choices[index]
        assert item.topic_id == topic
        assert item.marks == 1
        assert item.choices[item.correct_choice] == answer
        assert len(item.choices) == len(set(item.choices)) == 4
        assert (
            printed_mcq_rows([item])[0][1]
            == f"Option {'ABCD'[item.correct_choice]}: {answer}"
        )


def test_original_liquidity_contract_remains_replayable():
    from aqaaccountgen import generator

    contract = generator.accounting_selected_response_contract(
        "paper_two_recall", {"fact": "short_term_liquidity"}
    )
    item = derive_accounting_choice(contract)
    assert item.answer == "Current ratio"
    assert item.paper_one_prompt == "Which ratio measures short-term liquidity?"


def test_missing_recall_prompt_stops_paper_construction(monkeypatch):
    from types import SimpleNamespace

    from aqaaccountgen import generator

    monkeypatch.setattr(
        generator,
        "derive_accounting_choice",
        lambda _: SimpleNamespace(paper_one_prompt=None),
    )
    with pytest.raises(ValueError, match="Missing Accounting recall prompt"):
        generator._paper_two_recall_task("ratios", 1)
