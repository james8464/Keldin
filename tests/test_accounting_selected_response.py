"""Closed Accounting choices are derived from public multi-step cases."""

from copy import deepcopy
from typing import Any

import pytest

from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _candidate_question,
    _independently_validate_candidate,
)
from Backend.Core.assessment_prompts import demand_item
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.subjects import accounting_selected_response
from Backend.Core.subjects.selected_response import solve_selected_response
from tests.support.fixtures import OfflineAssessmentClient, RequestOnlyClient, required
from tests.test_shared_numeric_integrity import accounting_tasks


@pytest.mark.parametrize(
    ("transaction", "answer"),
    [
        ("credit_purchase", "Purchases journal"),
        ("credit_sale", "Sales journal"),
        ("return_to_supplier", "Purchases returns journal"),
        ("return_from_customer", "Sales returns journal"),
    ],
)
def test_prime_entry_choice_binds_the_printed_transaction_to_the_derived_key(
    transaction, answer
):
    contract = accounting_selected_response.accounting_selected_response_contract(
        "prime_entry_book", {"transaction": transaction}
    )
    prompt = accounting_selected_response.prime_entry_prompt(contract)
    item: dict[str, Any] = {
        "kind": "multiple_choice",
        "marks": 1,
        "prompt": prompt,
        "choices": [
            "Sales journal",
            "Purchases returns journal",
            "Sales returns journal",
            "Purchases journal",
        ],
        "authoring_context": {"selected_response_contract": contract},
    }
    assert required(solve_selected_response(item))["answer"] == answer
    assert len(required(solve_selected_response(item))["steps"]) >= 2
    with pytest.raises(ValueError, match="visible wording"):
        solve_selected_response(
            item | {"prompt": "Where is the cash receipt recorded?"}
        )
    with pytest.raises(ValueError, match="classification domain"):
        solve_selected_response(item | {"choices": [*item["choices"][:3], "Cash book"]})
    invalid = contract | {"inputs": {"transaction": transaction, "amount": "18"}}
    with pytest.raises(ValueError):
        accounting_selected_response.derive_accounting_choice(invalid)


@pytest.mark.parametrize("number", ["06", "07", "08", "09"])
def test_four_paper_one_choices_have_source_owned_multi_step_contracts(number):
    task = next(
        task
        for task in accounting_tasks("paper_1", 270100)
        if task.question.number == number
    )
    question = task.question
    context = question.authoring_context
    contract = context["selected_response_contract"]
    assert contract["version"] == "accounting-selected-response-v1"
    assert context["preserve_prompt"] is True
    assert context["source_data"] == contract["inputs"]
    public_item = question.model_dump(mode="json")
    # Neither a private key nor a worked scheme is needed by the arithmetic route.
    public_item.pop("correct_choice")
    public_item.pop("mark_scheme")
    public_item.pop("structured_mark_scheme")
    solved = solve_selected_response(public_item)
    assert solved is not None
    assert question.correct_choice is not None
    assert solved["answer"] == question.choices[question.correct_choice]
    assert len(solved["steps"]) >= 2
    canonical = IndependentSolver().solve(public_item, [])
    assert canonical.solution_source == "deterministic-candidate-inputs"
    assert canonical.answer == solved["answer"]


@pytest.mark.parametrize(
    ("treatment", "answer"),
    [
        ("include", "Current ratio"),
        ("exclude", "Liquid capital ratio (acid test ratio)"),
    ],
)
def test_liquidity_ratio_is_independently_selected_from_the_printed_definition(
    treatment, answer
):
    public_contract = (
        accounting_selected_response.accounting_selected_response_contract(
            "liquidity_ratio_definition", {"inventory_treatment": treatment}
        )
    )
    working = accounting_selected_response.derive_accounting_choice(public_contract)
    item: dict[str, Any] = {
        "kind": "multiple_choice",
        "marks": 1,
        "prompt": working.paper_one_prompt,
        "choices": [
            "Capital gearing",
            "Liquid capital ratio (acid test ratio)",
            "Gross profit margin",
            "Current ratio",
        ],
        "authoring_context": {"selected_response_contract": public_contract},
    }
    assert IndependentSolver().solve(item, []).answer == answer
    with pytest.raises(ValueError, match="visible wording"):
        solve_selected_response(item | {"prompt": "How profitable is the business?"})
    with pytest.raises(ValueError, match="classification domain"):
        solve_selected_response(
            item | {"choices": [*item["choices"][:3], "Interest cover"]}
        )
    with pytest.raises(ValueError, match="inventory treatment"):
        accounting_selected_response.derive_accounting_choice(
            public_contract | {"inputs": {"inventory_treatment": "sometimes"}}
        )


@pytest.mark.parametrize("number", ["06", "07", "08", "09"])
def test_writer_cannot_replace_accounting_source_choices_or_key(number):
    task = next(
        task
        for task in accounting_tasks("paper_1", 270100)
        if task.question.number == number
    )
    original = task.question

    class Client(OfflineAssessmentClient):
        provider = "test"
        model = "fixture"

    candidate = _candidate_question(
        task,
        {"prompt": original.prompt, "choices": ["forged"] * 4, "correct_choice": 3},
        client=Client(),
        policy=GenerationPolicy(),
    )
    assert candidate.prompt == original.prompt
    assert candidate.choices == original.choices
    assert candidate.correct_choice == original.correct_choice


PUBLIC_CASES = [
    (
        "carriage_gross_profit",
        "GBP",
        {
            "revenue": "240000",
            "opening_inventory": "18000",
            "purchases": "146000",
            "purchase_returns": "4000",
            "carriage_inwards": "3000",
            "carriage_outwards": "5000",
            "closing_inventory": "22000",
        },
        ["£99,000", "£102,000", "£94,000", "£95,000"],
        "£99,000",
    ),
    (
        "sale_or_return_gross_profit",
        "GBP",
        {
            "revenue": "240000",
            "opening_inventory": "18000",
            "purchases": "146000",
            "closing_inventory_excluding_return": "22000",
            "sale_or_return_selling_price": "12000",
            "markup_percent_on_cost": "20",
        },
        ["£98,000", "£96,000", "£86,000", "£108,000"],
        "£96,000",
    ),
    (
        "credit_sale_correction",
        "entry_pair",
        {"credit_sale": "7500"},
        [
            "Debit cash £7,500; credit trade receivables £7,500",
            "Debit trade receivables £7,500; credit cash £7,500",
            "Debit trade receivables £7,500; credit sales £7,500",
            "Debit sales £7,500; credit trade receivables £7,500",
        ],
        "Debit trade receivables £7,500; credit cash £7,500",
    ),
    (
        "net_share_premium",
        "GBP",
        {
            "shares_issued": "80000",
            "nominal_value_pence": "50",
            "issue_price_pence": "175",
            "issue_costs": "2500",
        },
        ["£100,000", "£97,500", "£137,500", "£40,000"],
        "£97,500",
    ),
]


def item_for(case):
    operation, unit, inputs, choices, _ = case
    contract = {
        "version": "accounting-selected-response-v1",
        "subject": "accounting",
        "operation": operation,
        "inputs": dict(inputs),
        "unit": unit,
    }
    return {
        "kind": "multiple_choice",
        "marks": 1,
        "subject": "accounting_aqa",
        "choices": list(choices),
        "prompt": accounting_selected_response.derive_accounting_choice(
            contract
        ).paper_one_prompt,
        "authoring_context": {"selected_response_contract": contract},
    }


@pytest.mark.parametrize(
    ("paper", "number", "maximum"),
    [
        ("1", "02", 2),
        ("1", "06", 3),
        ("1", "07", 4),
        ("1", "08", 2),
        ("1", "09", 3),
        ("2", "04", 2),
        ("2", "05", 2),
        ("2", "06", 2),
    ],
)
def test_source_owned_choices_keep_tight_demand_bounds(paper, number, maximum):
    task = next(
        task
        for task in accounting_tasks(f"paper_{paper}", 26080100)
        if task.question.number == number
    )
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/accounting", paper)
    )
    assert target.demand_band == "low"
    assert target.minimum_reasoning_steps == 1
    assert target.maximum_reasoning_steps == maximum
    assert target.response_mode == "selected-response"


def test_changed_printed_case_cannot_reuse_the_scoped_demand_budget():
    task = next(
        task
        for task in accounting_tasks("paper_1", 26080100)
        if task.question.number == "06"
    )
    raw: dict[str, Any] = demand_item(task)
    assert "£230,000" in raw["prompt"]
    raw["prompt"] = raw["prompt"].replace("£230,000", "£220,000")
    with pytest.raises(ValueError, match="visible wording"):
        build_item_demand_target(raw, profile_for("aqa/accounting", "1"))
    with pytest.raises(ValueError, match="visible wording"):
        solve_selected_response(raw)


@pytest.mark.parametrize("case", PUBLIC_CASES)
def test_public_fixtures_recompute_without_an_answer_key(case):
    result = solve_selected_response(item_for(case))
    assert result is not None
    assert result["answer"] == case[-1]
    assert result["mark_points"] == [case[-1]]


def test_accounting_distractor_rejects_exponent_without_formatting_it(monkeypatch):
    item = item_for(PUBLIC_CASES[0])
    item["choices"][1] = "£1e10000"
    original = accounting_selected_response.pounds

    def guarded_formatter(value):
        assert value.adjusted() < 100, "compact exponent reached currency formatter"
        return original(value)

    monkeypatch.setattr(accounting_selected_response, "pounds", guarded_formatter)
    with pytest.raises(ValueError, match="unsupported currency format"):
        solve_selected_response(item)


@pytest.mark.parametrize("choice", ["£01", "£1000", "-£0", "£1.00", "£١", "£1,00"])
def test_accounting_distractors_require_canonical_currency(choice):
    item = item_for(PUBLIC_CASES[0])
    item["choices"][1] = choice
    with pytest.raises(ValueError, match="unsupported currency format"):
        solve_selected_response(item)


def test_accounting_distractors_accept_zero_and_negative_grouped_pounds():
    operation, unit, inputs, _, _ = PUBLIC_CASES[0]
    inputs = inputs | {"revenue": "144000", "carriage_outwards": "3000"}
    choices = ["£3,000", "£0", "-£1,000", "£6,000"]
    item = item_for((operation, unit, inputs, choices, "£3,000"))
    assert required(solve_selected_response(item))["answer"] == "£3,000"


@pytest.mark.parametrize(
    ("paper", "number"),
    [("1", "06"), ("1", "07"), ("1", "09"), ("2", "04"), ("2", "05")],
)
def test_monetary_distractors_must_follow_from_the_printed_amounts(paper, number):
    question = next(
        task.question
        for task in accounting_tasks(
            f"paper_{paper}", 26080100, live_choice_credit=True
        )
        if task.question.number == number
    )
    item = question.model_dump(
        mode="json", exclude={"correct_choice", "mark_scheme", "structured_mark_scheme"}
    )
    assert question.correct_choice is not None
    answer = question.choices[question.correct_choice]
    item["choices"].reverse()
    assert required(solve_selected_response(item))["answer"] == answer
    for index, choice in enumerate(item["choices"]):
        if choice == answer:
            continue
        changed = item["choices"].copy()
        changed[index] = "£7"
        with pytest.raises(ValueError, match="distractors"):
            solve_selected_response(item | {"choices": changed})


@pytest.mark.parametrize(
    "mutation",
    [
        "bool",
        "nonfinite",
        "extra_input",
        "missing_input",
        "wrong_unit",
        "extra_field",
        "wrong_subject",
        "unknown_operation",
        "duplicate_choice",
        "missing_answer",
    ],
)
def test_invalid_public_contracts_fail_closed(mutation):
    item = item_for(PUBLIC_CASES[0])
    contract = item["authoring_context"]["selected_response_contract"]
    if mutation == "bool":
        contract["inputs"]["revenue"] = True
    elif mutation == "nonfinite":
        contract["inputs"]["revenue"] = "NaN"
    elif mutation == "extra_input":
        contract["inputs"]["private_answer"] = "99000"
    elif mutation == "missing_input":
        del contract["inputs"]["revenue"]
    elif mutation == "wrong_unit":
        contract["unit"] = "GBPm"
    elif mutation == "extra_field":
        contract["answer"] = "£99,000"
    elif mutation == "wrong_subject":
        item["subject"] = "economics_aqa"
    elif mutation == "unknown_operation":
        contract["operation"] = "model_answer"
    elif mutation == "duplicate_choice":
        item["choices"][1] = item["choices"][0]
    else:
        item["choices"][0] = "£101,000"
    with pytest.raises(ValueError):
        solve_selected_response(item)


def test_generic_selected_response_contracts_are_not_reclassified_as_accounting():
    item = item_for(PUBLIC_CASES[0])
    item["authoring_context"]["selected_response_contract"] = {
        "version": "selected-response-v1",
        "operation": "index_percentage_increase",
        "inputs": {"base": "100", "rate_percent": "10"},
        "rows": [],
        "unit": "index",
        "decimal_places": 1,
    }
    item["choices"] = ["110.0", "100.0", "90.0", "10.0"]
    assert required(solve_selected_response(deepcopy(item)))["answer"] == "110.0"


@pytest.mark.parametrize("number", ["06", "07", "08", "09"])
def test_public_choice_solver_does_not_consult_private_marking_or_request_a_model(
    number,
):
    task = next(
        task
        for task in accounting_tasks("paper_1", 270100)
        if task.question.number == number
    )
    item = task.question.model_dump(mode="json")
    expected = item["choices"][item["correct_choice"]]
    item["correct_choice"] = (item["correct_choice"] + 1) % 4
    item["mark_scheme"] = ["PRIVATE_MARKING_CANARY"]
    item["structured_mark_scheme"] = []

    class Client:
        def generate_json(self, _prompt):
            raise AssertionError(
                "closed public arithmetic must not request a model answer"
            )

    solution = IndependentSolver(Client()).solve(item, [])
    assert solution.answer == expected
    assert not reconcile_solution(solution, item).passed
    assert "PRIVATE_MARKING_CANARY" not in str(solution.model_dump())


def test_changed_public_choice_contract_is_rejected_before_solving():
    task = next(
        task
        for task in accounting_tasks("paper_1", 270100)
        if task.question.number == "09"
    )
    candidate = task.question.model_copy(deep=True)
    candidate.authoring_context["selected_response_contract"]["operation"] = (
        "carriage_gross_profit"
    )

    class Client(OfflineAssessmentClient):
        def generate_json(self, _prompt):
            raise AssertionError("mutated public operation reached a model")

    with pytest.raises(ValueError, match="immutable numeric source contract"):
        _independently_validate_candidate(task, candidate, client=Client())


def test_choice_construction_varies_without_changing_later_case_arithmetic():
    generated = [
        accounting_tasks("paper_1", seed) for seed in (270100, 270101, 17, 0, -1)
    ]
    for number in ("06", "07", "08", "09"):
        questions = [
            next(task.question for task in tasks if task.question.number == number)
            for tasks in generated
        ]
        assert len({question.prompt for question in questions}) == len(questions)
        for question in questions:
            assert (
                required(solve_selected_response(question.model_dump(mode="json")))[
                    "answer"
                ]
                == question.choices[question.correct_choice]
            )


def _credit_sale_task():
    from dataclasses import replace

    from Backend.Core.exam_blueprints import MarkSchemePoint

    draft = accounting_tasks("paper_1", 26080100)[0]
    contract = accounting_selected_response.accounting_selected_response_contract(
        "prime_entry_book", {"transaction": "credit_sale"}
    )
    question = draft.question.model_copy(
        update={
            "prompt": accounting_selected_response.prime_entry_prompt(contract),
            "choices": [
                "Sales returns journal",
                "Purchases journal",
                "Sales journal",
                "Purchases returns journal",
            ],
            "correct_choice": 2,
            "mark_scheme": ["Sales journal"],
            "structured_mark_scheme": [
                MarkSchemePoint(
                    text="Sales journal",
                    marks=1,
                    credit_type="answer",
                    assessment_objective="AO1",
                )
            ],
            "authoring_context": {
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "selected_response_contract": contract,
            },
        }
    )
    return replace(draft, question=question)


@pytest.mark.parametrize(
    ("verdict", "issue", "approved"),
    [
        ("sound", "", True),
        ("defect", "", False),
        ("defect", "Unclear point of view", False),
    ],
)
def test_compact_prime_entry_editor_checks_the_printed_question_against_the_blind_solution(
    verdict, issue, approved
):
    from Backend.Core.ai_assessment import _checkpointed_review

    task = _credit_sale_task()
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    calls = []

    class Client(OfflineAssessmentClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            calls.append(prompt)
            assert question.prompt in prompt
            assert all(
                f"{label}. {option}" in prompt
                for label, option in zip("ABCD", question.choices, strict=True)
            )
            assert "correct_choice" not in prompt
            assert f"Verified answer: {solution.answer}" in prompt
            return {"verdict": verdict, "issue": issue}

    result = _checkpointed_review(
        task, question, Client(), "accounting", solution, None
    )
    assert result.approved is approved
    expected_issue = issue or "The editor reported a defect without explaining it."
    assert result.issues == ([] if approved else [expected_issue])
    assert len(calls) == 1


@pytest.mark.parametrize(
    "paper,seed,number,answer,distractor,reason",
    [
        (
            "paper_1",
            26080100,
            "08",
            "Debit trade receivables £23,500; credit cash £23,500",
            "Debit trade receivables £23,500; credit sales £23,500",
            "sales credit is already correct",
        ),
        (
            "paper_2",
            26080101,
            "02",
            "Profit from operations",
            "Profit after finance costs but before tax",
            "before finance costs",
        ),
    ],
    ids=["credit-sale-correction", "return-on-capital-employed"],
)
def test_accounting_editor_checks_working_and_can_still_veto_the_choice(
    paper, seed, number, answer, distractor, reason
):
    from Backend.Core.ai_assessment import _checkpointed_review

    task = next(
        task
        for task in accounting_tasks(paper, seed, live_choice_credit=True)
        if task.question.number == number
    )
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    assert solution.answer == answer
    wrong = question.model_copy(
        update={"correct_choice": question.choices.index(distractor)}
    )
    assert not reconcile_solution(solution, wrong).passed
    working = "\n".join(solution.steps)
    assert reason in working
    if paper == "paper_1":
        assert "sales adjustment is £0" in working
        assert "£47,000" in working
    assert answer.casefold() not in working.casefold()
    issue = "The question has two plausible choices."

    class Editor(OfflineAssessmentClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert question.prompt in prompt
            assert "one-mark calculation" not in prompt
            assert f"Verified answer: {answer}" in prompt
            assert f"Working to check:\n{working}" in prompt
            return {"verdict": "defect", "issue": issue}

    review = _checkpointed_review(
        task, question, Editor(), "accounting", solution, None
    )
    assert not review.approved
    assert review.issues == [issue]


@pytest.mark.parametrize("number", ["01", "02", "03", "07", "08", "09", "10"])
def test_paper_two_recall_has_no_source_dependency(number):
    task = next(
        task
        for task in accounting_tasks("paper_2", 26080101, live_choice_credit=True)
        if task.question.number == number
    )
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/accounting", "2")
    )
    assert target.required_cognitive_operations == ["retrieve"]
    assert target.minimum_reasoning_steps == 1
    assert target.maximum_reasoning_steps == 2


@pytest.mark.parametrize("number", ["04", "05"])
def test_paper_two_choice_demand_review_audits_verified_working(number):
    from Backend.Core.ai_assessment import _difficulty_candidate
    from Backend.Core.model_review import require_difficulty_review

    task = next(
        task
        for task in accounting_tasks("paper_2", 26091801, live_choice_credit=True)
        if task.question.number == number
    )
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )

    class Client:
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert question.prompt in prompt
            assert "Verified working:" in prompt
            assert all(step in prompt for step in solution.steps)
            return {"verdict": "pass", "failed_checks": []}

    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/accounting", "2")
    )
    result = require_difficulty_review(
        Client(),
        item_id=task.id,
        subject="AQA A-level Accounting",
        target=target,
        candidate=_difficulty_candidate(task, question),
        specification={},
        canonical_solution=solution,
    )
    assert result.approved
    assert result.reasoning_steps == 2
    assert result.estimated_minutes == 1.5


def test_compact_prime_entry_workload_binds_reference_review_to_public_transaction():
    from Backend.Core.ai_assessment import _difficulty_candidate
    from Backend.Core.model_review import (
        require_difficulty_review,
        validate_saved_difficulty_evidence,
    )

    task = _credit_sale_task()
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    candidate = _difficulty_candidate(task, question)
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/accounting", "1")
    )

    class Client:
        compact_local_ollama = True

        def __init__(self):
            self.verdict = {"verdict": "pass", "failed_checks": []}

        def generate_json(self, prompt):
            assert question.prompt in prompt
            assert "1.12–1.88 minutes" in prompt
            return self.verdict

    client = Client()

    def run(projection):
        return require_difficulty_review(
            client,
            item_id=task.id,
            subject="AQA A-level Accounting",
            target=target,
            candidate=projection,
            specification={},
            canonical_solution=solution,
        )

    result = run(candidate)
    assert result.reasoning_steps == 2
    assert result.estimated_minutes == 1.5
    assert result.public_task_operation_evidence.verified_operations == [
        "contextualise",
        "retrieve",
    ]
    validate_saved_difficulty_evidence(
        result.model_dump(), target, item_id=task.id, candidate=candidate
    )
    modified = _difficulty_candidate(
        task,
        question.model_copy(update={"prompt": "Which option is a type of journal?"}),
    )
    with pytest.raises(ValueError, match="printed task"):
        run(modified)
    client.verdict = {"verdict": "pass", "failed_checks": ["context"]}
    with pytest.raises(ValueError, match="context"):
        run(candidate)


def test_live_margin_formula_is_verified_from_printed_options():
    task = accounting_tasks("paper_1", 26080100, live_choice_credit=True)[1]
    question = task.question
    public = question.model_dump(
        exclude={"correct_choice", "mark_scheme", "structured_mark_scheme"}
    )
    solved = solve_selected_response(public)
    assert solved is not None
    assert solved["answer"] == "Gross profit ÷ revenue × 100"
    assert question.choices[question.correct_choice] == solved["answer"]
    assert len(solved["steps"]) == 1
    assert question.authoring_context["preserve_prompt"] is True
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/accounting", "1")
    )
    assert target.required_cognitive_operations == ["retrieve"]
    assert not target.requires_context
    with pytest.raises(ValueError, match="visible wording"):
        solve_selected_response(
            public | {"prompt": "Which formula measures return on capital?"}
        )
    changed = [
        "Operating profit ÷ revenue × 100" if option == solved["answer"] else option
        for option in question.choices
    ]
    with pytest.raises(ValueError, match="classification domain"):
        solve_selected_response(public | {"choices": changed})


@pytest.mark.parametrize(
    "verdict, issue",
    [("sound", ""), ("defect", "The amounts cannot be attributed to distinct periods")],
)
def test_cash_budget_uses_printed_operands_for_calculation_editorial_review(
    verdict, issue
):
    from Backend.Core.ai_assessment import _checkpointed_review

    task = accounting_tasks("paper_2", 26080101)[3]
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    observed = []

    class Client(OfflineAssessmentClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            observed.append(prompt)
            assert question.prompt in prompt
            assert "Option " not in prompt
            assert f"{'ABCD'[question.correct_choice]}. {solution.answer}" in prompt
            assert f"Verified answer: {solution.answer}" in prompt
            return {"verdict": verdict, "issue": issue}

    reviewed = _checkpointed_review(
        task, question, Client(), "accounting", solution, None
    )
    assert reviewed.approved is (verdict == "sound")
    assert reviewed.issues == ([issue] if issue else [])
    assert len(observed) == 1
    altered = question.model_copy(
        update={"prompt": question.prompt.replace("receipts", "refunds", 1)}
    )
    from Backend.Core.subjects.accounting_selected_response import (
        verify_accounting_choice_printed_inputs,
    )

    with pytest.raises(ValueError, match="visible wording"):
        verify_accounting_choice_printed_inputs(
            altered.authoring_context["selected_response_contract"], altered.prompt
        )
    assert (
        required(solve_selected_response(altered.model_dump()))["answer"]
        == solution.answer
    )
    assert "verified_scope" not in required(
        solve_selected_response(altered.model_dump())
    )


@pytest.mark.parametrize(
    "paper,number,steps",
    [
        ("1", "03", 1),
        ("1", "04", 2),
        ("1", "05", 1),
        ("1", "06", 3),
        ("1", "07", 4),
        ("1", "08", 2),
        ("1", "09", 3),
        ("1", "10", 1),
        ("1", "11", 4),
        ("1", "12", 7),
        ("1", "13.1", 3),
        ("1", "13.2", 3),
        ("1", "14.1", 8),
        ("2", "04", 2),
        ("2", "05", 2),
        ("2", "06", 2),
        ("2", "10", 1),
        ("2", "11", 2),
        ("2", "12.1", 6),
        ("2", "12.2", 2),
        ("2", "13", 4),
        ("2", "14.1", 4),
        ("2", "14.2", 8),
    ],
)
def test_compact_accounting_workload_keeps_reference_target_and_binds_saved_evidence(
    paper, number, steps
):
    from Backend.Core.ai_assessment import _difficulty_candidate
    from Backend.Core.model_review import (
        require_difficulty_review,
        validate_saved_difficulty_evidence,
    )

    task = next(
        task
        for task in accounting_tasks(
            f"paper_{paper}", 26080100, live_choice_credit=True
        )
        if task.question.number == number
    )
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/accounting", paper)
    )
    projection = _difficulty_candidate(task, question)

    class Client:
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert question.prompt in prompt
            if question.kind == "multiple_choice":
                assert "Choose one answer for each multiple-choice question." in prompt
            elif paper == "1":
                assert f"{question.marks}-mark" in prompt
            if question.rule_id == "statement_extract":
                from aqaaccountgen.case_data import NonCurrentAssetCase

                case = NonCurrentAssetCase.from_chart_values(
                    task.option.title, task.option.chart_values
                )
                assert all(line in prompt for line in case.candidate_context())
                assert "verified_answers" not in prompt
                assert len(prompt) < 2000

            if question.rule_id == "mcq_10" or (
                paper == "2" and number in {"04", "05"}
            ):
                assert "90 seconds" in prompt
            else:
                assert (
                    f"{target.expected_minutes_min:g}–{target.expected_minutes_max:g}"
                    in prompt
                )
            return {"verdict": "pass", "failed_checks": []}

    result = require_difficulty_review(
        Client(),
        item_id=task.id,
        subject="AQA A-level Accounting",
        target=target,
        candidate=projection,
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == steps
    assert result.estimated_minutes == question.marks * 1.5
    assert set(target.required_cognitive_operations) <= set(
        required(result.public_task_operation_evidence).verified_operations
    )
    validate_saved_difficulty_evidence(
        result.model_dump(), target, item_id=task.id, candidate=projection
    )
    if question.rule_id in {
        "statement_extract",
        "company_statement",
        "ledger_calculation",
        "accounting_concept",
    }:
        from Backend.Core.assessment_package import (
            _export_difficulty_candidate_projection,
        )

        raw = question.model_dump(mode="json")
        parent = task.option.model_dump(mode="json")

        def exported_projection():
            return _export_difficulty_candidate_projection(
                raw=raw,
                parent=parent,
                item={"difficulty_evidence": result.model_dump()},
                subject="accounting_aqa",
                paper_number=paper,
                path=task.id,
            )

        validate_saved_difficulty_evidence(
            result.model_dump(),
            target,
            item_id=task.id,
            candidate=exported_projection(),
        )
        parent["chart_values"][-1] += 100
        with pytest.raises(ValueError, match=r"printed.*differ"):
            validate_saved_difficulty_evidence(
                result.model_dump(),
                target,
                item_id=task.id,
                candidate=exported_projection(),
            )


@pytest.mark.parametrize(
    "verdict,issue",
    [("sound", ""), ("sound", "The marking omits the benefit to investors.")],
)
def test_fixed_short_explanation_review_sees_all_linked_mark_points(verdict, issue):
    import json

    from Backend.Core.ai_assessment import _checkpointed_review
    from Backend.Core.independent_solver import CanonicalSolution

    task = next(
        task
        for task in accounting_tasks("paper_2", 26080101, live_choice_credit=True)
        if task.question.number == "11"
    )
    question = task.question
    solution = CanonicalSolution(
        item_id=task.id, answer="Equivalent figures support investor comparisons."
    )

    class Client(OfflineAssessmentClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            packet = json.loads(prompt.split("\n\n", 1)[1])
            assert packet["question"] == question.prompt
            assert packet["independent_answer"] == solution.answer
            assert [row["text"] for row in packet["marking"]] == question.mark_scheme
            assert sum(row["marks"] for row in packet["marking"]) == question.marks == 3
            return {"verdict": verdict, "issue": issue}

    review = _checkpointed_review(
        task, question, Client(), "AQA A-level Accounting", solution, None
    )
    assert review.approved is (not issue)
    assert review.issues == ([issue] if issue else [])


def test_contribution_editor_requires_verified_method_and_answer_credit():
    from Backend.Core.ai_assessment import _checkpointed_review

    task = next(
        task
        for task in accounting_tasks("paper_2", 26080101, live_choice_credit=True)
        if task.question.number == "12.1"
    )
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )

    prompts = []

    class Client(OfflineAssessmentClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            prompts.append(prompt)
            assert question.prompt in prompt
            assert all(point not in prompt for point in question.mark_scheme)
            return {
                "requested_results": "other",
                "issue": "Profit is not clearly requested.",
            }

    review = _checkpointed_review(
        task, question, Client(), "AQA A-level Accounting", solution, None
    )
    assert len(prompts) == 1
    assert not review.approved
    assert "Profit is not clearly requested." in review.issues
    corrupt = question.model_copy(
        update={"structured_mark_scheme": question.structured_mark_scheme[1:]}
    )
    with pytest.raises(ValueError, match="each verified method and result"):
        _checkpointed_review(
            task, corrupt, Client(), "AQA A-level Accounting", solution, None
        )
    assert len(prompts) == 1


@pytest.mark.parametrize("seed", [123, 26080101, 26083122])
def test_live_contribution_derives_costs_from_both_printed_observations(seed):
    from Backend.Core.subjects.accounting import (
        solve_accounting_calculation,
        verify_accounting_contribution_credit,
    )

    task = next(
        t
        for t in accounting_tasks("paper_2", seed, live_choice_credit=True)
        if t.question.number == "12.1"
    )
    item = task.question.model_dump(mode="json")
    data = item["authoring_context"]["source_data"]
    rate = (data["high_cost"] - data["low_cost"]) / (
        data["high_units"] - data["low_units"]
    )
    fixed = data["high_cost"] - rate * data["high_units"]
    margin = data["selling_price_per_unit"] - data["commission_per_unit"] - rate
    expected = margin * data["units_sold"]
    result = required(solve_accounting_calculation(item))
    assert result["numeric_results"] == {
        "contribution_per_unit": margin,
        "contribution": expected,
        "profit": expected - fixed,
    }
    verify_accounting_contribution_credit(item)
    for field in ("low_cost", "high_cost", "commission_per_unit"):
        prompt = item["prompt"].replace(f"£{data[field]:,} ", "£999 ", 1)
        with pytest.raises(ValueError, match="printed contribution inputs"):
            solve_accounting_calculation(item | {"prompt": prompt})
    item["structured_mark_scheme"][0]["text"] = (
        "Use total cost per unit as variable cost."
    )
    with pytest.raises(ValueError, match="each verified method"):
        verify_accounting_contribution_credit(item)


@pytest.mark.parametrize("second_benefit", ["revenue", "receivables"])
@pytest.mark.parametrize("entry", ["debit", "credit", "unclear"])
def test_live_discount_requires_two_distinct_ledger_effects(second_benefit, entry):
    from Backend.Core.ai_assessment import _checkpointed_review

    task = next(
        t
        for t in accounting_tasks("paper_1", 26080100, live_choice_credit=True)
        if t.question.number == "11"
    )
    question = task.question
    assert question.topic_id == "accounting-3"
    assert question.assessment_objectives == {"AO1": 6}
    assert "double entry" in question.prompt
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    assert "debit the receivable" in solution.answer
    assert "Credit sales" in solution.answer
    examples = []

    class Client(OfflineAssessmentClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert question.prompt in prompt and "Level 3 (3)" in prompt
            examples.append(
                prompt.split("Example:\n")[1].split("\n\nMarking rules:")[0]
            )
            return {
                "entry": "debit" if len(examples) == 1 else entry,
                "benefit": "receivables" if len(examples) == 1 else second_benefit,
                "issue": "",
            }

    review = _checkpointed_review(
        task, question, Client(), "AQA A-level Accounting", solution, None
    )
    assert len(examples) == 2
    assert examples[0].startswith("Receivables:") and "Revenue:" not in examples[0]
    assert examples[1].startswith("Revenue:") and "Receivables:" not in examples[1]
    assert review.approved is (second_benefit == "revenue" and entry == "credit")


def test_trade_discount_reasoning_checks_the_printed_delivery_capacity():
    from Backend.Core.subjects.accounting import solve_accounting_explanation

    task = next(
        task
        for task in accounting_tasks("paper_1", 26080100, live_choice_credit=False)
        if task.question.number == "11"
    )
    public = task.question.model_dump(
        exclude={"mark_scheme", "structured_mark_scheme", "authoring_context"}
    )
    result = solve_accounting_explanation(public)
    assert result is not None
    assert "20 more cases" in result["answer"]
    assert "reducing delivery cost per case" in result["answer"]
    changed = public | {
        "prompt": public["prompt"].replace("to 120 cases", "to 90 cases")
    }
    with pytest.raises(ValueError, match="fit one delivery"):
        solve_accounting_explanation(changed)


@pytest.mark.parametrize("second_benefit", ["delivery_cost_per_case", "sales_volume"])
def test_trade_discount_example_editor_requires_two_distinct_benefits(second_benefit):
    from Backend.Core.ai_assessment import _checkpointed_review

    task = next(
        task
        for task in accounting_tasks("paper_1", 26080100, live_choice_credit=False)
        if task.question.number == "11"
    )
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    prompts = []

    class Client(OfflineAssessmentClient):
        compact_local_ollama = True

        def generate_json(self, prompt):
            prompts.append(prompt)
            example = prompt.split("Example:\n", 1)[1].split("\n\nMarking rules:", 1)[0]
            assert question.prompt in prompt
            assert "Level 3 (3)" in prompt
            if len(prompts) == 1:
                assert (
                    example.startswith("Sales volume:")
                    and "Delivery efficiency:" not in example
                )
                return {"benefit": "sales_volume", "issue": ""}
            assert (
                example.startswith("Delivery efficiency:")
                and "Sales volume:" not in example
            )
            return {"benefit": second_benefit, "issue": ""}

    review = _checkpointed_review(
        task, question, Client(), "AQA A-level Accounting", solution, None
    )
    assert len(prompts) == 2
    assert review.approved is (second_benefit == "delivery_cost_per_case")


def test_special_order_explanation_remains_conditional_without_private_credit():
    from Backend.Core.subjects.accounting import solve_accounting_explanation

    task = next(
        task
        for task in accounting_tasks("paper_2", 26080101, live_choice_credit=True)
        if task.question.number == "12.2"
    )
    public = task.question.model_dump(
        exclude={"authoring_context", "mark_scheme", "structured_mark_scheme"}
    )
    result = solve_accounting_explanation(public)
    assert result is not None
    assert "If accepting the order displaces" in result["answer"]
    assert result["evidence_ids"] == []
    assert (
        solve_accounting_explanation(
            public | {"prompt": "Explain how to calculate contribution."}
        )
        is None
    )


def test_special_order_credit_separates_variable_cost_and_decision_cost():
    task = next(
        task
        for task in accounting_tasks("paper_2", 26094601, live_choice_credit=True)
        if task.question.number == "12.2"
    )
    points = [point for point in task.question.structured_mark_scheme if point.marks]
    assert [point.marks for point in points] == [1, 1, 1]
    assert "sales revenue less variable costs" in points[0].text
    assert "displace more profitable regular sales" in points[1].text
    assert "avoid by rejecting it" in points[1].text
    assert (
        "would reduce total profit despite its positive contribution" in points[2].text
    )


@pytest.mark.parametrize(
    ("cost", "finding", "approved"),
    [
        ("both", "none", True),
        ("opportunity_cost", "none", True),
        ("neither", "none", False),
        ("both", "inaccurate_marking", False),
        ("both", "ambiguous_question", False),
    ],
)
def test_special_order_editor_requires_credit_and_a_clear_accurate_item(
    cost, finding, approved
):
    from Backend.Core.model_review import review_special_order_explanation

    class Client:
        def generate_json(self, prompt):
            assert "contribution alone" in prompt
            assert "more profitable sale" in prompt
            return {"omitted_cost": cost, "finding": finding}

    result = review_special_order_explanation(
        Client(),
        stem="Explain one limitation of using contribution alone.",
        marking=["Taking the special order may displace a more profitable sale."],
    )
    assert result.approved is approved


def test_scoped_accounting_editors_verify_quoted_instructions():
    from Backend.Core.model_review import (
        review_income_statement_scope,
        review_variance_scope,
    )

    class Client(RequestOnlyClient):
        def __init__(self, response):
            self.response = response

        def generate_request(self, request):
            return self.response

    income = "Prepare the income statement for Evergreen Services."
    clear_income = {"report": "income statement", "report_quote": income}
    assert review_income_statement_scope(Client(clear_income), stem=income).approved
    assert not review_income_statement_scope(
        Client({**clear_income, "report": "unclear"}),
        stem=income,
    ).approved

    task = "Calculate the total direct-material price variance for Evergreen Services. State whether the variance is favourable or adverse."
    assert review_variance_scope(
        Client({"requested_variances": "total_direct_material_price_variance"}),
        stem=task,
        invoices=True,
    ).approved
    assert not review_variance_scope(
        Client({"requested_variances": "direct material usage variance"}),
        stem=task,
        invoices=True,
    ).approved
    assert not review_variance_scope(
        Client({"requested_variances": "total_direct_material_price_variance"}),
        stem=task.replace("favourable or adverse", "positive or negative"),
        invoices=True,
    ).approved

    task = (
        "Calculate the direct-labour rate and efficiency variances and the fixed-overhead "
        "expenditure variance for Evergreen Services. Show all workings and state whether "
        "each variance is favourable or adverse."
    )
    assert review_variance_scope(
        Client(
            {
                "requested_variances": "direct labour rate, direct labour efficiency, overhead spending"
            }
        ),
        stem=task,
        invoices=False,
    ).approved
    assert not review_variance_scope(
        Client({"requested_variances": "direct labour rate and overhead spending"}),
        stem=task,
        invoices=False,
    ).approved


def test_linked_price_variance_solutions_use_the_prior_printed_invoices():
    from Backend.Core.subjects.accounting import (
        solve_accounting_explanation,
        verify_accounting_variance_dependency,
    )

    tasks = {
        task.question.number: task
        for task in accounting_tasks("paper_2", 26080101, live_choice_credit=True)
    }
    for number, expected_steps in (("14.3", 2), ("14.4", 4)):
        task = tasks[number]
        item = task.question.model_dump(
            exclude={"mark_scheme", "structured_mark_scheme"}
        )
        item["authoring_context"].pop("observable_mark_points", None)
        item["authoring_context"].pop("accounting_source_content", None)
        parent = task.option.model_dump()
        verify_accounting_variance_dependency(item, parent)
        checked = solve_accounting_explanation(item)
        assert checked is not None
        assert "£114" in checked["answer"]
        assert "£116" in checked["answer"]
        assert len(checked["steps"]) == expected_steps
        changed = deepcopy(item)
        changed["authoring_context"]["source_data"]["invoice_a_total"] += 1
        with pytest.raises(ValueError, match="printed variance source"):
            verify_accounting_variance_dependency(changed, parent)


def test_inspection_driver_workload_depends_on_printed_time_and_equal_counts():
    from Backend.Core.ai_assessment import _difficulty_candidate
    from Backend.Core.model_review import _verified_source_workload
    from Backend.Core.subjects.accounting import ACCOUNTING_INSPECTION_DRIVER_SCOPE

    task = next(
        task
        for task in accounting_tasks("paper_2", 26080101, live_choice_credit=True)
        if task.question.rule_id == "costing_2"
    )
    public = task.question.model_dump(
        exclude={"mark_scheme", "structured_mark_scheme", "authoring_context"}
    )
    solution = IndependentSolver().solve_if_deterministic(public, [])
    assert solution is not None
    assert solution.answer == "Total inspection time for each product line."
    assert solution.verified_scope == ACCOUNTING_INSPECTION_DRIVER_SCOPE
    workload = _verified_source_workload(_difficulty_candidate(task, task.question))
    assert workload is not None and workload.steps == solution.steps
    for original, changed in (
        ("same number", "different numbers"),
        ("paid for their time", "paid per item"),
    ):
        assert (
            IndependentSolver().solve_if_deterministic(
                {**public, "prompt": public["prompt"].replace(original, changed)}, []
            )
            is None
        )


def test_partnership_editor_rejects_a_list_of_items_as_the_required_deliverable():
    from Backend.Core.model_review import review_scoped_accounting_calculation
    from Backend.Core.subjects.accounting import ACCOUNTING_RETIREMENT_SCOPE

    class Editor(RequestOnlyClient):
        def generate_request(self, request):
            assert "Alex and Morgan's capital accounts" in request.prompt
            return {"deliverable": "list of items"}

    result = review_scoped_accounting_calculation(
        Editor(),
        stem="Prepare Alex and Morgan's capital accounts following Riley's retirement.",
        scope=ACCOUNTING_RETIREMENT_SCOPE,
    )
    assert not result.approved


@pytest.mark.parametrize(
    ("paper", "number", "seed"),
    [
        ("1", "14.2", 26080100),
        ("1", "15.3", 26080100),
        ("2", "15.4", 26080101),
        ("1", "16", 26080100),
        ("2", "16", 26080101),
        ("1", "17", 26080100),
        ("2", "17", 26080101),
    ],
)
def test_open_assessment_keeps_distinct_workload_and_independent_trace_for_export(
    paper, number, seed
):
    from Backend.Core.ai_assessment import _difficulty_candidate
    from Backend.Core.assessment_package import _export_difficulty_candidate_projection
    from Backend.Core.model_review import (
        require_difficulty_review,
        validate_saved_difficulty_evidence,
    )

    task = next(
        task
        for task in accounting_tasks(f"paper_{paper}", seed, live_choice_credit=True)
        if task.question.number == number
    )

    class Solver(RequestOnlyClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert "mark_scheme" not in request.prompt
            assert "verified_answers" not in request.prompt
            if number == "17":
                return {
                    "recommendation": "retain",
                    "reason": "The expansion offers growth if demand supports the extra capacity.",
                    "condition_for_changing": "Sell if the investor prioritizes current income over growth.",
                }
            if number == "16":
                assert request.prompt.startswith("Choose one")
                assert "the bookkeeper's salary" in request.prompt
                assert "accountant fee is common to all options" in request.prompt
                assert "Recovery of lost profit is uncertain" in request.prompt
                assert "£" not in request.prompt
                return {
                    "choice": "bookkeeper",
                    "reason": "A bookkeeper can improve reconciliation at a recurring cost.",
                    "condition_for_changing": "Choose cloud software if reliable internet becomes available.",
                }
            return {
                "usefulness": "The published case figures support a more informed choice.",
                "limitation": "The missing business information still limits certainty.",
                "judgement": "The decision depends on both the benefit and the missing evidence.",
            }

    class Reviewer(RequestOnlyClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert task.question.prompt in request.prompt
            assert len(request.prompt) < 2200
            return {"verdict": "pass", "failed_checks": []}

    solution = IndependentSolver(Solver()).solve(task.question, [])
    target = build_item_demand_target(
        demand_item(task), profile_for("aqa/accounting", paper)
    )
    result = require_difficulty_review(
        Reviewer(),
        item_id=task.id,
        subject="AQA A-level Accounting",
        target=target,
        candidate=_difficulty_candidate(task, task.question),
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == (6 if number in {"16", "17"} else 4)
    assert result.independent_solution_steps == (7 if number == "16" else 5)

    exported = _export_difficulty_candidate_projection(
        raw=task.question.model_dump(mode="json"),
        parent=task.option.model_dump(mode="json"),
        item={"difficulty_evidence": result.model_dump()},
        subject="accounting_aqa",
        paper_number=paper,
        path=task.id,
    )
    validate_saved_difficulty_evidence(
        result.model_dump(), target, item_id=task.id, candidate=exported
    )
    # A passed source-workload review certifies every check, even when the
    # general demand profile does not require resistance to shortcuts.
    with pytest.raises(ValueError, match="disagrees with verified workload"):
        validate_saved_difficulty_evidence(
            {**result.model_dump(), "shortcut_resistant": False},
            target.model_copy(update={"requires_shortcut_resistance": False}),
            item_id=task.id,
            candidate=exported,
        )
    with pytest.raises(ValueError, match="disagrees with verified workload"):
        validate_saved_difficulty_evidence(
            {**result.model_dump(), "independent_solution_steps": 4},
            target,
            item_id=task.id,
            candidate=exported,
        )


def test_live_labour_variances_reconcile_to_combined_costs():
    from Backend.Core.subjects.accounting import solve_accounting_calculation

    task = next(
        task
        for task in accounting_tasks("paper_2", 26080101, live_choice_credit=True)
        if task.question.number == "14.2"
    )
    question = task.question
    solution = _independently_validate_candidate(
        task, question, client=OfflineAssessmentClient()
    )
    costs = solution.numeric_results
    assert len(costs) == 8
    assert (
        costs["net_cost_variance"]
        == costs["allowed_total_cost"] - costs["actual_total_cost"]
    )
    assert costs["net_cost_variance"] == (
        costs["labour_rate_variance"]
        + costs["labour_efficiency_variance"]
        + costs["fixed_overhead_expenditure_variance"]
    )
    assert (
        costs["labour_rate_variance"] < 0 < costs["fixed_overhead_expenditure_variance"]
    )
    item = question.model_dump(mode="json")
    item["prompt"] = question.prompt.replace("30 minutes", "15 minutes")
    with pytest.raises(ValueError, match="printed variance figures"):
        solve_accounting_calculation(item)


@pytest.mark.parametrize(
    "quote,approved",
    [
        (
            "Calculate the direct-labor rate and efficiency variances and the fixed-overhead expenditure variance.",
            True,
        ),
        ("Calculate the direct-labor rate and efficiency variances.", False),
        ("Direct labor rate and direct labor efficiency and overhead volume", False),
    ],
)
def test_variance_quote_preserves_every_component_across_spelling_variants(
    quote, approved
):
    from Backend.Core.model_review import review_variance_scope

    class Client(RequestOnlyClient):
        def generate_request(self, request):
            assert "direct-labour" in request.prompt
            return {"requested_variances": quote}

    task = (
        "Calculate the direct-labour rate and efficiency variances and the fixed-overhead "
        "expenditure variance for Evergreen Services. Show all workings and state whether "
        "each variance is favourable or adverse."
    )
    assert (
        review_variance_scope(Client(), stem=task, invoices=False).approved is approved
    )
