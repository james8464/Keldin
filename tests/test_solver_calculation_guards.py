"""Exact decimal input, bounded arithmetic and compact response requirements."""

from decimal import Decimal, Underflow, localcontext

import pytest
from pydantic import ValidationError

from Backend.Core import independent_solver as solver


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("9007199254740993.00 - 9007199254740992", "1"),
        ("1.000000000000000001 - 1", "1e-18"),
        ("1e-400 / 2e-400", "0.5"),
        ("(1_000.25 + .75) / 10", "100.1"),
        ("0xff + 0b1", "256"),
        ("(2 +\n 3.125) * -2", "-10.25"),
        ("+2 ** -3", "0.125"),
        ("2 ** (2 ** 3)", "256"),
    ],
)
def test_calculation_uses_the_decimal_literal(expression: str, expected: str) -> None:
    assert solver._safe_calculate(expression, {}) == Decimal(expected)


def test_decimal_offsets_allow_non_ascii_identifiers() -> None:
    assert solver._safe_calculate("π + 1.000000000000000001", {"π": 3}) == Decimal(
        "4.000000000000000001"
    )


def test_underflow_is_rejected_when_publishing_a_float() -> None:
    context = {
        "calculation_expression": "1e-400",
        "calculation_variables": {},
        "calculation_input_units": {},
        "calculation_output": {
            "role": "cost",
            "unit": "GBP",
            "decimal_places": 2,
            "scheme_pattern": r"Cost (?P<value>\d+)",
        },
    }
    with pytest.raises(ValueError, match="underflows at role cost"):
        solver._solve_declared_calculations("q1", context)


def test_decimal_underflow_trap_does_not_change_the_callers_context() -> None:
    with localcontext() as context:
        context.traps[Underflow] = False
        with pytest.raises(ValueError, match="invalid decimal arithmetic"):
            solver._safe_calculate("1e-9999999 * 2", {})
        assert not context.traps[Underflow]
        assert not context.flags[Underflow]


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        (" " * 1024 + "1", "length"),
        ("-" * 50 + "1", "complexity"),
        ("[" + "1," * 270 + "]", "complexity"),
        ("(" * 300 + "1" + ")" * 300, "invalid calculation"),
        ("1 +", "invalid calculation"),
        ("2 ** 4097", "exponent"),
        ("2 ** -4097", "exponent"),
        ("2 ** (2 ** 20)", "exponent"),
        ("1 / 0", "invalid decimal arithmetic"),
        ("(1 + 2j)", "finite numeric constant"),
    ],
)
def test_arithmetic_errors_are_controlled(expression: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        solver._safe_calculate(expression, {})


@pytest.mark.parametrize("field", ["reason", "condition_for_changing"])
def test_accounting_rejects_blank_evidence_before_inserting_choice(field: str) -> None:
    response = {
        "choice": "bookkeeper",
        "reason": "Regular checks reduce recording errors.",
        "condition_for_changing": "Switch if the cost becomes too high.",
    }
    accepted = solver._AccountingSystemRecommendation.model_validate(response)
    assert accepted.choice == "bookkeeper"
    with pytest.raises(ValidationError, match=field):
        solver._AccountingSystemRecommendation.model_validate(
            {**response, field: " \t\n "}
        )


def test_generated_labels_cannot_replace_explanations() -> None:
    with pytest.raises(ValidationError, match="reason"):
        solver._CompactChoiceSolverResponse.model_validate(
            {"choice": "A", "reason": " "}
        )
    with pytest.raises(ValidationError, match="span_mechanism"):
        solver._BusinessRestructuringResponse.model_validate(
            {
                "hierarchy_mechanism": "Fewer approval stages.",
                "hierarchy_response_time": "shorter",
                "span_mechanism": "  ",
                "span_response_time": "longer",
            }
        )
