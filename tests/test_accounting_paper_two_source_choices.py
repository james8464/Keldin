"""Source arithmetic owns the two seeded numeric Accounting P2 choices."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from decimal import Decimal
from typing import Any

import pytest

from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _candidate_question,
    _validate_checkpoint_item,
)
from Backend.Core.assessment_package import _extract_items
from Backend.Core.assessment_prompts import demand_item
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.subjects.accounting import BUDGET_PUBLIC_ASSUMPTIONS
from Backend.Core.subjects.accounting_selected_response import (
    accounting_selected_response_contract,
)
from Backend.Core.subjects.selected_response import solve_selected_response
from tests.support.fixtures import OfflineAssessmentClient, required
from tests.test_shared_numeric_integrity import (
    accounting_tasks,
    restore_prior_abc_working,
    restore_prior_scarce_hour_working,
)

PRE_BINDING_BASELINE_SHA256 = (
    # Includes the standalone standards task, variance credits, ABC comparator, revised choices and client-specific decisions.
    "dfb865ab411dc5651a76646f79500c466641853a535db9e2cabadfc5418a09ed"
)


def selected_task(number, seed=270101):
    return next(
        task
        for task in accounting_tasks("paper_2", seed)
        if task.question.number == number
    )


@pytest.mark.parametrize("seed", [17, 270100, 270101])
def test_costing_choice_and_written_item_assess_different_operations(seed):
    tasks = {
        task.question.number: task.question
        for task in accounting_tasks("paper_2", seed)
    }
    choice = tasks["07"]
    calculation = tasks["15.1"]
    written = tasks["15.2"]
    assert "blanket" in choice.prompt.casefold()
    assert "all production cost centres" in choice.choices[choice.correct_choice]
    assert "purchase order" not in " ".join(choice.choices).casefold()
    assert "inspection cost pool" in written.prompt.casefold()
    assert "purchase-order" not in written.prompt.casefold()
    assert "number of batches inspected" in " ".join(written.mark_scheme).casefold()
    assert "inspected" not in calculation.prompt.casefold()
    assert choice.marks == written.marks == 1
    assert choice.assessment_objectives == {"AO1": 1}
    assert written.assessment_objectives == {"AO2": 1}


def restore_prior_costing_demands(question, business):
    """Reverse only the two intentional wording changes for historical digests."""
    match question["rule_id"]:
        case "mcq_7":
            prior_choices = {
                "A single rate used for all production cost centres": "Number of purchase orders",
                "A separate rate for each production cost centre": "Number of employees in sales",
                "A separate rate for each support activity": "Value of finished goods sold",
                "A fixed overhead charge for every product line regardless of activity": "Number of ordinary shareholders",
            }
            assert question["prompt"] == (
                "Which description identifies a blanket production overhead absorption rate?"
            )
            question["prompt"] = (
                "Which cost driver is most suitable for a purchase-order processing cost pool?"
            )
            key = question["correct_choice"]
            label = "ABCD"[key]
            new_credit = f"Option {label}: {question['choices'][key]}."
            question["choices"] = [
                prior_choices[option] for option in question["choices"]
            ]
            old_credit = f"Option {label}: {question['choices'][key]}."
        case "costing_2":
            assert question["prompt"] == (
                f"{business} inspects finished goods one batch at a time before dispatch. "
                "State one suitable cost driver for the inspection cost pool."
            )
            question["prompt"] = (
                f"State one suitable cost driver for {business}'s purchase-order processing cost pool."
            )
            new_credit = (
                "Number of batches inspected. Accept number of batch inspections."
            )
            old_credit = "Number of purchase orders processed."
            if context := question.get("authoring_context"):
                assert context["accounting_source_content"] == [
                    {"role": "indicative", "text": new_credit}
                ]
                assert context["observable_mark_points"] == [new_credit]
                assert context["max_prompt_words"] == 24
                context["accounting_source_content"][0]["text"] = old_credit
                context["observable_mark_points"][0] = old_credit
                context["max_prompt_words"] = 14
        case _:
            return
    assert question["mark_scheme"][0] == new_credit
    assert question["structured_mark_scheme"][0]["text"] == new_credit
    question["mark_scheme"][0] = old_credit
    question["structured_mark_scheme"][0]["text"] = old_credit


class NoModelClient(OfflineAssessmentClient):
    provider = "fixture"
    model = "unused"

    def generate_request(self, request):
        pytest.fail("public numeric choice must not request a model answer or flag")


@pytest.mark.parametrize(
    "number,operation", [("04", "cash_budget_balance"), ("05", "contribution_per_unit")]
)
def test_numeric_choices_are_bound_to_public_facts_not_private_keys(number, operation):
    current = selected_task(number)
    question = current.question
    context = question.authoring_context
    assert context["preserve_prompt"] is context["preserve_mark_scheme"] is True
    assert context["selected_response_contract"]["operation"] == operation
    assert context["source_data"] == context["selected_response_contract"]["inputs"]
    public = question.model_dump(mode="json")
    for key in ["correct_choice", "mark_scheme", "structured_mark_scheme"]:
        public.pop(key)
    result = IndependentSolver(NoModelClient()).solve(public, [])
    assert result.solution_source == "deterministic-candidate-inputs"
    assert result.answer == question.choices[question.correct_choice]
    assert reconcile_solution(result, question.model_dump(mode="json")).passed


@pytest.mark.parametrize("live", [False, True])
def test_accounting_arithmetic_choices_require_transforming_printed_amounts(live):
    tasks = [
        task
        for task in accounting_tasks("paper_2", 270101, live_choice_credit=live)
        if task.question.number in {"04", "05"}
    ]
    assert [task.question.number for task in tasks] == ["04", "05"]
    profile = profile_for("aqa/accounting", "2")
    for task in tasks:
        question = task.question
        assert question.task_operation == "transform"
        assert question.source_dependency == "stem"
        target = build_item_demand_target(demand_item(task), profile)
        assert target.required_cognitive_operations == ["transform", "contextualise"]
        assert target.requires_context and target.requires_data_transformation
        assert target.response_mode == "selected-response"
        assert target.maximum_reasoning_steps == 2


def test_saved_arithmetic_choices_keep_their_original_demand_metadata():
    option = selected_task("04").option.model_dump(mode="json")
    blueprint = {"sections": [{"options": [option]}]}

    def metadata():
        return {
            item["id"].split("@")[0]: (
                item["task_operation"],
                item["source_dependency"],
            )
            for item in _extract_items(
                blueprint, subject="accounting_aqa", paper_number="2"
            )
            if item["id"].startswith(("04@", "05@"))
        }

    assert metadata() == dict.fromkeys(("04", "05"), ("transform", "stem"))
    for question in option["questions"]:
        if question["number"] in {"04", "05"}:
            question.update(task_operation=None, source_dependency=None)
    assert metadata() == dict.fromkeys(("04", "05"), (None, None))


def restore_prior_system_marking(question, source):
    """Restore the three prior credit lines only after verifying their exact replacements."""
    costs = source["costs"]
    salary, software, training, fee, loss = (
        costs[key]
        for key in (
            "annual_bookkeeper_salary",
            "annual_software_cost",
            "initial_training_cost",
            "annual_accountant_fee",
            "estimated_lost_profit",
        )
    )
    replacements = {
        f"AO2: The annual accountant fee of £{fee:,} is common to all three. Compare the annual salary of £{salary:,} with software at £{software:,} annually plus £{training:,} training once (£{software + training:,} in year one).": f"AO2: Compare the annual bookkeeper salary of £{salary:,} with annual software cost of £{software:,}, initial training of £{training:,} and the current accountant fee of £{fee:,}.",
        f"AO2: Link last year's estimated lost profit of £{loss:,} to control weaknesses. Credit justified scenarios, not guaranteed recovery.": f"AO2: Apply the estimated lost profit of £{loss:,} and the stated record, reconciliation and credit-control weaknesses.",
        "AO3: Develop how cloud automation could improve invoicing and bank reconciliation, while training, cyber security, subscription and internet risks may reduce the benefit.": "AO3: Develop how cloud automation could improve invoicing and bank reconciliation at lower annual cost, while training, cyber security, subscription and internet risks may reduce the benefit.",
    }
    context = question.get("authoring_context")
    groups = [question["mark_scheme"], question["structured_mark_scheme"]]
    if context:
        groups.extend(
            [context["accounting_source_content"], context["observable_mark_points"]]
        )
        for key in ("candidate_source", "source_data"):
            assert context[key].pop("cost_basis") == (
                "The annual accountant fee is unchanged under all three options, including any cloud support. "
                "How much lost profit either change could prevent is unknown."
            )
    for group in groups:
        seen = set()
        for i, row in enumerate(group):
            line = row if isinstance(row, str) else row["text"]
            if line in replacements:
                seen.add(line)
                if isinstance(row, str):
                    group[i] = replacements[line]
                else:
                    row["text"] = replacements[line]
        assert seen == replacements.keys()


def restore_prior_shareholder_marking(question, source):
    """Undo only the bonus-issue credit changes for historical snapshots."""
    market = source["market_data"]
    old_movement = (
        f"AO2: Apply the share-price movement from {market['share_price_start']}p to "
        f"{market['share_price_end']}p and what it may indicate about investor confidence."
    )
    replacements = (
        (
            "AO2: Calculate the price earnings ratio:",
            "AO2: Calculate and interpret the price earnings ratio:",
        ),
        (
            "AO2: Calculate dividend yield:",
            "AO2: Calculate and interpret dividend yield:",
        ),
    )

    def restore_lines(items):
        changed = set()
        restored = []
        for item in items:
            line = item if isinstance(item, str) else item["text"]
            if line.startswith("AO3: Explain what the adjusted price movement"):
                changed.add("analysis")
                continue
            if line.startswith("AO2: Adjust the opening price for the bonus issue:"):
                changed.add("application")
                line = old_movement
            for new, old in replacements:
                if line.startswith(new):
                    changed.add(new)
                    line = line.replace(new, old, 1)
            restored.append(line if isinstance(item, str) else {**item, "text": line})
        assert changed == {"analysis", "application", *(new for new, _ in replacements)}
        return restored

    for field in ("mark_scheme", "structured_mark_scheme"):
        question[field] = restore_lines(question[field])
    if "authoring_context" in question:
        context = question["authoring_context"]
        for field in ("accounting_source_content", "observable_mark_points"):
            context[field] = restore_lines(context[field])


def restore_prior_calculation_units(question):
    """Reverse only the verified changes to calculation metadata and wording."""
    if question["rule_id"] in {"mcq_4", "mcq_5"}:
        assert question["task_operation"] == "transform"
        assert question["source_dependency"] == "stem"
        question.update(task_operation=None, source_dependency=None)
        return
    prompt = question["prompt"]
    if question["rule_id"] == "variance_2":
        prior = prompt.replace(
            "The standard labour allowance for the actual output was ",
            "Standard labour is ",
            1,
        ).replace("per hour; actual labour was ", "per hour; actual labour is ", 1)
    elif question["rule_id"] == "costing_3":
        prior = (
            prompt.replace(
                " contribution per unit and uses ", " contribution and uses ", 2
            )
            .replace(
                " scarce labour hours per unit. Product B ",
                " scarce hours per unit; Product B ",
                1,
            )
            .replace(
                " scarce labour hours per unit. Show ",
                " scarce hours per unit. Show ",
                1,
            )
        )
    else:
        return
    assert len(prompt.split()) - len(prior.split()) == 6
    question["prompt"] = prior
    if "authoring_context" in question:
        question["authoring_context"]["max_prompt_words"] -= 6


def restore_prior_special_order_credit(projection, context):
    suffix = " The special order has a positive contribution but needs machine time already reserved for regular customers."
    assert projection["prompt"].endswith(suffix)
    projection["prompt"] = projection["prompt"].removesuffix(suffix)
    if "authoring_context" in projection:
        facts = projection["authoring_context"]
        assert (
            facts["max_prompt_words"]
            == len(projection["prompt"].split()) + len(suffix.split()) + 2
        )
        facts["max_prompt_words"] -= len(suffix.split())
    business = context["candidate_source"]["business"]
    previous = (
        "Contribution includes variable costs but does not by itself identify every relevant fixed or opportunity cost;",
        f"The special order may use capacity that {business} could employ for a more profitable sale, or create an avoidable fixed cost;",
        "A positive contribution therefore does not necessarily mean that accepting the order will produce the best overall profit.",
    )
    current = (
        "Contribution is sales revenue less variable costs. It excludes contribution "
        "forgone from regular sales and any additional fixed cost of taking the order.",
        "The order could displace more profitable regular sales. Alternatively, taking it "
        "could incur a fixed cost that the business would avoid by rejecting it.",
        "If the lost contribution or additional fixed cost exceeds the special order's "
        "contribution, accepting the order would reduce total profit despite its positive contribution.",
    )
    assert tuple(projection["mark_scheme"][:3]) == current
    corrections = dict(zip(current, previous, strict=True))
    projection["mark_scheme"][:3] = previous
    for row in projection["structured_mark_scheme"]:
        row["text"] = corrections.get(row["text"], row["text"])
    if "authoring_context" in projection:
        facts = projection["authoring_context"]
        for row in facts["accounting_source_content"]:
            row["text"] = corrections.get(row["text"], row["text"])
        facts["observable_mark_points"] = [
            corrections.get(line, line) for line in facts["observable_mark_points"]
        ]


def _pre_binding_content_digest():
    def original_projection(question, business, trader_name):
        projection = {
            key: value
            for key, value in question.model_dump(mode="json").items()
            if key != "authoring_context"
        }
        if question.rule_id in {
            "mcq_1",
            "mcq_2",
            "mcq_3",
            "mcq_7",
            "mcq_8",
            "mcq_9",
            "mcq_10",
        }:
            assert projection["source_dependency"] == "none"
            projection["source_dependency"] = None
        if question.rule_id == "costing_1":
            restore_prior_abc_working(projection, question.authoring_context)
        elif question.rule_id == "costing_3":
            restore_prior_scarce_hour_working(projection, question.authoring_context)
        elif question.rule_id == "limitation":
            restore_prior_special_order_credit(projection, question.authoring_context)
        restore_prior_costing_demands(projection, business)
        restore_prior_calculation_units(projection)
        # The later equal-priority fix intentionally changes one scheme sentence.
        # Reverse only that exact delta when checking the earlier binding's RNG
        # and content baseline; dedicated tie tests require the corrected text.
        corrected = (
            "Ranking: Equal priority because both products earn the same contribution "
            "per scarce hour; this criterion alone does not favour either product."
        )
        old = "Ranking: Equal priority should be produced first because it has the higher contribution per scarce hour."
        projection["mark_scheme"] = [
            line.replace(corrected, old) for line in projection["mark_scheme"]
        ]
        for point in projection["structured_mark_scheme"]:
            point["text"] = point["text"].replace(corrected, old)
        # The budget repair adds public givens without changing the seeded data.
        # Remove only that declared addition for this historical content check;
        # dedicated premise tests require its current printed and public forms.
        if question.rule_id == "budget":
            assert question.authoring_context["independent_solver_instructions"] == [
                BUDGET_PUBLIC_ASSUMPTIONS
            ]
            assert projection["prompt"].count(BUDGET_PUBLIC_ASSUMPTIONS) == 1
            projection["prompt"] = projection["prompt"].replace(
                " " + BUDGET_PUBLIC_ASSUMPTIONS, "", 1
            )
        if question.rule_id == "decision_1":
            restore_prior_system_marking(
                projection, question.authoring_context["candidate_source"]
            )
        if question.rule_id == "decision_2":
            restore_prior_shareholder_marking(
                projection, question.authoring_context["candidate_source"]
            )
            # Restore only the old entity name for the historical content check.
            company = question.authoring_context["candidate_source"]["business"]
            prefix = "Advise the investor whether the shares in "
            assert projection["prompt"].startswith(f"{prefix}{company} should ")
            projection["prompt"] = projection["prompt"].replace(
                f"{prefix}{company} should ", f"{prefix}{trader_name} should ", 1
            )
        return projection

    rows = []
    for seed in [*range(100), 270100, 270101]:
        tasks = accounting_tasks("paper_2", seed)
        trader = next(task.question for task in tasks if task.question.number == "16")
        trader_name = trader.authoring_context["candidate_source"]["business"]
        rows.append(
            [
                seed,
                [
                    original_projection(task.question, task.option.title, trader_name)
                    for task in tasks
                ],
            ]
        )
    return hashlib.sha256(
        json.dumps(
            rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def test_all_question_content_and_rng_match_pre_binding_baseline():
    assert _pre_binding_content_digest() == PRE_BINDING_BASELINE_SHA256


@pytest.mark.parametrize(
    "number", ["11", "12.1", "13", "14.2", "15.1", "15.3", "15.4", "17"]
)
def test_baseline_projection_still_detects_unrelated_content_changes(
    monkeypatch, number
):
    original_tasks = accounting_tasks

    def changed_tasks(paper, seed):
        tasks = original_tasks(paper, seed)
        if seed == 270100:
            question = next(
                task.question for task in tasks if task.question.number == number
            )
            question.prompt += " An unrelated content change."
        return tasks

    monkeypatch.setattr(__name__ + ".accounting_tasks", changed_tasks)
    assert _pre_binding_content_digest() != PRE_BINDING_BASELINE_SHA256


@pytest.mark.parametrize("number", ["04", "05"])
def test_writer_cannot_replace_verified_numbers_options_or_key(number):
    current = selected_task(number)
    original = current.question
    candidate = _candidate_question(
        current,
        {
            "prompt": "Forged price £900 and variable cost £1; select an invented answer.",
            "choices": ["£30", "£40", "£50", "£55"],
            "correct_choice": 3,
            "mark_scheme": [
                {"text": "Forged answer", "marks": 1, "assessment_objective": "AO1"}
            ],
            "has_single_valid_choice": False,
        },
        client=NoModelClient(),
        policy=GenerationPolicy(),
    )
    assert candidate.prompt == original.prompt
    assert candidate.choices == original.choices
    assert candidate.correct_choice == original.correct_choice
    assert candidate.mark_scheme == original.mark_scheme
    _validate_checkpoint_item(current, candidate)
    solution = IndependentSolver(NoModelClient()).solve(
        candidate.model_dump(mode="json"), []
    )
    assert reconcile_solution(solution, candidate.model_dump(mode="json")).passed
    for update in [
        {"choices": ["forged"] * 4},
        {"correct_choice": (original.correct_choice + 1) % 4},
    ]:
        with pytest.raises(
            ValueError, match=r"source-owned choices or key|unique choices"
        ):
            _validate_checkpoint_item(current, candidate.model_copy(update=update))


@pytest.mark.parametrize("seed", range(20))
def test_new_source_operations_match_independent_decimal_working(seed):
    for number in ["04", "05"]:
        question = selected_task(number, seed).question
        facts = {
            name: Decimal(value)
            for name, value in question.authoring_context["source_data"].items()
        }
        expected = (
            facts["opening_balance"] + facts["receipts"] - facts["payments"]
            if number == "04"
            else facts["selling_price"] - facts["variable_cost"]
        )
        assert (
            required(solve_selected_response(question.model_dump(mode="json")))[
                "answer"
            ]
            == f"£{expected:,.0f}"
        )


def test_contribution_excludes_allocated_fixed_cost_and_no_private_override_exists():
    public: dict[str, Any] = {
        "kind": "multiple_choice",
        "marks": 1,
        "choices": ["£35", "£30", "£55", "£45"],
        "authoring_context": {
            "selected_response_contract": accounting_selected_response_contract(
                "contribution_per_unit",
                {
                    "selling_price": "45",
                    "variable_cost": "10",
                    "allocated_fixed_cost": "5",
                },
            )
        },
    }
    assert required(solve_selected_response(public))["answer"] == "£35"
    malformed = deepcopy(public)
    malformed["choices"][0] = "£40"
    with pytest.raises(ValueError, match="exactly one derived answer"):
        solve_selected_response(malformed)
    malformed = deepcopy(public)
    malformed["authoring_context"]["selected_response_contract"]["inputs"][
        "private_answer"
    ] = "30"
    with pytest.raises(ValueError, match="unexpected public inputs"):
        solve_selected_response(malformed)


def test_only_explicit_public_fact_mcqs_are_frozen():
    questions = [
        task.question
        for task in accounting_tasks("paper_2", 270101)
        if task.question.kind == "multiple_choice"
    ]
    assert [
        question.number
        for question in questions
        if "selected_response_contract" in question.authoring_context
    ] == ["04", "05", "06"]


@pytest.mark.parametrize("number", ["04", "05"])
def test_wrong_private_key_cannot_replace_derived_truth(number):
    question = selected_task(number).question
    item = question.model_dump(mode="json")
    item["correct_choice"] = (question.correct_choice + 1) % 4
    solution = IndependentSolver(NoModelClient()).solve(item, [])
    assert solution.answer == question.choices[question.correct_choice]
    assert not reconcile_solution(solution, item).passed


def test_cash_overdraft_and_changed_fixed_allocation_keep_public_arithmetic():
    contract = accounting_selected_response_contract(
        "cash_budget_balance",
        {"opening_balance": "1000", "receipts": "2000", "payments": "4000"},
    )
    item = {
        "kind": "multiple_choice",
        "marks": 1,
        "choices": ["-£1,000", "-£2,000", "£3,000", "£7,000"],
        "authoring_context": {"selected_response_contract": contract},
    }
    assert required(solve_selected_response(item))["answer"] == "-£1,000"
    question = selected_task("05").question.model_dump(mode="json")
    before = required(solve_selected_response(question))["answer"]
    inputs = question["authoring_context"]["selected_response_contract"]["inputs"]
    contribution = int(inputs["selling_price"]) - int(inputs["variable_cost"])
    old_profit = contribution - int(inputs["allocated_fixed_cost"])
    inputs["allocated_fixed_cost"] = "9000"
    question["prompt"] = question["prompt"].replace("£5 per unit", "£9,000 per unit")
    with pytest.raises(ValueError, match="distractors"):
        solve_selected_response(question)
    # The profit distractor changes with the fixed allocation. Contribution does not.
    choices = question["choices"]
    choices[choices.index(f"£{old_profit}")] = f"-£{9000 - contribution:,}"
    assert required(solve_selected_response(question))["answer"] == before
