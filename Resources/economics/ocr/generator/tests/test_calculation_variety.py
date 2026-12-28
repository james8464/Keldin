from __future__ import annotations

from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.syllabus import load_syllabus

from Backend.Core.subjects.ocr_economics_choices import (
    CALCULATION_PLACES,
    OCRCalculation,
    ocr_calculation_case,
    seeded_calculation_inputs,
)
from Backend.Core.subjects.selected_response import (
    selected_response_contract,
    solve_selected_response,
)
from tests.generator_fixtures import json_array

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")
SLOTS = {
    5: ("consumer_price_inflation", "macro-2"),
    10: ("exchange_purchase_cost", "macro-4"),
    15: ("unit_labour_cost_reduction", "micro-5"),
    20: ("four_firm_concentration", "micro-4"),
    25: ("signed_cross_price_elasticity", "micro-2"),
    30: ("simple_expenditure_multiplier", "macro-1"),
}


@pytest.mark.parametrize("seed", [0, 53, 123, 123456])
def test_paper_three_tests_six_distinct_calculations(seed: int) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    for number, (operation, topic) in SLOTS.items():
        question = paper.sections[0].options[number - 1].questions[0]
        context = question.authoring_context
        assert context["selected_response_contract"]["operation"] == operation
        assert context["preserve_prompt"] is True
        if topic:
            assert question.topic_id == topic
        solution = solve_selected_response(question.model_dump(mode="json"))
        assert solution is not None
        assert solution["answer"] == question.choices[question.correct_choice]


@pytest.mark.parametrize("number", [5, 10, 15, 20, 25, 30])
def test_exact_public_stem_is_required_for_new_calculations(number: int) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    item = paper.sections[0].options[number - 1].questions[0].model_dump(mode="json")
    item["prompt"] += " Assume all figures are in millions."

    with pytest.raises(ValueError, match="public calculation stem"):
        solve_selected_response(item)


@pytest.mark.parametrize(
    ("operation", "inputs", "expected"),
    [
        (
            "consumer_price_inflation",
            {
                "consumer_previous": "120",
                "consumer_current": "126",
                "producer_previous": "100",
                "producer_current": "103",
            },
            "5.0",
        ),
        (
            "exchange_purchase_cost",
            {"euro_price": "100", "euros_per_pound": "1.25", "quantity": "3"},
            "240.00",
        ),
        (
            "unit_labour_cost_reduction",
            {"hourly_wage": "18", "before_output": "18", "after_output": "24"},
            "0.25",
        ),
        (
            "unit_labour_cost_reduction",
            {"hourly_wage": "17", "before_output": "15", "after_output": "24"},
            "0.43",
        ),
        (
            "four_firm_concentration",
            {
                "first": "40",
                "second": "30",
                "third": "20",
                "fourth": "10",
                "total": "250",
            },
            "40.0",
        ),
        (
            "signed_cross_price_elasticity",
            {"price_increase_percent": "12", "demand_decrease_percent": "5"},
            "-0.42",
        ),
        (
            "simple_expenditure_multiplier",
            {"marginal_propensity_to_consume": "0.80"},
            "5.0",
        ),
    ],
)
def test_calculation_credit_follows_public_operands(
    operation: OCRCalculation, inputs: dict[str, str], expected: str
) -> None:
    case = ocr_calculation_case(operation, inputs)
    item = {
        "kind": "multiple_choice",
        "marks": 1,
        "prompt": case.prompt,
        "choices": list(reversed(case.choices)),
        "authoring_context": {
            "selected_response_contract": selected_response_contract(
                operation, inputs=dict(inputs)
            )
        },
    }

    solution = solve_selected_response(item)
    assert solution is not None
    assert solution["answer"] == expected
    assert len(solution["steps"]) == 2

    # A missing answer cannot be replaced by the suggested option position.
    json_array(item["choices"])[-1] = "99999." + "0" * CALCULATION_PLACES[operation]
    with pytest.raises(ValueError, match="exactly one semantic option"):
        solve_selected_response(item)


def test_seeded_choices_stay_distinct_after_rounding() -> None:
    for seed in range(4096):
        for operation in CALCULATION_PLACES:
            case = ocr_calculation_case(
                operation, seeded_calculation_inputs(operation, seed)
            )
            assert len(set(map(float, case.choices))) == 4, (operation, seed)
            if operation == "consumer_price_inflation":
                assert all(float(choice) > 0 for choice in case.choices), seed


def test_all_seedable_hourly_costs_round_exact_differences() -> None:
    for wage, before, increase in product(range(12, 25), range(12, 33), range(4, 11)):
        after = before + increase
        case = ocr_calculation_case(
            "unit_labour_cost_reduction",
            {
                "hourly_wage": str(wage),
                "before_output": str(before),
                "after_output": str(after),
            },
        )
        exact_pence = (Fraction(wage, before) - Fraction(wage, after)) * 100
        rounded_pence = int(exact_pence + Fraction(1, 2))
        assert Fraction(case.choices[0]) == Fraction(rounded_pence, 100)
