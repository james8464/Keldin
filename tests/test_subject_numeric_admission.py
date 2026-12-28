"""Check public numerical facts and reject ambiguous grading inputs."""

from dataclasses import replace
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

import pytest
from aqaaccountgen.case_data import AccountingSystemCase, ShareholderCase

from Backend.Core import numeric_integrity as numeric
from Backend.Core.subjects import accounting as accounts
from Backend.Core.subjects import selected_response as choices
from Backend.Core.subjects.chemistry import ChemistryPlugin
from Backend.Core.subjects.physics import PhysicsPlugin, compare_physical_answers


@pytest.mark.parametrize(
    ("plugin", "answer", "solution", "visual"),
    [
        (
            ChemistryPlugin(),
            {"answer": "2H2 + O2 → 2H2O", "answer_kind": "chemical-equation"},
            "2H2 + O2 → 2H2O",
            "molecule",
        ),
        (
            PhysicsPlugin(),
            {"answer": 0, "unit": "V"},
            {"value": 0, "unit": "V"},
            "circuit",
        ),
    ],
)
def test_science_item_admission(plugin, answer, solution, visual) -> None:
    item = {"question": "Give the result.", "marks": 1, "topic": "Practical", **answer}
    assert plugin.solve(item) == solution
    assert plugin.render_visual({"kind": visual}) == {"kind": visual}
    invalid_visuals: list[object] = [None, {"kind": []}, {"kind": {}}, {"kind": "film"}]
    for invalid in invalid_visuals:
        with pytest.raises(ValueError, match="unsupported"):
            plugin.render_visual(invalid)
    assert not plugin.validate_item(None).passed
    with pytest.raises(ValueError, match="positive integer"):
        plugin.solve({**item, "marks": True})
    assert plugin.validate_scheme(item, {"mark_points": ["Correct result"]}).passed
    assert not plugin.validate_scheme(item, {"mark_points": [" "]}).passed
    features = plugin.calibration_features(item)
    assert (features["subject"], features["marks"], features["topic"]) == (
        plugin.id,
        1.0,
        "Practical",
    )


@pytest.mark.parametrize(
    ("equation", "message"),
    [
        ("H2 + O2 = H2O", "requires an arrow"),
        ("H2 + -> H2", "invalid equation species"),
        ("H2 + O2 -> H2O", "must be balanced"),
    ],
)
def test_invalid_equation_cannot_be_marking_key(equation: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ChemistryPlugin().solve(
            {
                "question": "Balance",
                "marks": 1,
                "answer_kind": "chemical-equation",
                "answer": equation,
            }
        )


@pytest.mark.parametrize(
    ("candidate", "unit", "figures"),
    [
        ("not a number", "V", 1),
        ("1", "V", True),
        ("1", "V", 1.0),
        ("1", "V", 0),
        ("1", {}, 1),
        (1, "V", 1),
    ],
)
def test_physics_invalid_input_does_not_match(
    candidate: Any, unit: Any, figures: Any
) -> None:
    assert not compare_physical_answers(
        candidate, "1", unit, "V", significant_figures=figures
    )


def test_numeric_contract_requires_finite_complete_results() -> None:
    with pytest.raises(ValueError, match="must be finite"):
        numeric.rounded(Decimal("NaN"), 2)
    with pytest.raises(ValueError, match="every computed role"):
        numeric.numeric_result({"profit": 12}, [], [])
    check = numeric.CheckedNumericOutput(
        role="variance",
        value="10",
        unit="GBP",
        decimal_places=0,
        scheme_pattern=numeric.MONEY,
        sign="variance",
    )
    errors = numeric.check_published_outputs([check], "£10")
    assert any("unsupported unit" in message for message in errors)


@pytest.mark.parametrize(
    ("unit", "text", "valid"),
    [
        ("%", "Accept 2 percent", True),
        ("%", "2%", True),
        ("%", "2 kg", False),
        ("1", "2:1", True),
        ("kg", "2 kg", True),
        ("kg", "2", False),
        ("bytes", "3 bytes", False),
    ],
)
def test_numeric_alternative_verifies_magnitude_and_unit(
    unit: numeric.NumericUnit, text: str, valid: bool
) -> None:
    check = numeric.CheckedNumericOutput(
        role="result",
        value="2",
        unit=unit,
        decimal_places=0,
        scheme_pattern=numeric.NUMBER,
    )
    assert bool(numeric.check_numeric_alternatives([check], [text])) is not valid


def test_alternative_refuses_unparseable_quantity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check = numeric.CheckedNumericOutput(
        role="result",
        value="2",
        unit="kg",
        decimal_places=0,
        scheme_pattern=numeric.NUMBER,
    )
    monkeypatch.setattr(numeric, "_quantity_value", lambda _: None)
    assert numeric.check_numeric_alternatives([check], ["2 kg"])


def test_index_bound_to_every_printed_year() -> None:
    item = {
        "rule_id": "calculation",
        "source_dependency": "external",
        "prompt": "Using the index data for Wales in the extracts, calculate the percentage change from 2024 to 2028. Give your answer to one decimal place.",
        "authoring_context": numeric.percentage_change_context(100, 120),
    }
    source = {
        "chart_labels": [str(y) for y in range(2024, 2029)],
        "chart_values": [100, 105, 110, 115, 120],
    }
    assert numeric.aqa_economics_index_endpoints(item, source) == (100, 120)
    with pytest.raises(ValueError, match="printed 2024"):
        numeric.aqa_economics_index_endpoints(
            item, {**source, "chart_values": [100, 105, True, 115, 120]}
        )


def item_for(contract: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "multiple_choice",
        "marks": 1,
        "choices": ["108.0", "92.0", "8.0", "100.0"],
        "authoring_context": {"selected_response_contract": contract},
    }


def test_selected_response_demands_supported_handler_and_four_choices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    contract = choices.selected_response_contract(
        "index_percentage_increase", inputs={"base": "100", "rate_percent": "8"}
    )
    item = item_for(contract)
    with pytest.raises(ValueError, match="four choices"):
        choices.solve_selected_response({**item, "choices": ["A", "B", "C"]})
    monkeypatch.delitem(choices._OPERATION_HANDLERS, "index_percentage_increase")
    with pytest.raises(ValueError, match="unsupported selected-response"):
        choices.solve_selected_response(item)


def test_selected_response_fails_closed_on_excessive_precision() -> None:
    contract = choices.selected_response_contract(
        "index_percentage_increase", inputs={"base": "1e28", "rate_percent": "8"}
    )
    with pytest.raises(ValueError, match="arithmetic exceeds supported precision"):
        choices.solve_selected_response(item_for(contract))


def test_unknown_diagram_and_duplicate_product_roles() -> None:
    contract = choices.selected_response_contract(
        "economic_shift",
        inputs={
            "scope": "other",
            "curve": "D",
            "direction": "right",
            "x_axis": "Quantity",
            "y_axis": "Price",
        },
    )
    with pytest.raises(ValueError, match="axes"):
        choices.solve_selected_response(item_for(contract))
    prompt = "Product X rises from 20 to 30 units while product X falls from 80 to 68 units. What is the opportunity cost?"
    with pytest.raises(ValueError, match="product roles"):
        choices._validate_opportunity_cost_stem(prompt, {})


def test_row_inputs_cannot_be_reused_for_scalar_questions() -> None:
    row = choices.SelectedResponseRow(label="A")
    with pytest.raises(ValueError, match="incomplete"):
        choices._better_than_target(row)
    contract = choices.SelectedResponseContract(
        operation="highest_productivity",
        unit="classification",
        decimal_places=0,
        rows=[
            choices.SelectedResponseRow(
                label="A", output=Decimal(100), employees=Decimal(5)
            )
        ],
    )
    assert (
        choices.business_choice_printed_source(10, contract)
        == "Factory | Output | Employees\nA | 100 | 5"
    )
    with pytest.raises(ValueError, match="invalid public calculation"):
        choices._solve_ocr_calculation({}, contract, [])


def test_plain_decimal_rejects_currency_and_conversion_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert choices._plain_decimal("£12") is None

    def invalid(_: str) -> Decimal:
        raise InvalidOperation

    monkeypatch.setattr(choices, "Decimal", invalid)
    assert choices._plain_decimal("12") is None


def test_unrecognised_trade_and_variance_explanations_are_not_marked() -> None:
    item = {
        "kind": "analysis",
        "rule_id": "explain_trade",
        "prompt": "Explain the discount.",
        "marks": 6,
        "command_word": "Explain",
    }
    assert accounts.solve_accounting_explanation(item) is None
    variance = {**item, "rule_id": "variance_4"}
    assert accounts.solve_accounting_explanation(variance) is None
    variance["authoring_context"] = {
        "source_question": "14.1",
        "source_data": {"invoice_a_total": 40},
    }
    assert accounts.solve_accounting_explanation(variance) is None


def test_linked_variance_requires_printed_inputs_and_actual_saving() -> None:
    source = dict(
        standard_price_per_kg=10,
        invoice_a_quantity_kg=10,
        invoice_a_total=120,
        invoice_b_quantity_kg=5,
        invoice_b_total=60,
    )
    context = {"source_data": source, "source_question": "14.1"}
    with pytest.raises(ValueError, match="printed variance figures"):
        accounts.accounting_variance_workload(
            {
                "authoring_context": context,
                "kind": "calculation",
                "rule_id": "variance_1",
                "marks": 4,
                "prompt": "Use a standard price of £11.",
            }
        )
    prompt = "State two possible purchasing decisions that could explain Lane's direct-material price variance calculated above. Link each to the difference between its standard and actual price."
    with pytest.raises(ValueError, match="favourable price variance"):
        accounts.solve_accounting_explanation(
            {
                "authoring_context": context,
                "rule_id": "variance_3",
                "marks": 2,
                "kind": "analysis",
                "prompt": prompt,
            }
        )


@pytest.mark.parametrize(
    ("annual", "training", "first", "recurring"),
    [
        (900, 100, "the same", "lower"),
        (1000, 100, "higher", "the same"),
        (1100, 100, "higher", "higher"),
    ],
)
def test_cloud_cost_comparison_separates_training(
    annual: int, training: int, first: str, recurring: str
) -> None:
    source = AccountingSystemCase(
        "Lane", 1000, annual, training, 200, 300
    ).candidate_source()
    result = accounts.linked_accounting_assessment_facts(
        {
            "rule_id": "decision_1",
            "authoring_context": {"source_data": source, "candidate_source": source},
        }
    )
    assert (
        result
        and f"{first} in the first year and {recurring} per year thereafter"
        in result[-1]
    )


def test_matching_comparators_do_not_justify_ranking() -> None:
    case = ShareholderCase.from_chart_values("Lane", [100.0] * 5)
    source = replace(
        case,
        comparator_share_price_pence=case.share_price_end_pence,
        comparator_earnings_per_share_pence=case.earnings_per_share_pence,
        comparator_dividend_per_share_pence=case.dividend_per_share_pence,
    ).candidate_source()
    context = {"source_data": source, "candidate_source": source}
    result = accounts.linked_accounting_assessment_facts(
        {"rule_id": "decision_2", "authoring_context": context}
    )
    assert result and result[1].count("equal to") == 2
    with pytest.raises(ValueError, match="shareholder decision"):
        accounts.linked_accounting_assessment_facts(
            {
                "rule_id": "decision_2",
                "authoring_context": {**context, "source_data": {}},
            }
        )


def test_linked_accounts_and_profit_ratios_cannot_be_substituted() -> None:
    context = {
        "candidate_source": {"retirement": {"year": 2023}, "appropriation": {}},
        "referenced_question_data": {
            "partnership_1": {"source_data": {"year": 2024}},
            "partnership_2": {"source_data": {}},
        },
    }
    with pytest.raises(ValueError, match="linked accounts"):
        accounts.linked_accounting_assessment_facts(
            {"rule_id": "partnership_3", "authoring_context": context}
        )
    data = {
        "period_months": [8, 4],
        "retirement": {"old_profit_sharing_ratio": {"Alex": 2}},
        "profit_sharing_ratios": {"first_period": {"Alex": 3}},
    }
    with pytest.raises(ValueError, match="retirement terms"):
        accounts._appropriation({"source_data": data})


@pytest.mark.parametrize("units", [0, -10, 100])
def test_absorption_charge_binds_to_positive_planned_volume(units: int) -> None:
    source = dict(
        setup_cost_pool=100,
        purchase_order_cost_pool=200,
        total_setups=10,
        total_purchase_orders=10,
        product_setups=2,
        product_purchase_orders=3,
        product_units=5,
    )
    context = {
        "candidate_source": {
            "planned_total_units": units,
            "absorption_overhead_per_unit": "2.50",
        },
        "referenced_question_data": {"costing_1": {"source_data": source}},
    }
    message = "Planned total units" if units <= 0 else "absorption cost"
    with pytest.raises(ValueError, match=message):
        accounts.linked_accounting_assessment_facts(
            {
                "rule_id": "costing_4",
                "authoring_context": context,
                "prompt": "£2.50 per unit at 100 units",
            }
        )


@pytest.mark.parametrize("high", [100, 99])
def test_mixed_cost_solver_and_marking_reject_nonincreasing_volume(high: int) -> None:
    source = dict(
        low_units=100,
        high_units=high,
        low_cost=300,
        high_cost=400,
        units_sold=150,
        selling_price_per_unit=10,
        commission_per_unit=1,
    )
    with pytest.raises(ValueError, match="must exceed"):
        accounts.mixed_cost_marking(source)
    with pytest.raises(ValueError, match="must exceed"):
        accounts._management({"source_data": source}, "contribution")


def test_reconciliation_blocks_insufficient_decimal_precision() -> None:
    source = dict(
        output_units=1,
        standard_minutes_per_unit=13,
        standard_hourly_rate=12,
        actual_hours=2,
        actual_wages=24,
        budgeted_fixed_overhead=100,
        actual_fixed_overhead=99,
    )
    with localcontext() as ctx:
        ctx.prec = 2
        with pytest.raises(ValueError, match="fail to reconcile"):
            accounts._management({"source_data": source}, "variance_2")


def test_income_statement_requires_explicit_rounding_policy() -> None:
    with pytest.raises(ValueError, match="whole-pound policy"):
        accounts._income(
            {
                "source_data": {},
                "adjustment_source_data": {},
                "adjustment_policy": {"round_each_adjustment_to_nearest_pound": 1},
            }
        )
