"""Recompute public economics and accounting data before trusting the marking."""

from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest
from aqaaccountgen.cli import _LIVE_ADAPTER
from pydantic import ValidationError

from Backend.Core.ai_assessment import _tasks
from Backend.Core.subjects import accounting as accounts
from Backend.Core.subjects import economics_contracts as econ


def _calculation(rule, data, prompt):
    return {
        "kind": "calculation",
        "rule_id": rule,
        "prompt": prompt,
        "authoring_context": {
            "source_data": data,
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "numeric_input_contract": accounts.management_input_contract(rule, data),
        },
    }


def _credit(lines):
    return [{"text": line, "marks": 1} for line in lines]


@pytest.mark.parametrize("wages,adverse", [(37, 1), (35, -1), (36, 0)])
def test_repeating_hourly_rate_reconciles_to_actual_wages(wages, adverse):
    source = dict(
        output_units=6,
        standard_minutes_per_unit=30,
        standard_hourly_rate=12,
        actual_hours=3,
        actual_wages=wages,
        budgeted_fixed_overhead=100,
        actual_fixed_overhead=100,
    )
    item = _calculation(
        "variance_2", source, accounts.accounting_labour_variance_facts(source)
    )
    values = accounts.solve_accounting_calculation(item)["numeric_results"]
    assert values["actual_total_cost"] == 100 + wages
    assert values["allowed_total_cost"] == 136
    assert values["labour_rate_variance"] == -adverse
    assert values["labour_efficiency_variance"] == 0
    assert values["net_cost_variance"] == -adverse


def test_non_integral_standard_hours_are_costed_before_rounding():
    source = dict(
        output_units=10,
        standard_minutes_per_unit=10,
        standard_hourly_rate=12,
        actual_hours=2,
        actual_wages=24,
        budgeted_fixed_overhead=100,
        actual_fixed_overhead=99,
    )
    item = _calculation(
        "variance_2", source, accounts.accounting_labour_variance_facts(source)
    )
    values = accounts.solve_accounting_calculation(item)["numeric_results"]
    assert values["standard_labour_cost"] == 20
    assert values["labour_efficiency_variance"] == -4
    assert values["fixed_overhead_expenditure_variance"] == 1
    assert values["net_cost_variance"] == -3


def test_contribution_calculation_binds_each_printed_figure_and_credit():
    data = dict(
        units_sold=1200,
        selling_price_per_unit=10,
        variable_cost_per_unit=4,
        fixed_cost=2600,
    )
    stem = "A firm expects to sell 1,200 units at £10 each. Variable cost is £4 per unit and fixed cost is £2,600. Calculate total contribution and profit. Show all workings."
    item = _calculation("contribution", data, stem)
    item["marks"] = 6
    credit = [
        "Method: contribution per unit = selling price per unit − variable cost per unit.",
        "Contribution per unit: £10 − £4 = £6.",
        "Method: total contribution = contribution per unit × units sold.",
        "Total contribution: £6 × 1,200 = £7,200.",
        "Method: profit = total contribution − fixed cost.",
        "Profit: £7,200 − £2,600 = £4,600.",
    ]
    item["structured_mark_scheme"] = _credit(credit)
    result = accounts.accounting_contribution_workload(item)
    assert result["numeric_results"] == {
        "contribution_per_unit": 6,
        "contribution": 7200,
        "profit": 4600,
    }
    accounts.verify_accounting_contribution_credit(item)
    with pytest.raises(ValueError, match="printed contribution inputs"):
        accounts.accounting_contribution_workload(
            {**item, "prompt": stem.replace("£4", "£5")}
        )
    for key, wrong in [
        ("text", credit[-1].replace("4,600", "4,700")),
        ("marks", 2),
        ("marks", 0),
    ]:
        bad = deepcopy(item)
        bad["structured_mark_scheme"][-1][key] = wrong
        with pytest.raises(ValueError, match="Contribution marking"):
            accounts.verify_accounting_contribution_credit(bad)


@pytest.fixture
def budget():
    data = dict(
        sales_receipts=10000,
        variable_cost_payments=5500,
        fixed_cost_payments=5000,
        opening_cash=100,
        capital_payment=600,
    )
    item = _calculation(
        "budget", data, accounts.accounting_budget_prompt("Smith & Co", data)
    )
    item["authoring_context"]["independent_solver_instructions"] = [
        accounts.BUDGET_PUBLIC_ASSUMPTIONS
    ]
    item["marks"] = 8
    item["structured_mark_scheme"] = _credit(accounts.accounting_budget_marking(data))
    return item


def test_capital_payment_reduces_cash_but_not_profit(budget):
    result = accounts.accounting_budget_workload(budget)
    assert result["numeric_results"] == dict(
        contribution=4500, budgeted_profit=-500, net_cash_flow=-1100, closing_cash=-1000
    )
    assert (
        budget["structured_mark_scheme"][-1]["text"]
        == "Closing cash: £100 + (−£1,100) = −£1,000."
    )
    accounts.verify_accounting_budget_credit(budget)


@pytest.mark.parametrize(
    "change", ["credit", "marks", "prompt", "assumptions", "duplicate"]
)
def test_budget_credit_requires_complete_source_and_calculations(budget, change):
    rows = budget["structured_mark_scheme"]
    if change == "credit":
        rows[-1]["text"] = rows[-1]["text"].replace("−£1,000", "£1,000")
    elif change == "marks":
        rows[-1]["marks"] = 2
    elif change == "prompt":
        budget["prompt"] = budget["prompt"].replace("£600", "£601")
    elif change == "assumptions":
        budget["authoring_context"]["independent_solver_instructions"] = []
    else:
        rows[-1] = rows[-2]
    with pytest.raises(ValueError, match=r"(?i)budget"):
        accounts.verify_accounting_budget_credit(budget)


@pytest.mark.parametrize(
    "bad,reason",
    [
        (True, "numeric"),
        ("120", "numeric"),
        (float("inf"), "finite"),
        (float("nan"), "finite"),
        (-1, "non-negative"),
    ],
)
def test_source_rejects_invalid_currency_amounts(bad, reason):
    data = dict(
        units_sold=100,
        selling_price_per_unit=10,
        variable_cost_per_unit=5,
        fixed_cost=bad,
    )
    with pytest.raises(ValueError, match=reason):
        accounts.solve_accounting_calculation(
            _calculation("contribution", data, "Test")
        )


def test_mixed_cost_negative_fixed_charge_is_impossible():
    data = dict(
        low_units=100,
        high_units=200,
        low_cost=300,
        high_cost=800,
        units_sold=150,
        selling_price_per_unit=12,
        commission_per_unit=2,
    )
    stem = accounts.mixed_cost_facts(data)
    with pytest.raises(ValueError, match="negative fixed"):
        accounts.solve_accounting_calculation(_calculation("contribution", data, stem))
    with pytest.raises(ValueError, match="printed contribution inputs"):
        accounts.verify_accounting_contribution_credit(
            _calculation("contribution", data, stem.replace("£300", "£302"))
        )
    with pytest.raises(ValueError, match="Invalid production cost"):
        accounts.mixed_cost_facts({**data, "units_sold": 201})
    with pytest.raises(ValueError, match="Incomplete production cost"):
        accounts.mixed_cost_facts({})


@pytest.mark.parametrize(
    "context,reason",
    [
        (None, "authoring context"),
        ({}, "referenced question data"),
        ({"referenced_question_data": {}}, "company statement inputs"),
        (
            {"referenced_question_data": {"company_statement": {}}},
            "calculation is incomplete",
        ),
    ],
)
def test_adjustment_cannot_start_from_an_incomplete_statement(context, reason):
    with pytest.raises(ValueError, match=reason):
        accounts.derive_accounting_open_response_context(
            dict(rule_id="company_adjustment", authoring_context=context)
        )


def test_manual_inputs_require_exact_units_and_positive_observations():
    data = dict(
        invoice_a_quantity_kg=20,
        invoice_b_quantity_kg=15,
        invoice_a_total=110,
        invoice_b_total=80,
        standard_price_per_kg=5,
    )
    with pytest.raises(ValueError, match="incomplete"):
        accounts.invoice_variance_facts({})
    with pytest.raises(ValueError, match="rounding policy"):
        accounts.invoice_variance_facts({**data, "invoice_a_quantity_kg": 1.5})
    with pytest.raises(ValueError, match="positive"):
        accounts.invoice_variance_facts({**data, "invoice_b_total": 0})
    with pytest.raises(ValueError, match="Incomplete"):
        accounts.accounting_labour_variance_facts({"output_units": 1})
    with pytest.raises(ValueError, match="positive"):
        accounts.accounting_labour_variance_facts(
            dict(
                output_units=10,
                standard_minutes_per_unit=30,
                standard_hourly_rate=12,
                actual_hours=0,
                actual_wages=10,
                budgeted_fixed_overhead=9,
                actual_fixed_overhead=10,
            )
        )
    with pytest.raises(ValueError, match="incomplete"):
        accounts.management_input_contract("budget", {})


@pytest.fixture(scope="module")
def cases():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    records = {}
    targets = {
        "partnership_1",
        "partnership_2",
        "partnership_3",
        "costing_1",
        "costing_3",
        "costing_4",
        "decision_1",
        "decision_2",
        "variance_1",
        "variance_2",
    }
    for number in ["1", "2"]:
        paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule(number), syllabus, 26080100)
        for task in _tasks(paper, {topic.id: topic for topic in syllabus.topics}):
            if task.question.rule_id in targets:
                records[task.question.rule_id] = (
                    task.question.model_dump(mode="json"),
                    task.option.model_dump(mode="json"),
                )
    assert set(records) == targets
    return records


@pytest.mark.parametrize(
    "rule", ["decision_1", "decision_2", "costing_4", "partnership_3"]
)
def test_decision_rejects_case_substitution(cases, rule):
    item, option = deepcopy(cases[rule])
    accounts.verify_linked_accounting_assessment(item, option)
    if rule == "costing_4":
        option["questions"] = []
    else:
        item["authoring_context"]["candidate_source"]["unexpected"] = "other"
    with pytest.raises(ValueError, match=r"different printed|differs from the printed"):
        accounts.verify_linked_accounting_assessment(item, option)


@pytest.mark.parametrize(
    "rule", ["costing_1", "costing_3", "partnership_1", "partnership_2"]
)
def test_fixed_methods_must_belong_to_the_printed_case(cases, rule):
    item, option = deepcopy(cases[rule])
    scope, result = accounts.accounting_fixed_calculation_workload(item, option)
    assert scope and result["numeric_results"]
    if rule == "costing_3":
        assert result["answer"]["ranked_first"] == "Equal priority"
    with pytest.raises(ValueError, match="published calculation methods"):
        accounts.accounting_fixed_calculation_workload(
            {**item, "mark_scheme": []}, option
        )
    if rule.startswith("costing"):
        item["prompt"] = "Different inputs."
    else:
        item["authoring_context"]["source_data"]["unprinted"] = 20
    with pytest.raises(ValueError, match="printed"):
        accounts.accounting_fixed_calculation_workload(item, option)
    item["authoring_context"]["preserve_prompt"] = False
    assert accounts.accounting_fixed_calculation_workload(item, option) is None


@pytest.mark.parametrize("rule", ["variance_1", "variance_2"])
def test_variance_requires_the_public_source_and_current_units(cases, rule):
    item, _ = deepcopy(cases[rule])
    with pytest.raises(ValueError, match="printed"):
        accounts.solve_accounting_calculation({**item, "prompt": "Missing facts"})
    item["authoring_context"]["numeric_input_contract"]["inputs"] = {}
    with pytest.raises(ValueError, match="stale or inconsistent"):
        accounts.solve_accounting_calculation(item)


def test_no_labour_hours_rejected_before_division(cases):
    item, _ = deepcopy(cases["variance_2"])
    context = item["authoring_context"]
    context["source_data"]["actual_hours"] = 0
    with pytest.raises(ValueError, match="positive"):
        accounts.solve_accounting_calculation(item)
    with pytest.raises(ValueError, match="actual_hours must be positive"):
        accounts._management(context, "variance_2")


@pytest.mark.parametrize("source", [None, {}, {"invalid": True}])
def test_unverified_source_cannot_claim_the_variance_workload(source):
    item = dict(
        kind="calculation",
        rule_id="variance_2",
        marks=7,
        authoring_context={"source_data": source},
    )
    assert accounts.accounting_variance_workload(item) is None


@pytest.mark.parametrize(
    "value,expected",
    [
        ("-0.01", "An inferior good"),
        ("0", "An income-neutral good"),
        ("0.99", "A normal necessity"),
        ("1", None),
        ("+1.01", "A normal luxury"),
        ("1.00000000000000001", "A normal luxury"),
    ],
)
def test_income_elasticity_classification_boundaries(value, expected):
    labels = [
        "A normal necessity",
        "An inferior good",
        "A normal luxury",
        "An income-neutral good",
    ]
    question = "How is the product classified by its response to income?"
    prompt = f"A product has an income elasticity of demand of {value}. {question}"
    answer = econ.ocr_income_elasticity_work(prompt, labels)
    if expected is None:
        assert answer is None
    else:
        assert answer and answer[0] == expected
    assert econ.ocr_income_elasticity_work(prompt, labels[:3]) is None
    assert econ.ocr_income_elasticity_work(question, labels) is None


def test_inferior_good_can_be_deduced_from_demand_behavior():
    labels = [
        "A normal necessity",
        "An inferior good",
        "A normal luxury",
        "An income-neutral good",
    ]
    prompt = "A household buys less of a product as its income rises, other things being equal. How is the product classified by its response to income?"
    result = econ.ocr_income_elasticity_work(prompt, labels)
    assert result and result[0] == "An inferior good"


@pytest.mark.parametrize(
    "builder",
    [
        econ.ocr_pollution_output_choice,
        econ.ocr_marginal_cost_choice,
        econ.ocr_interest_rate_choice,
        econ.ocr_trade_adjustment_choice,
        econ.ocr_trade_elasticity_choice,
        econ.ocr_monopsony_choice,
    ],
)
def test_economics_scenario_rejects_out_of_scope_wording(builder):
    with pytest.raises(ValueError):
        builder("Unrelated")


@pytest.mark.parametrize(
    "operation,prompt,options",
    [
        (
            econ.ocr_circular_flow_work,
            "Which is classified as a withdrawal in the circular flow of income?",
            [
                "Firms buying new equipment",
                "Households putting income into savings",
                "Foreign buyers buying exports",
                "The government paying contractors for road repairs",
            ],
        ),
        (
            econ.ocr_automatic_stabiliser_work,
            "Which change is an automatic fiscal stabiliser during a recession?",
            [
                "The government brings forward a planned construction project",
                "Income tax receipts fall under the existing tax schedule",
                "The central bank votes to cut its policy rate",
                "Parliament increases the income tax threshold",
            ],
        ),
    ],
)
def test_circular_flow_and_stabilisers_require_one_unambiguous_choice(
    operation, prompt, options
):
    result = operation(prompt, options)
    assert result and result[0] == options[1]
    assert operation(prompt, options[:3]) is None
    assert operation(prompt, [*options[:3], options[0]]) is None


@pytest.mark.parametrize("normative", [True, False])
def test_evidence_and_value_judgements_must_have_a_unique_key(normative):
    prompt = (
        "Which statement makes a value judgement?"
        if normative
        else "Which statement can be tested against reported evidence?"
    )
    judgements = [
        "Taxes should be cut.",
        "A wage increase would be fairer.",
        "Every worker deserves a bonus.",
    ]
    facts = ["Exports increased.", "Output grew.", "Imports fell."]
    selected, other = (judgements, facts) if normative else (facts, judgements)
    choices = [*other, selected[0]]
    result = econ.ocr_value_judgement_work(prompt, choices)
    assert result and result[0] == selected[0]
    assert econ.ocr_value_judgement_work(prompt, other) is None
    assert econ.ocr_value_judgement_work(prompt, other[:2] + selected[:2]) is None
    assert econ.ocr_value_judgement_work("Other task", choices) is None


@pytest.mark.parametrize(
    "values,comparison",
    [
        ([99, 99], "unchanged"),
        ([100.2, 101.4], "1.2 index points higher"),
        ([100.5, 98], "2.5 index points lower"),
        ([100, True], None),
        ([100, float("inf")], None),
        ([100], None),
    ],
)
def test_activity_index_uses_signed_differences_not_percentages(values, comparison):
    figure = dict(
        number="1",
        labels=["2022", "2023"],
        series=[{"label": "Activity index", "values": values}],
    )
    prompt = econ.OCR_ACTIVITY_COMPARISON_PROMPT.format(first="2022", last="2023")
    result = econ.ocr_activity_comparison_work(prompt, figure)
    if comparison:
        assert result and comparison in result[1]
    else:
        assert result is None


def test_policy_and_activity_extracts_require_both_identified_sources():
    with pytest.raises(ValueError, match="printed Extract 1"):
        econ.ocr_economics_policy_facts("Extract 2: Something else")
    with pytest.raises(ValueError, match="limitation"):
        econ.ocr_economics_policy_facts(
            "Extract 1: Policy-makers considered a grant. Supporters predicted growth."
        )
    with pytest.raises(ValueError, match="two printed extracts"):
        econ.ocr_economics_activity_readings("micro-1", [])
    extracts = [
        f"Extract {n}: An index of output per unit of scarce land and skilled labour changed from 95.5 to 101."
        for n in (2, 3)
    ]
    prompt = econ.ocr_economics_activity_prompt("micro-1")
    with pytest.raises(ValueError, match="Extract 2"):
        econ.ocr_economics_activity_work(prompt, extracts)
    assert econ.ocr_economics_activity_work("Other task", extracts) is None


@pytest.mark.parametrize(
    "cause,observation,curve,direction,expected",
    [
        (
            "an increase in consumer demand",
            "stronger demand, while productive capacity is unchanged",
            "D",
            "right",
            "both equilibrium price and quantity rise",
        ),
        (
            "entry by new firms",
            "several entrants plan to expand capacity",
            "S",
            "right",
            "equilibrium price falls and quantity rises",
        ),
        (
            "an increase in autonomous investment",
            "Autonomous investment has increased",
            "AD",
            "right",
            "are higher",
        ),
        (
            "a fall in business and consumer confidence",
            "Business confidence and household consumption have fallen",
            "AD",
            "left",
            "are lower",
        ),
    ],
)
def test_shock_diagrams_bind_direction_to_case_and_outcome(
    cause, observation, curve, direction, expected
):
    outcome = (
        "real output and the price level in the short run"
        if curve == "AD"
        else "equilibrium price and quantity"
    )
    prompt = f"With the help of a correctly labelled diagram and using the extracts about Alpha, explain how {cause} is likely to affect {outcome} in Alpha."
    model, steps = econ.aqa_economics_diagram(prompt, observation)
    assert model["curve"] == curve and model["direction"] == direction
    assert model["y_axis"] == ("Price level" if curve == "AD" else "Price")
    assert expected in steps[-1]
    assert econ.aqa_economics_diagram(prompt, "Unrelated evidence.") is None
    with pytest.raises(ValueError, match="explicit marked effect"):
        econ.verify_aqa_economics_diagram_credit({}, model)


@pytest.mark.parametrize(
    "stem,expected",
    [
        (
            "effective supply-side investment can raise productivity and productive capacity in Alpha",
            (("output per worker", "increase"), ("productive capacity", "increase")),
        ),
        ("lower search costs reduce information failure", (("demand", "increase"),)),
        (
            "higher productivity lowers average cost and can raise profit",
            (("average cost", "decrease"), ("profit", "increase")),
        ),
        (
            "the multiplier makes the final increase in aggregate demand",
            (("aggregate demand", "increase"),),
        ),
        ("a depreciation can raise net exports", (("net exports", "increase"),)),
        (
            "higher interest rates affect consumption",
            (("credit-financed consumption and investment", "decrease"),),
        ),
        (
            "lower barriers to entry affect incumbents",
            (("the threat of entry", "increase"),),
        ),
        (
            "weaker aggregate demand affects unemployment",
            (
                ("real output", "decrease"),
                ("demand-deficient unemployment", "increase"),
            ),
        ),
    ],
)
def test_economic_causal_chains_preserve_every_direction(stem, expected):
    assert econ.aqa_economics_extract_outcomes("Explain how " + stem) == expected


def test_unrecognised_or_incomplete_evidence_does_not_infer_a_causal_chain():
    with pytest.raises(ValueError, match="Unrecognised"):
        econ.aqa_economics_extract_outcomes("Describe the graph.")
    with pytest.raises(ValueError, match="case facts"):
        econ.aqa_economics_extract_fact("Extract A: No matching observation.")
    assert econ._aqa_multiplier_changes("Missing case", "") is None
    assert (
        econ._aqa_multiplier_changes(
            "firms report spare capacity and a stable short-run aggregate supply schedule",
            "",
        )
        is None
    )
    assert econ._aqa_exchange_changes("Missing case", "") is None
    assert (
        econ._aqa_exchange_changes(
            "export and import demand become more price responsive after existing contracts expire",
            "",
        )
        is None
    )


def _series(kind, unit, values):
    return econ.EconomicsSource(
        kind=kind,
        source_id="observations",
        labels=[str(i) for i in range(len(values))],
        unit=unit,
        values=values,
    )


@pytest.mark.parametrize(
    "kind,unit,values,marks,number,display_unit",
    [
        ("household_savings_line_chart", "%", [4, 9, 1, 6], 2, 8, "percentage points"),
        ("current_account_line_chart", "%", [-2.1, -4.8], 2, 2.7, "percentage points"),
        ("exchange_rate_index_chart", "index", [80, 100], 2, 25, "%"),
        ("terms_of_trade_index_chart", "index", [125, 150], 2, 20, "%"),
        ("inequality_line_chart", "1", [0.8, 0.6], 2, 0.2, "1"),
        ("inequality_line_chart", "1", [0.8, 0.6], 4, 25, "%"),
        ("gdp_growth_bar_chart", "%", [3, 6, -1], 2, -4, "percentage points"),
    ],
)
def test_series_changes_use_the_correct_denominator_and_units(
    kind, unit, values, marks, number, display_unit
):
    result = econ.calculation(_series(kind, unit, values), marks)
    assert list(result["numeric_results"].values()) == [number]
    assert result["numeric_checks"][0]["unit"] == display_unit


@pytest.mark.parametrize(
    "kind,unit,values,reason",
    [
        ("current_account_line_chart", "%", [-1, 2], "deficit"),
        ("inequality_line_chart", "1", [0.3, 1.01], "Gini"),
        ("exchange_rate_index_chart", "index", [100, 0], "positive"),
        ("household_savings_line_chart", "index", [100, 102], "wrong units"),
        ("terms_of_trade_index_chart", "index", [101], "missing observations"),
    ],
)
def test_series_rejects_data_inconsistent_with_the_requested_measure(
    kind, unit, values, reason
):
    with pytest.raises(ValueError, match=reason):
        econ.calculation(_series(kind, unit, values), 2)


def test_decimal_series_and_table_shapes_are_required():
    with pytest.raises(ValidationError, match="not both"):
        econ.SourceCell(text="price", number=Decimal("1"))
    with pytest.raises(ValidationError, match="matching labels"):
        econ.EconomicsSource(source_id="s", kind="k", labels=["A"], values=[1, 2])
    with pytest.raises(ValidationError, match="rectangular"):
        econ.EconomicsSource(
            source_id="s", kind="k", rows=[[econ.SourceCell(text="a")], []]
        )
    source = _series("terms_of_trade_index_chart", "index", [100, 120])
    with pytest.raises(ValueError, match="unsupported"):
        econ.calculation_prompt(source, 7)
    with pytest.raises(ValueError, match="unrecognised"):
        econ.paper_three_extracts("C", ["one"] * 5)


@pytest.mark.parametrize(
    "kind,marks,rows,reason",
    [
        (
            "pes_data_table",
            4,
            [["", "PES coefficient"], ["Urban", ""], ["Rural", ""]],
            "percentage input",
        ),
        (
            "income_tax_schedule_table",
            2,
            [["", "", "Marginal rate"], ["", "", ""], ["Higher", "", ""]],
            "additional-income",
        ),
        (
            "wage_rate_table",
            4,
            [["", "Monthly wage"], ["2021", ""], ["2024", ""]],
            "source role",
        ),
        ("development_data_table", 2, [["HDI"]], "source role is missing"),
    ],
)
def test_numeric_source_cannot_substitute_an_unrelated_quantity(
    kind, marks, rows, reason
):
    source = econ.EconomicsSource(
        kind=kind,
        source_id="table",
        rows=[[econ.SourceCell(text=t) for t in row] for row in rows],
    )
    with pytest.raises(ValueError, match=reason):
        econ.calculation(source, marks)


@pytest.mark.parametrize("minutes", [1, 19, 61])
def test_recurring_standard_pay_reconciles_before_currency_display(minutes):
    source = dict(
        output_units=1,
        standard_minutes_per_unit=minutes,
        standard_hourly_rate=1,
        actual_hours=1,
        actual_wages=1,
        budgeted_fixed_overhead=100,
        actual_fixed_overhead=100,
    )
    item = _calculation(
        "variance_2", source, accounts.accounting_labour_variance_facts(source)
    )
    solution = accounts.solve_accounting_calculation(item)
    values = {row["role"]: Decimal(row["value"]) for row in solution["numeric_checks"]}
    assert values["labour_efficiency_variance"] == Decimal(minutes - 60) / 60
    assert values["net_cost_variance"] == values["labour_efficiency_variance"]
    assert values["allowed_total_cost"] == Decimal(6000 + minutes) / 60
