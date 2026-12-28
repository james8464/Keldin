# Derive accounting answers from the figures supplied to the candidate.

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from Backend.Core.numeric_integrity import (
    MONEY,
    NUMBER,
    NumericOutput,
    NumericUnit,
    numeric_result,
)

BUDGET_PUBLIC_ASSUMPTIONS = (
    "Assume sales receipts equal revenue earned in this budget period, and "
    "variable- and fixed-cost payments equal expenses incurred in it. "
    "There are no inventory changes, accruals, prepayments or non-cash charges. "
    "The capital payment purchases a non-current asset; there are no other transactions."
)


ACCOUNTING_TRADE_DISCOUNT_SCOPE = "accounting-trade-discount-reasons-v1"
ACCOUNTING_ASSET_EXTRACT_SCOPE = "accounting-non-current-asset-extract-v1"
ACCOUNTING_SCARCE_LABOUR_SCOPE = "accounting-scarce-labour-ranking-v1"
ACCOUNTING_ACTIVITY_COST_SCOPE = "accounting-activity-based-overhead-v1"
ACCOUNTING_INSPECTION_DRIVER_SCOPE = "accounting-inspection-driver-v1"
ACCOUNTING_INSPECTION_TASK = (
    "inspectors check the same number of items from two product lines. "
    "Items from one line take longer to check. Inspectors are paid for their time. "
    "State one suitable cost driver for allocating inspection costs between the two lines."
)
ACCOUNTING_PARTNERSHIP_ASSESSMENT_SCOPE = "accounting-partnership-assessment-v1"
ACCOUNTING_COSTING_ASSESSMENT_SCOPE = "accounting-costing-assessment-v1"
ACCOUNTING_SHAREHOLDER_ASSESSMENT_SCOPE = "accounting-shareholder-assessment-v1"
ACCOUNTING_SYSTEM_ASSESSMENT_SCOPE = "accounting-system-assessment-v1"
ACCOUNTING_RETIREMENT_SCOPE = "accounting-retirement-accounts-v1"
ACCOUNTING_APPROPRIATION_SCOPE = "accounting-profit-appropriation-v1"
ACCOUNTING_LEDGER_CONTROL_SCOPE = "accounting-sales-ledger-control-v1"
ACCOUNTING_SALES_ACCOUNT_SCOPE = "accounting-sales-account-v1"
ACCOUNTING_EMPLOYEE_ASSESSMENT_SCOPE = "accounting-employee-assessment-v1"
ACCOUNTING_INCOME_STATEMENT_SCOPE = "accounting-income-statement-v1"
ACCOUNTING_SPECIAL_ORDER_CONTEXT = "The special order has a positive contribution but needs machine time already reserved for regular customers."
ACCOUNTING_SPECIAL_ORDER_SCOPE = "accounting-special-order-opportunity-cost-v1"
ACCOUNTING_PURCHASE_DECISIONS_SCOPE = "accounting-purchase-decisions-v1"
ACCOUNTING_VARIANCE_INVESTIGATION_SCOPE = "accounting-variance-investigation-v1"
ACCOUNTING_STANDARDS_SCOPE = "accounting-standards-investor-comparison-v1"
ACCOUNTING_STANDARDS_PROMPT = (
    "Explain one benefit to investors of companies preparing financial "
    "statements in accordance with accounting standards."
)


ACCOUNTING_TRADE_ENTRY_SCOPE = "accounting-trade-discount-entry-v1"
ACCOUNTING_TRADE_ENTRY_PROMPT = (
    "Explain two reasons why a credit sale is entered in the sales day book "
    "after deducting trade discount. Explain the double entry and the effect "
    "of using the list price on each account. Ignore VAT."
)


_TRADE_DISCOUNT_PROMPT = re.compile(
    r"Explain two reasons why (?P<business>[\w '&-]+) might offer this customer a trade "
    r"discount only on orders of at least (?P<threshold>[0-9]+) cases\. The customer usually "
    r"orders (?P<usual>[0-9]+) cases at a time\. The same van and driver can deliver up "
    r"to (?P<capacity>[0-9]+) cases in one trip at the same delivery cost\. Use these facts "
    r"in your answer\."
)


def solve_accounting_explanation(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("rule_id") == "costing_2":
        return _solve_inspection_driver(item)
    if item.get("rule_id") in {"variance_3", "variance_4"}:
        return _solve_linked_variance_explanation(item)
    if (
        item.get("kind") != "analysis"
        or str(item.get("command_word", "")).casefold() != "explain"
        or item.get("source_references")
    ):
        return None
    if item.get("rule_id") == "limitation":
        return _solve_special_order_explanation(item)
    if item.get("rule_id") != "explain_trade" or item.get("marks") != 6:
        return _solve_standards_explanation(item)
    if item.get("prompt") == ACCOUNTING_TRADE_ENTRY_PROMPT:
        steps = [
            "The customer never owes the trade discount, so debit the receivable with the invoice amount after the discount.",
            "Using list price inflates the debtor balance and risks an excessive request for payment.",
            "Credit sales with the agreed net price. The discount is already deducted, so no separate discount expense arises.",
            "Using list price would inflate revenue and gross profit because the extra amount was never earned.",
        ]
        return {
            "answer": "\n".join(steps),
            "steps": steps,
            "mark_points": steps,
            "evidence_ids": [],
            "verified_scope": ACCOUNTING_TRADE_ENTRY_SCOPE,
        }
    match = _TRADE_DISCOUNT_PROMPT.fullmatch(str(item.get("prompt", "")))
    if match is None:
        return None
    threshold, usual, capacity = (
        int(match[group]) for group in ("threshold", "usual", "capacity")
    )
    if not 0 < usual < threshold <= capacity:
        raise ValueError(
            "The printed order threshold must be above the usual order and fit one delivery"
        )
    steps = [
        f"The usual order of {usual} cases is below the {threshold}-case threshold, so a lower eligible unit price could encourage a larger order.",
        f"An order just qualifying would sell {threshold - usual} more cases, increasing sales volume.",
        f"Both order sizes fit one trip because {threshold} does not exceed the van's {capacity}-case capacity.",
        "The larger order spreads the same trip cost over more cases, reducing delivery cost per case.",
    ]
    return {
        "answer": "Sales volume: "
        + " ".join(steps[:2])
        + "\nDelivery cost per case: "
        + " ".join(steps[2:]),
        "steps": steps,
        "mark_points": steps,
        "evidence_ids": [],
        "verified_scope": ACCOUNTING_TRADE_DISCOUNT_SCOPE,
    }


def _solve_inspection_driver(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "analysis"
        or item.get("marks") != 1
        or item.get("command_word") != "State"
        or item.get("source_references")
        or not re.fullmatch(
            r"At [\w &’'-]+, " + re.escape(ACCOUNTING_INSPECTION_TASK),
            str(item.get("prompt", "")),
        )
    ):
        return None
    answer = "Total inspection time for each product line."
    return {
        "answer": answer,
        "steps": [
            "Identify paid inspection time as the cost driver: the two lines have equal inspection counts but require different inspection times."
        ],
        "mark_points": [answer],
        "evidence_ids": [],
        "verified_scope": ACCOUNTING_INSPECTION_DRIVER_SCOPE,
    }


def _solve_standards_explanation(
    item: dict[str, Any],
) -> dict[str, Any] | None:
    if (
        item.get("rule_id") != "frc"
        or item.get("marks") != 3
        or item.get("prompt") != ACCOUNTING_STANDARDS_PROMPT
    ):
        return None
    # One defensible route through the open question. The causal links are
    # independently derived from comparing figures prepared on a common basis.
    steps = [
        "Applying consistent recognition and measurement rules makes the figures comparable between companies.",
        "Investors can use the more comparable figures to assess relative performance and make better-informed investment decisions.",
    ]
    return {
        "answer": " ".join(steps),
        "steps": steps,
        "mark_points": steps,
        "evidence_ids": [],
        "verified_scope": ACCOUNTING_STANDARDS_SCOPE,
    }


def _solve_special_order_explanation(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("marks") != 3 or not re.fullmatch(
        r"Explain one limitation of using contribution alone when deciding whether "
        r"[\w &’'-]+ should accept a special order\.",
        str(item.get("prompt", "")).removesuffix(
            " " + ACCOUNTING_SPECIAL_ORDER_CONTEXT
        ),
    ):
        return None
    steps = [
        "The special order's contribution deducts its variable costs but does not measure the opportunity cost of using scarce capacity.",
        "If accepting the order displaces more profitable regular sales, the lost contribution can exceed the order's contribution. A positive contribution would then still leave overall profit lower.",
    ]
    return {
        "answer": " ".join(steps),
        "steps": steps,
        "mark_points": steps,
        "evidence_ids": [],
        "verified_scope": ACCOUNTING_SPECIAL_ORDER_SCOPE,
    }


def accounting_asset_extract_source(
    item: dict[str, Any], option: dict[str, Any]
) -> tuple[str, ...]:
    from aqaaccountgen.case_data import NonCurrentAssetCase

    case = NonCurrentAssetCase.from_chart_values(
        option["title"], option["chart_values"]
    )
    public = case.authoring_context()
    context = item.get("authoring_context") or {}
    fields = (
        "opening_balances",
        "transactions_at_start_of_year",
        "depreciation_policy",
    )
    if any(context.get(field) != public[field] for field in fields):
        raise ValueError(
            "The printed non-current asset data differs from the solver inputs"
        )
    return case.candidate_context()


def accounting_sales_ledger_source(
    item: dict[str, Any], option: dict[str, Any]
) -> tuple[str, ...]:
    from aqaaccountgen.case_data import SalesLedgerCase

    case = SalesLedgerCase.from_chart_values(option["title"], option["chart_values"])
    public = (
        case.ledger_authoring_context()
        if item.get("rule_id") == "ledger_calculation"
        else case.sales_account_authoring_context()
    )
    context = item.get("authoring_context") or {}
    if any(
        context.get(field) != public[field]
        for field in ("source_data", "required_entries")
    ):
        raise ValueError("The printed sales journals differ from the solver inputs")
    return case.candidate_context()


def accounting_income_statement_source(
    item: dict[str, Any], option: dict[str, Any]
) -> tuple[str, ...]:
    from aqaaccountgen.case_data import IncomeStatementCase

    case = IncomeStatementCase.from_chart_values(
        option["title"], option["chart_values"]
    )
    public = case.authoring_context()
    context = item.get("authoring_context") or {}
    fields = ("source_data", "adjustment_source_data", "adjustment_policy")
    if any(context.get(field) != public[field] for field in fields):
        raise ValueError(
            "The printed income-statement data differs from the solver inputs"
        )
    return case.candidate_context()


def accounting_employee_assessment_prompt(business: str) -> str:
    return f"Assess the usefulness of the income statement from 14.1 to {business}'s employees."


def accounting_employee_facts(amounts: dict[str, float]) -> list[str]:
    return [
        f"Profit for the year after both corrections is £{amounts['profit_for_year']:,.0f}.",
        f"The write-off of £{amounts['irrecoverable_debt']:,.0f} and the supplier invoice of "
        f"£{amounts['supplier_invoice']:,.0f} are expenses that reduce profit.",
    ]


def accounting_employee_assessment_workload(
    item: dict[str, Any], option: dict[str, Any]
) -> list[str] | None:
    if (
        item.get("rule_id") != "company_adjustment"
        or item.get("command_word") != "Assess"
        or item.get("marks") != 6
        or item.get("assessment_objectives") != {"AO2": 2, "AO3": 4}
        or item.get("prompt") != accounting_employee_assessment_prompt(option["title"])
    ):
        return None
    verify_accounting_employee_dependency(item, option)
    return [
        "Use the corrected profit and the write-off and invoice adjustments from question 14.1.",
        "Analyse how the corrected result can inform employees' decisions about pay and employment.",
        "Use the limits of income-statement evidence to identify what employees still need to know.",
        "Weigh what the statement shows and omits to reach a supported judgement about its usefulness.",
    ]


def verify_accounting_employee_dependency(
    item: dict[str, Any], option: dict[str, Any]
) -> None:
    if item.get("rule_id") != "company_adjustment":
        return
    context = item.get("authoring_context") or {}
    statement = context.get("referenced_question_data", {}).get("company_statement", {})
    accounting_income_statement_source({"authoring_context": statement}, option)


_MIXED_COST_INPUTS = {
    "low_units": "units",
    "low_cost": "GBP",
    "high_units": "units",
    "high_cost": "GBP",
    "units_sold": "units",
    "selling_price_per_unit": "GBP/unit",
    "commission_per_unit": "GBP/unit",
}


def mixed_cost_facts(source: dict[str, Any]) -> str:
    if set(source) != set(_MIXED_COST_INPUTS):
        raise ValueError("Incomplete production cost observations")
    low, lower, high, upper, units, price, fee = (
        _number(source, key) for key in _MIXED_COST_INPUTS
    )
    if not (0 < low < units < high and 0 < lower < upper and 0 < fee < price):
        raise ValueError("Invalid production cost observations")
    return (
        f"forecasts annual production costs of £{lower:,} at {low:,} units and "
        f"£{upper:,} at {high:,} units. Fixed cost and variable cost per unit "
        f"are constant in this range. It will make and sell {units:,} units at "
        f"a selling price of £{price:,} each. Its only other cost is commission "
        f"of £{fee:,} per unit sold. Calculate total contribution and profit. "
        "Show all workings, including the split of production costs."
    )


def _variable_production_rate(
    low: Decimal, lower: Decimal, high: Decimal, upper: Decimal
) -> Decimal:
    if high <= low:
        raise ValueError("High production volume must exceed low production volume")
    return (upper - lower) / (high - low)


def mixed_cost_marking(source: dict[str, Any]) -> list[str]:
    low, lower, high, upper, units, price, fee = (
        _number(source, key) for key in _MIXED_COST_INPUTS
    )
    rate = _variable_production_rate(low, lower, high, upper)
    fixed = lower - low * rate
    margin = price - rate - fee
    total = margin * units
    return [
        f"Variable production cost per unit: (£{upper:,} − £{lower:,}) ÷ ({high:,} − {low:,}) = £{rate:,}.",
        f"Annual fixed cost: £{lower:,} − ({low:,} × £{rate:,}) = £{fixed:,}.",
        f"Total variable cost per unit including commission: £{rate:,} + £{fee:,} = £{rate + fee:,}.",
        f"Contribution per unit: £{price:,} − £{rate + fee:,} = £{margin:,}.",
        f"Total contribution: £{margin:,} × {units:,} = £{total:,}.",
        f"Profit: £{total:,} − £{fixed:,} = {_budget_amount(total - fixed)}.",
    ]


def _printed_contribution_inputs(
    item: dict[str, Any],
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    data = item["authoring_context"]["source_data"]
    fields = (
        "units_sold",
        "selling_price_per_unit",
        "variable_cost_per_unit",
        "fixed_cost",
    )
    units, selling, variable, fixed = (_number(data, field) for field in fields)
    figures = (
        f"expects to sell {units:,} units at £{selling:,} each. Variable cost is "
        f"£{variable:,} per unit and fixed cost is £{fixed:,}. Calculate total contribution and profit. Show all workings."
    )
    if not item["prompt"].endswith(figures):
        raise ValueError(
            "The printed contribution inputs or requested calculations differ from their contract"
        )
    return units, selling, variable, fixed


ACCOUNTING_CONTRIBUTION_WRITTEN_SCOPE = "accounting-contribution-profit-calculation-v1"


def accounting_contribution_workload(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("rule_id") != "contribution"
        or item.get("marks") != 6
        or item.get("kind") != "calculation"
        or item.get("source_references")
    ):
        return None
    if "low_units" not in item["authoring_context"]["source_data"]:
        _printed_contribution_inputs(item)
    return solve_accounting_calculation(item)


def verify_accounting_contribution_credit(item: dict[str, Any]) -> None:
    source = item["authoring_context"]["source_data"]
    if "low_units" in source:
        if not item["prompt"].endswith(mixed_cost_facts(source)):
            raise ValueError(
                "The printed contribution inputs differ from their contract"
            )
        credited = [row for row in item["structured_mark_scheme"] if row["marks"]]
        if any(row["marks"] != 1 for row in credited) or [
            row["text"] for row in credited
        ] != mixed_cost_marking(source):
            raise ValueError(
                "Contribution marking must credit each verified method and result"
            )
        return
    units, selling, variable, fixed = _printed_contribution_inputs(item)
    unit_contribution = selling - variable
    contribution = unit_contribution * units
    profit = contribution - fixed
    expected_rows = {
        "Method: contribution per unit = selling price per unit − variable cost per unit.",
        f"Contribution per unit: £{selling:,} − £{variable:,} = £{unit_contribution:,}.",
        "Method: total contribution = contribution per unit × units sold.",
        f"Total contribution: £{unit_contribution:,} × {units:,} = £{contribution:,}.",
        "Method: profit = total contribution − fixed cost.",
        f"Profit: £{contribution:,} − £{fixed:,} = £{profit:,}.",
    }
    credited = [row for row in item["structured_mark_scheme"] if row["marks"]]
    if (
        len(credited) != 6
        or any(row["marks"] != 1 for row in credited)
        or {row["text"] for row in credited} != expected_rows
    ):
        raise ValueError(
            "Contribution marking must credit each verified method and result"
        )


ACCOUNTING_BUDGET_SCOPE = "accounting-budget-profit-cash-workload-v1"
ACCOUNTING_INVOICE_VARIANCE_SCOPE = "accounting-invoice-price-variance-v1"
ACCOUNTING_LABOUR_VARIANCE_SCOPE = "accounting-labour-overhead-variance-v1"


def _budget_amount(value: int | Decimal) -> str:
    return f"{'−' if value < 0 else ''}£{abs(value):,}"


def accounting_budget_prompt(business: str, source: dict[str, int]) -> str:
    return (
        f"Calculate the budgeted profit and closing cash balance for {business}. "
        f"Sales receipts are {_budget_amount(source['sales_receipts'])}, variable-cost payments "
        f"{_budget_amount(source['variable_cost_payments'])}, fixed-cost payments "
        f"{_budget_amount(source['fixed_cost_payments'])}, opening cash "
        f"{_budget_amount(source['opening_cash'])} and a capital payment of "
        f"{_budget_amount(source['capital_payment'])}. {BUDGET_PUBLIC_ASSUMPTIONS} Show all workings."
    )


def accounting_budget_marking(source: dict[str, int]) -> list[str]:
    sales, variable, fixed, opening, capital = (
        _number(source, key)
        for key in (
            "sales_receipts",
            "variable_cost_payments",
            "fixed_cost_payments",
            "opening_cash",
            "capital_payment",
        )
    )
    contribution = sales - variable
    profit = contribution - fixed
    flow = profit - capital
    return [
        "Method: contribution = sales receipts − variable-cost payments.",
        f"Contribution: {_budget_amount(sales)} − {_budget_amount(variable)} = {_budget_amount(contribution)}.",
        "Method: budgeted profit = contribution − fixed-cost payments.",
        f"Budgeted profit: {_budget_amount(contribution)} − {_budget_amount(fixed)} = {_budget_amount(profit)}.",
        "Method: net cash flow = budgeted profit − capital payment.",
        f"Net cash flow: {_budget_amount(profit)} − {_budget_amount(capital)} = {_budget_amount(flow)}.",
        "Method: closing cash = opening cash + net cash flow.",
        f"Closing cash: {_budget_amount(opening)} + ({_budget_amount(flow)}) = {_budget_amount(opening + flow)}.",
    ]


def accounting_budget_workload(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("rule_id") != "budget"
        or item.get("marks") != 8
        or item.get("kind") != "calculation"
        or item.get("source_references")
    ):
        return None
    context = item.get("authoring_context") or {}
    if context.get("independent_solver_instructions") != [BUDGET_PUBLIC_ASSUMPTIONS]:
        return None
    stem = str(item.get("prompt", ""))
    business = re.match(
        r"^Calculate the budgeted profit and closing cash balance for ([\w &’'-]+)\.",
        stem,
    )
    if business is None or stem != accounting_budget_prompt(
        business[1], context["source_data"]
    ):
        raise ValueError(
            "The printed cash budget differs from its public inputs or assumptions"
        )
    return solve_accounting_calculation(item)


def verify_accounting_budget_credit(item: dict[str, Any]) -> None:
    if accounting_budget_workload(item) is None:
        raise ValueError("The cash budget has no verified printed workload")
    expected = accounting_budget_marking(item["authoring_context"]["source_data"])
    rows = [row for row in item["structured_mark_scheme"] if row["marks"]]
    if (
        len(rows) != len(expected)
        or any(row["marks"] != 1 for row in rows)
        or {row["text"] for row in rows} != set(expected)
    ):
        raise ValueError("Budget marking must credit each verified method and result")


# Recompute known closed accounting contracts from candidate-visible data.
#
# No renderer, draft mark scheme, or verified-answer field is consulted. The
# normal model content and difficulty reviews still run after this arithmetic
# pass. Unrecognised closed calculations fail on the shared solver boundary.
def solve_accounting_calculation(item: dict[str, Any]) -> dict[str, Any] | None:
    context = item.get("authoring_context")
    # Old budget records did not declare these givens. Preserve their numeric
    # replay; new declarations must agree with what the candidate actually sees.
    if (
        item.get("rule_id") == "budget"
        and isinstance(context, dict)
        and "independent_solver_instructions" in context
        and (
            context["independent_solver_instructions"] != [BUDGET_PUBLIC_ASSUMPTIONS]
            or BUDGET_PUBLIC_ASSUMPTIONS not in str(item.get("prompt", ""))
        )
    ):
        raise ValueError("budget public assumptions are missing or inconsistent")
    if not isinstance(context, dict) or not (
        context.get("preserve_prompt") is True
        and context.get("preserve_mark_scheme") is True
    ):
        return None
    solvers: dict[str, tuple[Callable[..., dict], set[str]]] = {
        "statement_extract": (
            _assets,
            {
                "opening_balances",
                "depreciation_policy",
                "transactions_at_start_of_year",
            },
        ),
        "ledger_calculation": (_ledger, {"source_data", "required_entries"}),
        "accounting_concept": (_sales, {"source_data", "required_entries"}),
        "company_statement": (
            _income,
            {"source_data", "adjustment_source_data", "adjustment_policy"},
        ),
        "partnership_1": (_retirement, {"source_data", "task_scope"}),
        "partnership_2": (_appropriation, {"source_data", "task_scope"}),
        **{
            rule: (_management, {"source_data", "numeric_input_contract"})
            for rule in MANAGEMENT_INPUT_UNITS
        },
    }
    entry = solvers.get(str(item.get("rule_id", "")))
    if entry is None or not entry[1].issubset(context):
        return None
    rule = str(item["rule_id"])
    if rule in MANAGEMENT_INPUT_UNITS:
        if rule == "variance_1" and _uses_invoice_variance(context["source_data"]):
            printed = invoice_variance_facts(context["source_data"])
            if printed not in str(item.get("prompt", "")):
                raise ValueError(
                    "accounting printed invoice facts differ from their contract"
                )
        if (
            rule == "contribution"
            and "low_units" in context["source_data"]
            and not str(item.get("prompt", "")).endswith(
                mixed_cost_facts(context["source_data"])
            )
        ):
            raise ValueError(
                "The printed contribution inputs differ from their contract"
            )
        if (
            rule == "variance_2"
            and "output_units" in context["source_data"]
            and accounting_labour_variance_facts(context["source_data"])
            not in item.get("prompt", "")
        ):
            raise ValueError(
                "The printed variance figures differ from the solver inputs"
            )
        expected = management_input_contract(rule, context["source_data"])
        if context["numeric_input_contract"] != expected:
            raise ValueError(
                "accounting numeric candidate-input contract is stale or inconsistent"
            )
        result = _management(context, rule)
    else:
        result = entry[0](context)
    solution = numeric_result(
        result["numeric_results"], accounting_outputs(rule, context), result["steps"]
    )
    if rule == "costing_3":
        values = list(result["numeric_results"].values())
        priority = (
            "Product A"
            if values[0] > values[1]
            else "Product B"
            if values[1] > values[0]
            else "Equal priority"
        )
        solution["steps"].append(
            "Compare the unrounded contributions per scarce labour hour and rank the products, or give equal priority for a tie."
        )
        solution["answer"]["ranked_first"] = priority
        solution["mark_points"]["ranked_first"] = priority
        ranking_pattern = (
            r"^Ranking: (Equal priority) because both products earn the same contribution "
            r"per scarce hour; this criterion alone does not favour either product\."
            if priority == "Equal priority"
            else r"^Ranking: (Product A|Product B) should be produced first because it has the higher contribution per scarce hour\."
        )
        solution["text_checks"] = [
            {
                "role": "ranked_first",
                "value": priority,
                "scheme_pattern": ranking_pattern,
                "whole_statement": True,
            }
        ]
    return solution


# Derive prior-question figures for an open response from public inputs.
#
# This deliberately calls the same source-only arithmetic used for closed
# accounting tasks. It never reads a draft scheme or ``verified_answers``.
def derive_accounting_open_response_context(
    item: dict[str, Any],
) -> dict[str, Any] | None:

    if item.get("rule_id") != "company_adjustment":
        return None
    context = item.get("authoring_context")
    if not isinstance(context, dict):
        raise ValueError("company adjustment requires an authoring context")
    references = context.get("referenced_question_data")
    if not isinstance(references, dict):
        raise ValueError("company adjustment requires referenced question data")
    statement = references.get("company_statement")
    if not isinstance(statement, dict):
        raise ValueError("company adjustment requires the company statement inputs")
    public_context = {
        key: statement[key]
        for key in ("source_data", "adjustment_source_data", "adjustment_policy")
        if key in statement
    }
    calculation = solve_accounting_calculation(
        {
            "rule_id": "company_statement",
            "authoring_context": {
                **public_context,
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
            },
        }
    )
    if calculation is None:
        raise ValueError("company adjustment source calculation is incomplete")
    return {
        "source": "deterministic-candidate-inputs",
        "numeric_results": calculation["numeric_results"],
        "steps": calculation["steps"],
        "required_numeric_evidence": {
            "profit_for_year": calculation["numeric_results"]["profit_for_year"],
            "irrecoverable_debt": calculation["numeric_results"]["irrecoverable_debt"],
            "supplier_invoice": float(
                _number(public_context["adjustment_source_data"], "supplier_invoice")
            ),
        },
    }


MANAGEMENT_INPUT_UNITS = {
    "contribution": {
        "units_sold": "units",
        "selling_price_per_unit": "GBP/unit",
        "variable_cost_per_unit": "GBP/unit",
        "fixed_cost": "GBP",
    },
    "budget": {
        key: "GBP"
        for key in (
            "sales_receipts",
            "variable_cost_payments",
            "fixed_cost_payments",
            "opening_cash",
            "capital_payment",
        )
    },
    "variance_1": {
        "standard_price_per_kg": "GBP/kg",
        "actual_price_per_kg": "GBP/kg",
        "actual_quantity_kg": "kg",
    },
    "variance_2": {
        "standard_hourly_rate": "GBP/hour",
        "actual_hourly_rate": "GBP/hour",
        "standard_hours": "hours",
        "actual_hours": "hours",
        "budgeted_fixed_overhead": "GBP",
        "actual_fixed_overhead": "GBP",
    },
    "costing_1": {
        "setup_cost_pool": "GBP",
        "purchase_order_cost_pool": "GBP",
        "total_setups": "setups",
        "total_purchase_orders": "orders",
        "product_setups": "setups",
        "product_purchase_orders": "orders",
        "product_units": "units",
    },
    "costing_3": {
        "product_a_contribution": "GBP/unit",
        "product_a_scarce_hours": "hours/unit",
        "product_b_contribution": "GBP/unit",
        "product_b_scarce_hours": "hours/unit",
    },
}


_INVOICE_VARIANCE_INPUTS = {
    "standard_price_per_kg": "GBP/kg",
    "invoice_a_quantity_kg": "kg",
    "invoice_a_total": "GBP",
    "invoice_b_quantity_kg": "kg",
    "invoice_b_total": "GBP",
}


def _uses_invoice_variance(source: dict[str, Any]) -> bool:
    return bool(
        (set(_INVOICE_VARIANCE_INPUTS) - {"standard_price_per_kg"}) & source.keys()
    )


def invoice_variance_facts(source: dict[str, Any]) -> str:
    if set(source) != set(_INVOICE_VARIANCE_INPUTS):
        raise ValueError("accounting printed invoice facts are incomplete")
    values = {key: _exact(_number(source, key)) for key in _INVOICE_VARIANCE_INPUTS}
    if min(values.values()) <= 0:
        raise ValueError("accounting printed invoice facts must be positive")
    return (
        f"The standard price is £{values['standard_price_per_kg']:,} per kg. "
        f"Invoice A: {values['invoice_a_quantity_kg']:,} kg for £{values['invoice_a_total']:,}. "
        f"Invoice B: {values['invoice_b_quantity_kg']:,} kg for £{values['invoice_b_total']:,}."
    )


_LABOUR_COST_INPUTS = {
    "output_units": "units",
    "standard_minutes_per_unit": "minutes/unit",
    "standard_hourly_rate": "GBP/hour",
    "actual_hours": "hours",
    "actual_wages": "GBP",
    "budgeted_fixed_overhead": "GBP",
    "actual_fixed_overhead": "GBP",
}


def accounting_labour_variance_facts(source: dict[str, Any]) -> str:
    if "output_units" in source:
        if set(source) != set(_LABOUR_COST_INPUTS):
            raise ValueError("Incomplete labour cost observations")
        output, minutes, rate, hours, wages, budget, overhead = (
            _number(source, key) for key in _LABOUR_COST_INPUTS
        )
        if min(output, minutes, rate, hours, wages, budget, overhead) <= 0:
            raise ValueError("Labour and overhead inputs must be positive")
        return (
            f"Output was {output:,} units. Each allows {minutes} minutes at £{rate:,} per hour. "
            f"Actual wages were £{wages:,} for {hours:,} hours. Fixed overhead was "
            f"£{overhead:,} against a budget of £{budget:,}. Reconcile the combined effect "
            "of the three variances to the difference between actual and allowed "
            "total labour and fixed overhead costs for this output."
        )
    standard_rate, actual_rate, standard_hours, actual_hours, budgeted, actual = (
        _number(source, field)
        for field in (
            "standard_hourly_rate",
            "actual_hourly_rate",
            "standard_hours",
            "actual_hours",
            "budgeted_fixed_overhead",
            "actual_fixed_overhead",
        )
    )
    return (
        f"The standard labour allowance for the actual output was {standard_hours:,} hours at "
        f"{_budget_amount(standard_rate)} per hour; actual labour was {actual_hours:,} hours at "
        f"{_budget_amount(actual_rate)} per hour. Budgeted fixed overhead is {_budget_amount(budgeted)} "
        f"and actual fixed overhead is {_budget_amount(actual)}."
    )


def verify_accounting_variance_dependency(
    item: dict[str, Any], option: dict[str, Any]
) -> None:
    if item.get("rule_id") not in {"variance_3", "variance_4"}:
        return
    context = item.get("authoring_context") or {}
    source = context.get("source_data")
    if not isinstance(source, dict) or not _uses_invoice_variance(source):
        return
    preceding = [
        question
        for question in option["questions"]
        if question.get("rule_id") == "variance_1"
    ]
    if (
        len(preceding) != 1
        or preceding[0].get("number") != context.get("source_question")
        or preceding[0].get("authoring_context", {}).get("source_data") != source
        or accounting_variance_workload(preceding[0]) is None
    ):
        raise ValueError("The linked question differs from its printed variance source")


def _solve_linked_variance_explanation(item: dict[str, Any]) -> dict[str, Any] | None:
    context = item.get("authoring_context") or {}
    source = context.get("source_data")
    if (
        item.get("kind") != "analysis"
        or item.get("source_references")
        or context.get("source_question") != "14.1"
        or not isinstance(source, dict)
        or not _uses_invoice_variance(source)
    ):
        return None
    stem = str(item.get("prompt", ""))
    decisions = item.get("rule_id") == "variance_3"
    pattern = (
        r"State two possible purchasing decisions that could explain [\w &’'-]+'s "
        r"direct-material price variance calculated above\. Link each to the "
        r"difference between its standard and actual price\."
        if decisions
        else r"Explain two reasons why [\w &’'-]+ should investigate the direct-material "
        r"price variance calculated above before changing its purchasing policy\."
    )
    if item.get("marks") != (2 if decisions else 6) or not re.fullmatch(pattern, stem):
        return None
    invoice_variance_facts(source)
    results = _management(context, "variance_1")["numeric_results"]
    quantity = results["total_quantity_purchased"]
    actual = results["actual_purchase_cost"] / quantity
    standard = results["standard_cost_for_actual_quantity"] / quantity
    if actual >= standard:
        raise ValueError(
            "The linked purchasing examples require a favourable price variance"
        )
    actual_price, standard_price = (
        _budget_amount(price) for price in (actual, standard)
    )
    comparison = f"The invoices give an actual average price of {actual_price} per kg, below the standard {standard_price} per kg."
    if decisions:
        scope = ACCOUNTING_PURCHASE_DECISIONS_SCOPE
        steps = [
            "Purchasing in larger batches could secure a bulk discount, making the actual price lower than standard.",
            "Changing to a lower-priced supplier could reduce the price paid per kg below standard.",
        ]
    else:
        scope = ACCOUNTING_VARIANCE_INVESTIGATION_SCOPE
        steps = [
            "If a lower-priced supplier provided lower-quality material, waste and production time could rise.",
            "Investigate material quality and usage to see whether the extra costs outweigh the price saving.",
            "If a bulk discount required a larger order, it could tie up cash and increase inventory storage costs.",
            "Investigate order size and holding costs to see whether the discount gives a repeatable overall saving.",
        ]
    return {
        "answer": " ".join([comparison, *steps]),
        "steps": steps,
        "mark_points": steps,
        "evidence_ids": [],
        "verified_scope": scope,
    }


def accounting_variance_workload(
    item: dict[str, Any],
) -> tuple[str, dict[str, Any]] | None:
    rule = item.get("rule_id")
    if item.get("kind") != "calculation" or item.get("source_references"):
        return None
    source = (item.get("authoring_context") or {}).get("source_data")
    if not isinstance(source, dict):
        return None
    if (
        rule == "variance_1"
        and item.get("marks") == 4
        and _uses_invoice_variance(source)
    ):
        scope = ACCOUNTING_INVOICE_VARIANCE_SCOPE
        facts = invoice_variance_facts(source)
    elif rule == "variance_2" and item.get("marks") == 8:
        scope = ACCOUNTING_LABOUR_VARIANCE_SCOPE
        facts = accounting_labour_variance_facts(source)
    else:
        return None
    if facts not in str(item.get("prompt", "")):
        raise ValueError("The printed variance figures differ from the solver inputs")
    solved = solve_accounting_calculation(item)
    return (scope, solved) if solved else None


def accounting_abc_prompt(business: str, source: dict[str, Any]) -> str:
    inputs = _management_inputs("costing_1", source)
    setup_cost_pool = inputs["setup_cost_pool"]
    purchase_order_cost_pool = inputs["purchase_order_cost_pool"]
    total_setups = inputs["total_setups"]
    total_purchase_orders = inputs["total_purchase_orders"]
    product_setups = inputs["product_setups"]
    product_purchase_orders = inputs["product_purchase_orders"]
    product_units = inputs["product_units"]
    return (
        f"Calculate the activity-based overhead cost per unit for a product made by {business}. "
        f"Set-up costs are {_budget_amount(setup_cost_pool)} for {total_setups:,} set-ups and "
        f"purchase-order costs are {_budget_amount(purchase_order_cost_pool)} for "
        f"{total_purchase_orders:,} orders. The product uses {product_setups:,} set-ups "
        f"and {product_purchase_orders:,} orders for {product_units:,} units. Show all workings. "
        "Give your final monetary answer to two decimal places; retain full precision in calculations."
    )


def _abc_display(value: Decimal) -> str:
    return _budget_amount(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def accounting_abc_marking(source: dict[str, Any]) -> list[str]:
    inputs = _management_inputs("costing_1", source)
    setup_cost_pool = inputs["setup_cost_pool"]
    purchase_order_cost_pool = inputs["purchase_order_cost_pool"]
    total_setups = inputs["total_setups"]
    total_purchase_orders = inputs["total_purchase_orders"]
    product_setups = inputs["product_setups"]
    product_purchase_orders = inputs["product_purchase_orders"]
    product_units = inputs["product_units"]
    display_setup_rate = Decimal(setup_cost_pool) / total_setups
    display_order_rate = Decimal(purchase_order_cost_pool) / total_purchase_orders
    display_setup = display_setup_rate * product_setups
    display_orders = display_order_rate * product_purchase_orders
    display_total = display_setup + display_orders
    return [
        "Method: set-up driver rate = set-up cost pool ÷ total set-ups;",
        f"Set-up driver rate: {_budget_amount(setup_cost_pool)} ÷ {total_setups:,} = "
        f"{_abc_display(display_setup_rate)};",
        "Method: purchase-order driver rate = purchase-order cost pool ÷ total orders;",
        f"Purchase-order driver rate: {_budget_amount(purchase_order_cost_pool)} ÷ "
        f"{total_purchase_orders:,} = {_abc_display(display_order_rate)};",
        f"Set-up overhead assigned: ({_budget_amount(setup_cost_pool)} ÷ {total_setups:,}) × "
        f"{product_setups:,} = {_abc_display(display_setup)};",
        f"Purchase-order overhead assigned: ({_budget_amount(purchase_order_cost_pool)} ÷ {total_purchase_orders:,}) × "
        f"{product_purchase_orders:,} = {_abc_display(display_orders)};",
        "Total activity-based overhead: unrounded set-up overhead + unrounded "
        f"purchase-order overhead = {_abc_display(display_total)};",
        "Overhead cost per unit: unrounded total activity-based overhead ÷ "
        f"{product_units:,} = {_abc_display(display_total / product_units)}.",
    ]


def accounting_scarce_labour_prompt(business: str, source: dict[str, Any]) -> str:
    contribution_a, hours_a, contribution_b, hours_b = _management_inputs(
        "costing_3", source
    ).values()
    return (
        f"Calculate the contribution per scarce labour hour for both products made by "
        f"{business}. Product A earns {_budget_amount(contribution_a)} contribution per unit and uses "
        f"{hours_a} scarce labour hours per unit. Product B earns {_budget_amount(contribution_b)} "
        f"contribution per unit and uses {hours_b} scarce labour hours per unit. "
        "Show all workings and rank the products. "
        "Give the monetary answers to two decimal places; use unrounded values to rank the products."
    )


def accounting_scarce_labour_marking(
    source: dict[str, Any], priority: str
) -> list[str]:
    contribution_a, hours_a, contribution_b, hours_b = _management_inputs(
        "costing_3", source
    ).values()
    return [
        "Method for Product A: contribution per unit ÷ scarce hours per unit;",
        f"Product A: {_budget_amount(contribution_a)} ÷ {hours_a} = "
        f"{_abc_display(contribution_a / hours_a)} per scarce hour.",
        "Method for Product B: contribution per unit ÷ scarce hours per unit;",
        f"Product B: {_budget_amount(contribution_b)} ÷ {hours_b} = "
        f"{_abc_display(contribution_b / hours_b)} per scarce hour.",
        (
            "Ranking: Equal priority because both products earn the same contribution "
            "per scarce hour; this criterion alone does not favour either product."
            if priority == "Equal priority"
            else f"Ranking: {priority} should be produced first because it has the higher contribution per scarce hour."
        ),
    ]


def accounting_partnership_source(
    option: dict[str, Any], *, include_appropriation: bool
) -> tuple[str, ...]:
    """Return only the partnership information printed by this point in the paper."""
    from aqaaccountgen.case_data import PartnershipCase

    case = PartnershipCase.from_chart_values(option["chart_values"])
    retirement = case.candidate_retirement_paragraphs()
    if not include_appropriation:
        return retirement
    return (*retirement, *case.candidate_appropriation_paragraphs())


def accounting_partnership_assessment_source(
    item: dict[str, Any], option: dict[str, Any]
) -> tuple[str, ...]:
    from aqaaccountgen.case_data import PartnershipCase

    case = PartnershipCase.from_chart_values(option["chart_values"])
    context = item["authoring_context"]
    if context.get("candidate_source") != case.agreement_candidate_source():
        raise ValueError("The partnership agreement differs from the printed source")
    return (*case.candidate_retirement_paragraphs(), case.candidate_drawings_intro())


def linked_accounting_assessment_facts(item: dict[str, Any]) -> list[str] | None:
    rule = item.get("rule_id")
    if rule not in {"partnership_3", "costing_4", "decision_1", "decision_2"}:
        return None
    context = item.get("authoring_context") or {}
    source = context["candidate_source"]
    if rule == "decision_1":
        from aqaaccountgen.case_data import AccountingSystemCase

        case = AccountingSystemCase.from_candidate_source(source)
        if source != case.candidate_source() or context.get("source_data") != source:
            raise ValueError(
                "The accounting-system decision differs from the printed case"
            )
        first_year_software = case.annual_software_cost + case.initial_training_cost
        bookkeeper = case.annual_bookkeeper_salary
        first_year_comparison = (
            "higher"
            if first_year_software > bookkeeper
            else "lower"
            if first_year_software < bookkeeper
            else "the same"
        )
        recurring_comparison = (
            "higher"
            if case.annual_software_cost > bookkeeper
            else "lower"
            if case.annual_software_cost < bookkeeper
            else "the same"
        )
        return [
            "Current records: spreadsheets, cash book and paper invoices. "
            "The owner spends two days a week on them. Errors delayed the accounts; "
            "inventory counts disagree and reconciliations are in arrears. "
            f"The annual accountant fee is £{case.annual_accountant_fee:,}; "
            f"the estimated profit lost last year was £{case.estimated_lost_profit:,}.",
            f"Bookkeeper: £{case.annual_bookkeeper_salary:,} annually, with double entry, "
            "draft statements, credit control and monthly management information.",
            f"Cloud system: £{case.annual_software_cost:,} annually and "
            f"£{case.initial_training_cost:,} initial training, or £{first_year_software:,} "
            "in year one for these two items. It automates reconciliations and invoicing; "
            "the accountant provides quarterly information. Security, subscriptions, "
            "unreliable internet and staff training are concerns.",
            "The accountant fee is common to all options. Recovery of lost profit is uncertain. "
            "Keeping current records avoids setup costs but leaves errors and demands on owner time.",
            "The bookkeeper's monthly reports aid decisions and credit control can improve collections, but salary recurs.",
            "Automation can clear backlogs if staff learn the system and access is reliable. Cloud costs versus the "
            f"bookkeeper's salary are {first_year_comparison} in the first year "
            f"and {recurring_comparison} per year thereafter.",
        ]
    if rule == "decision_2":
        from aqaaccountgen.case_data import ShareholderCase

        shareholder = ShareholderCase.from_candidate_source(source)
        if (
            source != shareholder.candidate_source()
            or context.get("source_data") != source
        ):
            raise ValueError("The shareholder decision differs from the printed case")

        def compare(own: float, peer: float) -> str:
            return (
                "higher than"
                if own > peer
                else "lower than"
                if own < peer
                else "equal to"
            )

        return [
            f"The 1 for 5 bonus issue restates the opening share price from {shareholder.share_price_start_pence}p "
            f"to {shareholder.comparable_opening_price_pence:.2f}p on the closing share-count basis. "
            f"The closing price was {shareholder.share_price_end_pence}p, a comparable change of "
            f"{shareholder.comparable_price_change_percent:+.1f}% before dividends. "
            "The bonus issue alone does not increase the value of the holding.",
            f"{shareholder.business} has a price earnings ratio of {shareholder.price_earnings_ratio:.1f} times, "
            f"{compare(shareholder.price_earnings_ratio, shareholder.comparator_price_earnings_ratio)} "
            f"{shareholder.comparator_name}'s {shareholder.comparator_price_earnings_ratio:.1f}. "
            f"Its dividend yield of {shareholder.dividend_yield_percent:.1f}% is "
            f"{compare(shareholder.dividend_yield_percent, shareholder.comparator_dividend_yield_percent)} "
            f"the peer's {shareholder.comparator_dividend_yield_percent:.1f}%, and its gearing of "
            f"{shareholder.gearing_percent:.1f}% is {compare(shareholder.gearing_percent, shareholder.comparator_gearing_percent)} "
            f"the peer's {shareholder.comparator_gearing_percent:.1f}%.",
            " ".join(source["qualitative_evidence"]),
        ]
    prior = context["referenced_question_data"]
    if rule == "partnership_3":
        retirement = prior["partnership_1"]["source_data"]
        appropriation = prior["partnership_2"]["source_data"]
        if (
            retirement != source["retirement"]
            or appropriation != source["appropriation"]
        ):
            raise ValueError(
                "The partnership assessment differs from its linked accounts"
            )
        old, new = (
            ":".join(str(ratio[name]) for name in names)
            for ratio, names in (
                (retirement["old_profit_sharing_ratio"], ("Alex", "Morgan", "Riley")),
                (retirement["new_profit_sharing_ratio"], ("Alex", "Morgan")),
            )
        )
        return [
            "Riley retired on 31 August and his balance was settled separately. "
            f"Goodwill is credited in the old {old} ratio and written off against Alex and Morgan in the new {new} ratio.",
            f"Morgan's annual salary is {_budget_amount(appropriation['partner_salary_per_year']['Morgan'])}; "
            f"interest on capital is {appropriation['capital_interest_rate_percent']}% a year. "
            "Profit, salary and capital interest are apportioned across the two periods. "
            "Goodwill is removed from the books; its allocation does not itself move cash.",
        ]
    data = prior["costing_1"]["source_data"]
    units = _number(source, "planned_total_units")
    if units <= 0:
        raise ValueError("Planned total units must be positive")
    result = _management({"source_data": data}, "costing_1")["numeric_results"]
    absorption = (
        _number(data, "setup_cost_pool") + _number(data, "purchase_order_cost_pool")
    ) / units
    printed_charge = _abc_display(absorption)
    if (
        source.get("absorption_overhead_per_unit")
        != printed_charge.removeprefix("£").replace(",", "")
        or f"{printed_charge} per unit" not in item.get("prompt", "")
        or f"{units:,} units" not in item.get("prompt", "")
    ):
        raise ValueError("The absorption cost differs from the printed source")
    abc = result["overhead_per_unit"].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    traditional = absorption.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    direction = (
        "lower" if abc < traditional else "higher" if abc > traditional else "equal"
    )
    price_effect = {
        "lower": "lower the indicated price",
        "higher": "raise the indicated price",
        "equal": "leave the indicated price unchanged",
    }[direction]
    return [
        f"The previous activity-based cost is {_abc_display(abc)} per unit. "
        f"The printed absorption cost is {printed_charge} per unit.",
        f"This product uses {data['product_setups']:,} set-ups and {data['product_purchase_orders']:,} orders "
        f"for {data['product_units']:,} units. The activity-based charge is {direction}. "
        "These are allocations of the same pools, so the change in charge does not reduce spending. "
        f"With unchanged markup and other costs, using the activity-based charge would {price_effect}.",
    ]


def verify_linked_accounting_assessment(
    item: dict[str, Any], option: dict[str, Any]
) -> None:
    rule = item.get("rule_id")
    if rule == "partnership_3":
        accounting_partnership_assessment_source(item, option)
    elif rule == "decision_1":
        from aqaaccountgen.case_data import AccountingSystemCase

        case = AccountingSystemCase.from_chart_values(
            option["title"], option["chart_values"]
        )
        if item["authoring_context"].get("candidate_source") != case.candidate_source():
            raise ValueError(
                "The accounting-system decision differs from the printed case"
            )
    elif rule == "decision_2":
        from aqaaccountgen.case_data import ShareholderCase

        source = item["authoring_context"]["candidate_source"]
        shareholder = ShareholderCase.from_chart_values(
            source["business"], option["chart_values"]
        )
        if source != shareholder.candidate_source():
            raise ValueError("The shareholder decision differs from the printed case")
    elif rule == "costing_4":
        prior = [
            question
            for question in option["questions"]
            if question.get("rule_id") == "costing_1"
        ]
        data = item["authoring_context"]["referenced_question_data"]["costing_1"][
            "source_data"
        ]
        if (
            len(prior) != 1
            or prior[0]["authoring_context"]["source_data"] != data
            or f"question {prior[0]['number']}" not in item["prompt"]
            or accounting_fixed_calculation_workload(prior[0], option) is None
        ):
            raise ValueError(
                "The assessment refers to a different printed activity-based costing case"
            )
    linked_accounting_assessment_facts(item)


def accounting_fixed_calculation_workload(
    item: dict[str, Any], option: dict[str, Any]
) -> tuple[str, dict[str, Any]] | None:
    rule = item.get("rule_id", "")
    scope = {
        "costing_1": ACCOUNTING_ACTIVITY_COST_SCOPE,
        "costing_3": ACCOUNTING_SCARCE_LABOUR_SCOPE,
        "partnership_1": ACCOUNTING_RETIREMENT_SCOPE,
        "partnership_2": ACCOUNTING_APPROPRIATION_SCOPE,
    }.get(rule)
    if scope is None or item.get("source_references"):
        return None
    solved = solve_accounting_calculation(item)
    if solved is None:
        return None
    context = item["authoring_context"]
    if rule == "costing_1":
        if item.get("prompt") != accounting_abc_prompt(
            option["title"], context["source_data"]
        ):
            raise ValueError(
                "The printed activity-based costing inputs differ from their contract"
            )
        expected = accounting_abc_marking(context["source_data"])
    elif rule == "costing_3":
        source = context["source_data"]
        if item.get("prompt") != accounting_scarce_labour_prompt(
            option["title"], source
        ):
            raise ValueError(
                "The printed scarce-labour task differs from its public inputs"
            )
        expected = accounting_scarce_labour_marking(
            source, solved["answer"]["ranked_first"]
        )
    else:
        from aqaaccountgen.case_data import PartnershipCase

        case = PartnershipCase.from_chart_values(option["chart_values"])
        if rule == "partnership_1":
            public = case.retirement_authoring_context()
            expected = case.retirement_mark_scheme_points()
        else:
            public = case.appropriation_authoring_context()
            expected = case.appropriation_mark_scheme_points()
        if any(
            context.get(field) != public[field]
            for field in ("source_data", "task_scope")
        ):
            raise ValueError(
                "The printed partnership figures differ from their contract"
            )
    if item.get("mark_scheme", [])[: len(expected)] != expected:
        raise ValueError(
            "The published calculation methods differ from their source contract"
        )
    return scope, solved


def _management_units(rule: str, source: dict[str, Any]) -> dict[str, str]:
    if rule == "variance_2" and "output_units" in source:
        return _LABOUR_COST_INPUTS
    if rule == "contribution" and "low_units" in source:
        return _MIXED_COST_INPUTS
    if rule == "variance_1" and _uses_invoice_variance(source):
        return _INVOICE_VARIANCE_INPUTS
    return MANAGEMENT_INPUT_UNITS[rule]


def management_input_contract(rule: str, source: dict[str, Any]) -> dict[str, Any]:
    units = _management_units(rule, source)
    if set(source) != set(units):
        raise ValueError("accounting numeric candidate-input contract is incomplete")
    return {
        "version": 1,
        "inputs": {
            key: {"value": float(_number(source, key)), "unit": unit}
            for key, unit in units.items()
        },
        "outputs": [
            output.model_dump(exclude={"scheme_pattern"})
            for output in accounting_outputs(rule, {"source_data": source})
        ],
        "rounding": "half-up at display only; retain full intermediate precision",
        "variance_sign": "positive favourable; negative adverse; zero nil",
        "text_outputs": ["ranked_first"] if rule == "costing_3" else [],
    }


# Code-owned role selectors. They contain no solved numbers or draft keys.
def accounting_outputs(rule: str, context: dict[str, Any]) -> list[NumericOutput]:
    patterns: dict[str, str] = {}
    units: dict[str, NumericUnit] = {}
    places = 0
    variance_roles: set[str] = set()
    if rule == "contribution":
        patterns = {
            role: rf"^{label}:[^\n=]*=\s*{MONEY}"
            for role, label in (
                ("contribution_per_unit", "Contribution per unit"),
                ("contribution", "Total contribution"),
                ("profit", "Profit"),
            )
        }
        units["contribution_per_unit"] = "GBP/unit"
    elif rule == "budget":
        patterns = {
            role: rf"^{label}:[^\n=]*=\s*{MONEY}"
            for role, label in (
                ("contribution", "Contribution"),
                ("budgeted_profit", "Budgeted profit"),
                ("net_cash_flow", "Net cash flow"),
                ("closing_cash", "Closing cash"),
            )
        }
    elif rule == "variance_1":
        if _uses_invoice_variance(context.get("source_data", {})):
            patterns = {
                "total_quantity_purchased": rf"^Total quantity purchased:[^\n=]*=\s*(?P<value>{NUMBER})",
                "actual_purchase_cost": rf"^Actual purchase cost:[^\n=]*=\s*{MONEY}",
                "standard_cost_for_actual_quantity": rf"^Standard cost for actual quantity:[^\n=]*=\s*{MONEY}",
            }
            units["total_quantity_purchased"] = "kg"
        else:
            patterns = {
                "price_difference": rf"^Price difference:[^\n=]*=\s*{MONEY} per kg"
            }
            units["price_difference"] = "GBP/kg"
        patterns["direct_material_price_variance"] = (
            rf"^Direct-material price variance:[^\n=]*=\s*{MONEY}\s+(?P<direction>favourable|adverse|nil)"
        )
        variance_roles = {"direct_material_price_variance"}
    elif rule == "variance_2":
        patterns = {
            role: rf"^{label}:[^\n=]*=\s*{MONEY}\s+(?P<direction>favourable|adverse|nil)"
            for role, label in (
                ("labour_rate_variance", "Labour rate variance"),
                ("labour_efficiency_variance", "Labour efficiency variance"),
                (
                    "fixed_overhead_expenditure_variance",
                    "Fixed-overhead expenditure variance",
                ),
            )
        }
        if "output_units" in context["source_data"]:
            patterns["net_cost_variance"] = (
                rf"^Net cost variance:[^\n=]*=\s*{MONEY}\s+(?P<direction>favourable|adverse|nil)"
            )
        variance_roles = set(patterns)
        if "output_units" in context["source_data"]:
            for role, label in (
                ("standard_labour_cost", "Standard labour cost"),
                ("actual_hours_at_standard_rate", "Actual hours at standard rate"),
                ("allowed_total_cost", "Allowed total cost"),
                ("actual_total_cost", "Actual total cost"),
            ):
                patterns[role] = rf"^{label}:[^\n=]*=\s*{MONEY}"
    elif rule == "costing_1":
        places = 2
        patterns = {
            role: rf"^{label}:[^\n=]*=\s*{MONEY}"
            for role, label in (
                ("setup_rate", "Set-up driver rate"),
                ("purchase_order_rate", "Purchase-order driver rate"),
                ("setup_overhead", "Set-up overhead assigned"),
                ("purchase_order_overhead", "Purchase-order overhead assigned"),
                ("total_overhead", "Total activity-based overhead"),
                ("overhead_per_unit", "Overhead cost per unit"),
            )
        }
        units = {
            "setup_rate": "GBP/setup",
            "purchase_order_rate": "GBP/order",
            "overhead_per_unit": "GBP/unit",
        }
    elif rule == "costing_3":
        places = 2
        patterns = {
            f"product_{product}_contribution_per_scarce_hour": rf"^Product {product.upper()}:[^\n=]*=\s*{MONEY} per scarce hour"
            for product in ("a", "b")
        }
        units = dict.fromkeys(patterns, "GBP/scarce hour")
    elif rule == "statement_extract":
        patterns = {
            "plant_cost": rf"^Plant cost:[^\n=]*=\s*{MONEY}",
            "plant_depreciation_charge": rf"^Plant depreciation:[^\n=]*=\s*{MONEY};",
            "plant_accumulated_depreciation": rf"^Plant depreciation:[^\n;]*;[^\n=]*=\s*{MONEY}",
            "plant_carrying_amount": rf"^Plant and machinery carrying amount:\s*{MONEY}",
            "motor_cost": rf"^Motor cost:[^\n=]*=\s*{MONEY};",
            "motor_depreciation_charge": rf"^Motor depreciation:[^\n=]*=\s*{MONEY}",
            "motor_accumulated_depreciation": rf"^Motor vehicles closing accumulated depreciation\s*{MONEY}",
            "motor_carrying_amount": rf"^Motor vehicles closing accumulated depreciation[^\n]*carrying amount\s*{MONEY}",
            "total_carrying_amount": rf"^Total non-current assets:\s*{MONEY}",
        }
    elif rule == "ledger_calculation":
        patterns = {
            "account_total": rf"^Balance the account at\s*{MONEY}",
            "closing_trade_receivables": rf"^Balance the account[^\n]*closing trade receivables of\s*{MONEY}",
        }
    elif rule == "accounting_concept":
        patterns = {
            "net_sales_transferred_to_income_statement": rf"^Debit sales returns[^\n]*transfer net sales of\s*{MONEY}"
        }
    elif rule == "company_statement":
        patterns = {
            "inventory_write_down": rf"^Damaged inventory write-down:[^\n=]*=\s*{MONEY}",
            "irrecoverable_debt": rf"^Irrecoverable debt:[^\n=]*=\s*{MONEY}",
            "new_debenture_interest": rf"^Debenture interest:[^\n=]*=\s*{MONEY}",
            "earlier_debenture_interest": rf"^Debenture interest:[^\n]* and [^\n=]*=\s*{MONEY}",
            "revenue": rf"^Revenue:\s*{MONEY}",
            "adjusted_cost_of_sales": rf"^Adjusted cost of sales:[^\n=]*=\s*{MONEY}",
            "gross_profit": rf"^Gross profit:[^\n=]*=\s*{MONEY}",
            "adjusted_administration_expenses": rf"^Administration expenses:[^\n=]*=\s*{MONEY}",
            "adjusted_marketing_expenses": rf"^Marketing expenses:[^\n=]*=\s*{MONEY}",
            "warehouse_expenses": rf"^Warehouse expenses:\s*{MONEY}",
            "insurance_claim": rf"^Other income — insurance claim:\s*{MONEY}",
            "finance_cost": rf"^Total finance cost:\s*{MONEY}",
            "profit_before_tax": rf"^Profit before tax:\s*{MONEY}",
            "taxation": rf"^Supplied taxation charge:\s*{MONEY}",
            "profit_for_year": rf"^Supplied taxation charge:[^\n;]*; final profit for the year:\s*{MONEY}",
        }
    elif rule == "partnership_1":
        for partner in context["source_data"]["new_profit_sharing_ratio"]:
            patterns.update(
                {
                    f"{partner}_goodwill_credit": rf"^Credit total goodwill[^\n]*{partner}\s*{MONEY}",
                    f"{partner}_goodwill_write_off": rf"^Write goodwill off[^\n]*{partner}\s*{MONEY}",
                    f"{partner}_cash_withdrawn": rf"^Record {partner}'s cash withdrawal of\s*{MONEY}",
                    f"{partner}_closing_capital": rf"^Closing capital balances:[^\n]*{partner}\s*{MONEY}",
                }
            )
    elif rule == "partnership_2":
        for period, label in (("first_period", "first"), ("second_period", "second")):
            patterns.update(
                {
                    f"{period}_profit": rf"^Apportion annual profit[^\n]*{label} period\s*{MONEY}",
                    f"{period}_drawings_interest": rf"^Interest on drawings:[^\n]*{label} period[^;\n]*total\s*{MONEY}",
                    f"{period}_salary": rf"^Morgan's annual salary[^\n]*{label} period\s*{MONEY}",
                    f"{period}_residual_profit": rf"^Residual profit:[^\n]*{label} period\s*{MONEY}",
                }
            )
            for partner in context["source_data"]["profit_sharing_ratios"][period]:
                patterns[f"{period}_{partner}_capital_interest"] = (
                    rf"^{label}-period interest on capital[^\n]*{partner}[^;\n]*gives\s*{MONEY}"
                )
                patterns[f"{period}_{partner}_profit_share"] = (
                    rf"Riley's first-period share\s*{MONEY}"
                    if partner == "Riley"
                    else rf"^{partner}'s residual-profit share[^\n]*{label} period\s*{MONEY}"
                )
    return [
        NumericOutput(
            role=role,
            unit=units.get(role, "GBP"),
            decimal_places=places,
            scheme_pattern=pattern,
            **(
                {"scheme_ending": ending}
                if (ending := _accounting_endings(rule).get(role))
                else {}
            ),
            sign="variance" if role in variance_roles else "signed",
        )
        for role, pattern in patterns.items()
    ]


# Complete code-owned row continuations; never a free suffix wildcard.
#
# Other computed quantities on the same row have their own output checks.
# Given quantities in working remain source inputs, not accepted alternatives.
def _accounting_endings(rule: str) -> dict[str, str]:
    money = rf"[−+\-]?£{NUMBER}"
    second = rf"; second period {money}\."
    if rule == "statement_extract":
        return {
            "plant_depreciation_charge": rf"; accumulated depreciation {money} \+ {money} = {money}\.",
            "motor_cost": rf"; accumulated depreciation {money} − {money} = {money}\.",
            "motor_accumulated_depreciation": rf"and carrying amount {money}\.",
        }
    if rule == "ledger_calculation":
        return {
            "account_total": rf"; carry down and bring down closing trade receivables of {money}\."
        }
    if rule == "accounting_concept":
        return {
            "net_sales_transferred_to_income_statement": r"to the income statement\."
        }
    if rule == "company_statement":
        return {
            "new_debenture_interest": rf"and {money} × {NUMBER}% × {NUMBER}/{NUMBER} = {money}\.",
            "insurance_claim": rf"\. The roof repair of {money} is already included in warehouse expenses\.",
            "taxation": rf"; final profit for the year: {money}\.",
        }
    if rule == "partnership_1":
        return {
            f"Alex_{role}": rf"; Morgan {money}\."
            for role in ("goodwill_credit", "goodwill_write_off", "closing_capital")
        }
    if rule == "partnership_2":
        riley = rf"; Riley's first-period share {money}\."
        return {
            **{
                f"first_period_{role}": second
                for role in ("profit", "salary", "residual_profit", "Alex_profit_share")
            },
            "first_period_drawings_interest": rf"; second period Alex {money}, Morgan {money}, total {money}\.",
            "first_period_Alex_capital_interest": rf"; Morgan {money} gives {money}; Riley {money} gives {money}\.",
            "first_period_Morgan_capital_interest": rf"; Riley {money} gives {money}\.",
            "second_period_Alex_capital_interest": rf"; Morgan {money} gives {money}\.",
            "first_period_Morgan_profit_share": rf"; second period {money}{riley}",
            "second_period_Morgan_profit_share": riley,
        }
    return {}


def _management_inputs(rule: str, source: dict[str, Any]) -> dict[str, Decimal]:
    data = {key: _number(source, key) for key in _management_units(rule, source)}
    if any(value < 0 for value in data.values()):
        raise ValueError("accounting source inputs must be non-negative")
    for key in (
        "total_setups",
        "total_purchase_orders",
        "product_units",
        "product_a_scarce_hours",
        "product_b_scarce_hours",
    ):
        if data.get(key) == 0:
            raise ValueError(f"accounting source field {key} must be positive")
    return data


def _management(context: dict[str, Any], rule: str) -> dict[str, Any]:
    data = _management_inputs(rule, context["source_data"])
    if rule == "contribution" and "low_units" in data:
        rate = _variable_production_rate(
            data["low_units"], data["low_cost"], data["high_units"], data["high_cost"]
        )
        fixed = data["high_cost"] - data["high_units"] * rate
        if fixed < 0:
            raise ValueError("Production observations imply negative fixed cost")
        margin = data["selling_price_per_unit"] - data["commission_per_unit"] - rate
        total = margin * data["units_sold"]
        return {
            "numeric_results": {
                "contribution_per_unit": margin,
                "contribution": total,
                "profit": total - fixed,
            },
            "steps": [
                "Divide the change in production costs by the change in output to obtain variable cost per unit.",
                "Deduct variable production costs at the higher output from its total cost to isolate annual fixed cost.",
                "Include sales commission once in variable cost per unit.",
                "Deduct both variable costs from the selling price to find unit contribution.",
                "Multiply unit contribution by forecast units sold.",
                "Deduct annual fixed cost from total contribution for profit.",
            ],
        }
    if rule == "contribution":
        unit_contribution = (
            data["selling_price_per_unit"] - data["variable_cost_per_unit"]
        )
        contribution = unit_contribution * data["units_sold"]
        values = {
            "contribution_per_unit": unit_contribution,
            "contribution": contribution,
            "profit": contribution - data["fixed_cost"],
        }
    elif rule == "budget":
        contribution = data["sales_receipts"] - data["variable_cost_payments"]
        profit = contribution - data["fixed_cost_payments"]
        flow = profit - data["capital_payment"]
        values = {
            "contribution": contribution,
            "budgeted_profit": profit,
            "net_cash_flow": flow,
            "closing_cash": data["opening_cash"] + flow,
        }
    elif rule == "variance_1" and _uses_invoice_variance(data):
        actual = data["invoice_a_total"] + data["invoice_b_total"]
        quantity = data["invoice_a_quantity_kg"] + data["invoice_b_quantity_kg"]
        standard = data["standard_price_per_kg"] * quantity
        values = {
            "total_quantity_purchased": quantity,
            "actual_purchase_cost": actual,
            "standard_cost_for_actual_quantity": standard,
            "direct_material_price_variance": standard - actual,
        }
    elif rule == "variance_1":
        difference = data["standard_price_per_kg"] - data["actual_price_per_kg"]
        values = {
            "price_difference": difference,
            "direct_material_price_variance": difference * data["actual_quantity_kg"],
        }
    elif rule == "variance_2" and "output_units" in data:
        hours = data["actual_hours"]
        if not hours:
            raise ValueError("accounting source field actual_hours must be positive")
        # Compare totals directly. Reconstructing an hourly rate from wages
        # can round a recurring decimal before the variances are reconciled.
        rate = data["standard_hourly_rate"]
        standard_minutes = data["output_units"] * data["standard_minutes_per_unit"]
        # Reconcile in sixtieths of a pound. A single minute at £1/hour
        # has no exact decimal representation in pounds.
        labour_sixtieths = standard_minutes * rate
        hours_at_standard_rate = hours * rate
        rate_variance = hours_at_standard_rate - data["actual_wages"]
        efficiency_sixtieths = (standard_minutes - hours * 60) * rate
        overhead = data["budgeted_fixed_overhead"] - data["actual_fixed_overhead"]
        allowed_sixtieths = labour_sixtieths + data["budgeted_fixed_overhead"] * 60
        actual = data["actual_wages"] + data["actual_fixed_overhead"]
        net_sixtieths = allowed_sixtieths - actual * 60
        if net_sixtieths != (rate_variance + overhead) * 60 + efficiency_sixtieths:
            raise ValueError("Labour and overhead variances fail to reconcile")
        return {
            "numeric_results": {
                "standard_labour_cost": labour_sixtieths / 60,
                "actual_hours_at_standard_rate": hours_at_standard_rate,
                "labour_rate_variance": rate_variance,
                "labour_efficiency_variance": efficiency_sixtieths / 60,
                "fixed_overhead_expenditure_variance": overhead,
                "allowed_total_cost": allowed_sixtieths / 60,
                "actual_total_cost": actual,
                "net_cost_variance": net_sixtieths / 60,
            },
            "steps": [
                "Convert the standard minutes for actual output to hours and cost them at the standard rate.",
                "Compute the cost of actual hours at the standard rate.",
                "Deduct actual wages from the standard cost of the hours worked.",
                "Compare allowed with actual hours at the standard rate.",
                "Compare budgeted and actual overhead expenditure.",
                "Combine standard labour for actual output with budgeted fixed overhead.",
                "Combine wages paid with actual fixed overhead.",
                "Reconcile the signed sum of all three variances with allowed less actual total cost.",
            ],
        }
    elif rule == "variance_2":
        values = {
            "labour_rate_variance": (
                data["standard_hourly_rate"] - data["actual_hourly_rate"]
            )
            * data["actual_hours"],
            "labour_efficiency_variance": (
                data["standard_hours"] - data["actual_hours"]
            )
            * data["standard_hourly_rate"],
            "fixed_overhead_expenditure_variance": data["budgeted_fixed_overhead"]
            - data["actual_fixed_overhead"],
        }
    elif rule == "costing_1":
        setup_rate = data["setup_cost_pool"] / data["total_setups"]
        order_rate = data["purchase_order_cost_pool"] / data["total_purchase_orders"]
        setup = setup_rate * data["product_setups"]
        order = order_rate * data["product_purchase_orders"]
        values = {
            "setup_rate": setup_rate,
            "purchase_order_rate": order_rate,
            "setup_overhead": setup,
            "purchase_order_overhead": order,
            "total_overhead": setup + order,
            "overhead_per_unit": (setup + order) / data["product_units"],
        }
    else:
        values = {
            f"product_{p}_contribution_per_scarce_hour": data[
                f"product_{p}_contribution"
            ]
            / data[f"product_{p}_scarce_hours"]
            for p in ("a", "b")
        }
    return {
        "numeric_results": values,
        "steps": [
            f"Compute {role.replace('_', ' ')} from the supplied inputs, retaining full precision."
            for role in values
        ],
    }


def _number(values: dict[str, Any], key: str) -> Decimal:
    value = values[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"accounting source field {key} must be numeric")
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError(f"accounting source field {key} must be finite")
    return result


def _exact(value: Decimal) -> int:
    if value != value.to_integral_value():
        raise ValueError("accounting calculation needs an explicit rounding policy")
    return int(value)


def _pounds(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _result(values: dict[str, int], steps: list[str]) -> dict[str, Any]:
    return {
        "answer": "\n".join(
            f"{label.replace('_', ' ')}: {'−' if amount < 0 else ''}£{abs(amount):,}"
            for label, amount in values.items()
        ),
        "steps": steps,
        "numeric_results": values,
        "evidence_ids": [],
    }


def _assets(context: dict[str, Any]) -> dict[str, Any]:
    opening = context["opening_balances"]
    transactions = context["transactions_at_start_of_year"]
    policy = context["depreciation_policy"]
    plant = opening["plant_and_machinery"]
    motor = opening["motor_vehicles"]
    plant_cost = _number(plant, "cost") + _number(transactions, "plant_purchase_cost")
    plant_charge = (
        plant_cost * _number(policy, "plant_straight_line_percent_on_cost") / 100
    )
    plant_depreciation = _number(plant, "accumulated_depreciation") + plant_charge
    motor_cost = _number(motor, "cost") - _number(transactions, "motor_disposal_cost")
    motor_before = _number(motor, "accumulated_depreciation") - _number(
        transactions, "motor_disposal_accumulated_depreciation"
    )
    motor_charge = (
        (motor_cost - motor_before)
        * _number(policy, "motor_reducing_balance_percent")
        / 100
    )
    motor_depreciation = motor_before + motor_charge
    plant_carrying = plant_cost - plant_depreciation
    motor_carrying = motor_cost - motor_depreciation
    return _result(
        {
            "plant_cost": _exact(plant_cost),
            "plant_depreciation_charge": _exact(plant_charge),
            "plant_accumulated_depreciation": _exact(plant_depreciation),
            "plant_carrying_amount": _exact(plant_carrying),
            "motor_cost": _exact(motor_cost),
            "motor_depreciation_charge": _exact(motor_charge),
            "motor_accumulated_depreciation": _exact(motor_depreciation),
            "motor_carrying_amount": _exact(motor_carrying),
            "total_carrying_amount": _exact(plant_carrying + motor_carrying),
        },
        [
            "Add the plant purchase to opening cost.",
            "Apply straight-line depreciation to closing plant cost.",
            "Deduct accumulated depreciation to obtain plant carrying amount.",
            "Remove the disposed motor vehicle's cost and accumulated depreciation.",
            "Apply reducing-balance depreciation to the remaining motor carrying amount.",
            "Deduct closing accumulated depreciation to obtain motor carrying amount.",
            "Add the two carrying amounts for total non-current assets.",
        ],
    )


def _ledger(context: dict[str, Any]) -> dict[str, Any]:
    data = context["source_data"]
    total = _number(data, "opening_trade_receivables") + _number(data, "credit_sales")
    closing = total - sum(
        _number(data, key)
        for key in (
            "sales_returns",
            "cash_received_from_credit_customers",
            "discount_allowed",
        )
    )
    return _result(
        {"account_total": _exact(total), "closing_trade_receivables": _exact(closing)},
        [
            "Enter opening receivables and credit sales on the debit side.",
            "Credit receipts, returns, and discounts.",
            "Balance the account and bring the closing receivable down as a debit.",
        ],
    )


def _sales(context: dict[str, Any]) -> dict[str, Any]:
    data = context["source_data"]
    net = _number(data, "gross_credit_sales") - _number(data, "sales_returns")
    return _result(
        {"net_sales_transferred_to_income_statement": _exact(net)},
        [
            "Credit gross sales.",
            "Debit sales returns.",
            "Transfer the net credit balance to the income statement.",
        ],
    )


def _income(context: dict[str, Any]) -> dict[str, Any]:
    data = context["source_data"]
    adjustments = context["adjustment_source_data"]
    policy = context["adjustment_policy"]
    if policy.get("round_each_adjustment_to_nearest_pound") is not True:
        raise ValueError("income statement requires an explicit whole-pound policy")
    nrv = _number(adjustments, "damaged_inventory_sale_proceeds") - _number(
        adjustments, "damaged_inventory_repair_cost"
    )
    write_down = max(Decimal(0), _number(adjustments, "damaged_inventory_cost") - nrv)
    debt = _pounds(
        _number(adjustments, "trade_receivable")
        * _number(policy, "irrecoverable_debt_percent")
        / 100
    )
    interest_charges = {
        period: _pounds(
            _number(adjustments, f"{period}_debenture")
            * _number(policy, f"{period}_debenture_rate_percent")
            / 100
            * _number(policy, f"{period}_debenture_months")
            / 12
        )
        for period in ("new", "earlier")
    }
    finance = sum(interest_charges.values())
    revenue = _exact(_number(data, "revenue"))
    cost_of_sales = _exact(_number(data, "cost_of_sales") + write_down)
    administration = _exact(_number(data, "administration_expenses") + debt)
    marketing = _exact(
        _number(data, "marketing_expenses") + _number(adjustments, "supplier_invoice")
    )
    warehouse = _exact(_number(data, "warehouse_expenses"))
    insurance = _exact(_number(adjustments, "insurance_claim"))
    tax = _exact(_number(adjustments, "current_tax_charge"))
    profit_before_tax = (
        revenue
        - cost_of_sales
        - administration
        - marketing
        - warehouse
        + insurance
        - finance
    )
    return _result(
        {
            "inventory_write_down": _exact(write_down),
            "irrecoverable_debt": debt,
            "new_debenture_interest": interest_charges["new"],
            "earlier_debenture_interest": interest_charges["earlier"],
            "revenue": revenue,
            "adjusted_cost_of_sales": cost_of_sales,
            "gross_profit": revenue - cost_of_sales,
            "adjusted_administration_expenses": administration,
            "adjusted_marketing_expenses": marketing,
            "warehouse_expenses": warehouse,
            "insurance_claim": insurance,
            "finance_cost": finance,
            "profit_before_tax": profit_before_tax,
            "taxation": tax,
            "profit_for_year": profit_before_tax - tax,
        },
        [
            "Net realisable value is sale proceeds less repair cost; write inventory down to that value.",
            "Add the inventory write-down to cost of sales and calculate gross profit.",
            "Add the irrecoverable proportion of the receivable to administration expenses.",
            "Accrue the unrecorded supplier invoice in marketing expenses.",
            "Keep the roof repair in warehouse expenses and recognise the supplied insurance claim separately.",
            "Time-apportion both debenture interest charges, rounding each adjustment as instructed.",
            "Deduct all adjusted expenses and add other income to obtain profit before tax.",
            "Deduct the supplied taxation charge to obtain profit for the year.",
        ],
    )


def _ratio_total(ratio: dict[str, Any]) -> Decimal:
    weights = [_number(ratio, partner) for partner in ratio]
    if not weights or min(weights) < 0 or max(weights) == 0:
        raise ValueError(
            "profit sharing requires non-negative weights with a positive total"
        )
    return sum(weights, Decimal())


def _retirement(context: dict[str, Any]) -> dict[str, Any]:
    data = context["source_data"]
    old_ratio = data["old_profit_sharing_ratio"]
    new_ratio = data["new_profit_sharing_ratio"]
    old_total = _ratio_total(old_ratio)
    new_total = _ratio_total(new_ratio)
    goodwill = _number(data, "goodwill")
    values: dict[str, int] = {}
    if (
        data.get("retained_percent") != 80
        or data.get("round_retained_to_gbp") != 100
        or "target_capital" in data
    ):
        raise ValueError("The retirement rule differs from the printed retention terms")
    for partner in new_ratio:
        credit = goodwill * _number(old_ratio, partner) / old_total
        write_off = goodwill * _number(new_ratio, partner) / new_total
        adjusted = _number(data["opening_capital"], partner) + credit - write_off
        target = (adjusted * Decimal("0.8")).quantize(
            Decimal("1E2"), rounding=ROUND_HALF_UP
        )
        withdrawal = adjusted - target
        values[f"{partner}_goodwill_credit"] = _exact(credit)
        values[f"{partner}_goodwill_write_off"] = _exact(write_off)
        values[f"{partner}_cash_withdrawn"] = _exact(withdrawal)
        values[f"{partner}_closing_capital"] = _exact(target)
    return _result(
        values,
        [
            "Enter the continuing partners' opening capitals.",
            "Credit goodwill in the old profit-sharing ratio.",
            "Write goodwill off only against the continuing partners in the new ratio.",
            "Round 80% of each adjusted capital to the nearest £100 and withdraw the balance.",
            "Balance and bring down both continuing capital accounts.",
        ],
    )


def _appropriation(context: dict[str, Any]) -> dict[str, Any]:
    data = context["source_data"]
    values: dict[str, int] = {}
    periods = data.get("period_months")
    if (
        not isinstance(periods, (list, tuple))
        or len(periods) != 2
        or any(type(n) is not int or n <= 0 for n in periods)
        or sum(periods) != 12
    ):
        raise ValueError(
            "accounting periods must divide the year into two whole-month intervals"
        )
    retirement = data["retirement"]
    if (
        data["profit_sharing_ratios"]["first_period"]
        != retirement["old_profit_sharing_ratio"]
        or data["profit_sharing_ratios"]["second_period"]
        != retirement["new_profit_sharing_ratio"]
        or "capital_balances" in data
    ):
        raise ValueError("Appropriation data differs from the retirement terms")
    retirement_values = _retirement({"source_data": retirement})["numeric_results"]
    closing = {
        partner: retirement_values[f"{partner}_closing_capital"]
        for partner in retirement["new_profit_sharing_ratio"]
    }
    for index, period in enumerate(("first_period", "second_period")):
        months = Decimal(periods[index])
        profit = _number(data, "profit_for_year") * months / 12
        drawings = sum(
            (
                _number(data["interest_on_drawings"][period], partner)
                for partner in data["interest_on_drawings"][period]
            ),
            Decimal(),
        )
        capitals = retirement["opening_capital"] if index == 0 else closing
        interest = {
            partner: _number(capitals, partner)
            * _number(data, "capital_interest_rate_percent")
            / 100
            * months
            / 12
            for partner in capitals
        }
        salary = _number(data["partner_salary_per_year"], "Morgan") * months / 12
        residual = profit + drawings - salary - sum(interest.values())
        ratio = data["profit_sharing_ratios"][period]
        total = _ratio_total(ratio)
        values[f"{period}_profit"] = _exact(profit)
        values[f"{period}_drawings_interest"] = _exact(drawings)
        values[f"{period}_salary"] = _exact(salary)
        values[f"{period}_residual_profit"] = _exact(residual)
        for partner, amount in interest.items():
            values[f"{period}_{partner}_capital_interest"] = _exact(amount)
        for partner in ratio:
            values[f"{period}_{partner}_profit_share"] = _exact(
                residual * _number(ratio, partner) / total
            )
    return _result(
        values,
        [
            "Apportion the annual profit between the two periods.",
            "Add each period's interest on drawings.",
            "Calculate interest on opening capitals for the first period.",
            "Calculate interest on revised capitals for the second period.",
            "Time-apportion Morgan's salary.",
            "Calculate the residual profit in each period.",
            "Allocate the first residual profit in the old ratio.",
            "Allocate the second residual profit in the new ratio.",
        ],
    )
