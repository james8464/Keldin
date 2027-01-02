# Deterministic selected responses derived only from candidate-visible inputs.

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, DecimalException, InvalidOperation
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from Backend.Core.subjects.accounting_selected_response import (
    ACCOUNTING_SELECTED_RESPONSE_VERSION,
    solve_accounting_selected_response,
)
from Backend.Core.subjects.ocr_economics_choices import (
    CALCULATION_INPUT_WORK,
    CALCULATION_PLACES,
    OCRCalculation,
    ocr_calculation_case,
)

SELECTED_RESPONSE_VERSION: Literal["selected-response-v1"] = "selected-response-v1"
AQA_BUSINESS_CHOICE_INSTRUCTION = (
    "Answer all 15 questions. Select one answer for each question."
)
AQA_ECONOMICS_CHOICE_INSTRUCTION = (
    "Answer all 30 questions. For each question, select one answer."
)
# OCR prints a response-box direction in place of the generic section text.
OCR_ECONOMICS_CHOICE_INSTRUCTION = (
    "Write your answer to each question in the box provided."
)
AQA_ECONOMIC_SHIFT_SCOPE = "aqa-economics-figure-shift-v1"
AQA_ECONOMICS_STEM_TRANSFORM_SCOPE = "aqa-economics-choice-transform-v1"
AQA_ECONOMICS_STEM_ANALYSE_SCOPE = "aqa-economics-choice-analyse-v1"
AQA_ECONOMICS_STEM_TRANSFORMS = frozenset(
    {
        "opportunity_cost_change",
        "elastic_revenue_change",
        "trade_elasticity_effect",
        "index_percentage_increase",
        "index_percentage_decrease",
        "index_percentage_change",
    }
)
AQA_ECONOMICS_STEM_ANALYSES = frozenset(
    {
        "income_distribution_change",
        "interest_rate_demand_change",
    }
)
AQA_BUSINESS_CHOICE_TRANSFORM_SCOPE = "aqa-business-choice-transform-v1"
AQA_BUSINESS_CHOICE_ANALYSE_SCOPE = "aqa-business-choice-analyse-v1"
AQA_BUSINESS_CONCEPT_CHOICE_SCOPE = "aqa-business-concept-choice-v1"
AQA_BUSINESS_CHOICE_MODES = {
    "gross_profit": ("transform", "stem"),
    "after_tax_profit": ("transform", "figure"),
    "highest_productivity": ("transform", "figure"),
    "break_even_change": ("analyse", "figure"),
    "strategic_drift": ("analyse", "figure"),
    "performance_statements": ("analyse", "figure"),
}
_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")

SelectedOperation = Literal[
    "index_percentage_increase",
    "index_percentage_decrease",
    "index_percentage_change",
    "consumer_price_inflation",
    "exchange_purchase_cost",
    "unit_labour_cost_reduction",
    "four_firm_concentration",
    "signed_cross_price_elasticity",
    "simple_expenditure_multiplier",
    "economic_shift",
    "opportunity_cost_change",
    "elastic_revenue_change",
    "income_distribution_change",
    "interest_rate_demand_change",
    "trade_elasticity_effect",
    "gross_profit",
    "after_tax_profit",
    "highest_productivity",
    "performance_statements",
    "break_even_change",
    "strategic_drift",
]
SelectedUnit = Literal[
    "index", "percent", "effect", "GBPm", "quantity", "classification"
]

_OPERATION_FORMAT_POLICY: dict[str, tuple[SelectedUnit, int]] = {
    **{
        operation: ("quantity", places)
        for operation, places in CALCULATION_PLACES.items()
    },
    "index_percentage_increase": ("index", 1),
    "index_percentage_decrease": ("index", 1),
    "index_percentage_change": ("percent", 1),
    "economic_shift": ("effect", 0),
    "opportunity_cost_change": ("quantity", 0),
    "elastic_revenue_change": ("effect", 0),
    "income_distribution_change": ("effect", 0),
    "interest_rate_demand_change": ("effect", 0),
    "trade_elasticity_effect": ("effect", 0),
    "gross_profit": ("GBPm", 0),
    "after_tax_profit": ("GBPm", 0),
    "highest_productivity": ("classification", 0),
    "performance_statements": ("classification", 0),
    "break_even_change": ("effect", 0),
    "strategic_drift": ("classification", 0),
}


class SelectedResponseRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1)
    target: Decimal | None = None
    actual: Decimal | None = None
    output: Decimal | None = None
    employees: Decimal | None = None
    better_when: Literal["higher", "lower"] | None = None


class SelectedResponseContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal["selected-response-v1"] = SELECTED_RESPONSE_VERSION
    operation: SelectedOperation
    inputs: dict[str, Decimal | str] = Field(default_factory=dict)
    rows: list[SelectedResponseRow] = Field(default_factory=list)
    unit: SelectedUnit
    decimal_places: int = Field(ge=0, le=4, strict=True)


def business_selected_response_printed_table(
    number: int, contract: SelectedResponseContract
) -> list[list[str]]:
    values = contract.inputs
    if number == 7:
        return [
            ["Financial data", "£m"],
            ["Sales revenue", str(values["revenue"])],
            ["Cost of sales", str(values["cost_of_sales"])],
            ["Operating expenses", str(values["operating_expenses"])],
            ["Taxation", str(values["taxation"])],
        ]
    if number == 10:
        return [
            ["Factory", "Output", "Employees"],
            *[
                [row.label, str(row.output), str(row.employees)]
                for row in contract.rows
            ],
        ]
    if number == 12:
        return [
            ["Evidence", "Observed rate of change"],
            ["External environment", str(values["external_change"]).title()],
            ["Business strategy", str(values["strategic_change"]).title()],
        ]
    if number == 13:
        return [
            ["Measure of performance", "Target", "Actual"],
            *[[row.label, f"{row.target}%", f"{row.actual}%"] for row in contract.rows],
        ]
    return []


def business_choice_printed_source(
    number: int, contract: SelectedResponseContract
) -> str:
    if number == 6 and contract.operation == "break_even_change":
        return (
            "Figure 1 shows break-even point N left of M, a steeper new revenue line, "
            "and a flatter new total cost line with the same fixed-cost intercept."
        )
    return "\n".join(
        " | ".join(row)
        for row in business_selected_response_printed_table(number, contract)
    )


# Match only a complete displayed scalar. Leading-zero strings may be codes
# or binary data. Currency, percentage and unitless amounts stay distinct.
_CHOICE_SCALAR = re.compile(
    r"(?P<sign>[+−-])? ?(?:(?P<currency>[£€$]) ?(?P<currency_sign>[+−-])? ?)?"
    r"(?P<integer>0|[1-9][0-9]*|[1-9][0-9]{0,2}(?:,[0-9]{3})+)"
    r"(?:\.(?P<fraction>[0-9]+))? ?(?P<percent>%|per cent|percent)?"
)


def numeric_choice_identity(choice: str) -> tuple[str, ...] | None:
    scalar = _CHOICE_SCALAR.fullmatch(" ".join(choice.casefold().split()))
    if (
        not scalar
        or (scalar["sign"] and scalar["currency_sign"])
        or (scalar["currency"] and scalar["percent"])
    ):
        return None
    integer = scalar["integer"].replace(",", "")
    fraction = (scalar["fraction"] or "").rstrip("0")
    signed = scalar["sign"] or scalar["currency_sign"]
    negative = signed in {"-", "−"} and (integer != "0" or bool(fraction))
    unit = scalar["currency"] or ("%" if scalar["percent"] else "")
    return ("scalar", unit, "-" if negative else "", integer, fraction)


def choice_identity(choice: str) -> tuple[str, ...]:
    if scalar := numeric_choice_identity(choice):
        return scalar
    normalised = " ".join(choice.casefold().split())
    # Only these two account noun phrases share one explicit predicate. Do not
    # reorder debit/credit clauses or treat a whole sentence as a bag of words.
    coordinate = re.fullmatch(
        r"(.+\b(?:increases|decreases)) "
        r"(the (?:[a-z]+ ){0,4}account) and "
        r"(the (?:[a-z]+ ){0,4}account)\.?",
        normalised,
    )
    if coordinate:
        prefix, left, right = coordinate.groups()
        return (prefix, *sorted((left, right)))
    return (normalised,)


def solve_business_concept_choice(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "multiple_choice"
        or type(item.get("marks")) is not int
        or item.get("marks") != 1
    ):
        return None
    premise = re.fullmatch(
        r"Which Ansoff option combines (new|existing) products with (new|existing) markets\?",
        item["prompt"],
    )
    if premise is None:
        return None
    products, markets = premise.groups()
    strategies = {
        "existing": {"existing": "Market penetration", "new": "Market development"},
        "new": {"existing": "Product development", "new": "Diversification"},
    }[products]
    expected = strategies[markets]
    options = [
        choice for choice in item["choices"] if choice.casefold() == expected.casefold()
    ]
    if len(options) != 1:
        raise ValueError(
            "the printed Ansoff question requires one correct strategy option"
        )
    return {
        "answer": options[0],
        "steps": [
            f"For {products} products, the Ansoff matrix gives "
            f"{strategies['existing']} in existing markets and "
            f"{strategies['new']} in new markets.",
            f"The question specifies {markets} markets, so the strategy is {expected}.",
        ],
        "mark_points": options,
        "evidence_ids": [],
        "verified_scope": AQA_BUSINESS_CONCEPT_CHOICE_SCOPE,
    }


# Build a contract from the one operation-owned output format policy.
def selected_response_contract(
    operation: SelectedOperation,
    *,
    inputs: dict[str, Decimal | str] | None = None,
    rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    unit, decimal_places = _OPERATION_FORMAT_POLICY[operation]
    return SelectedResponseContract(
        operation=operation,
        inputs=inputs or {},
        rows=[SelectedResponseRow.model_validate(row) for row in rows or []],
        unit=unit,
        decimal_places=decimal_places,
    ).model_dump(mode="json")


@dataclass(frozen=True, slots=True)
class _SelectedResult:
    expected_text: str
    steps: list[str]
    numeric_results: dict[str, float] = field(default_factory=dict)


# Return a one-choice solution for a supported public-input contract.
def solve_selected_response(item: dict[str, Any]) -> dict[str, Any] | None:
    context = item.get("authoring_context")
    raw_contract = (
        context.get("selected_response_contract") if isinstance(context, dict) else None
    )
    if raw_contract is None:
        return None
    if (
        isinstance(raw_contract, dict)
        and raw_contract.get("version") == ACCOUNTING_SELECTED_RESPONSE_VERSION
    ):
        return solve_accounting_selected_response(item)
    if (
        item.get("kind") != "multiple_choice"
        or type(item.get("marks")) is not int
        or item.get("marks") != 1
    ):
        raise ValueError("selected-response contract requires a one-mark choice item")
    contract = SelectedResponseContract.model_validate(raw_contract)
    if (contract.unit, contract.decimal_places) != _OPERATION_FORMAT_POLICY[
        contract.operation
    ]:
        raise ValueError(
            f"{contract.operation} violates selected response format policy"
        )
    choices = item.get("choices")
    if (
        not isinstance(choices, list)
        or len(choices) != 4
        or any(not isinstance(choice, str) or not choice.strip() for choice in choices)
    ):
        raise ValueError("selected-response contract requires four choices")
    normalized_choices = [" ".join(choice.casefold().split()) for choice in choices]
    if len(set(normalized_choices)) != 4:
        raise ValueError("selected-response contract requires four distinct choices")
    if contract.rows:
        normalized_labels = [
            " ".join(row.label.casefold().split()) for row in contract.rows
        ]
        if len(set(normalized_labels)) != len(normalized_labels):
            raise ValueError("selected response requires distinct row labels")

    try:
        handler = _OPERATION_HANDLERS[contract.operation]
    except KeyError as error:
        raise ValueError("unsupported selected-response operation") from error
    try:
        result = handler(item, contract, choices)
    except DecimalException as error:
        raise ValueError(
            "selected response arithmetic exceeds supported precision"
        ) from error

    matches = [
        index
        for index, choice in enumerate(choices)
        if choice.strip().casefold() == result.expected_text.casefold()
    ]
    if len(matches) != 1:
        raise ValueError("selected response must have exactly one semantic option")
    answer = choices[matches[0]].strip()
    return {
        "steps": result.steps,
        "answer": answer,
        "mark_points": [answer],
        "evidence_ids": [],
        "alternatives": [],
        "partial_credit_boundaries": [],
        "follow_through_rules": [],
        "numeric_results": result.numeric_results,
    }


def _check_printed_index(
    item: dict[str, Any], operation: SelectedOperation, first: Decimal, second: Decimal
) -> None:
    # AQA freezes the entire stem. A correct calculation cannot rescue a
    # question whose words disagree with the operation or the printed values.
    if not item["authoring_context"].get("preserve_prompt"):
        return
    if operation == "index_percentage_change":
        start, end = f"{first:.1f}", f"{second:.1f}"
        stem = f"An economic activity index rises from {start} to {end}. What is the percentage change?"
        if second <= first:
            raise ValueError("The printed index must rise")
    else:
        start, end = f"{first:.0f}", f"{second:.0f}"
        direction = "rises" if operation == "index_percentage_increase" else "falls"
        stem = f"An economic activity index is {start} and {direction} by {end}%. What is its new value?"
    if (Decimal(start), Decimal(end)) != (first, second) or item.get("prompt") != stem:
        raise ValueError("The printed index question disagrees with the source values")


def _solve_index_percentage_increase(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(contract, {"base", "rate_percent"})
    base = _decimal(contract.inputs["base"])
    rate = _decimal(contract.inputs["rate_percent"])
    if base <= 0 or rate <= 0:
        raise ValueError("index selected response inputs must be finite and positive")
    _check_printed_index(item, contract.operation, base, rate)
    expected = _round_half_up(
        base * (Decimal(1) + rate / Decimal(100)), contract.decimal_places
    )
    expected_text = _numeric_choice(choices, expected, contract.decimal_places)
    steps = [
        "Read the initial index and the percentage rise from the question.",
        "Multiply the candidate-visible base index by one plus the percentage rate.",
    ]
    numeric_results = {"selected_value": float(expected)}
    return _SelectedResult(expected_text, steps, numeric_results)


def _solve_index_percentage_decrease(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(contract, {"base", "rate_percent"})
    base = _decimal(contract.inputs["base"])
    rate = _decimal(contract.inputs["rate_percent"])
    if base <= 0 or rate <= 0 or rate >= 100:
        raise ValueError("index selected response inputs must be finite and positive")
    _check_printed_index(item, contract.operation, base, rate)
    expected = _round_half_up(
        base * (Decimal(1) - rate / Decimal(100)), contract.decimal_places
    )
    expected_text = _numeric_choice(choices, expected, contract.decimal_places)
    steps = [
        "Read the initial index and the percentage fall from the question.",
        "Multiply the candidate-visible base index by one minus the percentage rate.",
    ]
    numeric_results = {"selected_value": float(expected)}
    return _SelectedResult(expected_text, steps, numeric_results)


def _solve_index_percentage_change(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(contract, {"initial", "final"})
    initial = _decimal(contract.inputs["initial"])
    final = _decimal(contract.inputs["final"])
    if initial <= 0 or final < 0:
        raise ValueError("index selected response inputs must be finite and positive")
    _check_printed_index(item, contract.operation, initial, final)
    expected = _round_half_up(
        (final - initial) / initial * Decimal(100), contract.decimal_places
    )
    expected_text = _percent_choice(choices, expected, contract.decimal_places)
    steps = [
        "Subtract the initial index from the final index.",
        "Divide the change by the initial index and express it as a percentage.",
    ]
    numeric_results = {"selected_value": float(expected)}
    return _SelectedResult(expected_text, steps, numeric_results)


def _solve_economic_shift(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(
        contract,
        {"curve", "direction", "scope", "x_axis", "y_axis"},
    )
    values = {key: str(value) for key, value in contract.inputs.items()}
    expected_axes = (
        ("Real output", "Price level")
        if values["scope"] == "aggregate"
        else ("Quantity", "Price")
        if values["scope"] == "market"
        else None
    )
    if expected_axes is None or (values["x_axis"], values["y_axis"]) != expected_axes:
        raise ValueError("economic shift has invalid public axes")
    try:
        curve, direction, scope = values["curve"], values["direction"], values["scope"]
        expected_text = {
            (
                "D",
                "right",
                "market",
            ): "Equilibrium price rises and equilibrium quantity rises",
            (
                "D",
                "left",
                "market",
            ): "Equilibrium price falls and equilibrium quantity falls",
            (
                "S",
                "right",
                "market",
            ): "Equilibrium price falls and equilibrium quantity rises",
            (
                "S",
                "left",
                "market",
            ): "Equilibrium price rises and equilibrium quantity falls",
            ("AD", "right", "aggregate"): "The price level rises and real output rises",
            ("AD", "left", "aggregate"): "The price level falls and real output falls",
            (
                "SRAS",
                "right",
                "aggregate",
            ): "The price level falls and real output rises",
            (
                "SRAS",
                "left",
                "aggregate",
            ): "The price level rises and real output falls",
            (
                "LRAS",
                "right",
                "aggregate",
            ): "The price level falls and real output rises",
            (
                "LRAS",
                "left",
                "aggregate",
            ): "The price level rises and real output falls",
        }[(curve, direction, scope)]
    except KeyError as error:
        raise ValueError("economic shift has invalid public inputs") from error
    steps = [
        "Identify which curve shifts and in which direction in the figure.",
        "Compare the two equilibrium intersections on both labelled axes.",
    ]
    return _SelectedResult(expected_text, steps)


def _solve_opportunity_cost_change(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    prompt = item.get("prompt")
    if not isinstance(prompt, str) or not all(
        re.search(rf"\bproduct\s+{label}\b", prompt, re.IGNORECASE)
        for label in ("x", "y")
    ):
        raise ValueError(
            "opportunity-cost product labels must match product X and product Y "
            "in the public stem and source-owned choices"
        )
    values = _opportunity_cost_source_values(contract)
    secondary_loss = values["secondary_before"] - values["secondary_after"]
    _validate_opportunity_cost_stem(prompt, values)
    expected_text = _quantity_choice(choices, secondary_loss, contract.decimal_places)
    steps = [
        "Identify product Y, whose production falls, as the output forgone to make more product X.",
        "Subtract the later quantity of product Y from its earlier quantity.",
    ]
    numeric_results = {"opportunity_cost": float(secondary_loss)}
    return _SelectedResult(expected_text, steps, numeric_results)


def _opportunity_cost_source_values(
    contract: SelectedResponseContract,
) -> dict[str, Decimal]:
    """Validate public shape, format and domain before solving or disclosure."""
    if (
        contract.operation != "opportunity_cost_change"
        or (contract.unit, contract.decimal_places)
        != _OPERATION_FORMAT_POLICY["opportunity_cost_change"]
    ):
        raise ValueError(
            "opportunity-cost source violates selected response format policy"
        )
    _require_contract_shape(
        contract,
        {"primary_before", "secondary_before", "primary_after", "secondary_after"},
    )
    values = {key: _decimal(value) for key, value in contract.inputs.items()}
    if (
        any(value < 0 for value in values.values())
        or values["primary_after"] <= values["primary_before"]
        or values["secondary_after"] >= values["secondary_before"]
    ):
        raise ValueError("opportunity-cost source has invalid public values")
    return values


_OPPORTUNITY_COST_NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
_OPPORTUNITY_COST_VERBS = {
    "increase": r"rises?|raises?|increases?|grows?|expands?",
    "decrease": r"falls?|decreases?|declines?|drops?",
    "neutral": r"changes?|moves?|goes",
}


def _opportunity_cost_stem_grammar() -> dict[str, str]:
    """One serializable grammar shared by the public writer and the validator."""
    number = _OPPORTUNITY_COST_NUMBER
    verbs = "|".join(_OPPORTUNITY_COST_VERBS.values())
    fact = (
        rf"\b(?:(?:the\s+)?(?:production|output)\s+of\s+)?"
        rf"product (?P<label>x|y)\b(?:['’]s)?\s*"
        rf"(?:(?:output|production)\s+)?"
        rf"(?P<verb>{verbs})\s+from\s+(?P<before>{number})"
        rf"(?:\s+units)?\s+to\s+(?P<after>{number})\s+units\b"
    )
    extra = rf"(?:the\s+)?(?:extra|additional)\s+{number}\s+units(?:\s+of\s+product x)?"
    product = r"(?:the\s+)?(?:(?:output|production)\s+of\s+)?product x"
    increase = (
        rf"(?:increasing|expanding|raising)\s+{product}(?:\s+by\s+{number}\s+units)?"
    )
    expansion = rf"(?:expand|increase|raise)\s+{product}\s+by\s+{number}\s+units"
    cost = rf"opportunity cost(?:\s+of\s+(?:{extra}|{increase}))?"
    sacrifice = rf"(?:quantity|output|units)\s+(?:sacrificed|forgone|given up)\s+(?:for\s+{extra}|to\s+{expansion})"
    sacrifice += r"|(?:quantity|output) of product y (?:forgone|sacrificed|given up)"
    request = r"(?:what is|which option (?:gives|shows)|select|calculate|identify|determine|find)\s+(?:the\s+)?"
    return {
        "prefix": r"(?:a factory reallocates resources:\s*|a producer\s+)?",
        "fact": fact,
        "preposed_fact": (
            rf"\b(?P<verb>{verbs})\s+(?:the\s+)?(?:output|production) of product "
            rf"(?P<label>x|y) from (?P<before>{number})(?: units)? to (?P<after>{number}) units\b"
        ),
        "shared_facts": (
            rf"a producer (?P<verb>moves|changes) output of product (?P<first_label>x|y) "
            rf"from (?P<first_before>{number}) to (?P<first_after>{number}) units "
            rf"and (?:output of )?product (?P<second_label>x|y) "
            rf"from (?P<second_before>{number}) to (?P<second_after>{number}) units\b"
        ),
        "connector": r"\s*(?:,?\s*(?:while|whereas|and)|;|\.)\s*",
        "task": rf"[.;]?\s*{request}(?:{cost}|{sacrifice})(?:,?\s+in units of product y)?[?.]?",
    }


def public_selected_response_stem_constraints(
    context: dict[str, Any],
) -> dict[str, Any] | None:
    """Disclose supported public composition, never the solved choice or credit."""
    raw = context.get("selected_response_contract")
    if not isinstance(raw, dict) or raw.get("operation") != "opportunity_cost_change":
        return None
    contract = SelectedResponseContract.model_validate(raw)
    values = _opportunity_cost_source_values(contract)
    facts = []
    for label, role, verb in (
        ("X", "primary", "increases"),
        ("Y", "secondary", "decreases"),
    ):
        before, after = (f"{role}_before", f"{role}_after")
        start, end = values[before], values[after]
        start_text, end_text = (
            format(start.normalize(), "f"),
            format(end.normalize(), "f"),
        )
        direction = "increase" if role == "primary" else "decrease"
        facts.append(
            {
                "product": label,
                "before_field": before,
                "after_field": after,
                "unit": "units",
                "direction": direction,
                "verb_pattern": _OPPORTUNITY_COST_VERBS[direction]
                + "|"
                + _OPPORTUNITY_COST_VERBS["neutral"],
                "clause_example": f"product {label} {verb} from {start_text} to {end_text} units",
            }
        )
    gain = values["primary_after"] - values["primary_before"]
    gain_text = format(gain.normalize(), "f")
    return {
        "operation": contract.operation,
        "composition": (
            "Compose prefix + two fact clauses in either order with one connector, or use shared_facts, then one task. "
            "The regex patterns consume all text after case/whitespace normalization. Keep source roles, "
            "directions, quantities and answer unit; add no narrative or assumptions. Unsupported wording is refused."
        ),
        "grammar_patterns": _opportunity_cost_stem_grammar(),
        "facts": facts,
        "prefix_examples": ["", "A factory reallocates resources: ", "A producer "],
        "connector_examples": ["; ", " while ", " whereas ", " and ", ". "],
        "task_examples": [
            f"Select the quantity sacrificed to expand product X by {gain_text} units.",
            f"What is the opportunity cost of the extra {gain_text} units of product X?",
        ],
        "requested_quantity": gain_text,
        "answer_unit": "units of product Y",
    }


def _validate_opportunity_cost_stem(prompt: str, values: dict[str, Decimal]) -> None:
    """Consume the disclosed grammar; unsupported valid paraphrases fail closed.

    This is not a general natural-language interpreter. Never discard residual
    text that could change meaning. Public examples do not relax role checks.
    """
    text = " ".join(prompt.casefold().split())
    grammar = _opportunity_cost_stem_grammar()
    if shared := re.match(grammar["shared_facts"], text):
        facts = [
            {key: shared[f"{position}_{key}"] for key in ("label", "before", "after")}
            | {"verb": shared["verb"]}
            for position in ("first", "second")
        ]
        task_start = shared.end()
    else:
        spans = sorted(
            [
                *re.finditer(grammar["fact"], text),
                *re.finditer(grammar["preposed_fact"], text),
            ],
            key=lambda match: match.start(),
        )
        if len(spans) != 2:
            raise ValueError(
                "opportunity-cost public fact clauses are missing or ambiguous"
            )
        if not re.fullmatch(
            grammar["prefix"], text[: spans[0].start()]
        ) or not re.fullmatch(
            grammar["connector"], text[spans[0].end() : spans[1].start()]
        ):
            raise ValueError(
                "opportunity-cost fact connectors contain unsupported text"
            )
        facts = [span.groupdict() for span in spans]
        task_start = spans[1].end()
    if {fact["label"] for fact in facts} != {"x", "y"}:
        raise ValueError(
            "opportunity-cost public product roles are missing or ambiguous"
        )
    for fact in facts:
        role = "primary" if fact["label"] == "x" else "secondary"
        before, after = Decimal(fact["before"]), Decimal(fact["after"])
        up = re.fullmatch(_OPPORTUNITY_COST_VERBS["increase"], fact["verb"]) is not None
        down = (
            re.fullmatch(_OPPORTUNITY_COST_VERBS["decrease"], fact["verb"]) is not None
        )
        if (
            (before, after) != (values[f"{role}_before"], values[f"{role}_after"])
            or (up and after <= before)
            or (down and after >= before)
        ):
            raise ValueError("opportunity-cost public product/value roles changed")

    # Full consumption matters: a recognized question followed by an assumption
    # or contradiction is not the same task. Only Y may be the answer unit.
    task = text[task_start:].strip()
    if not re.fullmatch(grammar["task"], task):
        raise ValueError(
            "opportunity-cost task or answer unit contains unsupported text"
        )
    quantities = re.findall(_OPPORTUNITY_COST_NUMBER, task)
    if quantities:
        gain = values["primary_after"] - values["primary_before"]
        if len(quantities) != 1 or Decimal(quantities[0]) != gain:
            raise ValueError(
                "opportunity-cost requested increase or quantity unit changed"
            )


def _solve_elastic_revenue_change(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(
        contract,
        {"price_before", "quantity_before", "price_after", "quantity_after"},
    )
    values = {key: _decimal(value) for key, value in contract.inputs.items()}
    if any(value <= 0 for value in values.values()):
        raise ValueError("revenue source has invalid public values")
    before = values["price_before"] * values["quantity_before"]
    after = values["price_after"] * values["quantity_after"]
    expected_text = (
        "Total expenditure rises"
        if after > before
        else "Total expenditure falls"
        if after < before
        else "Total expenditure is unchanged"
    )
    steps = [
        f"{values['price_before']:f} × {values['quantity_before']:f} = {before:f}. "
        f"{values['price_after']:f} × {values['quantity_after']:f} = {after:f}.",
        f"Change = {after - before:+f}.",
    ]
    numeric_results = {
        "expenditure_before": float(before),
        "expenditure_after": float(after),
    }
    return _SelectedResult(expected_text, steps, numeric_results)


def _solve_income_distribution_change(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(
        contract,
        {
            "poorest_share_before",
            "richest_share_before",
            "poorest_share_after",
            "richest_share_after",
        },
    )
    values = {key: _decimal(value) for key, value in contract.inputs.items()}
    for period in ("before", "after"):
        poorest = values[f"poorest_share_{period}"]
        richest = values[f"richest_share_{period}"]
        if not 0 <= poorest <= richest <= 100 or poorest > 100 - richest:
            raise ValueError("income-distribution source has invalid public shares")
    before = values["richest_share_before"] - values["poorest_share_before"]
    after = values["richest_share_after"] - values["poorest_share_after"]
    expected_text = (
        "Income inequality falls"
        if after < before
        else "Income inequality rises"
        if after > before
        else "Income inequality is unchanged"
    )
    steps = [
        f"Income share gap in percentage points: {values['richest_share_before']:f} − "
        f"{values['poorest_share_before']:f} = {before:f}. "
        f"{values['richest_share_after']:f} − {values['poorest_share_after']:f} = {after:f}.",
        f"Change = {after - before:+f} percentage points.",
    ]
    return _SelectedResult(expected_text, steps)


def _solve_interest_rate_demand_change(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(
        contract,
        {"interest_rate_before", "interest_rate_after", "credit_share_percent"},
    )
    before = _decimal(contract.inputs["interest_rate_before"])
    after = _decimal(contract.inputs["interest_rate_after"])
    share = _decimal(contract.inputs["credit_share_percent"])
    if before < 0 or after < 0 or share <= 0 or share > 100:
        raise ValueError("interest-rate source has an invalid public credit share")
    if after > before:
        movement, cost, effect = "rise", "higher", "weaken"
    elif after < before:
        movement, cost, effect = "fall", "lower", "strengthen"
    else:
        movement, cost, effect = "remain unchanged", "unchanged", "are unchanged"
    steps = [
        f"The policy rate moves from {before:f}% to {after:f}% ({after - before:+f} pp), so borrowing costs tend to {movement}.",
        f"With {share:f}% of spending credit-financed, {cost} borrowing costs imply that credit-financed consumption and investment {effect}, other things equal.",
    ]
    return _SelectedResult(
        f"Credit-financed consumption and investment {effect}", steps
    )


def _solve_trade_elasticity_effect(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(
        contract,
        {"exchange_rate_direction", "export_elasticity", "import_elasticity"},
    )
    direction = str(contract.inputs["exchange_rate_direction"]).casefold()
    if direction != "depreciation":
        raise ValueError("trade-elasticity source requires a depreciation")
    export_elasticity = _decimal(contract.inputs["export_elasticity"])
    import_elasticity = _decimal(contract.inputs["import_elasticity"])
    if export_elasticity < 0 or import_elasticity < 0:
        raise ValueError("trade-elasticity source has invalid public elasticities")
    total = export_elasticity + import_elasticity
    if total > 1:
        expected_text = "The trade balance is more likely to improve"
        explanation = "This exceeds 1, satisfying the Marshall-Lerner condition. Depreciation is therefore likely to improve the trade balance."
    elif total < 1:
        expected_text = "The trade balance is more likely to worsen"
        explanation = "This is below 1, so the Marshall-Lerner condition is not satisfied. Depreciation is therefore likely to worsen the trade balance."
    else:
        expected_text = "The trade balance is unlikely to change from the elasticity condition alone"
        explanation = "This equals 1. The price and volume effects offset each other at the margin."
    steps = [
        f"The absolute elasticities sum to {export_elasticity:f} + {import_elasticity:f} = {total:f}.",
        explanation,
    ]
    return _SelectedResult(expected_text, steps)


def _solve_profit(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    names = (
        {"revenue", "cost_of_sales"}
        if contract.operation == "gross_profit"
        else {"revenue", "cost_of_sales", "operating_expenses", "taxation"}
    )
    _require_contract_shape(contract, names)
    numbers = {key: _decimal(value) for key, value in contract.inputs.items()}
    expected = numbers["revenue"] - numbers["cost_of_sales"]
    if contract.operation == "after_tax_profit":
        expected -= numbers["operating_expenses"] + numbers["taxation"]
    if any(number < 0 for number in numbers.values()) or expected < 0:
        raise ValueError("profit source has an invalid public numeric domain")
    expected_text = _money_choice(choices, expected, contract.decimal_places)
    numeric_results = {"selected_value": float(expected)}
    steps = [
        "Identify revenue and the relevant deductions in the stated financial data.",
        "Subtract the costs covered by the requested profit measure.",
    ]
    return _SelectedResult(expected_text, steps, numeric_results)


def _solve_highest_productivity(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(contract, set(), rows=True)
    if len(contract.rows) < 2 or any(
        row.output is None
        or row.employees is None
        or not row.output.is_finite()
        or not row.employees.is_finite()
        or row.output < 0
        or row.employees <= 0
        or row.target is not None
        or row.actual is not None
        or row.better_when is not None
        for row in contract.rows
    ):
        raise ValueError("productivity selected response has invalid public rows")
    ratios = {}
    for row in contract.rows:
        assert row.output is not None and row.employees is not None
        ratios[row.label] = _decimal(row.output) / _decimal(row.employees)
    highest = max(ratios.values())
    winners = [label for label, value in ratios.items() if value == highest]
    if len(winners) != 1:
        raise ValueError("productivity selected response must have one highest row")
    expected_text = winners[0]
    numeric_results = {label: float(value) for label, value in ratios.items()}
    steps = [
        "Divide each factory's output by its employee count.",
        "Compare the outputs per employee to identify the highest productivity.",
    ]
    return _SelectedResult(expected_text, steps, numeric_results)


def _solve_performance_statements(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(contract, set(), rows=True)
    if any(
        row.target is None
        or row.actual is None
        or not row.target.is_finite()
        or not row.actual.is_finite()
        or row.target < 0
        or row.actual < 0
        or row.better_when is None
        or row.output is not None
        or row.employees is not None
        for row in contract.rows
    ):
        raise ValueError("performance selected response has invalid public rows")
    by_label = {row.label.casefold(): row for row in contract.rows}
    try:
        turnover = by_label["labour turnover"]
        capacity = by_label["capacity utilisation"]
    except KeyError as error:
        raise ValueError(
            "performance selected response is missing required rows"
        ) from error
    if turnover.better_when != "lower" or capacity.better_when != "higher":
        raise ValueError("performance selected response reverses a printed comparison")
    first = _worse_than_target(turnover)
    second = _better_than_target(capacity)
    expected_text = {
        (True, True): "Both statements are true",
        (True, False): "Statement 1 is true, Statement 2 is false",
        (False, True): "Statement 1 is false, Statement 2 is true",
        (False, False): "Both statements are false",
    }[(first, second)]
    steps = [
        "Compare actual labour turnover with its target. A higher figure is worse.",
        "Compare actual capacity utilisation with its target and combine the two conclusions.",
    ]
    return _SelectedResult(expected_text, steps)


def _solve_break_even_change(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    names = {
        "fixed_cost_before",
        "price_before",
        "variable_cost_before",
        "fixed_cost_after",
        "price_after",
        "variable_cost_after",
    }
    _require_contract_shape(contract, names)
    values = {key: _decimal(value) for key, value in contract.inputs.items()}
    if (
        values["fixed_cost_before"] <= 0
        or values["fixed_cost_after"] <= 0
        or values["price_before"] <= 0
        or values["price_after"] <= 0
        or values["variable_cost_before"] < 0
        or values["variable_cost_after"] < 0
    ):
        raise ValueError("break-even source has invalid public values")
    before_contribution = values["price_before"] - values["variable_cost_before"]
    after_contribution = values["price_after"] - values["variable_cost_after"]
    if before_contribution <= 0 or after_contribution <= 0:
        raise ValueError("break-even source requires positive contribution")
    before = values["fixed_cost_before"] / before_contribution
    after = values["fixed_cost_after"] / after_contribution
    if not (
        values["price_after"] > values["price_before"]
        and values["variable_cost_after"] < values["variable_cost_before"]
        and values["fixed_cost_after"] == values["fixed_cost_before"]
        and after < before
    ):
        raise ValueError("break-even inputs contradict the declared movement")
    expected_text = "A rise in selling price and a fall in variable cost per unit"
    numeric_results = {"before_output": float(before), "after_output": float(after)}
    steps = [
        "Compare the revenue and total cost slopes and locate both break-even intersections.",
        "Use the steeper revenue line and shallower cost line to explain the earlier intersection.",
    ]
    return _SelectedResult(expected_text, steps, numeric_results)


def _solve_strategic_drift(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    _require_contract_shape(contract, {"external_change", "strategic_change"})
    values = {key: str(value).casefold() for key, value in contract.inputs.items()}
    if any(value not in {"high", "low"} for value in values.values()):
        raise ValueError("unsupported strategic-change classification")
    if values == {"external_change": "high", "strategic_change": "low"}:
        expected_text = "Strategic drift"
    elif values["external_change"] == values["strategic_change"]:
        expected_text = "Strategic fit"
    else:
        raise ValueError("unsupported strategic-change classification")
    steps = [
        "Compare the observed rates of environmental change and strategic change.",
        "Identify the concept that describes the relationship between the two rates.",
    ]
    return _SelectedResult(expected_text, steps)


def _solve_gross_profit(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    return _solve_profit(item, contract, choices)


def _solve_after_tax_profit(
    item: dict[str, Any],
    contract: SelectedResponseContract,
    choices: list[str],
) -> _SelectedResult:
    return _solve_profit(item, contract, choices)


_OperationHandler = Callable[
    [dict[str, Any], SelectedResponseContract, list[str]], _SelectedResult
]
_OPERATION_HANDLERS: dict[SelectedOperation, _OperationHandler] = {
    "index_percentage_increase": _solve_index_percentage_increase,
    "index_percentage_decrease": _solve_index_percentage_decrease,
    "index_percentage_change": _solve_index_percentage_change,
    "economic_shift": _solve_economic_shift,
    "opportunity_cost_change": _solve_opportunity_cost_change,
    "elastic_revenue_change": _solve_elastic_revenue_change,
    "income_distribution_change": _solve_income_distribution_change,
    "interest_rate_demand_change": _solve_interest_rate_demand_change,
    "trade_elasticity_effect": _solve_trade_elasticity_effect,
    "gross_profit": _solve_gross_profit,
    "after_tax_profit": _solve_after_tax_profit,
    "highest_productivity": _solve_highest_productivity,
    "performance_statements": _solve_performance_statements,
    "break_even_change": _solve_break_even_change,
    "strategic_drift": _solve_strategic_drift,
}


def _solve_ocr_calculation(
    item: dict[str, Any], contract: SelectedResponseContract, choices: list[str]
) -> _SelectedResult:
    operation = contract.operation
    if operation not in CALCULATION_PLACES or contract.rows:
        raise ValueError("invalid public calculation inputs")
    case = ocr_calculation_case(cast(OCRCalculation, operation), contract.inputs)
    prompt = item.get("prompt")
    if not isinstance(prompt, str) or " ".join(prompt.split()) != case.prompt:
        raise ValueError("selected response does not match the public calculation stem")
    expected = Decimal(case.choices[0])
    return _SelectedResult(
        _numeric_choice(choices, expected, contract.decimal_places),
        [CALCULATION_INPUT_WORK[operation], case.step],
        {"selected_value": float(expected)},
    )


_OPERATION_HANDLERS.update(dict.fromkeys(CALCULATION_PLACES, _solve_ocr_calculation))


def _plain_decimal(value: str) -> Decimal | None:
    text = value.strip()
    if not _NUMBER.fullmatch(text):
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _require_contract_shape(
    contract: SelectedResponseContract,
    input_names: set[str],
    *,
    rows: bool = False,
) -> None:
    if set(contract.inputs) != input_names or bool(contract.rows) is not rows:
        raise ValueError(f"{contract.operation} has invalid public inputs")


def _display_decimal(value: str, places: int) -> Decimal | None:
    text = value.strip()
    pattern = (
        re.compile(r"^[+-]?\d+$")
        if places == 0
        else re.compile(rf"^[+-]?\d+\.\d{{{places}}}$")
    )
    if not pattern.fullmatch(text):
        return None
    return _plain_decimal(text)


def _numeric_choice(choices: list[str], expected: Decimal, places: int) -> str:
    parsed = [_display_decimal(choice, places) for choice in choices]
    return _validated_numeric_choice(
        choices,
        parsed,
        expected,
        "selected response requires exact precision and exactly one semantic option",
    )


def _percent_choice(choices: list[str], expected: Decimal, places: int) -> str:
    parsed: list[Decimal | None] = []
    for choice in choices:
        text = choice.strip()
        parsed.append(
            _display_decimal(text[:-1], places) if text.endswith("%") else None
        )
    return _validated_numeric_choice(
        choices,
        parsed,
        expected,
        "percentage-change selected response requires percent units and exact precision",
    )


def _quantity_choice(choices: list[str], expected: Decimal, places: int) -> str:
    suffix = " units of product Y"
    parsed = [
        _display_decimal(choice.strip()[: -len(suffix)], places)
        if choice.strip().endswith(suffix)
        else None
        for choice in choices
    ]
    return _validated_numeric_choice(
        choices,
        parsed,
        expected,
        "quantity selected response requires quantity units and exact precision",
    )


def _decimal(value: Decimal | str) -> Decimal:
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("selected response has an invalid numeric input") from error
    if not result.is_finite():
        raise ValueError("selected response has a non-finite numeric input")
    # Published calculations use a 28-digit decimal context and export floats.
    # Bound both fractional scale and magnitude before multiplying or dividing.
    if abs(result.adjusted()) > 28 or len(result.as_tuple().digits) > 28:
        raise ValueError("selected response numeric input exceeds supported precision")
    return result


def _money_choice(choices: list[str], expected: Decimal, places: int) -> str:
    expected = _round_half_up(expected, places)
    parsed = []
    for choice in choices:
        text = choice.strip()
        parsed.append(
            _display_decimal(text[1:-1], places)
            if text.startswith("£") and text.endswith("m")
            else None
        )
    return _validated_numeric_choice(
        choices,
        parsed,
        expected,
        "money selected response requires exact precision and exactly one semantic option",
    )


def _round_half_up(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _validated_numeric_choice(
    choices: list[str],
    parsed: list[Decimal | None],
    expected: Decimal,
    message: str,
) -> str:
    if (
        any(value is None for value in parsed)
        or len(set(parsed)) != 4
        or sum(value == expected for value in parsed) != 1
    ):
        raise ValueError(message)
    return choices[parsed.index(expected)].strip()


def _better_than_target(row: SelectedResponseRow) -> bool:
    if row.actual is None or row.target is None or row.better_when is None:
        raise ValueError("performance row is incomplete")
    return (
        row.actual > row.target
        if row.better_when == "higher"
        else row.actual < row.target
    )


def _worse_than_target(row: SelectedResponseRow) -> bool:
    return not _better_than_target(row) and row.actual != row.target
