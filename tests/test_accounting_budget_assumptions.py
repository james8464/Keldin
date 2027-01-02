"""Bind new cash/profit budget givens to the printed task, preserving legacy data."""

import hashlib
import json
from pathlib import Path

import pytest
from aqaaccountgen.configs import RULES
from aqaaccountgen.generator import _management_calculation, build_paper
from aqaaccountgen.syllabus import load_syllabus

from Backend.Core.ai_assessment import (
    _independently_validate_candidate,
    _validate_checkpoint_item,
)
from Backend.Core.answer_projection import without_private_answer_keys
from Backend.Core.assessment_prompts import (
    AssessmentPromptTask,
    generation_prompt,
    task_source,
)
from Backend.Core.solver_prompts import build_solver_prompt
from Backend.Core.subjects.accounting import solve_accounting_calculation
from tests.support.fixtures import OfflineAssessmentClient
from tests.test_accounting_paper_two_source_choices import (
    restore_prior_calculation_units,
    restore_prior_costing_demands,
    restore_prior_shareholder_marking,
    restore_prior_special_order_credit,
    restore_prior_system_marking,
)
from tests.test_shared_numeric_integrity import restore_prior_abc_working

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(ROOT / "Resources/accounting/aqa/generator/data/syllabus.json")
ASSUMPTIONS = (
    "Assume sales receipts equal revenue earned in this budget period, and "
    "variable- and fixed-cost payments equal expenses incurred in it. "
    "There are no inventory changes, accruals, prepayments or non-cash charges. "
    "The capital payment purchases a non-current asset; there are no other transactions."
)


def budget_task(seed: int = 270100) -> AssessmentPromptTask:
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    for si, section in enumerate(paper.sections):
        for oi, option in enumerate(section.options):
            for qi, question in enumerate(option.questions):
                if question.rule_id == "budget":
                    topic = next(
                        t for t in SYLLABUS.topics if t.id == question.topic_id
                    )
                    return AssessmentPromptTask((si, oi, qi), question, option, topic)
    raise AssertionError("budget task missing")


def digest(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def test_new_budget_prints_the_same_unsolved_public_assumptions_for_every_role() -> (
    None
):
    task = budget_task()
    question = task.question
    assert ASSUMPTIONS in question.prompt
    assert question.authoring_context["independent_solver_instructions"] == [
        ASSUMPTIONS
    ]
    assert task_source(task)["question_context"]["independent_solver_instructions"] == [
        ASSUMPTIONS
    ]
    writer = generation_prompt(
        [task], subject="accounting", seed=270100, attempt=1, previous_failure=""
    )
    assert ASSUMPTIONS in writer
    blind = without_private_answer_keys(question.model_dump(mode="json"))
    assert blind["authoring_context"]["independent_solver_instructions"] == [
        ASSUMPTIONS
    ]
    assert "verified_answers" not in blind["authoring_context"]
    assert "mark_scheme" not in blind and "structured_mark_scheme" not in blind
    assert ASSUMPTIONS in build_solver_prompt(blind, [], [])
    assert not any(char.isdigit() for char in ASSUMPTIONS)


@pytest.mark.parametrize("mutation", ["omit", "change", "declaration"])
def test_declared_budget_assumptions_cannot_diverge_from_the_printed_task(
    mutation: str,
) -> None:
    raw = budget_task().question.model_dump(mode="json")
    raw["authoring_context"]["independent_solver_instructions"] = [ASSUMPTIONS]
    if mutation == "omit":
        raw["prompt"] = raw["prompt"].replace(ASSUMPTIONS, "")
    elif mutation == "change":
        raw["prompt"] = raw["prompt"].replace(
            ASSUMPTIONS, "Assume some costs are prepaid."
        )
    else:
        raw["authoring_context"]["independent_solver_instructions"] = [
            "Assume some costs are prepaid."
        ]
    with pytest.raises(ValueError, match=r"budget.*assumption"):
        solve_accounting_calculation(raw)


@pytest.mark.parametrize("replacement", ["", "Assume some expenses are unpaid."])
def test_author_and_checkpoint_cannot_drop_new_assumptions_while_retaining_context(
    replacement: str,
) -> None:
    task = budget_task()
    candidate = task.question.model_copy(
        update={"prompt": task.question.prompt.replace(ASSUMPTIONS, replacement)}
    )
    with pytest.raises(ValueError, match=r"immutable.*prompt"):
        _independently_validate_candidate(
            task, candidate, client=OfflineAssessmentClient()
        )
    with pytest.raises(ValueError, match=r"immutable.*prompt"):
        _validate_checkpoint_item(task, candidate)


def test_current_candidate_cannot_downgrade_the_public_declaration_to_legacy() -> None:
    task = budget_task()
    context = dict(task.question.authoring_context)
    context.pop("independent_solver_instructions")
    candidate = task.question.model_copy(update={"authoring_context": context})
    with pytest.raises(ValueError, match="changed"):
        _independently_validate_candidate(
            task, candidate, client=OfflineAssessmentClient()
        )
    with pytest.raises(ValueError, match="changed"):
        _validate_checkpoint_item(task, candidate)


def test_native_figures_arithmetic_and_legacy_reading_remain_unchanged() -> None:
    prompt, scheme, context = _management_calculation(
        "budget", "Copper Lane Foods", [97, 103, 115, 109, 118]
    )
    raw = {"rule_id": "budget", "prompt": prompt, "authoring_context": context}
    result = solve_accounting_calculation(raw)
    assert context["source_data"] == {
        "sales_receipts": 118000,
        "variable_cost_payments": 115000,
        "fixed_cost_payments": 103000,
        "opening_cash": 48500,
        "capital_payment": 43600,
    }
    assert context["verified_answers"] == {
        "contribution": 3000,
        "budgeted_profit": -100000,
        "net_cash_flow": -143600,
        "closing_cash": -95100,
    }
    legacy = {
        **raw,
        "prompt": prompt.replace(ASSUMPTIONS + " ", ""),
        "authoring_context": {
            k: v for k, v in context.items() if k != "independent_solver_instructions"
        },
    }
    before = json.dumps(legacy, sort_keys=True)
    assert solve_accounting_calculation(legacy) == result
    assert json.dumps(legacy, sort_keys=True) == before
    assert len(scheme) == 8


def _restore_retirement_projection(question):
    """Recreate the earlier seed 270100 projection without hiding other edits."""
    context = question["authoring_context"]
    closing = {"Alex": 16_600, "Morgan": 16_000}

    def restore_terms(data):
        assert data.pop("retained_percent") == 80
        assert data.pop("round_retained_to_gbp") == 100
        assert "target_capital" not in data
        data["target_capital"] = closing

    def restore_interest(data, retirement):
        previous = data.pop("retirement")
        restore_terms(previous)
        assert previous == retirement
        assert "capital_balances" not in data
        data["capital_balances"] = {
            "first_period": previous["opening_capital"],
            "second_period": closing,
        }

    if question["rule_id"] == "partnership_1":
        assert context["verified_answers"]["closing_capital"] == closing
        restore_terms(context["source_data"])
        context["task_scope"] = context["task_scope"].replace(
            "before calculating cash withdrawals.",
            "before the stated cash withdrawals.",
        )
    elif question["rule_id"] == "partnership_2":
        data = context["source_data"]
        retirement = dict(data["retirement"])
        restore_terms(retirement)
        restore_interest(data, retirement)
    elif question["rule_id"] == "partnership_3":
        source = context["candidate_source"]
        linked = context["referenced_question_data"]
        for retirement, appropriation in (
            (source["retirement"], source["appropriation"]),
            (
                linked["partnership_1"]["source_data"],
                linked["partnership_2"]["source_data"],
            ),
        ):
            restore_terms(retirement)
            restore_interest(appropriation, retirement)
        current = "AO2: Show how omitting the salary or interest terms would change Morgan's entitlement before residual profits are shared;"
        previous = "AO2: Use the two profit-sharing periods, partners' interest and Morgan's salary as examples of terms requiring agreement;"
        for group in (question["mark_scheme"], context["observable_mark_points"]):
            assert group[1] == current
            group[1] = previous
        for group in (
            question["structured_mark_scheme"],
            context["accounting_source_content"],
        ):
            (row,) = [row for row in group if row["text"] == current]
            row["text"] = previous


def test_unchanged_content_and_all_old_numeric_contracts_are_preserved() -> None:
    expected = {
        # Paper 1 includes the conditional trade-discount credit in question 11.
        "1": "000ad01052596fe8118ef263cfdc3228e9043295fbef7eccf5855e750ad95e14",
        # Paper 2 includes the standalone Q11, variance credits, ABC comparator, revised choices and client-specific decisions.
        "2": "5214405475dbb2cd82ff6251be5fc6ea3158b952e980ddead9c492ab957e1387",
    }
    old_second_extracts = {
        "A": "Extract 2. The directors are considering investment of £575000, financed over 8 years. Staff turnover is 12% and a customer survey response rate was 19%. The accountant has warned that forecasts depend on demand, cost inflation and the chosen treatment of overheads. Section A decisions should therefore use both financial and non-financial evidence.",
        "B": "Extract 2. The directors are considering investment of £600000, financed over 7 years. Staff turnover is 12% and a customer survey response rate was 33%. The accountant has warned that forecasts depend on demand, cost inflation and the chosen treatment of overheads. Section B decisions should therefore use both financial and non-financial evidence.",
    }
    for component in ("1", "2"):
        raw = build_paper(RULES[f"paper_{component}"], SYLLABUS, 270100).model_dump(
            mode="json"
        )
        for section in raw["sections"]:
            for option in section["options"]:
                if component == "2" and section["id"] in old_second_extracts:
                    assert len(option["stimulus"]) == 1
                    option["stimulus"].append(old_second_extracts[section["id"]])
                if component == "2" and section["id"] == "C":
                    assert option["stimulus"] == []
                    # Restore the exact unprinted legacy planning data only for
                    # this whole-blueprint historical digest at seed 270100.
                    option["stimulus"] = [
                        "Extract 1. Glenmore Trading reported revenue of £340000 and profit for the year of £45000. Current assets were £300000 and current liabilities were £380000. Management expects sales volume to change by -3% next year. The figures are provisional and include estimates for inventory and doubtful debts.",
                        "Extract 2. The directors are considering investment of £525000, financed over 3 years. Staff turnover is 13% and a customer survey response rate was 10%. The accountant has warned that forecasts depend on demand, cost inflation and the chosen treatment of overheads. Section C decisions should therefore use both financial and non-financial evidence.",
                    ]
                for question in option["questions"]:
                    if (
                        question["rule_id"] == "mcq_10"
                        or (
                            component == "1"
                            and question["rule_id"] in {"mcq_2", "mcq_3", "mcq_5"}
                        )
                        or (
                            component == "2"
                            and question["rule_id"]
                            in {"mcq_1", "mcq_2", "mcq_3", "mcq_7", "mcq_8", "mcq_9"}
                        )
                    ):
                        # Recall items now declare their existing source scope.
                        assert question["source_dependency"] == "none"
                        question["source_dependency"] = None
                    if component == "2":
                        restore_prior_costing_demands(question, option["title"])
                        restore_prior_calculation_units(question)
                    if question["rule_id"].startswith("partnership_"):
                        _restore_retirement_projection(question)
                    if question["rule_id"] == "decision_1":
                        restore_prior_system_marking(
                            question, question["authoring_context"]["candidate_source"]
                        )
                    if question["rule_id"] == "decision_2":
                        context = question["authoring_context"]
                        restore_prior_shareholder_marking(
                            question, context["candidate_source"]
                        )
                        for key in ("candidate_source", "source_data"):
                            source = context[key]
                            market = source["market_data"]
                            assert (
                                market.pop("opening_price_basis")
                                == "before the bonus issue"
                            )
                            assert (
                                market.pop("closing_price_basis")
                                == "after the bonus issue"
                            )
                            equity = source["statement_of_changes_in_equity"]
                            assert (
                                equity.pop("closing_revaluation_reserve")
                                == equity["revaluation_increase"]
                            )
                    if component == "2" and question["rule_id"] == "decision_2":
                        context = question["authoring_context"]
                        company = "Westmere Systems plc"
                        trader = "Glenmore Trading"
                        prefix = "Advise the investor whether the shares in "
                        assert question["prompt"].startswith(
                            f"{prefix}{company} should "
                        )
                        question["prompt"] = question["prompt"].replace(
                            f"{prefix}{company} should ", f"{prefix}{trader} should ", 1
                        )
                        for key in ("candidate_source", "source_data"):
                            source = context[key]
                            assert source["business"] == company
                            source["business"] = trader
                            prefix = "An investor owns shares in "
                            assert source["investment_context"].startswith(
                                f"{prefix}{company} and "
                            )
                            source["investment_context"] = source[
                                "investment_context"
                            ].replace(
                                f"{prefix}{company} and ", f"{prefix}{trader} and ", 1
                            )
                        assert context["max_prompt_words"] == 35
                        context["max_prompt_words"] = 34
                    if question["rule_id"] == "costing_1":
                        restore_prior_abc_working(
                            question, question["authoring_context"]
                        )
                    if question["rule_id"] == "limitation":
                        restore_prior_special_order_credit(
                            question, question["authoring_context"]
                        )
                    if question["rule_id"] == "company_statement":
                        # Check the new period and preserve the remainder of this
                        # historical credit/content snapshot byte for byte.
                        context = question["authoring_context"]
                        for owner, field in (
                            (question, "prompt"),
                            (context, "task_scope"),
                        ):
                            assert owner[field].count("year ended 31 December") == 1
                            owner[field] = owner[field].replace(
                                "year ended 31 December", "year ended", 1
                            )
                        assert context["max_prompt_words"] == 18
                        context["max_prompt_words"] = 16
                    if question["rule_id"] == "partnership_1":
                        assert (
                            question["authoring_context"].pop(
                                "partnership_capital_table"
                            )
                            == "retirement-period-v1"
                        )
                    if component == "2" and question["number"] == "06":
                        # The new variance binding changes only public contract
                        # ownership; preserve this earlier content/numeric hash.
                        context = question["authoring_context"]
                        assert (
                            context["selected_response_contract"]["operation"]
                            == "material_variance_classification"
                        )
                        for field in (
                            "preserve_prompt",
                            "preserve_mark_scheme",
                            "selected_response_contract",
                            "source_data",
                        ):
                            context.pop(field)
                    # Standalone levels now bind their printed Accounting grid.
                    # Normalize only that intentional metadata change for this
                    # pre-existing content/numeric byte-contract comparison.
                    if (
                        question["scheme_mode"] == "levels"
                        and question["rule_id"] != "explain_trade"
                    ):
                        assert (
                            question["authoring_context"]["level_policy_id"]
                            == f"aqa-accounting-{question['marks']}-mark"
                        )
                        question["authoring_context"]["level_policy_id"] = (
                            "aqa-standard-4-level"
                        )
                    if question["rule_id"] == "budget":
                        assert question["marks"] == 8
                        question["prompt"] = "BUDGET_PROMPT"
                        question["authoring_context"].pop(
                            "independent_solver_instructions", None
                        )
                        # The existing enrichment derives this presentation budget
                        # from the now-longer explicit statement, not from numbers.
                        question["authoring_context"]["max_prompt_words"] = 40
        assert digest(raw) == expected[component]
