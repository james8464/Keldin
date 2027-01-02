"""Regression tests for independent solving and scheme validation boundaries."""

import json
from decimal import Decimal
from typing import Any

import pytest

from Backend.Core import independent_solver as solver
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.subjects import computer_science_contracts as cs
from Backend.Core.subjects import economics_contracts as economics
from tests.support.solver_responses import complete_solver_response
from tests.test_accounting_solver_completeness import company_item
from tests.test_independent_solver import _calculation_item
from tests.test_shared_numeric_integrity import accounting_tasks


class CompactClient:
    compact_local_ollama = True

    def __init__(self, **answer: object):
        self.answer = answer
        self.prompts: list[str] = []

    def generate_json(self, prompt: str) -> dict[str, object]:
        self.prompts.append(prompt)
        return self.answer


def _written(subject: str, **updates: Any) -> dict[str, Any]:
    return {
        "subject": subject,
        "id": "q1",
        "prompt": "Explain the changes to the business.",
        "kind": "analysis",
        "marks": 6,
        "mark_scheme": ["Private draft"],
        **updates,
    }


def test_compact_analysis_credits_consequences_and_hides_private_scheme():
    client = CompactClient(
        routes=[
            {
                "mechanism": "Orders arrive earlier.",
                "business_consequence": "Output can rise.",
            },
            {
                "mechanism": "Prices rise.",
                "business_consequence": "Profit may increase.",
            },
        ]
    )
    engine = solver.IndependentSolver(client, compact_written=True)
    item = _written("business_aqa")
    assert engine.solve_if_deterministic(item, []) is None
    assert not client.prompts
    solution = engine.solve(item, [])
    assert solution.mark_points == ["Output can rise.", "Profit may increase."]
    assert solution.steps[1::2] == solution.mark_points
    assert len(client.prompts) == 1 and "Private draft" not in client.prompts[0]


def test_compact_restructuring_pairs_printed_facts_with_directions():
    client = CompactClient(
        hierarchy_mechanism="Fewer approvals are required.",
        hierarchy_response_time="shorter",
        span_mechanism="Managers have more staff to supervise.",
        span_response_time="longer",
    )
    engine = solver.IndependentSolver(client, compact_written=True)
    item = _written("business_aqa")
    table = EvidenceRecord(
        id="Restructuring table",
        text=(
            "Feature | Before restructuring | After restructuring\n"
            "Levels of hierarchy | 6 | 4\nAverage span of control | 5 | 15"
        ),
    )
    with pytest.raises(ValueError, match="printed table"):
        engine.solve(item, [table.model_copy(update={"id": "Other"})])
    assert not client.prompts
    result = engine.solve(item, [table])
    assert result.evidence_ids == [table.id]
    assert "decreases from 6 to 4" in result.steps[0]
    assert "increases from 5 to 15" in result.steps[1]
    assert [point.split()[-1] for point in result.mark_points] == [
        "shorter.",
        "longer.",
    ]


def test_discussion_case_keeps_source_and_test_of_both_designs():
    client = CompactClient(
        approach="Store less data.",
        user_risk="Data can leak.",
        alternative="Encrypt the stored data.",
        test_of_both_designs="Compare access logs.",
        case_id="Source",
    )
    item = _written("computer_science_ocr", prompt="Discuss the privacy of the system.")
    result = solver.IndependentSolver(client, compact_written=True).solve(
        item, [EvidenceRecord(id="Source", text="A school keeps pupil data.")]
    )
    assert result.evidence_ids == ["Source"]
    assert result.steps == result.mark_points
    assert result.steps[-1] == "Compare access logs."


def test_compact_extract_requires_verbatim_evidence():
    quote = "Household incomes have fallen."
    client = CompactClient(
        extract_quote="Household incomes have risen.",
        mechanism="Purchasing power falls.",
        consequence="Demand falls.",
    )
    item = _written("economics_aqa", prompt="Explain the effect on demand.")
    engine = solver.IndependentSolver(client, compact_written=True)
    with pytest.raises(ValueError, match="printed Extract A"):
        engine.solve(item, [])
    extract = EvidenceRecord(id="Extract A", text=quote)
    with pytest.raises(ValueError, match="source-grounded"):
        engine.solve(item, [extract])
    client.answer["extract_quote"] = quote
    solution = engine.solve(item, [extract])
    assert solution.mark_points == [quote, "Purchasing power falls.", "Demand falls."]
    assert solution.evidence_ids == [extract.id]


def test_compact_definition_needs_two_distinct_points():
    client = CompactClient(
        meaning="A sustained fall in prices.", explanation="a sustained fall in prices."
    )
    item = _written(
        "economics_ocr", kind="short_answer", marks=2, prompt="Explain deflation."
    )
    engine = solver.IndependentSolver(client, compact_written=True)
    with pytest.raises(ValueError, match="repeated"):
        engine.solve(item, [])
    client.answer["explanation"] = "Money buys more goods."
    result = engine.solve(item, [])
    assert result.steps == ["A sustained fall in prices.", "Money buys more goods."]


def test_compact_choice_preserves_order_and_rejects_ambiguity():
    client = CompactClient(choice="multiple", reason="There are several valid answers.")
    item = _written(
        "business_aqa",
        kind="multiple_choice",
        marks=1,
        choices=["Profit", "Revenue", "Wages", "Costs"],
        prompt="Which term means sales income?",
    )
    engine = solver.IndependentSolver(client)
    with pytest.raises(ValueError, match="no single valid choice"):
        engine.solve(item, [])
    client.answer.update(choice="B", reason="Sales generate revenue.")
    result = engine.solve(item, [])
    assert result.answer == "Revenue"
    assert result.steps == ["Sales generate revenue."]


@pytest.mark.parametrize(
    ("flag", "question", "scope"),
    [
        (
            "",
            economics.ocr_pollution_output_choice(min(economics.OCR_POLLUTION_TYPES)),
            solver.OCR_POLLUTION_OUTPUT_SCOPE,
        ),
        (
            "",
            economics.ocr_marginal_cost_choice("below"),
            solver.OCR_MARGINAL_COST_SCOPE,
        ),
        (
            "",
            economics.ocr_monopsony_choice(min(economics.OCR_MONOPSONY_EMPLOYERS)),
            solver.OCR_MONOPSONY_SCOPE,
        ),
        (
            "trade_adjustment",
            economics.ocr_trade_adjustment_choice("strong"),
            solver.OCR_TRADE_ADJUSTMENT_SCOPE,
        ),
        (
            "interest_rate_transmission",
            economics.ocr_interest_rate_choice("firms"),
            solver.OCR_INTEREST_RATE_SCOPE,
        ),
        (
            "investment_scenario",
            (
                "The economy has spare capacity. Its upward-sloping short-run aggregate supply curve does not shift. Firms increase planned investment. All other components of aggregate demand are unchanged. What happens to aggregate demand and real output in the short run?",
                [
                    "Aggregate demand and real output both rise",
                    "Aggregate demand and real output both fall",
                    "Aggregate demand and real output do not change",
                    "Aggregate demand rises but real output does not change",
                ],
            ),
            solver.OCR_INVESTMENT_CHANGE_SCOPE,
        ),
        (
            "market_structure_scenario",
            (
                "A cinema is considering a loyalty scheme that costs £200 per month. The scheme would add £300 in monthly contribution before its cost if the rival cinema does not match it, but £100 if it does. What can the cinema conclude about the effect on profit?",
                [
                    "The scheme raises profit only if its rival does not match it, because only then does the extra contribution cover the cost",
                    "The scheme raises profit only when the rival matches it, because only then does the extra contribution cover the cost",
                    "The scheme raises profit in both cases because both outcomes add contribution",
                    "The scheme lowers profit in both cases because the cinema pays for it either way",
                ],
            ),
            solver.OCR_PROFIT_COMPARISON_SCOPE,
        ),
    ],
)
def test_printed_choice_uses_reordered_options(flag, question, scope):
    prompt, options = question
    item = _written(
        "economics_ocr",
        kind="multiple_choice",
        marks=1,
        prompt=prompt,
        choices=options[::-1],
        authoring_context={flag: True} if flag else {},
    )
    engine = solver.IndependentSolver()
    result = engine.solve(item, [])
    assert result.verified_scope == scope
    assert result.mark_points == [result.answer]
    assert result.answer == options[0]
    if flag:
        with pytest.raises(ValueError, match="printed"):
            engine.solve({**item, "prompt": "Unrelated prompt"}, [])


def test_reconciliation_collects_independent_numeric_and_allocation_failures():
    item = _calculation_item()
    result = solver.IndependentSolver().solve(item, [])
    corrupted = result.model_copy(update={"numeric_results": {"result": 0}})
    item["authoring_context"]["calculation_variables"]["units"] = True
    item["points"] = [
        {"text": "Wrong total", "marks": 1, "assessment_objective": "AO1"}
    ]
    review = solver.reconcile_solution(corrupted, item)
    messages = [issue.message for issue in review.issues]
    assert "numeric result disagrees at role result" in messages
    assert "numeric candidate-input contract cannot be recomputed" in messages
    assert "scheme awards 1 marks, expected 4" in messages
    assert any(issue.field == "assessment_objectives" for issue in review.issues)


def test_choice_labels_require_complete_options():
    assert solver._normalise_choice_answer("option B", ["Profit", "Loss"]) == "Loss"
    assert solver._normalise_choice_answer("B", ["", "Loss"]) == "B"
    assert solver._normalise_choice_answer("D", ["Profit", "Loss"]) == "D"


def test_expression_evaluator_only_accepts_finite_arithmetic():
    assert solver._safe_calculate("-cost + 5", {"cost": 2}) == Decimal(3)
    with pytest.raises(ValueError, match="finite numbers"):
        solver._safe_calculate("cost", {"cost": True})
    with pytest.raises(ValueError, match="unsupported"):
        solver._safe_calculate("cost.real", {"cost": 1})
    with pytest.raises(ValueError, match="non-finite"):
        solver._safe_calculate("1e300 * 1e300", {})


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("calculation_variables", None, "incomplete numeric expression"),
        ("calculation_expressions", {}, "incomplete numeric output"),
        ("calculation_input_units", {"units": "units"}, "numeric input units"),
        ("calculation_expression", 42, "invalid numeric expression"),
    ],
)
def test_incomplete_calculation_contract_never_falls_back_to_model(
    field, value, reason
):
    item = _calculation_item()
    item["authoring_context"][field] = value
    client = CompactClient()
    with pytest.raises(ValueError, match=reason):
        solver.IndependentSolver(client).solve(item, [])
    assert not client.prompts


@pytest.mark.parametrize(
    ("prompt", "scope"),
    [
        (solver.OCR_FIRST_ABOVE_PROMPT, solver.OCR_FIRST_ABOVE_SCOPE),
        (solver.OCR_MATCH_SUMMARY_PROMPT, solver.OCR_MATCH_SUMMARY_SCOPE),
        (solver.OCR_CYCLE_PROMPT, solver.OCR_CYCLE_SCOPE),
    ],
)
def test_printed_programming_tasks_reject_extra_inputs_or_missing_credit(prompt, scope):
    item = _written("computer_science_ocr", prompt=prompt)
    engine = solver.IndependentSolver()
    with pytest.raises(ValueError, match="must use"):
        engine.solve(item, [EvidenceRecord(id="Extra", text="Unrelated inputs")])
    result = engine.solve(item, [])
    assert result.verified_scope == scope
    issues = solver.reconcile_solution(result, {}).issues
    assert any("verified programming task" in issue.message for issue in issues)


def test_fixed_analysis_uses_its_declared_marks_and_objectives():
    prompt, analysis = next(iter(solver.ANALYSIS_TASKS.items()))
    item = _written(
        "computer_science_ocr", prompt=prompt, marks=analysis.marks, kind=analysis.kind
    )
    engine = solver.IndependentSolver()
    with pytest.raises(ValueError, match="mark allocation"):
        engine.solve({**item, "marks": analysis.marks + 1}, [])
    result = engine.solve(item, [])
    assert result.verified_scope == analysis.scope
    issues = solver.reconcile_solution(result, {}).issues
    assert any("verified analysis" in issue.message for issue in issues)


@pytest.mark.parametrize(
    ("prompt", "updates", "reason"),
    [
        (solver.OCR_BOUNDARY_PROMPT, {}, "printed strict-threshold code"),
        (solver.OCR_ECONOMICS_POLICY_EVALUATION_PROMPT, {}, "printed policy proposal"),
        (
            economics.OCR_ACTIVITY_COMPARISON_PROMPT.format(first="2019", last="2020"),
            {"rule_id": "comparison", "kind": "data_response", "marks": 2},
            "printed activity indices",
        ),
    ],
)
def test_required_sources_cannot_be_omitted(prompt, updates, reason):
    item = _written("economics_ocr", prompt=prompt, **updates)
    with pytest.raises(ValueError, match=reason):
        solver.IndependentSolver().solve(item, [])


def test_diagram_checks_printed_shock_tariff_and_credit_allocation():
    item = _written(
        "economics_ocr",
        prompt=economics.OCR_MARKET_COST_DIAGRAM_PROMPT,
        kind="diagram_analysis",
        marks=4,
    )
    source = EvidenceRecord(
        id="Extract 1",
        text=(
            "Extract 1: For part (b) only, suppose an industry-wide change in input prices for "
            "coffee means suppliers' marginal costs rise. Assume market demand remains unchanged."
        ),
    )
    engine = solver.IndependentSolver()
    with pytest.raises(ValueError, match="tariff"):
        engine.solve({**item, "marks": 3}, [source])
    result = engine.solve(item, [source])
    assert "higher price and a lower quantity" in result.answer
    points = [
        {"text": text, "marks": 1, "assessment_objective": ao}
        for text, ao in zip(
            result.mark_points, ["AO1", "AO1", "AO2", "AO2"], strict=True
        )
    ]
    assert solver.reconcile_solution(result, {"points": points}).passed
    points[0]["assessment_objective"] = "AO2"
    issues = solver.reconcile_solution(result, {"points": points}).issues
    assert any("diagram credit" in issue.message for issue in issues)


@pytest.mark.parametrize(
    ("context", "question", "scope"),
    [
        (
            {"retrieval_competency": "trade_elasticity"},
            economics.ocr_trade_elasticity_choice("threshold"),
            solver.OCR_TRADE_ELASTICITY_SCOPE,
        ),
        (
            {},
            economics.ocr_resource_transfer_text("road repairs", "flood protection"),
            solver.OCR_RESOURCE_TRANSFER_SCOPE,
        ),
        (
            {"verify_elasticity_spending": True},
            (
                "A firm raises price by 10% and quantity demanded falls by 5%. Which conclusion is supported?",
                [
                    "Demand is price inelastic, so total spending rises",
                    "Demand is price elastic, so total spending rises",
                    "Supply must have shifted left by 5%",
                    "Total spending falls because quantity demanded falls",
                ],
            ),
            solver.OCR_ELASTICITY_SPENDING_SCOPE,
        ),
    ],
)
def test_printed_choices_reject_tampered_distractors(context, question, scope):
    prompt, choices = question
    item = _written(
        "economics_ocr",
        kind="multiple_choice",
        marks=1,
        prompt=prompt,
        choices=choices,
        authoring_context=context,
    )
    engine = solver.IndependentSolver()
    result = engine.solve(item, [])
    assert result.verified_scope == scope
    assert result.answer == choices[0]
    with pytest.raises(ValueError, match="OCR"):
        engine.solve({**item, "choices": [*choices[:-1], "Invented option"]}, [])


@pytest.mark.parametrize(
    ("scope", "reason"),
    [
        (solver.AQA_BUBBLE_PASSES_SCOPE, "bubble-sort"),
        (solver.AQA_BINARY_TREE_INORDER_SCOPE, "tree traversal"),
        (solver.AQA_FUNCTIONAL_RESULT_SCOPE, "list calculation"),
        (solver.AQA_BOOLEAN_SIMPLIFICATION_SCOPE, "Boolean expression"),
        (solver.AQA_ASSEMBLY_SHIFT_SCOPE, "assembly program"),
        (solver.AQA_PARTIAL_APPLICATION_SCOPE, "function calls"),
        (solver.AQA_PAPER_ONE_CYCLE_SCOPE, "cycle task"),
        (solver.AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE, "transition credit"),
        (solver.AQA_LINEAR_PROBING_SCOPE, "hash table"),
        (solver.AQA_CIRCULAR_REUSE_SCOPE, "circular queue"),
        (solver.AQA_LOSSLESS_CONSEQUENCE_SCOPE, "lossless compression"),
        (min(solver.AQA_FLOAT_SCOPES), "floating-point"),
        (min(solver.AQA_CPU_APPLICATION_SCOPES), "processor task"),
        (min(solver.AQA_MEDIA_EXPLANATION_SCOPES), "media explanation"),
        (min(solver.AQA_DATABASE_WRITTEN_SCOPES), "database task"),
        (min(solver.AQA_FUNCTIONAL_BANK_WORKLOADS), "functional-programming"),
        (solver.OCR_SPECIALISATION_SCOPE, "recall stem"),
        (solver.OCR_ECONOMICS_IDENTIFICATION_SCOPE, "Extract 1"),
        (solver.OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE, "relationship credit"),
        (solver.OCR_ACTIVITY_COMPARISON_SCOPE, "comparison credit"),
        (min(solver.OCR_ECONOMICS_ESSAY_SCOPES), "essay scheme"),
    ],
)
def test_claiming_a_verified_scope_does_not_bypass_its_credit_checks(scope, reason):
    result = solver.CanonicalSolution(
        item_id="Q",
        answer="Unsupported answer",
        mark_points=["Unsupported answer"],
        verified_scope=scope,
    )
    review = solver.reconcile_solution(
        result,
        {
            "points": [
                {"text": "Different answer", "marks": 1, "assessment_objective": "AO2"}
            ]
        },
    )
    assert not review.passed
    assert any(reason in issue.message for issue in review.issues)


def test_failure_evidence_fingerprints_private_values_even_in_known_slots():
    allowed = {
        "route-in-order": "A → B → C",
        "edges": "2",
        "node-3-parent": "none",
        "node-4-side": "left",
    }
    solution = solver.CanonicalSolution(
        item_id="Q",
        answer="Private response",
        answer_slots={
            **allowed,
            "node-1-parent": "Private answer",
            "node-3-side": "Private side",
            "comment": "Private notes",
        },
    )
    evidence = solver.solution_failure_evidence(
        solution, [solver.ReconciliationIssue(field="answer", message="Private detail")]
    )
    assert "Private" not in str(evidence)
    assert evidence["answer_slots"] == allowed


def test_closed_choice_reconciliation_rejects_a_stale_serialised_answer():
    result = solver.CanonicalSolution(
        item_id="Q",
        answer='{"choice": "Yes"}',
        response_slots=["choice"],
        answer_slots={"choice": "Yes"},
    )
    scheme: dict[str, Any] = {}
    solver.require_solution_matches_scheme(result, scheme, expected_choice="Yes")
    assert not scheme
    stale = result.model_copy(update={"answer": "No"})
    with pytest.raises(solver.GenerationEvidenceError, match="contradicts"):
        solver.require_solution_matches_scheme(stale, scheme, expected_choice="Yes")


def test_plain_choice_reconciliation_preserves_the_original_scheme():
    result = solver.CanonicalSolution(
        item_id="Q", answer="Income rises when demand increases"
    )
    scheme: dict[str, Any] = {"mark_scheme": []}
    solver.require_solution_matches_scheme(
        result, scheme, expected_choice="Income rises when demand increases"
    )
    assert scheme == {"mark_scheme": []}
    review = solver.reconcile_solution(
        result,
        {
            "points": "invalid",
            "closed_answers": {"choice": ["Income rises when demand increases"]},
        },
    )
    assert any("required slot contract" in issue.message for issue in review.issues)


def test_accounting_decision_needs_distinct_reasons_and_verified_amounts():
    facts = ["The dividend is £20."]
    client = CompactClient(
        recommendation="retain",
        reason=" ",
        condition_for_changing="Sell if liquidity falls.",
    )
    with pytest.raises(ValueError, match="incomplete judgement"):
        solver._generate_shareholder_assessment(client, "Q", facts)
    client.answer["reason"] = "The dividend of £20 may offset risk."
    result = solver._generate_shareholder_assessment(client, "Q", facts)
    assert result["steps"] == [
        *facts,
        "Recommendation: retain. The dividend of £20 may offset risk.",
        "Sell if liquidity falls.",
    ]
    client.answer["condition_for_changing"] = "Sell if the dividend falls to £10."
    with pytest.raises(ValueError, match="outside"):
        solver._generate_shareholder_assessment(client, "Q", facts)
    with pytest.raises(ValueError, match="duplicate"):
        solver._generate_linked_accounting_assessment(
            CompactClient(
                usefulness="Lower cost.", limitation="lower cost.", judgement="Switch."
            ),
            "Q",
            "partnership_3",
            facts,
        )


@pytest.mark.parametrize(
    ("rule", "response", "expected"),
    [
        (
            "decision_1",
            dict(
                choice="bookkeeper",
                reason="Save time despite salary costs.",
                condition_for_changing="Switch if costs rise.",
            ),
            "Choose bookkeeper",
        ),
        (
            "decision_2",
            dict(
                recommendation="sell",
                reason="The income may fall.",
                condition_for_changing="Retain if dividends rise.",
            ),
            "Recommendation: sell",
        ),
        (
            "costing_4",
            dict(
                usefulness="More accurate prices.",
                limitation="Extra effort.",
                judgement="Only switch when savings justify it.",
            ),
            "More accurate prices.",
        ),
    ],
)
def test_compact_accounting_links_the_recommendation_to_public_facts(
    rule, response, expected
):
    question = next(
        task.question for task in accounting_tasks() if task.question.rule_id == rule
    )
    client = CompactClient(**response)
    result = solver.IndependentSolver(client).solve(question, [])
    assert expected in result.answer
    assert len(result.steps) > len(response)
    assert len(client.prompts) == 1


@pytest.mark.parametrize(
    "response",
    [
        {},
        complete_solver_response(
            {"answer": {"result": "invalid"}, "mark_points": {"result": "invalid"}}
        ),
    ],
)
def test_malformed_accounting_response_is_rejected_without_numeric_retries(response):
    class Client:
        calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            self.calls += 1
            return response

    item, _ = company_item()
    client = Client()
    with pytest.raises(ValueError, match="invalid solver response envelope"):
        solver.IndependentSolver(client).solve(item, [])
    assert client.calls == 1


def test_invalid_slots_do_not_reach_model():
    client = CompactClient()
    engine = solver.IndependentSolver(client)
    with pytest.raises(ValueError, match="invalid closed response"):
        engine.solve(
            {"number": "Q", "prompt": "Describe", "response_slots": ["a", "a"]}, []
        )
    assert not client.prompts
    with pytest.raises(ValueError, match="no answer"):
        solver.IndependentSolver().solve({"prompt": "Describe"}, [])
    assert not solver._closed_slot_equal("row-A", "2 1", "2 1")
    with pytest.raises(ValueError, match="finite numbers"):
        solver._safe_calculate("cost", {"cost": Decimal("NaN")})


@pytest.mark.parametrize(
    "scope",
    [
        solver.OCR_MARKET_COST_DIAGRAM_SCOPE,
        solver.OCR_MATCH_SUMMARY_SCOPE,
        solver.OCR_FIRST_ABOVE_SCOPE,
    ],
)
def test_truncated_verified_credit_reports_an_issue_without_crashing(scope):
    result = solver.CanonicalSolution(
        item_id="Q",
        answer="Only one point",
        mark_points=["One point"],
        verified_scope=scope,
    )
    review = solver.reconcile_solution(
        result,
        {"points": [{"text": "One point", "marks": 1, "assessment_objective": "AO1"}]},
    )
    assert not review.passed
    assert any(issue.field == "mark_points" for issue in review.issues)


def test_printed_reasoning_must_match_the_evidence_not_just_its_identifier():
    table = {
        "source_id": "Table 1",
        "kind": "ped_data_table",
        "rows": [["Age group", "PED"], ["16-18", "-1.4"], ["Adult", "-0.4"]],
    }
    item = _written(
        "economics_edexcel",
        kind="short_answer",
        marks=4,
        stimulus=table,
        prompt=(
            "Using the age-group coefficients above, explain why demand from "
            "16–18-year-old consumers may be more price responsive than demand from adults."
        ),
    )
    engine = solver.IndependentSolver()
    with pytest.raises(ValueError, match="evidence differs"):
        engine.solve(item, [EvidenceRecord(id="Table 1", text="{}")])
    result = engine.solve(item, [EvidenceRecord(id="Table 1", text=json.dumps(table))])
    assert result.evidence_ids == ["Table 1"]
    assert "1.4" in result.steps[0] and "0.4" in result.steps[0]


def test_unknown_extract_is_not_a_substitute_for_extract_a():
    engine = solver.IndependentSolver(CompactClient(), compact_written=True)
    with pytest.raises(ValueError, match="printed Extract A"):
        engine.solve(
            _written("economics_aqa"),
            [EvidenceRecord(id="Extract D", text="Unrelated text")],
        )


def test_nonempty_context_prevents_compact_answer_route():
    client = CompactClient(
        **complete_solver_response(
            {"answer": "Turnover can rise.", "mark_points": ["Turnover can rise."]}
        )
    )
    engine = solver.IndependentSolver(client, compact_written=True)
    result = engine.solve(
        _written("business_aqa", authoring_context={"objective_subject": "Business"}),
        [],
    )
    assert result.answer == "Turnover can rise."
    assert "Private draft" not in client.prompts[0]


def test_unknown_structure_credit_never_matches_an_empty_rubric():
    assert not cs.aqa_structure_credit_matches("unrecognised-scope", [])
    assert cs.aqa_structure_credit_matches(
        cs.AQA_BINARY_TREE_PROPERTIES_SCOPE,
        [
            "Each non-root node has exactly one parent.",
            "Each node has at most two children.",
        ],
    )


@pytest.mark.parametrize(
    "diagram",
    [
        {},
        {"diagram": None},
        {"diagram": []},
        {"diagram": "Spreadsheet"},
        {"diagram": "Spreadsheet|  |Utility software|Translators"},
    ],
)
def test_classification_requires_two_visible_examples(diagram):
    with pytest.raises(ValueError, match="classification"):
        cs.aqa_classification_public_stimulus(
            {"lines": ["Maintenance examples"], **diagram}
        )


def test_classification_projection_omits_private_category_labels():
    source = {
        "lines": ["Maintenance examples"],
        "diagram": "Spreadsheet|Image editor|Utility software|Translators",
    }
    result = cs.aqa_classification_public_stimulus(source)
    assert "diagram" not in result
    assert "Utility software" not in str(result)
    assert [link["child"] for link in result["links"] if link["parent"] == "1"] == [
        "Spreadsheet",
        "Image editor",
    ]


@pytest.mark.parametrize(
    ("kind", "context", "prompt", "marks"),
    [
        (
            "fibonacci_recursion",
            cs._FUNCTIONAL_PAPER_STEM,
            "State the base case in Program 1.",
            1,
        ),
        (
            "skeleton_analysis",
            cs._AQA_PAPER_ONE_CONVERSION_STEM,
            cs._AQA_PAPER_ONE_CONVERSION_TASK,
            7,
        ),
        (
            "finite_state_machine",
            cs.AQA_PARITY_STEMS[0],
            "Complete the missing transitions in the supplied state-transition table.",
            2,
        ),
    ],
)
def test_malformed_computing_stimulus_cannot_fall_back_to_typed_input(
    kind, context, prompt, marks
):
    item = {
        "kind": kind,
        "context": context,
        "prompt": prompt,
        "marks": marks,
        "stimulus": ["unexpected"],
        "authoring_context": {"cs_input_contract": {"kind": "denary-hex", "value": 10}},
    }
    with pytest.raises(ValueError, match="stimulus"):
        cs.solve_computer_science_contract(item)
