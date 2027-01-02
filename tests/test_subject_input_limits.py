"""Regression cases for subjects accepting JSON input."""

from decimal import Decimal

import pytest

from Backend.Core.subject_plugins import discover_subject_plugin, subject_plugin_ids
from Backend.Core.subjects import mathematics
from Backend.Core.subjects.chemistry import Formula, equation_is_balanced
from Backend.Core.subjects.computer_science import truth_table


@pytest.mark.parametrize("subject", subject_plugin_ids())
@pytest.mark.parametrize("question", [None, [], {}, True, "  "])
def test_question_requires_meaningful_text(subject, question):
    result = discover_subject_plugin(subject).validate_item(
        {"question": question, "marks": 1, "answer": "1"}
    )
    assert "question text is required" in result.diagnostics


@pytest.mark.parametrize(
    "subject", ["biology", "chemistry", "physics", "mathematics", "computer-science"]
)
def test_answer_may_be_zero_but_not_a_missing_value(subject):
    plugin = discover_subject_plugin(subject)
    item = {"marks": 1, "answer": 0, "question": "Calculate", "unit": "m"}
    for value in (0, 0.0, Decimal(0), "0"):
        assert plugin.validate_item({**item, "answer": value}).passed
    for value in (None, False, [], {}, float("inf"), Decimal("NaN"), " "):
        assert not plugin.validate_item({**item, "answer": value}).passed


@pytest.mark.parametrize(
    "subject", ["accounting", "biology", "chemistry", "physics", "computer-science"]
)
def test_mark_points_must_be_a_list_of_observable_statements(subject):
    plugin = discover_subject_plugin(subject)
    item = {"marks": 2}
    for points in ("one", ["valid", None], [" ", "valid"], []):
        assert not plugin.validate_scheme(item, {"mark_points": points}).passed
    assert plugin.validate_scheme(item, {"mark_points": ["one", "two"]}).passed


@pytest.mark.parametrize("subject", ["biology", "chemistry", "physics"])
def test_practical_identifiers_are_text(subject):
    item = {
        "marks": 1,
        "answer": 1,
        "question": "Measure",
        "unit": "m",
        "item_kind": "required-practical",
        "required_practical_id": "  ",
    }
    assert not discover_subject_plugin(subject).validate_item(item).passed


def test_magnification_and_physics_units_cannot_be_null():
    item = {
        "marks": 1,
        "answer": 1,
        "question": "Measure",
        "unit": None,
        "item_kind": "magnification",
        "image_size": 3,
        "actual_size": 3,
    }
    for subject in ("biology", "physics"):
        assert not discover_subject_plugin(subject).validate_item(item).passed


def test_biology_checks_provenance_and_scheme_entry_count():
    plugin = discover_subject_plugin("biology")
    item = {
        "marks": 2,
        "question": "Measure",
        "item_kind": "required-practical",
        "required_practical_id": "RP1",
        "data": [1],
        "answer": 1,
        "data_provenance": None,
    }
    assert not plugin.validate_item(item).passed
    assert not plugin.validate_scheme(item, {"mark_points": ["one"]}).passed
    assert not plugin.validate_scheme(None, {"mark_points": ["one"]}).passed


@pytest.mark.parametrize("field", ["source_id", "rights_basis", "verification_hash"])
def test_invalid_evidence_metadata_is_rejected(field):
    provenance = {
        "source_id": "extract",
        "rights_basis": "licensed",
        "verification_hash": "sha256:example",
    }
    item = {
        "marks": 1,
        "question": "Interpret",
        "source_extract": "Example",
        "answer": "Inference",
    }
    plugin = discover_subject_plugin("history")
    assert plugin.validate_item({**item, "source_provenance": provenance}).passed
    for value in (None, {}, [], " "):
        assert not plugin.validate_item(
            {**item, "source_provenance": {**provenance, field: value}}
        ).passed


def test_malformed_essay_dates_and_missing_level_policy_return_diagnostics():
    item = {"marks": 1, "question": "Interpret", "answer": "Inference"}
    plugin = discover_subject_plugin("history")
    assert not plugin.validate_item({**item, "chronology": [1900, "1910"]}).passed
    assert plugin.validate_item({**item, "chronology": ["1890", "1900"]}).passed
    assert not plugin.validate_item(
        {**item, "marks": 12, "level_policy_id": None}
    ).passed
    assert not plugin.validate_scheme(
        {**item, "marks": 12}, {"indicative_content": "Example", "levels": ["A"]}
    ).passed
    assert not plugin.validate_scheme(None, {"indicative_content": " "}).passed
    assert plugin.validate_scheme(item, {"indicative_content": ["valid"]}).passed


def test_group_limits_preserve_ordinary_chemistry():
    assert Formula.parse("(" * 32 + "Al2S3O12" + ")" * 32).elements == {
        "Al": 2,
        "S": 3,
        "O": 12,
    }
    with pytest.raises(ValueError, match="nesting"):
        Formula.parse("(" * 33 + "H" + ")" * 33)
    with pytest.raises(ValueError, match="length"):
        Formula.parse("H" * 1025)
    with pytest.raises(ValueError, match="length"):
        equation_is_balanced("H" * 4097)
    assert equation_is_balanced("2H2 + O2 → 2H2O")


def test_boolean_parser_is_bounded_before_recursive_descent():
    for expression in ("NOT " * 201 + "x", "(" * 1000 + "x" + ")" * 1000, "x" * 2049):
        with pytest.raises(ValueError, match="limit"):
            truth_table(expression, variables=("x",))
    assert truth_table("x", variables=("x",))[1]["result"]


@pytest.mark.parametrize(
    "expression",
    [
        "2^4097",
        "2**(-9000000)",
        "2^(2^32)",
        "2^(100*100)",
        "2^exp(20)",
        "2^(1/0.0000001)",
        "2^(1/(1-0.99999999999999999999999999))",
        "(2^1000)^1000",
        "1e-2000000",
        "x" * 1025,
        "1" * 129,
        "-" * 50 + "1",
        "+".join(["x"] * 100),
        "sqrt()",
        "sin(x,1)",
    ],
)
def test_over_budget_math_never_reaches_sympy(monkeypatch, expression):
    monkeypatch.setattr(
        mathematics, "parse_expr", lambda *a, **kw: pytest.fail("SymPy was called")
    )
    item = {"question": "Evaluate", "marks": 1, "answer": expression}
    assert not mathematics.MathematicsPlugin().validate_item(item).passed


@pytest.mark.parametrize(
    "expression",
    [
        "x^(1/2)",
        "x^y",
        "2^(n+1)",
        "x^(-2)",
        "log(8,2)",
        "sin(x)^2 + cos(x)^2",
        "2^(2^3)",
        "x^exp(1)",
        "x^0.5",
        "1.20e-20",
    ],
)
def test_normal_expressions_still_parse(expression):
    assert (
        mathematics.MathematicsPlugin()
        .validate_item({"question": "Evaluate", "marks": 1, "answer": expression})
        .passed
    )


@pytest.mark.parametrize(
    "override",
    [
        {"depends_on": ["M1"]},
        {"depends_on": None},
        {"follow_through": "false"},
        {"code": None},
        {"description": None},
    ],
)
def test_invalid_marking_contracts_are_rejected(override):
    item = {
        "question": "Calculate",
        "marks": 1,
        "answer": "1",
        "marking_rules": [
            {"code": "M1", "description": "Uses the formula", **override}
        ],
    }
    assert not mathematics.MathematicsPlugin().validate_item(item).passed


@pytest.mark.parametrize("names", [None, ["x" * 129], ["x"] * 65, [None]])
def test_variable_list_is_bounded(names):
    assert (
        not mathematics.MathematicsPlugin()
        .validate_item(
            {"question": "Solve", "marks": 1, "answer": "x", "variables": names}
        )
        .passed
    )
